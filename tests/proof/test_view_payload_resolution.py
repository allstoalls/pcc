"""Source-bound actual native payload identity and storage classifier proof."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_view_payload_lookup as lookup
from pcc.proof import extract_view_payload_classifiers as classifiers

PROOF=Path(__file__).resolve().parents[2]/"pcc"/"proof"

def test_current_source():
    assert lookup.translate()==(PROOF/"view_payload_lookup_source.py").read_text()
    assert classifiers.translate()==(PROOF/"view_payload_classifiers_source.py").read_text()

@pytest.mark.parametrize("file,name,old,new",[
    ("py_class.py","_instance_builtin_payload_slot",
     "_instance_storage_slot_count(cls) <= count","_instance_storage_slot_count(cls) < count"),
    ("py_class.py","_instance_builtin_payload_slot",
     "PYINSTANCEOBJECT_FIELDS_OFFSET + count * C_POINTER_SIZE","PYINSTANCEOBJECT_FIELDS_OFFSET + (count-1) * C_POINTER_SIZE"),
    ("py_class.py","_ptr_can_have_header",
     "pcc_gc_pointer_is_managed(o) != 0","pcc_gc_pointer_is_managed(o) == 0"),
    ("py_class.py","_ptr_is_instance","tag < PY_TYPE_USER_CLASS_START","tag > PY_TYPE_USER_CLASS_START"),
    ("py_capi_type_runtime.py","pcc_capi_is_cext_type_tag","offset >= 0","offset > 0"),
    ("py_class.py","py_bytearray_payload",
     "load_i32(payload, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_BYTEARRAY",
     "load_i32(payload, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_BYTES"),
])
def test_changed_source_rejected(tmp_path,file,name,old,new):
    files=set(lookup.scalar.retirement.PINS)|{"py_abi_constants.py"}|{f for f,_ in classifiers.PINS}
    for filename in files:shutil.copy2(lookup.ROOT/filename,tmp_path/filename)
    path=tmp_path/file
    first,part=path.read_text().split("def "+name+"(",1)
    assert old in part
    path.write_text(first+"def "+name+"("+part.replace(old,new,1))
    with pytest.raises(ValueError):classifiers.translate(tmp_path)

def test_independent(tmp_path):
    cert=tmp_path/"payload-resolution.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(cert),
        str(PROOF/"view_payload_resolution.py")],check=True,timeout=900)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(cert)],check=True,timeout=900)
