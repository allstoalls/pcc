"""Actual Ready traversal rows retain the logical owner and the physical word."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_core_slot_slices
from pcc.proof import extract_gc_deferred_clear_branch

PROOF=Path(extract_core_slot_slices.__file__).parent


def test_source_visit_and_clear_contract():
    assert extract_core_slot_slices.translate()==(PROOF/'core_slot_slices_source.py').read_text()
    assert extract_gc_deferred_clear_branch.translate()==(PROOF/'gc_deferred_clear_branch_source.py').read_text()


def test_independent_actual_ready_visit_membership(tmp_path):
    certificate=tmp_path/'actual-ready-visit-membership.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),str(PROOF/'gc_ready_visit_membership.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=2400)
        assert result.returncode==0,(result.stdout,result.stderr)
