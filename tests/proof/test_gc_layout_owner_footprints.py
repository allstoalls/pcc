"""Source class and admitted descriptor slot geometry."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_class_slot_roles
from tests.proof.test_gc_class_owned_addresses import test_actual_class_slot_roles_source as class_source
from tests.proof.test_gc_described_owned_addresses import test_described_source_geometry as described_source
from tests.proof.test_gc_counted_descriptor_owned_addresses import test_source_counted_descriptor_geometry as counted_source

PROOF=Path(extract_class_slot_roles.__file__).parent


def test_actual_layout_owner_footprints():
    class_source()
    described_source()
    counted_source()


def test_independent_layout_owner_footprints(tmp_path):
    cert=tmp_path/"layout-owner-footprints.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_layout_owner_footprints.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1200)
        assert result.returncode==0,(result.stdout,result.stderr)
