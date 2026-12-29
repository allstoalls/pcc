"""Real-source regression for the catch-only oracle's conditional cleanup."""
import ast
from pathlib import Path
import re

import pytest

from tests.strict_exception_oracle import require_no_notimplemented_stub
from tests.owned_ir_validation import verify_ir_text

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("target", [
    "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
    "arm64-apple-darwin", "x86_64-pc-windows-msvc",
])
def test_native_record_probe_conditional_catch_cleanup(tmp_path, target, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python
    from tests.python.test_owned_path_basename import function_body

    text = (ROOT / "pcc/backend/precise_stackmap.py").read_text()
    function = next(node for node in ast.parse(text).body if isinstance(node, ast.FunctionDef)
                    and node.name == "_native_record_reads_available")
    source = tmp_path / "strict_record_reads.py"
    source.write_text("from pcc.unsafe import ptr_is_null, null\n\n"
                      + ast.get_source_segment(text, function)
                      + "\n\nprint(_native_record_reads_available())\n")
    output = tmp_path / "strict_record_reads.ll"
    monkeypatch.setenv("PCC_WITH_THREADS", "1")
    monkeypatch.delenv("PCC_PYTHON_IR_PASSES", raising=False)
    compile_python(str(source), str(output), backend="self", ir_scaffold_mode="on",
                   target_triple=target, emit_llvm_only=True)
    ir = output.read_text()
    assert verify_ir_text(ir).triple == target
    symbol = "user_strict_record_reads__native_record_reads_available"
    body = function_body(ir, symbol)
    require_no_notimplemented_stub(body, symbol, section=ir)
    catch = re.search(r'(%[^\s]+) = call ptr \(i64\) @"?py_exc_builtin_class"?\(i64 11\)', body)
    assert catch
    slot = re.search(r'call void \(ptr, ptr\) @"?pcc_gc_store_root"?\(ptr (%[^,]+), ptr '
                     + re.escape(catch[1]) + r'\)', body)
    assert slot
    release = re.search(r'call void \(ptr, i64\) @"?pcc_gc_clear_owned_root"?\(ptr '
                        + re.escape(slot[1]) + r', i64 (%[^)]+)\)', body)
    assert release, body
    valid = release[0]
    mutations = [
        valid.replace("pcc_gc_clear_owned_root", "unproved_consumer"),
        valid.replace(slot[1], catch[1]),
        valid.replace(release[1], catch[1]),
        valid.replace(release[1], "2"),
        valid.replace(release[1], "%unknown_flag"),
        valid + "\n  call void (ptr) @unproved_consumer(ptr " + slot[1] + ")",
    ]
    for bad in mutations:
        with pytest.raises(AssertionError):
            require_no_notimplemented_stub(body.replace(valid, bad, 1), symbol, section=ir)
    # The conditional flag has no effect on whether the class value still
    # counts as tainted. Both legitimate scalar constants are admitted.
    for flag in ("0", "1"):
        require_no_notimplemented_stub(body.replace(valid, valid.replace(release[1], flag), 1),
                                       symbol, section=ir)
