"""Actual registry-admission, private-copy, and release projections for history."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract_managed_pointer_insert, extract_managed_pointer_rehash
from pcc.proof import extract_managed_pointer_remove, extract_raw_alloc_rollback, extract_raw_birth_header

PROOF = Path(extract_managed_pointer_insert.__file__).parent


def test_current_registry_history_sources():
    for extract, name in (
        (extract_managed_pointer_insert, "managed_pointer_insert_source.py"),
        (extract_managed_pointer_rehash, "managed_pointer_rehash_source.py"),
        (extract_managed_pointer_remove, "managed_pointer_remove_source.py"),
        (extract_raw_alloc_rollback, "raw_alloc_rollback_source.py"),
        (extract_raw_birth_header, "raw_birth_header_source.py"),
    ):
        assert extract.translate() == (PROOF / name).read_text()


def test_independent_registry_history(tmp_path):
    certificate = tmp_path / "registry-source-history.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_registry_source_history.py"),str(PROOF / "gc_raw_terminal_history.py"),str(PROOF / "gc_raw_birth_history.py"),str(PROOF / "gc_ordinary_registry_frame.py"),str(PROOF / "gc_raw_live_identity.py"),str(PROOF / "gc_raw_ordinary_lifecycle.py"),str(PROOF / "gc_lifecycle_live_identity.py"),str(PROOF / "gc_cell_registry_history.py"),str(PROOF / "gc_legacy_cell_frame.py"),str(PROOF / "gc_mixed_cell_lifecycle.py"),str(PROOF / "gc_mixed_lifecycle_live.py")],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
