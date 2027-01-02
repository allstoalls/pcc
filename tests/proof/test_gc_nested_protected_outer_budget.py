"""Replay actual inner Ready source walk and joint outer-owner reserve."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract

PROOF=Path(extract.__file__).parent


def test_independent_nested_protected_outer_budget(tmp_path):
    cert=tmp_path/'nested-protected-outer-budget.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(cert),str(PROOF/'gc_nested_protected_outer_budget.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(cert)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=5400)
        assert result.returncode==0,(result.stdout,result.stderr)
