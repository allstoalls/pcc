"""Actual record state and revalidation writes do not replace captured identities."""
from pathlib import Path
import subprocess
import sys
import pytest

from pcc.proof import extract_callback_record_state as state_extract
from pcc.proof import extract_callback_revalidation_writes as revalidate_extract
from pcc.proof.callback_record_state_source import record_state
from pcc.proof.callback_revalidation_writes_source import revalidate_write
from pcc.proof.callback_hold_ownership_source import Captured,EmptyRecord
from pcc.proof.memory import At,Bits,Count,Gone,Link,Mem,Null,State
from pcc.proof.runtime import nonneg

PROOF=Path(state_extract.__file__).parent

def test_source():
    assert state_extract.translate()==(PROOF/"callback_record_state_source.py").read_text()
    assert revalidate_extract.translate()==(PROOF/"callback_revalidation_writes_source.py").read_text()

@pytest.mark.parametrize("old,new",[
    ("store_i64(record, _CALLBACK_STATE, _CALLBACK_ZERO)","store_i64(record, _CALLBACK_OBJECT, _CALLBACK_ZERO)"),
    ("store_i64(record, _CALLBACK_STATE, _CALLBACK_DROPPED)","store_i64(record, _CALLBACK_OBJECT, _CALLBACK_DROPPED)"),
    ("store_i32(node, 16, load_i32(node, 16) | _COLLECTOR_FINALIZED_ZERO)",
     "store_i32(node, 0, load_i32(node, 16) | _COLLECTOR_FINALIZED_ZERO)"),
])
def test_wrong_metadata_write_refused(tmp_path,old,new):
    text=state_extract.SOURCE.read_text()
    assert old in text
    source=tmp_path/"collector.py"
    source.write_text(text.replace(old,new))
    with pytest.raises(ValueError):
        state_extract.translate(source)

def test_actual_metadata_projection():
    flags=Bits(False,False,False,False,False,True,False)
    original={(1,0):Link(At(2,0)),(2,0):Link(At(10,0)),(2,16):State(flags),
              (3,0):Link(At(10,0)),(3,8):Count(nonneg(0)),(10,0):Count(nonneg(7))}
    m=Mem(lambda b:lambda o:original.get((b,o),Gone()),lambda _:Gone(),11)
    observed=record_state(m,3,0,1)
    accepted=revalidate_write(observed,1,0,3,0,Captured(10,2,2,10,True,False),True,flags)
    assert accepted.heap(1)(0)==Link(At(2,0))
    assert accepted.heap(2)(16)==State(Bits(False,False,False,True,False,True,False))
    rejected=revalidate_write(observed,1,0,3,0,Captured(10,2,0,0,False,False),True,flags)
    assert rejected.heap(1)(0)==Link(Null()) and rejected.heap(3)(8)==Count(nonneg(2))
    for result in (observed,accepted,rejected):
        assert result.heap(3)(0)==Link(At(10,0)) and result.heap(10)(0)==Count(nonneg(7))
    blank=revalidate_write(m,1,0,3,0,EmptyRecord(),False,flags)
    assert blank.heap(1)(0)==Link(Null()) and blank.heap(3)(8)==Count(nonneg(0))

def test_independent(tmp_path):
    cert=tmp_path/"record-metadata.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_callback_record_identity_words.py"),
                     str(PROOF/"gc_callback_revalidation_writes.py")],["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=900)
        assert result.returncode==0,(result.stdout,result.stderr)
