"""Bind v1 described field exclusion to the actual native scanner and writers."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_described_writer as extract
from pcc.proof import extract_gc_scan_boundary as scan

PROOF=Path(extract.__file__).parent

def test_source():
    assert extract.translate()==(PROOF/"described_writer_source.py").read_text()

def test_independent(tmp_path):
    cert=tmp_path/"described-writer.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(cert),
                    str(PROOF/"described_writer.py")],check=True,timeout=240)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(cert)],check=True,timeout=240)

@pytest.mark.parametrize("file,old,new",[
    ("freestanding_gc_cycle_incremental.py",'or tag == abi_constant("object.type.described_layout")',''),
    ("py_obj.py","if _fields_lock_themselves() != 0 and _gc0_owner_fast_path() != 0:","if False:"),
    ("py_obj.py","        pcc_container_lock(owner)\n        if ptr_is_null(load_ptr(slot, 0)) != 0:",
                 "        if ptr_is_null(load_ptr(slot, 0)) != 0:"),
    ("freestanding_linux_threads.py",'store_i32(global_addr("pcc_counts_alone"), 0, 0)',
                                     'store_i32(global_addr("pcc_counts_alone"), 0, 1)'),
    ("freestanding_gc_cycle_incremental.py",'if load_i32(global_addr("pcc_gc_list_container_mode"), 0) == 0:',"if False:"),
])
def test_source_drift(tmp_path,file,old,new):
    root=tmp_path/"py"
    root.mkdir()
    for name in set(extract.PINS)|set(scan.PINS)|{"py_abi_constants.py"}:
        shutil.copy2(extract.ROOT/name,root/name)
    (tmp_path/"include").mkdir()
    shutil.copy2(extract.ROOT.parent/"include/py_runtime.h",tmp_path/"include/py_runtime.h")
    p=root/file
    s=p.read_text()
    assert old in s
    p.write_text(s.replace(old,new,1))
    with pytest.raises(ValueError):
        extract.translate(root)
