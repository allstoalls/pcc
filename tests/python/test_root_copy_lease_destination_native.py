"""A worker transfers a counted stack owner into a caller-owned heap slot."""
from pathlib import Path
import subprocess

import pytest

from tests.owned_runtime_c_fixture import link_c_harness_bounded


@pytest.mark.integration
@pytest.mark.parametrize("split", [0, 1])
def test_stack_copy_to_heap_survives_source_thread_exit(tmp_path, threaded_pcc_runtime_archive, split):
    source = Path(__file__).with_name("fixtures") / "gc_root_copy_lease_destination.c"
    binary = tmp_path / "destination"
    build = link_c_harness_bounded(source, binary, runtime_archive=threaded_pcc_runtime_archive)
    assert build.returncode == 0, build.stdout + build.stderr
    run = subprocess.run([binary, str(split)], capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stdout.strip(), run.stderr) == (0, "ROOT_COPY_DESTINATION_OK", "")
