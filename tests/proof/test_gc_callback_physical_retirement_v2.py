"""Actual early recheck, corrected rearm and late retirement composition."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_callback_hold_ownership,extract_late_weakref

PROOF=Path(extract.__file__).parent


def test_actual_callback_physical_retirement_sources():
    assert extract.translate()==(PROOF/"collector_source.py").read_text()
    assert extract.translate_disposal()==(PROOF/"collector_disposal_source.py").read_text()
    assert extract_callback_hold_ownership.translate()==(PROOF/"callback_hold_ownership_source.py").read_text()
    assert extract_late_weakref.translate()==(PROOF/"late_weakref_source.py").read_text()


def test_independent_callback_physical_retirement(tmp_path):
    cert=tmp_path/"callback-physical-retirement.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_callback_physical_retirement_v2.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1800)
        assert result.returncode==0,(result.stdout,result.stderr)
