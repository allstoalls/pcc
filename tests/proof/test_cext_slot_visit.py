"""Source-bound extension slot ABI and the counted-edge omission theorem."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_cext_slot_visit as extract

PROOF=Path(extract.__file__).parent

def test_projection_current():
    assert extract.translate()==(PROOF/"cext_slot_visit_source.py").read_text()

@pytest.mark.parametrize("file,old,new",[
    ("py_capi_visit_runtime.py",'load_ptr(visit_ctx, 0), slot, role, load_ptr(visit_ctx, 8)',
     'load_ptr(visit_ctx, 0), obj, role, load_ptr(visit_ctx, 8)'),
    ("py_capi_visit_runtime.py",'role: int = 1','role: int = 2'),
    ("py_capi_visit_runtime.py",'role = 2','role = 1'),
    ("py_capi_visit_runtime.py",'store_ptr(visit_ctx, 24, o)','store_ptr(visit_ctx, 24, type_obj)'),
    ("freestanding_gc_sweep_slots.py","if role != 1:  # only owned references are cleared/decref'd",
     "if role == 3:  # only owned references are cleared/decref'd"),
])
def test_changed_slot_or_role_refused(tmp_path,file,old,new):
    for p in extract.ROOT.glob("*.py"):
        if p.name!=file:
            (tmp_path/p.name).symlink_to(p)
    text=(extract.ROOT/file).read_text()
    assert old in text
    (tmp_path/file).write_text(text.replace(old,new,1))
    with pytest.raises(ValueError,match="unsupported extension"):
        extract.translate(tmp_path)


def test_pointer_slot_macro_refused_if_replaced_by_value(tmp_path):
    path=tmp_path/"Python.h"
    old=extract.HEADER.read_text()
    path.write_text(old.replace("pcc_capi_visit_slot(_pcc_slot, visit, arg)","visit(*_pcc_slot, arg)"))
    with pytest.raises(ValueError,match="Py_VISIT"):
        extract.translate(header=path)


def test_independent_certificate(tmp_path):
    cert=tmp_path/"cext-slot-visit.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"cext_slot_visit.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        r=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=600)
        assert r.returncode==0,(r.stdout,r.stderr)
