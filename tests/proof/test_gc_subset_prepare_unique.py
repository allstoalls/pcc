"""Source-bound subset record revalidation and duplicate exclusion."""
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_subset_prepare as extract

PROOF = Path(extract.__file__).parent


def test_subset_prepare_source_current():
    assert extract.translate() == (PROOF / "subset_prepare_source.py").read_text()


@pytest.mark.parametrize("old,new", [
    ("(load_i32(node, 16) & (_SUBSET_CANDIDATE | 64)) == 0", "(load_i32(node, 16) & 64) == 0"),
    ("store_i32(node, 16, _SUBSET_CANDIDATE)", "store_i32(node, 16, 0)"),
    ("count > 134217728", "count > 268435456"),
    ("if ptr_eq(load_ptr(node, 0), obj) != 0 and (load_i32", "if (load_i32"),
])
def test_subset_prepare_rejects_changed_admission(tmp_path, old, new):
    text = extract.SOURCE.read_text()
    assert text.count(old) >= 1
    changed = tmp_path / extract.SOURCE.name
    changed.write_text(text.replace(old, new, 1))
    with pytest.raises(ValueError, match="unsupported subset preparation source"):
        extract.translate(changed)


def test_independent_subset_prepare(tmp_path):
    cert = tmp_path / "subset-prepare.cert"
    for command in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "gc_actual_subset_mark.py"), str(PROOF / "gc_subset_source_flags.py"), str(PROOF / "gc_exact_subset_physical_candidate.py"), str(PROOF / "gc_actual_subset_written_flags.py"), str(PROOF / "gc_subset_prepare_bounds.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
