"""Exact acquire-walk source binding and independent certificate."""
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.proof import extract_allocator_radix_walk as extract
from pcc.proof.session import CheckError, Session

PROOF = Path(extract.__file__).parent


def test_walk_matches_source():
    assert (PROOF / "allocator_radix_walk_source.py").read_text() == extract.translate()


def test_changed_walk_digit_is_refused(tmp_path):
    original = extract.SOURCE.read_text()
    start = original.index("def _granule_radix_walk(")
    end = original.index("def _granule_radix_span_probe(")
    fragment = original[start:end]
    assert fragment.count("logical_shift_right_i64(key, 36)") == 1
    changed = tmp_path / "allocator.py"
    changed.write_text(original[:start] + fragment.replace(
        "logical_shift_right_i64(key, 36)", "logical_shift_right_i64(key, 24)"
    ) + original[end:])
    with pytest.raises(ValueError, match="actual radix walk"):
        extract.translate(changed)


def test_walk_kernel_and_independent_certificate(tmp_path):
    cert = tmp_path / "radix.certificate"
    for command in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "allocator_radix_walk.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *command], cwd=PROOF.parents[1],
                                capture_output=True, text=True, timeout=600)
        assert result.returncode == 0, (result.stdout, result.stderr)
    assert cert.stat().st_size


def test_false_absent_root_is_rejected():
    source = (PROOF / "allocator_radix_walk.py").read_text()
    old = "actual_walk(read,0,key),0]:"
    assert source.count(old) == 1
    with pytest.raises(CheckError) as error:
        Session()._check_source("<false absent root>", "pcc.proof.allocator_radix_walk",
                                source.replace(old, "actual_walk(read,0,key),1]:"))
    assert error.value.path == "<false absent root>"
