"""The code that ends objects does what the model says, for memory that shows any heap.

``Ends`` of ``collector_counted_heap`` is what the emitted ``end`` ought to do,
and ``ends_run`` there turns it into allowed moves. ``it_ends`` says that the code
translated in ``collector_counted_code`` comes to an end, has done just that, and
leaves memory that shows the heap after it.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.collection import Edge, First, Later, Member, Ref, clash, look
from pcc.proof.collector_counted_heap import (
    Bare, Empties, InLine, Kid, Kids, Line, Nobody, NoMore, Single, all_dropped, all_waiting, drop, drop_edges, drop_run, dropped, empties, kids_of,
    line_stays, not_named, queue, turned, waits,
)
from pcc.proof.collector_counted_kept import by_value
from pcc.proof.collector_counted_letting import on_shelf, placed
from pcc.proof.collector_counted_memory import Word
from pcc.proof.collector_counted_shown import (
    Closed, Formed, Keeps, OnePool, Pool, SameBlock, Shelf, Showing, Shown, Stays, StaysHere, all_dropped_named, form_moves, named, shelf_moves,
)
from pcc.proof.collector_counted_slot_loop import Counts, Quiet, drop_lives
from pcc.proof.collector_refinement import differ, otherwise
from pcc.proof.heap_safety import (
    Good, Heap, Sound, and_false_left, and_false_right, remove, run_good, with_one,
)
from pcc.proof.memory import Memory
from pcc.proof.prelude import Cons, Empty, Eq, Inl, Inr, List, Nil, Refl, absurd, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible


# -- the heap after the slots of one object ----------------------------------

def all_lives(a: Heap, v: Nat, items: List[Nat], b: Nat) -> Eq[all_dropped(a, v, items).live(b), a.live(b)]:
    match items:
        case Nil():
            return Refl()
        case Cons(c, rest):
            return trans(all_lives(dropped(a, v, c), v, rest, b), drop_lives(a.counts(c) == 1, a, v, c, a.live, lambda b: Refl())(b))


def same_edges(a: List[Edge], b: List[Edge], e: Eq[a, b], s: Nat, t: Nat, m: Member[Ref(s, t), a]) -> Member[Ref(s, t), b]:
    match e:
        case Refl():
            return m


def in_no_edge(s: Nat, t: Nat, m: Member[Ref(s, t), Nil()]) -> Member[Ref(s, t), Nil()]:
    return m


def in_cut(hit: Bool, x: Nat, y: Nat, rest: List[Edge], v: Nat, c: Nat, s: Nat, t: Nat, m: Member[
    Ref(s, t), rest if hit else Cons(Ref(x, y), remove(rest, v, c))
], more: Fn[Member[Ref(s, t), remove(rest, v, c)], Member[Ref(s, t), rest]]) -> Member[Ref(s, t), Cons(Ref(x, y), rest)]:
    match hit, m:
        case (True, _):
            return Later(m)
        case (False, First()):
            return First()
        case (False, Later(below)):
            return Later(more(below))


def in_remove(edges: List[Edge], v: Nat, c: Nat, s: Nat, t: Nat, m: Member[Ref(s, t), remove(edges, v, c)]) -> Member[Ref(s, t), edges]:
    match edges:
        case Nil():
            return in_no_edge(s, t, m)
        case Cons(Ref(x, y), rest):
            return in_cut(x == v and y == c, x, y, rest, v, c, s, t, m, lambda below: in_remove(rest, v, c, s, t, below))


def in_dropped(a: Heap, v: Nat, c: Nat, s: Nat, t: Nat, m: Member[Ref(s, t), dropped(a, v, c).edges]) -> Member[Ref(s, t), a.edges]:
    return in_remove(a.edges, v, c, s, t, same_edges(
        dropped(a, v, c).edges, remove(a.edges, v, c), sym(drop_edges(a.counts(c) == 1, a, v, c)), s, t, m
    ))


def in_all_dropped(a: Heap, v: Nat, items: List[Nat], s: Nat, t: Nat, m: Member[Ref(s, t), all_dropped(a, v, items).edges]) -> Member[Ref(s, t), a.edges]:
    match items:
        case Nil():
            return m
        case Cons(c, rest):
            return in_dropped(a, v, c, s, t, in_all_dropped(dropped(a, v, c), v, rest, s, t, m))


def line_through(a: Heap, v: Nat, items: List[Nat], others: List[Nat], good: Sound[a], slots: Kids[a.edges, v, items], line: Line[a, others]) -> Line[
    all_dropped(a, v, items), others
]:
    """No slot names what waits or is kept, so each of those has its one owner still."""
    match items, slots:
        case (Nil(), _):
            return line
        case (Cons(c, rest), Kid(edge, more)):
            return line_through(
                dropped(a, v, c), v, rest, others, run_good(a, dropped(a, v, c), drop_run(a.counts(c) == 1, a, v, c, good, edge), good),
                kids_of(remove(a.edges, v, c), dropped(a, v, c).edges, v, rest, drop_edges(a.counts(c) == 1, a, v, c), more),
                line_stays(a.counts(c) == 1, a, v, c, others, good, edge, line),
            )


def Filled(open: Fn[Nat, Bool], items: List[Nat]) -> Type:
    """None of the objects is one whose slots may not be read."""
    return Pi[Nat, lambda y: Fn[Member[y, items], Eq[open(y), False]]]


def filled_queue(open: Fn[Nat, Bool], last: Bool, c: Nat, waiting: List[Nat], filled: Filled(open, waiting), new: Eq[open(c), False], y: Nat, m: Member[
    y, queue(last, c, waiting)
]) -> Eq[open(y), False]:
    match last, m:
        case (False, _):
            return filled(y)(m)
        case (True, First()):
            return new
        case (True, Later(below)):
            return filled(y)(below)


def filled_all(
    open: Fn[Nat, Bool], a: Heap, v: Nat, items: List[Nat], waiting: List[Nat], slots: Kids[a.edges, v, items], filled: Filled(open, waiting),
    settled: Pi[Nat, lambda t: Fn[Member[Ref(v, t), a.edges], Eq[open(t), False]]],
) -> Filled(open, all_waiting(a, v, items, waiting)):
    match items, slots:
        case (Nil(), _):
            return filled
        case (Cons(c, rest), Kid(edge, more)):
            return filled_all(
                open, dropped(a, v, c), v, rest, waits(a, c, waiting),
                kids_of(remove(a.edges, v, c), dropped(a, v, c).edges, v, rest, drop_edges(a.counts(c) == 1, a, v, c), more),
                lambda y: lambda m: filled_queue(open, a.counts(c) == 1, c, waiting, filled, settled(c)(edge), y, m),
                lambda t: lambda m: settled(t)(in_dropped(a, v, c, v, t, m)),
            )


# -- memory after the slots of one object ------------------------------------

def quiet_block(live: Fn[Nat, Bool], m: Memory, k: Memory, quiet: Quiet(live, m, k), b: Nat) -> SameBlock(m, k, b):
    return lambda o: lambda no: quiet(b)(o)(and_false_left(o == 0, live(b), no))


def aside_kept(open: Fn[Nat, Bool], v: Nat, p: Nat, e: Eq[open(p), True], filled: Eq[open(v), False]) -> Eq[with_one(open, v)(p), open(p)]:
    return cong(lambda hit: hit or open(p), turned(p, v, by_value(open, p, v, e, filled)))


def stays_quiet(
    a: Heap, m: Memory, k: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], v: Nat, items: List[Nat], quiet: Quiet(a.live, m, k),
    filled: Eq[open(v), False], p: Nat, aside: Eq[open(p), True],
) -> Stays[m, k, a.live, all_dropped(a, v, items).live, open, with_one(open, v), home, placed(home, v, 17), p]:
    return StaysHere(
        quiet_block(a.live, m, k, quiet, p), all_lives(a, v, items, p), aside_kept(open, v, p, aside, filled),
        otherwise(turned(p, v, by_value(open, p, v, aside, filled)), Refl()),
    )


def on_open_shelf(
    m: Memory, live: Fn[Nat, Bool], open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, k: Nat, head: Word, items: List[Nat],
    shelf: Shelf[m, live, open, home, empty, k, head, items], p: Nat, t: Member[p, items],
) -> Eq[open(p), True]:
    match items, shelf, t:
        case (Cons(_, _), Keeps(_, aside, _, _, _, _, _, _, _), First()):
            return aside
        case (Cons(_, rest), Keeps(_, _, _, _, _, _, next, _, more), Later(below)):
            return on_open_shelf(m, live, open, home, empty, k, next, rest, more, p, below)


def pool_quiet(
    a: Heap, m: Memory, k: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, items: List[Nat], i: Nat,
    quiet: Quiet(a.live, m, k), filled: Eq[open(v), False], no_pool: Eq[a.live(pools), False], good: Sound[a], slots: Kids[a.edges, v, items],
    pool: Pool[a, m, open, home, empty, pools, i],
) -> Pool[all_dropped(a, v, items), k, with_one(open, v), placed(home, v, 17), empty, pools, i]:
    match pool:
        case OnePool(head, space, kept, top, left, shelf, line, closed):
            return OnePool(
                head, space, kept, trans(quiet(pools)(i * 16)(and_false_right(i * 16 == 0, a.live(pools), no_pool)), top),
                trans(quiet(pools)(i * 16 + 8)(and_false_right(i * 16 + 8 == 0, a.live(pools), no_pool)), left), shelf_moves(
                    m, k, a.live, all_dropped(a, v, items).live, open, with_one(open, v), home, placed(home, v, 17), empty, i, head, kept,
                    lambda p: lambda _: lambda _: lambda aside: lambda _: stays_quiet(a, m, k, open, home, v, items, quiet, filled, p, aside), shelf,
                ), line_through(a, v, items, kept, good, slots, line), lambda p: lambda t: trans(all_dropped_named(a, v, items, p, turned(p, v, by_value(
                    open, p, v, on_open_shelf(m, a.live, open, home, empty, i, head, kept, shelf, p, t), filled
                ))), closed(p)(t)),
            )


def not_aside(hit: Bool, open: Bool, e: Eq[hit or open, False]) -> Eq[hit, False]:
    match hit:
        case True:
            return impossible(e)
        case False:
            return Refl()


def filled_still(hit: Bool, open: Bool, e: Eq[hit or open, False]) -> Eq[open, False]:
    match hit:
        case True:
            return impossible(e)
        case False:
            return e


def neither_one(hit: Bool, open: Bool, a: Eq[hit, False], b: Eq[open, False]) -> Eq[hit or open, False]:
    match a:
        case Refl():
            return b


def not_target(a: Heap, s: Nat, t: Nat, v: Nat, good: Sound[a], single: Single[a, v], edge: Member[Ref(s, t), a.edges]) -> Eq[v == t, False]:
    match look(v == t):
        case Inr(no):
            return no
        case Inl(yes):
            match nat_eq_true(v, t, yes):
                case Refl():
                    return absurd(not_named(a, s, v, good, edge, single))


def slots_shown(
    a: Heap, m: Memory, k: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, items: List[Nat], waiting: List[Nat],
    then: List[Nat], quiet: Quiet(a.live, m, k), counts: Counts(all_dropped(a, v, items), k, then), filled: Eq[open(v), False],
    slots: Kids[a.edges, v, items], good2: Sound[all_dropped(a, v, items)], bare2: Bare(all_dropped(a, v, items)),
    single: Single[all_dropped(a, v, items), v], shown: Showing[a, m, open, home, empty, pools, waiting],
) -> Showing[all_dropped(a, v, items), k, with_one(open, v), placed(home, v, 17), empty, pools, then]:
    """The object that ends is in the hands of the code, in no pool, and its slots are read no more."""
    match shown:
        case Shown(good, _, _, forms, settled, no_object, no_pool, pooled):
            return Shown(
                good2, bare2, counts, lambda b: lambda lives: lambda closed: form_moves(
                    m, k, a.live, all_dropped(a, v, items).live, a.edges, all_dropped(a, v, items).edges, pools, b, quiet_block(a.live, m, k, quiet, b),
                    lambda d: lambda _: lambda _: quiet_block(a.live, m, k, quiet, d),
                    lambda d: lambda static: trans(all_lives(a, v, items, d), static),
                    sym(all_dropped_named(a, v, items, b, not_aside(v == b, open(b), closed))),
                    forms(b)(trans(sym(all_lives(a, v, items, b)), lives))(filled_still(v == b, open(b), closed)),
                ), lambda s: lambda t: lambda edge: neither_one(
                    v == t, open(t), not_target(all_dropped(a, v, items), s, t, v, good2, single, edge), settled(s)(t)(in_all_dropped(a, v, items, s, t, edge))
                ), trans(all_lives(a, v, items, empty), no_object), trans(all_lives(a, v, items, pools), no_pool),
                lambda i: lambda low: pool_quiet(a, m, k, open, home, empty, pools, v, items, i, quiet, filled, no_pool, good, slots, pooled(i)(low)),
            )


# -- the next object ---------------------------------------------------------

def same_heap_pool(
    a: Heap, m: Memory, k: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, i: Nat, quiet: Quiet(a.live, m, k),
    no_pool: Eq[a.live(pools), False], pool: Pool[a, m, open, home, empty, pools, i],
) -> Pool[a, k, open, home, empty, pools, i]:
    match pool:
        case OnePool(head, space, kept, top, left, shelf, line, closed):
            return OnePool(
                head, space, kept, trans(quiet(pools)(i * 16)(and_false_right(i * 16 == 0, a.live(pools), no_pool)), top),
                trans(quiet(pools)(i * 16 + 8)(and_false_right(i * 16 + 8 == 0, a.live(pools), no_pool)), left), shelf_moves(
                    m, k, a.live, a.live, open, open, home, home, empty, i, head, kept,
                    lambda p: lambda _: lambda _: lambda _: lambda _: StaysHere(quiet_block(a.live, m, k, quiet, p), Refl(), Refl(), Refl()), shelf,
                ), line, closed,
            )


def same_heap(
    a: Heap, m: Memory, k: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, hidden: List[Nat], then: List[Nat],
    quiet: Quiet(a.live, m, k), counts: Counts(a, k, then), shown: Showing[a, m, open, home, empty, pools, hidden],
) -> Showing[a, k, open, home, empty, pools, then]:
    """Writes to the first words of objects change only what the counts say."""
    match shown:
        case Shown(good, bare, _, forms, settled, no_object, no_pool, pooled):
            return Shown(
                good, bare, counts, lambda b: lambda lives: lambda closed: form_moves(
                    m, k, a.live, a.live, a.edges, a.edges, pools, b, quiet_block(a.live, m, k, quiet, b),
                    lambda d: lambda _: lambda _: quiet_block(a.live, m, k, quiet, d), lambda d: lambda static: static, Refl(), forms(b)(lives)(closed),
                ), settled, no_object, no_pool, lambda i: lambda low: same_heap_pool(
                    a, m, k, open, home, empty, pools, i, quiet, no_pool, pooled(i)(low)
                ),
            )
