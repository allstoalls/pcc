"""Decide claims made by an untrusted evaluator on the shared core.

The inputs to certify are raw syntax and a proposed readback. In
particular the caller need not justify any reduction or conversion.
Negative answers refute the same claim as positive answers prove.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import (
    Both, Dec, Eq, Just, No, Not, Pair, Refl, Yes, absurd, bnot, cong, decided, subst, sym, trans,
)
from pcc.proof.rules_decide_total import bound
from pcc.proof.rules_erasure import Ext
from pcc.proof.rules_locations import address
from pcc.proof.rules_machine import Read, Reading, convert, deterministic, execute
from pcc.proof.rules_machine_quote import Image, absent, decode, encode, hit, restore, scoped, valid
from pcc.proof.rules_normal import Halts, Normal, Tower
from pcc.proof.rules_raw_result import contradiction
from pcc.proof.rules_record import Terms
from pcc.proof.rules_record_decide import conversion, yes
from pcc.proof.rules_record_occurrence import occurrence
from pcc.proof.rules_reduction import Pars
from pcc.proof.rules_syntax import same_term
from pcc.proof.rules_terms import Term
from pcc.proof.rules_typing import Typed, Valid
from pcc.proof.runtime import Bool, Data, Fn, Level, Nat, Type


class Report[ctx: Terms, t: Term, d: Nat, q: Image](Data):
    pass


@dataclass(frozen=True)
class Certified[ctx: Terms, t: Term, d: Nat, q: Image](Report[ctx, t, d, q]):
    type_: Term
    source: Typed[ctx, t, type_]
    scope: Eq[scoped(d, q), True]
    path: Pars[t, decode(d, q)]
    normal: Normal[decode(d, q)]
    typed: Typed[ctx, decode(d, q), type_]


def reading(ctx: Terms, t: Term, d: Nat, q: Image, r: Report[ctx, t, d, q]) -> Reading[ctx, t]:
    return Read(r.type_, r.source, Pair(decode(d, q), Both(r.path, r.normal)), r.typed)


def identical(ctx: Terms, t: Term, d: Nat, q: Image, r: Report[ctx, t, d, q], x: Reading[ctx, t]) -> Eq[
    decode(d, q), x.halted.witness
]:
    return deterministic(t, reading(ctx, t, d, q, r).halted, x.halted)


def confirm(ctx: Terms, t: Term, d: Nat, q: Image, x: Reading[ctx, t], ok: Eq[scoped(d, q), True],
            same: Eq[decode(d, q), x.halted.witness]) -> Report[ctx, t, d, q]:
    return Certified(
        x.type_, x.source, ok,
        subst(lambda k: Pars[t, k], sym(same), x.halted.proof.left),
        subst(lambda k: Normal[k], sym(same), x.halted.proof.right),
        subst(lambda k: Typed[ctx, k, x.type_], sym(same), x.typed),
    )


def canonical(ctx: Terms, t: Term, d: Nat, x: Reading[ctx, t]) -> Report[ctx, t, d, encode(d, x.halted.witness)]:
    y = x.halted.witness
    return confirm(ctx, t, d, encode(d, y), x, valid(d, y), restore(d, y))


def verify(ctx: Terms, t: Term, d: Nat, q: Image, answer: Dec[Reading[ctx, t]]) -> Dec[Report[ctx, t, d, q]]:
    match answer:
        case No(none):
            return No(lambda r: none(reading(ctx, t, d, q, r)))
        case Yes(x):
            match same_term(decode(d, q), x.halted.witness):
                case No(apart):
                    return No(lambda r: apart(identical(ctx, t, d, q, r, x)))
                case Yes(same):
                    return decided(scoped(d, q), lambda ok: Yes(confirm(ctx, t, d, q, x, ok, same)),
                                   lambda no: No(lambda r: contradiction(trans(sym(no), r.scope))))


def certify[u: Level](
    ctx: Terms, v: Valid[ctx], d: Nat, t: Term, q: Image, low: Fn[Nat, Term, Type[u]], tower: Tower[bound(v, t), low],
) -> Dec[Report[ctx, t, d, q]]:
    return verify(ctx, t, d, q, execute(ctx, v, d, t, low, tower))


def Claim[P: Type](p: Dec[P], b: Bool) -> Type:
    match b:
        case True:
            return P
        case False:
            return Not[P]


def check_bit[P: Type](p: Dec[P], b: Bool) -> Dec[Claim(p, b)]:
    match b, p:
        case (True, _):
            return p
        case (False, Yes(x)):
            return No(lambda no: no(x))
        case (False, No(no)):
            return Yes(no)


def agrees[P: Type](p: Dec[P], b: Bool, h: Claim(p, b)) -> Eq[b, yes(p)]:
    match b, p:
        case (True, Yes(_)):
            return Refl()
        case (False, No(_)):
            return Refl()
        case (True, No(no)):
            return absurd(no(h))
        case (False, Yes(x)):
            return absurd(h(x))


def comparison(ctx: Terms, t: Term, u: Term, d: Nat, q: Image, w: Image,
               x: Report[ctx, t, d, q], y: Report[ctx, u, d, w]) -> Dec[Ext[t, u]]:
    return convert(ctx, t, u, reading(ctx, t, d, q, x), reading(ctx, u, d, w, y))


def check_conversion(ctx: Terms, t: Term, u: Term, d: Nat, q: Image, w: Image,
                     x: Report[ctx, t, d, q], y: Report[ctx, u, d, w], b: Bool) -> Dec[
    Claim(comparison(ctx, t, u, d, q, w, x, y), b)
]:
    return check_bit(comparison(ctx, t, u, d, q, w, x, y), b)


def same_hit(ctx: Terms, t: Term, d: Nat, q: Image, r: Report[ctx, t, d, q], i: Nat, x: Reading[ctx, t]) -> Eq[
    bnot(absent(address(d, i), q)), occurrence(i, Just(x.halted.witness))
]:
    return trans(hit(d, i, q, r.scope), cong(lambda k: occurrence(i, Just(k)), identical(ctx, t, d, q, r, x)))


def same_bool(x: Bool, y: Bool) -> Dec[Eq[x, y]]:
    match x, y:
        case (False, False):
            return Yes(Refl())
        case (True, True):
            return Yes(Refl())
        case (False, True):
            return No(contradiction)
        case (True, False):
            return No(lambda bad: contradiction(sym(bad)))


def check_hit(ctx: Terms, t: Term, d: Nat, q: Image, r: Report[ctx, t, d, q], i: Nat, b: Bool) -> Dec[
    Eq[b, occurrence(i, Just(decode(d, q)))]
]:
    match same_bool(b, bnot(absent(address(d, i), q))):
        case Yes(ok):
            return Yes(trans(ok, hit(d, i, q, r.scope)))
        case No(apart):
            return No(lambda e: apart(trans(e, sym(hit(d, i, q, r.scope)))))


def observed(ctx: Terms, t: Term, d: Nat, q: Image, r: Report[ctx, t, d, q], i: Nat, b: Bool,
             ok: Eq[b, occurrence(i, Just(decode(d, q)))], core: Halts[t]) -> Eq[b, occurrence(i, Just(core.witness))]:
    """Bridge a checked live occurrence to any run of the core."""
    e = deterministic(t, reading(ctx, t, d, q, r).halted, core)
    return trans(ok, cong(lambda k: occurrence(i, Just(k)), e))


def invariant[P: Type](x: Dec[P], y: Dec[P]) -> Eq[yes(x), yes(y)]:
    match x, y:
        case (Yes(_), Yes(_)):
            return Refl()
        case (No(_), No(_)):
            return Refl()
        case (Yes(p), No(no)):
            return absurd(no(p))
        case (No(no), Yes(p)):
            return absurd(no(p))


def compared(ctx: Terms, t: Term, u: Term, d: Nat, q: Image, w: Image,
             x: Report[ctx, t, d, q], y: Report[ctx, u, d, w], b: Bool,
             ok: Claim(comparison(ctx, t, u, d, q, w, x, y), b), ht: Halts[t], hu: Halts[u]) -> Eq[
    b, yes(conversion(t, u, ht, hu))
]:
    """Bridge a checked live Boolean to independently normalized operands."""
    p = comparison(ctx, t, u, d, q, w, x, y)
    return trans(agrees(p, b, ok), invariant(p, conversion(t, u, ht, hu)))
