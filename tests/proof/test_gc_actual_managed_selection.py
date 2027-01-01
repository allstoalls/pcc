"""A single actual layout roster supplies the disposal footprint witnesses."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract, extract_core_slot_slices, extract_class_slot_roles, extract_fixed_owner_slots

PROOF = Path(extract.__file__).parent


def test_current_managed_selection_sources():
    assert extract.translate_disposal() == (PROOF / "collector_disposal_source.py").read_text()
    for projector, name in (
        (extract_core_slot_slices, "core_slot_slices_source.py"),
        (extract_class_slot_roles, "class_slot_roles_source.py"),
        (extract_fixed_owner_slots, "fixed_owner_slots_source.py"),
    ):
        assert projector.translate() == (PROOF / name).read_text()


def test_independent_actual_managed_selection(tmp_path):
    certificate = tmp_path / "actual-managed-selection.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_actual_managed_selection.py")],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
