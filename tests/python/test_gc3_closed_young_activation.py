"""CPython reference for the closed scalar/container workload."""
from pathlib import Path
import subprocess
import sys

import pytest


_SOURCE = Path(__file__).with_name("fixtures") / "gc3_closed_young_activation.py"
_EXPECTED = b"7099\nREADY\n"


@pytest.mark.integration
def test_closed_young_workload_cpython_reference():
    result = subprocess.run(
        [sys.executable, "-I", str(_SOURCE)], input=b"\n", capture_output=True, timeout=20,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, _EXPECTED, b"")
