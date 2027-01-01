"""Verify source dispatch for scalar/empty leaves and ordinary slot layouts."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_core_slot_slices
from pcc.frontends.python.codegen.freestanding_abi_constants import ABI_CONSTANTS as ABI
from tests.python.runtime_body_model import load_functions

PROOF=Path(extract_core_slot_slices.__file__).parent
SOURCE=Path(extract_core_slot_slices.SOURCE)


def test_actual_leaf_slots_and_projection():
    assert extract_core_slot_slices.translate()==(PROOF/"core_slot_slices_source.py").read_text()
    types=("none","bool","int","float","str","complex","bytes","bytearray","cpy_handle",
           "thread_lock","thread_rlock","thread_event","thread_condition","thread_semaphore")
    for name in types:
        found=[]
        env=dict(abi_constant=ABI.__getitem__,load_i32=lambda p,o:ABI[f"object.type.{name}"],
                 ptr_is_null=lambda p:int(p==0),is_tagged_int=lambda p:0,
                 store_i64=lambda p,o,v:None,_visit_slot=lambda *args:found.append(args))
        load_functions(SOURCE,{"pcc_gc_visit_object_slots_slice","_has_no_pointer_slots"},env,local_helpers=False)
        assert env["_has_no_pointer_slots"](1000)==1
        assert env["pcc_gc_visit_object_slots_slice"](1000,0,1,2000,0,3000)==1
        assert found==[]


def test_independent_managed_layout_footprints(tmp_path):
    cert=tmp_path/"managed-layout-footprints.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_managed_layout_footprints.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1800)
        assert result.returncode==0,(result.stdout,result.stderr)
