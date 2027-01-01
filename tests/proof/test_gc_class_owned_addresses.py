"""Class owned-address uniqueness from the actual visitor projection."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_class_slot_roles

PROOF=Path(extract_class_slot_roles.__file__).parent


def test_actual_class_slot_roles_source():
    assert extract_class_slot_roles.translate()==(PROOF/"class_slot_roles_source.py").read_text()


def test_independent_class_owned_uniqueness(tmp_path):
    cert=tmp_path/"class-owned-addresses.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_class_owned_addresses.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
