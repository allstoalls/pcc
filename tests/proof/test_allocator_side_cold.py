"""Source binding and checker controls for cold side publication."""
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.proof import extract_allocator_side_cold as extract
from pcc.proof.session import CheckError, Session

PROOF = Path(extract.__file__).parent


def test_cold_projection_is_current():
    assert (PROOF / "allocator_side_cold_source.py").read_text() == extract.translate()


@pytest.mark.parametrize(("old", "new"), [
    ('used + size > 65536', 'used + size >= 65536'),
    ('arena = page_alloc(65536)', 'arena = page_alloc(32768)'),
    ('store_i64(global_addr("pcc_allocator_side_arena_used"), 0, used + size)',
     'store_i64(global_addr("pcc_allocator_side_arena_used"), 0, used)'),
    ('atomic_store_i64(span, 40, side_bits, "release")',
     'atomic_store_i64(span, 40, side_bits, "relaxed")'),
    ('define_global_i64("pcc_allocator_side_arena_used", 0)',
     'define_global_i64("pcc_allocator_side_arena_used", 8)'),
])
def test_changed_cold_source_is_refused(tmp_path, old, new):
    # Source-only rejection controls; never compile a mutated allocator.
    source = extract.SOURCE.read_text()
    assert old in source
    changed = tmp_path / "allocator.py"
    changed.write_text(source.replace(old, new))
    with pytest.raises(ValueError):
        extract.translate(changed)


def test_cold_kernel_and_independent_certificate(tmp_path):
    receipt = tmp_path / "side-cold.certificate"
    for args in (
        ["-m", "pcc.proof", "export", str(receipt), str(PROOF / "allocator_side_cold.py")],
        ["-m", "pcc.proof.recheck", str(receipt)],
    ):
        checked = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1],
                                 capture_output=True, text=True, timeout=600)
        assert checked.returncode == 0, (checked.stdout, checked.stderr)
    assert receipt.stat().st_size > 0


def test_false_cold_lookup_is_rejected():
    source = (PROOF / "allocator_side_cold.py").read_text()
    old = "Eq[publication(0,0,0,0),0]"
    assert source.count(old) == 1
    with pytest.raises(CheckError) as error:
        Session()._check_source("<false cold lookup>", "pcc.proof.allocator_side_cold",
                                source.replace(old, "Eq[publication(0,0,0,0),1]"))
    assert error.value.path == "<false cold lookup>"
