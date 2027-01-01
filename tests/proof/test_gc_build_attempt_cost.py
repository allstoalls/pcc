"""Distinguish returned addresses, _add attempts and actual admissions."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_gc_build_attempt_cost as extract
from pcc.proof.gc_build_attempt_cost_source import Attempt,Units,build_units,work

PROOF=Path(extract.__file__).parent


def test_current_source():
    assert extract.translate()==(PROOF/"gc_build_attempt_cost_source.py").read_text()


def test_unmetered_scratch_and_rejected_rows():
    invalid=[Attempt(False,False,False,False)]*64
    duplicate=[Attempt(True,False,True,False)]*64
    failure=[Attempt(True,True,False,False)]*64
    assert build_units(invalid,True)==Units(64,0,0,0,0,128)
    assert build_units(duplicate,True)==Units(64,64,0,384,0,128)
    assert build_units(failure,False)==Units(64,64,64,0,0,0)
    assert work(invalid,True)==work(duplicate,True)==work(failure,False)==72


def test_independent(tmp_path):
    cert=tmp_path/"build-attempt-cost.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_build_attempt_cost.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=900)
        assert result.returncode==0,(result.stdout,result.stderr)
