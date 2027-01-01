"""Decide equality of record observations by the machine's field loop.

At a fixed instance the parameters are already supplied. The loop sees
only the fields. Each field is compared on normal forms, including eta.
"""
from __future__ import annotations
from pcc.proof.prelude import (
    And, Both, Cons, Dec, Empty, Eq, Nil, No, Pair, Refl, Tt, Unit, Yes, absurd, cong,
)
from pcc.proof.rules_consistent import give, height
from pcc.proof.rules_erasure import Ext, across
from pcc.proof.rules_fits import Small, larger, one_less, small_left, small_right, small_then
from pcc.proof.rules_normal import Halts, Tower, first_part, halts_so_high, valid_height
from pcc.proof.rules_record import Declaration, Member, Supplied, Terms, Value, fields, observe
from pcc.proof.rules_record_equal import Agree, Equal, width
from pcc.proof.rules_record_scan import Compare, decide_fields
from pcc.proof.rules_reduction import alike_reduct, alike_turn
from pcc.proof.rules_short_normal import ext_decided
from pcc.proof.rules_terms import Subst, Term, ids, subst
from pcc.proof.rules_typing import Valid
from pcc.proof.runtime import Bool, Fn, Level, Nat, Pi, Type, impossible, suc
from pcc.proof.terminate import same_number


def conversion(x: Term, y: Term, hx: Halts[x], hy: Halts[y]) -> Dec[Ext[x, y]]:
    match hx, hy:
        case (Pair(k, Both(p, hk)), Pair(j, Both(q, hj))):
            match ext_decided(k, j, hk, hj):
                case Yes(e):
                    return Yes(across(k, j, x, y, alike_turn(alike_reduct(x, p)), e, alike_turn(alike_reduct(y, q))))
                case No(apart):
                    return No(lambda e: apart(across(x, y, k, j, alike_reduct(x, p), e, alike_reduct(y, q))))


def Halting(xs: Terms) -> Type:
    match xs:
        case Nil():
            return Unit
        case Cons(x, rest):
            return And[Halts[x], Halting(rest)]


def AtField(xs: Terms, ys: Terms, i: Nat) -> Type:
    match xs, ys, i:
        case (Cons(x, _), Cons(y, _), 0):
            return Ext[x, y]
        case (Cons(_, rest), Cons(_, tail), _):
            return AtField(rest, tail, i - 1)
        case (_, _, _):
            return Empty


def at_field(xs: Terms, ys: Terms, hx: Halting(xs), hy: Halting(ys), i: Nat) -> Dec[AtField(xs, ys, i)]:
    match xs, ys:
        case (Cons(x, rest), Cons(y, tail)):
            match hx, hy, i:
                case (Both(one, _), Both(two, _), 0):
                    return conversion(x, y, one, two)
                case (Both(_, left), Both(_, right), _):
                    return at_field(rest, tail, left, right, i - 1)
        case (_, _):
            return No(lambda e: e)


def length(xs: Terms, ys: Terms, e: Agree(xs, ys)) -> Eq[width(xs), width(ys)]:
    match xs, ys:
        case (Nil(), Nil()):
            return Refl()
        case (Cons(_, rest), Cons(_, tail)):
            match e:
                case Both(_, more):
                    return cong(suc, length(rest, tail, more))
        case (_, _):
            return impossible(e)


type Each[xs: Terms, ys: Terms] = Pi[Nat, lambda i: Fn[Eq[i < width(xs), True], AtField(xs, ys, i)]]


def each(xs: Terms, ys: Terms, e: Agree(xs, ys), i: Nat, bound: Eq[i < width(xs), True]) -> AtField(xs, ys, i):
    match xs, ys:
        case (Nil(), _):
            return impossible(bound)
        case (Cons(_, rest), Cons(_, tail)):
            match i, e:
                case (0, Both(h, _)):
                    return h
                case (_, Both(_, more)):
                    return each(rest, tail, more, i - 1, bound)
        case (_, _):
            return impossible(e)


def together(xs: Terms, ys: Terms, size: Eq[width(xs), width(ys)], all_fields: Each[xs, ys]) -> Agree(xs, ys):
    match xs, ys:
        case (Nil(), Nil()):
            return Tt()
        case (Cons(_, rest), Cons(_, tail)):
            return Both(all_fields(0)(Refl()), together(
                rest, tail, one_less(width(rest), width(tail), size), lambda i: lambda lt: all_fields(suc(i))(lt)
            ))
        case (_, _):
            return impossible(size)


def yes[P: Type](d: Dec[P]) -> Bool:
    match d:
        case Yes(_):
            return True
        case No(_):
            return False


def proof[P: Type](d: Dec[P], ok: Eq[yes(d), True]) -> P:
    match d:
        case Yes(h):
            return h
        case No(_):
            return impossible(ok)


def positive[P: Type](d: Dec[P], h: P) -> Eq[yes(d), True]:
    match d:
        case Yes(_):
            return Refl()
        case No(apart):
            return absurd(apart(h))


def comparisons(xs: Terms, ys: Terms, hx: Halting(xs), hy: Halting(ys)) -> Compare:
    # With parameters removed, both positions of the callback are the field index.
    return lambda arg: lambda field: yes(at_field(xs, ys, hx, hy, field))


def decide_rows(xs: Terms, ys: Terms, hx: Halting(xs), hy: Halting(ys)) -> Dec[Agree(xs, ys)]:
    match same_number(width(xs), width(ys)):
        case No(different):
            return No(lambda e: different(length(xs, ys, e)))
        case Yes(size):
            match decide_fields(0, width(xs), comparisons(xs, ys, hx, hy)):
                case Yes(h):
                    return Yes(together(xs, ys, size, lambda i: lambda lt: proof(at_field(xs, ys, hx, hy, i), h(i)(lt))))
                case No(apart):
                    return No(lambda e: apart(lambda i: lambda lt: positive(at_field(xs, ys, hx, hy, i), each(xs, ys, e, i, lt))))


def height_of(ctx: Terms, valid: Valid[ctx], s: Subst, types: Terms, xs: Terms, d: Supplied(ctx, s, types, xs)) -> Nat:
    match types, xs:
        case (Nil(), Nil()):
            return 0
        case (Cons(a, more), Cons(x, rest)):
            match d:
                case Both(dx, tail):
                    return larger(larger(valid_height(valid), height(subst(s, a), dx)),
                                  height_of(ctx, valid, lambda i: give(s, x, i), more, rest, tail))
        case (_, _):
            return impossible(d)


def left_low(i: Nat, j: Nat, n: Nat, h: Small[larger(i, j), n]) -> Small[i, n]:
    return small_then(i, larger(i, j), n, small_left(i, j), h)


def right_low(i: Nat, j: Nat, n: Nat, h: Small[larger(i, j), n]) -> Small[j, n]:
    return small_then(j, larger(i, j), n, small_right(i, j), h)


def halting[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: Terms, valid: Valid[ctx],
    s: Subst, types: Terms, xs: Terms, d: Supplied(ctx, s, types, xs), ok: Small[height_of(ctx, valid, s, types, xs, d), n],
) -> Halting(xs):
    match types, xs:
        case (Nil(), Nil()):
            return Tt()
        case (Cons(a, more), Cons(x, rest)):
            match d:
                case Both(dx, tail):
                    i = larger(valid_height(valid), height(subst(s, a), dx))
                    j = height_of(ctx, valid, lambda k: give(s, x, k), more, rest, tail)
                    return Both(
                        first_part(halts_so_high(n, low, tower, ctx, x, subst(s, a), valid, dx, left_low(i, j, n, ok))),
                        halting(n, low, tower, ctx, valid, lambda k: give(s, x, k), more, rest, tail, right_low(i, j, n, ok)),
                    )
        case (_, _):
            return impossible(d)


def bound(
    ctx: Terms, valid: Valid[ctx], a: Term, types: Terms, readers: Terms, decl: Declaration[ctx, a, types, readers],
    v: Value, w: Value, dv: Member(ctx, a, types, v), dw: Member(ctx, a, types, w),
) -> Nat:
    return larger(
        height_of(ctx, valid, ids, types, fields(readers, v), observe(ctx, a, types, readers, decl, v, dv)),
        height_of(ctx, valid, ids, types, fields(readers, w), observe(ctx, a, types, readers, decl, w, dw)),
    )


def decide[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: Terms, valid: Valid[ctx],
    a: Term, types: Terms, readers: Terms, decl: Declaration[ctx, a, types, readers],
    v: Value, w: Value, dv: Member(ctx, a, types, v), dw: Member(ctx, a, types, w),
    ok: Small[bound(ctx, valid, a, types, readers, decl, v, w, dv, dw), n],
) -> Dec[Equal[readers, v, w]]:
    """Decide comparison at the computed height, without a fuel parameter."""
    xs = fields(readers, v)
    ys = fields(readers, w)
    dx = observe(ctx, a, types, readers, decl, v, dv)
    dy = observe(ctx, a, types, readers, decl, w, dw)
    i = height_of(ctx, valid, ids, types, xs, dx)
    j = height_of(ctx, valid, ids, types, ys, dy)
    return decide_rows(
        xs, ys, halting(n, low, tower, ctx, valid, ids, types, xs, dx, left_low(i, j, n, ok)),
        halting(n, low, tower, ctx, valid, ids, types, ys, dy, right_low(i, j, n, ok)),
    )
