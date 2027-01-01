"""Dependent field selection on an unspecialized constructor telescope.

Parameter binders precede field binders. The cursor used by the running
traversal stores the remaining binders and the substitution accumulated
so far. Missing arguments never introduce a default field value.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import And, Both, Cons, Eq, Exists, Just, Maybe, Nil, Nothing, Pair, Refl, cong, trans
from pcc.proof.rules_consistent import give
from pcc.proof.rules_fits import one_less
from pcc.proof.rules_record import Supplied, Terms, bind, field_type, item, item_typed
from pcc.proof.rules_record_equal import size, width
from pcc.proof.rules_record_prefix import advance, first_step, projection
from pcc.proof.rules_terms import Subst, Term, subst
from pcc.proof.rules_typing import Typed
from pcc.proof.runtime import Data, Nat, impossible


class Cursor(Data):
    pass


@dataclass(frozen=True)
class Remaining(Cursor):
    s: Subst
    params: Terms
    types: Terms


@dataclass(frozen=True)
class Missing(Cursor):
    pass


def consume(c: Cursor, value: Maybe[Term]) -> Cursor:
    match value, c:
        case (Nothing(), _):
            return Missing()
        case (Just(v), Remaining(s, Cons(_, ps), types)):
            return Remaining(lambda j: give(s, v, j), ps, types)
        case (Just(v), Remaining(s, Nil(), Cons(_, ts))):
            return Remaining(lambda j: give(s, v, j), Nil(), ts)
        case (_, _):
            return Missing()


def domain(c: Cursor) -> Maybe[Term]:
    match c:
        case Remaining(s, Nil(), Cons(t, _)):
            return Just(subst(s, t))
        case _:
            return Nothing()


def selected_type(s: Subst, ps: Terms, ts: Terms, args: Terms, xs: Terms, i: Nat) -> Maybe[Term]:
    return projection(
        lambda c: lambda x: consume(c, x), domain, Remaining(s, ps, ts), width(ps),
        lambda j: item(args, j), i, lambda j: item(xs, j),
    )


def skip(c: Cursor, n: Nat, xs: Terms) -> Cursor:
    return advance(lambda state: lambda x: consume(state, x), c, n, lambda j: item(xs, j))


def skip_one(c: Cursor, n: Nat, x: Term, xs: Terms) -> Eq[
    skip(c, n + 1, Cons(x, xs)), skip(consume(c, Just(x)), n, xs)
]:
    return first_step(lambda state: lambda v: consume(state, v), c, n, lambda j: item(Cons(x, xs), j))


def parameters(s: Subst, ps: Terms, ts: Terms, args: Terms, length: Eq[width(args), width(ps)]) -> Eq[
    skip(Remaining(s, ps, ts), width(ps), args), Remaining(lambda j: bind(s, args, j), Nil(), ts)
]:
    match ps, args:
        case (Nil(), Nil()):
            return Refl()
        case (Cons(_, more), Cons(x, rest)):
            return trans(
                skip_one(Remaining(s, ps, ts), width(more), x, rest),
                parameters(lambda j: give(s, x, j), more, ts, rest, one_less(width(rest), width(more), length)),
            )
        case (_, _):
            return impossible(length)


def field(s: Subst, ts: Terms, xs: Terms, length: Eq[width(xs), width(ts)], i: Nat) -> Eq[
    domain(skip(Remaining(s, Nil(), ts), i, xs)), field_type(s, ts, xs, i)
]:
    match ts, xs, i:
        case (Nil(), Nil(), 0):
            return Refl()
        case (Nil(), Nil(), _):
            return Refl()
        case (Cons(_, _), Cons(_, _), 0):
            return Refl()
        case (Cons(_, more), Cons(x, rest), _):
            return trans(
                cong(domain, skip_one(Remaining(s, Nil(), ts), i - 1, x, rest)),
                field(lambda j: give(s, x, j), more, rest, one_less(width(rest), width(more), length), i - 1),
            )
        case (_, _, _):
            return impossible(length)


def agrees(
    s: Subst, ps: Terms, ts: Terms, args: Terms, xs: Terms, p: Eq[width(args), width(ps)], n: Eq[width(xs), width(ts)], i: Nat,
) -> Eq[selected_type(s, ps, ts, args, xs, i), field_type(lambda j: bind(s, args, j), ts, xs, i)]:
    return trans(
        cong(lambda c: domain(skip(c, i, xs)), parameters(s, ps, ts, args, p)),
        field(lambda j: bind(s, args, j), ts, xs, n, i),
    )


def present(xs: Terms, i: Nat, h: Eq[i < width(xs), True]) -> Exists[Term, lambda x: Eq[item(xs, i), Just(x)]]:
    match xs, i:
        case (Nil(), _):
            return impossible(h)
        case (Cons(x, _), 0):
            return Pair(x, Refl())
        case (Cons(_, rest), _):
            return present(rest, i - 1, h)


def past(s: Subst, ts: Terms, xs: Terms, i: Nat, h: Eq[i < width(ts), False]) -> Eq[field_type(s, ts, xs, i), Nothing()]:
    match ts, xs, i:
        case (Nil(), _, _):
            return Refl()
        case (_, Nil(), _):
            return Refl()
        case (Cons(_, _), Cons(_, _), 0):
            return impossible(h)
        case (Cons(_, more), Cons(x, rest), _):
            return past(lambda j: give(s, x, j), more, rest, i - 1, h)


def index_bound(i: Nat, n: Nat, m: Nat, e: Eq[n, m], h: Eq[i < m, True]) -> Eq[i < n, True]:
    match e:
        case Refl():
            return h


type Projection[ctx: Terms, xs: Terms, i: Nat, ty: Maybe[Term]] = Exists[Term, lambda x: And[
    Eq[item(xs, i), Just(x)], Exists[Term, lambda b: And[Eq[ty, Just(b)], Typed[ctx, x, b]]]
]]


def typed(
    ctx: Terms, s: Subst, ps: Terms, ts: Terms, args: Terms, xs: Terms,
    dp: Supplied(ctx, s, ps, args), dx: Supplied(ctx, lambda j: bind(s, args, j), ts, xs), i: Nat, h: Eq[i < width(ts), True],
) -> Projection[ctx, xs, i, selected_type(s, ps, ts, args, xs, i)]:
    p = size(ctx, s, ps, args, dp)
    n = size(ctx, lambda j: bind(s, args, j), ts, xs, dx)
    match present(xs, i, index_bound(i, width(xs), width(ts), n, h)):
        case Pair(x, at):
            match item_typed(ctx, lambda j: bind(s, args, j), ts, xs, dx, i, x, at):
                case Pair(b, Both(e, d)):
                    return Pair(x, Both(at, Pair(b, Both(trans(agrees(s, ps, ts, args, xs, p, n, i), e), d))))


def out_of_range(
    ctx: Terms, s: Subst, ps: Terms, ts: Terms, args: Terms, xs: Terms,
    dp: Supplied(ctx, s, ps, args), dx: Supplied(ctx, lambda j: bind(s, args, j), ts, xs), i: Nat, h: Eq[i < width(ts), False],
) -> Eq[selected_type(s, ps, ts, args, xs, i), Nothing()]:
    p = size(ctx, s, ps, args, dp)
    n = size(ctx, lambda j: bind(s, args, j), ts, xs, dx)
    return trans(agrees(s, ps, ts, args, xs, p, n, i), past(lambda j: bind(s, args, j), ts, xs, i, h))
