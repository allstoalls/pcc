"""Trace the actual managed-dictionary word and reject changed ownership cuts."""
from pathlib import Path
import ast
import subprocess
import sys

import pytest
from pcc.proof import extract_cext_managed_dict as extract

PROOF=Path(extract.__file__).parent


def test_current_managed_dictionary_source():
    assert extract.translate()==(PROOF/"cext_managed_dict_source.py").read_text()


@pytest.mark.parametrize("file,name,old,new",[
    ("py_capi_cext_runtime.py","pcc_capi_object_dict_slot","dictoffset + 8","dictoffset + 4"),
    ("py_capi_type_runtime.py","_subtype_dict_slot","& _MANAGED_DICT) != 0","& _MANAGED_DICT) == 0"),
    ("py_capi_cext_runtime.py","PyObject_ClearManagedDict","pcc_gc_store_ptr(o, slot, null())","pcc_gc_store_ptr(o, slot, o)"),
    ("py_obj.py","pcc_gc_store_ptr","py_decref(old)","py_decref(value)"),
])
def test_reject_changed_managed_dict_source(tmp_path,file,name,old,new):
    for source in extract.PINS:
        (tmp_path/source).write_text((extract.ROOT/source).read_text())
    path=tmp_path/file
    lines=path.read_text().splitlines(keepends=True)
    node=next(n for n in ast.parse("".join(lines)).body if isinstance(n,ast.FunctionDef) and n.name==name)
    start=node.lineno-1
    body="".join(lines[start:node.end_lineno])
    assert old in body
    path.write_text("".join(lines[:start])+body.replace(old,new,1)+"".join(lines[node.end_lineno:]))
    with pytest.raises(ValueError,match="unsupported managed dictionary source"):
        extract.translate(tmp_path)


def test_independent_managed_dictionary(tmp_path):
    cert=tmp_path/"managed-dictionary.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"cext_managed_dict.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*args],capture_output=True,text=True,timeout=900)
        assert result.returncode==0,(result.stdout,result.stderr)
