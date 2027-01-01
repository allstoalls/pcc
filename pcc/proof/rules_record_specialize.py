"""Specialize a declaration at actual parameters, leaving its fields open.

The substitutions used in the domains are lifted at each binder. This
keeps earlier projections available to the types of later projections.
"""
from __future__ import annotations
from pcc.proof.prelude import Cons, Eq, Nil, Refl, cong, cong2, trans
from pcc.proof.rules_consistent import give
from pcc.proof.rules_fits import one_less
from pcc.proof.rules_record import Supplied, Terms, bind, fills, scope
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_open import args, instantiate, outside, project_open, rebuilt_typed, result, take
from pcc.proof.rules_record_projection import Projection
from pcc.proof.rules_terms import Sort, Subst, Term, Var, exts, ids, shift, subst
from pcc.proof.rules_typing import Fills, More, Typed, Valid, fills_exts, typed_subst
from pcc.proof.runtime import Nat, impossible, suc


def specialize(s: Subst, ts: Terms) -> Terms:
    match ts:
        case Nil():
            return Nil()
        case Cons(a, rest):
            return Cons(subst(s, a), specialize(lambda i: exts(s, i), rest))


def lift(s: Subst, ts: Terms, i: Nat) -> Term:
    match ts:
        case Nil():
            return s(i)
        case Cons(_, rest):
            return lift(lambda j: exts(s, j), rest, i)


def lifted(
    outer: Terms, ctx: Terms, s: Subst, ok: Fills(outer, ctx, s), ts: Terms,
) -> Fills(scope(outer, ts), scope(ctx, specialize(s, ts)), lambda i: lift(s, ts, i)):
    match ts:
        case Nil():
            return ok
        case Cons(a, rest):
            return lifted(
                Cons(a, outer), Cons(subst(s, a), ctx), lambda j: exts(s, j),
                lambda i: lambda b: lambda at: fills_exts(outer, ctx, s, ok, a, i, b, at), rest,
            )


def outer_valid(outer: Terms, ts: Terms, valid: Valid[scope(outer, ts)]) -> Valid[outer]:
    match ts:
        case Nil():
            return valid
        case Cons(a, rest):
            match outer_valid(Cons(a, outer), rest, valid):
                case More(_, before, _):
                    return before


def specialized_valid(
    outer: Terms, ctx: Terms, s: Subst, ok: Fills(outer, ctx, s), ts: Terms, valid: Valid[scope(outer, ts)], h: Valid[ctx],
) -> Valid[scope(ctx, specialize(s, ts))]:
    match ts:
        case Nil():
            return h
        case Cons(a, rest):
            match outer_valid(Cons(a, outer), rest, valid):
                case More(i, _, da):
                    return specialized_valid(
                        Cons(a, outer), Cons(subst(s, a), ctx), lambda j: exts(s, j),
                        lambda j: lambda b: lambda at: fills_exts(outer, ctx, s, ok, a, j, b, at), rest, valid,
                        More(i, h, typed_subst(outer, ctx, s, ok, a, Sort(i), da)),
                    )


def opened(ctx: Terms, s: Subst, args: Terms, ts: Terms) -> Terms:
    return scope(ctx, specialize(lambda i: bind(s, args, i), ts))


def instance(s: Subst, args: Terms, ts: Terms, i: Nat) -> Term:
    return lift(lambda j: bind(s, args, j), ts, i)


def interpret(
    outer: Terms, ctx: Terms, s: Subst, ok: Fills(outer, ctx, s), ps: Terms, ts: Terms, args: Terms, dp: Supplied(ctx, s, ps, args),
) -> Fills(scope(scope(outer, ps), ts), opened(ctx, s, args, ts), lambda i: instance(s, args, ts, i)):
    return lifted(scope(outer, ps), ctx, lambda i: bind(s, args, i), fills(outer, ctx, s, ok, ps, args, dp), ts)


def valid_instance(
    outer: Terms, ctx: Terms, s: Subst, ok: Fills(outer, ctx, s), ps: Terms, ts: Terms, args: Terms, dp: Supplied(ctx, s, ps, args),
    valid: Valid[scope(scope(outer, ps), ts)], h: Valid[ctx],
) -> Valid[opened(ctx, s, args, ts)]:
    return specialized_valid(
        scope(outer, ps), ctx, lambda i: bind(s, args, i), fills(outer, ctx, s, ok, ps, args, dp), ts, valid, h,
    )


def projection(
    outer: Terms, ctx: Terms, s: Subst, ok: Fills(outer, ctx, s), ps: Terms, ts: Terms, args: Terms, dp: Supplied(ctx, s, ps, args),
    i: Nat, inside: Eq[i < width(ts), True],
) -> Projection[
    opened(ctx, s, args, ts), take(ts, lambda j: instance(s, args, ts, j)), i, result(ps, ts, lambda j: instance(s, args, ts, j), i)
]:
    return project_open(
        outer, opened(ctx, s, args, ts), ps, ts, lambda j: instance(s, args, ts, j),
        interpret(outer, ctx, s, ok, ps, ts, args, dp), i, inside,
    )


def rebuild(
    outer: Terms, ctx: Terms, s: Subst, ok: Fills(outer, ctx, s), ps: Terms, ts: Terms, args: Terms, dp: Supplied(ctx, s, ps, args),
    t: Term, a: Term, d: Typed[scope(scope(outer, ps), ts), t, a],
) -> Typed[
    opened(ctx, s, args, ts), instantiate(ps, ts, lambda j: instance(s, args, ts, j), t),
    instantiate(ps, ts, lambda j: instance(s, args, ts, j), a)
]:
    return rebuilt_typed(
        outer, opened(ctx, s, args, ts), ps, ts, lambda j: instance(s, args, ts, j),
        interpret(outer, ctx, s, ok, ps, ts, args, dp), t, a, d,
    )


def under(ts: Terms, t: Term) -> Term:
    match ts:
        case Nil():
            return t
        case Cons(_, rest):
            return under(rest, shift(t))


def shifted(s: Subst, ts: Terms, i: Nat) -> Eq[lift(s, ts, outside(ts, i)), under(ts, s(i))]:
    match ts:
        case Nil():
            return Refl()
        case Cons(_, rest):
            return shifted(lambda j: exts(s, j), rest, suc(i))


def under_var(ts: Terms, i: Nat) -> Eq[under(ts, Var(i)), Var(outside(ts, i))]:
    match ts:
        case Nil():
            return Refl()
        case Cons(_, rest):
            return under_var(rest, suc(i))


def fresh(s: Subst, ts: Terms) -> Eq[take(ts, lambda i: lift(s, ts, i)), take(ts, ids)]:
    """No parameter can replace one of the new field variables."""
    match ts:
        case Nil():
            return Refl()
        case Cons(_, rest):
            return cong2(
                lambda x: lambda xs: Cons(x, xs),
                trans(shifted(lambda j: exts(s, j), rest, 0), under_var(rest, 0)),
                fresh(lambda j: exts(s, j), rest),
            )


def bound_before(s: Subst, ps: Terms, xs: Terms, n: Eq[width(xs), width(ps)], i: Nat) -> Eq[bind(s, xs, outside(ps, i)), s(i)]:
    match ps, xs:
        case (Nil(), Nil()):
            return Refl()
        case (Cons(_, more), Cons(x, rest)):
            return bound_before(lambda j: give(s, x, j), more, rest, one_less(width(rest), width(more), n), suc(i))
        case (_, _):
            return impossible(n)


def raised(ts: Terms, xs: Terms) -> Terms:
    match xs:
        case Nil():
            return Nil()
        case Cons(x, rest):
            return Cons(under(ts, x), raised(ts, rest))


def actual(s: Subst, ps: Terms, ts: Terms, xs: Terms, n: Eq[width(xs), width(ps)]) -> Eq[
    args(ps, ts, lambda i: instance(s, xs, ts, i)), raised(ts, xs)
]:
    """All parameters are preserved in order under the field binders."""
    match ps, xs:
        case (Nil(), Nil()):
            return Refl()
        case (Cons(_, more), Cons(x, rest)):
            m = one_less(width(rest), width(more), n)
            return cong2(
                lambda y: lambda ys: Cons(y, ys),
                trans(shifted(lambda j: bind(s, xs, j), ts, outside(more, 0)),
                      cong(lambda y: under(ts, y), bound_before(lambda j: give(s, x, j), more, rest, m, 0))),
                actual(lambda j: give(s, x, j), more, ts, rest, m),
            )
        case (_, _):
            return impossible(n)
