"""Construct complete per-core footprint geometry from stable slot layouts."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_core_slot_slices
from tests.proof.test_gc_list_storage_identity import test_actual_list_creation_and_growth_storage_binding

PROOF=Path(extract.__file__).parent


def test_actual_core_footprint_source():
    assert extract_core_slot_slices.translate()==(PROOF/"core_slot_slices_source.py").read_text()
    test_actual_list_creation_and_growth_storage_binding()


def test_independent_actual_core_footprints(tmp_path):
    cert=tmp_path/"actual-core-footprints.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_actual_core_footprints.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=600)
        assert result.returncode==0,(result.stdout,result.stderr)
