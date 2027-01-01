"""Core source geometry and distinct owned-reference addresses."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_core_slot_slices as extract

PROOF=Path(extract.__file__).parent


def test_source_ordinal_geometry():
    assert extract.translate()==(PROOF/"core_slot_slices_source.py").read_text()


def test_independent_core_address_uniqueness(tmp_path):
    cert=tmp_path/"core-owned-addresses.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_core_owned_addresses.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
