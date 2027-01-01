"""Source-bound ordinal widths rather than just retained GC edge counts."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_gc_incremental_cost, extract_core_slot_slices, extract_fixed_owner_slots, extract_dict_tables

PROOF = Path(extract_gc_incremental_cost.__file__).parent


def test_current_managed_scan_cost_sources():
    for projector, name in (
        (extract_gc_incremental_cost, "gc_incremental_cost_source.py"),
        (extract_core_slot_slices, "core_slot_slices_source.py"),
        (extract_fixed_owner_slots, "fixed_owner_slots_source.py"),
        (extract_dict_tables, "dict_tables_source.py"),
    ):
        assert projector.translate() == (PROOF / name).read_text()


def test_independent_gc_managed_scan_cost(tmp_path):
    certificate = tmp_path / "gc-managed-scan-cost.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_managed_scan_cost.py")],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
