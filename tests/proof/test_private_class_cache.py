"""Actual cache publication cannot expose a demotable immortal candidate."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_private_class_cache as p

PROOF=Path(p.__file__).parent


def test_source_private_creation_and_publication():
    assert p.translate()==(PROOF/"private_class_cache_source.py").read_text()


@pytest.mark.parametrize("file,old,new",[
    ("py_class_create.py","if private == 0:","if True:"),
    ("py_compiled_module_runtime.py","pcc_py_gc_minor_graph_lock()\n    if atomic_load_i64(cache","if atomic_load_i64(cache"),
    ("py_exc_table.py",'atomic_store_i64(cache, off, ptr_to_int(cls), "release")',
     'atomic_store_i64(cache, off, ptr_to_int(cls), "relaxed")'),
    ("py_exc_traceback.py","pcc_class_publish_cache_candidate(cls) != 0","False"),
])
def test_actual_guard_drift_refused(tmp_path,file,old,new):
    for path in p.ROOT.glob("*.py"):
        shutil.copy2(path,tmp_path/path.name)
    src=tmp_path/file
    text=src.read_text()
    assert old in text
    src.write_text(text.replace(old,new,1))
    with pytest.raises(ValueError):
        p.translate(tmp_path)


def test_independent_private_cache_representation(tmp_path):
    cert=tmp_path/"private-cache.cert"
    for cmd in (["-m","pcc.proof","export",str(cert),str(PROOF/"private_class_cache.py")],
                ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*cmd],capture_output=True,text=True,timeout=1200)
        assert result.returncode==0,(result.stdout,result.stderr)
