"""Source-bound reclaim admission, leaf-reader codegen and actual body controls."""
from pathlib import Path
import shutil
import subprocess
import sys
import re

import pytest

from pcc.proof import extract_managed_pointer_reclaim as extract
from pcc.proof import managed_pointer_reclaim_source as model
from pcc.proof.session import CheckError, Session
from tests.python.runtime_body_model import load_functions

PROOF = Path(extract.__file__).parent


def test_reclaim_projection_matches():
    assert extract.translate() == (PROOF / "managed_pointer_reclaim_source.py").read_text()


@pytest.mark.parametrize("filename,old,new", [
    ("py_gc_backend.py", "if pcc_thread_owns_stopped_world() == 0:",
     "if pcc_thread_owns_stopped_world() != 0:"),
    ("py_gc_backend.py", "freed: int = pcc_gc_index_reclaim_retired()\n        pcc_thread_world_unlock()",
     "pcc_thread_world_unlock()\n        freed: int = pcc_gc_index_reclaim_retired()"),
    ("freestanding_thread_kernel_pthread.py",
     'if _world_i64(global_addr("pcc_live_thread_count_py")) == 1:',
     'if _world_i64(global_addr("pcc_live_thread_count_py")) <= 2:'),
    ("freestanding_gc_index_table.py",
     'record = int_to_ptr(record_bits)\n    slots = load_ptr(record, 0)',
     'record = int_to_ptr(record_bits)\n    pcc_thread_safepoint()\n    slots = load_ptr(record, 0)'),
    ("freestanding_gc_index_table.py", "free(load_ptr(node, 8))\n        free(node)",
     "free(node)\n        free(load_ptr(node, 8))"),
    ("freestanding_gc_index_table.py", "__pcc_freestanding__ = True",
     "__pcc_freestanding__ = False"),
])
def test_source_guard_rejects_mutations(tmp_path, filename, old, new):
    runtime = tmp_path / "runtime"
    shutil.copytree(extract.RUNTIME, runtime)
    path = runtime / filename
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))
    with pytest.raises(ValueError):
        extract.translate(runtime)


def test_extra_runtime_raw_reclaim_is_not_admitted(tmp_path):
    runtime = tmp_path / "runtime"
    shutil.copytree(extract.RUNTIME, runtime)
    (runtime / "unadmitted.py").write_text("def bypass():\n    return pcc_gc_index_reclaim_retired()\n")
    with pytest.raises(ValueError, match="raw reclaim caller"):
        extract.translate(runtime)


def test_independent_reclaim_certificate(tmp_path):
    cert = tmp_path / "reclaim.cert"
    for args in (["-m", "pcc.proof", "export", str(cert), str(PROOF / "managed_pointer_reclaim.py")],
                 ["-m", "pcc.proof.recheck", str(cert)]):
        result = subprocess.run([sys.executable, *args], capture_output=True, text=True, timeout=240)
        assert result.returncode == 0, result.stdout + result.stderr


def test_false_reclaim_claim_rejected():
    text = (PROOF / "managed_pointer_reclaim.py").read_text()
    old = "Eq[frees_retired(admit_reclaim(False, False)), False]"
    assert text.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<unsafe reclaim>", "pcc.proof.managed_pointer_reclaim",
                                text.replace(old, old.replace(", False]", ", True]")))


@pytest.mark.parametrize("sole,owner", [(False, False), (True, False), (False, True), (True, True)])
def test_actual_reclaim_admission_and_drain(sole, owner):
    events = []
    nodes = {8: (16, 100), 16: (0, 200)}
    head = [8]
    locked = [False]

    def sole_lock():
        events.append("try-sole")
        locked[0] = sole
        return int(sole)

    def owns_world():
        events.append("test-owner")
        return int(owner)

    def unlock():
        assert locked[0]
        locked[0] = False
        events.append("unlock")

    def clear(name, value):
        assert name == "pcc_py_gc_index_retired_tables" and value == 0
        assert locked[0] or owner
        events.append("detach")
        head[0] = value

    def load(p, offset):
        assert ("free", p) not in events
        return nodes[p][offset // 8]

    def free(p):
        assert locked[0] or owner
        assert head[0] == 0
        assert ("free", p) not in events
        events.append(("free", p))

    env = dict(pcc_thread_world_lock_if_sole=sole_lock,
               pcc_thread_owns_stopped_world=owns_world,
               pcc_thread_world_unlock=unlock,
               global_load_ptr=lambda _: head[0], global_store_ptr=clear,
               load_ptr=load, ptr_is_null=lambda p: p == 0, null=lambda: 0, free=free)
    load_functions(extract.RUNTIME / "freestanding_gc_index_table.py",
                   {"pcc_gc_index_reclaim_retired"}, env)
    load_functions(extract.RUNTIME / "py_gc_backend.py",
                   {"pcc_gc_reclaim_retired_index_tables"}, env)
    result = env["pcc_gc_reclaim_retired_index_tables"]()
    if model.frees_retired(model.admit_reclaim(sole, owner)):
        assert result == 2 and head[0] == 0 and not locked[0]
        prefix = ["try-sole"] if sole else ["try-sole", "test-owner"]
        assert events == prefix + ["detach", ("free", 100), ("free", 8),
                                   ("free", 200), ("free", 16)] + (["unlock"] if sole else [])
        assert env["pcc_gc_reclaim_retired_index_tables"]() == 0
    else:
        assert result == -1 and head[0] == 8
        assert events == ["try-sole", "test-owner"]


@pytest.mark.parametrize("target", ["x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
                                   "arm64-apple-darwin", "x86_64-pc-windows-msvc"])
def test_managed_probe_emitted_call_graph_has_no_stop_poll(tmp_path, target, monkeypatch):
    from pcc.frontends.python import owned_runtime_build, pipeline
    from pcc.ir.optimization.driver import optimize_ir
    from tests.owned_ir_validation import verify_ir_text
    from tests.python.test_owned_path_basename import function_body

    monkeypatch.setenv("PCC_WITH_THREADS", "1")
    source = extract.RUNTIME / "freestanding_gc_index_table.py"
    output = tmp_path / "index.ll"
    pipeline.compile_python(str(source), str(output), emit_llvm_only=True,
                            python_library=True, target_triple=target)
    text = output.read_text()
    assert verify_ir_text(text).triple == target
    # Each call in the complete leaf closure must be to the other two
    # guarded definitions. Reject indirect calls and every external helper.
    expected = {
        "pcc_gc_managed_pointer_index_seen": {"pcc_gc_index_py_seen"},
        "pcc_gc_index_py_seen": {"pcc_gc_index_py_hash_ptr"},
        "pcc_gc_index_py_hash_ptr": set(),
    }
    optimized = optimize_ir(text, owned_runtime_build.runtime_ir_passes(str(extract.RUNTIME.parent)))
    assert verify_ir_text(optimized).triple == target
    for ir, inlined in [(text, False), (optimized, True)]:
        for name, allowed in expected.items():
            body = function_body(ir, name)
            calls = [line for line in body.splitlines() if re.search(r"\b(call|invoke)\b", line)]
            callees = []
            for call in calls:
                m = re.search(r'@"?([\w.$]+)"?\(', call)
                assert m, (target, name, call)
                callees.append(m.group(1))
            possible = (allowed | {"pcc_gc_index_py_hash_ptr"}
                        if inlined and name == "pcc_gc_managed_pointer_index_seen" else allowed)
            assert set(callees) <= possible, (target, name, callees)
            if not inlined:
                assert set(callees) == allowed
            assert "pcc_thread_stop_requested" not in body
