"""Stable callback retirement derives physical slot and heap invariants."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract, extract_callback_hold_ownership, extract_late_weakref

PROOF = Path(extract.__file__).parent


def test_current_callback_history_roster_sources():
    assert extract.translate() == (PROOF / "collector_source.py").read_text()
    assert extract.translate_disposal() == (PROOF / "collector_disposal_source.py").read_text()
    assert extract_callback_hold_ownership.translate() == (PROOF / "callback_hold_ownership_source.py").read_text()
    assert extract_late_weakref.translate() == (PROOF / "late_weakref_source.py").read_text()


def test_independent_callback_history_roster(tmp_path):
    certificate = tmp_path / "callback-history-roster.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_callback_history_roster.py"),str(PROOF / "gc_physical_callback_window.py"),str(PROOF / "gc_callback_reclassified_history.py"),str(PROOF / "gc_callback_reclassified_observed.py"),str(PROOF / "gc_mixed_callback_window.py")],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=3600)
        assert result.returncode == 0, (result.stdout, result.stderr)
