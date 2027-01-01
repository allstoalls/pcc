"""Fieldwise comparison is equivalent to comparison under every consumer."""
from __future__ import annotations

from pcc.proof import rules_record_equal as eq
from pcc.proof.prelude import Both, Pair, Refl, Tt
from pcc.proof.rules_erasure import beta, erase
from pcc.proof.rules_extensional import same
from pcc.proof.rules_record import Pack, Subject, fields, rebuild, use
from pcc.proof.rules_record_check import check_value, declaration
from pcc.proof.rules_reduction import ParBeta, ParVar, ParZero
from pcc.proof.rules_terms import ids
from pcc.proof.rules_typing import one_alike
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, P, V, Z
from tests.proof.test_rules_record_check import READERS, TYPES, dependent, row

CLAIMS = '''
from pcc.proof.rules_erasure import Ext
from pcc.proof.rules_record import Declaration, Member, Terms, Value, fields, rebuild, replace, scope, use
from pcc.proof.rules_record_equal import Agree, Equal, convert, eta, necessary, replace_equal, use_equal
from pcc.proof.rules_terms import Sort, Subst, Term
from pcc.proof.rules_typing import Typed
from pcc.proof.runtime import Nat, Pi


def expansion(readers: Terms, v: Value) -> Equal[readers, v, rebuild(readers, v)]:
    return eta(readers, v)


def arbitrary_body(readers: Terms, v: Value, w: Value, e: Equal[readers, v, w], t: Term) -> Ext[use(readers, v, t), use(readers, w, t)]:
    return use_equal(readers, v, w, e, t)


def converse(
    ctx: Terms, a: Term, types: Terms, readers: Terms, decl: Declaration[ctx, a, types, readers],
    v: Value, w: Value, dv: Member(ctx, a, types, v), dw: Member(ctx, a, types, w),
    uses: Pi[Term, lambda t: Ext[use(readers, v, t), use(readers, w, t)]],
) -> Equal[readers, v, w]:
    return necessary(ctx, a, types, readers, decl, v, w, dv, dw, uses)


def after_substitution(s: Subst, xs: Terms, ys: Terms, e: Agree(xs, ys)) -> Agree(replace(s, xs), replace(s, ys)):
    return replace_equal(s, xs, ys, e)


def transport(
    ctx: Terms, a: Term, types: Terms, readers: Terms, decl: Declaration[ctx, a, types, readers],
    v: Value, w: Value, dw: Member(ctx, a, types, w), e: Equal[readers, v, w],
    b: Term, i: Nat, db: Typed[scope(ctx, types), b, Sort(i)], t: Term, d: Typed[ctx, t, use(readers, v, b)],
) -> Typed[ctx, t, use(readers, w, b)]:
    return convert(ctx, a, types, readers, decl, v, w, dw, e, b, i, db, t, d)
'''


def test_the_claims_hold():
    Session()._check_source("<agreement>", "agreement", CLAIMS)


def test_recover_each_field_after_dependent_substitution():
    p = dependent()
    args = (1, p.model, p.valid, V(3), TYPES, READERS)
    decl = declaration(*args).value
    v = Subject(V(0))
    w = rebuild(READERS, v)
    dv, dw = (check_value(*args, decl, value).value for value in (v, w))
    e = eq.eta(READERS, v)
    all_uses = lambda t: eq.use_equal(READERS, v, w, e, t)
    recovered = eq.necessary(p.model, V(3), TYPES, READERS, decl, v, w, dv, dw, all_uses)
    assert isinstance(recovered.left, Pair) and isinstance(recovered.right.left, Pair)
    assert use(READERS, w, V(0)) == A(V(1), V(0))
    assert use(READERS, w, V(1)) == A(V(2), V(0))


def test_congruent_fields_can_compute_differently_under_binders():
    redex = A(L(N(), V(0)), Z())
    v, w = Pack(row(N(), redex)), Pack(row(N(), Z()))
    e = Both(same(erase(N())), Both(beta(redex, Z(), one_alike(redex, ParBeta(ParVar(), ParZero()))), Tt()))
    body = P(V(1), A(V(3), V(1)))
    assert use(READERS, v, body) != use(READERS, w, body)
    assert isinstance(eq.use_equal(READERS, v, w, e, body), Pair)
    assert isinstance(eq.replace_equal(ids, fields(READERS, v), fields(READERS, w), e), Both)
    assert eq.older(ids, w.args, 1) == Refl()
