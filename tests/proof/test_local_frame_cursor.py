"""Actual local arena nested walk and independent cursor certificate."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract_local_frame_cursor as extract
from tests.python.runtime_body_model import load_functions

PROOF=Path(extract.__file__).parent
SOURCE=extract.ROOT/"freestanding_gc_frame_registry.py"


def test_projection():
    assert extract.translate()==(PROOF/"local_frame_cursor_source.py").read_text()


def test_actual_nested_walk_defers_removed_next_entry():
    arena=100;first=1000;second=2000;free=3000
    slots_a=101;slots_b=102;slots_c=103
    owner=7
    mem={(arena,16):first,(arena,24):2,(arena,8):free,(arena,48):owner,
         (first,0):second,(first,16):1,(first,32):owner,(first,40):slots_a,(first,48):1,
         (second,0):0,(second,16):1,(second,32):owner,(second,40):slots_b,(second,48):1,
         (free,72):0}
    observed=[];nested=[]
    def load(p,o):return mem.get((p,o),0)
    def write(p,o,v):mem[(p,o)]=v
    def zero(p,value,size):
        assert value==0
        for offset in range(0,size,8):write(p,offset,0)
    env=dict(load_ptr=load,load_i64=load,store_ptr=write,store_i64=write,
             ptr_is_null=lambda p:int(p==0),null=lambda:0,ptr_eq=lambda a,b:int(a==b),
             ptr_add=lambda p,o:p+o,memset=zero,
             pcc_thread_is_running=lambda:1,pcc_thread_no_park_depth=lambda:1,
             pcc_thread_owns_stopped_world=lambda:1,pcc_thread_local_root_arena_get=lambda:arena,
             pcc_gc_root_map_is_borrowed=lambda _:0,
             pcc_platform_abort=lambda: (_ for _ in ()).throw(AssertionError("unexpected abort")),
             call_void_ptr2=lambda fn,p,ctx:fn(p,ctx),_LOCAL_ENTRY_BYTES=80)
    load_functions(SOURCE,{"pcc_gc_local_frame_take","pcc_gc_local_frame_enter",
          "pcc_gc_local_frame_leave","pcc_gc_local_frame_visit_stopped"},env)
    def outer(entry,_):
        observed.append(entry)
        assert entry==first
        assert env["pcc_gc_local_frame_leave"](slots_b,0)==1
        assert load(second,0)==0 and load(second,16)==0 and load(second,48)==0
        assert load(arena,40)==second and load(arena,8)==free and load(arena,32)==1
        assert env["pcc_gc_local_frame_enter"](500,slots_c,1,0,1)==1
        assert load(arena,16)==free and load(free,40)==slots_c
        assert env["pcc_gc_local_frame_visit_stopped"](arena,lambda e,_:nested.append(e),0,0)==2
        assert load(arena,32)==1 and load(arena,40)==second and load(arena,8)==0
    assert env["pcc_gc_local_frame_visit_stopped"](arena,outer,0,0)==1
    assert observed==[first] and nested==[free,first]
    assert load(arena,32)==0 and load(arena,40)==0 and load(arena,8)==second
    assert env["pcc_gc_local_frame_take"](arena)==second


def test_independent_cursor_certificate(tmp_path):
    cert=tmp_path/"local-frame-cursor.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"local_frame_cursor.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=180)
        assert result.returncode==0,(result.stdout,result.stderr)


def test_actual_signed_root_frame_selection():
    arena=100
    entries=(1000,2000,3000,4000)
    mem={(arena,16):entries[0],(arena,48):7}
    for i,(entry,count,active) in enumerate(zip(entries,(2,-2,0,1),(1,1,1,0))):
        mem[(entry,0)]=entries[i+1] if i+1<len(entries) else 0
        mem[(entry,16)]=active
        mem[(entry,32)]=7
        mem[(entry,48)]=count
    env=dict(load_ptr=lambda p,o:mem.get((p,o),0),load_i64=lambda p,o:mem.get((p,o),0),
             store_ptr=lambda p,o,v:mem.__setitem__((p,o),v),
             store_i64=lambda p,o,v:mem.__setitem__((p,o),v),
             ptr_is_null=lambda p:int(p==0),null=lambda:0,
             pcc_thread_owns_stopped_world=lambda:1,
             pcc_platform_abort=lambda: (_ for _ in ()).throw(AssertionError("unexpected abort")),
             call_void_ptr2=lambda fn,p,ctx:fn(p,ctx))
    load_functions(SOURCE,{"pcc_gc_local_frame_visit_stopped"},env)
    for borrowed,expected in ((0,[entries[0]]),(1,[entries[1]])):
        seen=[]
        assert env["pcc_gc_local_frame_visit_stopped"](arena,lambda e,_:seen.append(e),0,borrowed)==1
        assert seen==expected and mem[(arena,32)]==0
