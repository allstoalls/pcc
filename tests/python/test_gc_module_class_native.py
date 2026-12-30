"""Native canonical module-class identity across cold concurrent lookup."""
import os
from pathlib import Path
import subprocess
import pytest
from tests.owned_runtime_c_fixture import link_c_harness_bounded

@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_first_module_class_publication(tmp_path,threaded_pcc_runtime_archive):
    fixture=Path(__file__).with_name("fixtures")/"gc_module_class_first.c"
    binary=tmp_path/"module-class"
    built=link_c_harness_bounded(fixture,binary,runtime_archive=threaded_pcc_runtime_archive,
        extra_include_dirs=(Path(__file__).resolve().parents[2]/"pcc/runtime/src",))
    assert built.returncode==0,built.stdout+built.stderr
    for probe in ("0","2"):
        for _ in range(10):
            run=subprocess.run([binary],capture_output=True,text=True,timeout=40,
                               env=dict(os.environ,PCC_GC_REFCOUNT_PROVENANCE_PROBE=probe))
            assert (run.returncode,run.stdout,run.stderr)==(
                42,"workers=8 divergent=0 retained=1 roster=1\n","")
