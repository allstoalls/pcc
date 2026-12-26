"""Source identity and independent checks for an actual radix publication."""
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.proof import extract_allocator_radix_publish as extract
from pcc.proof.session import CheckError, Session

PROOF = Path(extract.__file__).parent


def test_publication_projection_is_current():
    assert (PROOF / "allocator_radix_publish_source.py").read_text() == extract.translate()


@pytest.mark.parametrize("old,new", [
    ('leaf_slot, 0, ptr_diff(span, null()), "release"',
     'leaf_slot, 8, ptr_diff(span, null()), "release"'),
    ('store_ptr(span, 16, base)', 'store_ptr(span, 24, base)'),
    ('return ptr_add(int_to_ptr(leaf_bits), (key & 4095) * 8)',
     'return ptr_add(int_to_ptr(leaf_bits), (key & 2047) * 8)'),
])
def test_changed_publication_is_refused(tmp_path, old, new):
    original = extract.SOURCE.read_text()
    assert original.count(old) == 1
    changed = tmp_path / "allocator.py"
    changed.write_text(original.replace(old, new))
    with pytest.raises(ValueError, match="actual radix publication"):
        extract.translate(changed)


def test_publication_kernel_and_independent_certificate(tmp_path):
    cert = tmp_path / "publish.certificate"
    for command in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "allocator_radix_publish.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *command], cwd=PROOF.parents[1],
                                capture_output=True, text=True, timeout=90)
        assert result.returncode == 0, (result.stdout, result.stderr)
    assert cert.stat().st_size


def test_false_written_word_is_rejected():
    source = (PROOF / "allocator_radix_publish.py").read_text()
    old = "write_word(read,leaf,slot,span,leaf,slot),span]:"
    assert source.count(old) == 1
    with pytest.raises(CheckError) as error:
        Session()._check_source("<false radix publication>", "pcc.proof.allocator_radix_publish",
                                source.replace(old, "write_word(read,leaf,slot,span,leaf,slot),0]:"))
    assert error.value.path == "<false radix publication>"
