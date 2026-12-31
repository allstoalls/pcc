"""Stable exact provenance decision and positive-only source guards."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_managed_provenance as source

PROOF=Path(source.__file__).parent
def test_current_source():
    assert source.translate()==(PROOF/"managed_provenance_source.py").read_text()

@pytest.mark.parametrize("file,function,old,new",[
    ("py_gc_backend.py","pcc_gc_pointer_is_managed","pcc_gc_granule_is_object_start(o) == 1","pcc_gc_granule_is_object_start(o) != 1"),
    ("py_gc_backend.py","pcc_gc_pointer_is_managed","pcc_gc_managed_pointer_index_seen(o) != 0","pcc_gc_managed_pointer_index_seen(o) == 0"),
    ("py_gc_backend.py","pcc_gc_pointer_is_managed","_object_graph_lock()","pass"),
    ("freestanding_gc_index_table.py","pcc_gc_managed_pointer_index_contains","if result >= 0:","if result < 0:"),
    ("freestanding_gc_index_table.py","pcc_gc_index_py_seen","if candidate == key_bits:","if candidate != key_bits:"),
    ("freestanding_gc_index_table.py","_object_index_record_find","== ptr_diff(obj, null())","!= ptr_diff(obj, null())"),
    ("freestanding_gc_index_table.py","pcc_gc_index_py_find_published","result * 16 + 8","result * 16"),
])
def test_wrong_provenance_rejected(tmp_path,file,function,old,new):
    for name in {name for name,_ in source.PINS}:shutil.copy2(source.ROOT/name,tmp_path/name)
    path=tmp_path/file
    first,part=path.read_text().split("def "+function+"(",1)
    assert old in part
    path.write_text(first+"def "+function+"("+part.replace(old,new,1))
    with pytest.raises(ValueError):source.translate(tmp_path)

def test_independent(tmp_path):
    cert=tmp_path/"managed-provenance.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(cert),
        str(PROOF/"managed_provenance_indexes.py")],check=True,timeout=900)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(cert)],check=True,timeout=900)
