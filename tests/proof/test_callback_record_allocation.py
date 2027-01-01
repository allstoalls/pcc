"""Actual nonnegative capture entry has explicit zero and allocation bounds."""
from pathlib import Path
import pytest
from pcc.proof import extract_callback_record_allocation as extract
from pcc.proof.callback_record_allocation_source import capture_records
from pcc.proof.memory import Tables,Mem,At,Null,Link,Count,Raw,Gone,Done,Fault
from pcc.proof.prelude import Nil
from pcc.proof.runtime import nonneg

PROOF=Path(extract.__file__).parent

def test_source():
    assert extract.translate()==(PROOF/"callback_record_allocation_source.py").read_text()

@pytest.mark.parametrize("old,new",[
    ("if count > 576460752303423487:","if count > 1152921504606846975:"),
    ("records = malloc(count * _CALLBACK_RECORD_BYTES)","records = malloc(count * 8)"),
    ("if count <= 0:","if count < 0:"),
])
def test_changed_source_refused(tmp_path,old,new):
    text=extract.SOURCE.read_text()
    assert old in text
    p=tmp_path/"collector.py"
    p.write_text(text.replace(old,new))
    with pytest.raises(ValueError):
        extract.translate(p)

def test_allocation_and_capture():
    def world(room):
        return Tables(lambda _:Null(),lambda _:Nil(),lambda _:room,Nil(),True,lambda _:lambda _:False)
    original={(1,0):Link(At(2,0)),(1,8):Link(Null()),(2,0):Link(At(5,0))}
    m=Mem(lambda b:lambda o:original.get((b,o),Gone()),lambda _:Gone(),6)
    assert capture_records(world(False),m,At(1,0),0,0)==Done(m,Null())
    assert isinstance(capture_records(world(False),m,At(1,0),2,2),Fault)
    assert isinstance(capture_records(world(True),m,At(1,0),576460752303423488,2),Fault)
    result=capture_records(world(True),m,At(1,0),2,2)
    assert isinstance(result,Done) and result.value==At(6,0)
    assert result.memory.heap(6)(0)==Link(At(5,0))
    assert result.memory.heap(6)(8)==Count(nonneg(0))
    assert result.memory.heap(6)(16)==Link(Null())
    assert result.memory.heap(6)(24)==Count(nonneg(0))
    assert result.memory.heap(6)(32)==Gone()
    assert result.memory.next==7
    for (b,o),word in original.items():
        assert result.memory.heap(b)(o)==word
