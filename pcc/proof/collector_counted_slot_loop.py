"""The loop over the slots of a dead object, in compiled code, is the model's.

``slots_give`` is about ``end_slot`` of ``collector_counted_code``, which is
translated from the code that ``pcc/ir/objects.py`` generates. For each slot that
names an object, the loop either takes one off its count or, if that was the last
one, puts it in front of the objects that wait. The result is the memory of
``all_dropped`` with the list of ``all_waiting`` in ``collector_counted_heap``.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.candidate_revalidation import counted
from pcc.proof.collection import First, Later, Member, Ref, clash, into, look
from pcc.proof.collector_counted_code import end_slot
from pcc.proof.collector_counted_heap import (
    Bare, InLine, Kid, Kids, Line, all_dropped, all_waiting, drop, drop_bare, drop_edges, drop_run, dropped, kids_of, not_waiting, passed_on,
    queue, queue_line, same_count, turned, waits,
)
from pcc.proof.collector_counted_memory import Address, Host, Number, Word, as_word, even_twice, word_plain
from pcc.proof.collector_counted_words import below, is_number, load_at, minus, plus, store_at, takes_word, word_cell
from pcc.proof.collector_refinement import branch, otherwise, step
from pcc.proof.heap_safety import Good, Heap, Sound, edge_counts, lower, remove, run_good
from pcc.proof.memory import At, Cell, Count, Done, Link, Memory, Out, World, bind, put
from pcc.proof.prelude import Cons, Eq, Inl, Inr, List, Nil, Refl, Tt, absurd, cong, monus, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, impossible, linear, nonneg, suc


# -- what the slots hold -----------------------------------------------------

class Row[m: Memory, b: Nat, at: Nat, n: Nat, items: List[Nat]](Data):
    """``n`` slots of block ``b`` from offset ``at`` on hold values, and these are the objects that they name."""


@dataclass(frozen=True)
class NoSlots[m: Memory, b: Nat, at: Nat](Row[m, b, at, 0, Nil()]):
    pass


@dataclass(frozen=True)
class Marked[m: Memory, b: Nat, at: Nat, n: Nat, items: List[Nat]](Row[m, b, at, suc(n), items]):
    """A constant: one of its two lowest bits is set."""
    number: Int
    word: Eq[m.heap(b)(at), Count(number)]
    mark: Eq[even_twice(number), False]
    more: Row[m, b, at + 8, n, items]


@dataclass(frozen=True)
class Holding[m: Memory, b: Nat, at: Nat, n: Nat, c: Nat, rest: List[Nat]](Row[m, b, at, suc(n), Cons(c, rest)]):
    word: Eq[m.heap(b)(at), Link(At(c, 0))]
    more: Row[m, b, at + 8, n, rest]


# -- what the loop leaves alone ----------------------------------------------

def Quiet(live: Fn[Nat, Bool], m: Memory, n: Memory) -> Type:
    """Only the counts of live objects differ."""
    return Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[o == 0 and live(b), False], Eq[n.heap(b)(o), m.heap(b)(o)]]]]


def Apart(b: Nat, items: List[Nat]) -> Type:
    return Pi[Nat, lambda y: Fn[Member[y, items], Eq[b == y, False]]]


def Counts(a: Heap, m: Memory, hidden: List[Nat]) -> Type:
    """The count of each live object is in its first word, unless the word is in use for the list."""
    return Pi[Nat, lambda b: Fn[Eq[a.live(b), True], Apart(b, hidden), Eq[m.heap(b)(0), Count(nonneg(a.counts(b)))]]]


def Lives(a: Heap, live: Fn[Nat, Bool]) -> Type:
    return Pi[Nat, lambda b: Eq[a.live(b), live(b)]]


class Chain[m: Memory, head: Word, items: List[Nat]](Data):
    """The dead objects that wait, linked by their first words."""


@dataclass(frozen=True)
class NobodyWaits[m: Memory](Chain[m, Number(nonneg(0)), Nil()]):
    pass


@dataclass(frozen=True)
class Waits[m: Memory, v: Nat, rest: List[Nat]](Chain[m, Address(At(v, 0)), Cons(v, rest)]):
    next: Word
    word: Eq[m.heap(v)(0), word_cell(next)]
    more: Chain[m, next, rest]


# -- one write ---------------------------------------------------------------

def writes_first(m: Memory, c: Nat, old: Cell, new: Word, was: Eq[m.heap(c)(0), old], fits: Eq[takes_word(old), True]) -> Eq[
    store_at(m, Address(At(c, 0)), 0, new), Done(put(m, At(c, 0), 0, word_cell(new)), Tt())
]:
    return branch(trans(cong(lambda c: takes_word(c), was), fits), Refl())


def put_here(m: Memory, c: Nat, new: Cell) -> Eq[put(m, At(c, 0), 0, new).heap(c)(0), new]:
    return branch(nat_eq_refl(c), Refl())


def put_elsewhere(m: Memory, c: Nat, new: Cell, b: Nat, apart: Eq[b == c, False]) -> Eq[put(m, At(c, 0), 0, new).heap(b)(0), m.heap(b)(0)]:
    return otherwise(apart, Refl())


def two_sides(first: Bool, live: Bool, same: Bool, no: Eq[first and live, False], alive: Fn[Eq[same, True], Eq[live, True]]) -> Eq[first and same, False]:
    match first, same:
        case (False, _):
            return Refl()
        case (True, False):
            return Refl()
        case (True, True):
            return absurd(clash(live, alive(Refl()), no))


def neither(first: Bool, second: Bool, new: Cell, old: Cell, no: Eq[first and second, False]) -> Eq[(new if second else old) if first else old, old]:
    match first, second:
        case (False, _):
            return Refl()
        case (True, False):
            return Refl()
        case (True, True):
            return impossible(no)


def live_same(live: Fn[Nat, Bool], b: Nat, c: Nat, same: Eq[b == c, True], lives: Eq[live(c), True]) -> Eq[live(b), True]:
    match nat_eq_true(b, c, same):
        case Refl():
            return lives


def quiet_put_at(
    live: Fn[Nat, Bool], m: Memory, n: Memory, c: Nat, new: Cell, quiet: Quiet(live, m, n), lives: Eq[live(c), True], b: Nat, o: Nat,
    no: Eq[o == 0 and live(b), False],
) -> Eq[put(n, At(c, 0), 0, new).heap(b)(o), m.heap(b)(o)]:
    return trans(
        neither(o == 0, b == c, new, n.heap(b)(o), two_sides(o == 0, live(b), b == c, no, lambda same: live_same(live, b, c, same, lives))),
        quiet(b)(o)(no),
    )


def quiet_put(live: Fn[Nat, Bool], m: Memory, n: Memory, c: Nat, new: Cell, quiet: Quiet(live, m, n), lives: Eq[live(c), True]) -> Quiet(
    live, m, put(n, At(c, 0), 0, new)
):
    return lambda b: lambda o: lambda no: quiet_put_at(live, m, n, c, new, quiet, lives, b, o, no)


def quiet_twice(live: Fn[Nat, Bool], m: Memory, n: Memory, k: Memory, one: Quiet(live, m, n), two: Quiet(live, n, k)) -> Quiet(live, m, k):
    return lambda b: lambda o: lambda no: trans(two(b)(o)(no), one(b)(o)(no))


# -- what a slot names has a count -------------------------------------------

def some_count(n: Nat, owners: Nat, named: Nat, held: Bool, exact: Eq[n, counted(owners, named, held)], some: Eq[1 <= named, True]) -> Eq[
    1 <= n, True
]:
    match held:
        case True:
            return linear(exact, some)
        case False:
            return linear(exact, some)


def named_count(a: Heap, v: Nat, c: Nat, good: Sound[a], edge: Member[Ref(v, c), a.edges]) -> Eq[1 <= a.counts(c), True]:
    match good:
        case Good(exact, _, _, _, _, _):
            return some_count(a.counts(c), a.owners(c), into(a.edges, c), a.held(c), exact(c), edge_counts(a.edges, v, c, edge))


def named_lives(a: Heap, v: Nat, c: Nat, good: Sound[a], edge: Member[Ref(v, c), a.edges]) -> Eq[a.live(c), True]:
    match good:
        case Good(_, _, targets, _, _, _):
            return targets(v)(c)(edge)


def one_less(n: Nat, some: Eq[1 <= n, True]) -> Eq[nonneg(n) - nonneg(1), nonneg(monus(n, 1))]:
    match n:
        case 0:
            return impossible(some)
        case _:
            return Refl()


# -- the counts and the list after one slot ----------------------------------

def chain_same(m: Memory, n: Memory, head: Word, items: List[Nat], chain: Chain[m, head, items], same: Pi[Nat, lambda y: Fn[
    Member[y, items], Eq[n.heap(y)(0), m.heap(y)(0)]
]]) -> Chain[n, head, items]:
    match items, chain:
        case (Nil(), NobodyWaits()):
            return NobodyWaits()
        case (Cons(v, rest), Waits(next, word, more)):
            return Waits(next, trans(same(v)(First()), word), chain_same(m, n, next, rest, more, lambda y: lambda t: same(y)(Later(t))))


def counts_shared_at(
    a: Heap, m: Memory, v: Nat, c: Nat, hidden: List[Nat], some: Eq[1 <= a.counts(c), True], counts: Counts(a, m, hidden), b: Nat,
    lives: Eq[a.live(b), True], apart: Apart(b, hidden),
) -> Eq[put(m, At(c, 0), 0, Count(nonneg(a.counts(c)) - nonneg(1))).heap(b)(0), Count(nonneg(lower(c == b, a.counts(b))))]:
    match look(b == c):
        case Inl(yes):
            match nat_eq_true(b, c, yes):
                case Refl():
                    return trans(put_here(m, c, Count(nonneg(a.counts(c)) - nonneg(1))), trans(
                        cong(lambda i: Count(i), one_less(a.counts(c), some)),
                        sym(cong(lambda hit: Count(nonneg(lower(hit, a.counts(c)))), nat_eq_refl(c))),
                    ))
        case Inr(no):
            return trans(put_elsewhere(m, c, Count(nonneg(a.counts(c)) - nonneg(1)), b, no), trans(counts(b)(lives)(apart), sym(
                cong(lambda hit: Count(nonneg(lower(hit, a.counts(b)))), turned(b, c, no))
            )))


def counts_last_at(
    a: Heap, m: Memory, v: Nat, c: Nat, new: Cell, hidden: List[Nat], counts: Counts(a, m, hidden), b: Nat, lives: Eq[a.live(b), True],
    apart: Apart(b, Cons(c, hidden)),
) -> Eq[put(m, At(c, 0), 0, new).heap(b)(0), Count(nonneg(passed_on(a, v, c).counts(b)))]:
    return trans(put_elsewhere(m, c, new, b, apart(c)(First())), trans(
        counts(b)(lives)(lambda y: lambda t: apart(y)(Later(t))), sym(cong(lambda n: Count(nonneg(n)), same_count(c == b, a.counts(b))))
    ))


# -- the code for one slot ---------------------------------------------------

def one_slot(m: Memory, c: Nat, head: Word) -> Out[Word]:
    """What ``end_slot`` does with a slot that names ``c``."""
    return bind(load_at(m, Address(At(c, 0)), 0), lambda m: lambda x35: bind(is_number(m, x35, 1), lambda m: lambda x36: (
        bind(store_at(m, Address(At(c, 0)), 0, head), lambda m: lambda _: Done(m, Address(At(c, 0)))) if x36 else bind(
            minus(m, x35, Number(nonneg(1))), lambda m: lambda x39: bind(store_at(m, Address(At(c, 0)), 0, x39), lambda m: lambda _: Done(m, head))
        )
    )))


def loads(m: Memory, b: Nat, o: Nat, c: Cell, x: Word, was: Eq[m.heap(b)(o), c], says: Eq[as_word(m, c), Done(m, x)]) -> Eq[
    load_at(m, Address(At(b, o)), 0), Done(m, x)
]:
    return trans(cong(lambda c: as_word(m, c), was), says)


def last_slot(m: Memory, c: Nat, head: Word, n: Nat, here: Eq[m.heap(c)(0), Count(nonneg(n))], known: Eq[n == 1, True]) -> Eq[
    one_slot(m, c, head), Done(put(m, At(c, 0), 0, word_cell(head)), Address(At(c, 0)))
]:
    return step(loads(m, c, 0, Count(nonneg(n)), Number(nonneg(n)), here, Refl()), branch(known, step(
        writes_first(m, c, Count(nonneg(n)), head, here, Refl()), Refl()
    )))


def shared_slot(m: Memory, c: Nat, head: Word, n: Nat, here: Eq[m.heap(c)(0), Count(nonneg(n))], known: Eq[n == 1, False]) -> Eq[
    one_slot(m, c, head), Done(put(m, At(c, 0), 0, Count(nonneg(n) - nonneg(1))), head)
]:
    return step(loads(m, c, 0, Count(nonneg(n)), Number(nonneg(n)), here, Refl()), otherwise(known, step(
        writes_first(m, c, Count(nonneg(n)), Number(nonneg(n) - nonneg(1)), here, Refl()), Refl()
    )))


class Slotted[a: Heap, m: Memory, v: Nat, c: Nat, waiting: List[Nat], live: Fn[Nat, Bool], last: Bool, out: Out[Word]](Data):
    pass


@dataclass(frozen=True)
class SlotDone[a: Heap, m: Memory, v: Nat, c: Nat, waiting: List[Nat], live: Fn[Nat, Bool], last: Bool, out: Out[Word]](
    Slotted[a, m, v, c, waiting, live, last, out]
):
    after: Memory
    first: Word
    ended: Eq[out, Done(after, first)]
    chain: Chain[after, first, queue(last, c, waiting)]
    counts: Counts(drop(last, a, v, c), after, queue(last, c, waiting))
    quiet: Quiet(live, m, after)


def slot_done(
    a: Heap, m: Memory, v: Nat, c: Nat, waiting: List[Nat], live: Fn[Nat, Bool], last: Bool, head: Word, known: Eq[a.counts(c) == 1, last],
    some: Eq[1 <= a.counts(c), True], here: Eq[m.heap(c)(0), Count(nonneg(a.counts(c)))], alive: Eq[live(c), True], apart: Apart(c, waiting),
    chain: Chain[m, head, waiting], counts: Counts(a, m, waiting),
) -> Slotted[a, m, v, c, waiting, live, last, one_slot(m, c, head)]:
    match last:
        case True:
            return SlotDone(
                put(m, At(c, 0), 0, word_cell(head)), Address(At(c, 0)),
                last_slot(m, c, head, a.counts(c), here, known),
                Waits(head, put_here(m, c, word_cell(head)), chain_same(
                    m, put(m, At(c, 0), 0, word_cell(head)), head, waiting, chain,
                    lambda y: lambda t: put_elsewhere(m, c, word_cell(head), y, turned(c, y, apart(y)(t))),
                )),
                lambda b: lambda lives: lambda out: counts_last_at(a, m, v, c, word_cell(head), waiting, counts, b, lives, out),
                quiet_put(live, m, m, c, word_cell(head), lambda b: lambda o: lambda _: Refl(), alive),
            )
        case False:
            return SlotDone(
                put(m, At(c, 0), 0, Count(nonneg(a.counts(c)) - nonneg(1))), head,
                shared_slot(m, c, head, a.counts(c), here, known),
                chain_same(
                    m, put(m, At(c, 0), 0, Count(nonneg(a.counts(c)) - nonneg(1))), head, waiting, chain,
                    lambda y: lambda t: put_elsewhere(m, c, Count(nonneg(a.counts(c)) - nonneg(1)), y, turned(c, y, apart(y)(t))),
                ),
                lambda b: lambda lives: lambda out: counts_shared_at(a, m, v, c, waiting, some, counts, b, lives, out),
                quiet_put(live, m, m, c, Count(nonneg(a.counts(c)) - nonneg(1)), lambda b: lambda o: lambda _: Refl(), alive),
            )


# -- the loop ----------------------------------------------------------------

def beyond(o: Nat, live: Bool, high: Eq[32 <= o, True]) -> Eq[o == 0 and live, False]:
    """A slot is not the word of the count."""
    match o:
        case 0:
            return impossible(high)
        case _:
            return Refl()


def eight_more(at: Nat, high: Eq[32 <= at, True]) -> Eq[32 <= at + 8, True]:
    return linear(high)


def row_same(
    live: Fn[Nat, Bool], m: Memory, k: Memory, b: Nat, at: Nat, n: Nat, items: List[Nat], quiet: Quiet(live, m, k), high: Eq[32 <= at, True],
    row: Row[m, b, at, n, items],
) -> Row[k, b, at, n, items]:
    match n, items, row:
        case (0, Nil(), NoSlots()):
            return NoSlots()
        case (_, _, Marked(number, word, mark, more)):
            return Marked(number, trans(quiet(b)(at)(beyond(at, live(b), high)), word), mark, row_same(
                live, m, k, b, at + 8, n - 1, items, quiet, eight_more(at, high), more
            ))
        case (_, Cons(c, rest), Holding(word, more)):
            return Holding(trans(quiet(b)(at)(beyond(at, live(b), high)), word), row_same(
                live, m, k, b, at + 8, n - 1, rest, quiet, eight_more(at, high), more
            ))


class Given[a: Heap, m: Memory, v: Nat, items: List[Nat], waiting: List[Nat], live: Fn[Nat, Bool], out: Fn[Nat, Out[Word]]](Data):
    """``out`` is a normal end for any spare fuel, and the memory is that of the model after every slot."""


@dataclass(frozen=True)
class Gives[a: Heap, m: Memory, v: Nat, items: List[Nat], waiting: List[Nat], live: Fn[Nat, Bool], out: Fn[Nat, Out[Word]]](
    Given[a, m, v, items, waiting, live, out]
):
    after: Memory
    first: Word
    ended: Pi[Nat, lambda spare: Eq[out(spare), Done(after, first)]]
    chain: Chain[after, first, all_waiting(a, v, items, waiting)]
    counts: Counts(all_dropped(a, v, items), after, all_waiting(a, v, items, waiting))
    quiet: Quiet(live, m, after)


def left(m: Memory, v: Nat, at: Nat, stop: Nat, c: Bool, e: Eq[at < stop, c]) -> Eq[
    below(m, Address(At(v, at)), Address(At(v, stop))), Done(m, c)
]:
    return branch(nat_eq_refl(v), cong(lambda c: Done(m, c), e))


def at_end(at: Nat, stop: Nat, where: Eq[stop, at + 0 * 8]) -> Eq[at < stop, False]:
    return linear(where)


def not_yet(at: Nat, n: Nat, stop: Nat, where: Eq[stop, at + suc(n) * 8]) -> Eq[at < stop, True]:
    return linear(where)


def next_place(at: Nat, n: Nat, stop: Nat, where: Eq[stop, at + suc(n) * 8]) -> Eq[stop, (at + 8) + n * 8]:
    return linear(where)


def drop_lives(last: Bool, a: Heap, v: Nat, c: Nat, live: Fn[Nat, Bool], lives: Lives(a, live)) -> Lives(drop(last, a, v, c), live):
    match last:
        case True:
            return lives
        case False:
            return lives


def seen(m: Memory, x: Word, head: Word) -> Out[Word]:
    """What ``end_slot`` does with the word of a slot."""
    return (bind(load_at(m, x, 0), lambda m: lambda x35: bind(is_number(m, x35, 1), lambda m: lambda x36: (
        bind(store_at(m, x, 0, head), lambda m: lambda _: Done(m, x)) if x36 else bind(
            minus(m, x35, Number(nonneg(1))), lambda m: lambda x39: bind(store_at(m, x, 0, x39), lambda m: lambda _: Done(m, head))
        )
    ))) if word_plain(x) else Done(m, head))


def goes_eight(m: Memory, v: Nat, at: Nat) -> Eq[plus(m, Address(At(v, at)), Number(nonneg(8))), Done(m, Address(At(v, at + 8)))]:
    return Refl()


def one_more(
    fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat, v: Nat, at: Nat, stop: Nat, head: Word, x: Word, after: Memory, first: Word,
    out: Out[Word], loaded: Eq[load_at(m, Address(At(v, at)), 0), Done(m, x)], some: Eq[at < stop, True],
    done: Eq[seen(m, x, head), Done(after, first)],
    rest: Eq[end_slot(fuel, w, h, after, empty, pools, Address(At(v, stop)), Address(At(v, at + 8)), first), out],
) -> Eq[end_slot(suc(fuel), w, h, m, empty, pools, Address(At(v, stop)), Address(At(v, at)), head), out]:
    return step(left(m, v, at, stop, True, some), step(loaded, step(done, step(goes_eight(after, v, at), rest))))


def constant_slot(
    fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat, v: Nat, at: Nat, stop: Nat, head: Word, number: Int, out: Out[Word],
    word: Eq[m.heap(v)(at), Count(number)], mark: Eq[even_twice(number), False], some: Eq[at < stop, True],
    rest: Eq[end_slot(fuel, w, h, m, empty, pools, Address(At(v, stop)), Address(At(v, at + 8)), head), out],
) -> Eq[end_slot(suc(fuel), w, h, m, empty, pools, Address(At(v, stop)), Address(At(v, at)), head), out]:
    return one_more(
        fuel, w, h, m, empty, pools, v, at, stop, head, Number(number), m, head, out, loads(m, v, at, Count(number), Number(number), word, Refl()),
        some, otherwise(mark, Refl()), rest,
    )


def naming_slot(
    fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat, v: Nat, at: Nat, stop: Nat, head: Word, c: Nat, after: Memory, first: Word,
    out: Out[Word], word: Eq[m.heap(v)(at), Link(At(c, 0))], some: Eq[at < stop, True], done: Eq[one_slot(m, c, head), Done(after, first)],
    rest: Eq[end_slot(fuel, w, h, after, empty, pools, Address(At(v, stop)), Address(At(v, at + 8)), first), out],
) -> Eq[end_slot(suc(fuel), w, h, m, empty, pools, Address(At(v, stop)), Address(At(v, at)), head), out]:
    return one_more(
        fuel, w, h, m, empty, pools, v, at, stop, head, Address(At(c, 0)), after, first, out,
        loads(m, v, at, Link(At(c, 0)), Address(At(c, 0)), word, Refl()), some, done, rest,
    )


def slots_give(
    a: Heap, m: Memory, v: Nat, at: Nat, n: Nat, items: List[Nat], waiting: List[Nat], live: Fn[Nat, Bool], head: Word, stop: Nat,
    w: World, h: Host, empty: Nat, pools: Nat, good: Sound[a], bare: Bare(a), line: Line[a, Cons(v, waiting)], row: Row[m, v, at, n, items],
    slots: Kids[a.edges, v, items], chain: Chain[m, head, waiting], counts: Counts(a, m, waiting), lives: Lives(a, live),
    high: Eq[32 <= at, True], where: Eq[stop, at + n * 8],
) -> Given[
    a, m, v, items, waiting, live, lambda spare: end_slot(spare + suc(n), w, h, m, empty, pools, Address(At(v, stop)), Address(At(v, at)), head)
]:
    """The compiled loop goes through the slots as the model does."""
    match n, items, row:
        case (0, Nil(), NoSlots()):
            return Gives(
                m, head, lambda spare: step(left(m, v, at, stop, False, at_end(at, stop, where)), Refl()), chain, counts, lambda b: lambda o: lambda _: Refl()
            )
        case (_, _, Marked(number, word, mark, more)):
            match slots_give(
                a, m, v, at + 8, n - 1, items, waiting, live, head, stop, w, h, empty, pools, good, bare, line, more, slots, chain, counts,
                lives, eight_more(at, high), next_place(at, n - 1, stop, where),
            ):
                case Gives(after, first, ended, chain2, counts2, quiet):
                    return Gives(after, first, lambda spare: constant_slot(
                        spare + n, w, h, m, empty, pools, v, at, stop, head, number, Done(after, first), word, mark,
                        not_yet(at, n - 1, stop, where), ended(spare)
                    ), chain2, counts2, quiet)
        case (_, Cons(c, rest), Holding(word, more)):
            match slots, line:
                case (Kid(edge, others), InLine(_, _, waits_line)):
                    match slot_done(
                        a, m, v, c, waiting, live, a.counts(c) == 1, head, Refl(), named_count(a, v, c, good, edge),
                        counts(c)(named_lives(a, v, c, good, edge))(not_waiting(a, v, c, waiting, good, edge, waits_line)),
                        trans(sym(lives(c)), named_lives(a, v, c, good, edge)), not_waiting(a, v, c, waiting, good, edge, waits_line), chain, counts,
                    ):
                        case SlotDone(middle, second, done, chain1, counts1, quiet1):
                            match slots_give(
                                dropped(a, v, c), middle, v, at + 8, n - 1, rest, waits(a, c, waiting), live, second, stop, w, h, empty, pools,
                                run_good(a, dropped(a, v, c), drop_run(a.counts(c) == 1, a, v, c, good, edge), good),
                                drop_bare(a.counts(c) == 1, a, v, c, bare),
                                queue_line(a.counts(c) == 1, a, v, c, waiting, good, edge, bare, line, lambda yes: nat_eq_true(a.counts(c), 1, yes)),
                                row_same(live, m, middle, v, at + 8, n - 1, rest, quiet1, eight_more(at, high), more),
                                kids_of(remove(a.edges, v, c), dropped(a, v, c).edges, v, rest, drop_edges(a.counts(c) == 1, a, v, c), others),
                                chain1, counts1, drop_lives(a.counts(c) == 1, a, v, c, live, lives), eight_more(at, high),
                                next_place(at, n - 1, stop, where),
                            ):
                                case Gives(after, first, ended, chain2, counts2, quiet2):
                                    return Gives(after, first, lambda spare: naming_slot(
                                        spare + n, w, h, m, empty, pools, v, at, stop, head, c, middle, second, Done(after, first), word,
                                        not_yet(at, n - 1, stop, where), done, ended(spare)
                                    ), chain2, counts2, quiet_twice(live, m, middle, after, quiet1, quiet2))
