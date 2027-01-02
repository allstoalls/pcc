"""Exact stopped event labels and closed physical-owner regression controls."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_core_slot_slices

PROOF=Path(__file__).resolve().parents[2]/'pcc/proof'


def test_source_visit_contract():
    assert extract_core_slot_slices.translate()==(PROOF/'core_slot_slices_source.py').read_text()


def test_independent_stopped_located_history(tmp_path):
    certificate=tmp_path/'stopped-located-history.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),str(PROOF/'gc_stopped_located_history.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=2400)
        assert result.returncode==0,(result.stdout,result.stderr)
