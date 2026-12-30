"""Source-bound private growth proof and concrete body/model correspondence."""
import ast
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_allocator_rehash as extract
from pcc.proof import allocator_rehash_source as source
from pcc.proof.allocator_rehash import prior_keys_differ
from pcc.proof.allocator_hash_probe_source import probe, Vacancy
from pcc.proof.prelude import Just, Nothing
from pcc.proof.session import CheckError, Session
from tests.python.runtime_body_model import load_functions

PROOF = Path(extract.__file__).parent


def test_rehash_projection_current():
    assert extract.translate() == (PROOF / "allocator_rehash_source.py").read_text()


@pytest.mark.parametrize("old,new", [
    ("if key != 0 and key != -1:", "if key != 0:"),
    ("_granule_find_slot(new_keys, new_cap, key)", "_granule_find_slot(old_keys, old_cap, key)"),
    ("store_i64(new_keys, (-slot - 1) * 8, key)", "store_i64(new_keys, (-slot - 1) * 8, 0)"),
    ("load_i64(old_spans, index * 8)", "load_i64(old_spans, 0)"),
    ("live_keys = live_keys + 1", "live_keys = live_keys + 2"),
    ('ptr_diff(block, null()), "release"', 'ptr_diff(block, null()), "relaxed"'),
    ("if ptr_is_null(block):\n        return -1", "if ptr_is_null(block):\n        return 0"),
])
def test_changed_growth_rejected(tmp_path,old,new):
    text=extract.SOURCE.read_text()
    node,=[n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name=="_granule_grow"]
    original=ast.get_source_segment(text,node)
    assert old in original
    changed=tmp_path/"allocator.py"
    changed.write_text(text.replace(original, original.replace(old,new)))
    with pytest.raises(ValueError):
        extract.translate(changed)


@pytest.mark.parametrize("proof_name", ["allocator_rehash.py", "allocator_rehash_induction.py", "allocator_rehash_deterministic.py"])
def test_rehash_kernel_and_independent_certificate(tmp_path,proof_name):
    cert=tmp_path/"rehash.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/proof_name)],
                 ["-m","pcc.proof.recheck",str(cert)]):
        run=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=600)
        assert run.returncode==0,(run.stdout,run.stderr)
    assert cert.stat().st_size


def test_false_count_rejected():
    text=(PROOF/"allocator_rehash.py").read_text()
    old="actual_count(rows,keys,total),total+length(kept(rows,lambda i:live(keys(i))))]"
    assert text.count(old)==1
    with pytest.raises(CheckError) as error:
        Session()._check_source("<false rehash count>", "pcc.proof.allocator_rehash",
                                text.replace(old,old[:-1]+"+1]"))
    assert error.value.path=="<false rehash count>"


@pytest.mark.parametrize("old,new", [
    ("untouched(rows,keys,destination,query),True]:\n    \"\"\"A vacant destination",
     "untouched(rows,keys,destination,query),False]:\n    \"\"\"A vacant destination"),
    ("actual_words(rows,keys,keys,destination,lambda _:0,query)==target,False]:\n    return absent_key_survives",
     "actual_words(rows,keys,keys,destination,lambda _:0,query)==target,True]:\n    return absent_key_survives"),
    ("untouched(rows,keys,destination,slot),True]:\n    read: Fn[Nat,Nat]",
     "untouched(rows,keys,destination,slot),False]:\n    read: Fn[Nat,Nat]"),
])
def test_false_prefix_claim_rejected(old,new):
    text=(PROOF/"allocator_rehash.py").read_text()
    assert text.count(old)==1
    with pytest.raises(CheckError) as error:
        Session()._check_source("<false rehash prefix>", "pcc.proof.allocator_rehash",
                                text.replace(old,new))
    assert error.value.path=="<false rehash prefix>"


def test_false_induction_occupancy_rejected():
    text=(PROOF/"allocator_rehash_induction.py").read_text()
    old="power_two(bits)),actual_count(append(rows,[i]),keys,0)]]"
    assert text.count(old)==1
    with pytest.raises(CheckError) as error:
        Session()._check_source("<false prefix occupancy>", "pcc.proof.allocator_rehash_induction",
                                text.replace(old,old[:-2]+"+1]]"))
    assert error.value.path=="<false prefix occupancy>"


@pytest.mark.parametrize("theorem,old,new", [
    ("physical_prior_distinct",
     "prior_keys_differ(physical_rows(n),keys,target),True]:",
     "prior_keys_differ(physical_rows(n),keys,target),False]:"),
    ("selected_destination_inside",
     "Vacancy(slot)]) -> Eq[slot<power_two(bits),True]:",
     "Vacancy(slot)]) -> Eq[slot<power_two(bits),False]:"),
    ("empty_probe_is_vacancy",
     "-> Eq[result,Vacancy(vacancy_index(result))]:",
     "-> Eq[result,Hit(vacancy_index(result))]:"),
    ("physical_prefix_count",
     "power_two(bits)),actual_count(physical_rows(n),keys,0)]:",
     "power_two(bits)),actual_count(physical_rows(n),keys,0)+1]:"),
])
def test_false_physical_fold_claim_rejected(theorem,old,new):
    text=(PROOF/"allocator_rehash_induction.py").read_text()
    prefix,body=text.split("def "+theorem+"(",1)
    assert body.count(old)==1
    changed=prefix+"def "+theorem+"("+body.replace(old,new)
    with pytest.raises(CheckError) as error:
        Session()._check_source("<false physical fold>", "pcc.proof.allocator_rehash_induction",changed)
    assert error.value.path=="<false physical fold>"


def test_deterministic_physical_schedule_matches_ordered_probe():
    from pcc.proof.allocator_rehash_deterministic import destinations
    from pcc.proof.allocator_probe_roster_source import roster_from

    keys = (0, 9, 1, 17, 0, 12)
    home = lambda i: 7 if i in (1, 3) else 0
    predicted = [0] * 8
    expected = {}
    for i, key in enumerate(keys):
        if not source.live(key):
            continue
        result = probe(roster_from(3, home(i), 0, 8), predicted.__getitem__, key, Nothing())
        assert isinstance(result, Vacancy)
        assert 0 <= result.index < len(predicted)
        assert predicted[result.index] == 0
        predicted[result.index] = key
        expected[i] = result.index
    # 7 and 0 exercise wraparound; the retired and empty rows never write.
    assert expected == {1: 7, 3: 0, 5: 1}
    for i, slot in expected.items():
        assert destinations(len(keys), keys.__getitem__, 3, home, i) == slot
        assert destinations(i + 1, keys.__getitem__, 3, home, i) == slot


def test_false_deterministic_occupancy_rejected():
    text=(PROOF/"allocator_rehash_deterministic.py").read_text()
    old="actual_count(physical_rows(n),keys,0)]:"
    assert text.count(old)==1
    with pytest.raises(CheckError) as error:
        Session()._check_source("<false deterministic occupancy>", "pcc.proof.allocator_rehash_deterministic",
            text.replace(old,old[:-2]+"+1]:"))
    assert error.value.path=="<false deterministic occupancy>"


@pytest.mark.parametrize("requested", [257,512,513])
@pytest.mark.parametrize("tombstone", [False,True])
@pytest.mark.parametrize("allocation_fails", [False,True])
def test_actual_private_copy_and_publication(requested,tombstone,allocation_fails):
    old, fresh, oldcap = 65536, 262144, 256
    names = {"pcc_allocator_granule_table":8, "pcc_allocator_granule_count":16,
             "pcc_allocator_mapped":24, "pcc_allocator_metadata_mapped":32}
    words = {8:old,16:0,24:65536,32:65536,old:oldcap}
    oldkeys, oldspans=old+64,old+64+oldcap*8
    events=[]
    def load(p,o,*order):
        return words.get(p+o,0)
    def store(p,o,v,*order):
        events.append(("store",p+o,v,order))
        words[p+o]=v
    def add(op,p,o,v,order):
        assert op=="add" and order=="relaxed"
        result=load(p,o)
        words[p+o]=result+v
        events.append(("add",p+o,v,(order,)))
        return result
    def allocate(n):
        events.append(("alloc",n,0,()))
        return 0 if allocation_fails else fresh
    env=dict(global_addr=names.__getitem__,global_load_ptr=lambda n:words[names[n]],
             ptr_is_null=lambda p:int(p==0),ptr_add=lambda p,o:p+o,
             ptr_diff=lambda p,q:p-q,null=lambda:0,page_alloc=allocate,
             load_i64=load,atomic_load_i64=load,store_i64=store,atomic_store_i64=store,atomic_rmw_i64=add,
             logical_shift_right_i64=lambda v,n:(v%2**64)>>n,
             wrapping_mul_i64=lambda a,b:(a*b)%2**64)
    load_functions(extract.SOURCE,{"_granule_grow","_granule_find_slot"},env)
    # Construct ordinary valid probe chains, including colliding positive
    # keys at one physical home. A retired entry becomes a modeled tombstone.
    candidates=[k for k in range(1,4096) if env["_granule_hash"](k)&255 == 255][:6]
    assert len(candidates)==6
    old_slots=[]
    for j,key in enumerate(candidates):
        slot=-env["_granule_find_slot"](oldkeys,oldcap,key)-1
        assert slot>=0
        words[oldkeys+slot*8]=key
        words[oldspans+slot*8]=1048576+j*64
        old_slots.append(slot)
    words[16]=len(candidates)
    if tombstone:
        words[oldkeys+old_slots[1]*8]=-1
    before=words.copy()
    expected={load(oldkeys,i*8):load(oldspans,i*8) for i in range(oldcap) if load(oldkeys,i*8)>0}
    result=env["_granule_grow"](requested)
    if allocation_fails:
        assert result==-1 and words==before and len(events)==1 and events[0][0]=="alloc"
        assert source.published(False,old,fresh)==old
        return
    assert result==0 and words[8]==fresh
    newcap=words[fresh]
    assert newcap>=requested and newcap&(newcap-1)==0 and words[16]==len(expected)
    newkeys,newspans=fresh+64,fresh+64+newcap*8
    observed={load(newkeys,i*8):load(newspans,i*8) for i in range(newcap) if load(newkeys,i*8)>0}
    assert observed==expected
    assert sum(load(newkeys,i*8)!=0 for i in range(newcap))==len(expected)
    for key,span in expected.items():
        i=env["_granule_find_slot"](newkeys,newcap,key)
        assert 0<=i<newcap and load(newkeys,i*8)==key and load(newspans,i*8)==span
    assert all(words.get(k,0)==v for k,v in before.items() if k>=old and k<old+64+oldcap*16)
    assert events[-2:]==[("store",16,len(expected),()),("store",8,fresh,("release",))]
    stores=[e for e in events if e[0]=="store" and newkeys<=e[1]<newspans+newcap*8]
    assert len(stores)==2*len(expected)
    # During private growth keys precede their span, unlike ordinary bind.
    for key_store, span_store in zip(stores[::2],stores[1::2]):
        assert span_store[1]-key_store[1]==newcap*8
        assert expected[key_store[2]]==span_store[2]
    encode=lambda key: 1 if key==-1 else (key+1 if key>0 else 0)
    keys=lambda i:encode(before.get(oldkeys+i*8,0))
    spans=lambda i:before.get(oldspans+i*8,0)
    def destination(i):
        return env["_granule_find_slot"](newkeys,newcap,before[oldkeys+i*8])
    rows=list(range(oldcap))
    # The projection traverses the same full old physical roster, including
    # every empty and tombstone row.
    modeled=rows
    assert source.actual_count(modeled,keys,0)==len(expected)
    # Events are the actual private growth's ordered stores, not an assumed
    # destination roster. At each prefix, derive vacancy using the same
    # physical masked probe and check absence/nonoverlap before the write.
    copied=[]
    destinations={}
    for key_store in stores[::2]:
        key=key_store[2]
        old_row=env["_granule_find_slot"](oldkeys,oldcap,key)
        assert old_row>=0 and source.live(keys(old_row))
        slot=(key_store[1]-newkeys)//8
        current=lambda q:source.actual_words(copied,keys,keys,destinations.__getitem__,lambda _:0,q)
        target=keys(old_row)
        home=env["_granule_hash"](key)&(newcap-1)
        roster=[(home+i)&(newcap-1) for i in range(newcap)]
        assert prior_keys_differ(copied,keys,target)
        assert current(slot)==0 and source.untouched(copied,keys,destinations.__getitem__,slot)
        assert probe(roster,current,target,Nothing())==Vacancy(slot)
        copied.append(old_row)
        destinations[old_row]=slot
    assert len(set(destinations.values()))==len(expected)
    for q in range(newcap):
        assert source.actual_words(modeled,keys,keys,destination,lambda _:0,q)==encode(load(newkeys,q*8))
        assert source.actual_words(modeled,keys,spans,destination,lambda _:0,q)==load(newspans,q*8)
        origin=source.origin(modeled,keys,destination,q,Nothing())
        if load(newkeys,q*8)>0:
            assert isinstance(origin,Just) and keys(origin.value)==encode(load(newkeys,q*8))
        else:
            assert isinstance(origin,Nothing)
