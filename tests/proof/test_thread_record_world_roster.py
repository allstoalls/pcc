"""Source linkage and independent world/record roster proof."""
from pathlib import Path
import ast
import subprocess
import sys
from pcc.proof import extract_thread_record_world_roster as extract
from tests.python.runtime_body_model import load_functions

PROOF=Path(extract.__file__).parent


def test_actual_world_record_projection():
    assert extract.validate()


def test_actual_record_middle_head_tail_removal():
    constants={}
    for node in ast.parse(extract.SOURCE.read_text()).body:
        if isinstance(node,ast.AnnAssign) and isinstance(node.target,ast.Name) and isinstance(node.value,ast.Constant):
            constants[node.target.id]=node.value.value
    mem={};glob={};allocated=[];freed=[]
    def malloc(size):
        addr=1000*(len(allocated)+1)
        allocated.append(addr)
        return addr
    env=dict(constants,load_ptr=lambda p,o:mem.get((p,o),0),
             load_i64=lambda p,o:mem.get((p,o),0),store_ptr=lambda p,o,v:mem.__setitem__((p,o),v),
             store_i64=lambda p,o,v:mem.__setitem__((p,o),v),
             global_load_ptr=lambda n:glob.get(n,0),global_store_ptr=lambda n,v:glob.__setitem__(n,v),
             null=lambda:0,ptr_is_null=lambda p:int(p==0),ptr_to_int=lambda p:p,
             malloc=malloc,free=lambda p:freed.append(p),_outermost_frame_pointer=lambda:0,
             pcc_system_thread_identity=lambda:0,py_frame_top_address=lambda:0,
             pcc_platform_abort=lambda: (_ for _ in ()).throw(AssertionError("unexpected abort")),
             pcc_gc_local_frame_destroy=lambda _:None)
    load_functions(extract.SOURCE,{"_thread_record_link","_thread_record_unlink"},env)
    def roster():
        result=[];node=glob.get("pcc_thread_records_head_py",0)
        while node:
            assert node not in freed and len(result)<4
            result.append(mem[(node,8)])
            node=mem.get((node,0),0)
        return result
    for tid in (1,2,3):
        env["_thread_record_link"](tid)
    assert roster()==[3,2,1]
    for target,expected in ((1,[3,1]),(2,[1]),(0,[])):
        # Remove id 2, then 3, then 1: exact middle/head/tail.
        glob["pcc_tls_thread_record_py"]=allocated[target]
        env["_thread_record_unlink"]()
        assert roster()==expected
    assert sorted(p for p in freed if p)==allocated


def test_independent_thread_record_roster(tmp_path):
    cert=tmp_path/"thread-record-roster.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"thread_record_native_root_bridge.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
