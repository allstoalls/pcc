"""Actual Ready slot coverage and finite source NULL-word preservation."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_deferred_clear_branch
from pcc.proof import extract_core_slot_slices

PROOF=Path(__file__).resolve().parents[2]/'pcc/proof'


def test_source_clear_and_visit_contracts():
    assert extract_gc_deferred_clear_branch.translate()==(PROOF/'gc_deferred_clear_branch_source.py').read_text()
    assert extract_core_slot_slices.translate()==(PROOF/'core_slot_slices_source.py').read_text()


def test_clear_requires_real_null_store(tmp_path):
    root=Path(extract_gc_deferred_clear_branch.ROOT)
    for p in root.glob('*.py'):
        dest=tmp_path/p.name
        if p.name!='freestanding_gc_sweep_slots.py':
            dest.symlink_to(p.resolve())
            continue
        text=p.read_text()
        old='store_ptr(slot, 0, null())'
        assert text.count(old)==1
        dest.write_text(text.replace(old,'store_ptr(slot, 0, child)'))
    with pytest.raises(ValueError,match='pcc_gc_cycle_clear_slot'):
        extract_gc_deferred_clear_branch.translate(tmp_path)


def test_independent_stopped_null_history(tmp_path):
    certificate=tmp_path/'actual-stopped-null-history.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),str(PROOF/'gc_stopped_null_history.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=2400)
        assert result.returncode==0,(result.stdout,result.stderr)
