"""gc.disable() inhibits automatic old-generation work; explicit collection remains available."""
import subprocess
from pathlib import Path

from tests.owned_runtime_c_fixture import link_c_harness_bounded


def test_disabled_handover_keeps_candidates_until_an_enabled_exact_verdict(tmp_path, pcc_runtime_archive):
    fixture = Path(__file__).with_name("fixtures") / "gc_full_unreachable_scaling.c"
    binary = tmp_path / "disabled_cycle"
    linked = link_c_harness_bounded(fixture, binary, runtime_archive=pcc_runtime_archive)
    assert linked.returncode == 0, linked.stdout + linked.stderr
    # Disable during handover. The native control verifies that no candidate
    # was reclaimed, then enables and checks the complete exact result.
    result = subprocess.run([binary, "4096", "disabled"], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
    assert "reclaimed 4097 remainder 0" in result.stdout
