"""Source binding and project proof for repeated incremental census admission."""
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_incremental_admission as extract, extract_borrowed_rollback, extract_gc_admission_age
from pcc.proof.incremental_admission_source import actual_admit_after_fields
from pcc.proof.borrowed_rollback_source import actual_side_remove
from pcc.proof.memory import At,Count,Done,Gone,Link,Mem,Null
from pcc.proof.runtime import nonneg
from pcc.proof.session import CheckError, Session

PROOF=Path(extract.__file__).parent


def test_current_production_projection():
    assert extract.translate()==(PROOF/"incremental_admission_source.py").read_text()


@pytest.mark.parametrize("file,old,new",[
    ("collector","if py_gc_index_insert(obj, node) == 1:","if py_gc_index_insert(obj, node) == 0:"),
    ("collector","store_i64(block, _BLOCK_COUNT, used + 1)","store_i64(block, _BLOCK_COUNT, used + 2)"),
    ("collector","and (flags & young) == 0","and (flags & young) != 0"),
    ("allocator","store_i64(cursor, CELL_CURSOR_SLOT, 0)","store_i64(cursor, CELL_CURSOR_SLOT, 1)"),
    ("allocator","store_i64(cursor, CELL_CURSOR_CELL, 0)","store_i64(cursor, CELL_CURSOR_CELL, 1)"),
])
def test_source_changes_fail_closed(tmp_path,file,old,new):
    path=extract.COLLECTOR if file=="collector" else extract.ALLOCATOR
    source=path.read_text()
    assert old in source
    changed=tmp_path/path.name
    changed.write_text(source.replace(old,new))
    with pytest.raises(ValueError):
        extract.translate(**{file:changed})


def test_actual_stable_epoch_retries_and_next_epoch():
    assert extract_borrowed_rollback.translate()==(PROOF/"borrowed_rollback_source.py").read_text()
    assert extract_gc_admission_age.translate()==(PROOF/"gc_admission_age_source.py").read_text()
    words={(2,0):Link(Null()),(3,8):Count(nonneg(0))}
    m=Mem(lambda b:lambda o:words.get((b,o),Gone()),lambda _:Gone(),100)
    used=0
    for node in range(10,15):
        result=actual_admit_after_fields(m,At(1,0),At(node,0),At(2,0),At(3,0),used)
        assert isinstance(result,Done)
        m=result.memory
        used+=1
        for scratch in range(20,52):
            result=actual_admit_after_fields(m,At(1,0),At(scratch,0),At(2,0),At(3,0),used)
            assert isinstance(result,Done)
            assert result.memory.heap(2)(0)==Link(At(node,0))
            assert result.memory.heap(3)(8)==Count(nonneg(used))
            m=result.memory
        result=actual_side_remove(m,At(2,0))
        assert isinstance(result,Done)
        assert result.value==At(node,0)
        m=result.memory
        assert m.heap(2)(0)==Link(Null())
        assert m.heap(3)(8)==Count(nonneg(used))


def test_kernel_and_independent_recheck(tmp_path):
    cert=tmp_path/"admission.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"incremental_admission.py"),str(PROOF/"gc_admission_epoch_side.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        run=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=600)
        assert run.returncode==0,(run.stdout,run.stderr)


def test_wrong_duplicate_claim_is_rejected():
    source=(PROOF/"incremental_admission.py").read_text()
    old="Done(admitted(m,node,b,o,block,used),Tt())]:\n    occupied="
    new="Done(admitted(m,node,b,o,block,used+1),Tt())]:\n    occupied="
    assert source.count(old)==1
    with pytest.raises(CheckError):
        Session()._check_source("<wrong duplicate graph count>","pcc.proof.incremental_admission",source.replace(old,new))
