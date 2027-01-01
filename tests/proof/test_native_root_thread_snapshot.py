"""Source-cut and physical roster bridge regressions."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_native_root_thread_snapshot as extract
from tests.python.runtime_body_model import load_functions

PROOF=Path(extract.__file__).parent


def test_native_roster_source_projection():
    extract.validate()


def test_actual_thread_frames_and_local_rosters_order():
    mem={}
    # Two stable live thread records, each owning an arena and one explicit frame.
    for record,next_record,owner,arena,owned,borrowed,explicit in [
        (100,200,1,1000,2000,3000,4000),(200,0,2,5000,6000,7000,8000)]:
        mem.update({(record,0):next_record,(record,8):owner,(record,72):arena,
            (record,208):explicit,(arena,48):owner,(arena,16):owned,
            (owned,0):borrowed,(owned,16):1,(owned,32):owner,(owned,48):2,
            (borrowed,0):0,(borrowed,16):1,(borrowed,32):owner,(borrowed,48):-1,
            (explicit,0):0,(explicit,32):owner})
    env=dict(load_ptr=lambda p,o:mem.get((p,o),0),load_i64=lambda p,o:mem.get((p,o),0),
             store_ptr=lambda p,o,v:mem.__setitem__((p,o),v),
             store_i64=lambda p,o,v:mem.__setitem__((p,o),v),
             ptr_is_null=lambda p:int(p==0),null=lambda:0,
             global_load_ptr=lambda n:100,pcc_thread_owns_stopped_world=lambda:1,
             pcc_platform_abort=lambda: (_ for _ in ()).throw(AssertionError("unexpected abort")),
             call_void_ptr2=lambda fn,p,ctx:fn(p,ctx),_THREAD_LOCAL_ROOT_ARENA=72,
             _THREAD_NATIVE_FRAME_HEAD=208,_NATIVE_FRAME_OWNER=32,_NATIVE_FRAME_PREVIOUS=0)
    load_functions(extract.ROOT/"freestanding_gc_frame_registry.py",{"pcc_gc_local_frame_visit_stopped"},env)
    load_functions(extract.ROOT/"freestanding_thread_kernel_pthread.py",{"pcc_thread_visit_native_root_frames"},env)
    order=[]
    assert env["pcc_thread_visit_native_root_frames"](lambda p,_:order.append(p),0)==6
    assert order==[2000,4000,3000,6000,8000,7000]


def test_actual_native_range_visitor_counts_borrowed_and_owned_slots():
    frame=100;table=1000;context=200
    mem={(frame,8):table,(frame,16):3,(table,0):5000,(table,8):2,
        (table+16,0):6000,(table+16,8):-3,(table+32,0):0,(table+32,8):8}
    seen=[]
    env=dict(load_ptr=lambda p,o:mem.get((p,o),0),load_i64=lambda p,o:mem.get((p,o),0),
             store_i64=lambda p,o,v:mem.__setitem__((p,o),v),ptr_add=lambda p,o:p+o,
             ptr_is_null=lambda p:int(p==0),null=lambda:0,
             pcc_gc_cycle_mark_root_slot=lambda p,o:seen.append((p,o)),
             _NATIVE_FRAME_RANGES=8,_NATIVE_FRAME_USED=16,_NATIVE_RANGE_BYTES=16)
    load_functions(extract.ROOT/"freestanding_gc_mapped_roots.py",{"pcc_gc_visit_one_native_root_frame"},env)
    env["pcc_gc_visit_one_native_root_frame"](frame,context)
    assert seen==[(5000,0),(5000,8),(6000,0),(6000,8),(6000,16)]
    assert mem[(context,0)]==5


def test_independent_native_roster_certificate(tmp_path):
    cert=tmp_path/"native-root-roster.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"native_root_thread_snapshot.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
