"""GC worker ownership across a real Linux fork before counted preparation."""
from pathlib import Path
import subprocess

import pytest

from tests.owned_runtime_c_fixture import link_c_harness_bounded


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_fork_joins_only_the_process_local_worker(tmp_path, threaded_pcc_runtime_archive):
    fixture = Path(__file__).with_name("fixtures") / "gc_counted_worker_fork.c"
    binary = tmp_path / "worker_fork"
    built = link_c_harness_bounded(fixture, binary, runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode == 0, built.stdout + built.stderr
    for _ in range(3):
        run = subprocess.run([binary], capture_output=True, text=True, timeout=30)
        assert (run.returncode, run.stdout, run.stderr) == (
            0, "child joined copied handle, root intact\nparent joined own handle, root intact\n", ""
        )
