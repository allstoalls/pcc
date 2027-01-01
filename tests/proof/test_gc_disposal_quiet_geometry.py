"""Source-bound fresh quiet geometry-to-retirement composition."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_core_slot_slices,extract_compiled

PROOF=Path(extract.__file__).parent


def test_quiet_geometry_projections():
    assert extract.translate()==(PROOF/"collector_source.py").read_text()
    assert extract.translate_disposal()==(PROOF/"collector_disposal_source.py").read_text()
    assert extract_core_slot_slices.translate()==(PROOF/"core_slot_slices_source.py").read_text()
    assert extract_compiled.translate()==(PROOF/"collector_counted_code.py").read_text()


def test_independent_quiet_geometry_retirement(tmp_path):
    cert=tmp_path/"quiet-geometry.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_disposal_quiet_geometry.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
