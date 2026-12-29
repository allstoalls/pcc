"""Text DCE contract in docs/design/pcc-ir-optimization.md."""

from pathlib import Path
import subprocess

import pytest

from pcc.frontends.python.compiled_owned_passes import run_owned_passes
from pcc.ir.optimization.dce import dce_module_text
from tests.owned_ir_validation import verify_ir_text


@pytest.mark.parametrize("length", [16, 17, 64, 256])
def test_one_dce_removes_the_entire_unused_chain(length):
    head = "define i64 @chain(i64 %x) {\nentry:\n  %live = add i64 %x, 1\n"
    tail = "  ret i64 %live\n}\n"
    previous = "%live"
    chain = []
    for i in range(length):
        chain.append(f"  %d{i} = add i64 {previous}, {previous}\n")
        previous = f"%d{i}"
    source = head + "".join(chain) + tail

    result = run_owned_passes(source, ["dce"])
    assert result == head + tail
    assert dce_module_text(result) == (result, False)
    verify_ir_text(result)


_PARAMETER_EFFECTS = """declare i32 @copy(ptr dereferenceable(4) %p, ptr readonly %src, ptr %out) #1
declare i32 @inspect(ptr dereferenceable(4) %p, ptr readonly %src, ptr %out) #2
define i32 @read_back(ptr %p, ptr %src, ptr %out) {
entry:
  store i32 0, ptr %out
  %written = call i32 @copy(ptr %p, ptr %src, ptr %out)
  %unused = call i32 @inspect(ptr %p, ptr %src, ptr %out)
  %read = load i32, ptr %out
  ret i32 %read
}
attributes #1 = { willreturn nounwind }
attributes #2 = { willreturn nounwind memory(read) }
"""


@pytest.mark.parametrize("parameter", [
    "dereferenceable(4)", "byval(i32)", "dereferenceable_or_null(8)",
])
@pytest.mark.parametrize("definition", [False, True])
def test_parameter_readonly_does_not_prove_function_readonly(parameter, definition):
    source = _PARAMETER_EFFECTS.replace("dereferenceable(4)", parameter)
    if definition:
        source = source.replace("declare i32 @copy", "define i32 @copy").replace(
            "%out) #1\n", "%out) #1 {\nentry:\n  store i32 42, ptr %out\n  ret i32 1\n}\n",
        )
    verify_ir_text(source)
    expected = source.replace("  %unused = call i32 @inspect(ptr %p, ptr %src, ptr %out)\n", "")
    assert dce_module_text(source) == (expected, True)
    assert dce_module_text(expected) == (expected, False)
    verify_ir_text(expected)


def test_runtime_pipeline_keeps_the_write_before_the_read(monkeypatch):
    from pcc.frontends.python.owned_runtime_build import runtime_ir_passes
    from pcc.ir.optimization.driver import optimize_ir

    monkeypatch.delenv("PCC_RUNTIME_IR_PASSES", raising=False)
    passes = runtime_ir_passes(str(Path(__file__).resolve().parents[2] / "pcc/runtime"))
    result = optimize_ir(_PARAMETER_EFFECTS, passes)
    verify_ir_text(result)
    assert result.count("call i32 @copy(") == 1
    assert result.index("call i32 @copy(") < result.index("load i32, ptr %out")
    assert "call i32 @inspect(" not in result


def test_dce_counts_only_real_users_and_keeps_indirect_calls():
    source = """declare i64 @pure(i64) #0
define i64 @effects(ptr %callee, i64 %arg) {
entry:
  %a = add i64 %arg, 1
  %b = mul i64 %a, 2
  %c = call i64 @pure(i64 %a)
  %d = add i64 %b, %c
  %needed = sub i64 %arg, 2
  %ignored = call i64 %callee(i64 %needed) ; @pure(i64 %a)
  ret i64 %arg
}
attributes #0 = { nounwind willreturn memory(none) }
"""
    expected = source[:source.index("  %a =")] + source[source.index("  %needed ="):]
    assert dce_module_text(source) == (expected, True)
    assert dce_module_text(expected) == (expected, False)


@pytest.mark.parametrize("instruction", [
    "call i64 @unknown(i64 %arg)",
    "call i64 @may_throw(i64 %arg)",
    "call i64 @may_loop(i64 %arg)",
    "call i64 @writes(i64 %arg)",
    "call i64 @pure(i64 %arg) [ \"deopt\"(i64 %arg) ]",
    "load volatile i64, ptr %p",
    "load atomic i64, ptr %p acquire, align 8",
    "atomicrmw add ptr %p, i64 %arg seq_cst",
    "va_arg ptr %p, i64",
    "future_opcode i64 %arg",
])
def test_dce_stops_at_observable_or_unknown_instructions(instruction):
    source = f"""declare i64 @unknown(i64) ; nounwind willreturn memory(none)
declare i64 @may_throw(i64) willreturn readnone
declare i64 @may_loop(i64) nounwind readonly
declare i64 @writes(i64) nounwind willreturn
declare i64 @pure(i64) nounwind willreturn readnone
define i64 @f(ptr %p, i64 %arg) {{
entry:
  %r = {instruction}
  %unused = add i64 %r, 1
  ret i64 0
}}
"""
    assert dce_module_text(source) == (source.replace("  %unused = add i64 %r, 1\n", ""), True)


def test_dce_keeps_phi_backedges_and_scopes_identical_names_per_function():
    source = """define i64 @count(i64 %limit) {
entry:
  br label %loop
loop:
  %i = phi i64 [ 0, %entry ], [ %next, %loop ]
  %next = add i64 %i, 1
  %more = icmp slt i64 %next, %limit
  br i1 %more, label %loop, label %done
done:
  ret i64 %i
}
define i64 @identity(i64 %i) {
entry:
  %next = add i64 %i, 2
  ret i64 %i
}"""
    result, changed = dce_module_text(source)
    assert changed and result == source.replace("  %next = add i64 %i, 2\n", "")
    verify_ir_text(result)


def test_dce_leaves_quoted_locals_and_self_referencing_phis_intact():
    source = '''define i32 @f(i32 %x) {
entry:
  %value = add i32 %x, 1
  ret i32 %"value"
}
define void @g(i1 %again) {
entry:
  br label %loop
loop:
  %same = phi i32 [ 0, %entry ], [ %same, %loop ]
  br i1 %again, label %loop, label %exit
exit:
  ret void
}
'''
    assert dce_module_text(source) == (source, False)


# The exceptional predecessor supplies the only use of each saved value.
# This is a text transform check. The backend has a narrower EH subset.
_UNWIND = """declare void @work()
declare i32 @personality(...)
define i32 @try(i1 %flag, i32 %x) personality ptr @personality {
entry:
  br i1 %flag, label %left, label %right
left:
  %lhs = add i32 %x, 1
  %unused = sub i32 %x, 2
  invoke void @work() to label %ok unwind label %error
right:
  %rhs = sub i32 %x, 1
  invoke void @work() to label %ok unwind label %error
error:
  %saved = phi i32 [ %lhs, %left ], [ %rhs, %right ]
  %exception = landingpad { ptr, i32 } cleanup
  ret i32 %saved
ok:
  ret i32 0
}
"""


def test_dce_preserves_values_used_only_by_an_unwind_phi():
    expected = _UNWIND.replace("  %unused = sub i32 %x, 2\n", "")
    assert dce_module_text(_UNWIND) == (expected, True)
    assert dce_module_text(expected) == (expected, False)


@pytest.mark.integration
def test_native_dce_matches_host_bytes(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python_multi
    from scripts.bootstrap_parity import native_environment
    from scripts.verify_nolibpython import check_native_linkage

    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    entry = tmp_path / "dce_entry.py"
    entry.write_text("""import sys
from dce import dce_module_text

def main():
    # This is a byte-parity gate for the pass, not a platform text-file
    # newline contract. The host input and expected IR both use LF bytes.
    with open(sys.argv[1], "rb") as stream:
        text = stream.read().decode("utf-8")
    result, changed = dce_module_text(text)
    print(changed)
    with open(sys.argv[2], "wb") as stream:
        stream.write(result.encode("utf-8"))

main()
""")
    binary = tmp_path / "native-dce"
    # Compile the unmodified file as a standalone provider. Package-wide
    # imports and native export signatures have their own integration tests.
    root = Path(__file__).resolve().parents[2]
    effects = root / "pcc/analysis/ownership/effects.py"
    provider = root / "pcc/ir/optimization/dce.py"
    compile_python_multi(
        [str(effects), str(provider), str(entry)], str(binary),
        module_names=["pcc.analysis.ownership.effects", "dce", "dce_entry"],
        entry_module="dce_entry",
        backend="self", ir_scaffold_mode="on", recursive_stdlib=True,
        runtime_archive=str(pcc_runtime_archive),
    )
    check_native_linkage(binary)
    chain = "".join(f"  %v{i+1} = add i32 %v{i}, %v{i}\n" for i in range(64))
    source = _PARAMETER_EFFECTS + _UNWIND + """declare i32 @pure(i32) #0
define i32 @f(i32 %x) {
entry:
  %v0 = call i32 @pure(i32 %x)
""" + chain + """  ret i32 %x
}
attributes #0 = { nounwind willreturn memory(none) }
"""
    for iteration in range(2):
        expected, changed = dce_module_text(source)
        assert changed == (iteration == 0) and "%v0" not in expected
        assert "call i32 @copy(" in expected and "call i32 @inspect(" not in expected
        path = tmp_path / "input.ll"
        output = tmp_path / f"output-{iteration}.ll"
        path.write_bytes(source.encode())
        run = subprocess.run(
            [str(binary), str(path), str(output)], env=native_environment({}, tmp_path),
            cwd=tmp_path, capture_output=True, timeout=15,
        )
        assert (run.returncode, run.stderr) == (0, b"")
        assert run.stdout.splitlines() == [str(changed).encode()]
        assert output.read_bytes() == expected.encode()
        source = expected
