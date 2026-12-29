"""Both process-local collectors finish an ordinary forked incremental cycle."""
from pathlib import Path
import subprocess

import pytest

from tests.owned_runtime_c_fixture import link_c_harness_bounded


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_fork_resumes_incremental_cycle(tmp_path, threaded_pcc_runtime_archive):
    fixture = Path(__file__).with_name("fixtures") / "gc_incremental_fork_resume.c"
    binary = tmp_path / "incremental_fork_resume"
    built = link_c_harness_bounded(fixture, binary, runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode == 0, built.stdout + built.stderr
    for phase in (1, 2, 3):
        for _ in range(3):
            run = subprocess.run([binary, str(phase)], capture_output=True, text=True, timeout=30)
            result = f"phase={phase} completed=1 reclaimed=1 repeated=0 rooted=36864\n"
            assert (run.returncode, run.stdout, run.stderr) == (
                0, "child " + result + "parent " + result, ""
            )
