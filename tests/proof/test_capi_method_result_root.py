"""Managed foreign NEW results have a registered owning lane before unlock."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_capi_method_result_root as extract
from pcc.proof.capi_method_result_root_source import at_unlock,managed_slot,owner_slots
from pcc.proof.memory import At,Global,Link,Mem,Null,Gone

PROOF=Path(extract.__file__).parent

def test_source():
    assert extract.translate()==(PROOF/"capi_method_result_root_source.py").read_text()

@pytest.mark.parametrize("file,old,new",[
    ("py_capi_method_entry.py","pcc_thread_no_park_exit()\n    pcc_extension_lock_leave(entered)",
     "pcc_extension_lock_leave(entered)\n    pcc_thread_no_park_exit()"),
    ("py_capi_method_entry.py",'define_global_i32("pcc_capi_method_owned_map", 16)',
     'define_global_i32("pcc_capi_method_owned_map", 0)'),
    ("py_capi_method_call_runtime.py","ptr_add(slots, _METHOD_RESULT * 8), raw_result, defining_type",
     "ptr_add(slots, _METHOD_ARGS * 8), raw_result, defining_type"),
])
def test_changed_source_refused(tmp_path,file,old,new):
    for source in extract.ROOT.glob("*.py"):
        shutil.copy2(source,tmp_path/source.name)
    target=tmp_path/file
    text=target.read_text()
    assert old in text
    target.write_text(text.replace(old,new,1))
    with pytest.raises(ValueError):
        extract.translate(tmp_path,extract.POLICY)

def test_missing_no_poll_policy_refused(tmp_path):
    text=extract.POLICY.read_text()
    policy=tmp_path/"runtime_object_step.py"
    policy.write_text(text.replace('"py_capi_method_entry",','',1))
    with pytest.raises(ValueError):
        extract.translate(extract.ROOT,policy)

def test_result_lanes():
    m=Mem(lambda b:lambda o:Link(Null()) if b in (1,2) and o==0 else Gone(),lambda _:Gone(),10)
    managed=at_unlock(m,At(1,0),At(2,0),At(5,0),False)
    raw=at_unlock(m,At(1,0),At(2,0),Global(2),True)
    assert managed.heap(1)(0)==Link(At(5,0)) and managed.heap(2)(0)==Link(Null())
    assert raw.heap(1)(0)==Link(Null()) and raw.heap(2)(0)==Link(Global(2))
    assert managed_slot()==0 and owner_slots()==16

def test_independent(tmp_path):
    cert=tmp_path/"method-result-root.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_capi_method_result_root.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1200)
        assert result.returncode==0,(result.stdout,result.stderr)
