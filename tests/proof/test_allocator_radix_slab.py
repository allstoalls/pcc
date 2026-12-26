"""Source-bound prefix proof for the successful slab registration loop."""
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.proof import extract_allocator_radix_slab as extract
from pcc.proof.session import CheckError, Session

PROOF = Path(extract.__file__).parent


def test_slab_projection_is_current():
    assert (PROOF / "allocator_radix_slab_source.py").read_text() == extract.translate()


@pytest.mark.parametrize("old,new", [
    ("while page_index < 16:", "while page_index < 15:"),
    ("_granule_bind_new_locked(base_key + page_index, span)",
     "_granule_bind_new_locked(base_key, span)"),
    ('leaf_slot, 0, ptr_diff(span, null()), "release"',
     'leaf_slot, 8, ptr_diff(span, null()), "release"'),
])
def test_changed_registration_loop_is_refused(tmp_path, old, new):
    original = extract.SOURCE.read_text()
    start = original.index("def _granule_register_slab_layout_locked(")
    end = original.index("def _granule_register_slab_locked(")
    fragment = original[start:end]
    assert old in fragment
    path = tmp_path / "allocator.py"
    path.write_text(original[:start] + fragment.replace(old,new) + original[end:])
    with pytest.raises(ValueError, match="actual radix publication"):
        extract.translate(path)


def test_slab_kernel_and_independent_certificate(tmp_path):
    cert = tmp_path / "slab.certificate"
    for command in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "allocator_radix_slab.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *command], cwd=PROOF.parents[1],
                                capture_output=True, text=True, timeout=90)
        assert result.returncode == 0, (result.stdout, result.stderr)
    assert cert.stat().st_size


def test_false_alias_proposition_is_rejected():
    source = (PROOF / "allocator_radix_slab.py").read_text()
    old = "Eq[offset(x,1)==offset(y,1),False]:"
    assert source.count(old) == 1
    with pytest.raises(CheckError) as error:
        Session()._check_source("<false slab alias>", "pcc.proof.allocator_radix_slab",
                                source.replace(old, "Eq[offset(x,1)==offset(y,1),True]:"))
    assert error.value.path == "<false slab alias>"
