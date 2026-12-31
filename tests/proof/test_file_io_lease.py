"""Source-bound active native FILE close deferral and proof certificate."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_file_io_lease as extract

PROOF=Path(extract.__file__).parent

def test_source():
    assert extract.translate()==(PROOF/"file_io_lease_source.py").read_text()

def test_independent(tmp_path):
    cert=tmp_path/"file-io-lease.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(cert),
                    str(PROOF/"file_io_lease.py")],check=True,timeout=240)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(cert)],check=True,timeout=240)

@pytest.mark.parametrize("file,old,new",[
    ("py_file.py","report == _FILE_GC_CLOSE and load_i32(file, _FILE_IO_ACTIVE) != 0",
                  "False"),
    ("py_file.py","store_i32(file, _FILE_IO_CLOSE_PENDING, 1)",
                  "store_i32(file, _FILE_IO_CLOSE_PENDING, 0)"),
    ("py_file.py","if mode != 0 and (mode != _FILE_LINKED_CLOSING or identity == 0","if False and (mode != _FILE_LINKED_CLOSING or identity == 0"),
    ("py_file.py","store_i32(current, _FILE_IO_ACTIVE, active + 1)",
                  "store_i32(current, _FILE_IO_ACTIVE, active)"),
    ("py_file.py","active: int = load_i32(file, _FILE_IO_ACTIVE) - 1",
                  "active: int = load_i32(file, _FILE_IO_ACTIVE)"),
    ("py_file.py","if active == 0 and (mode == 1 or mode == _FILE_LINKED_PENDING):",
                  "if mode == 1 or mode == _FILE_LINKED_PENDING:"),
    ("py_file.py","pcc_gc_store_root(ptr_add(leases, count * _FILE_BYTES), current)",
                  "store_ptr(leases, count * _FILE_BYTES, current)"),
    ("py_file.py","_file_io_leave(io_leases)","pass"),
    ("py_file.py","_file_close(file, _FILE_GC_CLOSE)\n    py_err_report_unraisable",
                  "_file_close(file, 1)\n    py_err_report_unraisable"),
    ("py_file_layers.py","_FILE_SIZE = 96","_FILE_SIZE = 80"),
])
def test_changed_source_is_rejected(tmp_path,file,old,new):
    for name in extract.PINS:
        shutil.copy2(extract.ROOT/name,tmp_path/name)
    p=tmp_path/file
    s=p.read_text()
    assert old in s
    p.write_text(s.replace(old,new,1))
    with pytest.raises(ValueError):
        extract.translate(tmp_path)

def test_unaccounted_file_constructor_is_refused(tmp_path):
    for name in extract.PINS:
        shutil.copy2(extract.ROOT/name,tmp_path/name)
    (tmp_path/"extra.py").write_text("def extra():\n    return pcc_gc_alloc(72,PY_TYPE_FILE,0)\n")
    with pytest.raises(ValueError,match="unaccounted FILE allocation"):
        extract.translate(tmp_path)

def test_unaccounted_direct_io_caller_is_refused(tmp_path):
    for name in extract.PINS:
        shutil.copy2(extract.ROOT/name,tmp_path/name)
    (tmp_path/"extra.py").write_text("def extra(file):\n    return pcc_file_read_all(file)\n")
    with pytest.raises(ValueError,match="unaccounted direct FILE I/O helper caller"):
        extract.translate(tmp_path)
