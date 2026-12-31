"""Check the joined actual admission and graph-mark proof."""
from pathlib import Path
import subprocess
import sys

PROOF=Path(__file__).resolve().parents[2]/"pcc"/"proof"

def test_independent(tmp_path):
    certificate=tmp_path/"positive-export-overlay.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(certificate),
        str(PROOF/"positive_export_overlay.py")],check=True,timeout=900)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(certificate)],check=True,timeout=900)
