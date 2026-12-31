"""Large raw allocation rollback under process-local memory pressure."""
from pathlib import Path
import subprocess
import pytest
from tests.owned_runtime_c_fixture import link_c_harness_bounded


@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_raw_allocation_rollback(tmp_path, threaded_pcc_runtime_archive):
    source = Path(__file__).with_name("fixtures") / "gc_raw_alloc_rollback.c"
    binary = tmp_path / "rollback"
    built = link_c_harness_bounded(source,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode == 0, built.stdout + built.stderr
    for _ in range(5):
        run = subprocess.run([binary],capture_output=True,text=True,timeout=30)
        assert run.returncode == 0, (run.stdout,run.stderr)
        values = dict(pair.split("=") for pair in run.stdout.split())
        assert int(values["raw_result"]) == 0
        assert int(values["acquired"]) == int(values["released"]) == 1
        assert int(values["requested_delta"]) == 0
        assert values["cap"] == values["cap_after"]
        assert values["keys"] == values["keys_after"]
