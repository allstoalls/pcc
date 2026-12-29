"""Native worker handle transfer at the counted-object admission boundary."""
from pathlib import Path
import subprocess

import pytest

from tests.owned_runtime_c_fixture import link_c_harness_bounded

@pytest.mark.parametrize("simultaneous", [0, 1])
def test_counted_preparation_joins_worker(tmp_path, threaded_pcc_runtime_archive, simultaneous):
    fixture = Path(__file__).with_name("fixtures") / "gc_counted_worker_join.c"
    binary = tmp_path / "worker"
    built = link_c_harness_bounded(fixture, binary, runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode == 0, built.stdout + built.stderr
    run = subprocess.run([binary, str(simultaneous)], capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stdout, run.stderr) == (
        0, "ready=1 worker=0 handle=0\ncounted allocation and root intact\n", ""
    )
