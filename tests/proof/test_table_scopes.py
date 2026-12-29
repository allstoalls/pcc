"""Direct table callers and paired snapshot/permanent source ownership."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_table_scopes as projection

PROOF=Path(projection.__file__).parent


def test_actual_table_scope_census():
    assert (PROOF/"table_scopes_source.py").read_text()==projection.translate()


@pytest.mark.parametrize("file,old,new",[
    ("py_obj_gc.py","    finally:\n        _tracked_snapshot_leave(ownership)","    finally:\n        pass"),
    ("py_obj_gc.py","        pcc_gc_default_table_unlock()\n        if owns_world != 0:","        if owns_world != 0:"),
    ("freestanding_gc_permanent.py","    _leave(owned)\n    return count","    _leave(0)\n    return count"),
    ("freestanding_gc_tracking.py","        index = index + 1\n    pcc_gc_default_table_unlock()","        index = index + 1"),
    ("freestanding_gc_backend0_incremental.py","    pcc_gc_default_table_unlock()\n    stopped:","    stopped:"),
])
def test_wrong_direct_table_scope_refused(tmp_path,file,old,new):
    for path in projection.ROOT.glob("*.py"):
        if path.name==file:
            shutil.copy2(path,tmp_path/path.name)
        else:
            (tmp_path/path.name).symlink_to(path)
    target=tmp_path/file
    s=target.read_text()
    assert old in s
    target.write_text(s.replace(old,new,1))
    with pytest.raises(ValueError):
        projection.translate(tmp_path)


def test_independent_direct_table_certificate(tmp_path):
    cert=tmp_path/"direct-table.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"table_scopes.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=300)
        assert result.returncode==0,(result.stdout,result.stderr)
