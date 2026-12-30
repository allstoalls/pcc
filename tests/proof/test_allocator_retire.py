"""Retirement source binding and the exact stable flat-table properties."""
import ast
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_allocator_retire as extract
from pcc.proof.allocator_retire_source import retire_word
from pcc.proof.allocator_hash_probe_source import Hit, Vacancy, probe
from pcc.proof.allocator_probe_roster_source import occupancy
from pcc.proof.prelude import Nothing
from pcc.proof.session import CheckError, Session

PROOF = Path(extract.__file__).parent


def test_actual_retirement_projection():
    assert extract.translate() == (PROOF/"allocator_retire_source.py").read_text()


@pytest.mark.parametrize("old,new", [
    ("store_i64(keys, slot * 8, -1)", "store_i64(keys, slot * 8, 0)"),
    ("if slot >= 0:", "if slot > 0:"),
    ("slot * 8, -1", "(slot+1) * 8, -1"),
    ("base_key + page_index)", "base_key)"),
    ("logical_shift_right_i64(base_key + page_index, 4) & 4095",
     "logical_shift_right_i64(base_key + page_index, 4) & 255"),
])
def test_changed_retirement_rejected(tmp_path,old,new):
    text=extract.SOURCE.read_text()
    node,=[n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name=="_granule_retire_slab_locked"]
    actual=ast.get_source_segment(text,node)
    assert old in actual
    changed=tmp_path/"allocator.py"
    changed.write_text(text.replace(actual,actual.replace(old,new)))
    with pytest.raises(ValueError):
        extract.translate(changed)


def test_kernel_and_independent_recheck(tmp_path):
    cert=tmp_path/"retire.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"allocator_retire.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        run=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=600)
        assert run.returncode==0,(run.stdout,run.stderr)


@pytest.mark.parametrize("old,new", [
    ("occupancy(lambda q:retire_word(read,Hit(slot),q),n),occupancy(read,n)]",
     "occupancy(lambda q:retire_word(read,Hit(slot),q),n),occupancy(read,n)+1]"),
    ("retire_word(read,Hit(slot),i)==retire_word(read,Hit(slot),j),False]:",
     "retire_word(read,Hit(slot),i)==retire_word(read,Hit(slot),j),True]:"),
])
def test_false_retirement_claim_is_rejected(old,new):
    text=(PROOF/"allocator_retire.py").read_text()
    assert text.count(old)==1
    with pytest.raises(CheckError):
        Session()._check_source("<false retired occupancy>", "pcc.proof.allocator_retire",
                                text.replace(old,new))


def test_concrete_surviving_chain_ignores_tombstones_not_empty_slots():
    # A collision chain wraps at the end. A tombstone is not an empty slot.
    keys=(12,17,0,0,0,0,0,9)
    roster=[7,0,1,2,3,4,5,6]
    before=keys.__getitem__
    after=lambda q:retire_word(before,Hit(7),q)
    miss=lambda q:retire_word(before,Vacancy(2),q)
    assert occupancy(before,8)==occupancy(after,8)==3
    assert probe(roster,after,12,Nothing())==Hit(0)
    assert probe(roster,after,17,Nothing())==Hit(1)
    assert probe(roster,after,9,Nothing())==Vacancy(7)
    assert all(miss(i)==before(i) for i in range(8))
    broken=lambda q:0 if q==7 else before(q)
    assert probe(roster,broken,12,Nothing())==Vacancy(7)
