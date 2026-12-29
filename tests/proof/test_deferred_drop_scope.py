"""Actual last-owner gates, TLS scope, queue order and counted refinement."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_deferred_drop_scope as projection

PROOF = Path(projection.__file__).parent


def test_source():
    assert (PROOF/"deferred_drop_scope_source.py").read_text()==projection.translate()


@pytest.mark.parametrize("file,old,new",[
    ("freestanding_gc_backend0_collector.py","        _close_deferred_drops(deferred_drops)\n        table_depth:",
     "        table_depth:"),
    ("freestanding_gc_backend0_collector.py","        store_ptr(tail, 0, cell)","        store_ptr(tail, 0, null())"),
    ("freestanding_gc_backend0_collector.py","        py_decref(load_ptr(cell, 8))","        py_incref(load_ptr(cell, 8))"),
    ("py_obj.py","if pre_rc == 1 and _defer_collector_last_owner(o) != 0:",
     "if pre_rc == 2 and _defer_collector_last_owner(o) != 0:"),
    ("py_obj.py","or pcc_thread_owns_stopped_world() != 0:\n        return\n    pending = global_addr",
     ":\n        return\n    pending = global_addr"),
])
def test_bad_terminal_scope_rejected(tmp_path,file,old,new):
    for name in ("py_obj.py","freestanding_gc_backend0_collector.py","freestanding_gc_tracking.py",
                 "freestanding_thread_kernel_pthread.py"):
        shutil.copy2(projection.ROOT/name,tmp_path/name)
    p=tmp_path/file
    s=p.read_text()
    assert old in s
    p.write_text(s.replace(old,new,1))
    with pytest.raises(ValueError):
        projection.translate(tmp_path)


def test_independent_certificate(tmp_path):
    cert=tmp_path/"deferred-drops.cert"
    for args in (
        ["-m","pcc.proof","export",str(cert),str(PROOF/"deferred_drop_scope.py")],
        ["-m","pcc.proof.recheck",str(cert)],
    ):
        result=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],
            capture_output=True,text=True,timeout=300)
        assert result.returncode==0,(result.stdout,result.stderr)
