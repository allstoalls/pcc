"""Independent checking of physical clear geometry and closing."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_core_slot_slices

PROOF=Path(extract.__file__).parent


def test_physical_geometry_source():
    assert extract.translate()==(PROOF/"collector_source.py").read_text()
    assert extract.translate_disposal()==(PROOF/"collector_disposal_source.py").read_text()
    assert extract_core_slot_slices.translate()==(PROOF/"core_slot_slices_source.py").read_text()


def test_independent_fresh_cover_and_closing(tmp_path):
    cert=tmp_path/"physical-geometry.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_disposal_physical_slot_freshness.py"),str(PROOF/"gc_disposal_closing_from_reads.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
