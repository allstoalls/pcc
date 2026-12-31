"""The private linked close reservation and its owned graph slot."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_file_linked_io as extract

PROOF=Path(extract.__file__).parent

def test_source():
    assert extract.translate()==(PROOF/"file_linked_io_source.py").read_text()

def test_independent(tmp_path):
    cert=tmp_path/"file-linked-io.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(cert),
                    str(PROOF/"file_linked_io.py")],check=True,timeout=240)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(cert)],check=True,timeout=240)

@pytest.mark.parametrize("file,old,new",[
    ("runtime/py/py_file.py","pcc_gc_store_ptr(current, ptr_add(current, _FILE_IO_LINKED), wrapper)",
                             "store_ptr(current, _FILE_IO_LINKED, wrapper)"),
    ("runtime/py/py_file.py","next_mode: int = _FILE_LINKED_PENDING if busy != 0 else _FILE_LINKED_CLOSING",
                             "next_mode: int = _FILE_LINKED_CLOSING"),
    ("runtime/py/py_file.py","load_i64(current, _FILE_IO_CLOSE_OWNER) != identity",
                             "False"),
    ("runtime/py/py_file.py","_file_foreign_call(lower, cstr(\"_native_gc_close\"), 0, null(), null())",
                             "_file_foreign_call(lower, cstr(\"close\"), 0, null(), null())"),
    ("runtime/py/py_file.py","py_decref(wrapper)\n            index = index + 1",
                             "index = index + 1"),
    ("runtime/py/py_file_layers.py","elif ptr_is_null(lower) != 0 and pending != 0:",
                                   "elif False:"),
    ("runtime/py/freestanding_gc_object_slots.py","_visit_slot(o, 72, 1, visitor, context)\n        return 1",
                                                 "return 1"),
    ("runtime/py/py_obj_dealloc.py","py_decref(pcc_gc_load_ptr(o, ptr_add(o, 72)))\n    pcc_gc_free_object_memory(o)",
                                  "pcc_gc_free_object_memory(o)"),
    ("stdlib/_io.py","return _native_linked_close(self._buffer, self)","return self.close()"),
    ("stdlib/_io.py","text._native_gc_owner = True","text._native_gc_owner = False"),
    ("stdlib/_io.py","self._native_gc_owner = False\n        self._buffer = buffer","self._native_gc_owner = True\n        self._buffer = buffer"),
    ("stdlib/_io.py","_native_gc_owner = False","_native_gc_owner = True"),
    ("stdlib/_io.py","if native_gc:\n                self._native_gc_close()","if False:\n                self._native_gc_close()"),
    ("stdlib/_io.py","_IOBase._finalize_close(self, self._native_gc_owner)","_IOBase._finalize_close(self, False)"),
])
def test_drift_rejected(tmp_path,file,old,new):
    for name in extract.PINS:
        p=tmp_path/name
        p.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(extract.ROOT/name,p)
    p=tmp_path/file
    text=p.read_text()
    assert old in text
    p.write_text(text.replace(old,new,1))
    with pytest.raises(ValueError):
        extract.translate(tmp_path)
