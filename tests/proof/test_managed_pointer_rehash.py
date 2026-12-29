"""Actual no-tombstone managed pointer probe and private rehash controls."""
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_managed_pointer_rehash as extract
from pcc.proof import managed_pointer_rehash_source as model
from pcc.proof.allocator_hash_probe_source import Hit, Vacancy
from pcc.proof.allocator_probe_roster_source import roster_from
from pcc.proof.allocator_rehash_deterministic import destinations
from pcc.proof.session import CheckError, Session
from tests.python.runtime_body_model import load_functions

PROOF = Path(extract.__file__).parent


def test_projection():
    assert extract.translate() == (PROOF / "managed_pointer_rehash_source.py").read_text()


@pytest.mark.parametrize("old,new", [
    ("index = (index + 1) & mask", "index = index + 1"),
    ("return -index - 1", "return -index"),
    ("ptr_eq(candidate, key)", "ptr_eq(candidate, slots)"),
    ("-7046029254386353131", "-7046029254386353130"),
    ("new_slots = calloc(new_cap, 8)", "new_slots = calloc(new_cap, 4)"),
    ("store_ptr(new_slots, (-result - 1) * 8, key)", "store_ptr(new_slots, (-result) * 8, key)"),
    ("new_cap: i64 = pcc_gc_index_py_next_pow2(requested_cap)", "new_cap: i64 = requested_cap"),
])
def test_source_mutations(tmp_path,old,new):
    text=extract.INDEX.read_text()
    assert old in text
    path=tmp_path / "index.py"
    path.write_text(text.replace(old,new))
    with pytest.raises(ValueError):
        extract.translate(path)


def test_independent_certificate(tmp_path):
    cert=tmp_path / "managed-pointer.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF / "managed_pointer_rehash.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        r=subprocess.run([sys.executable,*args],capture_output=True,text=True,timeout=180)
        assert r.returncode==0,(r.stdout,r.stderr)


def test_false_probe_claim_rejected():
    body=(PROOF / "managed_pointer_rehash.py").read_text()
    old="managed_probe(rows,read,target),probe(rows,read,target,Nothing())"
    assert body.count(old)==1
    with pytest.raises(CheckError):
        Session()._check_source("<bad managed probe>","pcc.proof.managed_pointer_rehash",
                                body.replace(old,"managed_probe(rows,read,target),Hit(0)"))


def env_for_probe(read):
    env={"load_ptr":read,"ptr_is_null":lambda p:p==0,"ptr_eq":lambda a,b:a==b,
         "ptr_diff":lambda a,b:a-b,"null":lambda:0,
         "logical_shift_right_i64":lambda v,n:(v%2**64)>>n,
         "wrapping_mul_i64":lambda a,b:(a*b)%2**64}
    load_functions(extract.INDEX,{"_managed_pointer_find_slot","pcc_gc_index_py_hash_ptr"},env)
    return env


@pytest.mark.parametrize("bits",[1,2,3])
def test_actual_probe_every_nonfull_small_table(bits):
    cap=2**bits
    values=[0]*cap
    loads=0
    def read(ptr,offset):
        nonlocal loads
        assert ptr==4096 and offset%8==0 and 0<=offset//8<cap
        loads+=1
        assert loads<=cap
        return values[offset//8]
    env=env_for_probe(read)
    hashptr=env["pcc_gc_index_py_hash_ptr"]
    targets=[next(k for k in range(8,8192,8) if hashptr(k)&(cap-1)==home) for home in range(cap)]
    for occupied in range((1<<cap)-1):
        values[:]=[0 if not (occupied>>i)&1 else 16384+8*i for i in range(cap)]
        for target in (*targets,*[v for v in values if v]):
            home=hashptr(target)&(cap-1)
            expected=model.managed_probe(roster_from(bits,home,0,cap),lambda q:values[q],target)
            loads=0
            result=env["_managed_pointer_find_slot"](4096,cap,target)
            assert 1<=loads<=cap
            assert result==(expected.index if isinstance(expected,Hit) else -expected.index-1)
            if isinstance(expected,Vacancy):
                assert values[expected.index]==0


@pytest.mark.parametrize("keys",[(8,16,24),(8,64,128,256),(40,72,136,192)])
def test_actual_private_rehash_matches_deterministic_slots(keys):
    old_cap,new_cap=8,16
    old=[0]*old_cap
    fresh=[0]*new_cap
    events=[]
    def read(ptr,offset):
        assert offset%8==0
        return (old if ptr==1000 else fresh)[offset//8]
    env=env_for_probe(read)
    hashptr=env["pcc_gc_index_py_hash_ptr"]
    for key in keys:
        result=env["_managed_pointer_find_slot"](1000,old_cap,key)
        assert result<0
        old[-result-1]=key
    assert all(env["_managed_pointer_find_slot"](1000,old_cap,k)==i for i,k in enumerate(old) if k)
    def store(ptr,offset,key):
        assert ptr==2000 and offset%8==0 and fresh[offset//8]==0
        fresh[offset//8]=key
        events.append(("store",offset//8,key))
    def calloc(count,stride):
        assert (count,stride)==(new_cap,8)
        return 2000
    def publish(slots_cell,cap_cell,slots,cap):
        assert (slots_cell,cap_cell,slots,cap)==(3000,4000,2000,new_cap)
        events.append(("publish",))
    def release(slots_cell,slots):
        assert (slots_cell,slots)==(3000,1000)
        events.append(("release",))
    env.update(calloc=calloc,global_addr=lambda symbol:{"pcc_py_gc_managed_pointer_slots":3000,
               "pcc_py_gc_managed_pointer_cap":4000}[symbol],load_i64=lambda p,o:old_cap,
               load_ptr=lambda p,o:1000 if p==3000 else read(p,o),store_ptr=store,
               _index_table_publish=publish,_index_table_release=release)
    load_functions(extract.INDEX,{"_managed_pointer_rehash","pcc_gc_index_py_next_pow2"},env)
    assert env["_managed_pointer_rehash"](new_cap)==0
    assert events[-2:]==[("publish",),("release",)]
    assert [e[2] for e in events[:-2]]==[k for k in old if k]
    home=lambda j:hashptr(old[j])&(new_cap-1)
    destination=lambda j:destinations(old_cap,lambda q:old[q],4,home,j)
    for i,k in enumerate(old):
        if k:
            assert fresh[destination(i)]==k
            assert env["_managed_pointer_find_slot"](2000,new_cap,k)==destination(i)
    assert sorted(k for k in fresh if k)==sorted(keys)
    saved=fresh[:];events.clear();env["calloc"]=lambda *_:0
    assert env["_managed_pointer_rehash"](new_cap)==-1 and not events and fresh==saved


def test_rehash_registry_independent_certificate(tmp_path):
    cert=tmp_path / "rehash-registry.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"managed_pointer_rehash_registry.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        r=subprocess.run([sys.executable,*args],capture_output=True,text=True,timeout=180)
        assert r.returncode==0,(r.stdout,r.stderr)


def test_rehash_registry_cannot_assert_duplicate_live_identity():
    body=(PROOF / "managed_pointer_rehash_registry.py").read_text()
    old="rehashed_words(limit,keys,bits,new_home,i)==rehashed_words(limit,keys,bits,new_home,j),False]"
    assert body.count(old)==1
    with pytest.raises(CheckError):
        Session()._check_source("<duplicate post-rehash key>","pcc.proof.managed_pointer_rehash_registry",
                                body.replace(old,old.replace("False]","True]")))
