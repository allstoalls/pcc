"""Exact no-finalizer selection-array and flag/hold source bridge."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract

PROOF = Path(extract.__file__).parent


def test_current_quiet_hold_source():
    assert extract.translate_disposal() == (PROOF / "collector_disposal_source.py").read_text()


def test_independent_quiet_hold_entry(tmp_path):
    certificate = tmp_path / "quiet-hold-entry.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_quiet_hold_as_batch.py"), str(PROOF / "gc_actual_hold_history.py"),str(PROOF / "gc_hold_physical_registry.py")],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
