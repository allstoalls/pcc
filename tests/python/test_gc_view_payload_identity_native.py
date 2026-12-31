from pathlib import Path
import subprocess
import pytest
from tests.owned_runtime_c_fixture import link_c_harness_bounded

@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_view_payload_identity(tmp_path,threaded_pcc_runtime_archive):
    source=Path(__file__).with_name("fixtures")/"gc_view_payload_identity.c"
    binary=tmp_path/"payload_identity"
    built=link_c_harness_bounded(source,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    for _ in range(5):
        run=subprocess.run([binary],capture_output=True,text=True,timeout=30)
        assert (run.returncode,run.stdout,run.stderr)==(0,"payload identity=4 absent geometry=4 null/tag/native=4\n","")
