"""Open a constructor telescope at a dependent field.

Both the live kernel and the core instance use this traversal. A step
instantiates one binder. The parameter and field arrays have separate
origins, so a parameter can never take the place of a projection.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.arithmetic import le_refl, le_step, lt_from_le, lt_suc_le
from pcc.proof.prelude import And, Both, Eq, Exists, Pair, Refl, cong, cong2, trans
from pcc.proof.runtime import Data, Fn, Level, Nat, Pi, Type, suc


def advance[u: Level, S: Type[u], A: Type[u]](step: Fn[S, A, S], start: S, count: Nat, values: Fn[Nat, A]) -> S:
    rest = start
    for j in range(count):
        rest = step(rest)(values(j))
    return rest


def projection[u: Level, S: Type[u], A: Type[u], B: Type[u]](
    step: Fn[S, A, S], domain: Fn[S, B], start: S, p: Nat, params: Fn[Nat, A], i: Nat, fields: Fn[Nat, A],
) -> B:
    after_params = advance(step, start, p, params)
    return domain(advance(step, after_params, i, fields))


class Opened[u: Level, S: Type[u], A: Type[u], step: Fn[S, A, S], start: S, values: Fn[Nat, A], n: Nat, end: S](Data):
    """Instantiate the binders in order, once each, from zero through n - 1."""


@dataclass(frozen=True)
class Begin[u: Level, S: Type[u], A: Type[u], step: Fn[S, A, S], start: S, values: Fn[Nat, A]](
    Opened[S, A, step, start, values, 0, start]
):
    pass


@dataclass(frozen=True)
class Next[u: Level, S: Type[u], A: Type[u], step: Fn[S, A, S], start: S, values: Fn[Nat, A], n: Nat, end: S](
    Opened[S, A, step, start, values, suc(n), end]
):
    before: S
    prefix: Opened[S, A, step, start, values, n, before]
    last: Eq[end, step(before)(values(n))]


def trace[u: Level, S: Type[u], A: Type[u]](
    step: Fn[S, A, S], start: S, n: Nat, values: Fn[Nat, A],
) -> Opened[S, A, step, start, values, n, advance(step, start, n, values)]:
    match n:
        case 0:
            return Begin()
        case _:
            return Next(advance(step, start, n - 1, values), trace(step, start, n - 1, values), Refl())


def unique[u: Level, S: Type[u], A: Type[u]](
    step: Fn[S, A, S], start: S, n: Nat, values: Fn[Nat, A], end: S, h: Opened[S, A, step, start, values, n, end],
) -> Eq[end, advance(step, start, n, values)]:
    match n, h:
        case (0, Begin()):
            return Refl()
        case (_, Next(before, prefix, last)):
            return trans(last, cong(lambda t: step(t)(values(n - 1)), unique(step, start, n - 1, values, before, prefix)))


type Selected[u: Level, S: Type[u], A: Type[u], B: Type[u], step: Fn[S, A, S], domain: Fn[S, B], start: S,
              p: Nat, params: Fn[Nat, A], i: Nat, fields: Fn[Nat, A], result: B] = Exists[S, lambda middle: And[
    Opened[S, A, step, start, params, p, middle],
    Exists[S, lambda rest: And[Opened[S, A, step, middle, fields, i, rest], Eq[result, domain(rest)]]]
]]


def selected[u: Level, S: Type[u], A: Type[u], B: Type[u]](
    step: Fn[S, A, S], domain: Fn[S, B], start: S, p: Nat, params: Fn[Nat, A], i: Nat, fields: Fn[Nat, A],
) -> Selected[S, A, B, step, domain, start, p, params, i, fields, projection(step, domain, start, p, params, i, fields)]:
    mid = advance(step, start, p, params)
    return Pair(mid, Both(trace(step, start, p, params), Pair(advance(step, mid, i, fields), Both(trace(step, mid, i, fields), Refl()))))


def exact[u: Level, S: Type[u], A: Type[u], B: Type[u]](
    step: Fn[S, A, S], domain: Fn[S, B], start: S, p: Nat, params: Fn[Nat, A], i: Nat, fields: Fn[Nat, A],
    result: B, h: Selected[S, A, B, step, domain, start, p, params, i, fields, result],
) -> Eq[result, projection(step, domain, start, p, params, i, fields)]:
    match h:
        case Pair(mid, Both(one, Pair(end, Both(two, e)))):
            return trans(e, cong(domain, trans(
                unique(step, mid, i, fields, end, two),
                cong(lambda t: advance(step, t, i, fields), unique(step, start, p, params, mid, one)),
            )))


def first_step[u: Level, S: Type[u], A: Type[u]](
    step: Fn[S, A, S], start: S, n: Nat, values: Fn[Nat, A],
) -> Eq[advance(step, start, suc(n), values), advance(step, step(start)(values(0)), n, lambda i: values(suc(i)))]:
    """Expose the first binder for induction on a declaration in source order."""
    match n:
        case 0:
            return Refl()
        case _:
            return cong(lambda t: step(t)(values(n)), first_step(step, start, n - 1, values))


def prefix_only[u: Level, S: Type[u], A: Type[u]](
    step: Fn[S, A, S], start: S, n: Nat, x: Fn[Nat, A], y: Fn[Nat, A],
    h: Pi[Nat, lambda j: Fn[Eq[j < n, True], Eq[x(j), y(j)]]],
) -> Eq[advance(step, start, n, x), advance(step, start, n, y)]:
    match n:
        case 0:
            return Refl()
        case _:
            return cong2(step, prefix_only(
                step, start, n - 1, x, y, lambda j: lambda lt: h(j)(lt_from_le(j, n, le_step(suc(j), n - 1, lt_suc_le(j, n - 1, lt))))
            ), h(n - 1)(lt_from_le(n - 1, n, le_refl(n))))


def independent[u: Level, S: Type[u], A: Type[u], B: Type[u]](
    step: Fn[S, A, S], domain: Fn[S, B], start: S, p: Nat, params: Fn[Nat, A], i: Nat, x: Fn[Nat, A], y: Fn[Nat, A],
    earlier: Pi[Nat, lambda j: Fn[Eq[j < i, True], Eq[x(j), y(j)]]],
) -> Eq[projection(step, domain, start, p, params, i, x), projection(step, domain, start, p, params, i, y)]:
    return cong(domain, prefix_only(step, advance(step, start, p, params), i, x, y, earlier))
