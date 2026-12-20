"""Paths through the current candidate graph, including interleaved visits."""

from itertools import product
from pathlib import Path

import pytest

from pcc.proof import reachability as model
from pcc.proof.session import CheckError, Session
from pcc.proof.vectors import lookup
from tests.proof.reachability_support import PAIRS, POSITIONS, _bits, replay_graph


def test_path_theorem_checks_in_the_kernel():
    checked = Session()
    checked.check_source("example", TWO_HOPS)
    assert "pcc.proof.reachability" in checked.modules


TWO_HOPS = """from pcc.proof.runtime import Nat
from pcc.proof.vectors import Fin
from pcc.proof.reachability import Begin, Visit, Path, Follow, Keep, Here, keep_registered_path

def certificate[n: Nat](a: Fin[n], b: Fin[n], c: Fin[n]) -> Path[
    n, a, Visit(Visit(Visit(Begin(), a, b, True), c, a, False), b, c, True), c
]:
    return Follow(Keep(Follow(Here())))
"""


@pytest.mark.parametrize(("before", "after"), [
    ("a, b, True", "a, b, False"),
    ("b, c, True", "a, c, True"),
    ("b, c, True), c", "b, c, True), a"),
])
def test_invalid_path_witness_is_rejected(before, after):
    with pytest.raises(CheckError):
        Session().check_source("invalid_path", TWO_HOPS.replace(before, after))


def test_three_object_replay_matches_independent_graph_walk():
    for edges, roots in product(range(64), range(8)):
        pending = [i for i in range(3) if roots & (1 << i)]
        reached = set()
        while pending:
            current = pending.pop()
            if current in reached:
                continue
            reached.add(current)
            for bit, (source, target) in enumerate(PAIRS):
                if current == source and edges & (1 << bit):
                    pending.append(target)
        assert replay_graph(edges, roots) == reached, (edges, roots)


def test_replay_does_not_count_a_visit_before_its_source_is_reached():
    a, b, c = POSITIONS
    trace = model.Visit(model.Visit(model.Begin(), b, c, True), a, b, True)
    first = model.replay(_bits(1), trace)
    assert lookup(first, b) and not lookup(first, c)
    assert lookup(model.replay(_bits(1), model.Visit(trace, b, c, True)), c)


@pytest.mark.parametrize(("original", "unsafe", "first_failure"), [
    ("strong and lookup(marks, source)", "lookup(marks, source)", "weak_unchanged"),
    ("strong and lookup(marks, source)", "strong and lookup(marks, target)", "keep_path"),
    ("update(marks, target, True) if live", "update(marks, target, False) if live", "preserve_update"),
    ("visit(replay(initial, previous), source, target, strong)",
     "visit(initial, source, target, strong)", "keep_path"),
    ("update(marks, root, True), root, trace", "marks, root, trace", "keep_registered_path"),
])
def test_checker_rejects_unsafe_propagation(original, unsafe, first_failure):
    source = Path(model.__file__).read_text(encoding="utf-8")
    assert source.count(original) == 1
    with pytest.raises(CheckError) as failure:
        Session().check_source("broken", source.replace(original, unsafe))
    assert failure.value.path == "<source>"
    assert failure.value.line > source.count("\n", 0, source.index("def " + first_failure))
