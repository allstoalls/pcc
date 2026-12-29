"""C-extension counted hold classification, marker and terminal status."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_cext_terminal as projection

PROOF = Path(projection.__file__).parent


def test_source_binding():
    assert (PROOF/"cext_terminal_source.py").read_text()==projection.translate()


@pytest.mark.parametrize("file,old,new", [
    ("freestanding_gc_sweep_slots.py", "tag >= PY_TYPE_CEXT_TAG_BASE", "tag > PY_TYPE_CEXT_TAG_BASE"),
    ("freestanding_gc_sweep_slots.py", "pcc_gc_backend0_direct_dispose_tag(load_i32(child, 8)) != 0",
     "load_i32(child, 8) != abi_constant(\"object.type.class\")"),
    ("freestanding_gc_backend0_collector.py", "store_i8(marks, index, 1)", "store_i8(marks, index+1, 1)"),
    ("freestanding_gc_backend0_collector.py", "pcc_capi_cext_release_hold(obj) == 1",
     "pcc_capi_cext_release_hold(obj) != 0"),
    ("py_capi_cext_runtime.py", "ptr_eq(load_ptr(watch, 0), o) != 0",
     "ptr_eq(load_ptr(watch, 0), o) == 0"),
    ("py_capi_cext_runtime.py", "global_store_ptr(\"pcc_capi_cext_release_watch\", previous)",
     "global_store_ptr(\"pcc_capi_cext_release_watch\", record)"),
])
def test_changed_counted_hold_source_rejected(tmp_path,file,old,new):
    for name in ("freestanding_gc_tracking.py","freestanding_thread_kernel_pthread.py",
                 "freestanding_gc_backend0_collector.py","freestanding_gc_sweep_slots.py",
                 "py_capi_cext_runtime.py"):
        shutil.copy2(projection.ROOT/name,tmp_path/name)
    path=tmp_path/file
    s=path.read_text()
    assert old in s
    path.write_text(s.replace(old,new,1))
    with pytest.raises(ValueError):
        projection.translate(tmp_path)


def test_certificate(tmp_path):
    cert=tmp_path/"cext-hold.cert"
    for args in (
        ["-m","pcc.proof","export",str(cert),str(PROOF/"cext_terminal.py")],
        ["-m","pcc.proof.recheck",str(cert)],
    ):
        result=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],
              capture_output=True,text=True,timeout=300)
        assert result.returncode==0,(result.stdout,result.stderr)
