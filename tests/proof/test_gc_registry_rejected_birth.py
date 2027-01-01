"""Failure of exact managed registration returns the raw allocation."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract_raw_alloc_rollback, extract_managed_pointer_insert

PROOF = Path(extract_raw_alloc_rollback.__file__).parent


def test_current_rejected_birth_sources():
    assert extract_raw_alloc_rollback.translate() == (PROOF / "raw_alloc_rollback_source.py").read_text()
    assert extract_managed_pointer_insert.translate() == (PROOF / "managed_pointer_insert_source.py").read_text()


def test_independent_gc_registry_rejected_birth(tmp_path):
    certificate = tmp_path / "registry-rejected-birth.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_registry_rejected_birth.py")],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
