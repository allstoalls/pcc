"""Exact conditional final memoryview preparation and selection."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_final_view_prepare as source
from pcc.proof import extract_view_prepare_scalar as scalar_source

PROOF=Path(source.__file__).parent

def test_current_source():
    assert source.translate()==(PROOF/"final_view_prepare_source.py").read_text()

@pytest.mark.parametrize("old,new",[
    ("if admitted == 0:", "if admitted == 1:"),
    ("if admitted < 0:", "if admitted <= 0:"),
    ("_rearm_raw_weak_candidates(unreachable, count)", "pass"),
    ("pcc_memoryview_gc_prepare_clear(obj)", "pass"),
    ("(load_i32(node, 16) & _SUBSET_REACHABLE) == 0",
     "(load_i32(node, 16) & _SUBSET_REACHABLE) != 0"),
])
def test_wrong_final_selection_rejected(tmp_path,old,new):
    for filename in set(source.retirement.PINS)|{"py_abi_constants.py"}:
        shutil.copy2(source.ROOT/filename,tmp_path/filename)
    path=tmp_path/"freestanding_gc_cycle_collector.py"
    text=path.read_text()
    first,part=text.split("def _prepare_memoryview_exports(",1)
    assert old in part
    path.write_text(first+"def _prepare_memoryview_exports("+part.replace(old,new,1))
    with pytest.raises(ValueError):source.translate(tmp_path)

def test_current_scalar_source():
    assert scalar_source.translate()==(PROOF/"view_prepare_scalar_source.py").read_text()

@pytest.mark.parametrize("filename,function,old,new",[
    ("py_obj.py","pcc_gc_load_ptr","return load_ptr(slot, 0)","return load_ptr(slot, 8)"),
    ("py_memoryview_runtime.py","_tag","return load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)","return 18"),
    ("py_memoryview_runtime.py","pcc_memoryview_gc_prepare_clear",
     "store_i64(storage, PYBYTEARRAYOBJECT_EXPORTS_OFFSET, exports - 1)",
     "store_i64(storage, PYBYTEARRAYOBJECT_EXPORTS_OFFSET, exports - 2)"),
])
def test_scalar_source_mutation_rejected(tmp_path,filename,function,old,new):
    for name in set(scalar_source.retirement.PINS)|{"py_abi_constants.py"}:
        shutil.copy2(scalar_source.ROOT/name,tmp_path/name)
    path=tmp_path/filename
    first,part=path.read_text().split("def "+function+"(",1)
    assert old in part
    path.write_text(first+"def "+function+"("+part.replace(old,new,1))
    with pytest.raises(ValueError):scalar_source.translate(tmp_path)

def test_independent(tmp_path):
    certificate=tmp_path/"final-view-prepare.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(certificate),
        str(PROOF/"final_view_prepare.py"),str(PROOF/"final_view_selection.py"),
        str(PROOF/"final_view_control.py"),str(PROOF/"gc_final_view_private_array_frame.py")],check=True,timeout=900)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(certificate)],check=True,timeout=900)
