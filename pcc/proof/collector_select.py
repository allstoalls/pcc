"""The loops of ``_collect`` that write the unmarked objects into an array.

For the whole heap they walk the list of nodes, and for a subset its records.
Both leave the same array: the node of each object that passes the test, in
order, and nothing else is written.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl, suc_add
from pcc.proof.collector_batch import inside_array, length, next_size, past_array
from pcc.proof.collector_disposal_source import collect_select_loop1, collect_select_loop2
from pcc.proof.collector_lists import Pairs, Unwritten, and_right_false, finds_record, negated, positive, rest_pairs
from pcc.proof.collector_passes import gone_there
from pcc.proof.collector_progress import size
from pcc.proof.collector_refinement import (
    Indexed, Layout, branch, differ, look, missed, otherwise, reads_count, reads_flags, reads_ptr, true_is_false,
    scratch_word, step,
)
from pcc.proof.collector_worklist import beside
from pcc.proof.memory import (
    At, Bits, Cell, Count, Done, Flags, Gone, Link, Memory, Null, Out, Ptr, Raw, State, World, bind, flags_and, flags_zero, is_gone, item, load_i64, load_ptr, put, same_kind, store,
)
from pcc.proof.prelude import Cons, Empty, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Refl, Tt, Unit, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, impossible, linear, nonneg, suc


def picked(test: Fn[Flags, Bool], g: Fn[Nat, Flags], total: Fn[Nat, Nat], items: List[Maybe[Nat]]) -> List[Nat]:
    """The objects that pass the test and have a count."""
    match items:
        case Nil():
            return Nil()
        case Cons(Nothing(), rest):
            return picked(test, g, total, rest)
        case Cons(Just(u), rest):
            return Cons(u, picked(test, g, total, rest)) if test(g(u)) and 0 < total(u) else picked(test, g, total, rest)


class Row[k: Layout, m: Memory, array: Nat, base: Nat, i: Nat, us: List[Nat]](Data):
    """The array holds the nodes of ``us`` from index ``i`` on."""


@dataclass(frozen=True)
class RowEnd[k: Layout, m: Memory, array: Nat, base: Nat, i: Nat](Row[k, m, array, base, i, Nil()]):
    pass


@dataclass(frozen=True)
class RowNode[k: Layout, m: Memory, array: Nat, base: Nat, i: Nat, u: Nat, us: List[Nat]](
    Row[k, m, array, base, i, Cons(u, us)]
):
    word: Eq[m.heap(array)(base + i * 8), Link(At(k.node(u), 0))]
    more: Row[k, m, array, base, suc(i), us]


# -- the memory while the array is written -----------------------------------

class Opened[k: Layout, early: Memory, g: Fn[Nat, Flags], m: Memory](Data):
    """What ``early`` held is still there, except for the nodes' scratch words."""


@dataclass(frozen=True)
class Open[k: Layout, early: Memory, g: Fn[Nat, Flags], m: Memory](Opened[k, early, g, m]):
    now: Unwritten(k, early, m)
    states: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Eq[m.heap(k.node(v))(16), State(g(v))]]]
    names: Pi[Nat, lambda x: Eq[m.globals(x), k.words(x)]]


def Fresh(early: Memory, array: Nat) -> Type:
    """The array was allocated after ``early``."""
    return Pi[Nat, lambda o: Eq[early.heap(array)(o), Gone()]]


def same_gone(early: Memory, array: Nat, b: Nat, o: Nat, c: Cell, fresh: Fresh(early, array), word: Eq[
    early.heap(b)(o), c
], same: Eq[b, array]) -> Eq[c, Gone()]:
    match same:
        case Refl():
            return trans(sym(word), fresh(o))


def put_open(
    w: World, k: Layout, early: Memory, g: Fn[Nat, Flags], m: Memory, array: Nat, at: Nat, new: Cell, index: Indexed[w, k],
    fresh: Fresh(early, array), nonnode: Eq[k.is_node(array), False], open_: Opened[k, early, g, m],
) -> Opened[k, early, g, put(m, At(array, at), 0, new)]:
    match open_:
        case Open(now, states, names):
            return Open(
                lambda b: lambda o: lambda c: lambda apart: lambda some: lambda word: missed(
                    o == at, b == array, new, m.heap(b)(o), c,
                    differ(b, array, lambda e: gone_there(c, some, same_gone(early, array, b, o, c, fresh, word, e))),
                    now(b)(o)(c)(apart)(some)(word),
                ),
                lambda v: lambda t: missed(
                    16 == at, k.node(v) == array, new, m.heap(k.node(v))(16), State(g(v)),
                    differ(k.node(v),array,lambda e:true_is_false(k.is_node(array),trans(cong(lambda b:k.is_node(b),sym(e)),index.marked(v)(t)),nonnode)), states(v)(t),
                ),
                names,
            )


class Picked[k: Layout, m: Memory, array: Nat, base: Nat, c: Nat, us: List[Nat], out: Out[Int]](Data):
    """``out`` is a normal end with the array's new length. Only the array was written, from index ``c`` on."""


@dataclass(frozen=True)
class Pick[k: Layout, m: Memory, array: Nat, base: Nat, c: Nat, us: List[Nat], out: Out[Int]](
    Picked[k, m, array, base, c, us, out]
):
    after: Memory
    ended: Eq[out, Done(after, nonneg(c + size(us)))]
    row: Row[k, after, array, base, c, us]
    low: Pi[Nat, lambda j: Fn[Eq[j < c, True], Eq[after.heap(array)(base + j * 8), m.heap(array)(base + j * 8)]]]
    elsewhere: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[b == array, False], Eq[after.heap(b)(o), m.heap(b)(o)]]]]
    names: Pi[Nat, lambda x: Eq[after.globals(x), m.globals(x)]]
    next: Eq[after.next, m.next]


def Room(m: Memory, array: Nat, base: Nat, c: Nat, cap: Nat) -> Type:
    """The array has unwritten words from index ``c`` up to ``cap``."""
    return Pi[Nat, lambda j: Fn[Eq[c <= j, True], Eq[j < cap, True], Eq[m.heap(array)(base + j * 8), Raw()]]]


def not_that(base: Nat, c: Nat, j: Nat, other: Eq[suc(c) <= j, True], e: Eq[base + j * 8, base + c * 8]) -> Empty:
    return linear(other, e)


def nor_that(base: Nat, c: Nat, j: Nat, other: Eq[j < c, True], e: Eq[base + j * 8, base + c * 8]) -> Empty:
    return linear(other, e)


def later_index(c: Nat, j: Nat, e: Eq[suc(c) <= j, True]) -> Eq[c <= j, True]:
    return linear(e)


def sooner_index(c: Nat, j: Nat, e: Eq[j < c, True]) -> Eq[j < suc(c), True]:
    return linear(e)


def itself(c: Nat) -> Eq[c <= c, True]:
    return linear()


def this_index(c: Nat) -> Eq[c < suc(c), True]:
    return linear()


def room_left(
    m: Memory, array: Nat, base: Nat, c: Nat, cap: Nat, new: Cell, room: Room(m, array, base, c, cap),
) -> Room(put(m, At(array, base + c * 8), 0, new), array, base, suc(c), cap):
    return lambda j: lambda above: lambda below: beside(
        base + j * 8 == base + c * 8, array == array, new, m.heap(array)(base + j * 8), Raw(),
        differ(base + j * 8, base + c * 8, lambda e: not_that(base, c, j, above, e)), room(j)(later_index(c, j, above))(below),
    )


def stores_raw(m: Memory, b: Nat, o: Nat, q: Ptr, e: Eq[m.heap(b)(o), Raw()]) -> Eq[
    store(m, At(b, o), 0, Link(q)), Done(put(m, At(b, o), 0, Link(q)), Tt())
]:
    return branch(cong(lambda c: same_kind(c, Link(q)), e), Refl())


def one_more(c: Nat, n: Nat) -> Eq[nonneg(suc(c) + n), nonneg(c + suc(n))]:
    return cong(lambda x: nonneg(x), suc_add(c, n))


def pick_first(
    k: Layout, m: Memory, array: Nat, base: Nat, c: Nat, u: Nat, us: List[Nat], out: Out[Int], rest: Out[Int],
    runs: Eq[out, rest],
    more: Picked[k, put(m, At(array, base + c * 8), 0, Link(At(k.node(u), 0))), array, base, suc(c), us, rest],
) -> Picked[k, m, array, base, c, Cons(u, us), out]:
    match more:
        case Pick(after, ended, row, low, elsewhere, names, next):
            return Pick(
                after, trans(runs, trans(ended, cong(lambda n: Done(after, n), one_more(c, size(us))))),
                RowNode(trans(low(c)(this_index(c)), branch(
                    nat_eq_refl(base + c * 8), branch(nat_eq_refl(array), Refl())
                )), row),
                lambda j: lambda e: trans(low(j)(sooner_index(c, j, e)), beside(
                    base + j * 8 == base + c * 8, array == array, Link(At(k.node(u), 0)), m.heap(array)(base + j * 8),
                    m.heap(array)(base + j * 8), differ(base + j * 8, base + c * 8, lambda q: nor_that(base, c, j, e, q)), Refl(),
                )),
                lambda b: lambda o: lambda e: trans(elsewhere(b)(o)(e), missed(
                    o == base + c * 8, b == array, Link(At(k.node(u), 0)), m.heap(b)(o), m.heap(b)(o), e, Refl(),
                )),
                names, next,
            )


def pick_same(
    k: Layout, m: Memory, array: Nat, base: Nat, c: Nat, us: List[Nat], vs: List[Nat], out: Out[Int], rest: Out[Int],
    runs: Eq[out, rest], same: Eq[vs, us], more: Picked[k, m, array, base, c, us, rest],
) -> Picked[k, m, array, base, c, vs, out]:
    match same, runs:
        case (Refl(), Refl()):
            return more


def picks_nothing(k: Layout, m: Memory, array: Nat, base: Nat, c: Nat, out: Out[Int], runs: Eq[out, Done(m, nonneg(c))]) -> Picked[
    k, m, array, base, c, Nil(), out
]:
    return Pick(
        m, runs, RowEnd(), lambda j: lambda e: Refl(), lambda b: lambda o: lambda e: Refl(), lambda x: Refl(), Refl()
    )


def fits_now(c: Nat, n: Nat, cap: Nat, e: Eq[c + suc(n) <= cap, True]) -> Eq[c < cap, True]:
    return linear(e)


def fits_next(c: Nat, n: Nat, cap: Nat, e: Eq[c + suc(n) <= cap, True]) -> Eq[suc(c) + n <= cap, True]:
    return linear(e)


def fits_skip(c: Nat, n: Nat, cap: Nat, e: Eq[c + suc(n) <= cap, True]) -> Eq[c + n <= cap, True]:
    return linear(e)


# -- the list of all nodes ---------------------------------------------------

class Walk[k: Layout, m: Memory, total: Fn[Nat, Nat], p: Ptr, items: List[Maybe[Nat]]](Data):
    """The nodes from ``p`` on, with their objects' counts."""


@dataclass(frozen=True)
class WalkEnd[k: Layout, m: Memory, total: Fn[Nat, Nat]](Walk[k, m, total, Null(), Nil()]):
    pass


@dataclass(frozen=True)
class WalkNode[k: Layout, m: Memory, total: Fn[Nat, Nat], u: Nat, rest: List[Maybe[Nat]]](
    Walk[k, m, total, At(k.node(u), 0), Cons(Just(u), rest)]
):
    known: Eq[k.tracked(u), True]
    owner: Eq[m.heap(k.node(u))(0), Link(At(u, 0))]
    plain: Eq[k.is_node(u), False]
    counted: Eq[m.heap(u)(0), Count(nonneg(total(u)))]
    next: Ptr
    link: Eq[m.heap(k.node(u))(32), Link(next)]
    more: Walk[k, m, total, next, rest]


def and_yes(a: Bool, b: Bool, p: Eq[a, True], q: Eq[b, True]) -> Eq[a and b, True]:
    match p:
        case Refl():
            return q


def and_no(a: Bool, b: Bool, q: Eq[a, False]) -> Eq[a and b, False]:
    match q:
        case Refl():
            return Refl()


def next_word(
    w: World, k: Layout, early: Memory, g: Fn[Nat, Flags], m: Memory, array: Nat, at: Nat, new: Cell, n: Nat, next: Ptr,
    index: Indexed[w, k], fresh: Fresh(early, array), nonnode: Eq[k.is_node(array), False], open_: Opened[k, early, g, m],
    link: Eq[early.heap(n)(32), Link(next)],
) -> Eq[load_ptr(put(m, At(array, at), 0, new), At(n, 0), 32), Done(put(m, At(array, at), 0, new), next)]:
    """The array is written before the walk goes on, and the node still names the next one."""
    match put_open(w, k, early, g, m, array, at, new, index, fresh, nonnode, open_):
        case Open(now, _, _):
            return reads_ptr(put(m, At(array, at), 0, new), At(n, 0), 32, next, now(n)(32)(Link(next))(
                and_right_false(k.is_node(n), scratch_word(32), Refl())
            )(Refl())(link))


def picks_line(
    w: World, k: Layout, early: Memory, g: Fn[Nat, Flags], total: Fn[Nat, Nat], m: Memory, array: Nat, base: Nat, c: Nat, cap: Nat,
    p: Ptr, items: List[Maybe[Nat]], spare: Nat, index: Indexed[w, k], walk: Walk[k, early, total, p, items],
    fresh: Fresh(early, array), nonnode: Eq[k.is_node(array), False], open_: Opened[k, early, g, m],
    room: Room(m, array, base, c, cap), fits: Eq[c + length(items) <= cap, True],
) -> Picked[
    k, m, array, base, c, picked(lambda f: flags_zero(f), g, total, items),
    collect_select_loop2(spare + suc(length(items)), w, m, At(array, base), nonneg(c), p),
]:
    match items, walk, open_:
        case (Nil(), WalkEnd(), _):
            return picks_nothing(k, m, array, base, c, Done(m, nonneg(c)), Refl())
        case (Cons(Just(u), rest), WalkNode(known, owner, plain, counted, next, link, more), Open(now, states, names)):
            match look(flags_zero(g(u))), look(0 < total(u)):
                case (Inr(no), _):
                    return pick_same(
                        k, m, array, base, c, picked(lambda f: flags_zero(f), g, total, rest),
                        picked(lambda f: flags_zero(f), g, total, Cons(Just(u), rest)),
                        collect_select_loop2(spare + suc(length(Cons(Just(u), rest))), w, m, At(array, base), nonneg(c), At(k.node(u), 0)),
                        collect_select_loop2(spare + suc(length(rest)), w, m, At(array, base), nonneg(c), next),
                        step(reads_flags(m, At(k.node(u), 0), 16, g(u), states(u)(known)), step(
                            otherwise(no, Refl()),
                            step(reads_ptr(m, At(k.node(u), 0), 32, next, now(k.node(u))(32)(Link(next))(
                                and_right_false(k.is_node(k.node(u)), scratch_word(32), Refl())
                            )(Refl())(link)), Refl()),
                        )),
                        otherwise(and_no(flags_zero(g(u)), 0 < total(u), no), Refl()),
                        picks_line(
                            w, k, early, g, total, m, array, base, c, cap, next, rest, spare, index, more, fresh, nonnode, open_, room,
                            fits_skip(c, length(rest), cap, fits),
                        ),
                    )
                case (Inl(yes), Inr(no)):
                    return pick_same(
                        k, m, array, base, c, picked(lambda f: flags_zero(f), g, total, rest),
                        picked(lambda f: flags_zero(f), g, total, Cons(Just(u), rest)),
                        collect_select_loop2(spare + suc(length(Cons(Just(u), rest))), w, m, At(array, base), nonneg(c), At(k.node(u), 0)),
                        collect_select_loop2(spare + suc(length(rest)), w, m, At(array, base), nonneg(c), next),
                        step(reads_flags(m, At(k.node(u), 0), 16, g(u), states(u)(known)), step(
                            branch(yes, step(reads_ptr(m, At(k.node(u), 0), 0, At(u, 0), now(k.node(u))(0)(Link(At(u, 0)))(
                                and_right_false(k.is_node(k.node(u)), scratch_word(0), Refl())
                            )(Refl())(owner)), step(reads_count(m, At(u, 0), 0, nonneg(total(u)), now(u)(0)(Count(nonneg(total(u))))(
                                and_right_false(k.is_node(u), scratch_word(0), Refl())
                            )(Refl())(counted)), step(otherwise(no, Refl()), Refl())))),
                            step(reads_ptr(m, At(k.node(u), 0), 32, next, now(k.node(u))(32)(Link(next))(
                                and_right_false(k.is_node(k.node(u)), scratch_word(32), Refl())
                            )(Refl())(link)), Refl()),
                        )),
                        otherwise(and_right_false(flags_zero(g(u)), 0 < total(u), no), Refl()),
                        picks_line(
                            w, k, early, g, total, m, array, base, c, cap, next, rest, spare, index, more, fresh, nonnode, open_, room,
                            fits_skip(c, length(rest), cap, fits),
                        ),
                    )
                case (Inl(yes), Inl(some)):
                    return pick_same(
                        k, m, array, base, c, Cons(u, picked(lambda f: flags_zero(f), g, total, rest)),
                        picked(lambda f: flags_zero(f), g, total, Cons(Just(u), rest)),
                        collect_select_loop2(spare + suc(length(Cons(Just(u), rest))), w, m, At(array, base), nonneg(c), At(k.node(u), 0)),
                        collect_select_loop2(spare + suc(length(Cons(Just(u), rest))), w, m, At(array, base), nonneg(c), At(k.node(u), 0)),
                        Refl(), branch(and_yes(flags_zero(g(u)), 0 < total(u), yes, some), Refl()),
                        pick_first(
                            k, m, array, base, c, u, picked(lambda f: flags_zero(f), g, total, rest),
                            collect_select_loop2(
                                spare + suc(length(Cons(Just(u), rest))), w, m, At(array, base), nonneg(c), At(k.node(u), 0)
                            ),
                            collect_select_loop2(
                                spare + suc(length(rest)), w, put(m, At(array, base + c * 8), 0, Link(At(k.node(u), 0))),
                                At(array, base), nonneg(suc(c)), next,
                            ),
                            step(reads_flags(m, At(k.node(u), 0), 16, g(u), states(u)(known)), step(
                                branch(yes, step(reads_ptr(m, At(k.node(u), 0), 0, At(u, 0), now(k.node(u))(0)(Link(At(u, 0)))(
                                    and_right_false(k.is_node(k.node(u)), scratch_word(0), Refl())
                                )(Refl())(owner)), step(reads_count(m, At(u, 0), 0, nonneg(total(u)), now(u)(0)(
                                    Count(nonneg(total(u)))
                                )(and_right_false(k.is_node(u), scratch_word(0), Refl()))(Refl())(counted)), step(
                                    branch(some, step(
                                        stores_raw(
                                            m, array, base + c * 8, At(k.node(u), 0),
                                            room(c)(itself(c))(fits_now(c, length(rest), cap, fits)),
                                        ),
                                        Refl(),
                                    )),
                                    Refl(),
                                )))),
                                step(
                                    next_word(
                                        w, k, early, g, m, array, base + c * 8, Link(At(k.node(u), 0)), k.node(u), next, index, fresh,
                                        nonnode, open_, link,
                                    ),
                                    Refl(),
                                ),
                            )),
                            picks_line(
                                w, k, early, g, total, put(m, At(array, base + c * 8), 0, Link(At(k.node(u), 0))), array, base,
                                suc(c), cap, next, rest, spare, index, more, fresh, nonnode,
                                put_open(
                                    w, k, early, g, m, array, base + c * 8, Link(At(k.node(u), 0)), index, fresh, nonnode, open_
                                ),
                                room_left(m, array, base, c, cap, Link(At(k.node(u), 0)), room), fits_next(c, length(rest), cap, fits),
                            ),
                        ),
                    )


# -- the subset's records ----------------------------------------------------

def unmarked(f: Flags) -> Bool:
    return flags_zero(flags_and(f, Bits(True, False, False, False, False, False, False)))


class Counts[k: Layout, m: Memory, total: Fn[Nat, Nat], items: List[Maybe[Nat]]](Data):
    """The node and the count of each object among ``items``."""


@dataclass(frozen=True)
class CountsEnd[k: Layout, m: Memory, total: Fn[Nat, Nat]](Counts[k, m, total, Nil()]):
    pass


@dataclass(frozen=True)
class CountsNothing[k: Layout, m: Memory, total: Fn[Nat, Nat], rest: List[Maybe[Nat]]](Counts[k, m, total, Cons(Nothing(), rest)]):
    more: Counts[k, m, total, rest]


@dataclass(frozen=True)
class CountsObject[k: Layout, m: Memory, total: Fn[Nat, Nat], u: Nat, rest: List[Maybe[Nat]]](
    Counts[k, m, total, Cons(Just(u), rest)]
):
    known: Eq[k.tracked(u), True]
    owner: Eq[m.heap(k.node(u))(0), Link(At(u, 0))]
    counted: Eq[m.heap(u)(0), Count(nonneg(total(u)))]
    more: Counts[k, m, total, rest]


def take(m: Memory, node: Ptr, array: Ptr, count: Int) -> Out[Int]:
    """The body of the test, as the source writes it."""
    return bind(load_ptr(m, node, 0), lambda m: lambda o: bind(load_i64(m, o, 0), lambda m: lambda total: bind(
        (
            bind(store(m, item(array, count * nonneg(8)), 0, Link(node)), lambda m: lambda _: bind(
                Done(m, count + nonneg(1)), lambda m: lambda count: Done(m, count)
            )) if nonneg(0) < total else Done(m, count)
        ),
        lambda m: lambda count: Done(m, count),
    )))


def stored_then(m: Memory, after: Memory, node: Ptr, array: Ptr, c: Nat, e: Eq[
    store(m, item(array, nonneg(c) * nonneg(8)), 0, Link(node)), Done(after, Tt())
]) -> Eq[
    bind(store(m, item(array, nonneg(c) * nonneg(8)), 0, Link(node)), lambda m: lambda _: bind(
        Done(m, nonneg(c) + nonneg(1)), lambda m: lambda count: Done(m, count)
    )),
    Done(after, nonneg(suc(c))),
]:
    return step(e, Refl())


def takes(
    m: Memory, n: Nat, u: Nat, total: Nat, array: Ptr, c: Nat, owner: Eq[load_ptr(m, At(n, 0), 0), Done(m, At(u, 0))],
    counted: Eq[load_i64(m, At(u, 0), 0), Done(m, nonneg(total))], some: Eq[0 < total, True], after: Memory,
    e: Eq[store(m, item(array, nonneg(c) * nonneg(8)), 0, Link(At(n, 0))), Done(after, Tt())],
) -> Eq[take(m, At(n, 0), array, nonneg(c)), Done(after, nonneg(suc(c)))]:
    return step(owner, step(counted, step(branch(some, stored_then(m, after, At(n, 0), array, c, e)), Refl())))


def not_stored(m: Memory, node: Ptr, array: Ptr, c: Nat, b: Bool, no: Eq[b, False]) -> Eq[
    bind(store(m, item(array, nonneg(c) * nonneg(8)), 0, Link(node)), lambda m: lambda _: bind(
        Done(m, nonneg(c) + nonneg(1)), lambda m: lambda count: Done(m, count)
    )) if b else Done(m, nonneg(c)),
    Done(m, nonneg(c)),
]:
    return otherwise(no, Refl())


def leaves(
    m: Memory, n: Nat, u: Nat, total: Nat, array: Ptr, c: Nat, owner: Eq[load_ptr(m, At(n, 0), 0), Done(m, At(u, 0))],
    counted: Eq[load_i64(m, At(u, 0), 0), Done(m, nonneg(total))], no: Eq[0 < total, False],
) -> Eq[take(m, At(n, 0), array, nonneg(c)), Done(m, nonneg(c))]:
    return step(owner, step(counted, step(not_stored(m, At(n, 0), array, c, 0 < total, no), Refl())))


def picks_pairs(
    w: World, k: Layout, early: Memory, g: Fn[Nat, Flags], total: Fn[Nat, Nat], m: Memory, array: Nat, base: Nat, c: Nat, cap: Nat,
    own: Fn[Nat, Flags], b: Nat, o: Nat, i: Nat, n: Nat, items: List[Maybe[Nat]], spare: Nat, index: Indexed[w, k],
    pairs: Eq[k.words(2), Link(At(b, o))], records: Pairs[w, k, early, own, b, o, i, items], facts: Counts[k, early, total, items],
    fresh: Fresh(early, array), nonnode: Eq[k.is_node(array), False], open_: Opened[k, early, g, m],
    room: Room(m, array, base, c, cap), fits: Eq[c + length(items) <= cap, True], size: Eq[n, i + length(items)],
) -> Picked[
    k, m, array, base, c, picked(lambda f: unmarked(f), g, total, items),
    collect_select_loop1(spare + suc(length(items)), w, m, nonneg(n), At(array, base), nonneg(c), nonneg(i)),
]:
    match items, facts, open_:
        case (Nil(), CountsEnd(), _):
            return picks_nothing(
                k, m, array, base, c, collect_select_loop1(spare + 1, w, m, nonneg(n), At(array, base), nonneg(c), nonneg(i)),
                otherwise(past_array(i, n, size), Refl()),
            )
        case (Cons(Nothing(), rest), CountsNothing(more), Open(now, states, names)):
            return pick_same(
                k, m, array, base, c, picked(lambda f: unmarked(f), g, total, rest), picked(lambda f: unmarked(f), g, total, rest),
                collect_select_loop1(spare + suc(length(Cons(Nothing(), rest))), w, m, nonneg(n), At(array, base), nonneg(c), nonneg(i)),
                collect_select_loop1(spare + suc(length(rest)), w, m, nonneg(n), At(array, base), nonneg(c), nonneg(suc(i))),
                branch(inside_array(i, n, length(rest), size), step(
                    finds_record(w, k, early, m, own, index, now, names, b, o, i, Nothing(), rest, pairs, records), Refl(),
                )),
                Refl(), picks_pairs(w, k, early, g, total, m, array, base, c, cap, own, b, o, suc(i), n, rest, spare, index, pairs, rest_pairs(records), more, fresh, nonnode, open_, room, fits_skip(c, length(rest), cap, fits), next_size(i, n, length(rest), size)),
            )
        case (Cons(Just(u), rest), CountsObject(known, owner, counted, more), Open(now, states, names)):
            match look(unmarked(g(u))), look(0 < total(u)):
                case (Inr(no), _):
                    return pick_same(
                        k, m, array, base, c, picked(lambda f: unmarked(f), g, total, rest), picked(lambda f: unmarked(f), g, total, Cons(Just(u), rest)),
                        collect_select_loop1(spare + suc(length(Cons(Just(u), rest))), w, m, nonneg(n), At(array, base), nonneg(c), nonneg(i)),
                        collect_select_loop1(spare + suc(length(rest)), w, m, nonneg(n), At(array, base), nonneg(c), nonneg(suc(i))),
                        branch(inside_array(i, n, length(rest), size), step(
                            finds_record(w, k, early, m, own, index, now, names, b, o, i, Just(u), rest, pairs, records),
                            step(step(reads_flags(m, At(k.node(u), 0), 16, g(u), states(u)(known)), Refl()), step(
                                otherwise(no, Refl()), Refl(),
                            )),
                        )),
                        otherwise(and_no(unmarked(g(u)), 0 < total(u), no), Refl()),
                        picks_pairs(w, k, early, g, total, m, array, base, c, cap, own, b, o, suc(i), n, rest, spare, index, pairs, rest_pairs(records), more, fresh, nonnode, open_, room, fits_skip(c, length(rest), cap, fits), next_size(i, n, length(rest), size)),
                    )
                case (Inl(yes), Inr(no)):
                    return pick_same(
                        k, m, array, base, c, picked(lambda f: unmarked(f), g, total, rest), picked(lambda f: unmarked(f), g, total, Cons(Just(u), rest)),
                        collect_select_loop1(spare + suc(length(Cons(Just(u), rest))), w, m, nonneg(n), At(array, base), nonneg(c), nonneg(i)),
                        collect_select_loop1(spare + suc(length(rest)), w, m, nonneg(n), At(array, base), nonneg(c), nonneg(suc(i))),
                        branch(inside_array(i, n, length(rest), size), step(
                            finds_record(w, k, early, m, own, index, now, names, b, o, i, Just(u), rest, pairs, records),
                            step(step(reads_flags(m, At(k.node(u), 0), 16, g(u), states(u)(known)), Refl()), step(
                                branch(yes, leaves(
                                    m, k.node(u), u, total(u), At(array, base), c,
                                    reads_ptr(m, At(k.node(u), 0), 0, At(u, 0), now(k.node(u))(0)(Link(At(u, 0)))(
                                        and_right_false(k.is_node(k.node(u)), scratch_word(0), Refl())
                                    )(Refl())(owner)),
                                    reads_count(m, At(u, 0), 0, nonneg(total(u)), now(u)(0)(Count(nonneg(total(u))))(
                                        and_right_false(k.is_node(u), scratch_word(0), Refl())
                                    )(Refl())(counted)),
                                    no,
                                )),
                                Refl(),
                            )),
                        )),
                        otherwise(and_right_false(unmarked(g(u)), 0 < total(u), no), Refl()),
                        picks_pairs(w, k, early, g, total, m, array, base, c, cap, own, b, o, suc(i), n, rest, spare, index, pairs, rest_pairs(records), more, fresh, nonnode, open_, room, fits_skip(c, length(rest), cap, fits), next_size(i, n, length(rest), size)),
                    )
                case (Inl(yes), Inl(some)):
                    return pick_same(
                        k, m, array, base, c, Cons(u, picked(lambda f: unmarked(f), g, total, rest)), picked(lambda f: unmarked(f), g, total, Cons(Just(u), rest)),
                        collect_select_loop1(spare + suc(length(Cons(Just(u), rest))), w, m, nonneg(n), At(array, base), nonneg(c), nonneg(i)),
                        collect_select_loop1(spare + suc(length(Cons(Just(u), rest))), w, m, nonneg(n), At(array, base), nonneg(c), nonneg(i)),
                        Refl(), branch(and_yes(unmarked(g(u)), 0 < total(u), yes, some), Refl()),
                        pick_first(
                            k, m, array, base, c, u, picked(lambda f: unmarked(f), g, total, rest),
                            collect_select_loop1(spare + suc(length(Cons(Just(u), rest))), w, m, nonneg(n), At(array, base), nonneg(c), nonneg(i)),
                            collect_select_loop1(spare + suc(length(rest)), w, put(m, At(array, base + c * 8), 0, Link(At(k.node(u), 0))), nonneg(n), At(array, base), nonneg(suc(c)), nonneg(suc(i))),
                            branch(inside_array(i, n, length(rest), size), step(
                                finds_record(w, k, early, m, own, index, now, names, b, o, i, Just(u), rest, pairs, records),
                                step(step(reads_flags(m, At(k.node(u), 0), 16, g(u), states(u)(known)), Refl()), step(
                                    branch(yes, takes(
                                        m, k.node(u), u, total(u), At(array, base), c,
                                        reads_ptr(m, At(k.node(u), 0), 0, At(u, 0), now(k.node(u))(0)(Link(At(u, 0)))(
                                            and_right_false(k.is_node(k.node(u)), scratch_word(0), Refl())
                                        )(Refl())(owner)),
                                        reads_count(m, At(u, 0), 0, nonneg(total(u)), now(u)(0)(Count(nonneg(total(u))))(
                                            and_right_false(k.is_node(u), scratch_word(0), Refl())
                                        )(Refl())(counted)),
                                        some,
                                        put(m, At(array, base + c * 8), 0, Link(At(k.node(u), 0))),
                                        stores_raw(
                                            m, array, base + c * 8, At(k.node(u), 0),
                                            room(c)(itself(c))(fits_now(c, length(rest), cap, fits)),
                                        ),
                                    )),
                                    Refl(),
                                )),
                            )),
                            picks_pairs(w, k, early, g, total, put(m, At(array, base + c * 8), 0, Link(At(k.node(u), 0))), array, base, suc(c), cap, own, b, o, suc(i), n, rest, spare, index, pairs, rest_pairs(records), more, fresh, nonnode, put_open(w, k, early, g, m, array, base + c * 8, Link(At(k.node(u), 0)), index, fresh, nonnode, open_), room_left(m, array, base, c, cap, Link(At(k.node(u), 0)), room), fits_next(c, length(rest), cap, fits), next_size(i, n, length(rest), size)),
                        ),
                    )
