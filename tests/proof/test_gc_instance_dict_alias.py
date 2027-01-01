"""The writable C API alias and post-stripe scanner gate share a boundary."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_instance_dict_alias as p

PROOF=Path(p.__file__).parent


def test_actual_alias_source():
    assert p.translate()==(PROOF/"gc_instance_dict_alias_source.py").read_text()


@pytest.mark.parametrize("file,old,new",[
    ("py_class.py",'pcc_container_lock(inst)\n    atomic_rmw_i32("or", inst, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_INSTANCE_DICT_EXPOSED, "release")',
     'atomic_rmw_i32("or", inst, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_INSTANCE_DICT_EXPOSED, "release")'),
    ("freestanding_gc_cycle_incremental.py","& PY_FLAG_INSTANCE_DICT_EXPOSED) != 0","& PY_FLAG_INSTANCE_DICT_EXPOSED) == 0"),
    ("py_capi_cext_runtime.py","return pcc_class_materialized_dict_slot(o)","return null()"),
])
def test_changed_source_rejected(tmp_path,file,old,new):
    for filename in (*p.PINS,"py_abi_constants.py"):
        shutil.copy2(p.ROOT/filename,tmp_path/filename)
    f=tmp_path/file
    text=f.read_text()
    assert old in text
    f.write_text(text.replace(old,new,1))
    with pytest.raises(ValueError):
        p.translate(tmp_path)


def test_independent_dict_alias(tmp_path):
    cert=tmp_path/"instance-alias.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_instance_dict_alias.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1200)
        assert result.returncode==0,(result.stdout,result.stderr)
