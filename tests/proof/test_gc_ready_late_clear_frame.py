"""Actual clear slots, FIFO frame and late-row target liveness."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_gc_deferred_clear_branch

PROOF=Path(extract.__file__).parent


def test_actual_clear_slot_and_verdict_source():
    assert extract.translate_disposal()==(PROOF/'collector_disposal_source.py').read_text()
    assert extract_gc_deferred_clear_branch.translate()==(PROOF/'gc_deferred_clear_branch_source.py').read_text()


def test_independent_clear_frame_and_ready_admission(tmp_path):
    certificate=tmp_path/'late-clear-frame.cert'
    modules=[str(PROOF/name) for name in ('gc_deferred_clear_slot_frame.py','gc_ready_late_queue_admission.py')]
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),*modules],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=2400)
        assert result.returncode==0,(result.stdout,result.stderr)
