"""The source-bound recheck/rearm/late-clear/disposal bridge."""
import ast
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract, extract_collector_finalization_schedule as schedule
from pcc.proof import extract_late_weakref as late
from pcc.proof.session import CheckError, Session
from pcc.proof.extract_primary_side_index import function

PROOF = Path(late.__file__).parent


def test_current_collection_sources():
    for name, generated in (
        ("collector_source.py", extract.translate()),
        ("collector_disposal_source.py", extract.translate_disposal()),
        ("collector_finalization_schedule_source.py", schedule.translate()),
        ("late_weakref_source.py", late.translate()),
    ):
        assert (PROOF / name).read_text() == generated


def test_rearm_uses_current_preclear_image():
    tree=ast.parse((Path(extract.RUNTIME)/"freestanding_gc_cycle_collector.py").read_text())
    body=ast.unparse(function(tree,"_collect"))
    recheck=body.index("_recheck_batch(unreachable, count)")
    assert recheck<body.index("| _COLLECTOR_WEAK_CANDIDATE",recheck)<body.index("pcc_gc_cycle_clear_referents(obj)")
    proof=ast.parse((PROOF/"collector_end_to_end.py").read_text())
    assert "lambda b: lambda o: False" in ast.unparse(function(proof,"rearm_site"))


@pytest.mark.parametrize("old,new", [
    ("_WEAKREF_TARGET = 16", "_WEAKREF_TARGET = 24"),
    ("    _close_late_window()\n    return count", "    return count"),
    ("        _restore_late_refs(head, load_ptr(tail_cell, 0))\n    _close_late_window()", "        pass\n    _close_late_window()"),
    ("store_ptr(wr, _WEAKREF_TARGET, null())", "store_ptr(wr, _WEAKREF_CALLBACK, null())"),
])
def test_changed_late_source_rejected(tmp_path, old, new):
    original = (late.ROOT / "py_weakref.py").read_text()
    assert old in original
    path = tmp_path / "py_weakref.py"
    path.write_text(original.replace(old, new))
    with pytest.raises(ValueError):
        late.translate(weak=path)


def test_changed_weak_candidate_rejected(tmp_path):
    source = (late.ROOT / "freestanding_gc_cycle_collector.py").read_text()
    old = "_COLLECTOR_WEAK_CANDIDATE = 16"
    assert old in source
    path = tmp_path / "collector.py"
    path.write_text(source.replace(old, "_COLLECTOR_WEAK_CANDIDATE = 32"))
    with pytest.raises(ValueError):
        late.translate(collector=path)


def test_late_clear_cannot_certify_node_overlap():
    # Falsifying the disjoint-block condition must fail in the kernel,
    # independent of source fingerprint tests.
    original = (PROOF / "late_weakref.py").read_text()
    old = "    outside: Eq[k.is_node(wr),False]\n"
    assert original.count(old) == 1
    with pytest.raises(CheckError) as error:
        Session()._check_source("<overlapping weak cell>", "pcc.proof.late_weakref",
                                original.replace(old, "    outside: Eq[k.is_node(wr),True]\n"))
    assert error.value.path == "<overlapping weak cell>"


def test_collection_composition_independent_certificate(tmp_path):
    certificate = tmp_path / "collection.cert"
    for args in (
        ["-m", "pcc.proof", "export", str(certificate), str(PROOF / "collector_end_to_end.py")],
        ["-m", "pcc.proof.recheck", str(certificate)],
    ):
        result = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1],
                                capture_output=True, text=True, timeout=600)
        assert result.returncode == 0, (result.stdout, result.stderr)


def test_discounting_a_missing_hold_is_conservative():
    from pcc.proof.candidate_revalidation import retain

    for total in range(64):
        for internal in range(64):
            for root in (False, True):
                for final in (False, True):
                    if retain(True, total, internal, True, root, final):
                        assert retain(True, total, internal, False, root, final)


def test_reverse_discount_is_not_certified():
    # The extra hold bit is not sound if the reference was not actually
    # acquired: for a single external reference it erases the only seed.
    source = """
from pcc.proof.prelude import Eq, Refl
from pcc.proof.candidate_revalidation import retain

def false_reverse() -> Eq[retain(True,1,0,True,False,True),True]:
    return Refl()
"""
    with pytest.raises(CheckError) as error:
        Session().check_source("false_reverse_hold", source)
    assert error.value.path == "<source>"
