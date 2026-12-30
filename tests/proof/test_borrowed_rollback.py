"""Exact rollback projection and project-kernel rejection controls."""
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_borrowed_rollback as extract
from pcc.proof.session import CheckError, Session

PROOF = Path(extract.__file__).parent


def test_borrowed_projection_is_current():
    assert (PROOF / "borrowed_rollback_source.py").read_text() == extract.translate()


@pytest.mark.parametrize(("owner", "old", "new"), [
    ("tracking", "while ptr_eq(node, outer_head) == 0:", "while ptr_is_null(node) == 0:"),
    ("tracking", "if borrowed_young != 0:\n        return\n    store_i32", "if borrowed_young == 0:\n        return\n    store_i32"),
    ("tracking", "store_ptr(outer_head, _NODE_PREV, null())", "store_ptr(outer_head, _NODE_NEXT, null())"),
    ("index", 'atomic_store_i64(side, 0, 0, "release")\n        return node', 'atomic_store_i64(side, 0, ptr_diff(node, null()), "release")\n        return node'),
])
def test_changed_release_source_is_refused(tmp_path, owner, old, new):
    source = (extract.TRACKING if owner == "tracking" else extract.INDEX).read_text()
    assert old in source
    changed = tmp_path / "changed.py"
    changed.write_text(source.replace(old, new))
    with pytest.raises(ValueError):
        extract.translate(**{owner: changed})


def test_rollback_kernel_and_independent_certificate(tmp_path):
    certificate = tmp_path / "borrowed-rollback.certificate"
    for args in (
        ["-m", "pcc.proof", "export", str(certificate), str(PROOF / "borrowed_rollback.py")],
        ["-m", "pcc.proof.recheck", str(certificate)],
    ):
        run = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1], capture_output=True,
                             text=True, timeout=600)
        assert run.returncode == 0, (run.stdout, run.stderr)
    assert certificate.stat().st_size > 0


def test_false_sentinel_removal_is_rejected():
    source = (PROOF / "borrowed_rollback.py").read_text()
    old = "removed_before(append(prefix,[outer,*suffix]),outer),prefix]"
    assert source.count(old) == 1
    with pytest.raises(CheckError) as error:
        Session()._check_source("<false borrowed sentinel removal>", "pcc.proof.borrowed_rollback",
                                source.replace(old, "removed_before(append(prefix,[outer,*suffix]),outer),[outer,*prefix]]"))
    assert error.value.path == "<false borrowed sentinel removal>"
