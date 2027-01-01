"""Actual primary index dispatcher and physical hash lookup source."""
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_primary_index_find as extract, extract_side_slot, extract_allocator_side_cell
from pcc.proof.prelude import Just, Nothing
from pcc.proof.side_slot_source import usual_side_slot
from pcc.proof.memory import At, Count, Done, Gone, Link, Mem, Null
from pcc.proof.primary_index_find_source import primary_find
from pcc.proof.runtime import nonneg

PROOF=Path(extract.__file__).parent


def test_source():
    assert extract.translate()==(PROOF/"primary_index_find_source.py").read_text()


@pytest.mark.parametrize("old,new",[
    ("return int_to_ptr(atomic_load_i64(side, 0, \"acquire\"))",
     "return int_to_ptr(atomic_load_i64(side, 0, \"relaxed\"))"),
    ("index = (index + 1) & mask","index = (index + 2) & mask"),
    ("result * 16 + 8,","result * 16,"),
])
def test_source_drift_refused(tmp_path,old,new):
    text=extract.INDEX.read_text()
    assert old in text
    path=tmp_path/"index.py"
    path.write_text(text.replace(old,new))
    with pytest.raises(ValueError):
        extract.translate(path)


def test_hash_wrap_miss_and_side_word_priority():
    words={
        (10,0):Link(At(16,0)),(10,8):Link(At(47,0)),
        (10,16):Link(At(24,0)),(10,24):Link(At(48,0)),
        (10,32):Link(Null()),(10,40):Link(Null()),
        (10,48):Link(At(8,0)),(10,56):Link(At(46,0)),
        (12,0):Link(At(10,0)),(13,0):Count(nonneg(4)),
        (15,0):Link(At(49,0)),
    }
    m=Mem(lambda b:lambda o:words.get((b,o),Gone()),lambda _:Gone(),50)
    assert primary_find(m,At(16,0),Null(),At(12,0),At(13,0),2,3)==Done(m,At(47,0))
    assert primary_find(m,At(32,0),Null(),At(12,0),At(13,0),2,3)==Done(m,Null())
    assert primary_find(m,At(16,0),At(15,0),At(12,0),At(13,0),2,3)==Done(m,At(49,0))


def test_resolved_exact_cell_address_has_priority_over_hash():
    assert extract_side_slot.translate()==(PROOF/"side_slot_source.py").read_text()
    assert extract_allocator_side_cell.translate()==(PROOF/"allocator_side_cell_source.py").read_text()
    words={(15,16):Link(At(49,0)),(12,0):Link(At(10,0)),(13,0):Count(nonneg(4)),
           (10,0):Link(At(16,0)),(10,8):Link(At(47,0))}
    m=Mem(lambda b:lambda o:words.get((b,o),Gone()),lambda _:Gone(),50)
    for prefix in (32,48):
        for stride in (64,80,256):
            reciprocal=(4294967295+stride)//stride
            exact=usual_side_slot(stride,4,prefix,prefix+2*stride,reciprocal,15,0,0)
            assert exact==Just(At(15,16))
            assert primary_find(m,At(16,0),At(15,16),At(12,0),At(13,0),2,0)==Done(m,At(49,0))
            interior=usual_side_slot(stride,4,prefix,prefix+2*stride+1,reciprocal,15,0,0)
            assert interior==Nothing()
            assert primary_find(m,At(16,0),Null(),At(12,0),At(13,0),2,0)==Done(m,At(47,0))


def test_independent_lookup(tmp_path):
    cert=tmp_path/"primary-index-find.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"primary_index_find.py"),str(PROOF/"gc_primary_resolved_lookup.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1800)
        assert result.returncode==0,(result.stdout,result.stderr)
