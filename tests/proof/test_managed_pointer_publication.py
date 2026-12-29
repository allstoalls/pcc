"""Source-binding and actual managed publication event-order controls."""
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_managed_pointer_publication as extract
from pcc.proof import managed_pointer_publication_source as model
from pcc.proof.session import CheckError, Session
from tests.python.runtime_body_model import load_functions

PROOF=Path(extract.__file__).parent


def test_projection():
    assert extract.translate()==(PROOF/"managed_pointer_publication_source.py").read_text()


@pytest.mark.parametrize("old,new",[
    ('atomic_store_i64(published_cell, 0, ptr_diff(record, null()), "release")',
     'atomic_store_i64(published_cell, 0, ptr_diff(record, null()), "relaxed")'),
    ('store_i64(record, 8, cap)', 'store_i64(record, 8, cap + 1)'),
    ('record_bits: i64 = atomic_load_i64(published_cell, 0, "acquire")',
     'record_bits: i64 = atomic_load_i64(published_cell, 0, "relaxed")'),
    ('cap: i64 = load_i64(record, 8)', 'cap: i64 = load_i64(record, 0)'),
    ('_index_retire(old_record)', 'free(old_record)'),
    ('_index_retire(table)', 'free(table)'),
])
def test_source_mutations(tmp_path,old,new):
    text=extract.INDEX.read_text(); assert old in text
    path=tmp_path/"index.py"; path.write_text(text.replace(old,new))
    with pytest.raises(ValueError):
        extract.translate(path)


def test_independent_certificate(tmp_path):
    cert=tmp_path/"publication.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"managed_pointer_publication.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        r=subprocess.run([sys.executable,*args],capture_output=True,text=True,timeout=180)
        assert r.returncode==0,(r.stdout,r.stderr)


def test_mixed_pair_claim_rejected():
    body=(PROOF/"managed_pointer_publication.py").read_text()
    old="acquire(old,slots,cap,True,True),Pair(slots,cap)"
    assert body.count(old)==1
    with pytest.raises(CheckError):
        Session()._check_source("<mixed record>","pcc.proof.managed_pointer_publication",
                                body.replace(old,"acquire(old,slots,cap,True,True),Pair(slots,cap+1)"))


@pytest.mark.parametrize("record_ok,retire_ok",[(True,True),(False,True),(True,False),(False,False)])
def test_actual_managed_publication_and_retirement(record_ok,retire_ok):
    symbols={"pcc_py_gc_managed_pointer_slots":8,"pcc_py_gc_managed_pointer_cap":16,
             "pcc_py_gc_managed_pointer_published":24,"pcc_py_gc_index_retired_tables":32,
             "pcc_py_gc_object_slots":40,"pcc_py_gc_forwarding_slots":48,
             "pcc_py_gc_forwarding_target_slots":56}
    memory={(8,0):1000,(16,0):4,(24,0):2000,(32,0):0,(2000,0):1000,(2000,8):4}
    events=[]; allocations=[3000 if record_ok else 0,4000 if retire_ok else 0,5000 if retire_ok else 0]
    def alloc(count,size):
        assert (count,size)==(1,16)
        result=allocations.pop(0);events.append(("alloc",result));return result
    def read(ptr,off):
        events.append(("read",ptr,off));return memory.get((ptr,off),0)
    def store(ptr,off,value):
        events.append(("store",ptr,off,value));memory[ptr,off]=value
    def atomic_store(ptr,off,value,order):
        assert (ptr,off,order)==(24,0,"release")
        if value:
            assert (memory[value,0],memory[value,8])==(6000,8)
        events.append(("release",value));memory[ptr,off]=value
    def atomic_read(ptr,off,order):
        events.append((order,ptr,off));return memory.get((ptr,off),0)
    env=dict(global_addr=symbols.__getitem__,global_load_ptr=lambda n:read(symbols[n],0),
        global_store_ptr=lambda n,v:store(symbols[n],0,v),ptr_eq=lambda a,b:a==b,ptr_is_null=lambda p:p==0,
        null=lambda:0,ptr_diff=lambda a,b:a-b,int_to_ptr=lambda n:n,calloc=alloc,
        load_ptr=read,load_i64=read,store_ptr=store,store_i64=store,
        atomic_store_i64=atomic_store,atomic_load_i64=atomic_read,
        logical_shift_right_i64=lambda v,n:(v%2**64)>>n,wrapping_mul_i64=lambda a,b:(a*b)%2**64,
        free=lambda *_:pytest.fail("managed replacement freed an old block"))
    load_functions(extract.INDEX,{"_index_table_publish","_index_table_release","pcc_gc_index_py_seen"},env)
    env["_index_table_publish"](8,16,6000,8)
    env["_index_table_release"](8,1000)
    assert allocations==[] and (memory[8,0],memory[16,0])==(6000,8)
    assert (memory[2000,0],memory[2000,8])==(1000,4)
    assert memory[24,0]==(3000 if record_ok else 0)
    if retire_ok:
        assert (memory[4000,8],memory[5000,8],memory[5000,0],memory[32,0])==(2000,1000,4000,5000)
    else:
        assert memory[32,0]==0
    assert model.kept_block(model.retirement(1000,retire_ok))==1000
    key=8192
    home=env["pcc_gc_index_py_hash_ptr"](key)&7
    memory[6000,home*8]=key
    events.clear()
    assert env["pcc_gc_index_py_seen"](24,key,8)==int(record_ok)
    assert events[0]==("acquire",24,0) and events.count(("acquire",24,0))==1
    if record_ok:
        assert events[1:3]==[("read",3000,0),("read",3000,8)]
        assert ("relaxed",6000,home*8) in events
    else:
        assert events==[("acquire",24,0)]
