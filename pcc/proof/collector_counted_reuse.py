"""Compiled code takes an object out of a pool.

``reuses`` is about ``fixed`` of ``collector_counted_code``, which stands for the
functions of every size. When a pool has an object, the code gets one that is
live, has one count and names nothing. It is in no pool any more, so it is not
given out twice. In the model this is no move: the count passes from the pool to
the code. When the pool has none, the code asks the runtime.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_of_eq, nat_eq_refl, nat_eq_true
from pcc.proof.collection import First, Later, Member, clash, look
from pcc.proof.collector_counted_code import fixed, obtain
from pcc.proof.collector_counted_discard import put_at, put_off, put_other, reads, reads_back, stores_word, takes_any
from pcc.proof.collector_counted_heap import InLine, Line, Single, turned
from pcc.proof.collector_counted_kept import by_value, other_space, other_top, space_is_no_top, top_is_no_space
from pcc.proof.collector_counted_letting import on_shelf, placed
from pcc.proof.collector_counted_memory import Address, Host, Number, Word
from pcc.proof.collector_counted_shown import (
    Closed, Keeps, NoneKept, OnePool, Pool, Room, Shelf, Showing, Shown, Stays, StaysHere, far_word, form_moves, named, room_moves, shelf_moves,
)
from pcc.proof.collector_counted_words import is_number, load_at, plus, store_at, takes_word, word_cell
from pcc.proof.collector_refinement import branch, differ, otherwise, step
from pcc.proof.heap_safety import Heap
from pcc.proof.memory import At, Count, Done, Link, Memory, Out, World, bind, put
from pcc.proof.prelude import Cons, Empty, Eq, Inl, Inr, List, Nil, Refl, Tt, absurd, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, linear, nonneg, suc


# -- memory after it ---------------------------------------------------------

def moved_on(m: Memory, k: Nat, pools: Nat, link: Word) -> Memory:
    """The pool begins with the next object."""
    return put(m, At(pools, k * 16), 0, word_cell(link))


def roomier(m: Memory, k: Nat, pools: Nat, space: Nat, link: Word) -> Memory:
    return put(moved_on(m, k, pools, link), At(pools, k * 16 + 8), 0, Count(nonneg(suc(space))))


def reused(m: Memory, k: Nat, pools: Nat, space: Nat, link: Word, p: Nat, d: Nat) -> Memory:
    return put(roomier(m, k, pools, space, link), At(p, 0), 16, Link(At(d, 0)))


def reused_block(m: Memory, k: Nat, pools: Nat, space: Nat, link: Word, p: Nat, d: Nat, b: Nat, o: Nat, a: Eq[b == p, False], c: Eq[
    b == pools, False
]) -> Eq[reused(m, k, pools, space, link, p, d).heap(b)(o), m.heap(b)(o)]:
    return trans(put_other(roomier(m, k, pools, space, link), p, 0, 16, Link(At(d, 0)), b, o, a), trans(
        put_other(moved_on(m, k, pools, link), pools, k * 16 + 8, 0, Count(nonneg(suc(space))), b, o, c),
        put_other(m, pools, k * 16, 0, word_cell(link), b, o, c),
    ))


def reused_own(m: Memory, k: Nat, pools: Nat, space: Nat, link: Word, p: Nat, d: Nat, b: Nat, o: Nat, c: Eq[b == pools, False], kind: Eq[o == 16, False]) -> Eq[
    reused(m, k, pools, space, link, p, d).heap(b)(o), m.heap(b)(o)
]:
    """Of the object only the word of its descriptor changes."""
    return trans(otherwise(kind, Refl()), trans(
        put_other(moved_on(m, k, pools, link), pools, k * 16 + 8, 0, Count(nonneg(suc(space))), b, o, c),
        put_other(m, pools, k * 16, 0, word_cell(link), b, o, c),
    ))


def pool_word(m: Memory, k: Nat, pools: Nat, space: Nat, link: Word, p: Nat, d: Nat, o: Nat, c: Eq[pools == p, False], a: Eq[o == k * 16, False], e: Eq[
    o == k * 16 + 8, False
]) -> Eq[reused(m, k, pools, space, link, p, d).heap(pools)(o), m.heap(pools)(o)]:
    return trans(put_other(roomier(m, k, pools, space, link), p, 0, 16, Link(At(d, 0)), pools, o, c), trans(
        put_off(moved_on(m, k, pools, link), pools, k * 16 + 8, 0, Count(nonneg(suc(space))), pools, o, e),
        put_off(m, pools, k * 16, 0, word_cell(link), pools, o, a),
    ))


def pool_top(m: Memory, k: Nat, pools: Nat, space: Nat, link: Word, p: Nat, d: Nat, c: Eq[pools == p, False]) -> Eq[
    reused(m, k, pools, space, link, p, d).heap(pools)(k * 16), word_cell(link)
]:
    return trans(put_other(roomier(m, k, pools, space, link), p, 0, 16, Link(At(d, 0)), pools, k * 16, c), trans(
        put_off(moved_on(m, k, pools, link), pools, k * 16 + 8, 0, Count(nonneg(suc(space))), pools, k * 16, top_is_no_space(k, k)),
        put_at(m, pools, k * 16, 0, word_cell(link)),
    ))


def pool_space(m: Memory, k: Nat, pools: Nat, space: Nat, link: Word, p: Nat, d: Nat, c: Eq[pools == p, False]) -> Eq[
    reused(m, k, pools, space, link, p, d).heap(pools)(k * 16 + 8), Count(nonneg(suc(space)))
]:
    return trans(
        put_other(roomier(m, k, pools, space, link), p, 0, 16, Link(At(d, 0)), pools, k * 16 + 8, c),
        put_at(moved_on(m, k, pools, link), pools, k * 16 + 8, 0, Count(nonneg(suc(space)))),
    )


# -- the code ----------------------------------------------------------------

def one_more_space(m: Memory, space: Nat) -> Eq[plus(m, Number(nonneg(space)), Number(nonneg(1))), Done(m, Number(nonneg(suc(space))))]:
    return Refl()


def takes_out(
    fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat, k: Nat, d: Nat, p: Nat, space: Nat, link: Word, table: Eq[p == pools, False],
    top: Eq[m.heap(pools)(k * 16), Link(At(p, 0))], left: Eq[m.heap(pools)(k * 16 + 8), Count(nonneg(space))],
    word: Eq[m.heap(p)(24), word_cell(link)], typed: Eq[m.heap(p)(16), Link(At(empty, 0))],
) -> Eq[fixed(fuel, w, h, m, empty, pools, k, Address(At(d, 0))), Done(reused(m, k, pools, space, link, p, d), Address(At(p, 0)))]:
    return step(reads(m, m.heap(pools)(k * 16), Link(At(p, 0)), Address(At(p, 0)), top, Refl()), step(
        reads(m, m.heap(p)(24), word_cell(link), link, word, reads_back(m, link)), step(
            stores_word(m, pools, k * 16, 0, link, Link(At(p, 0)), top, Refl()), step(
                reads(moved_on(m, k, pools, link), moved_on(m, k, pools, link).heap(pools)(k * 16 + 8), Count(nonneg(space)), Number(nonneg(space)), trans(
                    put_off(m, pools, k * 16, 0, word_cell(link), pools, k * 16 + 8, space_is_no_top(k, k)), left
                ), Refl()), step(one_more_space(moved_on(m, k, pools, link), space), step(
                    stores_word(moved_on(m, k, pools, link), pools, k * 16 + 8, 0, Number(nonneg(suc(space))), Count(nonneg(space)), trans(
                        put_off(m, pools, k * 16, 0, word_cell(link), pools, k * 16 + 8, space_is_no_top(k, k)), left
                    ), Refl()), step(
                        stores_word(roomier(m, k, pools, space, link), p, 0, 16, Address(At(d, 0)), Link(At(empty, 0)), trans(
                            put_other(moved_on(m, k, pools, link), pools, k * 16 + 8, 0, Count(nonneg(suc(space))), p, 16, table),
                            trans(put_other(m, pools, k * 16, 0, word_cell(link), p, 16, table), typed),
                        ), Refl()), Refl()
                    )
                ))
            )
        )
    ))


# -- the pools after it ------------------------------------------------------

def out_of_order(home: Fn[Nat, Nat], q: Nat, p: Nat, i: Nat, k: Nat, here: Eq[home(q), i], there: Eq[home(p), k], no: Eq[i == k, False]) -> Eq[q == p, False]:
    """Objects of two pools are two objects."""
    match look(q == p):
        case Inr(other):
            return other
        case Inl(same):
            match nat_eq_true(q, p, same):
                case Refl():
                    return absurd(clash(i == k, nat_eq_of_eq(i, k, trans(sym(here), there)), no))


def stays_kept(
    a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], pools: Nat, k: Nat, space: Nat, link: Word, p: Nat, d: Nat, no_pool: Eq[a.live(pools), False],
    q: Nat, apart: Eq[q == p, False], alive: Eq[a.live(q), True],
) -> Stays[m, reused(m, k, pools, space, link, p, d), a.live, a.live, open, open, home, placed(home, p, 17), q]:
    return StaysHere(
        lambda o: lambda _: reused_block(m, k, pools, space, link, p, d, q, o, apart, by_value(a.live, q, pools, alive, no_pool)), Refl(), Refl(),
        otherwise(turned(q, p, apart), Refl()),
    )


def pool_then(
    a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, k: Nat, space: Nat, link: Word, p: Nat, d: Nat, rest: List[Nat],
    i: Nat, alive: Eq[a.live(p), True], place: Eq[home(p), k], no_pool: Eq[a.live(pools), False], line: Line[a, Cons(p, rest)],
    shelf: Shelf[m, a.live, open, home, empty, k, link, rest], closed: Closed(a.edges, Cons(p, rest)), pool: Pool[a, m, open, home, empty, pools, i],
) -> Pool[a, reused(m, k, pools, space, link, p, d), open, placed(home, p, 17), empty, pools, i]:
    match look(i == k):
        case Inl(yes):
            match nat_eq_true(i, k, yes), line:
                case (Refl(), InLine(_, others, more)):
                    return OnePool(
                        link, suc(space), rest, pool_top(m, k, pools, space, link, p, d, turned(p, pools, by_value(a.live, p, pools, alive, no_pool))),
                        pool_space(m, k, pools, space, link, p, d, turned(p, pools, by_value(a.live, p, pools, alive, no_pool))), shelf_moves(
                            m, reused(m, k, pools, space, link, p, d), a.live, a.live, open, open, home, placed(home, p, 17), empty, k, link, rest,
                            lambda q: lambda t: lambda lives: lambda _: lambda _: stays_kept(
                                a, m, open, home, pools, k, space, link, p, d, no_pool, q, turned(p, q, others(q)(t)), lives
                            ), shelf,
                        ), more, lambda q: lambda t: closed(q)(Later(t)),
                    )
        case Inr(no):
            match pool:
                case OnePool(head, room, items, top, left, shelf2, line2, closed2):
                    return OnePool(
                        head, room, items, trans(pool_word(
                            m, k, pools, space, link, p, d, i * 16, turned(p, pools, by_value(a.live, p, pools, alive, no_pool)), other_top(i, k, no),
                            top_is_no_space(i, k),
                        ), top), trans(pool_word(
                            m, k, pools, space, link, p, d, i * 16 + 8, turned(p, pools, by_value(a.live, p, pools, alive, no_pool)), space_is_no_top(i, k),
                            other_space(i, k, no),
                        ), left), shelf_moves(
                            m, reused(m, k, pools, space, link, p, d), a.live, a.live, open, open, home, placed(home, p, 17), empty, i, head, items,
                            lambda q: lambda _: lambda lives: lambda _: lambda there: stays_kept(
                                a, m, open, home, pools, k, space, link, p, d, no_pool, q, out_of_order(home, q, p, i, k, there, place, no), lives
                            ), shelf2,
                        ), line2, closed2,
                    )


def shown_then(
    a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, k: Nat, space: Nat, link: Word, p: Nat, d: Nat, rest: List[Nat],
    alive: Eq[a.live(p), True], aside: Eq[open(p), True], place: Eq[home(p), k], line: Line[a, Cons(p, rest)],
    shelf: Shelf[m, a.live, open, home, empty, k, link, rest], closed: Closed(a.edges, Cons(p, rest)),
    shown: Showing[a, m, open, home, empty, pools, Nil()],
) -> Showing[a, reused(m, k, pools, space, link, p, d), open, placed(home, p, 17), empty, pools, Nil()]:
    match shown:
        case Shown(good, bare, counts, forms, settled, no_object, no_pool, pooled):
            return Shown(
                good, bare, lambda b: lambda lives: lambda apart: trans(
                    reused_own(m, k, pools, space, link, p, d, b, 0, by_value(a.live, b, pools, lives, no_pool), Refl()), counts(b)(lives)(apart)
                ), lambda b: lambda lives: lambda filled: form_moves(
                    m, reused(m, k, pools, space, link, p, d), a.live, a.live, a.edges, a.edges, pools, b, lambda o: lambda _: reused_block(
                        m, k, pools, space, link, p, d, b, o, turned(p, b, by_value(open, p, b, aside, filled)), by_value(a.live, b, pools, lives, no_pool)
                    ), lambda t: lambda static: lambda apart: lambda o: lambda _: reused_block(
                        m, k, pools, space, link, p, d, t, o, turned(p, t, by_value(a.live, p, t, alive, static)), apart
                    ), lambda t: lambda static: static, Refl(), forms(b)(lives)(filled),
                ), settled, no_object, no_pool, lambda i: lambda low: pool_then(
                    a, m, open, home, empty, pools, k, space, link, p, d, rest, i, alive, place, no_pool, line, shelf, closed, pooled(i)(low)
                ),
            )


# -- the whole of it ---------------------------------------------------------

class Taken[
    a: Heap, m: Memory, open: Fn[Nat, Bool], empty: Nat, pools: Nat, k: Nat, d: Nat, out: Fn[Nat, Out[Word]], asks: Fn[Nat, Out[Word]],
](Data):
    pass


@dataclass(frozen=True)
class Asks[
    a: Heap, m: Memory, open: Fn[Nat, Bool], empty: Nat, pools: Nat, k: Nat, d: Nat, out: Fn[Nat, Out[Word]], asks: Fn[Nat, Out[Word]],
](Taken[a, m, open, empty, pools, k, d, out, asks]):
    """The pool is empty, and the object comes from the runtime."""
    runs: Pi[Nat, lambda fuel: Eq[out(fuel), bind(asks(fuel), lambda m: lambda x: Done(m, x))]]


@dataclass(frozen=True)
class Takes[
    a: Heap, m: Memory, open: Fn[Nat, Bool], empty: Nat, pools: Nat, k: Nat, d: Nat, out: Fn[Nat, Out[Word]], asks: Fn[Nat, Out[Word]],
](Taken[a, m, open, empty, pools, k, d, out, asks]):
    """Object ``p`` was the first of its pool. Its slots are to be filled."""
    p: Nat
    after: Memory
    home: Fn[Nat, Nat]
    runs: Pi[Nat, lambda fuel: Eq[out(fuel), Done(after, Address(At(p, 0)))]]
    alive: Eq[a.live(p), True]
    aside: Eq[open(p), True]
    away: Eq[home(p), 17]
    single: Single[a, p]
    nothing: Eq[named(a.edges, p), Nil()]
    typed: Eq[after.heap(p)(16), Link(At(d, 0))]
    room: Room(after, p, k)
    shown: Showing[a, after, open, home, empty, pools, Nil()]


def not_the_type(j: Nat) -> Eq[32 + j * 8 == 16, False]:
    return differ(32 + j * 8, 16, lambda e: linear(e))


def reuses(
    w: World, h: Host, a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, k: Nat, d: Nat, small: Eq[k <= 16, True],
    shown: Showing[a, m, open, home, empty, pools, Nil()],
) -> Taken[
    a, m, open, empty, pools, k, d, lambda fuel: fixed(fuel, w, h, m, empty, pools, k, Address(At(d, 0))),
    lambda fuel: obtain(fuel, w, h, m, empty, pools, Address(At(d, 0)), Number(nonneg(0))),
]:
    match shown:
        case Shown(_, _, _, _, _, _, no_pool, pooled):
            match pooled(k)(small):
                case OnePool(head, space, items, top, left, shelf, line, closed):
                    match items, shelf, line:
                        case (Nil(), NoneKept(), _):
                            return Asks(lambda fuel: step(
                                reads(m, m.heap(pools)(k * 16), Count(nonneg(0)), Number(nonneg(0)), top, Refl()), Refl()
                            ))
                        case (Cons(p, rest), Keeps(alive, aside, place, typed, _, room, link, word, more), InLine(single, _, _)):
                            return Takes(
                                p, reused(m, k, pools, space, link, p, d), placed(home, p, 17), lambda fuel: takes_out(
                                    fuel, w, h, m, empty, pools, k, d, p, space, link, by_value(a.live, p, pools, alive, no_pool), top, left, word, typed
                                ), alive, aside, branch(nat_eq_refl(p), Refl()), single, closed(p)(First()),
                                put_at(roomier(m, k, pools, space, link), p, 0, 16, Link(At(d, 0))), lambda j: lambda inside: trans(
                                    cong(lambda c: takes_word(c), reused_own(
                                        m, k, pools, space, link, p, d, p, 32 + j * 8, by_value(a.live, p, pools, alive, no_pool), not_the_type(j)
                                    )), room(j)(inside)
                                ), shown_then(a, m, open, home, empty, pools, k, space, link, p, d, rest, alive, aside, place, line, more, closed, shown),
                            )
