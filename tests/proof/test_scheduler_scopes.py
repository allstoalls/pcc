"""Actual scheduler-lock and cross-function IO lease scope verification."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_scheduler_scopes as projection

PROOF = Path(projection.__file__).parent


def test_source():
    assert (PROOF / "scheduler_scopes_source.py").read_text() == projection.translate()


@pytest.mark.parametrize("file,old,new", [
    ("py_virtual_thread_runtime.py", "_raw_queue_unlock(word)", "_raw_queue_unlock(queue)"),
    ("py_virtual_thread_runtime.py", "        _scheduler_unlock()\n        return -1",
     "        return -1"),
    ("py_asyncio_io_runtime.py", "    py_virtual_thread_io_resource_operation_end()\n    return result",
     "    return result"),
    ("freestanding_thread_kernel_pthread.py", "store_i64(state_slot, 0, state | 281474976710656)",
     "store_i64(state_slot, 0, state)"),
])
def test_broken_scopes_rejected(tmp_path,file,old,new):
    for p in projection.ROOT.glob("*.py"):
        shutil.copy2(p,tmp_path/p.name)
    p=tmp_path/file
    s=p.read_text()
    assert old in s
    p.write_text(s.replace(old,new,1))
    with pytest.raises(ValueError):
        projection.translate(tmp_path)


def test_independent_certificate(tmp_path):
    cert=tmp_path/"scheduler.cert"
    for args in (
        ["-m","pcc.proof","export",str(cert),str(PROOF/"scheduler_scopes.py")],
        ["-m","pcc.proof.recheck",str(cert)],
    ):
        result=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],
            capture_output=True,text=True,timeout=300)
        assert result.returncode==0,(result.stdout,result.stderr)
