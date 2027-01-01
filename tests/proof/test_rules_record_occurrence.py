"""The occurrence test tracks the family binder through the whole telescope."""
from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import rules_record_occurrence as rules
from pcc.proof.prelude import Cons, Just, Nil, No, Yes
from pcc.proof.rules_fits import small_same
from pcc.proof.rules_record import scope
from pcc.proof.rules_record_check import check_scope
from pcc.proof.rules_typing import Empty_
from pcc.proof.session import CheckError, Session
from tests.proof.test_rules import A, L, N, P, S, V
from tests.proof.test_rules_decide_total import tower_at
from tests.proof.test_rules_record_check import row

CLAIMS = '''
from pcc.proof.prelude import Both, Cons, Dec, Empty, Eq, Just, Nil, Pair, Refl, Tt, sym
from pcc.proof.rules_fits import Small
from pcc.proof.rules_normal import NeVar, NfNeutral, Tower
from pcc.proof.rules_record import Terms, scope
from pcc.proof.rules_record_occurrence import (
    Independent, Record, append, classify_at, combined, domain_height, free, occurrence, qualifies, unmentioned,
)
from pcc.proof.rules_record_scan import contradiction
from pcc.proof.rules_reduction import Stay
from pcc.proof.rules_terms import Term, Var
from pcc.proof.rules_typing import Valid
from pcc.proof.runtime import Fn, Level, Nat, Type


def independent(i: Nat, t: Term, e: Eq[occurrence(i, Just(t)), False]) -> Independent[i, t]:
    return free(i, Just(t), e)


def no_reference(i: Nat, t: Term, h: Independent[i, t]) -> Eq[occurrence(i, Just(t)), False]:
    return unmentioned(i, Just(t), h)


def eligible[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], outer: Terms, kind: Term,
    g: Nat, k: Nat, c: Nat, ps: Terms, ts: Terms, valid: Valid[scope(scope(Cons(kind, outer), ps), ts)],
    ok: Small[domain_height(Cons(kind, outer), append(ps, ts), combined(Cons(kind, outer), ps, ts, valid)), n],
) -> Dec[Record[g, k, c, ps, ts]]:
    return classify_at(n, low, tower, outer, kind, g, k, c, ps, ts, valid, ok)


def no_roll(h: Record[1, 0, 1, Nil(), Cons(Var(0), Nil())]) -> Empty:
    match qualifies(1, 0, 1, Nil(), Cons(Var(0), Nil()), Both(Pair(Var(0), Both(Stay(), NfNeutral(NeVar()))), Tt()), h):
        case Both(_, Both(_, absent)):
            return contradiction(sym(absent(0)(Refl())))
'''


def test_the_claims_hold():
    Session()._check_source("<domains>", "domains", CLAIMS)


def test_a_test_that_forgets_the_binder_is_refused():
    text = Path(rules.__file__).read_text()
    old = "return occurrence(i, normal_at(ts, h, i))"
    assert text.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<wrong slot>", "wrong_slot", text.replace(old, "return occurrence(0, normal_at(ts, h, i))"))


def typed_domains(kind, ps, ts):
    ctx = Cons(kind, Nil())
    base = check_scope(3, Nil(), Empty_(), row(kind))
    params = check_scope(3, ctx, base.value, ps)
    valid = check_scope(3, scope(ctx, ps), params.value, ts)
    assert isinstance(valid, Just)
    n = rules.domain_height(ctx, rules.append(ps, ts), rules.combined(ctx, ps, ts, valid.value))
    return n, valid.value


@pytest.mark.parametrize("kind, ps, ts, expected", [
    (S(0), row(), row(V(0)), No),
    (S(0), row(), row(P(N(), V(1))), No),
    (S(1), row(), row(P(S(0), V(0))), Yes),
    (S(0), row(), row(A(L(S(0), N()), V(0))), Yes),
    (S(0), row(), row(N(), V(1)), No),
    (S(1), row(), row(S(0), V(0)), Yes),
    (P(S(0), S(0)), row(S(0)), row(V(0)), Yes),
    (P(S(0), S(0)), row(S(0)), row(A(V(1), V(0))), No),
    (P(S(0), S(0)), row(S(0)), row(N(), A(V(2), V(1))), No),
])
def test_resolve_a_checked_telescope_without_input_flags(kind, ps, ts, expected):
    n, valid = typed_domains(kind, ps, ts)
    answer = rules.classify_at(n, None, tower_at(n), Nil(), kind, 1, 0, 1, ps, ts, valid, small_same(n))
    assert isinstance(answer, expected)
