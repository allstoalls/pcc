"""Rechecked source frame supplies the early physical candidate/count witnesses."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_callback_hold_ownership

PROOF=Path(extract.__file__).parent


def test_rearm_after_actual_recheck_sources():
    assert extract.translate()==(PROOF/"collector_source.py").read_text()
    assert extract.translate_disposal()==(PROOF/"collector_disposal_source.py").read_text()
    assert extract_callback_hold_ownership.translate()==(PROOF/"callback_hold_ownership_source.py").read_text()


def test_independent_rearm_after_recheck(tmp_path):
    cert=tmp_path/"rearm-after-recheck.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_rearm_after_recheck.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1500)
        assert result.returncode==0,(result.stdout,result.stderr)
