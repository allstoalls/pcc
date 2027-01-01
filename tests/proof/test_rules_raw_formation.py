"""Fuel-free formation covers accepted, ill-formed and negative groups."""
from __future__ import annotations

import pytest

from pcc.proof.inspection import decide_formation, inspect_auto, inspect_raw
from pcc.proof.prelude import No, Nothing, Yes
from pcc.proof.rules_extraction_examples import BAD, FAM, INDEXED, NEG, ROLL, TREE
from pcc.proof.rules_mutual import Build, Family, Mutual
from pcc.proof.rules_terms import Rec
from pcc.proof.rules_typing import Empty_
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, S, Su, V, Z, kernel_with_numbers
from tests.proof.test_rules_extraction import BOX, PLAIN, compare, declare
from tests.proof.test_rules_record_check import row
from tests.proof.test_rules_typed_group import PARAMS, permissions

CLAIMS = '''
from pcc.proof.prelude import Dec, Eq, Exists, Or
from pcc.proof.rules_mutual import Group, Typed
from pcc.proof.rules_normal import Tower
from pcc.proof.rules_raw_formation import (
    Finished, Finite, Next, Search, advance, formation, needed, progress, terminates,
)
from pcc.proof.rules_record import Terms
from pcc.proof.rules_terms import Term
from pcc.proof.rules_typing import Valid
from pcc.proof.runtime import Fn, Level, Nat, Type


def total(ctx: Terms, v: Valid[ctx], g: Group) -> Finite[Typed[ctx, g], formation(ctx, v, g)]:
    return terminates(ctx, v, g)


def step[u: Level, P: Type](
    p: Search[P], low: Fn[Nat, Term, Type[u]], tower: Tower[needed(p), low],
) -> Or[Exists[Dec[P], lambda d: Eq[p, Finished(d)]], Next(advance(p, low, tower), p)]:
    return progress(p, low, tower)
'''


def test_accessibility_and_progress_to_a_decision():
    Session()._check_source("<raw-formation>", "raw_formation", CLAIMS)


BETA = Mutual(row(), row(PLAIN), row(Build(0, row(), A(L(S(0), V(0)), V(0)))))
LOOP = Rec(L(N(), S(0)), V(0), L(N(), L(S(0), V(0))), Su(Su(Z())))
ITERATED = Mutual(row(), row(PLAIN), row(Build(0, row(), LOOP)))


@pytest.mark.parametrize("group,short", [(BETA, 0), (ITERATED, 3)])
def test_live_constructor_that_exhausted_the_bounded_entry(group, short):
    assert declare(kernel_with_numbers(), [], group, 0) == ["G0_0"]
    assert inspect_raw(short, row(), group) == Nothing()
    assert isinstance(inspect_auto(row(), group).value.value.decision, Yes)
    assert isinstance(inspect_auto(row(group), ROLL).value.value.decision, Yes)


@pytest.mark.parametrize("history,group,expected", [
    ([], ROLL, True), ([], INDEXED, True), ([], PARAMS, True), ([], BAD, False),
    ([FAM], TREE, True), ([FAM], NEG, False), ([BOX, FAM], TREE, True),
])
def test_same_decision_and_permissions_as_live_inspection(history, group, expected):
    reference = compare(group, expected, *history)
    b = inspect_auto(row(*reversed(history)), group).value
    assert isinstance(b.value.decision, Yes if expected else No)
    assert permissions(b.value, group) == permissions(reference, group)


@pytest.mark.parametrize("group", [
    Mutual(row(), row(), row()),
    Mutual(row(Z()), row(PLAIN), row()),
    Mutual(row(), row(Family(row(S(0)), 0)), row()),
    Mutual(row(), row(PLAIN), row(Build(1, row(), V(0)))),
    Mutual(row(), row(PLAIN), row(Build(0, row(S(0)), V(1)))),
    Mutual(row(), row(PLAIN, PLAIN), row(Build(0, row(), V(1)))),
    Mutual(row(S(0)), row(PLAIN), row(Build(0, row(), A(V(1), N())))),
])
def test_refutation_and_unpublishable_history(group):
    assert isinstance(decide_formation(row(), Empty_(), group), No)
    assert inspect_auto(row(), group) == Nothing()
    assert inspect_auto(row(group), ROLL) == Nothing()


def test_negative_prior_cannot_publish():
    assert inspect_auto(row(BAD), ROLL) == Nothing()
