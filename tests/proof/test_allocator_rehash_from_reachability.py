"""Compose live-key reachability with the physical private grow projection."""
from itertools import product
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_allocator_rehash, extract_allocator_hash_probe
from pcc.proof.allocator_hash_probe_source import probe, Hit, Vacancy
from pcc.proof.allocator_probe_roster_source import roster_from
from pcc.proof.allocator_rehash_source import actual_words, live
from pcc.proof.allocator_rehash_deterministic import destinations
from pcc.proof.allocator_reserve_source import physical_rows
from pcc.proof.prelude import Nothing
from pcc.proof.session import CheckError, Session

PROOF=Path(extract_allocator_rehash.__file__).parent


def test_current_source_projections():
    assert extract_allocator_rehash.translate()==(PROOF/"allocator_rehash_source.py").read_text()
    assert extract_allocator_hash_probe.translate()==(PROOF/"allocator_hash_probe_source.py").read_text()


def test_kernel_and_independent_recheck(tmp_path):
    cert=tmp_path/"rehash-reach.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"allocator_rehash_fold_reachability.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,
                              text=True,timeout=120)
        assert result.returncode==0,(result.stdout,result.stderr)


def test_false_copied_key_result_rejected():
    source=(PROOF/"allocator_rehash_from_reachability.py").read_text()
    old="Hit(destinations(limit,keys,bits,home,i))]:"
    new="Vacancy(destinations(limit,keys,bits,home,i))]:"
    assert source.count(old)==1
    with pytest.raises(CheckError):
        Session()._check_source("<wrong copied row result>","pcc.proof.allocator_rehash_from_reachability",
                                source.replace(old,new))


def test_actual_prefixes_from_reachable_old_tables():
    old_cap,new_cap=4,8
    tables=copies=survivors=collisions=new_live_checks=final_checks=0
    for rows in product((0,1,2,3,4,5,10,11),repeat=old_cap):
        keys=rows.__getitem__
        if any(probe(roster_from(2,key%old_cap,0,old_cap),keys,key,Nothing())!=Hit(i)
               for i,key in enumerate(rows) if live(key)):
            continue
        if 0 not in rows:
            continue
        tables+=1
        home=lambda i:keys(i)%new_cap
        dest=lambda i:destinations(old_cap,keys,3,home,i)
        live_prefix=[]
        for i,key in enumerate(rows):
            if not live(key):
                continue
            read=lambda q:actual_words(physical_rows(i),keys,keys,dest,lambda _:0,q)
            selected=probe(roster_from(3,home(i),0,new_cap),read,key,Nothing())
            assert selected==Vacancy(dest(i))
            assert read(dest(i))==0
            collisions+=dest(i)!=home(i)
            after=lambda q:actual_words(physical_rows(i+1),keys,keys,dest,lambda _:0,q)
            assert probe(roster_from(3,home(i),0,new_cap),after,key,Nothing())==Hit(dest(i))
            for j in live_prefix:
                assert probe(roster_from(3,home(j),0,new_cap),after,keys(j),Nothing())==Hit(dest(j))
                survivors+=1
            for slot in range(new_cap):
                value=after(slot)
                if live(value):
                    assert probe(roster_from(3,value%new_cap,0,new_cap),after,value,Nothing())==Hit(slot)
                    new_live_checks+=1
            live_prefix.append(i)
            copies+=1
        final=lambda q:actual_words(physical_rows(old_cap),keys,keys,dest,lambda _:0,q)
        for j in live_prefix:
            assert probe(roster_from(3,home(j),0,new_cap),final,keys(j),Nothing())==Hit(dest(j))
            final_checks+=1
    assert tables>100 and copies>100 and survivors>0 and collisions>0
    print("old tables",tables,"actual copy hits",copies,"prior hits retained",survivors,"new collisions",collisions,"whole new live checks",new_live_checks,"final source-row hits",final_checks)



def test_wrong_full_fold_claim_is_rejected():
    text=(PROOF/"allocator_rehash_fold_reachability.py").read_text()
    old="Nothing()),Hit(query)]:"
    assert text.count(old)==1
    with pytest.raises(CheckError):
        Session()._check_source("<wrong full fold reachability>","pcc.proof.allocator_rehash_fold_reachability",
                                text.replace(old,"Nothing()),Hit(query+1)]:"))
