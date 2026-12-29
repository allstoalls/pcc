"""Owned GC scanner admission, bounded channels and parked-owner transfer."""
from pathlib import Path
import subprocess

import pytest

from tests.owned_runtime_c_fixture import link_c_harness_bounded


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_scheduler_slot_scan_admission(tmp_path, threaded_pcc_runtime_archive):
    fixture = Path(__file__).with_name("fixtures") / "gc_scheduler_scan_admission.c"
    binary = tmp_path / "scheduler_scan"
    built = link_c_harness_bounded(fixture, binary, runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode == 0, built.stdout + built.stderr
    expected = "".join(f"family={i} stop=1 next=-2\n" for i in range(4))
    expected += "family=4 stop=0 next=-1\n"
    for capacity in (128, 129):
        for closed in (0, 1):
            for _ in range(3):
                run = subprocess.run([binary, "1", str(capacity), str(closed)],
                                     capture_output=True, text=True, timeout=30)
                assert (run.returncode, run.stderr) == (0, ""), run.stdout
                prefix = expected + f"capacity={capacity} closed={closed} reclaimed once"
                # With concurrent mutation the old snapshot can still have
                # reached the payload. In that case the explicit exact
                # collection, not the young-only pass, reclaims it.
                assert run.stdout in (prefix + " young=1 exact=0\n",
                                      prefix + " young=0 exact=1\n")
