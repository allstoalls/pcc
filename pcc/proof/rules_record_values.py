"""A fresh record and constructor applications of the same declaration.

Parameters have already been checked. In the opened field context the
constructor may use the fresh projections or supply different values.
Its arguments must inhabit the same dependent telescope.
"""
from __future__ import annotations
from pcc.proof.prelude import Cons, Dec, Eq, Maybe, Nil, Refl, cong2
from pcc.proof.rules_consistent import give
from pcc.proof.rules_fits import Small, larger, one_less
from pcc.proof.rules_normal import Tower
from pcc.proof.rules_record import Supplied, Terms, bind, scope, variables
from pcc.proof.rules_record_check import check_fields
from pcc.proof.rules_record_declaration import Applied, Instance, environment, parameters, signature, valid_open
from pcc.proof.rules_record_decide import decide_rows, halting, height_of, left_low, right_low
from pcc.proof.rules_record_equal import Agree, size, width
from pcc.proof.rules_record_open import after_params, ambient, args, fields_typed, params_typed, take
from pcc.proof.rules_record_projection import Projection, selected_type, typed
from pcc.proof.rules_record_specialize import bound_before, instance, interpret
from pcc.proof.rules_terms import Subst, Term, ids
from pcc.proof.rules_typing import Fills
from pcc.proof.runtime import Fn, Level, Nat, Type, impossible


def initial(ps: Terms, ts: Terms, xs: Terms, i: Nat) -> Term:
    return after_params(parameters(ps), ts, lambda j: instance(ids, xs, ts, j), i)


type Row[outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms, ys: Terms] = Supplied(
    environment(outer, ps, level, ts, xs), lambda i: initial(ps, ts, xs, i), ts, ys
)


def opened(
    outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms, d: Instance[outer, ps, level, ts, xs],
) -> Fills(
    scope(scope(signature(outer, ps, level), parameters(ps)), ts),
    environment(outer, ps, level, ts, xs), lambda j: instance(ids, xs, ts, j)
):
    match d:
        case Applied(_, dp, _):
            ctx = signature(outer, ps, level)
            return interpret(ctx, ctx, ids, variables(ctx), parameters(ps), ts, xs, dp)


def fresh(ts: Terms, xs: Terms) -> Terms:
    return take(ts, lambda j: instance(ids, xs, ts, j))


def subject(
    outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms, d: Instance[outer, ps, level, ts, xs],
) -> Row[outer, ps, level, ts, xs, fresh(ts, xs)]:
    return fields_typed(
        signature(outer, ps, level), environment(outer, ps, level, ts, xs), parameters(ps), ts,
        lambda j: instance(ids, xs, ts, j), opened(outer, ps, level, ts, xs, d),
    )


def construct(
    fuel: Nat, outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms, d: Instance[outer, ps, level, ts, xs], ys: Terms,
) -> Maybe[Row[outer, ps, level, ts, xs, ys]]:
    return check_fields(
        fuel, environment(outer, ps, level, ts, xs), valid_open(outer, ps, level, ts, xs, d),
        lambda j: initial(ps, ts, xs, j), ts, ys,
    )


def domain(ps: Terms, ts: Terms, xs: Terms, ys: Terms, i: Nat) -> Maybe[Term]:
    return selected_type(
        lambda j: ambient(parameters(ps), ts, lambda k: instance(ids, xs, ts, k), j),
        parameters(ps), ts, args(parameters(ps), ts, lambda k: instance(ids, xs, ts, k)), ys, i,
    )


def project(
    outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms, d: Instance[outer, ps, level, ts, xs], ys: Terms,
    dy: Row[outer, ps, level, ts, xs, ys], i: Nat, inside: Eq[i < width(ts), True],
) -> Projection[environment(outer, ps, level, ts, xs), ys, i, domain(ps, ts, xs, ys, i)]:
    ctx = environment(outer, ps, level, ts, xs)
    dp = params_typed(
        signature(outer, ps, level), ctx, parameters(ps), ts, lambda j: instance(ids, xs, ts, j), opened(outer, ps, level, ts, xs, d),
    )
    return typed(
        ctx, lambda j: ambient(parameters(ps), ts, lambda k: instance(ids, xs, ts, k), j),
        parameters(ps), ts, args(parameters(ps), ts, lambda k: instance(ids, xs, ts, k)), ys, dp, dy, i, inside,
    )


def reassemble(s: Subst, ts: Terms, ys: Terms, n: Eq[width(ys), width(ts)]) -> Eq[take(ts, lambda j: bind(s, ys, j)), ys]:
    match ts, ys:
        case (Nil(), Nil()):
            return Refl()
        case (Cons(_, more), Cons(y, rest)):
            m = one_less(width(rest), width(more), n)
            return cong2(
                lambda a: lambda b: Cons(a, b),
                bound_before(lambda j: give(s, y, j), more, rest, m, 0),
                reassemble(lambda j: give(s, y, j), more, rest, m),
            )
        case (_, _):
            return impossible(n)


def eta(
    outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms, ys: Terms, dy: Row[outer, ps, level, ts, xs, ys],
) -> Eq[take(ts, lambda j: bind(lambda i: initial(ps, ts, xs, i), ys, j)), ys]:
    return reassemble(lambda i: initial(ps, ts, xs, i), ts, ys, size(
        environment(outer, ps, level, ts, xs), lambda i: initial(ps, ts, xs, i), ts, ys, dy,
    ))


def bound(
    outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms, d: Instance[outer, ps, level, ts, xs], ys: Terms, zs: Terms,
    dy: Row[outer, ps, level, ts, xs, ys], dz: Row[outer, ps, level, ts, xs, zs],
) -> Nat:
    ctx = environment(outer, ps, level, ts, xs)
    h = valid_open(outer, ps, level, ts, xs, d)
    return larger(
        height_of(ctx, h, lambda j: initial(ps, ts, xs, j), ts, ys, dy),
        height_of(ctx, h, lambda j: initial(ps, ts, xs, j), ts, zs, dz),
    )


def decide[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low],
    outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms, d: Instance[outer, ps, level, ts, xs], ys: Terms, zs: Terms,
    dy: Row[outer, ps, level, ts, xs, ys], dz: Row[outer, ps, level, ts, xs, zs],
    ok: Small[bound(outer, ps, level, ts, xs, d, ys, zs, dy, dz), n],
) -> Dec[Agree(ys, zs)]:
    ctx = environment(outer, ps, level, ts, xs)
    h = valid_open(outer, ps, level, ts, xs, d)
    i = height_of(ctx, h, lambda j: initial(ps, ts, xs, j), ts, ys, dy)
    k = height_of(ctx, h, lambda j: initial(ps, ts, xs, j), ts, zs, dz)
    return decide_rows(
        ys, zs,
        halting(n, low, tower, ctx, h, lambda j: initial(ps, ts, xs, j), ts, ys, dy, left_low(i, k, n, ok)),
        halting(n, low, tower, ctx, h, lambda j: initial(ps, ts, xs, j), ts, zs, dz, right_low(i, k, n, ok)),
    )
