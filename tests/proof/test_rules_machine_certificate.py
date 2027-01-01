"""Machine claims are inputs to the certificate checker."""
from __future__ import annotations

from pcc.proof import rules_machine_certificate as cert
from pcc.proof.inspection import tower_at
from pcc.proof.prelude import Cons, Nil, No, Yes
from pcc.proof.rules_decide_total import bound
from pcc.proof.rules_locations import Local, Named
from pcc.proof.rules_machine_quote import Literal, Reference, encode
from pcc.proof.rules_normal import ground
from pcc.proof.rules_typing import Empty_, More, OfNum
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, Su, V, Z

CLAIMS = '''
from pcc.proof.prelude import Dec, Eq, Just
from pcc.proof.rules_decide_total import bound
from pcc.proof.rules_machine_certificate import Claim, Report, certify, compared, comparison, observed
from pcc.proof.rules_machine_quote import Image, decode
from pcc.proof.rules_normal import Halts, Tower
from pcc.proof.rules_record import Terms
from pcc.proof.rules_record_decide import conversion, yes
from pcc.proof.rules_record_occurrence import occurrence
from pcc.proof.rules_terms import Term
from pcc.proof.rules_typing import Valid
from pcc.proof.runtime import Bool, Fn, Level, Nat, Type


def untrusted[u: Level](
    ctx: Terms, v: Valid[ctx], d: Nat, t: Term, q: Image, low: Fn[Nat, Term, Type[u]], tower: Tower[bound(v, t), low],
) -> Dec[Report[ctx, t, d, q]]:
    return certify(ctx, v, d, t, q, low, tower)


def agrees(ctx: Terms, t: Term, u: Term, d: Nat, q: Image, w: Image,
           x: Report[ctx, t, d, q], y: Report[ctx, u, d, w], b: Bool,
           ok: Claim(comparison(ctx, t, u, d, q, w, x, y), b), ht: Halts[t], hu: Halts[u]) -> Eq[
    b, yes(conversion(t, u, ht, hu))
]:
    return compared(ctx, t, u, d, q, w, x, y, b, ok, ht, hu)


def matches(ctx: Terms, t: Term, d: Nat, q: Image, r: Report[ctx, t, d, q], i: Nat, b: Bool,
            ok: Eq[b, occurrence(i, Just(decode(d, q)))], h: Halts[t]) -> Eq[b, occurrence(i, Just(h.witness))]:
    return observed(ctx, t, d, q, r, i, b, ok, h)
'''


def test_checked_report_and_bridges():
    Session()._check_source("<machine-certificate>", "machine_certificate", CLAIMS)


def test_wrong_level_name_ill_typed_source_and_non_normal_quote():
    v = More(0, Empty_(), OfNum())
    ctx = Cons(N(), Nil())
    t = A(L(N(), V(0)), V(0))
    tower = tower_at([ground()], bound(v, t))
    q = Reference(Local(0))
    for bad in [Reference(Local(1)), Reference(Named(0)), Literal(0), encode(1, t)]:
        assert isinstance(cert.certify(ctx, v, 1, t, bad, None, tower), No)
    r = cert.certify(ctx, v, 1, t, q, None, tower).proof
    assert isinstance(cert.check_hit(ctx, t, 1, q, r, 0, True), Yes)
    assert isinstance(cert.check_hit(ctx, t, 1, q, r, 0, False), No)
    assert isinstance(cert.certify(Nil(), Empty_(), 0, V(0), Reference(Named(0)), None,
                                   tower_at([ground()], bound(Empty_(), V(0)))), No)


def test_false_positives_and_false_negatives_in_conversion():
    ctx, v = Nil(), Empty_()
    for other, expected in [(Z(), True), (Su(Z()), False)]:
        t, q, w = A(L(N(), V(0)), Z()), Literal(0), encode(0, other)
        x = cert.certify(ctx, v, 0, t, q, None, tower_at([ground()], bound(v, t))).proof
        y = cert.certify(ctx, v, 0, other, w, None, tower_at([ground()], bound(v, other))).proof
        args = ctx, t, other, 0, q, w, x, y
        assert isinstance(cert.check_conversion(*args, expected), Yes)
        assert isinstance(cert.check_conversion(*args, not expected), No)
