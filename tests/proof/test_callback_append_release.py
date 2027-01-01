"""Source-bound appending of actual dropped-owner records and raw free."""
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_callback_append_release as extract
from pcc.proof.callback_append_release_source import append_records
from pcc.proof.memory import At, Count, Done, Gone, Link, Mem, Null, Raw
from pcc.proof.runtime import nonneg

PROOF=Path(extract.__file__).parent


def test_source():
    assert extract.translate()==(PROOF/"callback_append_release_source.py").read_text()


@pytest.mark.parametrize("old,new",[
    ("if load_i64(record, _CALLBACK_STATE) == _CALLBACK_DROPPED:", "if load_i64(record, _CALLBACK_STATE) == _CALLBACK_ZERO:"),
    ("store_ptr(survivors, survivor_count * 8, load_ptr(record, _CALLBACK_OBJECT))",
     "store_ptr(survivors, survivor_count * 8, null())"),
    ("free(records)", "free(survivors)"),
])
def test_source_drift_refused(tmp_path,old,new):
    text=extract.SOURCE.read_text()
    assert old in text
    path=tmp_path/"collector.py"
    path.write_text(text.replace(old,new))
    with pytest.raises(ValueError):
        extract.translate(path)


def test_prefix_suffix_and_record_retirement():
    original={
        (1,0):Link(At(10,0)), (1,8):Count(nonneg(1)),
        (1,16):Link(At(11,0)), (1,24):Count(nonneg(2)),
        (1,32):Link(Null()), (1,40):Count(nonneg(0)),
        (1,48):Link(At(12,0)), (1,56):Count(nonneg(2)),
        (2,0):Link(At(10,0)), (2,8):Raw(), (2,16):Raw(),
        (10,0):Count(nonneg(7)), (11,0):Count(nonneg(5)), (12,0):Count(nonneg(3)),
    }
    memory=Mem(lambda b:lambda o:original.get((b,o),Gone()),lambda _:Gone(),13)
    null=append_records(4,memory,Null(),4,2,1)
    assert null==Done(memory,1)
    result=append_records(4,memory,At(1,0),4,2,1)
    assert isinstance(result,Done) and result.value==3
    assert [result.memory.heap(2)(i*8) for i in range(3)]==[
        Link(At(10,0)),Link(At(11,0)),Link(At(12,0))]
    assert all(result.memory.heap(1)(i*8)==Gone() for i in range(8))
    assert [result.memory.heap(i)(0) for i in (10,11,12)]==[
        Count(nonneg(7)),Count(nonneg(5)),Count(nonneg(3))]


def test_independent_callback_append(tmp_path):
    certificate=tmp_path/"callback-append.cert"
    for command in (["-m","pcc.proof","export",str(certificate),str(PROOF/"gc_callback_append_run.py"),str(PROOF/"gc_callback_append_actual_suffix.py"),str(PROOF/"gc_callback_append_cost.py"),str(PROOF/"gc_callback_append_to_release.py"),str(PROOF/"gc_callback_actual_verdict_annotation.py"),str(PROOF/"gc_callback_prefix_to_append.py"),str(PROOF/"gc_callback_append_certified_decisions.py")],
                    ["-m","pcc.proof.recheck",str(certificate)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1800)
        assert result.returncode==0,(result.stdout,result.stderr)
