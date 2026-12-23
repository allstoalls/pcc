"""``_collect`` after the world runs again: the private nodes are freed, and each kept object gives up the collection's hold."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import both, nat_eq_refl, nat_eq_true
from pcc.proof.collector_clear import Pays, can_pay, drop, head_false, pays_next, releases, rest_false
from pcc.proof.collector_batch import at
from pcc.proof.collector_disposal_source import collect_drain_loop1, collect_release_loop1
from pcc.proof.collector_free import Named, NamedEnd, NamedNext, and_no, put_other
from pcc.proof.collector_ground import pick_number
from pcc.proof.collector_hold import both_false, left_false
from pcc.proof.collector_refinement import branch, differ, look, otherwise, reads_ptr, step, true_is_false
from pcc.proof.collector_yard import every, gone_block, joins, kept_block
from pcc.proof.memory import (
    At, Cell, Count, Done, Gone, Link, Mem, Memory, Out, World, cleared, free, is_gone, put,
)
from pcc.proof.prelude import And, Both, Cons, Eq, Inl, Inr, List, Nil, Refl, Tt, Unit, absurd, cong, monus, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, linear, nonneg, suc


def size_of(xs: List[Nat]) -> Nat:
    match xs:
        case Nil():
            return 0
        case Cons(_, rest):
            return suc(size_of(rest))


def inside(i: Nat, n: Nat, more: Nat, size: Eq[n, i + suc(more)]) -> Eq[i < n, True]:
    return linear(size)


def past(i: Nat, n: Nat, size: Eq[n, i + 0]) -> Eq[i < n, False]:
    return linear(size)


def next_total(i: Nat, n: Nat, more: Nat, size: Eq[n, i + suc(more)]) -> Eq[n, suc(i) + more]:
    return linear(size)


# -- the nodes ---------------------------------------------------------------

class Nodes[base: Memory, desk: Nat, off: Fn[Nat, Bool], nodes: List[Nat], end: Fn[Nat, Bool]](Data):
    """The nodes are blocks, all different, and none is the array that names them. ``end`` holds all that ended."""


@dataclass(frozen=True)
class NodesEnd[base: Memory, desk: Nat, off: Fn[Nat, Bool]](Nodes[base, desk, off, Nil(), off]):
    pass


@dataclass(frozen=True)
class NodesNext[base: Memory, desk: Nat, off: Fn[Nat, Bool], x: Nat, rest: List[Nat], end: Fn[Nat, Bool]](
    Nodes[base, desk, off, Cons(x, rest), end]
):
    block: Eq[is_gone(base.heap(x)(0)), False]
    away: Eq[x == desk, False]
    fresh: Eq[off(x), False]
    more: Nodes[base, desk, joins(off, x), rest, end]


class Wiped[base: Memory, off: Fn[Nat, Bool], m: Memory](Data):
    """The blocks ``off`` have ended, and nothing else has changed."""


@dataclass(frozen=True)
class Wipes[base: Memory, off: Fn[Nat, Bool], m: Memory](Wiped[base, off, m]):
    same: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[off(b), False], Eq[m.heap(b)(o), base.heap(b)(o)]]]]
    ended: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[off(b), True], Eq[m.heap(b)(o), Gone()]]]]
    names: Pi[Nat, lambda x: Eq[m.globals(x), base.globals(x)]]
    next: Eq[m.next, base.next]


class Drained[base: Memory, off: Fn[Nat, Bool], out: Out[Unit]](Data):
    pass


@dataclass(frozen=True)
class Drains[base: Memory, off: Fn[Nat, Bool], out: Out[Unit]](Drained[base, off, out]):
    after: Memory
    ended: Eq[out, Done(after, Tt())]
    wiped: Wiped[base, off, after]


def drains_first(base: Memory, off: Fn[Nat, Bool], out: Out[Unit], rest: Out[Unit], runs: Eq[out, rest], more: Drained[base, off, rest]) -> Drained[
    base, off, out
]:
    match runs:
        case Refl():
            return more


def wipes_one(base: Memory, off: Fn[Nat, Bool], m: Memory, x: Nat, wiped: Wiped[base, off, m]) -> Wiped[
    base, joins(off, x), Mem(cleared(m.heap, x), m.globals, m.next)
]:
    match wiped:
        case Wipes(same, ended, names, next):
            return Wipes(
                lambda b: lambda o: lambda e: trans(
                    kept_block(b == x, m.heap(b)(o), rest_false(off(b), b == x, e)), same(b)(o)(head_false(off(b), b == x, e))
                ),
                lambda b: lambda o: lambda e: gone_block(off(b), b == x, m.heap(b)(o), e, ended(b)(o)),
                names, next,
            )


def frees_node(base: Memory, off: Fn[Nat, Bool], m: Memory, x: Nat, wiped: Wiped[base, off, m], block: Eq[is_gone(base.heap(x)(0)), False], fresh: Eq[
    off(x), False
]) -> Eq[free(m, At(x, 0)), Done(Mem(cleared(m.heap, x), m.globals, m.next), Tt())]:
    match wiped:
        case Wipes(same, _, _, _):
            return otherwise(trans(cong(lambda c: is_gone(c), same(x)(0)(fresh)), block), Refl())


def reads_named(base: Memory, off: Fn[Nat, Bool], m: Memory, desk: Nat, o: Nat, x: Nat, wiped: Wiped[base, off, m], stays: Eq[
    off(desk), False
], word: Eq[base.heap(desk)(o), Link(At(x, 0))]) -> Eq[m.heap(desk)(o), Link(At(x, 0))]:
    match wiped:
        case Wipes(same, _, _, _):
            return trans(same(desk)(o)(stays), word)


def not_flipped(a: Nat, b: Nat, no: Eq[a == b, False]) -> Eq[b == a, False]:
    return differ(b, a, lambda e: true_is_false(a == b, trans(cong(lambda z: a == z, e), nat_eq_refl(a)), no))


def drains_nodes(
    w: World, base: Memory, off: Fn[Nat, Bool], end: Fn[Nat, Bool], m: Memory, desk: Nat, start: Nat, i: Nat, total: Nat, nodes: List[Nat],
    spare: Nat, named: Named[base, desk, start, i, nodes], blocks: Nodes[base, desk, off, nodes, end], wiped: Wiped[base, off, m],
    stays: Eq[off(desk), False], size: Eq[total, i + size_of(nodes)],
) -> Drained[base, end, collect_drain_loop1(spare + suc(size_of(nodes)), w, m, nonneg(total), At(desk, start), nonneg(i))]:
    """Each node that the free loop took off its list is freed once."""
    match nodes, named, blocks:
        case (Nil(), NamedEnd(), NodesEnd()):
            return Drains(m, otherwise(past(i, total, size), Refl()), wiped)
        case (Cons(x, rest), NamedNext(word, more), NodesNext(block, away, fresh, others)):
            return drains_first(
                base, end, collect_drain_loop1(spare + suc(size_of(Cons(x, rest))), w, m, nonneg(total), At(desk, start), nonneg(i)),
                collect_drain_loop1(
                    spare + suc(size_of(rest)), w, Mem(cleared(m.heap, x), m.globals, m.next), nonneg(total), At(desk, start), nonneg(suc(i))
                ),
                branch(inside(i, total, size_of(rest), size), step(
                    reads_ptr(m, At(desk, start + i * 8), 0, At(x, 0), reads_named(base, off, m, desk, start + i * 8, x, wiped, stays, word)),
                    step(frees_node(base, off, m, x, wiped, block, fresh), Refl()),
                )),
                drains_nodes(
                    w, base, joins(off, x), end, Mem(cleared(m.heap, x), m.globals, m.next), desk, start, suc(i), total, rest, spare, more,
                    others, wipes_one(base, off, m, x, wiped), both_false(off(desk), desk == x, stays, not_flipped(x, desk, away)),
                    next_total(i, total, size_of(rest), size),
                ),
            )


# -- the objects that stay ---------------------------------------------------

class Owed[thing: Fn[Nat, Bool], base: Memory, counts: Fn[Nat, Nat], m: Memory](Data):
    """The objects that are left have these counts, and no other word has changed."""


@dataclass(frozen=True)
class Owes[thing: Fn[Nat, Bool], base: Memory, counts: Fn[Nat, Nat], m: Memory](Owed[thing, base, counts, m]):
    counted: Pi[Nat, lambda v: Fn[Eq[thing(v), True], Eq[m.heap(v)(0), Count(nonneg(counts(v)))]]]
    same: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[thing(b) and o == 0, False], Eq[m.heap(b)(o), base.heap(b)(o)]]]]
    names: Pi[Nat, lambda x: Eq[m.globals(x), base.globals(x)]]
    next: Eq[m.next, base.next]


def All(thing: Fn[Nat, Bool], left: List[Nat]) -> Type:
    match left:
        case Nil():
            return Eq[True, True]
        case Cons(u, rest):
            return And[Eq[thing(u), True], All(thing, rest)]


class Let[thing: Fn[Nat, Bool], base: Memory, counts: Fn[Nat, Nat], out: Out[Unit]](Data):
    pass


@dataclass(frozen=True)
class Lets[thing: Fn[Nat, Bool], base: Memory, counts: Fn[Nat, Nat], out: Out[Unit]](Let[thing, base, counts, out]):
    after: Memory
    ended: Eq[out, Done(after, Tt())]
    owed: Owed[thing, base, counts, after]


def lets_first(
    thing: Fn[Nat, Bool], base: Memory, counts: Fn[Nat, Nat], out: Out[Unit], rest: Out[Unit], runs: Eq[out, rest],
    more: Let[thing, base, counts, rest],
) -> Let[thing, base, counts, out]:
    match runs:
        case Refl():
            return more


def count_owed(thing: Fn[Nat, Bool], base: Memory, counts: Fn[Nat, Nat], m: Memory, u: Nat, owed: Owed[thing, base, counts, m], t: Eq[
    thing(u), True
]) -> Eq[m.heap(u)(0), Count(nonneg(counts(u)))]:
    match owed:
        case Owes(counted, _, _, _):
            return counted(u)(t)


def word_owed(thing: Fn[Nat, Bool], base: Memory, counts: Fn[Nat, Nat], m: Memory, b: Nat, o: Nat, new: Cell, owed: Owed[
    thing, base, counts, m
], no: Eq[thing(b), False], word: Eq[base.heap(b)(o), new]) -> Eq[m.heap(b)(o), new]:
    match owed:
        case Owes(_, same, _, _):
            return trans(same(b)(o)(left_false(thing(b), o == 0, no)), word)


def thing_word(thing: Fn[Nat, Bool], b: Nat, o: Nat, u: Nat, t: Eq[thing(u), True], no: Eq[thing(b) and o == 0, False]) -> Eq[
    o == 0 and b == u, False
]:
    match look(o == 0), look(b == u):
        case (Inr(other), _):
            return left_false(o == 0, b == u, other)
        case (_, Inr(other)):
            return and_no(o == 0, b == u, other)
        case (Inl(first), Inl(same)):
            return absurd(true_is_false(thing(b) and o == 0, both(trans(cong(lambda x: thing(x), nat_eq_true(b, u, same)), t), first), no))


def owes_less(
    thing: Fn[Nat, Bool], base: Memory, counts: Fn[Nat, Nat], m: Memory, u: Nat, n: Nat, owed: Owed[thing, base, counts, m],
    t: Eq[thing(u), True],
) -> Owed[thing, base, at(u, n, counts), put(m, At(u, 0), 0, Count(nonneg(n)))]:
    match owed:
        case Owes(counted, same, names, next):
            return Owes(
                lambda v: lambda e: pick_number(v == u, n, counts(v), m.heap(v)(0), counted(v)(e)),
                lambda b: lambda o: lambda e: trans(
                    put_other(m, u, 0, Count(nonneg(n)), b, o, thing_word(thing, b, o, u, t, e)), same(b)(o)(e)
                ),
                names, next,
            )


def lets_go(
    w: World, thing: Fn[Nat, Bool], base: Memory, counts: Fn[Nat, Nat], m: Memory, bag: Nat, top: Nat, i: Nat, total: Nat, left: List[Nat],
    spare: Nat, named: Named[base, bag, top, i, left], things: All(thing, left), owed: Owed[thing, base, counts, m], no_bag: Eq[
        thing(bag), False
    ], pays: Pays(lambda v: every(v), counts, left), size: Eq[total, i + size_of(left)],
) -> Let[
    thing, base, drop(lambda v: every(v), counts, left),
    collect_release_loop1(spare + suc(size_of(left)), w, m, nonneg(total), At(bag, top), nonneg(i)),
]:
    """Each kept object gives up exactly one count."""
    match left, named, things:
        case (Nil(), NamedEnd(), _):
            return Lets(m, otherwise(past(i, total, size), Refl()), owed)
        case (Cons(u, rest), NamedNext(word, more), Both(t, others)):
            return lets_first(
                thing, base, drop(lambda v: every(v), counts, Cons(u, rest)),
                collect_release_loop1(spare + suc(size_of(Cons(u, rest))), w, m, nonneg(total), At(bag, top), nonneg(i)),
                collect_release_loop1(
                    spare + suc(size_of(rest)), w, put(m, At(u, 0), 0, Count(nonneg(monus(counts(u), 1)))), nonneg(total), At(bag, top),
                    nonneg(suc(i)),
                ),
                branch(inside(i, total, size_of(rest), size), step(
                    reads_ptr(m, At(bag, top + i * 8), 0, At(u, 0), word_owed(
                        thing, base, counts, m, bag, top + i * 8, Link(At(u, 0)), owed, no_bag, word
                    )),
                    step(releases(
                        m, u, counts(u), count_owed(thing, base, counts, m, u, owed, t),
                        can_pay(lambda v: every(v), counts, u, rest, pays, Refl()),
                    ), Refl()),
                )),
                lets_go(
                    w, thing, base, at(u, monus(counts(u), 1), counts), put(m, At(u, 0), 0, Count(nonneg(monus(counts(u), 1)))), bag, top,
                    suc(i), total, rest, spare, more, others, owes_less(thing, base, counts, m, u, monus(counts(u), 1), owed, t), no_bag,
                    pays_next(lambda v: every(v), counts, u, rest, pays), next_total(i, total, size_of(rest), size),
                ),
            )
