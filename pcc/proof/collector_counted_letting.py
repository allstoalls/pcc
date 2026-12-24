"""After compiled code has kept a dead object or given it back, memory still shows the heap.

``lets_go_of`` is about ``discard`` of ``collector_counted_code``. An object that
is kept stays live, with its pool as its one owner, so the heap of the model does
not change. One that goes back takes its count and its storage with it.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, nat_eq_refl, nat_eq_true
from pcc.proof.collection import Edge, First, Later, Member, Ref, clash, inside, look
from pcc.proof.collector_counted_code import discard
from pcc.proof.collector_counted_discard import (
    Bodied, Body, GivesBack, chooses, gives_back, goes_back, is_small, keeps, keeps_it, kept, looks, put_other, reads, starts, untyped,
)
from pcc.proof.collector_counted_heap import (
    Bare, Discards, InLine, IsSingle, Line, NoMore, Single, discarded, discards, give_line, names_none, turned, untouched,
)
from pcc.proof.collector_counted_kept import (
    by_place, by_value, kept_block, kept_link, kept_own, kept_type, other_space, other_top, space_is_no_top, table_space, table_top, table_word,
    top_is_no_space,
)
from pcc.proof.collector_counted_memory import Address, Host, Number, Word
from pcc.proof.collector_counted_shown import (
    Closed, Formed, Keeps, NoneKept, OnePool, Pool, Room, SameBlock, Shelf, Showing, Shown, Stays, StaysHere, flagged, form_moves, has_edge, is_named,
    member_of, named, named_left, room_moves, shelf_moves,
)
from pcc.proof.collector_counted_slot_loop import Counts, one_less
from pcc.proof.collector_counted_words import is_number, takes_word, word_cell
from pcc.proof.collector_refinement import branch, differ, otherwise, step
from pcc.proof.heap_safety import Good, Heap, Sound, only, surviving, surviving_member
from pcc.proof.memory import At, Cell, Count, Done, Link, Memory, Out, World
from pcc.proof.prelude import Both, Cons, Empty, Eq, Inl, Inr, List, Nil, Refl, Tt, Unit, absurd, cong, monus, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible, linear, nonneg, suc


def placed(home: Fn[Nat, Nat], v: Nat, k: Nat) -> Fn[Nat, Nat]:
    return lambda x: k if v == x else home(x)


# -- into the pool -----------------------------------------------------------

def pool_numbers(words: Nat, small: Eq[32 + words * 8 <= 160, True]) -> Eq[words <= 16, True]:
    return linear(small)


def on_shelf(
    m: Memory, live: Fn[Nat, Bool], open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, k: Nat, head: Word, items: List[Nat],
    shelf: Shelf[m, live, open, home, empty, k, head, items], p: Nat, t: Member[p, items],
) -> Eq[home(p), k]:
    match items, shelf, t:
        case (Cons(_, _), Keeps(_, _, place, _, _, _, _, _, _), First()):
            return place
        case (Cons(_, rest), Keeps(_, _, _, _, _, _, next, _, more), Later(below)):
            return on_shelf(m, live, open, home, empty, k, next, rest, more, p, below)


def stays_beside(
    m: Memory, k: Memory, a: Heap, open: Fn[Nat, Bool], home: Fn[Nat, Nat], pools: Nat, v: Nat, words: Nat, i: Nat, small: Eq[i <= 16, True],
    away: Eq[home(v), 17], no_pool: Eq[a.live(pools), False],
    same: Pi[Nat, lambda b: Fn[Eq[b == v, False], Eq[b == pools, False], SameBlock(m, k, b)]],
    p: Nat, alive: Eq[a.live(p), True], place: Eq[home(p), i],
) -> Stays[m, k, a.live, a.live, open, open, home, placed(home, v, words), p]:
    return StaysHere(
        same(p)(by_place(home, p, v, i, place, small, away))(by_value(a.live, p, pools, alive, no_pool)), Refl(), Refl(),
        otherwise(turned(p, v, by_place(home, p, v, i, place, small, away)), Refl()),
    )


def other_pool(
    a: Heap, m: Memory, k: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, words: Nat, i: Nat,
    small: Eq[i <= 16, True], away: Eq[home(v), 17], no_pool: Eq[a.live(pools), False],
    same: Pi[Nat, lambda b: Fn[Eq[b == v, False], Eq[b == pools, False], SameBlock(m, k, b)]],
    tops: Eq[k.heap(pools)(i * 16), m.heap(pools)(i * 16)], spaces: Eq[k.heap(pools)(i * 16 + 8), m.heap(pools)(i * 16 + 8)],
    pool: Pool[a, m, open, home, empty, pools, i],
) -> Pool[a, k, open, placed(home, v, words), empty, pools, i]:
    match pool:
        case OnePool(head, space, items, top, left, shelf, line, closed):
            return OnePool(head, space, items, trans(tops, top), trans(spaces, left), shelf_moves(
                m, k, a.live, a.live, open, open, home, placed(home, v, words), empty, i, head, items,
                lambda p: lambda alive: lambda _: lambda place: stays_beside(m, k, a, open, home, pools, v, words, i, small, away, no_pool, same, p, alive, place),
                shelf,
            ), line, closed)


def past_first(edges: List[Edge], v: Nat, items: List[Nat], nothing: Eq[named(edges, v), Nil()], closed: Closed(edges, items), p: Nat, t: Member[
    p, Cons(v, items)
]) -> Eq[named(edges, p), Nil()]:
    match t:
        case First():
            return nothing
        case Later(below):
            return closed(p)(below)


def new_pool(
    a: Heap, m: Memory, k: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, words: Nat, small: Eq[words <= 16, True],
    away: Eq[home(v), 17], no_pool: Eq[a.live(pools), False],
    same: Pi[Nat, lambda b: Fn[Eq[b == v, False], Eq[b == pools, False], SameBlock(m, k, b)]],
    head: Word, space: Nat, items: List[Nat], tops: Eq[k.heap(pools)(words * 16), Link(At(v, 0))],
    spaces: Eq[k.heap(pools)(words * 16 + 8), Count(nonneg(space) - nonneg(1))], some: Eq[1 <= space, True],
    shelf: Shelf[m, a.live, open, home, empty, words, head, items], line: Line[a, items], closed: Closed(a.edges, items),
    alive: Eq[a.live(v), True], aside: Eq[open(v), True], single: Single[a, v], nothing: Eq[named(a.edges, v), Nil()],
    typed: Eq[k.heap(v)(16), Link(At(empty, 0))], flags: Eq[flagged(k.heap(v)(12)), True], room: Room(k, v, words),
    word: Eq[k.heap(v)(24), word_cell(head)],
) -> Pool[a, k, open, placed(home, v, words), empty, pools, words]:
    return OnePool(
        Address(At(v, 0)), monus(space, 1), Cons(v, items), tops, trans(spaces, cong(lambda n: Count(n), one_less(space, some))), Keeps(
            alive, aside, branch(nat_eq_refl(v), Refl()), typed, flags, room, head, word, shelf_moves(
                m, k, a.live, a.live, open, open, home, placed(home, v, words), empty, words, head, items,
                lambda p: lambda lives: lambda _: lambda place: stays_beside(
                    m, k, a, open, home, pools, v, words, words, small, away, no_pool, same, p, lives, place
                ), shelf,
            )
        ), InLine(single, lambda y: lambda t: turned(y, v, by_place(
            home, y, v, words, on_shelf(m, a.live, open, home, empty, words, head, items, shelf, y, t), small, away
        )), line), lambda p: lambda t: past_first(a.edges, v, items, nothing, closed, p, t),
    )


def kept_same(m: Memory, v: Nat, empty: Nat, words: Nat, pools: Nat, space: Nat, head: Word) -> Pi[Nat, lambda b: Fn[
    Eq[b == v, False], Eq[b == pools, False], SameBlock(m, kept(untyped(m, v, empty), v, words, pools, space, head), b)
]]:
    return lambda b: lambda apart: lambda other: lambda o: lambda _: kept_block(m, v, empty, words, pools, space, head, b, o, apart, other)


def not_header(j: Nat, o: Nat, low: Eq[o < 32, True]) -> Eq[32 + j * 8 == o, False]:
    return differ(32 + j * 8, o, lambda e: linear(low, e))


def kept_room(m: Memory, v: Nat, empty: Nat, words: Nat, pools: Nat, space: Nat, head: Word, apart: Eq[v == pools, False], room: Room(m, v, words)) -> Room(
    kept(untyped(m, v, empty), v, words, pools, space, head), v, words
):
    return lambda j: lambda inside: trans(
        cong(lambda c: takes_word(c), kept_own(m, v, empty, words, pools, space, head, v, 32 + j * 8, apart, not_header(j, 24, Refl()), not_header(j, 16, Refl()))),
        room(j)(inside),
    )


def pool_after(
    a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, words: Nat, i: Nat, low: Eq[i <= 16, True],
    small: Eq[words <= 16, True], away: Eq[home(v), 17], no_pool: Eq[a.live(pools), False], head: Word, space: Nat, items: List[Nat],
    top: Eq[m.heap(pools)(words * 16), word_cell(head)], some: Eq[1 <= space, True],
    shelf: Shelf[m, a.live, open, home, empty, words, head, items], line: Line[a, items], closed: Closed(a.edges, items),
    alive: Eq[a.live(v), True], aside: Eq[open(v), True], single: Single[a, v], nothing: Eq[named(a.edges, v), Nil()],
    flags: Eq[flagged(m.heap(v)(12)), True], room: Room(m, v, words), pool: Pool[a, m, open, home, empty, pools, i],
) -> Pool[a, kept(untyped(m, v, empty), v, words, pools, space, head), open, placed(home, v, words), empty, pools, i]:
    match look(i == words):
        case Inl(yes):
            match nat_eq_true(i, words, yes):
                case Refl():
                    return new_pool(
                        a, m, kept(untyped(m, v, empty), v, words, pools, space, head), open, home, empty, pools, v, words, small, away, no_pool,
                        kept_same(m, v, empty, words, pools, space, head), head, space, items, table_top(m, v, empty, words, pools, space, head),
                        table_space(m, v, empty, words, pools, space, head, turned(v, pools, by_value(a.live, v, pools, alive, no_pool))), some, shelf,
                        line, closed, alive, aside, single, nothing,
                        kept_type(m, v, empty, words, pools, space, head, by_value(a.live, v, pools, alive, no_pool)),
                        trans(cong(lambda c: flagged(c), kept_own(
                            m, v, empty, words, pools, space, head, v, 12, by_value(a.live, v, pools, alive, no_pool), Refl(), Refl()
                        )), flags),
                        kept_room(m, v, empty, words, pools, space, head, by_value(a.live, v, pools, alive, no_pool), room),
                        kept_link(m, v, empty, words, pools, space, head, by_value(a.live, v, pools, alive, no_pool)),
                    )
        case Inr(no):
            return other_pool(
                a, m, kept(untyped(m, v, empty), v, words, pools, space, head), open, home, empty, pools, v, words, i, low, away, no_pool,
                kept_same(m, v, empty, words, pools, space, head),
                table_word(
                    m, v, empty, words, pools, space, head, i * 16, turned(v, pools, by_value(a.live, v, pools, alive, no_pool)),
                    other_top(i, words, no), top_is_no_space(i, words),
                ),
                table_word(
                    m, v, empty, words, pools, space, head, i * 16 + 8, turned(v, pools, by_value(a.live, v, pools, alive, no_pool)),
                    space_is_no_top(i, words), other_space(i, words, no),
                ), pool,
            )


def into_pool(
    a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, words: Nat, hidden: List[Nat],
    small: Eq[words <= 16, True], away: Eq[home(v), 17], head: Word, space: Nat, items: List[Nat],
    top: Eq[m.heap(pools)(words * 16), word_cell(head)], some: Eq[1 <= space, True],
    shelf: Shelf[m, a.live, open, home, empty, words, head, items], line: Line[a, items], closed: Closed(a.edges, items),
    alive: Eq[a.live(v), True], aside: Eq[open(v), True], single: Single[a, v], nothing: Eq[named(a.edges, v), Nil()],
    flags: Eq[flagged(m.heap(v)(12)), True], room: Room(m, v, words), shown: Showing[a, m, open, home, empty, pools, hidden],
) -> Showing[a, kept(untyped(m, v, empty), v, words, pools, space, head), open, placed(home, v, words), empty, pools, hidden]:
    match shown:
        case Shown(good, bare, counts, forms, settled, no_object, no_pool, pooled):
            return Shown(
                good, bare, lambda b: lambda lives: lambda apart: trans(kept_own(
                    m, v, empty, words, pools, space, head, b, 0, by_value(a.live, b, pools, lives, no_pool), Refl(), Refl()
                ), counts(b)(lives)(apart)),
                lambda b: lambda lives: lambda closed_b: form_moves(
                    m, kept(untyped(m, v, empty), v, words, pools, space, head), a.live, a.live, a.edges, a.edges, pools, b,
                    kept_same(m, v, empty, words, pools, space, head)(b)(turned(v, b, by_value(open, v, b, aside, closed_b)))(
                        by_value(a.live, b, pools, lives, no_pool)
                    ),
                    lambda d: lambda static: lambda apart: kept_same(m, v, empty, words, pools, space, head)(d)(
                        turned(v, d, by_value(a.live, v, d, alive, static))
                    )(apart),
                    lambda d: lambda static: static, Refl(), forms(b)(lives)(closed_b),
                ), settled, no_object, no_pool, lambda i: lambda low: pool_after(
                    a, m, open, home, empty, pools, v, words, i, low, small, away, no_pool, head, space, items, top, some, shelf, line, closed, alive,
                    aside, single, nothing, flags, room, pooled(i)(low),
                ),
            )


# -- back to the runtime -----------------------------------------------------

def not_dead(dead: Bool, live: Bool, e: Eq[not dead and live, True]) -> Eq[dead, False]:
    match dead:
        case True:
            return impossible(e)
        case False:
            return Refl()


def was_live(dead: Bool, live: Bool, e: Eq[not dead and live, True]) -> Eq[live, True]:
    match dead:
        case True:
            return impossible(e)
        case False:
            return e


def still_dead(dead: Bool, live: Bool, e: Eq[live, False]) -> Eq[not dead and live, False]:
    match dead:
        case True:
            return Refl()
        case False:
            return e


def in_none(t: Nat, m: Member[t, Nil()]) -> Empty:
    return impossible(m)


def names_nothing(edges: List[Edge], v: Nat, nothing: Eq[named(edges, v), Nil()], t: Nat, m: Member[Ref(v, t), edges]) -> Empty:
    return in_none(t, member_of(t, named(edges, v), Nil(), nothing, is_named(edges, v, t, m)))


def stays_when_gone(
    m: Memory, k: Memory, a: Heap, open: Fn[Nat, Bool], home: Fn[Nat, Nat], v: Nat, i: Nat, small: Eq[i <= 16, True], away: Eq[home(v), 17],
    same: Pi[Nat, lambda b: Fn[Eq[b == v, False], SameBlock(m, k, b)]], p: Nat, place: Eq[home(p), i],
) -> Stays[m, k, a.live, discarded(a, v, False).live, open, open, home, home, p]:
    return StaysHere(
        same(p)(by_place(home, p, v, i, place, small, away)),
        cong(lambda dead: not dead and a.live(p), turned(p, v, by_place(home, p, v, i, place, small, away))), Refl(), Refl(),
    )


def pool_without(
    a: Heap, m: Memory, k: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, i: Nat, small: Eq[i <= 16, True],
    away: Eq[home(v), 17], nothing: Eq[named(a.edges, v), Nil()], table: Eq[pools == v, False],
    same: Pi[Nat, lambda b: Fn[Eq[b == v, False], SameBlock(m, k, b)]], first: Eq[k.heap(pools)(i * 16), m.heap(pools)(i * 16)],
    pool: Pool[a, m, open, home, empty, pools, i],
) -> Pool[discarded(a, v, False), k, open, home, empty, pools, i]:
    match pool:
        case OnePool(head, space, items, top, left, shelf, line, closed):
            return OnePool(head, space, items, trans(first, top), trans(same(pools)(table)(i * 16 + 8)(Refl()), left), shelf_moves(
                m, k, a.live, discarded(a, v, False).live, open, open, home, home, empty, i, head, items,
                lambda p: lambda alive: lambda _: lambda place: stays_when_gone(m, k, a, open, home, v, i, small, away, same, p, place), shelf,
            ), give_line(a, v, items, lambda t: lambda e: names_nothing(a.edges, v, nothing, t, e), lambda y: lambda t: turned(y, v, by_place(
                home, y, v, i, on_shelf(m, a.live, open, home, empty, i, head, items, shelf, y, t), small, away
            )), line), lambda p: lambda t: trans(named_left(a.edges, v, p, turned(p, v, by_place(
                home, p, v, i, on_shelf(m, a.live, open, home, empty, i, head, items, shelf, p, t), small, away
            ))), closed(p)(t)))


def survives(edges: List[Edge], v: Nat, s: Nat, t: Nat, m: Member[Ref(s, t), surviving(only(v), edges)]) -> Member[Ref(s, t), edges]:
    match surviving_member(only(v), edges, s, t, m):
        case Both(there, _):
            return there


def out_of_heap(
    a: Heap, m: Memory, k: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, hidden: List[Nat],
    away: Eq[home(v), 17], alive: Eq[a.live(v), True], nothing: Eq[named(a.edges, v), Nil()], good2: Sound[discarded(a, v, False)],
    same: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[b == v, False], Eq[k.heap(b)(o), m.heap(b)(o)]]]],
    shown: Showing[a, m, open, home, empty, pools, hidden],
) -> Showing[discarded(a, v, False), k, open, home, empty, pools, hidden]:
    match shown:
        case Shown(_, bare, counts, forms, settled, no_object, no_pool, pooled):
            return Shown(
                good2, bare, lambda b: lambda lives: lambda apart: trans(
                    same(b)(0)(turned(v, b, not_dead(v == b, a.live(b), lives))), trans(
                        counts(b)(was_live(v == b, a.live(b), lives))(apart), sym(cong(lambda n: Count(nonneg(n)), untouched(
                            v, b, a.counts(b), inside(only(v), a.edges, b), not_dead(v == b, a.live(b), lives), names_none(
                                a.edges, v, b, lambda t: lambda e: names_nothing(a.edges, v, nothing, t, e)
                            )
                        )))
                    )
                ),
                lambda b: lambda lives: lambda closed: form_moves(
                    m, k, a.live, discarded(a, v, False).live, a.edges, surviving(only(v), a.edges), pools, b,
                    lambda o: lambda _: same(b)(o)(turned(v, b, not_dead(v == b, a.live(b), lives))),
                    lambda d: lambda static: lambda _: lambda o: lambda _: same(d)(o)(turned(v, d, by_value(a.live, v, d, alive, static))),
                    lambda d: lambda static: still_dead(v == d, a.live(d), static),
                    sym(named_left(a.edges, v, b, not_dead(v == b, a.live(b), lives))), forms(b)(was_live(v == b, a.live(b), lives))(closed),
                ),
                lambda s: lambda t: lambda e: settled(s)(t)(survives(a.edges, v, s, t, e)), still_dead(v == empty, a.live(empty), no_object),
                still_dead(v == pools, a.live(pools), no_pool), lambda i: lambda low: pool_without(
                    a, m, k, open, home, empty, pools, v, i, low, away, nothing, turned(v, pools, by_value(a.live, v, pools, alive, no_pool)),
                    lambda b: lambda apart: lambda o: lambda _: same(b)(o)(apart),
                    same(pools)(i * 16)(turned(v, pools, by_value(a.live, v, pools, alive, no_pool))), pooled(i)(low),
                ),
            )


# -- the whole of it ---------------------------------------------------------

def Firsts(m: Memory, k: Memory, v: Nat, live: Fn[Nat, Bool]) -> Type:
    """The counts and links of the other objects stay."""
    return Pi[Nat, lambda b: Fn[Eq[live(b), True], Eq[b == v, False], Eq[k.heap(b)(0), m.heap(b)(0)]]]


class LetGo[
    a: Heap, m: Memory, open: Fn[Nat, Bool], empty: Nat, pools: Nat, v: Nat, hidden: List[Nat], rest: List[Nat], out: Out[Unit],
](Data):
    """``out`` is a normal end without ``v`` in the hands of the code."""


@dataclass(frozen=True)
class LetsGo[
    a: Heap, m: Memory, open: Fn[Nat, Bool], empty: Nat, pools: Nat, v: Nat, hidden: List[Nat], rest: List[Nat], out: Out[Unit],
](LetGo[a, m, open, empty, pools, v, hidden, rest, out]):
    keep: Bool
    after: Memory
    home: Fn[Nat, Nat]
    ended: Eq[out, Done(after, Tt())]
    shown: Showing[discarded(a, v, keep), after, open, home, empty, pools, hidden]
    line: Line[discarded(a, v, keep), rest]
    firsts: Firsts(m, after, v, a.live)


def sent_back(
    w: World, h: Host, a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, hidden: List[Nat], rest: List[Nat],
    count: Nat, away: Eq[home(v), 17], alive: Eq[a.live(v), True], nothing: Eq[named(a.edges, v), Nil()], counted: Eq[m.heap(v)(0), Count(nonneg(count))],
    flags: Eq[flagged(m.heap(v)(12)), True], line: Line[a, Cons(v, rest)], shown: Showing[a, m, open, home, empty, pools, hidden], out: Out[Unit],
    comes: Eq[out, gives_back(w, h, untyped(m, v, empty), v)],
) -> LetGo[a, m, open, empty, pools, v, hidden, rest, out]:
    match goes_back(w, h, untyped(m, v, empty), v, nonneg(count), counted, flags), shown:
        case (GivesBack(after, ended, others), Shown(good, bare, _, _, _, _, _, _)):
            match discards(a, v, False, rest, good, bare, lambda t: lambda e: names_nothing(a.edges, v, nothing, t, e), line):
                case Discards(_, good2, line2, _):
                    return LetsGo(
                        False, after, home, trans(comes, ended), out_of_heap(
                            a, m, after, open, home, empty, pools, v, hidden, away, alive, nothing, good2,
                            lambda b: lambda o: lambda apart: trans(others(b)(o)(apart), put_other(m, v, 0, 16, Link(At(empty, 0)), b, o, apart)), shown,
                        ), line2, lambda b: lambda _: lambda apart: trans(
                            others(b)(0)(apart), put_other(m, v, 0, 16, Link(At(empty, 0)), b, 0, apart)
                        ),
                    )


def line_single(a: Heap, v: Nat, rest: List[Nat], line: Line[a, Cons(v, rest)]) -> Single[a, v]:
    match line:
        case InLine(single, _, _):
            return single


def line_rest(a: Heap, v: Nat, rest: List[Nat], line: Line[a, Cons(v, rest)]) -> Line[a, rest]:
    match line:
        case InLine(_, _, more):
            return more


def zero_word(m: Memory, space: Nat) -> Eq[is_number(m, Number(nonneg(space)), 0), Done(m, space == 0)]:
    return Refl()


def looked(w: World, h: Host, m: Memory, v: Nat, words: Nat, pools: Nat, space: Nat, full: Bool, left: Eq[
    m.heap(pools)(words * 16 + 8), Count(nonneg(space))
], known: Eq[space == 0, full]) -> Eq[
    looks(w, h, m, v, words, pools), gives_back(w, h, m, v) if full else keeps(m, v, words, pools, Number(nonneg(space)))
]:
    return step(
        reads(m, m.heap(pools)(words * 16 + 8), Count(nonneg(space)), Number(nonneg(space)), left, Refl()),
        step(zero_word(m, space), cong(lambda c: gives_back(w, h, m, v) if c else keeps(m, v, words, pools, Number(nonneg(space))), known)),
    )


def has_space(space: Nat, e: Eq[space == 0, False]) -> Eq[1 <= space, True]:
    match space:
        case 0:
            return impossible(e)
        case _:
            return Refl()


def small_one(
    w: World, h: Host, a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, hidden: List[Nat], rest: List[Nat],
    words: Nat, count: Nat, elements: Nat, away: Eq[home(v), 17], alive: Eq[a.live(v), True], aside: Eq[open(v), True],
    nothing: Eq[named(a.edges, v), Nil()], counted: Eq[m.heap(v)(0), Count(nonneg(count))], flags: Eq[flagged(m.heap(v)(12)), True],
    size: Eq[m.heap(v)(24), Count(nonneg(elements))], room: Room(m, v, words), small: Eq[words <= 16, True], no_pool: Eq[a.live(pools), False],
    line: Line[a, Cons(v, rest)], shown: Showing[a, m, open, home, empty, pools, hidden], pool: Pool[a, m, open, home, empty, pools, words],
    out: Out[Unit], comes: Eq[out, looks(w, h, untyped(m, v, empty), v, words, pools)],
) -> LetGo[a, m, open, empty, pools, v, hidden, rest, out]:
    match pool:
        case OnePool(head, space, items, top, left, shelf, others, closed):
            match look(space == 0):
                case Inl(full):
                    return sent_back(
                        w, h, a, m, open, home, empty, pools, v, hidden, rest, count, away, alive, nothing, counted, flags, line, shown, out,
                        trans(comes, looked(w, h, untyped(m, v, empty), v, words, pools, space, True, trans(put_other(
                            m, v, 0, 16, Link(At(empty, 0)), pools, words * 16 + 8, turned(v, pools, by_value(a.live, v, pools, alive, no_pool))
                        ), left), full)),
                    )
                case Inr(some):
                    return LetsGo(
                        True, kept(untyped(m, v, empty), v, words, pools, space, head), placed(home, v, words), trans(comes, trans(
                            looked(w, h, untyped(m, v, empty), v, words, pools, space, False, trans(put_other(
                                m, v, 0, 16, Link(At(empty, 0)), pools, words * 16 + 8, turned(v, pools, by_value(a.live, v, pools, alive, no_pool))
                            ), left), some),
                            keeps_it(
                                untyped(m, v, empty), v, words, pools, space, head, elements, by_value(a.live, v, pools, alive, no_pool), trans(put_other(
                                    m, v, 0, 16, Link(At(empty, 0)), pools, words * 16 + 8, turned(v, pools, by_value(a.live, v, pools, alive, no_pool))
                                ), left), trans(put_other(
                                    m, v, 0, 16, Link(At(empty, 0)), pools, words * 16, turned(v, pools, by_value(a.live, v, pools, alive, no_pool))
                                ), top), size,
                            ),
                        )), into_pool(
                            a, m, open, home, empty, pools, v, words, hidden, small, away, head, space, items, top, has_space(space, some), shelf, others,
                            closed, alive, aside, line_single(a, v, rest, line), nothing, flags, room, shown,
                        ), line_rest(a, v, rest, line), lambda b: lambda lives: lambda _: kept_own(
                            m, v, empty, words, pools, space, head, b, 0, by_value(a.live, b, pools, lives, no_pool), Refl(), Refl()
                        ),
                    )


def lets_go_of(
    w: World, h: Host, a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, hidden: List[Nat], rest: List[Nat],
    words: Nat, stride: Nat, body: Bodied[m, v, pools, words, stride], room: Room(m, v, words), away: Eq[home(v), 17], alive: Eq[a.live(v), True],
    aside: Eq[open(v), True], nothing: Eq[named(a.edges, v), Nil()], line: Line[a, Cons(v, rest)],
    shown: Showing[a, m, open, home, empty, pools, hidden],
) -> LetGo[a, m, open, empty, pools, v, hidden, rest, discard(w, h, m, empty, pools, Address(At(v, 0)))]:
    """What the code does with a dead object is ``discarded``, and it decides itself whether it keeps the object."""
    match look(is_small(words, stride)), body, shown:
        case (Inl(yes), Body(_, elements, count, _, _, _, size, counted, flags), Shown(_, _, _, _, _, _, no_pool, pooled)):
            return small_one(
                w, h, a, m, open, home, empty, pools, v, hidden, rest, words, count, elements, away, alive, aside, nothing, counted, flags, size, room,
                pool_numbers(words, band_left(32 + words * 8 <= 160, stride == 0, yes)), no_pool, line, shown,
                pooled(words)(pool_numbers(words, band_left(32 + words * 8 <= 160, stride == 0, yes))), discard(w, h, m, empty, pools, Address(At(v, 0))),
                trans(starts(w, h, m, empty, pools, v, words, stride, body), cong(lambda c: looks(w, h, untyped(m, v, empty), v, words, pools) if c else (
                    gives_back(w, h, untyped(m, v, empty), v)
                ), yes)),
            )
        case (Inr(no), Body(_, _, count, _, _, _, _, counted, flags), _):
            return sent_back(
                w, h, a, m, open, home, empty, pools, v, hidden, rest, count, away, alive, nothing, counted, flags, line, shown,
                discard(w, h, m, empty, pools, Address(At(v, 0))), trans(starts(w, h, m, empty, pools, v, words, stride, body), cong(
                    lambda c: looks(w, h, untyped(m, v, empty), v, words, pools) if c else gives_back(w, h, untyped(m, v, empty), v), no
                )),
            )
