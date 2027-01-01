"""Actual root protection and source history derive the stopped snapshot."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract
from tests.proof.test_gc_root_owner_witnesses import test_root_protection_source as check_protection_source

PROOF = Path(extract.__file__).parent


def test_current_protected_snapshot_sources():
    check_protection_source()
    assert extract.translate() == (PROOF / "collector_source.py").read_text()


def test_independent_gc_protected_source_snapshot(tmp_path):
    certificate = tmp_path / "protected-source-snapshot.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_protected_source_snapshot.py")],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
