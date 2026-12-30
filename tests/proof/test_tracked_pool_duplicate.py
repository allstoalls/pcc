"""Source identity and finite checker controls for pooled duplicate recycle."""
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_tracked_pool_duplicate as extract
from pcc.proof.session import CheckError, Session

PROOF = Path(extract.__file__).parent


def test_pool_projection_is_current():
    assert (PROOF / "tracked_pool_duplicate_source.py").read_text() == extract.translate()


@pytest.mark.parametrize(("old", "new"), [
    ("if merged != 0 and atomic_load_i32(", "if merged == 0 and atomic_load_i32("),
    (') == 0:\n        return malloc(_NODE_BYTES)', ') <= 1:\n        return malloc(_NODE_BYTES)'),
    ('"pcc_gc_tracked_node_pool_count"), 0, "acquire"', '"pcc_gc_tracked_node_pool_count"), 0, "relaxed"'),
    ('return malloc(_NODE_BYTES)', 'return malloc(_NODE_BYTES + 1)'),
    ("(index + probe) & (_SHARD_COUNT - 1)", "index & (_SHARD_COUNT - 1)"),
    ("load_i32(shard, _SHARD_POOL_COUNT) - 1", "load_i32(shard, _SHARD_POOL_COUNT) + 1"),
    ("store_i32(node, _NODE_SHARD, shard)", "store_i32(node, _NODE_SHARD, 0)"),
    ("if count >= _POOL_LIMIT:", "if count > _POOL_LIMIT:"),
    ("_POOL_LIMIT: i64 = 4096", "_POOL_LIMIT: i64 = 8192"),
])
def test_changed_pool_source_is_refused(tmp_path, old, new):
    # Static extraction rejection only; never compile a mutated collector.
    src = extract.TRACKING.read_text()
    assert old in src
    changed = tmp_path / "tracking.py"
    changed.write_text(src.replace(old, new))
    with pytest.raises(ValueError):
        extract.translate(tracking=changed)


def test_pool_kernel_and_independent_certificate(tmp_path):
    certificate = tmp_path / "tracked-pool.certificate"
    for args in (
        ["-m", "pcc.proof", "export", str(certificate), str(PROOF / "tracked_pool_duplicate.py")],
        ["-m", "pcc.proof.recheck", str(certificate)],
    ):
        run = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1], capture_output=True,
                             text=True, timeout=600)
        assert run.returncode == 0, (run.stdout, run.stderr)
    assert certificate.stat().st_size > 0


@pytest.mark.parametrize(("old", "new"), [
    ("Eq[has_donor(lengths), False]:\n    return empty_scan", "Eq[has_donor(lengths), True]:\n    return empty_scan"),
    ("Eq[skip_scan(False, total), False]", "Eq[skip_scan(False, total), True]"),
])
def test_false_empty_pool_claim_rejected(old, new):
    source = (PROOF / "tracked_pool_duplicate.py").read_text()
    assert source.count(old) == 1
    with pytest.raises(CheckError) as error:
        Session()._check_source("<false pool shortcut>", "pcc.proof.tracked_pool_duplicate",
                                source.replace(old, new))
    assert error.value.path == "<false pool shortcut>"


def test_false_donor_count_preservation_rejected():
    source = (PROOF / "tracked_pool_duplicate.py").read_text()
    old = "duplicate_count(count,donor,donor,dest),monus(count,1)"
    assert source.count(old) == 1
    with pytest.raises(CheckError) as error:
        Session()._check_source("<false donor unchanged>", "pcc.proof.tracked_pool_duplicate",
                                source.replace(old, "duplicate_count(count,donor,donor,dest),count"))
    assert error.value.path == "<false donor unchanged>"
