"""A live registered type token is distinct from the None singleton."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_capi_type_weakref_admission as extract
from pcc.proof.capi_type_weakref_admission_source import admits_zero_tag

PROOF=Path(extract.__file__).parent

def test_source():
    assert extract.translate()==(PROOF/"capi_type_weakref_admission_source.py").read_text()

@pytest.mark.parametrize("old,new",[
    ('tag == PY_TYPE_NONE and not ptr_eq(target, global_load_ptr("py_None"))','tag == PY_TYPE_NONE'),
    ("if pcc_capi_is_type_object_value(target) != 0:","if True:"),
    ("if is_tagged_int(target) != 0:","if False:"),
])
def test_changed_source_refused(tmp_path,old,new):
    for p in extract.ROOT.glob("*.py"):
        shutil.copy2(p,tmp_path/p.name)
    p=tmp_path/"py_weakref.py"
    text=p.read_text()
    assert old in text
    p.write_text(text.replace(old,new))
    with pytest.raises(ValueError):
        extract.translate(tmp_path)

def test_admission_cases():
    assert admits_zero_tag(False,False,False,False,True)
    assert not admits_zero_tag(False,True,False,False,True)
    assert not admits_zero_tag(True,False,False,False,True)
    assert not admits_zero_tag(False,False,False,False,False)

def test_independent(tmp_path):
    cert=tmp_path/"weakref-type.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"capi_type_weakref_admission.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=600)
        assert result.returncode==0,(result.stdout,result.stderr)
