"""``end`` of compiled code comes to an end and has done what the model says.

``it_ends`` is about ``end_object`` of ``collector_counted_code``, the loop of
the emitted ``end`` over a dead object and all that dies with it. For memory that
shows a heap of any shape there is an execution ``Ends`` of the model, a number
of steps that is enough, and memory that shows the heap after it. ``ends_run``
of ``collector_counted_heap`` says that such an execution frees nothing that is
reachable and leaves exact counts.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true, zero_add
from pcc.proof.collection import Edge, First, Later, Member, Ref, clash, look
from pcc.proof.collector_counted_code import discard, end_object, end_slot
from pcc.proof.collector_counted_compiled import Filled, filled_all, neither_one, quiet_block, same_heap, slots_shown
from pcc.proof.collector_counted_discard import Bodied, Body, reads, reads_back, stores_word, takes_any
from pcc.proof.collector_counted_heap import (
    Bare, Empties, Ends, InLine, IsSingle, Kids, Last, Line, Next, NoMore, Nobody, Single, all_dropped, all_waiting, discard_size, discarded, empties,
    itself, less_left, many, no_steps, slots_size, turned,
)
from pcc.proof.collector_counted_kept import by_value
from pcc.proof.collector_counted_letting import Firsts, LetGo, LetsGo, lets_go_of, line_rest, line_single, placed
from pcc.proof.collector_counted_memory import Address, Host, Number, Word
from pcc.proof.collector_counted_shown import (
    Form, Formed, Room, Showing, Shown, flagged, has_edge, member_of, named, once, room_moves, slot_count,
)
from pcc.proof.collector_counted_slot_loop import (
    Apart, Chain, Counts, Gives, NobodyWaits, Quiet, Row, Waits, chain_same, put_elsewhere, put_here, quiet_put, slots_give,
)
from pcc.proof.collector_counted_words import is_number, load_at, plus, store_at, takes_word, times_number, word_cell
from pcc.proof.collector_refinement import branch, otherwise, step
from pcc.proof.heap_safety import Good, Heap, Sound, with_one
from pcc.proof.memory import At, Count, Done, Link, Memory, Out, Unfinished, World, bind, put
from pcc.proof.prelude import Cons, Empty, Eq, Inl, Inr, List, Nil, Refl, Tt, Unit, absurd, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible, linear, nonneg, suc


# -- the code around the loop over the slots ---------------------------------

def goes_on(fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat, first: Word) -> Out[Unit]:
    """The next object of the list, if one waits."""
    return bind(is_number(m, first, 0), lambda m: lambda x44: (Done(m, Tt()) if x44 else bind(load_at(m, first, 0), lambda m: lambda x47: bind(
        store_at(m, first, 0, Number(nonneg(1))), lambda m: lambda _: end_object(fuel, w, h, m, empty, pools, first, x47)
    ))))


def lets_it_go(fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat, v: Nat, first: Word) -> Out[Unit]:
    return bind(discard(w, h, m, empty, pools, Address(At(v, 0))), lambda m: lambda _: goes_on(fuel, w, h, m, empty, pools, first))


def from_place(fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat, v: Nat, head: Word, at: Nat, stop: Nat) -> Out[Unit]:
    return bind(
        end_slot(fuel, w, h, m, empty, pools, Address(At(v, stop)), Address(At(v, at)), head),
        lambda m: lambda first: lets_it_go(fuel, w, h, m, empty, pools, v, first),
    )


def counts_slots(m: Memory, v: Nat, fixed: Nat, each: Bool, elements: Nat, size: Fn[
    Eq[each, True], Eq[m.heap(v)(24), Count(nonneg(elements))]
]) -> Eq[
    (Done(m, Number(nonneg(fixed))) if once(each) == 0 else bind(load_at(m, Address(At(v, 0)), 24), lambda m: lambda x20: bind(
        plus(m, Number(nonneg(fixed)), x20), lambda m: lambda x21: Done(m, x21)
    ))), Done(m, Number(nonneg(slot_count(each, fixed, elements))))
]:
    match each:
        case True:
            return step(reads(m, m.heap(v)(24), Count(nonneg(elements)), Number(nonneg(elements)), size(Refl()), Refl()), Refl())
        case False:
            return Refl()


def asks_element(m: Memory, each: Bool) -> Eq[is_number(m, Number(nonneg(once(each))), 0), Done(m, once(each) == 0)]:
    return Refl()


def place_of(m: Memory, v: Nat, start: Nat, x: Nat) -> Eq[plus(m, Address(At(v, start)), Number(nonneg(x))), Done(m, Address(At(v, start + x)))]:
    return Refl()


def eight_each(m: Memory, n: Nat) -> Eq[times_number(m, Number(nonneg(n)), 8), Done(m, Number(nonneg(n * 8)))]:
    return Refl()


def finds_slots(
    fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat, v: Nat, head: Word, d: Nat, start: Nat, fixed: Nat, each: Bool, elements: Nat,
    typed: Eq[m.heap(v)(16), Link(At(d, 0))], first: Eq[m.heap(d)(24), Count(nonneg(start))], many: Eq[m.heap(d)(32), Count(nonneg(fixed))],
    element: Eq[m.heap(d)(40), Count(nonneg(once(each)))], size: Fn[Eq[each, True], Eq[m.heap(v)(24), Count(nonneg(elements))]],
) -> Eq[
    end_object(suc(fuel), w, h, m, empty, pools, Address(At(v, 0)), head),
    from_place(fuel, w, h, m, empty, pools, v, head, start, start + slot_count(each, fixed, elements) * 8),
]:
    return trans(
        step(reads(m, m.heap(v)(16), Link(At(d, 0)), Address(At(d, 0)), typed, Refl()), step(
            reads(m, m.heap(d)(32), Count(nonneg(fixed)), Number(nonneg(fixed)), many, Refl()), step(
                reads(m, m.heap(d)(24), Count(nonneg(start)), Number(nonneg(start)), first, Refl()), step(place_of(m, v, 0, start), step(
                    reads(m, m.heap(d)(40), Count(nonneg(once(each))), Number(nonneg(once(each))), element, Refl()), step(asks_element(m, each), step(
                        counts_slots(m, v, fixed, each, elements, size), step(eight_each(m, slot_count(each, fixed, elements)), step(
                            place_of(m, v, 0 + start, slot_count(each, fixed, elements) * 8), Refl()
                        ))
                    ))
                ))
            )
        )),
        cong(lambda at: from_place(fuel, w, h, m, empty, pools, v, head, at, at + slot_count(each, fixed, elements) * 8), zero_add(start)),
    )


# -- one object --------------------------------------------------------------

def nothing_named(edges: List[Edge], v: Nat, items: List[Nat], same: Eq[named(edges, v), items], none: Pi[Nat, lambda t: Fn[
    Member[Ref(v, t), edges], Empty
]]) -> Eq[items, Nil()]:
    match items:
        case Nil():
            return Refl()
        case Cons(t, rest):
            return absurd(none(t)(has_edge(edges, v, t, member_of(t, Cons(t, rest), named(edges, v), sym(same), First()))))


def owner_lives(a: Heap, y: Nat, good: Sound[a], single: Single[a, y]) -> Eq[a.live(y), True]:
    match good, single:
        case (Good(_, _, _, owned, _, _), IsSingle(_, owner, _)):
            return owned(y)(owner)


def line_lives(a: Heap, items: List[Nat], good: Sound[a], line: Line[a, items], y: Nat, t: Member[y, items]) -> Eq[a.live(y), True]:
    match items, line, t:
        case (Cons(x, _), InLine(single, _, _), First()):
            return owner_lives(a, x, good, single)
        case (Cons(_, rest), InLine(_, _, more), Later(below)):
            return line_lives(a, rest, good, more, y, below)


def line_apart(a: Heap, v: Nat, rest: List[Nat], line: Line[a, Cons(v, rest)]) -> Apart(v, rest):
    match line:
        case InLine(_, others, _):
            return others


class ObjectDone[
    w: World, h: Host, a: Heap, m: Memory, open: Fn[Nat, Bool], empty: Nat, pools: Nat, v: Nat, waiting: List[Nat], head: Word,
](Data):
    """The code is done with ``v`` and looks for the next object."""


@dataclass(frozen=True)
class IsDone[
    w: World, h: Host, a: Heap, m: Memory, open: Fn[Nat, Bool], empty: Nat, pools: Nat, v: Nat, waiting: List[Nat], head: Word,
](ObjectDone[w, h, a, m, open, empty, pools, v, waiting, head]):
    items: List[Nat]
    keep: Bool
    then: List[Nat]
    count: Nat
    after: Memory
    first: Word
    home: Fn[Nat, Nat]
    slots: Kids[a.edges, v, items]
    same: Eq[all_waiting(a, v, items, waiting), then]
    runs: Pi[Nat, lambda spare: Eq[
        end_object(suc(spare + suc(count)), w, h, m, empty, pools, Address(At(v, 0)), head), goes_on(spare + suc(count), w, h, after, empty, pools, first)
    ]]
    shown: Showing[discarded(all_dropped(a, v, items), v, keep), after, with_one(open, v), home, empty, pools, then]
    line: Line[discarded(all_dropped(a, v, items), v, keep), then]
    chain: Chain[after, first, then]
    filled: Filled(with_one(open, v), then)


def body_after(
    live: Fn[Nat, Bool], m: Memory, k: Memory, v: Nat, pools: Nat, words: Nat, stride: Nat, d: Nat, count: Nat, quiet: Quiet(live, m, k),
    typed: Eq[m.heap(v)(16), Link(At(d, 0))], prefix: Eq[m.heap(d)(8), Count(nonneg(32 + words * 8))], width: Eq[m.heap(d)(16), Count(nonneg(stride))],
    sized: Eq[takes_word(m.heap(v)(24)), True], counted: Eq[k.heap(v)(0), Count(nonneg(count))], flags: Eq[flagged(m.heap(v)(12)), True],
) -> Bodied[k, v, pools, words, stride]:
    return Body(
        d, count, trans(quiet(v)(16)(Refl()), typed), trans(quiet(d)(8)(Refl()), prefix), trans(quiet(d)(16)(Refl()), width),
        trans(cong(lambda c: takes_word(c), quiet(v)(24)(Refl())), sized), counted, trans(cong(lambda c: flagged(c), quiet(v)(12)(Refl())), flags),
    )


def chain_after(
    a: Heap, m: Memory, k: Memory, v: Nat, first: Word, rest: List[Nat], good: Sound[a], line: Line[a, Cons(v, rest)], firsts: Firsts(m, k, v, a.live),
    chain: Chain[m, first, rest],
) -> Chain[k, first, rest]:
    return chain_same(m, k, first, rest, chain, lambda y: lambda t: firsts(y)(line_lives(a, rest, good, line_rest(a, v, rest, line), y, t))(
        turned(v, y, line_apart(a, v, rest, line)(y)(t))
    ))


def filled_after(open: Fn[Nat, Bool], v: Nat, items: List[Nat], apart: Apart(v, items), filled: Filled(open, items)) -> Filled(with_one(open, v), items):
    return lambda y: lambda t: neither_one(v == y, open(y), apart(y)(t), filled(y)(t))


def one_object(
    w: World, h: Host, a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, waiting: List[Nat], head: Word,
    line: Line[a, Cons(v, waiting)], ready: Eq[open(v), False], filled: Filled(open, waiting), chain: Chain[m, head, waiting],
    shown: Showing[a, m, open, home, empty, pools, waiting],
) -> ObjectDone[w, h, a, m, open, empty, pools, v, waiting, head]:
    match shown:
        case Shown(good, bare, counts, forms, settled, _, _, _):
            match forms(v)(owner_lives(a, v, good, line_single(a, v, waiting, line)))(ready):
                case Form(
                    d, words, stride, start, fixed, each, elements, items, typed, _, _, prefix, width, first, many_slots, element, size, sized, flags, room, high,
                    row, kids,
                ):
                    match empties(a, v, items, waiting, good, bare, kids, line), slots_give(
                        a, m, v, start, slot_count(each, fixed, elements), items, waiting, a.live, head, start + slot_count(each, fixed, elements) * 8,
                        w, h, empty, pools, good, bare, line, row, kids, chain, counts, lambda b: Refl(), high, Refl(),
                    ):
                        case (Empties(_, good1, line1, bare1, none), Gives(k, next, ended, chain1, counts1, quiet)):
                            match lets_go_of(
                                w, h, all_dropped(a, v, items), k, with_one(open, v), placed(home, v, 17), empty, pools, v,
                                all_waiting(a, v, items, waiting), all_waiting(a, v, items, waiting), words, stride,
                                body_after(
                                    a.live, m, k, v, pools, words, stride, d, all_dropped(a, v, items).counts(v), quiet, typed, prefix, width,
                                    sized, counts1(v)(owner_lives(
                                        all_dropped(a, v, items), v, good1, line_single(all_dropped(a, v, items), v, all_waiting(a, v, items, waiting), line1)
                                    ))(line_apart(all_dropped(a, v, items), v, all_waiting(a, v, items, waiting), line1)), flags,
                                ), room_moves(m, k, v, words, quiet_block(a.live, m, k, quiet, v), room), branch(nat_eq_refl(v), Refl()),
                                owner_lives(
                                    all_dropped(a, v, items), v, good1, line_single(all_dropped(a, v, items), v, all_waiting(a, v, items, waiting), line1)
                                ), cong(lambda hit: hit or open(v), nat_eq_refl(v)),
                                nothing_named(all_dropped(a, v, items).edges, v, named(all_dropped(a, v, items).edges, v), Refl(), none), line1,
                                slots_shown(
                                    a, m, k, open, home, empty, pools, v, items, waiting, all_waiting(a, v, items, waiting), quiet, counts1, ready, kids,
                                    good1, bare1, line_single(all_dropped(a, v, items), v, all_waiting(a, v, items, waiting), line1), shown,
                                ),
                            ):
                                case LetsGo(keep, after, home2, gone, shown2, line2, firsts):
                                    return IsDone(
                                        items, keep, all_waiting(a, v, items, waiting), slot_count(each, fixed, elements), after, next, home2, kids, Refl(),
                                        lambda spare: trans(
                                            finds_slots(
                                                spare + suc(slot_count(each, fixed, elements)), w, h, m, empty, pools, v, head, d, start, fixed, each,
                                                elements, typed, first, many_slots, element, size,
                                            ), step(ended(spare), step(gone, Refl()))
                                        ), shown2, line2, chain_after(
                                            all_dropped(a, v, items), k, after, v, next, all_waiting(a, v, items, waiting), good1, line1, firsts, chain1
                                        ), filled_after(
                                            open, v, all_waiting(a, v, items, waiting),
                                            line_apart(all_dropped(a, v, items), v, all_waiting(a, v, items, waiting), line1),
                                            filled_all(open, a, v, items, waiting, kids, filled, settled(v)),
                                        ),
                                    )


# -- the next object of the list ---------------------------------------------

def taken(m: Memory, next: Nat) -> Memory:
    """The first object of the list has its count again."""
    return put(m, At(next, 0), 0, Count(nonneg(1)))


def takes_next(fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat, next: Nat, link: Word, word: Eq[m.heap(next)(0), word_cell(link)]) -> Eq[
    goes_on(fuel, w, h, m, empty, pools, Address(At(next, 0))), end_object(fuel, w, h, taken(m, next), empty, pools, Address(At(next, 0)), link)
]:
    return step(reads(m, m.heap(next)(0), word_cell(link), link, word, reads_back(m, link)), step(
        stores_word(m, next, 0, 0, Number(nonneg(1)), word_cell(link), word, takes_any(link)), Refl()
    ))


def past(b: Nat, next: Nat, rest: List[Nat], no: Eq[b == next, False], apart: Apart(b, rest), y: Nat, t: Member[y, Cons(next, rest)]) -> Eq[b == y, False]:
    match t:
        case First():
            return no
        case Later(below):
            return apart(y)(below)


def taken_count(
    a: Heap, m: Memory, next: Nat, rest: List[Nat], single: Single[a, next], counts: Counts(a, m, Cons(next, rest)), b: Nat, lives: Eq[a.live(b), True],
    apart: Apart(b, rest),
) -> Eq[taken(m, next).heap(b)(0), Count(nonneg(a.counts(b)))]:
    match look(b == next), single:
        case (Inl(yes), IsSingle(count, _, _)):
            match nat_eq_true(b, next, yes):
                case Refl():
                    return trans(put_here(m, next, Count(nonneg(1))), sym(cong(lambda n: Count(nonneg(n)), count)))
        case (Inr(no), _):
            return trans(put_elsewhere(m, next, Count(nonneg(1)), b, no), counts(b)(lives)(lambda y: lambda t: past(b, next, rest, no, apart, y, t)))


def taken_counts(a: Heap, m: Memory, next: Nat, rest: List[Nat], single: Single[a, next], counts: Counts(a, m, Cons(next, rest))) -> Counts(
    a, taken(m, next), rest
):
    return lambda b: lambda lives: lambda apart: taken_count(a, m, next, rest, single, counts, b, lives, apart)


def taken_shown(
    a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, next: Nat, rest: List[Nat], line: Line[a, Cons(next, rest)],
    shown: Showing[a, m, open, home, empty, pools, Cons(next, rest)],
) -> Showing[a, taken(m, next), open, home, empty, pools, rest]:
    match shown:
        case Shown(good, _, counts, _, _, _, _, _):
            return same_heap(
                a, m, taken(m, next), open, home, empty, pools, Cons(next, rest), rest, quiet_put(
                    a.live, m, m, next, Count(nonneg(1)), lambda b: lambda o: lambda _: Refl(), owner_lives(a, next, good, line_single(a, next, rest, line))
                ), taken_counts(a, m, next, rest, line_single(a, next, rest, line), counts), shown,
            )


def taken_chain(m: Memory, a: Heap, next: Nat, link: Word, rest: List[Nat], line: Line[a, Cons(next, rest)], chain: Chain[m, link, rest]) -> Chain[
    taken(m, next), link, rest
]:
    return chain_same(m, taken(m, next), link, rest, chain, lambda y: lambda t: put_elsewhere(
        m, next, Count(nonneg(1)), y, turned(next, y, line_apart(a, next, rest, line)(y)(t))
    ))


# -- the whole of it ---------------------------------------------------------

class Ending[w: World, h: Host, a: Heap, m: Memory, empty: Nat, pools: Nat, v: Nat, waiting: List[Nat], head: Word](Data):
    """The code comes to an end, and it is an end of the model."""


@dataclass(frozen=True)
class ItEnded[w: World, h: Host, a: Heap, m: Memory, empty: Nat, pools: Nat, v: Nat, waiting: List[Nat], head: Word](
    Ending[w, h, a, m, empty, pools, v, waiting, head]
):
    """``steps`` is enough fuel. More makes no difference."""
    then: Heap
    after: Memory
    steps: Nat
    open: Fn[Nat, Bool]
    home: Fn[Nat, Nat]
    ends: Ends[a, v, waiting, then]
    runs: Pi[Nat, lambda spare: Eq[end_object(spare + steps, w, h, m, empty, pools, Address(At(v, 0)), head), Done(after, Tt())]]
    shown: Showing[then, after, open, home, empty, pools, Nil()]


def fuel_for_one(spare: Nat, steps: Nat, count: Nat) -> Eq[spare + suc(steps + suc(count)), suc((spare + steps) + suc(count))]:
    return linear()


def fuel_for_rest(spare: Nat, steps: Nat, count: Nat) -> Eq[(spare + steps) + suc(count), (spare + suc(count)) + steps]:
    return linear()


def it_ends(
    fuel: Nat, w: World, h: Host, a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, waiting: List[Nat],
    head: Word, line: Line[a, Cons(v, waiting)], ready: Eq[open(v), False], filled: Filled(open, waiting), chain: Chain[m, head, waiting],
    shown: Showing[a, m, open, home, empty, pools, waiting], enough: Eq[many(a.edges) + many(waiting) < fuel, True],
) -> Ending[w, h, a, m, empty, pools, v, waiting, head]:
    """The loop of ``end``, for a heap of any shape and pools of any size."""
    match fuel:
        case 0:
            return absurd(no_steps(many(a.edges) + many(waiting), enough))
        case _:
            match one_object(w, h, a, m, open, home, empty, pools, v, waiting, head, line, ready, filled, chain, shown):
                case IsDone(items, keep, then, count, after, first, home2, slots, same, runs, shown2, line2, chain2, filled2):
                    match then, chain2:
                        case (Nil(), NobodyWaits()):
                            return ItEnded(
                                discarded(all_dropped(a, v, items), v, keep), after, suc(suc(count)), with_one(open, v), home2,
                                Last(items, keep, slots, same, Refl()), lambda spare: runs(spare), shown2,
                            )
                        case (Cons(next, rest), Waits(link, word, more)):
                            match it_ends(
                                fuel - 1, w, h, discarded(all_dropped(a, v, items), v, keep), taken(after, next), with_one(open, v), home2, empty, pools, next,
                                rest, link, line2, filled2(next)(First()), lambda y: lambda t: filled2(y)(Later(t)),
                                taken_chain(after, discarded(all_dropped(a, v, items), v, keep), next, link, rest, line2, more), taken_shown(
                                    discarded(all_dropped(a, v, items), v, keep), after, with_one(open, v), home2, empty, pools, next, rest, line2, shown2
                                ), less_left(
                                    fuel - 1, many(a.edges), many(all_dropped(a, v, items).edges), many(discarded(all_dropped(a, v, items), v, keep).edges),
                                    many(waiting), many(rest), enough, trans(
                                        cong(lambda left: many(all_dropped(a, v, items).edges) + many(left) <= many(a.edges) + many(waiting), sym(same)),
                                        slots_size(a, v, items, waiting, slots),
                                    ), discard_size(all_dropped(a, v, items), v, keep),
                                ),
                            ):
                                case ItEnded(last, done, steps, open3, home3, ends, more_runs, shown3):
                                    return ItEnded(
                                        last, done, suc(steps + suc(count)), open3, home3, Next(items, keep, next, rest, slots, same, ends),
                                        lambda spare: trans(
                                            cong(lambda n: end_object(n, w, h, m, empty, pools, Address(At(v, 0)), head), fuel_for_one(spare, steps, count)),
                                            trans(runs(spare + steps), trans(
                                                takes_next((spare + steps) + suc(count), w, h, after, empty, pools, next, link, word), trans(cong(
                                                    lambda n: end_object(n, w, h, taken(after, next), empty, pools, Address(At(next, 0)), link),
                                                    fuel_for_rest(spare, steps, count),
                                                ), more_runs(spare + suc(count)))
                                            )),
                                        ), shown3,
                                    )
