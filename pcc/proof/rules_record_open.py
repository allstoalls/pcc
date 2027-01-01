"""A neutral record opened into the variables of its telescope.

An environment interpreting the whole declaration determines all parameters
and observations. Splitting it at the binder boundaries recovers their
individual typings, even when a later type depends on earlier values.
"""
from __future__ import annotations
from pcc.proof.prelude import Both, Cons, Eq, Maybe, Nil, Refl, Tt, sym, trans
from pcc.proof.rules_consistent import give
from pcc.proof.rules_record import Supplied, Terms, bind, scope, variables
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_projection import Projection, selected_type, typed
from pcc.proof.rules_terms import Subst, Term, ids, shift, subst, subst_cong, subst_rename
from pcc.proof.rules_typing import At, Fills, Here, There, Typed, as_type, in_place, typed_subst
from pcc.proof.runtime import Nat, Pi, suc


def outside(ts: Terms, i: Nat) -> Nat:
    match ts:
        case Nil():
            return i
        case Cons(_, rest):
            return outside(rest, suc(i))


def take(ts: Terms, s: Subst) -> Terms:
    """Read the newly bound variables in declaration order."""
    match ts:
        case Nil():
            return Nil()
        case Cons(_, rest):
            return Cons(s(outside(rest, 0)), take(rest, s))


def earlier(
    outer: Terms, ctx: Terms, a: Term, s: Subst, ok: Fills(Cons(a, outer), ctx, s),
    i: Nat, b: Term, at: At[outer, i, b],
) -> Typed[ctx, s(suc(i)), subst(lambda j: s(suc(j)), b)]:
    return as_type(sym(subst_rename(s, suc, b)), ok(suc(i))(shift(b))(There(b, at, Refl())))


def restrict(
    outer: Terms, ctx: Terms, ts: Terms, s: Subst, ok: Fills(scope(outer, ts), ctx, s),
) -> Fills(outer, ctx, lambda i: s(outside(ts, i))):
    match ts:
        case Nil():
            return ok
        case Cons(a, rest):
            return lambda i: lambda b: lambda at: earlier(
                outer, ctx, a, lambda j: s(outside(rest, j)), restrict(Cons(a, outer), ctx, rest, s, ok), i, b, at
            )


type Base[ts: Terms, s: Subst, u: Subst] = Pi[Nat, lambda i: Eq[s(outside(ts, i)), u(i)]]


def next_base(rest: Terms, s: Subst, u: Subst, a: Term, e: Base[Cons(a, rest), s, u], i: Nat) -> Eq[
    s(outside(rest, i)), give(u, s(outside(rest, 0)), i)
]:
    match i:
        case 0:
            return Refl()
        case _:
            return e(i - 1)


def restore(ts: Terms, s: Subst, u: Subst, e: Base[ts, s, u], i: Nat) -> Eq[s(i), bind(u, take(ts, s), i)]:
    match ts:
        case Nil():
            return e(i)
        case Cons(a, rest):
            return restore(rest, s, lambda j: give(u, s(outside(rest, 0)), j), lambda j: next_base(rest, s, u, a, e, j), i)


def collect(
    outer: Terms, ctx: Terms, ts: Terms, s: Subst, ok: Fills(scope(outer, ts), ctx, s), u: Subst, e: Base[ts, s, u],
) -> Supplied(ctx, u, ts, take(ts, s)):
    match ts:
        case Nil():
            return Tt()
        case Cons(a, rest):
            base = restrict(Cons(a, outer), ctx, rest, s, ok)
            same = trans(
                subst_rename(lambda i: s(outside(rest, i)), suc, a),
                subst_cong(lambda i: s(outside(rest, suc(i))), u, e, a),
            )
            return Both(
                as_type(sym(same), base(0)(shift(a))(Here(Refl()))),
                collect(Cons(a, outer), ctx, rest, s, ok, lambda i: give(u, s(outside(rest, 0)), i),
                        lambda j: next_base(rest, s, u, a, e, j)),
            )


def args(ps: Terms, ts: Terms, s: Subst) -> Terms:
    return take(ps, lambda i: s(outside(ts, i)))


def ambient(ps: Terms, ts: Terms, s: Subst, i: Nat) -> Term:
    return s(outside(ts, outside(ps, i)))


def after_params(ps: Terms, ts: Terms, s: Subst, i: Nat) -> Term:
    return bind(lambda j: ambient(ps, ts, s, j), args(ps, ts, s), i)


def params_typed(
    outer: Terms, ctx: Terms, ps: Terms, ts: Terms, s: Subst, ok: Fills(scope(scope(outer, ps), ts), ctx, s),
) -> Supplied(ctx, lambda i: ambient(ps, ts, s, i), ps, args(ps, ts, s)):
    return collect(
        outer, ctx, ps, lambda i: s(outside(ts, i)), restrict(scope(outer, ps), ctx, ts, s, ok),
        lambda i: ambient(ps, ts, s, i), lambda i: Refl(),
    )


def past_params(ps: Terms, ts: Terms, s: Subst, i: Nat) -> Eq[s(outside(ts, i)), after_params(ps, ts, s, i)]:
    return restore(ps, lambda j: s(outside(ts, j)), lambda j: ambient(ps, ts, s, j), lambda j: Refl(), i)


def fields_typed(
    outer: Terms, ctx: Terms, ps: Terms, ts: Terms, s: Subst, ok: Fills(scope(scope(outer, ps), ts), ctx, s),
) -> Supplied(ctx, lambda i: after_params(ps, ts, s, i), ts, take(ts, s)):
    return collect(scope(outer, ps), ctx, ts, s, ok, lambda i: after_params(ps, ts, s, i), lambda i: past_params(ps, ts, s, i))


def result(ps: Terms, ts: Terms, s: Subst, i: Nat) -> Maybe[Term]:
    return selected_type(lambda j: ambient(ps, ts, s, j), ps, ts, args(ps, ts, s), take(ts, s), i)


def project_open(
    outer: Terms, ctx: Terms, ps: Terms, ts: Terms, s: Subst, ok: Fills(scope(scope(outer, ps), ts), ctx, s),
    i: Nat, inside: Eq[i < width(ts), True],
) -> Projection[ctx, take(ts, s), i, result(ps, ts, s, i)]:
    return typed(
        ctx, lambda j: ambient(ps, ts, s, j), ps, ts, args(ps, ts, s), take(ts, s),
        params_typed(outer, ctx, ps, ts, s, ok), fields_typed(outer, ctx, ps, ts, s, ok), i, inside,
    )


def instantiate(ps: Terms, ts: Terms, s: Subst, t: Term) -> Term:
    return subst(lambda i: bind(lambda j: after_params(ps, ts, s, j), take(ts, s), i), t)


def reconstruct(ps: Terms, ts: Terms, s: Subst, t: Term) -> Eq[instantiate(ps, ts, s, t), subst(s, t)]:
    """Rebuilding with every parameter and projection preserves any dependent use."""
    return sym(subst_cong(
        s, lambda i: bind(lambda j: after_params(ps, ts, s, j), take(ts, s), i),
        lambda i: restore(ts, s, lambda j: after_params(ps, ts, s, j), lambda j: past_params(ps, ts, s, j), i), t,
    ))


def neutral(
    outer: Terms, ps: Terms, ts: Terms, i: Nat, inside: Eq[i < width(ts), True],
) -> Projection[scope(scope(outer, ps), ts), take(ts, ids), i, result(ps, ts, ids, i)]:
    """No reader functions or constructor values are supplied."""
    ctx = scope(scope(outer, ps), ts)
    return project_open(outer, ctx, ps, ts, ids, variables(ctx), i, inside)


def rebuilt_typed(
    outer: Terms, ctx: Terms, ps: Terms, ts: Terms, s: Subst, ok: Fills(scope(scope(outer, ps), ts), ctx, s),
    t: Term, a: Term, d: Typed[scope(scope(outer, ps), ts), t, a],
) -> Typed[ctx, instantiate(ps, ts, s, t), instantiate(ps, ts, s, a)]:
    return as_type(reconstruct(ps, ts, s, a), in_place(
        reconstruct(ps, ts, s, t), typed_subst(scope(scope(outer, ps), ts), ctx, s, ok, t, a, d)
    ))
