"""Source-bound backshift controls, including transient physical duplicates."""
from collections import Counter
from pathlib import Path
import random
import subprocess
import sys

import pytest

from pcc.proof import extract_managed_pointer_remove as extract
from pcc.proof import managed_pointer_remove_source as model
from pcc.proof.managed_pointer_remove_reachability import first_zero_offset
from pcc.proof.managed_pointer_remove_registry import last_matching_slot, removed_words
from pcc.proof.session import CheckError, Session
from tests.proof.test_managed_pointer_insert import Table
from tests.python.runtime_body_model import load_functions

PROOF=Path(extract.__file__).parent


def test_projection():
    assert extract.translate()==(PROOF/"managed_pointer_remove_source.py").read_text()


@pytest.mark.parametrize("old,new",[
    ("probe = (probe + 1) & mask","probe = (probe + 2) & mask"),
    ("if hole < 0:", "if hole > 0:"),
    ("if ((probe - home) & mask) >= ((probe - hole) & mask):","if ((probe - home) & mask) > ((probe - hole) & mask):"),
    ("store_ptr(slots, hole * 8, key)\n                hole = probe","store_ptr(slots, probe * 8, key)\n                hole = probe"),
    ("store_ptr(slots, hole * 8, null())","store_ptr(slots, probe * 8, null())"),
    ('store_i64(global_addr("pcc_py_gc_managed_pointer_count"), 0, count - 1)','store_i64(global_addr("pcc_py_gc_managed_pointer_count"), 0, count - 2)'),
])
def test_source_mutation(tmp_path,old,new):
    text=extract.INDEX.read_text()
    assert old in text
    path=tmp_path/"index.py"
    path.write_text(text.replace(old,new))
    with pytest.raises(ValueError):
        extract.translate(path)


def test_independent_certificate(tmp_path):
    cert=tmp_path/"remove.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"managed_pointer_remove.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        r=subprocess.run([sys.executable,*args],capture_output=True,text=True,timeout=180)
        assert r.returncode==0,(r.stdout,r.stderr)


def test_false_claim_rejected():
    source=(PROOF/"managed_pointer_remove.py").read_text()
    old="multiplicity(lambda q:logical_word(read,hole,q),target,n)]:"
    assert old in source
    with pytest.raises(CheckError):
        Session()._check_source("<false backshift count>","pcc.proof.managed_pointer_remove",
                                source.replace(old,"multiplicity(read,target,n)]:",1))


class RemoveTable(Table):
    def __init__(self,cap):
        super().__init__()
        assert self.env["_managed_pointer_rehash"](cap)==0
        load_functions(extract.INDEX,{"pcc_gc_managed_pointer_index_remove"},self.env)

    def store(self,p,off,key):
        assert off%8==0 and 0<=off//8<len(self.tables[p])
        if hasattr(self,"hole"):
            where=off//8
            assert where==self.hole
            if key:
                probe=self.tables[p].index(key)
                assert probe!=where
                home=self.env["pcc_gc_index_py_hash_ptr"](key)&(self.cap-1)
                assert model.move_selected(self.cap,home,where,probe,key)
                assert self.probe(key).index==probe
                expected=[model.moved_word(lambda i:self.tables[p][i],where,probe,i) for i in range(self.cap)]
                self.tables[p][where]=key
                self.hole=probe
                self.moves+=1
                self.trace.append(probe)
                observed=[model.logical_word(lambda i:self.tables[p][i],self.hole,i) for i in range(self.cap)]
                assert observed==expected
                from pcc.proof.managed_pointer_rehash_source import managed_probe
                from pcc.proof.allocator_hash_probe_source import Hit
                roster=[(home+d)&(self.cap-1) for d in range(self.cap)]
                assert managed_probe(roster,observed.__getitem__,key)==Hit(where)
                assert managed_probe(roster,self.tables[p].__getitem__,key)==Hit(where)
                assert Counter(x for x in observed if x)==self.residents
            else:
                self.tables[p][where]=0
                assert Counter(x for x in self.tables[p] if x)==self.residents
        else:
            assert self.tables[p][off//8]==0
            self.tables[p][off//8]=key
        self.events.append(("write",p,off//8,key))

    def remove(self,key):
        self.events.clear()
        hit=self.probe(key)
        if key==0 or key&1 or not hasattr(hit,"index") or self.tables[self.slots][hit.index]!=key:
            assert self.env["pcc_gc_managed_pointer_index_remove"](key)==0
            assert self.events==[]
            return 0
        before=self.tables[self.slots][:]
        removed=key
        old=Counter(x for x in before if x)
        self.residents=old-Counter([key])
        self.hole=hit.index
        self.moves=0
        self.stays=0
        self.other_hits=0
        self.settled_hits=0
        self.beyond_hits=0
        self.trace=[]
        assert self.env["pcc_gc_managed_pointer_index_remove"](key)==1
        assert self.events[-1]==("count",sum(self.residents.values()))
        assert Counter(x for x in self.tables[self.slots] if x)==self.residents
        assert all(self.tables[self.slots][self.probe(x).index]==x for x in self.residents)
        bits=self.cap.bit_length()-1
        hashptr=self.env["pcc_gc_index_py_hash_ptr"]
        scanned=model.scan(bits,hit.index,1,self.cap-1,lambda i:before[i],
                           lambda key:hashptr(key)&(self.cap-1),0)
        assert model.scan_completed(scanned)
        assert model.scan_moves(scanned)==self.trace
        # Every unselected key is reachable even with the *current* logical
        # hole cleared. Recompute the actual finite scan and match its move
        # trace/final physical table to the extracted runtime execution.
        from pcc.proof.managed_pointer_rehash_source import managed_probe
        from pcc.proof.allocator_hash_probe_source import Hit
        physical=before[:]
        hole=hit.index
        trace=[]
        mask=self.cap-1
        zero_distance=next(d for d in range(1,self.cap) if not before[(hit.index+d)&mask])
        assert first_zero_offset(bits,hit.index,1,self.cap-1,before.__getitem__)==zero_distance
        zero=(hit.index+zero_distance)&mask
        for j,target in enumerate(physical):
            if not target or ((j-hit.index)&mask)<=zero_distance:
                continue
            home_target=hashptr(target)&mask
            roster=[(home_target+d)&mask for d in range(self.cap)]
            assert managed_probe(roster,lambda i:model.logical_word(physical.__getitem__,hole,i),target)==Hit(j)
        for distance in range(1,self.cap):
            q=(hit.index+distance)&(self.cap-1)
            key=physical[q]
            if not key:
                break
            home_key=hashptr(key)&(self.cap-1)
            roster=[(home_key+d)&(self.cap-1) for d in range(self.cap)]
            assert managed_probe(roster,physical.__getitem__,key)==Hit(q)
            assert distance<zero_distance and physical[zero]==0
            # The original empty anchor makes actual settled and far-side
            # residents' paths end before every subsequent pre-empty scan.
            for j,target in enumerate(physical):
                if not target or j==hole:
                    continue
                offset=(j-hit.index)&mask
                if not (offset<distance or offset>zero_distance):
                    continue
                home_target=hashptr(target)&mask
                target_roster=[(home_target+d)&mask for d in range(self.cap)]
                assert managed_probe(target_roster,physical.__getitem__,target)==Hit(j)
                assert managed_probe(target_roster,lambda i:model.logical_word(physical.__getitem__,hole,i),target)==Hit(j)
                assert ((j-home_target)&mask)<((zero-home_target)&mask)
                assert ((j-home_target)&mask)<((q-home_target)&mask)
                if offset<distance:
                    self.settled_hits+=1
                else:
                    self.beyond_hits+=1
            if model.move_selected(self.cap,home_key,hole,q,key):
                for j,target in enumerate(physical):
                    if not target or j==hole or target==key:
                        continue
                    home_target=hashptr(target)&(self.cap-1)
                    target_roster=[(home_target+d)&(self.cap-1) for d in range(self.cap)]
                    assert managed_probe(target_roster,physical.__getitem__,target)==Hit(j)
                    filled=lambda i:key if i==hole else physical[i]
                    assert managed_probe(target_roster,filled,target)==Hit(j)
                    if ((j-home_target)&(self.cap-1))>=((q-home_target)&(self.cap-1)):
                        continue
                    post=lambda i:model.moved_word(physical.__getitem__,hole,q,i)
                    assert managed_probe(target_roster,post,target)==Hit(j)
                    self.other_hits+=1
                physical[hole]=key
                hole=q
                trace.append(q)
            else:
                logical=lambda i:model.logical_word(physical.__getitem__,hole,i)
                assert managed_probe(roster,logical,key)==Hit(q)
                self.stays+=1
        physical[hole]=0
        for j,target in enumerate(physical):
            if target:
                home_target=hashptr(target)&mask
                assert managed_probe([(home_target+d)&mask for d in range(self.cap)],physical.__getitem__,target)==Hit(j)
        # Compose resident identity with actual initial and final lookup:
        # every old survivor is found at the deterministic physical witness,
        # every new resident came from an old slot, and the selected key is gone.
        assert removed not in physical
        from pcc.proof.allocator_hash_probe_source import Vacancy
        removed_home=hashptr(removed)&mask
        offset=first_zero_offset(bits,removed_home,0,self.cap,physical.__getitem__)
        destination=(removed_home+offset)&mask
        assert offset<self.cap and not physical[destination]
        assert all(physical[(removed_home+d)&mask] for d in range(offset))
        assert managed_probe([(removed_home+d)&mask for d in range(self.cap)],
                             physical.__getitem__,removed)==Vacancy(destination)
        assert self.probe(removed)==Vacancy(destination)
        for target in self.residents:
            final_slot=last_matching_slot(self.cap,physical.__getitem__,target)
            old_slot=last_matching_slot(self.cap,before.__getitem__,target)
            assert physical.count(target)==before.count(target)==1
            assert physical[final_slot]==before[old_slot]==target
            roster=[((hashptr(target)&mask)+d)&mask for d in range(self.cap)]
            assert managed_probe(roster,physical.__getitem__,target)==Hit(final_slot)
            assert managed_probe(roster,before.__getitem__,target)==Hit(old_slot)
        assert [removed_words(bits,hit.index,before.__getitem__,lambda key:hashptr(key)&mask,j)
                for j in range(self.cap)]==physical
        assert trace==self.trace
        assert physical==self.tables[self.slots]
        assert model.valid_moves(hit.index,self.trace,self.cap)
        assert model.live_moves(lambda i:before[i],hit.index,self.trace)
        assert [model.final_words(lambda i:before[i],hit.index,self.trace,i) for i in range(self.cap)]==self.tables[self.slots]
        assert model.final_count(sum(old.values()))==self.count
        del self.hole
        return self.moves


@pytest.mark.parametrize("cap",[8,16,32,64])
def test_actual_backshift_wrap_and_multiset(cap):
    rng=random.Random(cap)
    moves=0
    stays=0
    other_hits=0
    settled_hits=0
    beyond_hits=0
    for _ in range(30):
        t=RemoveTable(cap)
        keys=rng.sample(range(8,8192,8),cap//2)
        for key in keys:
            assert t.run(key)==1
        for key in keys:
            moves+=t.remove(key)
            stays+=t.stays
            other_hits+=t.other_hits
            settled_hits+=t.settled_hits
            beyond_hits+=t.beyond_hits
            assert t.remove(key)==0
        assert t.count==0 and not any(t.tables[t.slots])
    assert moves>0 and stays>0 and other_hits>0 and settled_hits>0 and beyond_hits>0


def test_actual_wrapped_cluster_moves_all_residents_and_misses_do_not_write():
    t=RemoveTable(8)
    keys=[k for k in range(8,8192,8) if t.env["pcc_gc_index_py_hash_ptr"](k)&7==7][:4]
    assert len(keys)==4
    for key in keys:
        assert t.run(key)==1
    assert [t.probe(k).index for k in keys]==[7,0,1,2]
    assert t.remove(keys[0])==3 and t.trace==[0,1,2]
    assert [t.probe(k).index for k in keys[1:]]==[7,0,1]
    for key in (keys[0],0,3):
        assert t.remove(key)==0 and t.events==[]



def test_scan_kernel_and_independent_certificate(tmp_path):
    cert=tmp_path/"scan.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"managed_pointer_remove_scan.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        r=subprocess.run([sys.executable,*args],capture_output=True,text=True,timeout=180)
        assert r.returncode==0,(r.stdout,r.stderr)


def test_scan_cannot_claim_completion_without_capacity():
    source=(PROOF/"managed_pointer_remove_scan.py").read_text()
    old="scan_completed(scan(bits,origin,1,monus(power_two(bits),1),read,home,0)),True]"
    assert source.count(old)>=1
    with pytest.raises(CheckError):
        Session()._check_source("<false scan bound>","pcc.proof.managed_pointer_remove_scan",
                                source.replace(old,"scan_completed(scan(bits,origin,1,0,read,home,0)),True]",1))


def test_full_table_scan_exhaustion_is_not_a_success():
    rows=[8,16,24,32]
    result=model.scan(2,0,1,3,rows.__getitem__,lambda _:0,0)
    assert not model.scan_completed(result)
    assert model.scan_moves(result)==[1,2,3]


def test_cyclic_move_search_path_certificate(tmp_path):
    cert=tmp_path/"path.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"managed_pointer_remove_path.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        r=subprocess.run([sys.executable,*args],capture_output=True,text=True,timeout=180)
        assert r.returncode==0,(r.stdout,r.stderr)


def test_false_cyclic_path_comparison_rejected():
    source=(PROOF/"managed_pointer_remove_path.py").read_text()
    old="distance(cap,b,c)<=distance(cap,a,c),distance(cap,a,b)<=distance(cap,a,c)]"
    assert source.count(old)==1
    with pytest.raises(CheckError):
        Session()._check_source("<false cyclic path>",
                                "pcc.proof.managed_pointer_remove_path",
                                source.replace(old,old.replace("distance(cap,a,b)<=","distance(cap,a,b)>")))


@pytest.mark.parametrize("bits",range(1,6))
def test_masked_move_criterion_is_exact_search_path(bits):
    cap=1<<bits
    mask=cap-1
    for home in range(cap):
        for hole in range(cap):
            for probe in range(cap):
                # Source expression from the extracted removal function:
                selected=((probe-home)&mask)>=((probe-hole)&mask)
                path=[(home+offset)&mask for offset in range(((probe-home)&mask)+1)]
                assert model.move_selected(cap,home,hole,probe,8)==selected
                assert selected==(hole in path)
                if hole!=probe and selected:
                    assert path.index(hole)<path.index(probe)
                assert not model.move_selected(cap,home,hole,probe,0)


def test_false_moved_key_keeps_old_slot_rejected():
    source=(PROOF/"managed_pointer_remove_path.py").read_text()
    head,tail=source.split("def actual_move_keeps_key_reachable(",1)
    old="lambda q:moved_word(read,hole,probe,q),read(probe)),Hit(hole)]:"
    assert tail.count(old)==1
    with pytest.raises(CheckError):
        Session()._check_source("<false moved lookup slot>",
                                "pcc.proof.managed_pointer_remove_path",
                                head+"def actual_move_keeps_key_reachable("+
                                tail.replace(old,old.replace("Hit(hole)","Hit(probe)")))


def test_false_stay_clears_key_rejected():
    source=(PROOF/"managed_pointer_remove_path.py").read_text()
    head,tail=source.split("def actual_stay_keeps_key_reachable(",1)
    old="lambda q:logical_word(read,hole,q),read(probe)),Hit(probe)]:"
    assert tail.count(old)==1
    with pytest.raises(CheckError):
        Session()._check_source("<false stay lookup slot>",
                                "pcc.proof.managed_pointer_remove_path",
                                head+"def actual_stay_keeps_key_reachable("+
                                tail.replace(old,old.replace("Hit(probe)","Hit(hole)")))

def test_false_move_changes_unrelated_hit_rejected():
    source=(PROOF/"managed_pointer_remove_path.py").read_text()
    head,tail=source.split("def actual_move_keeps_other_hit(",1)
    old="lambda q:moved_word(read,hole,probe,q),read(index)),Hit(index)]:"
    assert tail.count(old)==1
    with pytest.raises(CheckError):
        Session()._check_source("<false other lookup slot>",
                                "pcc.proof.managed_pointer_remove_path",
                                head+"def actual_move_keeps_other_hit("+
                                tail.replace(old,old.replace("Hit(index)","Hit(probe)")))

@pytest.mark.parametrize("theorem", ["settled_actual_hit_before_scan", "beyond_empty_actual_hit_before_scan"])
def test_false_anchor_order_rejected(theorem):
    source=(PROOF/"managed_pointer_remove_path.py").read_text()
    head,tail=source.split("def "+theorem+"(",1)
    old="distance(power_two(bits),home,index)<distance(power_two(bits),home,scan),True]:"
    assert old in tail
    with pytest.raises(CheckError):
        Session()._check_source("<false anchor path>",
                                "pcc.proof.managed_pointer_remove_path",
                                head+"def "+theorem+"("+tail.replace(old,old.replace("<",">"),1))


def test_false_protected_move_destination_rejected():
    source=(PROOF/"managed_pointer_remove_path.py").read_text()
    head,tail=source.split("def protected_actual_move(",1)
    old="lambda q:moved_word(read,hole,scan,q),read(index)),Hit(index)]:"
    assert tail.count(old)==1
    with pytest.raises(CheckError):
        Session()._check_source("<false protected lookup>",
                                "pcc.proof.managed_pointer_remove_path",
                                head+"def protected_actual_move("+tail.replace(old,old.replace("Hit(index)","Hit(scan)")))


@pytest.mark.parametrize("theorem,old,new", [
    ("logical_hit_is_physical_hit", ")),read,read(index)),Hit(index)]:",
     ")),read,read(index)),Hit(hole)]:"),
    ("selected_move_keeps_both_hits", "lambda q:word(read,hole,read(probe),q),read(probe)),Hit(hole)]]:",
     "lambda q:word(read,hole,read(probe),q),read(probe)),Hit(probe)]]:"),
    ("protected_move_keeps_both_hits", "lambda q:word(read,hole,read(scan),q),read(index)),Hit(index)]]:",
     "lambda q:word(read,hole,read(scan),q),read(index)),Hit(scan)]]:"),
])
def test_false_physical_hit_rejected(theorem,old,new):
    source=(PROOF/"managed_pointer_remove_path.py").read_text()
    head,tail=source.split("def "+theorem+"(",1)
    assert old in tail
    with pytest.raises(CheckError):
        Session()._check_source("<false physical hit>",
                                "pcc.proof.managed_pointer_remove_path",
                                head+"def "+theorem+"("+tail.replace(old,new,1))



def test_removal_reachability_kernel_and_independent_certificate(tmp_path):
    cert=tmp_path/"reachability.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"managed_pointer_remove_reachability.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        r=subprocess.run([sys.executable,*args],capture_output=True,text=True,timeout=180)
        assert r.returncode==0,(r.stdout,r.stderr)


def test_false_final_lookup_rejected():
    source=(PROOF/"managed_pointer_remove_reachability.py").read_text()
    head,tail=source.split("def complete_scan_all_hits(",1)
    old="scanned_word(bits,origin,t,n,read,home,hole_at,index)),Hit(index)]:"
    assert tail.count(old)==1
    with pytest.raises(CheckError):
        Session()._check_source("<false final backshift lookup>",
            "pcc.proof.managed_pointer_remove_reachability",
            head+"def complete_scan_all_hits("+tail.replace(old,old.replace("Hit(index)","Hit(hole_at)")))



def test_registry_kernel_and_independent_certificate(tmp_path):
    cert=tmp_path/"registry.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"managed_pointer_remove_registry.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        r=subprocess.run([sys.executable,*args],capture_output=True,text=True,timeout=180)
        assert r.returncode==0,(r.stdout,r.stderr)


@pytest.mark.parametrize("theorem,old,new", [
    ("selected_identity_absent", "removed_words(bits,origin,read,home,index)==read(origin),False]:",
     "removed_words(bits,origin,read,home,index)==read(origin),True]:"),
    ("survivor_lookup", "Hit(last_matching_slot(power_two(bits),lambda q:removed_words(bits,origin,read,home,q),read(index)))]]:",
     "Hit(origin)]]:"),
    ("no_new_identity", "removed_words(bits,origin,read,home,index)))]]:",
     "read(origin)))]]:"),
])
def test_false_registry_claim_rejected(theorem,old,new):
    source=(PROOF/"managed_pointer_remove_registry.py").read_text()
    head,tail=source.split("def "+theorem+"(",1)
    assert old in tail and old!=new
    with pytest.raises(CheckError):
        Session()._check_source("<false registry lookup>",
            "pcc.proof.managed_pointer_remove_registry",
            head+"def "+theorem+"("+tail.replace(old,new,1))



def test_removed_vacancy_kernel_and_independent_certificate(tmp_path):
    cert=tmp_path/"remove-vacancy.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"managed_pointer_remove_vacancy.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        r=subprocess.run([sys.executable,*args],capture_output=True,text=True,timeout=180)
        assert r.returncode==0,(r.stdout,r.stderr)


def test_false_removed_hit_rejected():
    source=(PROOF/"managed_pointer_remove_vacancy.py").read_text()
    head,tail=source.split("def removed_lookup_vacancy(",1)
    old="Vacancy(physical_index(bits,home(read(origin)),first_zero_offset"
    assert tail.count(old)==1
    with pytest.raises(CheckError):
        Session()._check_source("<false removed hit>",
            "pcc.proof.managed_pointer_remove_vacancy",
            head+"def removed_lookup_vacancy("+tail.replace(old,old.replace("Vacancy","Hit")))
