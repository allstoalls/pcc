"""Actual candidate uniqueness and physical geometry imply global slot uniqueness."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_core_slot_slices

PROOF=Path(extract.__file__).parent


def test_selected_footprint_source():
    assert extract.translate()==(PROOF/"collector_source.py").read_text()
    assert extract.translate_disposal()==(PROOF/"collector_disposal_source.py").read_text()
    assert extract_core_slot_slices.translate()==(PROOF/"core_slot_slices_source.py").read_text()


def test_independent_selected_footprints(tmp_path):
    cert=tmp_path/"selected-footprints.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_selected_footprints.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=900)
        assert result.returncode==0,(result.stdout,result.stderr)
