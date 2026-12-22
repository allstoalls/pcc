"""The loops of the whole-heap verdict, over the list of nodes, and of the subset verdict, over its records.

They do for each object what the loops of the recheck do for each object of a
batch. One lemma per loop says what happens at a node, and holds for both walks.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.collection import Member, or_left
from pcc.proof.collector_batch import (
    Subset, Turn, Whole, array_word, at, counts_after, flags_after, held_flag, held_step, inside_array, length, next_size,
    node_owner, own, own_count, past_array, reset, reset_frame, reset_scratch, subtract_all, turned,
)
from pcc.proof.collector_lists import (
    Owned, Pair_, Pairs, Stale, Unwritten, and_right_false, finds_record, node_at, rest_pairs,
)
from pcc.proof.collector_marking import Known, Knows
from pcc.proof.collector_progress import Grown, Settled, covered_stays, grown_same, grown_twice, room, room_shrinks, seen
from pcc.proof.collector_reach import Reach, fixed, mark_reachable_marks
from pcc.proof.collector_refinement import (
    Clear, Frame, Indexed, Layout, Ok, Ran, Reads, Scratched, branch, count_of, covered, look, names_of, one_if, otherwise,
    reads_count, reads_flags, reads_ptr, scratch_word, state_of, step, stores_count, stores_state, true_is_false, visits, without,
)
from pcc.proof.collector_seeds import (
    Seeded, Seeds, act, asks, fuel_left, fuel_room, fuel_same, leaves_twice, no_fuel_left, sees_twice, visit_node, visits_node, wanted,
)
from pcc.proof.collector_source import (
    pcc_gc_backend0_visit_subtract, recompute_reachability_loop1, recompute_reachability_loop2, recompute_reachability_loop3,
    recompute_subset_loop1, recompute_subset_loop2, recompute_subset_loop3, subset_node,
)
from pcc.proof.collector_verdict import held_flag_kept, listed
from pcc.proof.memory import (
    At, Bits, Cell, Count, Done, Flags, Link, Memory, Null, Out, Ptr, State, World, bind, flags_and, flags_or, flags_zero,
    is_null, load_i32, load_i64, load_ptr, put, store,
)
from pcc.proof.prelude import (
    Cons, Empty, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Or, Refl, Tt, Unit, absurd, cong, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, impossible, linear, nonneg, suc


# -- the first loop at one node ----------------------------------------------

def reset_node(m: Memory, node: Ptr, wrap: Fn[Flags, Flags], rest: Fn[Memory, Out[Unit]]) -> Out[Unit]:
    return bind(load_ptr(m, node, 0), lambda m: lambda o: bind(load_i32(m, node, 16), lambda m: lambda f: bind(
        Done(m, nonneg(1)) if held_flag(turned(Whole(), f)) else Done(m, nonneg(0)),
        lambda m: lambda held: bind(load_i64(m, o, 0), lambda m: lambda total: bind(
            store(m, node, 8, Count(total - held)), lambda m: lambda _: bind(
                store(m, node, 16, State(wrap(turned(Whole(), f)))), lambda m: lambda _: rest(m)
            )
        )),
    )))


def resets_node(
    m: Memory, n: Nat, u: Nat, f: Flags, old: Int, total: Nat, wrap: Fn[Flags, Flags], rest: Fn[Memory, Out[Unit]],
    owner: Eq[load_ptr(m, At(n, 0), 0), Done(m, At(u, 0))], scratch: Eq[m.heap(n)(8), Count(old)],
    state: Eq[m.heap(n)(16), State(f)], counted: Eq[m.heap(u)(0), Count(nonneg(total))],
) -> Eq[
    reset_node(m, At(n, 0), wrap, rest), rest(reset(m, n, own_count(total, f), wrap(turned(Whole(), f))))
]:
    return step(owner, step(reads_flags(m, At(n, 0), 16, f, state), step(
        trans(
            held_step(m, held_flag(turned(Whole(), f))), cong(lambda b: Done(m, one_if(b)), held_flag_kept(Whole(), f))
        ),
        step(reads_count(m, At(u, 0), 0, nonneg(total), counted), step(
            stores_count(m, At(n, 0), 8, old, own_count(total, f), scratch),
            step(
                stores_state(
                    put(m, At(n, 0), 8, Count(own_count(total, f))), At(n, 0), 16, f, wrap(turned(Whole(), f)), state
                ),
                Refl(),
            ),
        )),
    )))


# -- the third loop at one node ----------------------------------------------

class Sown[
    k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], before: Memory, left: Fn[Nat, Int],
    f: Fn[Nat, Flags], u: Nat, out: Out[Unit],
](Data):
    """``out`` is a normal end; ``u`` is marked if it is wanted, and new marks are closed."""


@dataclass(frozen=True)
class Sow[
    k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], before: Memory, left: Fn[Nat, Int],
    f: Fn[Nat, Flags], u: Nat, out: Out[Unit],
](Sown[k, active, refs, total, before, left, f, u, out]):
    after: Memory
    g: Fn[Nat, Flags]
    ended: Eq[out, Done(after, Tt())]
    scratch: Scratched[k, active, g, after, left]
    frame: Frame(k, before, after)
    grown: Grown(f, g)
    leaves: Pi[Nat, lambda v: Fn[Eq[seen(g(v)), True], Or[Eq[seen(f(v)), True], Settled(k, active, refs, g, v)]]]
    sees: Fn[Eq[covered(k, active, f, u), True], Eq[wanted(left(u), total(u), f(u)), True], Eq[seen(g(u)), True]]


def sows(
    fuel: Nat, w: World, k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], every: List[Nat], total: Fn[Nat, Nat],
    before: Memory, left: Fn[Nat, Int], m: Memory, f: Fn[Nat, Flags], u: Nat, index: Indexed[w, k],
    reads: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Reads[k, before, w.slots_of(At(v, 0)), refs(v)]]],
    members: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Member[v, every]]], clear: Clear(k, before),
    scratch: Scratched[k, active, f, m, left], frame: Frame(k, before, m),
    enough: Eq[room(k, active, f, every) < fuel, True],
) -> Sown[
    k, active, refs, total, before, left, f, u, act(fuel, w, m, At(u, 0), wanted(left(u), total(u), f(u))),
]:
    match look(wanted(left(u), total(u), f(u))):
        case Inr(skip):
            return Sow(
                m, f, otherwise(skip, Refl()), scratch, frame, grown_same(f), lambda v: lambda e: Inl(e),
                lambda _: lambda yes: absurd(true_is_false(wanted(left(u), total(u), f(u)), yes, skip)),
            )
        case Inl(go):
            match mark_reachable_marks(
                fuel, w, k, active, refs, every, before, left, m, f, u, Knows(index, reads, members, clear), scratch, frame, enough,
            ):
                case Reach(after, g, ended, scratch1, frame1, grown, leaves, sees):
                    return Sow(
                        after, g, branch(go, step(ended, Refl())), scratch1, frame1, grown, leaves,
                        lambda cover: lambda _: sees(cover),
                    )


# -- the list of all nodes ---------------------------------------------------

class Line[
    w: World, k: Layout, m: Memory, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], p: Ptr, items: List[Maybe[Nat]],
](Data):
    """The nodes from ``p`` on. Each has its object."""


@dataclass(frozen=True)
class LineEnd[w: World, k: Layout, m: Memory, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat]](
    Line[w, k, m, refs, total, Null(), Nil()]
):
    pass


@dataclass(frozen=True)
class LineNode[
    w: World, k: Layout, m: Memory, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], u: Nat, rest: List[Maybe[Nat]],
](Line[w, k, m, refs, total, At(k.node(u), 0), Cons(Just(u), rest)]):
    known: Eq[k.tracked(u), True]
    owner: Eq[m.heap(k.node(u))(0), Link(At(u, 0))]
    plain: Eq[k.is_node(u), False]
    counted: Eq[m.heap(u)(0), Count(nonneg(total(u)))]
    slots: Reads[k, m, w.slots_of(At(u, 0)), refs(u)]
    next: Ptr
    link: Eq[m.heap(k.node(u))(32), Link(next)]
    more: Line[w, k, m, refs, total, next, rest]


def next_node(k: Layout, before: Memory, m: Memory, frame: Frame(k, before, m), n: Nat, next: Ptr, link: Eq[
    before.heap(n)(32), Link(next)
]) -> Eq[load_ptr(m, At(n, 0), 32), Done(m, next)]:
    return reads_ptr(m, At(n, 0), 32, next, trans(
        frame(n)(32)(and_right_false(k.is_node(n), scratch_word(32), Refl())), link
    ))


def counts_line(
    w: World, k: Layout, active: Flags, flags: Fn[Nat, Flags], before: Memory, m: Memory, left: Fn[Nat, Int],
    refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], p: Ptr, items: List[Maybe[Nat]], spare: Nat, index: Indexed[w, k],
    line: Line[w, k, before, refs, total, p, items], scratch: Scratched[k, active, flags, m, left], frame: Frame(k, before, m),
) -> Ran[
    k, active, flags_after(Whole(), flags, items), before, counts_after(Whole(), flags, total, left, items),
    recompute_reachability_loop1(spare + suc(length(items)), w, m, p),
]:
    match items, line:
        case (Nil(), LineEnd()):
            return Ok(m, Refl(), scratch, frame)
        case (Cons(Just(u), rest), LineNode(known, owner, plain, counted, _, next, link, more)):
            match counts_line(
                w, k, active, at(u, turned(Whole(), flags(u)), flags), before,
                reset(m, k.node(u), own_count(total(u), flags(u)), turned(Whole(), flags(u))),
                at(u, own_count(total(u), flags(u)), left), refs, total, next, rest, spare, index, more,
                reset_scratch(
                    w, k, active, flags, m, left, u, own_count(total(u), flags(u)), turned(Whole(), flags(u)), index,
                    scratch, known,
                ),
                lambda b: lambda o: lambda e: reset_frame(
                    w, k, before, m, u, own_count(total(u), flags(u)), turned(Whole(), flags(u)), index, known, frame, b, o, e,
                ),
            ):
                case Ok(after, ended, last, whole):
                    return Ok(after, trans(
                        resets_node(
                            m, k.node(u), u, flags(u), left(u), total(u), lambda f: f,
                            lambda m: bind(
                                load_ptr(m, At(k.node(u), 0), 32),
                                lambda m: lambda q: recompute_reachability_loop1(spare + suc(length(rest)), w, m, q),
                            ),
                            own(k, before, m, frame, u, owner), count_of(scratch, u, known), state_of(scratch, u, known),
                            trans(array_word(k, before, m, frame, u, 0, plain), counted),
                        ),
                        step(
                            next_node(
                                k, before, reset(m, k.node(u), own_count(total(u), flags(u)), turned(Whole(), flags(u))),
                                lambda b: lambda o: lambda e: reset_frame(
                                    w, k, before, m, u, own_count(total(u), flags(u)), turned(Whole(), flags(u)), index, known,
                                    frame, b, o, e,
                                ),
                                k.node(u), next, link,
                            ),
                            ended,
                        ),
                    ), last, whole)


def subtracts_line(
    w: World, k: Layout, active: Flags, flags: Fn[Nat, Flags], before: Memory, m: Memory, left: Fn[Nat, Int],
    refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], p: Ptr, items: List[Maybe[Nat]], spare: Nat, index: Indexed[w, k],
    line: Line[w, k, before, refs, total, p, items], scratch: Scratched[k, active, flags, m, left], frame: Frame(k, before, m),
) -> Ran[
    k, active, flags, before, subtract_all(k, active, flags, refs, left, items),
    recompute_reachability_loop2(spare + suc(length(items)), w, m, p),
]:
    match items, line:
        case (Nil(), LineEnd()):
            return Ok(m, Refl(), scratch, frame)
        case (Cons(Just(u), rest), LineNode(known, owner, plain, counted, slots, next, link, more)):
            match visits(
                w, k, active, flags, before, m, left, w.slots_of(At(u, 0)), refs(u), index, slots, scratch, frame,
            ):
                case Ok(middle, visited, fresh, partly):
                    match subtracts_line(
                        w, k, active, flags, before, middle, without(k, active, flags, left, refs(u)), refs, total, next, rest,
                        spare, index, more, fresh, partly,
                    ):
                        case Ok(after, ended, last, whole):
                            return Ok(after, step(own(k, before, m, frame, u, owner), step(
                                step(visited, Refl()),
                                step(next_node(k, before, middle, partly, k.node(u), next, link), ended),
                            )), last, whole)


def seeds_line(
    fuel: Nat, w: World, k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], every: List[Nat], total: Fn[Nat, Nat],
    before: Memory, left: Fn[Nat, Int], m: Memory, f: Fn[Nat, Flags], p: Ptr, items: List[Maybe[Nat]], index: Indexed[w, k],
    reads: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Reads[k, before, w.slots_of(At(v, 0)), refs(v)]]],
    members: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Member[v, every]]], clear: Clear(k, before),
    line: Line[w, k, before, refs, total, p, items], scratch: Scratched[k, active, f, m, left], frame: Frame(k, before, m),
    enough: Eq[room(k, active, f, every) + length(items) < fuel, True],
) -> Seeded[k, active, refs, total, before, left, f, items, recompute_reachability_loop3(fuel, w, m, p)]:
    match fuel, items, line:
        case (0, _, _):
            return absurd(no_fuel_left(room(k, active, f, every) + length(items), enough))
        case (_, Nil(), LineEnd()):
            return Seeds(
                m, f, Refl(), scratch, frame, grown_same(f), lambda v: lambda e: Inl(e),
                lambda v: lambda here: lambda _: lambda _: absurd(true_is_false(False, here, Refl())),
            )
        case (_, Cons(Just(u), rest), LineNode(known, owner, plain, counted, _, next, link, more)):
            match sows(
                fuel, w, k, active, refs, every, total, before, left, m, f, u, index, reads, members, clear, scratch, frame,
                fuel_room(room(k, active, f, every), suc(length(rest)), fuel, enough),
            ):
                case Sow(middle, h, ended1, scratch1, frame1, grown1, leaves1, sees1):
                    match seeds_line(
                        fuel - 1, w, k, active, refs, every, total, before, left, middle, h, next, rest, index, reads, members,
                        clear, more, scratch1, frame1,
                        fuel_left(
                            room(k, active, h, every), room(k, active, f, every), length(rest), fuel - 1,
                            room_shrinks(k, active, f, h, grown1, every), enough,
                        ),
                    ):
                        case Seeds(after, g, ended, last, whole, grown, leaves, sees):
                            return Seeds(
                                after, g,
                                step(own(k, before, m, frame, u, owner), step(
                                    reads_count(m, At(k.node(u), 0), 8, left(u), count_of(scratch, u, known)),
                                    step(
                                        asks(
                                            m, k.node(u), u, left(u), total(u), f(u), state_of(scratch, u, known),
                                            trans(array_word(k, before, m, frame, u, 0, plain), counted),
                                        ),
                                        step(ended1, step(next_node(k, before, middle, frame1, k.node(u), next, link), ended)),
                                    ),
                                )),
                                last, whole, grown_twice(f, h, g, grown1, grown),
                                lambda v: lambda e: leaves_twice(k, active, refs, f, h, g, v, grown, leaves1(v), leaves(v)(e)),
                                lambda v: lambda here: lambda cover: lambda want: sees_twice(
                                    k, active, total, left, f, h, g, u, rest, v, grown1, grown, here, cover, want, sees1, sees(v),
                                ),
                            )


# -- the subset's records ----------------------------------------------------

class Details[w: World, k: Layout, m: Memory, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], items: List[Maybe[Nat]]](Data):
    """The count and the slots of each object among ``items``."""


@dataclass(frozen=True)
class NoDetail[w: World, k: Layout, m: Memory, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat]](
    Details[w, k, m, refs, total, Nil()]
):
    pass


@dataclass(frozen=True)
class NoObjectThere[
    w: World, k: Layout, m: Memory, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], rest: List[Maybe[Nat]],
](Details[w, k, m, refs, total, Cons(Nothing(), rest)]):
    more: Details[w, k, m, refs, total, rest]


@dataclass(frozen=True)
class Detail[
    w: World, k: Layout, m: Memory, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], u: Nat, rest: List[Maybe[Nat]],
](Details[w, k, m, refs, total, Cons(Just(u), rest)]):
    plain: Eq[k.is_node(u), False]
    counted: Eq[m.heap(u)(0), Count(nonneg(total(u)))]
    slots: Reads[k, m, w.slots_of(At(u, 0)), refs(u)]
    more: Details[w, k, m, refs, total, rest]


def framed(k: Layout, before: Memory, m: Memory, frame: Frame(k, before, m)) -> Unwritten(k, before, m):
    return lambda b: lambda o: lambda c: lambda apart: lambda _: lambda word: trans(frame(b)(o)(apart), word)


def finds(
    w: World, k: Layout, active: Flags, flags: Fn[Nat, Flags], before: Memory, m: Memory, left: Fn[Nat, Int],
    pins: Fn[Nat, Flags], b: Nat, o: Nat, i: Nat, first: Maybe[Nat], rest: List[Maybe[Nat]], index: Indexed[w, k],
    pairs: Eq[k.words(2), Link(At(b, o))], records: Pairs[w, k, before, pins, b, o, i, Cons(first, rest)],
    scratch: Scratched[k, active, flags, m, left], frame: Frame(k, before, m),
) -> Eq[subset_node(w, m, nonneg(i)), Done(m, node_at(k, first))]:
    return finds_record(
        w, k, before, m, pins, index, framed(k, before, m, frame), names_of(scratch), b, o, i, first, rest, pairs, records,
    )


def counts_pairs(
    w: World, k: Layout, active: Flags, flags: Fn[Nat, Flags], before: Memory, m: Memory, left: Fn[Nat, Int],
    refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], pins: Fn[Nat, Flags], b: Nat, o: Nat, i: Nat, n: Nat,
    items: List[Maybe[Nat]], spare: Nat, index: Indexed[w, k], pairs: Eq[k.words(2), Link(At(b, o))],
    records: Pairs[w, k, before, pins, b, o, i, items], details: Details[w, k, before, refs, total, items],
    scratch: Scratched[k, active, flags, m, left], frame: Frame(k, before, m), size: Eq[n, i + length(items)],
) -> Ran[
    k, active, flags_after(Subset(), flags, items), before, counts_after(Subset(), flags, total, left, items),
    recompute_subset_loop1(spare + suc(length(items)), w, m, nonneg(n), nonneg(i)),
]:
    match items, details, records:
        case (Nil(), NoDetail(), _):
            return Ok(m, otherwise(past_array(i, n, size), Refl()), scratch, frame)
        case (Cons(Nothing(), rest), NoObjectThere(others), _):
            match counts_pairs(
                w, k, active, flags, before, m, left, refs, total, pins, b, o, suc(i), n, rest, spare, index, pairs,
                rest_pairs(records), others, scratch, frame, next_size(i, n, length(rest), size),
            ):
                case Ok(after, ended, last, whole):
                    return Ok(after, branch(inside_array(i, n, length(rest), size), step(
                        finds(w, k, active, flags, before, m, left, pins, b, o, i, Nothing(), rest, index, pairs, records, scratch, frame),
                        ended,
                    )), last, whole)
        case (Cons(Just(u), rest), Detail(plain, counted, _, others), Pair_(known, _, _, _, owner, _, more)):
            match counts_pairs(
                w, k, active, at(u, turned(Subset(), flags(u)), flags), before,
                reset(m, k.node(u), own_count(total(u), flags(u)), turned(Subset(), flags(u))),
                at(u, own_count(total(u), flags(u)), left), refs, total, pins, b, o, suc(i), n, rest, spare, index, pairs, more,
                others,
                reset_scratch(
                    w, k, active, flags, m, left, u, own_count(total(u), flags(u)), turned(Subset(), flags(u)), index,
                    scratch, known,
                ),
                lambda b: lambda o: lambda e: reset_frame(
                    w, k, before, m, u, own_count(total(u), flags(u)), turned(Subset(), flags(u)), index, known, frame, b, o, e,
                ),
                next_size(i, n, length(rest), size),
            ):
                case Ok(after, ended, last, whole):
                    return Ok(after, branch(inside_array(i, n, length(rest), size), step(
                        finds(w, k, active, flags, before, m, left, pins, b, o, i, Just(u), rest, index, pairs, records, scratch, frame),
                        step(
                            resets_node(
                                m, k.node(u), u, flags(u), left(u), total(u),
                                lambda f: flags_or(Bits(False, False, True, False, False, False, False), f),
                                lambda m: Done(m, Tt()),
                                own(k, before, m, frame, u, owner), count_of(scratch, u, known), state_of(scratch, u, known),
                                trans(array_word(k, before, m, frame, u, 0, plain), counted),
                            ),
                            ended,
                        ),
                    )), last, whole)


def subtracts_pairs(
    w: World, k: Layout, active: Flags, flags: Fn[Nat, Flags], before: Memory, m: Memory, left: Fn[Nat, Int],
    refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], pins: Fn[Nat, Flags], b: Nat, o: Nat, i: Nat, n: Nat,
    items: List[Maybe[Nat]], spare: Nat, index: Indexed[w, k], pairs: Eq[k.words(2), Link(At(b, o))],
    records: Pairs[w, k, before, pins, b, o, i, items], details: Details[w, k, before, refs, total, items],
    scratch: Scratched[k, active, flags, m, left], frame: Frame(k, before, m), size: Eq[n, i + length(items)],
) -> Ran[
    k, active, flags, before, subtract_all(k, active, flags, refs, left, items),
    recompute_subset_loop2(spare + suc(length(items)), w, m, nonneg(n), nonneg(i)),
]:
    match items, details, records:
        case (Nil(), NoDetail(), _):
            return Ok(m, otherwise(past_array(i, n, size), Refl()), scratch, frame)
        case (Cons(Nothing(), rest), NoObjectThere(others), _):
            match subtracts_pairs(
                w, k, active, flags, before, m, left, refs, total, pins, b, o, suc(i), n, rest, spare, index, pairs,
                rest_pairs(records), others, scratch, frame, next_size(i, n, length(rest), size),
            ):
                case Ok(after, ended, last, whole):
                    return Ok(after, branch(inside_array(i, n, length(rest), size), step(
                        finds(w, k, active, flags, before, m, left, pins, b, o, i, Nothing(), rest, index, pairs, records, scratch, frame),
                        ended,
                    )), last, whole)
        case (Cons(Just(u), rest), Detail(plain, counted, slots, others), Pair_(known, _, _, _, owner, _, more)):
            match visits(
                w, k, active, flags, before, m, left, w.slots_of(At(u, 0)), refs(u), index, slots, scratch, frame,
            ):
                case Ok(middle, visited, fresh, partly):
                    match subtracts_pairs(
                        w, k, active, flags, before, middle, without(k, active, flags, left, refs(u)), refs, total, pins, b, o,
                        suc(i), n, rest, spare, index, pairs, more, others, fresh, partly, next_size(i, n, length(rest), size),
                    ):
                        case Ok(after, ended, last, whole):
                            return Ok(after, branch(inside_array(i, n, length(rest), size), step(
                                finds(
                                    w, k, active, flags, before, m, left, pins, b, o, i, Just(u), rest, index, pairs, records,
                                    scratch, frame,
                                ),
                                step(step(own(k, before, m, frame, u, owner), step(step(visited, Refl()), Refl())), ended),
                            )), last, whole)


def seeds_pairs(
    fuel: Nat, w: World, k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], every: List[Nat], total: Fn[Nat, Nat],
    before: Memory, left: Fn[Nat, Int], m: Memory, f: Fn[Nat, Flags], pins: Fn[Nat, Flags], b: Nat, o: Nat, i: Nat, n: Nat,
    items: List[Maybe[Nat]], index: Indexed[w, k], pairs: Eq[k.words(2), Link(At(b, o))],
    reads: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Reads[k, before, w.slots_of(At(v, 0)), refs(v)]]],
    members: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Member[v, every]]], clear: Clear(k, before),
    records: Pairs[w, k, before, pins, b, o, i, items], details: Details[w, k, before, refs, total, items],
    scratch: Scratched[k, active, f, m, left], frame: Frame(k, before, m), size: Eq[n, i + length(items)],
    enough: Eq[room(k, active, f, every) + length(items) < fuel, True],
) -> Seeded[k, active, refs, total, before, left, f, items, recompute_subset_loop3(fuel, w, m, nonneg(n), nonneg(i))]:
    match fuel, items, details, records:
        case (0, _, _, _):
            return absurd(no_fuel_left(room(k, active, f, every) + length(items), enough))
        case (_, Nil(), NoDetail(), _):
            return Seeds(
                m, f, otherwise(past_array(i, n, size), Refl()), scratch, frame, grown_same(f), lambda v: lambda e: Inl(e),
                lambda v: lambda here: lambda _: lambda _: absurd(true_is_false(False, here, Refl())),
            )
        case (_, Cons(Nothing(), rest), NoObjectThere(others), _):
            match seeds_pairs(
                fuel - 1, w, k, active, refs, every, total, before, left, m, f, pins, b, o, suc(i), n, rest, index, pairs, reads,
                members, clear, rest_pairs(records), others, scratch, frame, next_size(i, n, length(rest), size),
                fuel_same(room(k, active, f, every), length(rest), fuel - 1, enough),
            ):
                case Seeds(after, g, ended, last, whole, grown, leaves, sees):
                    return Seeds(after, g, branch(inside_array(i, n, length(rest), size), step(
                        finds(w, k, active, f, before, m, left, pins, b, o, i, Nothing(), rest, index, pairs, records, scratch, frame),
                        ended,
                    )), last, whole, grown, leaves, sees)
        case (_, Cons(Just(u), rest), Detail(plain, counted, _, others), Pair_(known, _, _, _, owner, _, more)):
            match sows(
                fuel, w, k, active, refs, every, total, before, left, m, f, u, index, reads, members, clear, scratch, frame,
                fuel_room(room(k, active, f, every), suc(length(rest)), fuel, enough),
            ):
                case Sow(middle, h, ended1, scratch1, frame1, grown1, leaves1, sees1):
                    match seeds_pairs(
                        fuel - 1, w, k, active, refs, every, total, before, left, middle, h, pins, b, o, suc(i), n, rest, index,
                        pairs, reads, members, clear, more, others, scratch1, frame1, next_size(i, n, length(rest), size),
                        fuel_left(
                            room(k, active, h, every), room(k, active, f, every), length(rest), fuel - 1,
                            room_shrinks(k, active, f, h, grown1, every), enough,
                        ),
                    ):
                        case Seeds(after, g, ended, last, whole, grown, leaves, sees):
                            return Seeds(
                                after, g,
                                branch(inside_array(i, n, length(rest), size), step(
                                    finds(
                                        w, k, active, f, before, m, left, pins, b, o, i, Just(u), rest, index, pairs, records,
                                        scratch, frame,
                                    ),
                                    step(
                                        visits_node(
                                            fuel, w, m, k.node(u), u, left(u), total(u), f(u),
                                            wanted(left(u), total(u), f(u)), middle, own(k, before, m, frame, u, owner),
                                            count_of(scratch, u, known), state_of(scratch, u, known),
                                            trans(array_word(k, before, m, frame, u, 0, plain), counted), Refl(), ended1,
                                        ),
                                        ended,
                                    ),
                                )),
                                last, whole, grown_twice(f, h, g, grown1, grown),
                                lambda v: lambda e: leaves_twice(k, active, refs, f, h, g, v, grown, leaves1(v), leaves(v)(e)),
                                lambda v: lambda here: lambda cover: lambda want: sees_twice(
                                    k, active, total, left, f, h, g, u, rest, v, grown1, grown, here, cover, want, sees1, sees(v),
                                ),
                            )
