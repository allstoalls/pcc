"""Source-bound borrow withdrawal and alias membership."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract_scheduler_roster as extract

PROOF = Path(extract.__file__).parent


def test_current_alias_withdrawal_source():
    assert extract.translate() == (PROOF / "scheduler_roster_source.py").read_text()


def test_independent_cached_alias_history(tmp_path):
    cert = tmp_path / "alias-withdrawal.cert"
    for command in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "gc_scheduler_alias_history.py"), str(PROOF / "gc_scheduler_alias_registration_history.py"), str(PROOF / "gc_cached_root_physical_history.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
