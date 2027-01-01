"""Typed indexed declarations carry a reduction to the exact result spine."""
from __future__ import annotations

import pytest

from pcc.proof.prelude import Just, Nil, Nothing
from pcc.proof.rules_mutual import Build, Family, Mutual, form, prepare
from pcc.proof.rules_typing import Empty_
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, P, S, Su, V, Z
from tests.proof.test_rules_record_check import row

CLAIMS = '''
from pcc.proof.prelude import Eq, Maybe
from pcc.proof.rules_mutual import Constructor, Group, Header, Result, Returns, Typed, owner, prepare, result
from pcc.proof.rules_record import Terms
from pcc.proof.rules_record_declaration import apply
from pcc.proof.rules_typing import Valid
from pcc.proof.runtime import Nat


def formation(n: Nat, outer: Terms, d: Valid[outer], g: Group) -> Maybe[Typed[outer, g]]:
    return prepare(n, outer, d, g)


def explicit(n: Nat, p: Nat, c: Constructor, h: Header) -> Maybe[Result[p, c, h]]:
    return result(n, p, c, h)


def declared_owner(p: Nat, c: Constructor, h: Header, r: Result[p, c, h]) -> Eq[apply(owner(p, c), r.args), r.form]:
    match r:
        case Returns(_, _, _, _, e, _, _, _):
            return e
'''


def test_checked_formation_and_result_head():
    Session()._check_source("<mutual>", "mutual", CLAIMS)


def typed(g):
    return prepare(5, Nil(), Empty_(), g)


PLAIN = Family(row(), 0)
INDEXED = Family(row(N()), 0)
AT_ZERO = Mutual(row(), row(INDEXED), row(Build(0, row(A(V(0), Z())), A(V(1), Z()))))
SIBLING = Mutual(row(), row(Family(row(S(0)), 1), PLAIN), row(Build(0, row(), A(V(0), V(1)))))
PARITY = Mutual(row(), row(INDEXED, INDEXED), row(
    Build(0, row(), A(V(0), Z())),
    Build(0, row(N(), A(V(2), V(0))), A(V(2), Su(V(1)))),
    Build(1, row(N(), A(V(1), V(0))), A(V(3), Su(V(1)))),
))


@pytest.mark.parametrize("group", [
    AT_ZERO, SIBLING, PARITY,
    Mutual(row(), row(PLAIN), row()),
    Mutual(row(S(0)), row(Family(row(V(0)), 0)), row(Build(0, row(V(0)), A(A(V(2), V(1)), V(0))))),
    Mutual(row(), row(PLAIN), row(Build(0, row(), A(L(S(0), V(0)), V(0))))),
])
def test_type_formation_precedes_positivity(group):
    assert isinstance(typed(group), Just)


@pytest.mark.parametrize("group", [
    Mutual(row(), row(), row()),
    Mutual(row(), row(PLAIN), row(Build(1, row(), V(0)))),
    Mutual(row(), row(PLAIN), row(Build(0, row(S(0)), V(1)))),
    Mutual(row(), row(Family(row(S(0)), 0)), row()),
    Mutual(row(), row(Family(row(V(0)), 0)), row()),
    Mutual(row(), row(INDEXED), row(Build(0, row(), A(V(0), N())))),
])
def test_bad_universes_scope_owners_and_index_types(group):
    assert typed(group) == Nothing()


@pytest.mark.parametrize("group", [
    Mutual(row(), row(PLAIN, PLAIN), row(Build(0, row(), V(1)))),
    Mutual(row(S(0)), row(PLAIN), row(Build(0, row(), A(V(1), N())))),
    Mutual(row(), row(PLAIN), row(Build(0, row(), P(N(), N())))),
])
def test_well_typed_wrong_head_or_changed_parameter(group):
    assert isinstance(form(5, Nil(), Empty_(), group), Just)
    assert typed(group) == Nothing()
