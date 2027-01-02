"""Independent replay of actual weak target preservation on candidate miss."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract

PROOF=Path(extract.__file__).parent


def test_independent_late_reachable_preservation(tmp_path):
    cert=tmp_path/'late-reachable-preservation.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(cert),str(PROOF/'gc_late_reachable_preservation.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(cert)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=3600)
        assert result.returncode==0,(result.stdout,result.stderr)
