"""Real C buffer ownership, shared views and late release callback semantics."""
from pathlib import Path
import subprocess
import pytest
from tests.owned_runtime_c_fixture import link_c_harness_bounded


@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_managed_buffer_cycle(tmp_path, threaded_pcc_runtime_archive):
    binary=tmp_path/"managed"
    source=Path(__file__).with_name("fixtures")/"gc_managed_buffer_cycle.c"
    built=link_c_harness_bounded(source,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    for _ in range(5):
        for rescue in (0,1,2):
            run=subprocess.run([binary,"1",str(rescue)],capture_output=True,text=True,timeout=30)
            assert (run.returncode,run.stdout,run.stderr)==(0,
                f"collected={4-int(rescue!=0)} released=1 retired={int(rescue!=2)} forward_released=0 forward_retired=1 rescued={int(rescue!=0)} callback_bad=0\n","")
