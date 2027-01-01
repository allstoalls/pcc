"""Quiet retirement consumes actual marker and flag/hold source outputs."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract
from tests.proof.test_gc_quiet_history_roster import test_quiet_history_and_roster_sources as base_sources

PROOF=Path(extract.__file__).parent


def test_quiet_mark_hold_retirement_source():
    base_sources()
    assert extract.translate()==(PROOF/"collector_source.py").read_text()
    assert extract.translate_disposal()==(PROOF/"collector_disposal_source.py").read_text()


def test_independent_quiet_actual_mark_hold(tmp_path):
    cert=tmp_path/"quiet-actual-mark-hold.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_quiet_actual_mark_hold.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*args],capture_output=True,text=True,timeout=1500)
        assert result.returncode==0,(result.stdout,result.stderr)
