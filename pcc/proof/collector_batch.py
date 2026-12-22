"""The runtime's recheck of a batch computes the model's residual counts."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_of_eq, nat_eq_true, suc_add
from pcc.proof.collector_refinement import (
    Frame, Indexed, Layout, Ok, Ran, Reads, Scratch, Scratched, alone, and_false, and_left_false, apart_from, bor_left,
    branch, clear_of, count_of, differ, distinct, limit_of, look, missed, names_of, node_low, not_a_node, one_if, or_right, otherwise,
    reads_count, reads_flags, reads_ptr, scratch_word, single_of, state_of, step, stores_count, stores_state, subset_of, visits, without,
)
from pcc.proof.collector_source import recheck_batch_loop1, recheck_batch_loop2
from pcc.proof.memory import (
    At, Bits, Cell, Count, Done, Flags, Gone, Link, Memory, Null, State, World, flags_and, flags_or, flags_zero, load_ptr, put,
)
from pcc.proof.prelude import (
    Cons, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Refl, cong, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Type, linear, nonneg, suc


def length(items: List[Maybe[Nat]]) -> Nat:
    match items:
        case Nil():
            return 0
        case Cons(_, rest):
            return suc(length(rest))


class Entries[
    w: World, k: Layout, m: Memory, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], array: Nat, base: Nat,
    i: Nat, items: List[Maybe[Nat]],
](Data):
    """The array of nodes from index ``i`` on, and the object of each entry."""


@dataclass(frozen=True)
class End[
    w: World, k: Layout, m: Memory, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], array: Nat, base: Nat, i: Nat,
](Entries[w, k, m, refs, total, array, base, i, Nil()]):
    pass


@dataclass(frozen=True)
class Object[
    w: World, k: Layout, m: Memory, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], array: Nat, base: Nat,
    i: Nat, u: Nat, rest: List[Maybe[Nat]],
](Entries[w, k, m, refs, total, array, base, i, Cons(Just(u), rest)]):
    known: Eq[k.tracked(u), True]
    word: Eq[m.heap(array)(base + i * 8), Link(At(k.node(u), 0))]
    owner: Eq[m.heap(k.node(u))(0), Link(At(u, 0))]
    plain: Eq[k.is_node(u), False]
    counted: Eq[m.heap(u)(0), Count(nonneg(total(u)))]
    slots: Reads[k, m, w.slots_of(At(u, 0)), refs(u)]
    more: Entries[w, k, m, refs, total, array, base, suc(i), rest]


@dataclass(frozen=True)
class Blank[
    w: World, k: Layout, m: Memory, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], array: Nat, base: Nat,
    i: Nat, rest: List[Maybe[Nat]],
](Entries[w, k, m, refs, total, array, base, i, Cons(Nothing(), rest)]):
    word: Eq[m.heap(array)(base + i * 8), Link(Null())]
    more: Entries[w, k, m, refs, total, array, base, suc(i), rest]


@dataclass(frozen=True)
class Cleared[
    w: World, k: Layout, m: Memory, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], array: Nat, base: Nat,
    i: Nat, rest: List[Maybe[Nat]],
](Entries[w, k, m, refs, total, array, base, i, Cons(Nothing(), rest)]):
    """A node whose object is gone."""
    n: Nat
    word: Eq[m.heap(array)(base + i * 8), Link(At(n, 0))]
    empty: Eq[m.heap(n)(0), Link(Null())]
    more: Entries[w, k, m, refs, total, array, base, suc(i), rest]


def subtract_all(
    k: Layout, active: Flags, flags: Fn[Nat, Flags], refs: Fn[Nat, List[Nat]], left: Fn[Nat, Int],
    items: List[Maybe[Nat]],
) -> Fn[Nat, Int]:
    match items:
        case Nil():
            return left
        case Cons(Nothing(), rest):
            return subtract_all(k, active, flags, refs, left, rest)
        case Cons(Just(u), rest):
            return subtract_all(k, active, flags, refs, without(k, active, flags, left, refs(u)), rest)


def inside_array(i: Nat, n: Nat, more: Nat, size: Eq[n, i + suc(more)]) -> Eq[i < n, True]:
    return linear(size)


def past_array(i: Nat, n: Nat, size: Eq[n, i + 0]) -> Eq[i < n, False]:
    return linear(size)


def next_size(i: Nat, n: Nat, more: Nat, size: Eq[n, i + suc(more)]) -> Eq[n, suc(i) + more]:
    return trans(size, sym(suc_add(i, more)))


def array_word(k: Layout, before: Memory, m: Memory, frame: Frame(k, before, m), b: Nat, o: Nat, apart: Eq[
    k.is_node(b), False
]) -> Eq[m.heap(b)(o), before.heap(b)(o)]:
    return frame(b)(o)(and_left_false(k.is_node(b), scratch_word(o), apart))


def node_owner(k: Layout, before: Memory, m: Memory, frame: Frame(k, before, m), b: Nat) -> Eq[
    m.heap(b)(0), before.heap(b)(0)
]:
    return frame(b)(0)(and_false(k.is_node(b)))


def own(
    k: Layout, before: Memory, m: Memory, frame: Frame(k, before, m), u: Nat,
    owner: Eq[before.heap(k.node(u))(0), Link(At(u, 0))],
) -> Eq[load_ptr(m, At(k.node(u), 0), 0), Done(m, At(u, 0))]:
    return reads_ptr(m, At(k.node(u), 0), 0, At(u, 0), trans(node_owner(k, before, m, frame, k.node(u)), owner))


def subtracts_batch(
    w: World, k: Layout, active: Flags, flags: Fn[Nat, Flags], before: Memory, m: Memory, left: Fn[Nat, Int],
    refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], array: Nat, base: Nat, i: Nat, n: Nat,
    items: List[Maybe[Nat]], spare: Nat, index: Indexed[w, k],
    entries: Entries[w, k, before, refs, total, array, base, i, items],
    scratch: Scratched[k, active, flags, m, left], frame: Frame(k, before, m),
    apart: Eq[k.is_node(array), False], size: Eq[n, i + length(items)],
) -> Ran[
    k, active, flags, before, subtract_all(k, active, flags, refs, left, items),
    recheck_batch_loop2(spare + suc(length(items)), w, m, At(array, base), nonneg(n), nonneg(i)),
]:
    """The second loop subtracts the references of each object of the batch once."""
    match items, entries:
        case (Nil(), End()):
            return Ok(m, otherwise(past_array(i, n, size), Refl()), scratch, frame)
        case (Cons(Nothing(), rest), Blank(word, more)):
            match subtracts_batch(
                w, k, active, flags, before, m, left, refs, total, array, base, suc(i), n, rest, spare, index, more,
                scratch, frame, apart, next_size(i, n, length(rest), size),
            ):
                case Ok(after, ended, last, whole):
                    return Ok(after, branch(inside_array(i, n, length(rest), size), step(
                        reads_ptr(m, At(array, base + i * 8), 0, Null(), trans(
                            array_word(k, before, m, frame, array, base + i * 8, apart), word
                        )),
                        ended,
                    )), last, whole)
        case (Cons(Nothing(), rest), Cleared(b, word, empty, more)):
            match subtracts_batch(
                w, k, active, flags, before, m, left, refs, total, array, base, suc(i), n, rest, spare, index, more,
                scratch, frame, apart, next_size(i, n, length(rest), size),
            ):
                case Ok(after, ended, last, whole):
                    return Ok(after, branch(inside_array(i, n, length(rest), size), step(
                        reads_ptr(m, At(array, base + i * 8), 0, At(b, 0), trans(
                            array_word(k, before, m, frame, array, base + i * 8, apart), word
                        )),
                        step(
                            step(reads_ptr(m, At(b, 0), 0, Null(), trans(node_owner(k, before, m, frame, b), empty)), Refl()),
                            ended,
                        ),
                    )), last, whole)
        case (Cons(Just(u), rest), Object(known, word, owner, plain, counted, slots, more)):
            match visits(
                w, k, active, flags, before, m, left, w.slots_of(At(u, 0)), refs(u), index, slots, scratch, frame,
            ):
                case Ok(middle, visited, fresh, partly):
                    match subtracts_batch(
                        w, k, active, flags, before, middle, without(k, active, flags, left, refs(u)), refs, total,
                        array, base, suc(i), n, rest, spare, index, more, fresh, partly, apart,
                        next_size(i, n, length(rest), size),
                    ):
                        case Ok(after, ended, last, whole):
                            return Ok(after, branch(inside_array(i, n, length(rest), size), step(
                                reads_ptr(m, At(array, base + i * 8), 0, At(k.node(u), 0), trans(
                                    array_word(k, before, m, frame, array, base + i * 8, apart), word
                                )),
                                step(
                                    step(own(k, before, m, frame, u, owner), Refl()),
                                    step(
                                        step(own(k, before, m, frame, u, owner), step(step(visited, Refl()), Refl())),
                                        ended,
                                    ),
                                ),
                            )), last, whole)


# -- the first loop: counts without the collector's hold ---------------------

def held_flag(f: Flags) -> Bool:
    return not flags_zero(flags_and(f, Bits(False, False, False, False, False, True, False)))


class Turn(Data):
    """Which of the three passes computes the counts. Each leaves other flags in a node."""


@dataclass(frozen=True)
class Recheck(Turn):
    """Of a batch: candidate, finalized and held stay."""


@dataclass(frozen=True)
class Whole(Turn):
    """Of every node: finalized and held stay."""


@dataclass(frozen=True)
class Subset(Turn):
    """Of the recorded nodes, which this also makes the candidates."""


def turned(t: Turn, f: Flags) -> Flags:
    match t:
        case Recheck():
            return flags_and(f, Bits(False, False, True, True, False, True, False))
        case Whole():
            return flags_and(f, Bits(False, False, False, True, False, True, False))
        case Subset():
            return flags_or(
                Bits(False, False, True, False, False, False, False),
                flags_and(f, Bits(False, False, False, True, False, True, False)),
            )


def own_count(total: Nat, f: Flags) -> Int:
    return nonneg(total) - one_if(held_flag(f))


def at[A: Type](u: Nat, x: A, f: Fn[Nat, A]) -> Fn[Nat, A]:
    return lambda v: x if v == u else f(v)


def flags_after(t: Turn, flags: Fn[Nat, Flags], items: List[Maybe[Nat]]) -> Fn[Nat, Flags]:
    match items:
        case Nil():
            return flags
        case Cons(Nothing(), rest):
            return flags_after(t, flags, rest)
        case Cons(Just(u), rest):
            return flags_after(t, at(u, turned(t, flags(u)), flags), rest)


def counts_after(
    t: Turn, flags: Fn[Nat, Flags], total: Fn[Nat, Nat], left: Fn[Nat, Int], items: List[Maybe[Nat]],
) -> Fn[Nat, Int]:
    match items:
        case Nil():
            return left
        case Cons(Nothing(), rest):
            return counts_after(t, flags, total, left, rest)
        case Cons(Just(u), rest):
            return counts_after(
                t, at(u, turned(t, flags(u)), flags), total, at(u, own_count(total(u), flags(u)), left), rest
            )


def reset(m: Memory, n: Nat, count: Int, f: Flags) -> Memory:
    return put(put(m, At(n, 0), 8, Count(count)), At(n, 0), 16, State(f))


def held_step(m: Memory, held: Bool) -> Eq[
    Done(m, nonneg(1)) if held else Done(m, nonneg(0)), Done(m, one_if(held))
]:
    match held:
        case True:
            return Refl()
        case False:
            return Refl()


def pick_count(b: Bool, x: Int, y: Int, old: Cell, e: Eq[old, Count(y)]) -> Eq[
    Count(x) if b else old, Count(x if b else y)
]:
    match b:
        case True:
            return Refl()
        case False:
            return e


def pick_state(b: Bool, x: Flags, y: Flags, old: Cell, e: Eq[old, State(y)]) -> Eq[
    State(x) if b else old, State(x if b else y)
]:
    match b:
        case True:
            return Refl()
        case False:
            return e


def same_node(w: World, k: Layout, u: Nat, v: Nat, index: Indexed[w, k], tu: Eq[k.tracked(u), True], tv: Eq[
    k.tracked(v), True
]) -> Eq[k.node(v) == k.node(u), v == u]:
    match look(v == u):
        case Inl(same):
            return trans(
                nat_eq_of_eq(k.node(v), k.node(u), cong(lambda x: k.node(x), nat_eq_true(v, u, same))), sym(same)
            )
        case Inr(other):
            return trans(
                differ(k.node(v), k.node(u), lambda e: distinct(v, u, other, alone(index, v, u, tv, tu, e))), sym(other)
            )


def choose_cell(a: Bool, b: Bool, x: Cell, y: Cell, e: Eq[a, b]) -> Eq[x if a else y, x if b else y]:
    match e:
        case Refl():
            return Refl()


def reset_scratch(
    w: World, k: Layout, active: Flags, flags: Fn[Nat, Flags], m: Memory, left: Fn[Nat, Int], u: Nat, count: Int,
    f: Flags, index: Indexed[w, k], scratch: Scratched[k, active, flags, m, left], tu: Eq[k.tracked(u), True],
) -> Scratched[k, active, at(u, f, flags), reset(m, k.node(u), count, f), at(u, count, left)]:
    return Scratch(
        lambda v: lambda tv: trans(
            choose_cell(
                k.node(v) == k.node(u), v == u, Count(count), m.heap(k.node(v))(8), same_node(w, k, u, v, index, tu, tv)
            ),
            pick_count(v == u, count, left(v), m.heap(k.node(v))(8), count_of(scratch, v, tv)),
        ),
        lambda v: lambda tv: trans(
            choose_cell(
                k.node(v) == k.node(u), v == u, State(f), m.heap(k.node(v))(16), same_node(w, k, u, v, index, tu, tv)
            ),
            pick_state(v == u, f, flags(v), m.heap(k.node(v))(16), state_of(scratch, v, tv)),
        ),
        subset_of(scratch), single_of(scratch), limit_of(scratch),
        lambda b: lambda o: lambda high: missed(
            o == 16, b == k.node(u), State(f), put(m, At(k.node(u), 0), 8, Count(count)).heap(b)(o), Gone(),
            apart_from(b, k.node(u), k.limit, high, node_low(k, index, u, tu)),
            missed(
                o == 8, b == k.node(u), Count(count), m.heap(b)(o), Gone(),
                apart_from(b, k.node(u), k.limit, high, node_low(k, index, u, tu)), clear_of(scratch)(b)(o)(high),
            ),
        ),
        names_of(scratch),
    )


def poked_elsewhere(
    w: World, k: Layout, u: Nat, b: Nat, o: Nat, new: Cell, old: Cell, index: Indexed[w, k],
    tu: Eq[k.tracked(u), True], apart: Eq[k.is_node(b) and scratch_word(o), False], ours: Bool,
    here: Fn[Eq[ours, True], Eq[scratch_word(o), True]],
) -> Eq[(new if b == k.node(u) else old) if ours else old, old]:
    match look(ours):
        case Inr(no):
            return otherwise(no, Refl())
        case Inl(yes):
            return branch(yes, otherwise(
                differ(b, k.node(u), lambda e: not_a_node(w, k, u, b, o, index, tu, here(yes), apart, e)), Refl()
            ))


def reset_frame(
    w: World, k: Layout, before: Memory, m: Memory, u: Nat, count: Int, f: Flags, index: Indexed[w, k],
    tu: Eq[k.tracked(u), True], frame: Frame(k, before, m),
    b: Nat, o: Nat, apart: Eq[k.is_node(b) and scratch_word(o), False],
) -> Eq[reset(m, k.node(u), count, f).heap(b)(o), before.heap(b)(o)]:
    return trans(
        poked_elsewhere(
            w, k, u, b, o, State(f), put(m, At(k.node(u), 0), 8, Count(count)).heap(b)(o), index, tu, apart, o == 16,
            lambda yes: or_right(o == 8, o == 16, yes),
        ),
        trans(
            poked_elsewhere(
                w, k, u, b, o, Count(count), m.heap(b)(o), index, tu, apart, o == 8,
                lambda yes: bor_left(o == 8, o == 16, yes),
            ),
            frame(b)(o)(apart),
        ),
    )


def counts_batch(
    w: World, k: Layout, active: Flags, flags: Fn[Nat, Flags], before: Memory, m: Memory, left: Fn[Nat, Int],
    refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], array: Nat, base: Nat, i: Nat, n: Nat,
    items: List[Maybe[Nat]], spare: Nat, index: Indexed[w, k],
    entries: Entries[w, k, before, refs, total, array, base, i, items],
    scratch: Scratched[k, active, flags, m, left], frame: Frame(k, before, m),
    apart: Eq[k.is_node(array), False], size: Eq[n, i + length(items)],
) -> Ran[
    k, active, flags_after(Recheck(), flags, items), before, counts_after(Recheck(), flags, total, left, items),
    recheck_batch_loop1(spare + suc(length(items)), w, m, At(array, base), nonneg(n), nonneg(i)),
]:
    """The first loop gives each object of the batch its count less the collector's hold."""
    match items, entries:
        case (Nil(), End()):
            return Ok(m, otherwise(past_array(i, n, size), Refl()), scratch, frame)
        case (Cons(Nothing(), rest), Blank(word, more)):
            match counts_batch(
                w, k, active, flags, before, m, left, refs, total, array, base, suc(i), n, rest, spare, index, more,
                scratch, frame, apart, next_size(i, n, length(rest), size),
            ):
                case Ok(after, ended, last, whole):
                    return Ok(after, branch(inside_array(i, n, length(rest), size), step(
                        reads_ptr(m, At(array, base + i * 8), 0, Null(), trans(
                            array_word(k, before, m, frame, array, base + i * 8, apart), word
                        )),
                        ended,
                    )), last, whole)
        case (Cons(Nothing(), rest), Cleared(b, word, empty, more)):
            match counts_batch(
                w, k, active, flags, before, m, left, refs, total, array, base, suc(i), n, rest, spare, index, more,
                scratch, frame, apart, next_size(i, n, length(rest), size),
            ):
                case Ok(after, ended, last, whole):
                    return Ok(after, branch(inside_array(i, n, length(rest), size), step(
                        reads_ptr(m, At(array, base + i * 8), 0, At(b, 0), trans(
                            array_word(k, before, m, frame, array, base + i * 8, apart), word
                        )),
                        step(
                            step(reads_ptr(m, At(b, 0), 0, Null(), trans(node_owner(k, before, m, frame, b), empty)), Refl()),
                            ended,
                        ),
                    )), last, whole)
        case (Cons(Just(u), rest), Object(known, word, owner, plain, counted, _, more)):
            match counts_batch(
                w, k, active, at(u, turned(Recheck(), flags(u)), flags), before,
                reset(m, k.node(u), own_count(total(u), flags(u)), turned(Recheck(), flags(u))),
                at(u, own_count(total(u), flags(u)), left), refs, total, array, base, suc(i), n, rest, spare, index,
                more,
                reset_scratch(
                    w, k, active, flags, m, left, u, own_count(total(u), flags(u)), turned(Recheck(), flags(u)), index,
                    scratch, known,
                ),
                lambda b: lambda o: lambda e: reset_frame(
                    w, k, before, m, u, own_count(total(u), flags(u)), turned(Recheck(), flags(u)), index, known, frame,
                    b, o, e,
                ),
                apart, next_size(i, n, length(rest), size),
            ):
                case Ok(after, ended, last, whole):
                    return Ok(after, branch(inside_array(i, n, length(rest), size), step(
                        reads_ptr(m, At(array, base + i * 8), 0, At(k.node(u), 0), trans(
                            array_word(k, before, m, frame, array, base + i * 8, apart), word
                        )),
                        step(
                            step(own(k, before, m, frame, u, owner), Refl()),
                            step(
                                step(
                                    reads_flags(m, At(k.node(u), 0), 16, flags(u), state_of(scratch, u, known)),
                                    step(held_step(m, held_flag(flags(u))), step(
                                        own(k, before, m, frame, u, owner),
                                        step(
                                            reads_count(m, At(u, 0), 0, nonneg(total(u)), trans(
                                                array_word(k, before, m, frame, u, 0, plain), counted
                                            )),
                                            step(
                                                stores_count(
                                                    m, At(k.node(u), 0), 8, left(u), own_count(total(u), flags(u)),
                                                    count_of(scratch, u, known),
                                                ),
                                                step(
                                                    reads_flags(
                                                        put(m, At(k.node(u), 0), 8, Count(own_count(total(u), flags(u)))),
                                                        At(k.node(u), 0), 16, flags(u), state_of(scratch, u, known),
                                                    ),
                                                    step(stores_state(
                                                        put(m, At(k.node(u), 0), 8, Count(own_count(total(u), flags(u)))),
                                                        At(k.node(u), 0), 16, flags(u), turned(Recheck(), flags(u)),
                                                        state_of(scratch, u, known),
                                                    ), Refl()),
                                                ),
                                            ),
                                        ),
                                    )),
                                ),
                                ended,
                            ),
                        ),
                    )), last, whole)
