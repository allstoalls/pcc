"""The groups and pieces of the full collection: the runtime's source against the model."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import collector_groups_source, extract
from pcc.proof.session import CheckError, Session

PROOF = Path(collector_groups_source.__file__).parent
SOURCE = Path(extract.RUNTIME) / extract.GROUPS[0]


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "collector_groups_source.py").read_text("utf-8") == extract.translate_groups(), (
        "run python -m pcc.proof.extract groups > pcc/proof/collector_groups_source.py and repair the proofs"
    )


#: The theorems as they are to be read. Each states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.collection import Action, Edge, Member, Passed, Ref, Seed, inside, kept, marks_after, reclaimed
from pcc.proof.collector_groups import AllJoined, Among, Arranged, Linked, at_start, count_edges, join_all, joins_groups
from pcc.proof.collector_pieces import piece_frees_as_much, same_inside
from pcc.proof.memory import Memory, World
from pcc.proof.prelude import Eq, List
from pcc.proof.runtime import Bool, Fn, Nat, Pi


def from_the_start(
    fuel: Nat, w: World, live: Fn[Nat, Bool], m: Memory, edges: List[Edge], links: Linked[live, lambda x: x, lambda x: x, m],
    among: Among(live, edges), enough: Eq[0 + count_edges(edges) < fuel, True],
) -> AllJoined[live, lambda x: x, m, edges, join_all(fuel, w, m, edges)]:
    return joins_groups(fuel, w, live, 0, lambda x: x, m, edges, at_start(live, m, links), among, enough)


def nothing_is_lost(
    all: Fn[Nat, Bool], piece: Fn[Nat, Bool], heap: List[Edge], counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool],
    finalized: Fn[Nat, Bool], whole: List[Action], part: List[Action],
    within: Pi[Nat, lambda x: Fn[Eq[piece(x), True], Eq[all(x), True]]],
    apart: Pi[Nat, lambda s: Pi[Nat, lambda t: Fn[Member[Ref(s, t), heap], Eq[all(s), True], Eq[all(t), True], Eq[piece(s), piece(t)]]]],
    passed: Passed[all, heap, counts, held, rooted, finalized, whole],
    seeds: Pi[Nat, lambda y: Fn[Member[Seed(y), part], Eq[piece(y), True], Eq[kept(piece, heap, counts, held, rooted, finalized, y), True]]],
    x: Nat, here: Eq[piece(x), True], gone: Eq[reclaimed(all, marks_after(all, heap, whole).marked, x), True],
) -> Eq[reclaimed(piece, marks_after(piece, heap, part).marked, x), True]:
    return piece_frees_as_much(all, piece, heap, counts, held, rooted, finalized, whole, part, within, apart, passed, seeds, x, here, gone)
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


MUTANTS = {
    "a ring link is not exchanged": (
        "    store_ptr(first_root, _NODE_RING, load_ptr(second_root, _NODE_RING))\n", "    store_ptr(first_root, _NODE_RING, following)\n",
    ),
    "the other ring closes on itself": (
        "    store_ptr(second_root, _NODE_RING, following)\n", "    store_ptr(second_root, _NODE_RING, second_root)\n",
    ),
    "the parent is set the wrong way": (
        "    store_ptr(second_root, _NODE_PARENT, first_root)\n", "    store_ptr(second_root, _NODE_PARENT, second_root)\n",
    ),
    "the nodes are linked and not their roots": ("    second_root = _group_root(second)\n", "    second_root = second\n"),
    "one group is joined with itself": (
        "    if ptr_eq(first_root, second_root) != 0:\n        return\n    store_ptr(second_root", "    store_ptr(second_root",
    ),
    "the walk ends too early": ("    while ptr_eq(parent, node) == 0:\n        # Halve", "    while ptr_eq(parent, node) != 0:\n        # Halve"),
    "a node becomes its own parent": ("        store_ptr(node, _NODE_PARENT, above)\n", "        store_ptr(node, _NODE_PARENT, node)\n"),
}


@pytest.mark.parametrize("name", MUTANTS)
def test_a_wrong_source_has_no_proof(name, tmp_path):
    old, new = MUTANTS[name]
    text = SOURCE.read_text("utf-8")
    assert text.count(old) == 1, text.count(old)
    (tmp_path / SOURCE.name).write_text(text.replace(old, new), "utf-8")
    session = Session()
    session.load("pcc.proof.collector_rings")
    session.load("pcc.proof.collector_pieces")
    session._check_source("<mutant>", "wrong_groups_source", extract.translate_groups(str(tmp_path)))
    theorem = (PROOF / "collector_groups.py").read_text("utf-8").replace("pcc.proof.collector_groups_source", "wrong_groups_source")
    with pytest.raises(CheckError, match="<theorem>"):
        session._check_source("<theorem>", "wrong_groups", theorem)


def test_the_unchanged_source_passes_the_same_way(tmp_path):
    (tmp_path / SOURCE.name).write_text(SOURCE.read_text("utf-8"), "utf-8")
    session = Session()
    session._check_source("<mutant>", "same_groups_source", extract.translate_groups(str(tmp_path)))
    session._check_source("<theorem>", "same_groups", (PROOF / "collector_groups.py").read_text("utf-8").replace(
        "pcc.proof.collector_groups_source", "same_groups_source"
    ))
