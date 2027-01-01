"""The physical described-slot proof must use the actual validator and visitor."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_described_fixed

PROOF=Path(extract_described_fixed.__file__).parent


def test_described_source_geometry():
    assert extract_described_fixed.translate()==(PROOF/"described_fixed_slots_source.py").read_text()
    assert extract_described_fixed.translate_repeated()==(PROOF/"described_repeated_slots_source.py").read_text()


def test_independent_admitted_owned_addresses(tmp_path):
    cert=tmp_path/"described-owned-addresses.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_described_owned_addresses.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
