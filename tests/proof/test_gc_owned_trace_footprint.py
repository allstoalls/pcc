"""Actual ordinal layout and normalized allocation footprint."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract, extract_core_slot_slices
from tests.proof.test_gc_list_storage_identity import test_actual_list_creation_and_growth_storage_binding

PROOF=Path(extract.__file__).parent


def test_ordinal_footprint_source():
    assert extract_core_slot_slices.translate()==(PROOF/"core_slot_slices_source.py").read_text()
    test_actual_list_creation_and_growth_storage_binding()


def test_independent_owned_trace_footprint(tmp_path):
    cert=tmp_path/"owned-trace-footprint.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_owned_trace_footprint.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
