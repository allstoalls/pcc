"""Actual rearm precedes reference clearing; do not assume cleared slots."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract

PROOF=Path(extract.__file__).parent


def test_independent_rearm_phase_contract(tmp_path):
    cert=tmp_path/"rearm-phase-contract.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_rearm_phase_contract.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1200)
        assert result.returncode==0,(result.stdout,result.stderr)
