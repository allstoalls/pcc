"""Bind both early queue routes and actual weak metadata slot roles."""
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_early_weakref as early, extract_weak_metadata as metadata
from pcc.proof.session import CheckError, Session

PROOF = Path(early.__file__).parent


def test_weak_sources_are_current():
    assert (PROOF / "early_weakref_source.py").read_text() == early.translate()
    assert (PROOF / "weak_metadata_source.py").read_text() == metadata.translate()


@pytest.mark.parametrize("old,new", [
    ("count += 1\n        wr = nxt", "count += 0\n        wr = nxt"),
    ("queued += 1\n            entry = nxt", "queued += 0\n            entry = nxt"),
    ("    py_incref(held)\n    tail =", "    py_incref(held)\n    py_incref(held)\n    tail ="),
    ("store_ptr(tail, _WEAKREF_NEXT, wr)", "store_ptr(tail, _WEAKREF_CALLBACK, wr)"),
])
def test_early_ownership_or_metadata_mutation_rejected(tmp_path, old, new):
    original = (early.ROOT / "py_weakref.py").read_text()
    assert old in original
    path = tmp_path / "weak.py"
    path.write_text(original.replace(old, new))
    with pytest.raises(ValueError):
        metadata.translate(weak=path)


def test_weak_target_role_cannot_be_strong(tmp_path):
    original = (early.ROOT / "freestanding_gc_object_slots.py").read_text()
    old = "elif family == 19:\n            slot_offset = 16 + cursor * 8\n            if cursor == 0:\n                role = 3"
    assert original.count(old) == 1
    path = tmp_path / "slots.py"
    path.write_text(original.replace(old, old[:-1] + "1"))
    with pytest.raises(ValueError):
        metadata.translate(slots=path)


def test_callback_queue_cannot_claim_zero_after_acquire():
    source = """
from pcc.proof.early_weakref_source import acquire, Queued
from pcc.proof.prelude import Eq, Refl

def false_acquire() -> Eq[acquire(Queued(0,lambda _:0),5).count,0]:
    return Refl()
"""
    with pytest.raises(CheckError):
        Session().check_source("false_weak_acquire", source)


def test_weak_metadata_independent_certificate(tmp_path):
    cert = tmp_path / "weak.cert"
    for args in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "early_weakref.py"),
         str(PROOF / "weak_metadata.py"), str(PROOF / "weak_metadata_reads.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1],
                                capture_output=True, text=True, timeout=240)
        assert result.returncode == 0, (result.stdout, result.stderr)
