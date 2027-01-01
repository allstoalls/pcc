"""The captured callback array contains actual object identities, not node addresses."""
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_callback_record_capture as extract
from pcc.proof.callback_record_capture_source import capture_loop
from pcc.proof.memory import At, Count, Done, Gone, Link, Mem, Null, Raw, Unfinished
from pcc.proof.runtime import nonneg

PROOF=Path(extract.__file__).parent


def test_capture_source_is_current():
    assert extract.translate()==(PROOF/"callback_record_capture_source.py").read_text()


@pytest.mark.parametrize("old,new",[
    ("_CALLBACK_RECORD_BYTES = 16","_CALLBACK_RECORD_BYTES = 8"),
    ("store_ptr(record, _CALLBACK_OBJECT, obj)","store_ptr(record, _CALLBACK_OBJECT, node)"),
    ("store_i64(record, _CALLBACK_STATE, 0)","store_i64(record, _CALLBACK_STATE, 1)"),
    ("obj = load_ptr(node, 0)","obj = null()"),
])
def test_incorrect_capture_source_rejected(tmp_path,old,new):
    text=extract.SOURCE.read_text()
    assert old in text
    file=tmp_path/"collector.py"
    file.write_text(text.replace(old,new))
    with pytest.raises(ValueError):
        extract.translate(file)


def test_real_row_order_null_and_empty_node():
    original={(1,0):Link(At(2,0)),(1,8):Link(Null()),(1,16):Link(At(3,0)),
              (1,24):Link(At(5,0)),(2,0):Link(At(10,0)),(3,0):Link(Null()),(5,0):Link(At(11,0))}
    for offset in range(0,64,8):
        original[(4,offset)]=Raw()
    m=Mem(lambda b:lambda o:original.get((b,o),Gone()),lambda _:Gone(),12)
    assert isinstance(capture_loop(3,m,At(1,0),4,4,0),Unfinished)
    result=capture_loop(4,m,At(1,0),4,4,0)
    assert isinstance(result,Done)
    for i,pointer in enumerate([At(10,0),Null(),Null(),At(11,0)]):
        assert result.memory.heap(4)(i*16)==Link(pointer)
        assert result.memory.heap(4)(i*16+8)==Count(nonneg(0))
    for (b,o),word in original.items():
        if b!=4:
            assert result.memory.heap(b)(o)==word


def test_independent_capture(tmp_path):
    cert=tmp_path/"capture.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_callback_record_capture.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=600)
        assert result.returncode==0,(result.stdout,result.stderr)
