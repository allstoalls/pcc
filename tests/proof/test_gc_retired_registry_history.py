"""Actual retirement and registry history imply no hit for retired storage."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract, extract_managed_pointer_insert, extract_managed_pointer_remove

PROOF = Path(extract.__file__).parent


def test_current_retirement_and_history_sources():
    assert extract.translate_disposal() == (PROOF / "collector_disposal_source.py").read_text()
    assert extract_managed_pointer_insert.translate() == (PROOF / "managed_pointer_insert_source.py").read_text()
    assert extract_managed_pointer_remove.translate() == (PROOF / "managed_pointer_remove_source.py").read_text()


def test_independent_retired_registry_history(tmp_path):
    certificate = tmp_path / "retired-registry-history.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_retired_registry_history.py"),str(PROOF / "gc_disposal_slot_registry_frame.py")],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
