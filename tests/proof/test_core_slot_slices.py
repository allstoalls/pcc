"""Core bounded trace must remain bound to the actual visitor dispatch."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_core_slot_slices as extract

PROOF=Path(extract.__file__).parent

def test_projection_current():
    assert extract.translate()==(PROOF/"core_slot_slices_source.py").read_text()


@pytest.mark.parametrize("old,new",[
    ("call_void_ptr_i64_ptr(visitor, ptr_add(items, cursor * 8), 1, context)",
     "call_void_ptr_i64_ptr(visitor, ptr_add(items, cursor * 8), 3, context)"),
    ('entry_offset = entry_offset + abi_constant("object.dict_entry.value_offset")',
     'entry_offset = entry_offset + abi_constant("object.dict_entry.key_offset")'),
    ("cursor, limit, visitor, context, state_out", "cursor + 1, limit, visitor, context, state_out"),
    ("o, 0, 9223372036854775807, visitor, context, state",
     "o, 1, 9223372036854775807, visitor, context, state"),
    ("store_i64(state_out, 8, examined)","store_i64(state_out, 8, examined + 1)"),
])
def test_bad_slot_or_cursor_rejected(tmp_path,old,new):
    text=extract.SOURCE.read_text()
    # The described-layout call has a compact spelling; reject the actual
    # source change rather than allowing the negative control to be a no-op.
    if old not in text:
        old=old.replace(", ",",")
        new=new.replace(", ",",")
    assert old in text
    path=tmp_path/"slots.py"
    path.write_text(text.replace(old,new,1))
    with pytest.raises(ValueError,match="unsupported core"):
        extract.translate(path)


def test_independent_certificate(tmp_path):
    cert=tmp_path/"core-slots.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"core_slot_slices.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],
                              capture_output=True,text=True,timeout=600)
        assert result.returncode==0,(result.stdout,result.stderr)
