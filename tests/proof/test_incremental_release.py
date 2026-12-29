"""Actual incremental queue source and independent ownership certificate."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_incremental_release as projection

PROOF=Path(projection.__file__).parent


def test_actual_incremental_source():
    assert (PROOF/"incremental_release_source.py").read_text()==projection.translate()


@pytest.mark.parametrize("file,old,new",[
    ("freestanding_gc_backend0_incremental.py","        pcc_platform_abort()\n        return\n    store_ptr(cell, 8, obj)","        py_decref(obj)\n        return\n    store_ptr(cell, 8, obj)"),
    ("freestanding_gc_backend0_incremental.py",'atomic_cas_i64(\n            head_slot, 0, head, ptr_diff(cell, null()), "acq_rel", "acquire"','atomic_cas_i64(\n            head_slot, 0, head, ptr_diff(cell, null()), "relaxed", "relaxed"'),
    ("freestanding_gc_backend0_incremental.py","            or pcc_thread_owns_stopped_world() != 0):","            ):"),
    ("freestanding_gc_backend0_incremental.py",'atomic_rmw_i64("xchg", global_addr("pcc_gc_full_release_head"), 0, 0, "acq_rel")','atomic_load_i64(global_addr("pcc_gc_full_release_head"), 0, "acquire")'),
    ("freestanding_gc_backend0_incremental.py","        following = load_ptr(cell, 0)\n        py_decref(load_ptr(cell, 8))","        py_decref(load_ptr(cell, 8))\n        following = load_ptr(cell, 0)"),
    ("freestanding_gc_backend0_incremental.py",'atomic_rmw_i32("or", global_addr("pcc_gc_backend4_auto_step_pending"), 0, 1, "release")','atomic_store_i32(global_addr("pcc_gc_backend4_auto_step_pending"), 0, 1, "release")'),
])
def test_wrong_incremental_source_rejected(tmp_path,file,old,new):
    for name in (*projection.FILES,"freestanding_gc_state.py"):
        shutil.copy2(projection.ROOT/name,tmp_path/name)
    path=tmp_path/file
    s=path.read_text()
    assert old in s
    path.write_text(s.replace(old,new,1))
    with pytest.raises(ValueError):
        projection.translate(tmp_path)


def test_incremental_release_independent_certificate(tmp_path):
    cert=tmp_path/"incremental-release.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"incremental_release.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=300)
        assert result.returncode==0,(result.stdout,result.stderr)
