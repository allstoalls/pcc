"""The private release roster gives up exactly its modeled owner credits."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract, extract_callback_hold_ownership

PROOF = Path(extract.__file__).parent


def test_current_owner_release_sources():
    assert extract.translate_disposal() == (PROOF / "collector_disposal_source.py").read_text()
    assert extract_callback_hold_ownership.translate() == (PROOF / "callback_hold_ownership_source.py").read_text()


def test_independent_gc_drop_owner_rows(tmp_path):
    certificate = tmp_path / "drop-owner-rows.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_drop_owner_rows.py"), str(PROOF / "gc_dropped_credit_budget.py")],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
