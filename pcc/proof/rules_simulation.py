"""Simulation of the structural decisions on different field representations.

In the core each product gives a single-domain node. The machine
opens a whole telescope before checking the result. Parameter kinds
may have unused or forbidden slots whose bodies are never inspected.
The relation specifies primitive observations on valid positions only.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import le_refl, le_step, lt_from_le, lt_suc_le
from pcc.proof.prelude import And, Both, Eq, Exists, Pair, Refl, Tt, Unit, bnot, cong, cong2, sym, trans
from pcc.proof.rules_record_eligible import Occurs, clear
from pcc.proof.rules_strict import Argument, Member, Older, Other, Through, Unused, Variable, View, accepts, all_true, each, every
from pcc.proof.rules_strict_group import Constructor, Constructors, constructor, group, parameter
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, suc


type Pointwise[n: Nat, a: Occurs, b: Occurs] = Pi[Nat, lambda i: Fn[Eq[i < n, True], Eq[a(i), b(i)]]]


def join[a: Bool, b: Bool, c: Bool, d: Bool](e: Eq[a, b], h: Eq[c, d]) -> Eq[a and c, b and d]:
    return cong2(lambda x: lambda y: x and y, e, h)


def previous(i: Nat, n: Nat, lt: Eq[i < n, True]) -> Eq[i < suc(n), True]:
    return lt_from_le(i, suc(n), le_step(suc(i), n, lt_suc_le(i, n, lt)))


def compare(n: Nat, a: Occurs, b: Occurs, eq: Pointwise[n, a, b]) -> Eq[every(n, a), every(n, b)]:
    match n:
        case 0:
            return Refl()
        case _:
            return join(compare(n - 1, a, b, lambda i: lambda lt: eq(i)(previous(i, n - 1, lt))),
                        eq(n - 1)(lt_from_le(n - 1, n, le_refl(n))))


def absent(n: Nat, a: Occurs, b: Occurs, eq: Pointwise[n, a, b]) -> Eq[clear(n, a), clear(n, b)]:
    return compare(n, lambda i: not a(i), lambda i: not b(i), lambda i: lambda lt: cong(bnot, eq(i)(lt)))


def assoc(a: Bool, b: Bool, c: Bool) -> Eq[a and (b and c), (a and b) and c]:
    match a:
        case False:
            return Refl()
        case True:
            return Refl()


def prepend(n: Nat, ds: Occurs) -> Eq[bnot(ds(0)) and clear(n, lambda j: ds(suc(j))), clear(suc(n), ds)]:
    match n:
        case 0:
            match ds(0):
                case False:
                    return Refl()
                case True:
                    return Refl()
        case _:
            return trans(assoc(bnot(ds(0)), clear(n - 1, lambda j: ds(suc(j))), bnot(ds(n))),
                         join(prepend(n - 1, ds), Refl()))


class Related[a: View, b: View](Data):
    pass


class Telescope[a: View, n: Nat, ds: Occurs, b: View](Data):
    """n nested core products against the machine's array of domains."""


@dataclass(frozen=True)
class End[a: View, ds: Occurs, b: View](Telescope[a, 0, ds, b]):
    head: Related[a, b]


@dataclass(frozen=True)
class Open[a: View, n: Nat, ds: Occurs, b: View, x: Occurs](Telescope[Through(1, x, a), suc(n), ds, b]):
    domain: Eq[x(0), ds(0)]
    rest: Telescope[a, n, lambda j: ds(suc(j)), b]


@dataclass(frozen=True)
class Missing(Related[Unused(), Unused()]):
    pass


@dataclass(frozen=True)
class Stuck(Related[Other(), Other()]):
    pass


@dataclass(frozen=True)
class Products[a: View, b: View, n: Nat, ds: Occurs](Related[a, Through(n, ds, b)]):
    steps: Telescope[a, n, ds, b]


@dataclass(frozen=True)
class Neutral[x: Bool, y: Bool, n: Nat, xs: Occurs, ys: Occurs](Related[Variable(x, n, xs), Variable(y, n, ys)]):
    head: Eq[x, y]
    args: Pointwise[n, xs, ys]


@dataclass(frozen=True)
class Recursive[p: Nat, k: Nat, n: Nat, a: Occurs, b: Occurs, xs: Occurs, ys: Occurs](Related[
    Member(p, k, n, a, xs), Member(p, k, n, b, ys)
]):
    params: Pointwise[p, a, b]
    indices: Pointwise[k, xs, ys]


@dataclass(frozen=True)
class Nested[p: Nat, k: Nat, n: Nat, a: Fn[Nat, View], b: Fn[Nat, View], xs: Occurs, ys: Occurs](Related[
    Older(p, k, n, xs, a), Older(p, k, n, ys, b)
]):
    indices: Pointwise[k, xs, ys]
    slots: Pi[Nat, lambda i: Fn[Eq[i < p, True], Related[a(i), b(i)]]]


@dataclass(frozen=True)
class Occupied[p: Bool, q: Bool, n: Nat, xs: Occurs, ys: Occurs, s: Bool, t: Bool, a: Fn[Unit, View], b: Fn[Unit, View]](Related[
    Argument(p, n, xs, s, a), Argument(q, n, ys, t, b)
]):
    permission: Eq[p, q]
    domains: Pointwise[n, xs, ys]
    sort: Eq[s, t]
    child: Fn[Eq[p and s, True], Related[a(Tt()), b(Tt())]]


def guarded(
    p: Bool, q: Bool, a: Bool, b: Bool, e: Eq[p, q], h: Fn[Eq[p, True], Eq[a, b]],
) -> Eq[p and a, q and b]:
    match p, e:
        case (True, Refl()):
            return h(Refl())
        case (False, Refl()):
            return Refl()


def result(a: View, b: View, h: Related[a, b]) -> Eq[accepts(a), accepts(b)]:
    match a, b, h:
        case (Unused(), Unused(), Missing()):
            return Refl()
        case (Other(), Other(), Stuck()):
            return Refl()
        case (_, Through(n, ds, head), Products(steps)):
            return flattened(a, n, ds, head, steps)
        case (Variable(x, n, xs), Variable(y, _, ys), Neutral(e, args)):
            return join(e, absent(n, xs, ys, args))
        case (Member(p, k, m, u, xs), Member(_, _, _, v, ys), Recursive(params, indices)):
            return join(join(Refl(), absent(k, xs, ys, indices)), compare(p, u, v, params))
        case (Older(p, k, m, xs, u), Older(_, _, _, ys, v), Nested(indices, slots)):
            return join(join(Refl(), absent(k, xs, ys, indices)), compare(
                p, lambda i: accepts(u(i)), lambda i: accepts(v(i)), lambda i: lambda lt: result(u(i), v(i), slots(i)(lt))
            ))
        case (Argument(p, n, xs, s, u), Argument(q, _, ys, t, v), Occupied(pos, ds, sort, child)):
            return guarded(
                p and s, q and t, clear(n, xs) and accepts(u(Tt())), clear(n, ys) and accepts(v(Tt())),
                join(pos, sort), lambda ok: join(absent(n, xs, ys, ds), result(u(Tt()), v(Tt()), child(ok))),
            )


def flattened(a: View, n: Nat, ds: Occurs, b: View, h: Telescope[a, n, ds, b]) -> Eq[accepts(a), clear(n, ds) and accepts(b)]:
    match a, n, h:
        case (_, 0, End(head)):
            return result(a, b, head)
        case (Through(_, x, child), _, Open(e, rest)):
            return trans(
                join(cong(bnot, e), flattened(child, n - 1, lambda j: ds(suc(j)), b, rest)),
                trans(assoc(bnot(ds(0)), clear(n - 1, lambda j: ds(suc(j))), accepts(b)), join(prepend(n - 1, ds), Refl())),
            )


class Row[a: Constructor, b: Constructor](Data):
    pass


@dataclass(frozen=True)
class Aligned[a: Constructor, b: Constructor](Row[a, b]):
    count: Eq[a.count, b.count]
    fields: Pi[Nat, lambda i: Fn[Eq[i < a.count, True], Related[a.fields(i), b.fields(i)]]]
    indices: Eq[a.indices, b.indices]
    hits: Pointwise[a.indices, a.hits, b.hits]


def scan_same(n: Nat, m: Nat, xs: Occurs, ys: Occurs, e: Eq[n, m], same: Pointwise[n, xs, ys]) -> Eq[
    every(n, xs), every(m, ys)
]:
    match e:
        case Refl():
            return compare(n, xs, ys, same)


def constructor_result(a: Constructor, b: Constructor, h: Row[a, b]) -> Eq[constructor(a), constructor(b)]:
    return join(
        scan_same(a.count, b.count, lambda i: accepts(a.fields(i)), lambda i: accepts(b.fields(i)), h.count,
                  lambda i: lambda lt: result(a.fields(i), b.fields(i), h.fields(i)(lt))),
        scan_same(a.indices, b.indices, lambda i: not a.hits(i), lambda i: not b.hits(i), h.indices,
                  lambda i: lambda lt: cong(bnot, h.hits(i)(lt))),
    )


# The live checker groups constructors by owner. The core admits any
# interleaving. A common parameter domain may also be visited once for
# each sibling. Matching in both directions permits both orderings.


type Covers[n: Nat, m: Nat, R: Fn[Nat, Nat, Type]] = Pi[Nat, lambda i: Fn[
    Eq[i < n, True], Exists[Nat, lambda j: And[Eq[j < m, True], R(i)(j)]]
]]
type Same[n: Nat, m: Nat, R: Fn[Nat, Nat, Type]] = And[
    Covers[n, m, R], Covers[m, n, lambda j: lambda i: R(i)(j)]
]


def project(
    n: Nat, m: Nat, xs: Occurs, ys: Occurs, R: Fn[Nat, Nat, Type], cover: Covers[n, m, R],
    rel: Pi[Nat, lambda i: Pi[Nat, lambda j: Fn[R(i)(j), Eq[xs(i), ys(j)]]]], h: Eq[every(m, ys), True],
    i: Nat, lt: Eq[i < n, True],
) -> Eq[xs(i), True]:
    match cover(i)(lt):
        case Pair(j, Both(bound, r)):
            return trans(rel(i)(j)(r), each(m, ys, h)(j)(bound))


def equivalent(a: Bool, b: Bool, one: Fn[Eq[a, True], Eq[b, True]], two: Fn[Eq[b, True], Eq[a, True]]) -> Eq[a, b]:
    match a, b:
        case (True, _):
            return sym(one(Refl()))
        case (_, True):
            return two(Refl())
        case (False, False):
            return Refl()


def reordered(
    n: Nat, m: Nat, xs: Occurs, ys: Occurs, R: Fn[Nat, Nat, Type], h: Same[n, m, R],
    rel: Pi[Nat, lambda i: Pi[Nat, lambda j: Fn[R(i)(j), Eq[xs(i), ys(j)]]]],
) -> Eq[every(n, xs), every(m, ys)]:
    return equivalent(
        every(n, xs), every(m, ys),
        lambda ok: all_true(m, ys, lambda j: lambda lt: project(
            m, n, ys, xs, lambda j: lambda i: R(i)(j), h.right,
            lambda y: lambda x: lambda r: sym(rel(x)(y)(r)), ok, j, lt,
        )),
        lambda ok: all_true(n, xs, lambda i: lambda lt: project(n, m, xs, ys, R, h.left, rel, ok, i, lt)),
    )


type Correspond[n: Nat, m: Nat, xs: Constructors, ys: Constructors] = Same[n, m, lambda i: lambda j: Row[xs(i), ys(j)]]
type Domains[n: Nat, m: Nat, xs: Occurs, ys: Occurs] = Same[n, m, lambda i: lambda j: Eq[xs(i), ys(j)]]


def group_result(n: Nat, m: Nat, xs: Constructors, ys: Constructors, h: Correspond[n, m, xs, ys]) -> Eq[group(n, xs), group(m, ys)]:
    return reordered(
        n, m, lambda i: constructor(xs(i)), lambda j: constructor(ys(j)), lambda i: lambda j: Row[xs(i), ys(j)],
        h, lambda i: lambda j: lambda r: constructor_result(xs(i), ys(j), r),
    )


def permission(
    n: Nat, m: Nat, xs: Constructors, ys: Constructors, h: Correspond[n, m, xs, ys],
    i: Nat, j: Nat, a: Occurs, b: Occurs, later: Domains[i, j, a, b],
) -> Eq[parameter(i, a, n, xs), parameter(j, b, m, ys)]:
    return join(
        reordered(i, j, lambda x: not a(x), lambda y: not b(y), lambda x: lambda y: Eq[a(x), b(y)],
                  later, lambda x: lambda y: lambda e: cong(bnot, e)),
        group_result(n, m, xs, ys, h),
    )
