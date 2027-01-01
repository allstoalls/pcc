"""Distinct live physical allocations permit several backings per owner."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_core_slot_slices

PROOF=Path(extract.__file__).parent


def test_actual_multi_backing_source():
    assert extract_core_slot_slices.translate()==(PROOF/"core_slot_slices_source.py").read_text()
    assert extract.translate_disposal()==(PROOF/"collector_disposal_source.py").read_text()


def test_independent_multi_backing_global_freshness(tmp_path):
    cert=tmp_path/"multi-backing-global-freshness.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_multi_backing_global_freshness.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=900)
        assert result.returncode==0,(result.stdout,result.stderr)
