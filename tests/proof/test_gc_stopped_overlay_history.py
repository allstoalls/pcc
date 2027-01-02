"""Finite admitted stopped source events carry their exact cut/inventory/late liveness."""
from pathlib import Path
import subprocess
import sys

PROOF=Path(__file__).resolve().parents[2]/'pcc/proof'


def test_independent_stopped_overlay_history(tmp_path):
    certificate=tmp_path/'stopped-overlay-history.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),str(PROOF/'gc_stopped_overlay_finite_history.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=2400)
        assert result.returncode==0,(result.stdout,result.stderr)
