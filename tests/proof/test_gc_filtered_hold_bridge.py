"""The exact pointer compaction result is consumed by the hold loop."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract

PROOF=Path(extract.__file__).parent

def test_independent_filtered_hold_bridge(tmp_path):
    cert=tmp_path/"filtered-hold.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_filtered_hold_bridge.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
