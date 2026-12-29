"""Raw frame owners request stopped scans; ordinary lists stay concurrent."""
from pathlib import Path
import subprocess

import pytest

from tests.owned_runtime_c_fixture import link_c_harness_bounded


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_private_frame_scans_require_stopped_world(tmp_path, threaded_pcc_runtime_archive):
    fixture = Path(__file__).with_name("fixtures") / "gc_private_scan_admission.c"
    binary = tmp_path / "private_scan"
    built = link_c_harness_bounded(fixture, binary, runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode == 0, built.stdout + built.stderr
    expected = "".join(f"family={i} stop={int(i < 5)}\n" for i in range(6))
    expected += "concurrent cycle complete; retained frame edges; reclaimed independent cycle once\n"
    for _ in range(3):
        run = subprocess.run([binary, "1"], capture_output=True, text=True, timeout=30)
        assert (run.returncode, run.stdout, run.stderr) == (0, expected, "")
