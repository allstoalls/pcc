"""Actual admitted stopped history yields the existing physical pre-append cut."""
from pathlib import Path
import subprocess
import sys

PROOF=Path(__file__).resolve().parents[2]/'pcc/proof'


def test_independent_stopped_overlay_ready_bridge(tmp_path):
    certificate=tmp_path/'stopped-overlay-ready-bridge.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),str(PROOF/'gc_stopped_overlay_ready_bridge.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=3600)
        assert result.returncode==0,(result.stdout,result.stderr)
