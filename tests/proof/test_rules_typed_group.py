"""Typed group inspection computes its own stable limits."""
from __future__ import annotations

import pytest

from pcc.proof import rules_budget_example, rules_typed_group as typed
from pcc.proof.inspection import inspect_formed, inspect_raw
from pcc.proof.prelude import Just, No, Nothing, Refl, Yes
from pcc.proof.rules_extraction import extract
from pcc.proof.rules_extraction_examples import BAD, FAM, INDEXED, NEG, ROLL, TREE
from pcc.proof.rules_fits import small_same
from pcc.proof.rules_group_input import flag
from pcc.proof.rules_mutual import Build, Family, Mutual
from pcc.proof.rules_record_equal import width
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, P, S, V, Z
from tests.proof.test_rules_extraction import BOX, CONTRA, DEPENDENT, compare, nested
from tests.proof.test_rules_mutual import PLAIN
from tests.proof.test_rules_record_check import row

CLAIMS = '''
from pcc.proof.prelude import Eq, Just
from pcc.proof.rules_extraction import Groups, State, answer
from pcc.proof.rules_fits import Small
from pcc.proof.rules_mutual import Group, Typed
from pcc.proof.rules_schedule import Plan
from pcc.proof.rules_typed_group import Limits, inspect, limits, stable, sufficient
from pcc.proof.runtime import Nat


def compute(gs: Groups, s: State[gs], g: Group, d: Typed[s.ctx, g]) -> Plan[Limits[gs, s, g, d]]:
    return limits(gs, s, g, d)


def answered(
    gs: Groups, s: State[gs], g: Group, d: Typed[s.ctx, g], b: Limits[gs, s, g, d], n: Nat, m: Nat,
    deep: Small[b.depth, n], enough: Small[b.fuel, m],
) -> Eq[inspect(n, m, gs, s, g, d), Just(b.value)]:
    return sufficient(gs, s, g, d, b, n, m, deep, enough)


def unchanged(
    gs: Groups, s: State[gs], g: Group, d: Typed[s.ctx, g], b: Limits[gs, s, g, d], n: Nat, m: Nat, i: Nat, j: Nat,
    a: Small[b.depth, n], c: Small[b.fuel, m], e: Small[b.depth, i], f: Small[b.fuel, j],
) -> Eq[answer(gs, g, inspect(n, m, gs, s, g, d)), answer(gs, g, inspect(i, j, gs, s, g, d))]:
    return stable(gs, s, g, d, b, n, m, i, j, a, c, e, f)
'''


def test_bounds_existence_and_stability():
    Session()._check_source("<budgets>", "budgets", CLAIMS)


def permissions(d, g):
    p = width(g.params)
    return tuple(flag(d.state.ctx, d.state.library, g, p, 0, d.inputs.parameters, j) for j in range(p))


ERASE = A(L(S(0), N()), V(0))
PARAMS = Mutual(row(S(0), ERASE), row(PLAIN), row())
NEGATIVE = Mutual(row(S(0)), row(PLAIN, PLAIN), row(
    Build(0, row(V(0)), A(V(2), V(1))), Build(1, row(P(V(0), N())), A(V(3), V(1))),
))


@pytest.mark.parametrize("gs,g,expected", [
    ([], ROLL, True), ([], BAD, False), ([], INDEXED, True),
    ([], Mutual(row(), row(PLAIN), row()), True),
    ([], Mutual(row(), row(PLAIN), row(Build(0, row(), V(0)))), True),
    ([], PARAMS, True), ([], NEGATIVE, True),
    ([], Mutual(row(S(0)), row(PLAIN, Family(row(V(0)), 0)), row()), True),
    ([], nested(P(ERASE, V(1))), True),
    ([], nested(P(P(V(0), N()), N())), False),
    ([FAM], TREE, True), ([FAM], NEG, False),
    ([BOX, BOX], nested(A(V(1), A(V(2), V(0)))), True),
    ([CONTRA, BOX], nested(A(V(2), V(0))), False),
    ([DEPENDENT], nested(A(A(V(1), N()), L(N(), V(1)))), True),
    ([DEPENDENT], nested(A(A(V(1), N()), L(N(), P(V(1), N())))), False),
])
def test_same_raw_groups_at_and_above_computed_limits(gs, g, expected):
    history = row(*reversed(gs))
    original = compare(g, expected, *gs)
    found = inspect_raw(5, history, g)
    assert isinstance(found, Just)
    b = found.value
    d = b.value
    assert isinstance(d.decision, Yes if expected else No)
    assert permissions(d, g) == permissions(original, g)
    for n, m in [(b.depth, b.fuel), (b.depth + 3, b.fuel), (b.depth, b.fuel + 2)]:
        answer = typed.inspect(n, m, history, d.state, g, d.typed)
        assert isinstance(answer, Just)
        assert type(answer.value.decision) is type(d.decision)
        assert permissions(answer.value, g) == permissions(d, g)
    assert b.enough(b.depth)(b.fuel)(small_same(b.depth))(small_same(b.fuel)) == Refl()
    if b.depth:
        assert typed.inspect(b.depth - 1, b.fuel, history, d.state, g, d.typed) == Nothing()
    if b.fuel:
        assert typed.inspect(b.depth, b.fuel - 1, history, d.state, g, d.typed) == Nothing()


def test_formation_is_separate_and_bad_history_does_not_publish_permissions():
    assert inspect_raw(3, row(BAD), ROLL) == Nothing()
    assert inspect_raw(4, row(), nested(Z())) == Nothing()
    assert isinstance(inspect_raw(3, row(), BAD).value.value.decision, No)


def test_checked_concrete_budget_and_nonzero_developments():
    b = rules_budget_example.bound()
    assert (b.depth, b.fuel) == (1, 0)
    earlier = extract(5, 5, row(), PARAMS).value
    formed = inspect_formed(row(), earlier.state, PARAMS, earlier.typed)
    assert formed.fuel > 0 and isinstance(formed.value.decision, Yes)
