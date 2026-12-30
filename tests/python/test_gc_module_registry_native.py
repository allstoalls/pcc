"""Original runtime registry publication with concurrent first lookups."""
import os
from pathlib import Path
import subprocess
import pytest
from tests.owned_runtime_c_fixture import link_c_harness_bounded

@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_module_registry_first_publication(tmp_path,threaded_pcc_runtime_archive):
    fixture=Path(__file__).with_name("fixtures")/"gc_module_registry_first.c"
    binary=tmp_path/"module-registry"
    built=link_c_harness_bounded(fixture,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    for probe in ("0","2"):
        for _ in range(5):
            run=subprocess.run([binary],capture_output=True,text=True,timeout=40,env=dict(os.environ,PCC_GC_REFCOUNT_PROVENANCE_PROBE=probe))
            assert (run.returncode,run.stdout,run.stderr)==(
                42,"names=64 workers=8 divergent=0 retained=64\n","")
