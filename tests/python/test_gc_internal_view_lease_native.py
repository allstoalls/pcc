"""A chain of internal C leases must not be confused with external roots."""
from pathlib import Path
import subprocess
import pytest
from tests.owned_runtime_c_fixture import link_c_harness_bounded


@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_internal_view_lease_chain(tmp_path,threaded_pcc_runtime_archive):
    binary=tmp_path/"internal_lease"
    source=Path(__file__).with_name("fixtures")/"gc_internal_view_lease.c"
    built=link_c_harness_bounded(source,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    for _ in range(5):
        for callback in (0,1,2):
            run=subprocess.run([binary,"1",str(callback)],capture_output=True,text=True,timeout=30)
            assert (run.returncode,run.stdout,run.stderr)==(0,
                ("early rescue and disjoint dead view prepared\n" if callback==2 else "")+
                f"collected=8 live=0 forward_retired=3 forward_released=0 callback={callback}\n","")


@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_buffer_roster_count_under_stopped_world(tmp_path,threaded_pcc_runtime_archive):
    import re
    binary=tmp_path/"roster"
    source=Path(__file__).with_name("fixtures")/"gc_buffer_roster_concurrent.c"
    built=link_c_harness_bounded(source,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    for _ in range(5):
        run=subprocess.run([binary],capture_output=True,text=True,timeout=30)
        assert (run.returncode,run.stderr)==(0,""),run.stdout+run.stderr
        m=re.fullmatch(r"cuts=128 active=(\d+) pending=(\d+) acquisitions=(\d+)\n",run.stdout)
        assert m,run.stdout
        active,pending,acquisitions=map(int,m.groups())
        assert 1<=active<=128 and 0<=pending<=128 and acquisitions>=2
