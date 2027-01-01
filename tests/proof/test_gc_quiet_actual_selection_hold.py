"""No-finalizer path: physical selection, holds and the actual mark result."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract

PROOF = Path(extract.__file__).parent


def test_current_quiet_selection_hold_sources():
    assert extract.translate() == (PROOF / "collector_source.py").read_text()
    assert extract.translate_disposal() == (PROOF / "collector_disposal_source.py").read_text()


def test_independent_quiet_actual_selection_hold(tmp_path):
    certificate = tmp_path / "quiet-actual-selection-hold.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_quiet_actual_selection_hold.py")],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=3600)
        assert result.returncode == 0, (result.stdout, result.stderr)
