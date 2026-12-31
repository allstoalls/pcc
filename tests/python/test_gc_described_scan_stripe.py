"""The real v1 described scanner and field mutations share the owner stripe."""
from pathlib import Path
import os
import subprocess
import pytest
from tests.owned_runtime_c_fixture import link_c_harness_bounded

@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_described_v1_scan_shares_field_stripe(tmp_path,threaded_pcc_runtime_archive):
    fixture=Path(__file__).with_name("fixtures")/"gc_described_scan_stripe.c"
    binary=tmp_path/"described-stripe"
    result=link_c_harness_bounded(fixture,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert result.returncode==0,result.stdout+result.stderr
    for _ in range(10):
        run=subprocess.run([binary,"1"],capture_output=True,text=True,timeout=30,
            env=dict(os.environ,PCC_GC_REFCOUNT_PROVENANCE_PROBE="0"))
        assert (run.returncode,run.stdout,run.stderr)==(
            0,"described premature=0 scan=-1\nwriter=0 waited=1\nwriter=1 waited=1\n","")
