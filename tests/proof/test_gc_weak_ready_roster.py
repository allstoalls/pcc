"""Independent replay of the actual Ready physical weak-candidate roster."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract

PROOF=Path(extract.__file__).parent


def test_independent_weak_ready_roster(tmp_path):
    cert=tmp_path/'weak-ready-roster.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(cert),str(PROOF/'gc_weak_ready_roster.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(cert)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=3600)
        assert result.returncode==0,(result.stdout,result.stderr)
