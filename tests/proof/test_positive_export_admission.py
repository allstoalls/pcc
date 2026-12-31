"""Bind the positive-export admission loop and its exact row semantics."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_positive_export_admission as source

PROOF=Path(source.__file__).parent

def test_current_source():
    assert source.translate()==(PROOF/"positive_export_admission_source.py").read_text()

@pytest.mark.parametrize("name,function,old,new",[
    ("py_memoryview_runtime.py","pcc_memoryview_gc_has_exports",
      '"acquire") > 0','"acquire") >= 0'),
    ("freestanding_gc_cycle_collector.py","_retain_exported_views",
      "result = -1","result = 1"),
    ("freestanding_gc_cycle_collector.py","_retain_exported_views",
      "pcc_gc_cycle_mark_reachable(obj)","pass"),
    ("freestanding_gc_cycle_collector.py","_retain_exported_views",
      "(load_i32(node, 16) & _SUBSET_REACHABLE) == 0","(load_i32(node, 16) & _SUBSET_REACHABLE) != 0"),
])
def test_source_mutation_rejected(tmp_path,name,function,old,new):
    for filename in set(source.retirement.PINS)|{"py_abi_constants.py"}:
        shutil.copy2(source.ROOT/filename,tmp_path/filename)
    path=tmp_path/name
    text=path.read_text()
    first,part=text.split("def "+function+"(",1)
    assert old in part
    path.write_text(first+"def "+function+"("+part.replace(old,new,1))
    with pytest.raises(ValueError):source.translate(tmp_path)

def test_independent(tmp_path):
    cert=tmp_path/"admission.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(cert),
        str(PROOF/"positive_export_admission.py")],check=True,timeout=300)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(cert)],check=True,timeout=300)
