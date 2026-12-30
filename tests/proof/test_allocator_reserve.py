"""Source-bound batch reservation, capacity growth and occupancy transition."""
import ast
import itertools
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_allocator_reserve as extract
from pcc.proof import allocator_reserve_source as source
from pcc.proof.allocator_probe_roster_source import occupancy
from pcc.proof.allocator_rehash_source import word, actual_count
from pcc.proof.session import CheckError, Session
from tests.python.runtime_body_model import load_functions

PROOF = Path(extract.__file__).parent


def test_reserve_projection_current():
    assert extract.translate() == (PROOF/"allocator_reserve_source.py").read_text()


@pytest.mark.parametrize("old,new", [
    ("count + additional", "count + additional - 1"),
    ("required > requested_cap // 2", "required > requested_cap"),
    ("requested_cap = requested_cap * 2", "requested_cap = requested_cap + 2"),
    ("return _granule_grow(requested_cap)", "return _granule_grow(cap)"),
    ("if ptr_is_null(table) != 0 or requested_cap != cap:",
     "if ptr_is_null(table) != 0 and requested_cap != cap:"),
])
def test_actual_reserve_mutation_rejected(tmp_path,old,new):
    text=extract.SOURCE.read_text()
    node,=[n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name=="_granule_reserve_locked"]
    original=ast.get_source_segment(text,node)
    assert old in original
    changed=tmp_path/"allocator.py"
    changed.write_text(text.replace(original,original.replace(old,new)))
    with pytest.raises(ValueError):
        extract.translate(changed)


def test_reserve_independent_certificate(tmp_path):
    cert=tmp_path/"reserve.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"allocator_reserve.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        run=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=600)
        assert run.returncode==0,(run.stdout,run.stderr)
    assert cert.stat().st_size


def test_false_half_bound_rejected():
    text=(PROOF/"allocator_reserve.py").read_text()
    old="Eq[count+16<=reserve_half(count,half),True]"
    assert old in text
    with pytest.raises(CheckError):
        Session()._check_source("<false batch reserve>","pcc.proof.allocator_reserve",text.replace(old,old.replace("True","False"),1))


@pytest.mark.parametrize("k",range(5))
@pytest.mark.parametrize("allocation_result",[0,-1])
def test_actual_reserve_matches_one_round_on_every_admitted_count(k,allocation_result):
    half=source.scale(128,k)
    cap=2*half
    calls=[]
    for count in range(half+1):
        calls.clear()
        env=dict(global_load_ptr=lambda _:4096,ptr_is_null=lambda p:int(p==0),
                 global_addr=lambda _:8,load_i64=lambda p,o:cap if p==4096 else count,
                 _granule_grow=lambda requested:(calls.append(requested),allocation_result)[1])
        load_functions(extract.SOURCE,{"_granule_reserve_locked"},env)
        expected=source.reserve_loop(count,half)
        assert expected==2*source.reserve_half(count,half)
        assert expected in (cap,2*cap) and count+16<=expected//2
        assert env["_granule_reserve_locked"](16)==(allocation_result if expected!=cap else 0)
        assert calls==([expected] if expected!=cap else [])
        assert source.grow_loop(256,k+int(expected!=cap))==expected


def test_null_table_still_grows_at_256_and_reports_failure():
    for result in (0,-1):
        calls=[]
        env=dict(global_load_ptr=lambda _:0,ptr_is_null=lambda p:int(p==0),
                 global_addr=lambda _:8,load_i64=lambda p,o:0,
                 _granule_grow=lambda cap:(calls.append(cap),result)[1])
        load_functions(extract.SOURCE,{"_granule_reserve_locked"},env)
        assert env["_granule_reserve_locked"](16)==result
        assert calls==[256]


@pytest.mark.parametrize("n",range(1,7))
def test_physical_occupancy_reflects_empty_fill_and_tombstone_reuse(n):
    for cells in itertools.product((0,1,3),repeat=n):
        read=lambda i:cells[i]
        before=occupancy(read,n)
        assert source.physical_rows(n)==list(range(n))
        assert actual_count(source.physical_rows(n),read,0)==sum(key>1 for key in cells)<=before
        for slot,old in enumerate(cells):
            if old not in (0,1):
                continue
            updated=lambda i:word(read,slot,7,i)
            assert occupancy(updated,n)==before+int(old==0)
            assert source.advance(before,[old==0])==occupancy(updated,n)


def test_arithmetic_boundary_for_sixteen_and_rounding():
    half=2**56
    for count in (0,half-16,half-15,half):
        cap=source.reserve_loop(count,half)
        assert count+16<=cap//2
        assert 64+cap*16+65535<2**63
        assert source.advance(count,[True]*16)<=cap//2<cap
