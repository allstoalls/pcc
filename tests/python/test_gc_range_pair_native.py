"""The immediate range state uses one actual field lease in both modes."""
import os
from pathlib import Path
import subprocess
import pytest

from tests.owned_runtime_c_fixture import link_c_harness_bounded

@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_range_pair_transaction_modes(tmp_path,threaded_pcc_runtime_archive):
    fixture=Path(__file__).with_name("fixtures")/"gc_range_pair_modes.c"
    binary=tmp_path/"range-pair"
    built=link_c_harness_bounded(fixture,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    for probe,mode in (("0",1),("2",0)):
        for _ in range(5):
            run=subprocess.run([binary],capture_output=True,text=True,timeout=30,
                env=dict(os.environ,PCC_GC_REFCOUNT_PROVENANCE_PROBE=probe))
            assert (run.returncode,run.stdout,run.stderr)==(
                42,f"mode={mode} premature=0 unique=4001 exhausted=1\n","")
