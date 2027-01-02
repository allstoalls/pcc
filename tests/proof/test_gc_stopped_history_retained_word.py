"""Actual retained and selected field Reads through the stopped source history."""
from pathlib import Path
import subprocess
import sys

PROOF=Path(__file__).resolve().parents[2]/'pcc/proof'


def test_independent_stopped_history_retained_word(tmp_path):
    certificate=tmp_path/'stopped-retained-reads.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),str(PROOF/'gc_stopped_history_retained_word.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=3600)
        assert result.returncode==0,(result.stdout,result.stderr)
