from pathlib import Path
import subprocess
import pytest
from tests.owned_runtime_c_fixture import link_c_harness_bounded

@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_positive_export_admission(tmp_path,threaded_pcc_runtime_archive):
    binary=tmp_path/"admission"
    source=Path(__file__).with_name("fixtures")/"gc_positive_export_admission.c"
    built=link_c_harness_bounded(source,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    for _ in range(5):
        run=subprocess.run([binary],capture_output=True,text=True,timeout=30)
        assert (run.returncode,run.stdout,run.stderr)==(0,
            "positive=-1 dead=1 skipped=0 graph=3 post-release=1 prepared=1/2 cycle=2\n","")
