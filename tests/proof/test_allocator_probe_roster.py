"""Exact probe source, finite physical roster and bounded absence proof."""
import ast
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_allocator_probe_roster as extract
from pcc.proof import allocator_probe_roster_source as source
from pcc.proof.allocator_hash_probe_source import probe, Hit, Vacancy
from pcc.proof.prelude import Nothing
from pcc.proof.session import CheckError, Session
from tests.python.runtime_body_model import load_functions

PROOF = Path(extract.__file__).parent


def test_roster_projection_current():
    assert extract.translate() == (PROOF / "allocator_probe_roster_source.py").read_text()


@pytest.mark.parametrize("old,new", [
    ("index = (index + 1) & mask", "index = index + 1"),
    ("index = (index + 1) & mask", "index = (index + 2) & mask"),
    ("mask: i64 = cap - 1", "mask: i64 = cap"),
    ("candidate == 0", "candidate == -1"),
])
def test_actual_probe_mutation_rejected(tmp_path,old,new):
    text=extract.SOURCE.read_text()
    node,=[n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name=="_granule_find_slot"]
    original=ast.get_source_segment(text,node)
    assert old in original
    changed=tmp_path/"allocator.py"
    changed.write_text(text.replace(original,original.replace(old,new)))
    with pytest.raises(ValueError):
        extract.translate(changed)


def test_roster_kernel_independent_certificate(tmp_path):
    cert=tmp_path/"roster.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"allocator_probe_roster.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        run=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=600)
        assert run.returncode==0,(run.stdout,run.stderr)
    assert cert.stat().st_size


def test_false_roster_alias_rejected():
    text=(PROOF/"allocator_probe_roster.py").read_text()
    old="physical_index(bits,home,a)==physical_index(bits,home,b),False]"
    assert text.count(old)==1
    with pytest.raises(CheckError) as error:
        Session()._check_source("<false physical alias>", "pcc.proof.allocator_probe_roster",
                                text.replace(old,old.replace("False","True")))
    assert error.value.path=="<false physical alias>"


@pytest.mark.parametrize("bits", range(6))
def test_physical_roster_exhausts_each_admitted_capacity(bits):
    cap=source.power_two(bits)
    assert cap==2**bits
    for home in range(cap):
        roster=source.roster_from(bits,home,0,cap)
        assert roster==[(home+i)%cap for i in range(cap)]
        assert sorted(roster)==list(range(cap))
        for slot in range(cap):
            step=source.distance(cap,home,slot)
            assert 0<=step<cap
            assert source.physical_index(bits,home,step)==slot
    for value in range(cap+1):
        assert source.low_bits(bits,value)==value&(cap-1)


@pytest.mark.parametrize("bits", [1,2,3])
@pytest.mark.parametrize("tombstones", [True,False])
def test_actual_probe_bounded_on_every_nonfull_small_table(bits,tombstones):
    cap=2**bits
    count=0
    values=[]
    def read(p,o,order):
        nonlocal count
        assert p==4096 and order=="acquire" and o%8==0 and 0<=o//8<cap
        count+=1
        assert count<=cap
        return values[o//8]
    env={"atomic_load_i64":read,
         "logical_shift_right_i64":lambda v,n:(v%2**64)>>n,
         "wrapping_mul_i64":lambda a,b:(a*b)%2**64}
    load_functions(extract.SOURCE,{"_granule_find_slot"},env)
    targets=[next(k for k in range(1,256) if env["_granule_hash"](k)&(cap-1)==home)
             for home in range(cap)]
    for home,target in enumerate(targets):
        for occupied in range((1<<cap)-1):
            values=[0 if not (occupied>>i)&1 else (-1 if tombstones and i%2 else 1024+i)
                    for i in range(cap)]
            keys=lambda i:1 if values[i]==-1 else (values[i]+1 if values[i]>0 else 0)
            assert source.occupancy(keys,cap)==occupied.bit_count()
            zero=source.zero_slot(keys,cap)
            assert values[zero]==0
            assert source.physical_index(bits,home,source.distance(cap,home,zero))==zero
            roster=source.roster_from(bits,home,0,cap)
            prediction=probe(roster,keys,target+1,Nothing())
            assert isinstance(prediction,Vacancy)
            if not tombstones:
                assert source.vacancy_is_empty(prediction,keys)
            count=0
            actual=env["_granule_find_slot"](4096,cap,target)
            assert actual==-prediction.index-1
            assert count==source.probe_loads(roster,keys,target+1)<=cap
            # Existing match must win even if a tombstone precedes it.
            for step,i in enumerate(roster):
                if values[i]==0: break
                if step==0: continue
                former=values[i];values[i]=target
                count=0
                actual=env["_granule_find_slot"](4096,cap,target)
                assert actual==i and count==step+1
                values[i]=former
                break
