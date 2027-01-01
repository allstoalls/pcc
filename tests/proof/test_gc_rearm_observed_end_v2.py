"""Actual rearm output feeds the physical late weak and disposal stages."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_late_weakref

PROOF=Path(extract.__file__).parent


def test_observed_rearm_source():
    assert extract.translate()==(PROOF/"collector_source.py").read_text()
    assert extract.translate_disposal()==(PROOF/"collector_disposal_source.py").read_text()
    assert extract_late_weakref.translate()==(PROOF/"late_weakref_source.py").read_text()


def test_independent_observed_rearm_end(tmp_path):
    cert=tmp_path/"observed-rearm-end.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_rearm_observed_end_v2.py"),str(PROOF/"gc_callback_late_rows_observed_verdict.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1500)
        assert result.returncode==0,(result.stdout,result.stderr)
