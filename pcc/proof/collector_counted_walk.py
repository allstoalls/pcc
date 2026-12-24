"""The verdict and the disposal treat a counted object as they do any other.

Their theorems take the slots of an object as a list that does not change. The
walker of counted objects has no such list: it reads each slot when it comes to
it and passes over a word that names no object. ``walk_visits`` says that this
is the same as a visit of the slots that named an object when the pass began,
for every visitor that leaves the slots ahead of it alone. ``subtracts_counted``, ``marks_counted`` and ``clears_counted`` show
that the runtime's own visitors are such.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import suc_add, zero_add
from pcc.proof.collector_counted_memory import Address, Number, as_word
from pcc.proof.collector_counted_slots import bind_bind, look_at, names, slot_at, walk
from pcc.proof.collector_refinement import (
    Frame, Indexed, Layout, NoSlots, Ok, Reads, Scratched, Strong, and_left_false, look, otherwise, scratch_word, step, subtracts,
    true_is_false, visits,
)
from pcc.proof.memory import At, Cell, Count, Done, Fault, Field, Flags, Link, Memory, Null, Out, Ptr, Slot, State, Unfinished, World, Zero, bind, visit_slots
from pcc.proof.prelude import Cons, Eq, Inl, Inr, List, Nil, Refl, Tt, Unit, absurd, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, impossible, linear, nonneg, suc


def holds(c: Cell) -> Bool:
    """Whether a slot with this word names an object."""
    match c:
        case Count(n):
            return names(Number(n))
        case Link(p):
            return names(Address(p))
        case _:
            return False


def is_word(c: Cell) -> Bool:
    match c:
        case Count(_):
            return True
        case Link(_):
            return True
        case Zero():
            return True
        case _:
            return False


def word_at(m: Memory, b: Nat, start: Nat, i: Nat) -> Cell:
    return m.heap(b)(start + i * 8)


def reported(m: Memory, b: Nat, start: Nat, i: Nat, n: Nat) -> List[Slot]:
    """The slots among ``n`` from number ``i`` on that name an object in ``m``."""
    match n:
        case 0:
            return Nil()
        case _:
            return (
                Cons(Field(slot_at(b, start, i), nonneg(1)), reported(m, b, start, suc(i), n - 1))
                if holds(word_at(m, b, start, i)) else reported(m, b, start, suc(i), n - 1)
            )


# -- one slot ----------------------------------------------------------------

def otherwise_first(c: Bool, call: Out[Unit], m: Memory, then: Fn[Memory, Out[Unit]], no: Eq[c, False]) -> Eq[
    bind(call if c else Done(m, Tt()), lambda m: lambda _: then(m)), then(m)
]:
    match no:
        case Refl():
            return Refl()


def first_of(c: Bool, call: Out[Unit], m: Memory, then: Fn[Memory, Out[Unit]], yes: Eq[c, True]) -> Eq[
    bind(call if c else Done(m, Tt()), lambda m: lambda _: then(m)), bind(call, lambda m: lambda _: then(m))
]:
    match yes:
        case Refl():
            return Refl()


def passes(m: Memory, c: Cell, p: Ptr, visitor: Fn[Memory, Ptr, Int, Out[Unit]], then: Fn[Memory, Out[Unit]], good: Eq[is_word(c), True],
           no: Eq[holds(c), False]) -> Eq[
    bind(as_word(m, c), lambda m: lambda v: bind(look_at(visitor, m, p, v), lambda m: lambda _: then(m))), then(m)
]:
    match c:
        case Count(n):
            return otherwise_first(names(Number(n)), visitor(m)(p)(nonneg(1)), m, then, no)
        case Link(q):
            return otherwise_first(names(Address(q)), visitor(m)(p)(nonneg(1)), m, then, no)
        case Zero():
            return Refl()
        case _:
            return impossible(good)


def calls(m: Memory, c: Cell, p: Ptr, visitor: Fn[Memory, Ptr, Int, Out[Unit]], then: Fn[Memory, Out[Unit]], yes: Eq[holds(c), True]) -> Eq[
    bind(as_word(m, c), lambda m: lambda v: bind(look_at(visitor, m, p, v), lambda m: lambda _: then(m))),
    bind(visitor(m)(p)(nonneg(1)), lambda m: lambda _: then(m)),
]:
    match c:
        case Count(n):
            return first_of(names(Number(n)), visitor(m)(p)(nonneg(1)), m, then, yes)
        case Link(q):
            return first_of(names(Address(q)), visitor(m)(p)(nonneg(1)), m, then, yes)
        case _:
            return impossible(yes)


# -- the walk and the visit --------------------------------------------------

def after_slots(visitor: Fn[Memory, Ptr, Int, Out[Unit]], before: Memory, m: Memory, b: Nat, start: Nat, i: Nat) -> Out[Unit]:
    """A visit, from ``m`` on, of the first ``i`` slots as far as they named an object in ``before``."""
    return visit_slots(visitor, m, reported(before, b, start, 0, i))


class Calm[visitor: Fn[Memory, Ptr, Int, Out[Unit]], before: Memory, first: Memory, b: Nat, start: Nat, all: Nat](Data):
    """What the walk needs of a visitor."""


@dataclass(frozen=True)
class Leaves[visitor: Fn[Memory, Ptr, Int, Out[Unit]], before: Memory, first: Memory, b: Nat, start: Nat, all: Nat](
    Calm[visitor, before, first, b, start, all]
):
    words: Pi[Nat, lambda j: Fn[Eq[j < all, True], Eq[is_word(word_at(before, b, start, j)), True]]]
    still: Pi[Nat, lambda j: Pi[Memory, lambda m: Fn[
        Eq[j < all, True], Eq[after_slots(visitor, before, first, b, start, j), Done(m, Tt())],
        Eq[word_at(m, b, start, j), word_at(before, b, start, j)],
    ]]]


def go_together(
    call: Out[Unit], f: Fn[Memory, Out[Unit]], g: Fn[Memory, Out[Unit]],
    same: Pi[Memory, lambda after: Fn[Eq[call, Done(after, Tt())], Eq[f(after), g(after)]]],
) -> Eq[bind(call, lambda m: lambda _: f(m)), bind(call, lambda m: lambda _: g(m))]:
    """What comes after a call need only agree where the call ends."""
    match call:
        case Done(after, Tt()):
            return same(after)(Refl())
        case Fault():
            return Refl()
        case Unfinished():
            return Refl()


def in_front(i: Nat, n: Nat, all: Nat, size: Eq[all, i + suc(n)]) -> Eq[i < all, True]:
    return linear(size)


def one_further(i: Nat, n: Nat, all: Nat, size: Eq[all, i + suc(n)]) -> Eq[all, suc(i) + n]:
    return trans(size, sym(suc_add(i, n)))


def listed(before: Memory, b: Nat, start: Nat, i: Nat, n: Nat, c: Bool) -> List[Slot]:
    """The slots from ``i`` on, if ``c`` says whether the first of them names an object."""
    return Cons(Field(slot_at(b, start, i), nonneg(1)), reported(before, b, start, suc(i), n)) if c else reported(before, b, start, suc(i), n)


def chained(slots: List[Slot], more: List[Slot]) -> List[Slot]:
    match slots:
        case Nil():
            return more
        case Cons(slot, rest):
            return Cons(slot, chained(rest, more))


def visit_more(visitor: Fn[Memory, Ptr, Int, Out[Unit]], m: Memory, slots: List[Slot], more: List[Slot]) -> Eq[
    visit_slots(visitor, m, chained(slots, more)), bind(visit_slots(visitor, m, slots), lambda m: lambda _: visit_slots(visitor, m, more))
]:
    match slots:
        case Nil():
            return Refl()
        case Cons(Field(place, role), rest):
            return trans(
                go_together(
                    visitor(m)(place)(role), lambda m: visit_slots(visitor, m, chained(rest, more)),
                    lambda m: bind(visit_slots(visitor, m, rest), lambda m: lambda _: visit_slots(visitor, m, more)),
                    lambda after: lambda _: visit_more(visitor, after, rest, more),
                ),
                sym(bind_bind(
                    visitor(m)(place)(role), lambda m: lambda _: visit_slots(visitor, m, rest), lambda m: lambda _: visit_slots(visitor, m, more)
                )),
            )


def last_slot(before: Memory, b: Nat, start: Nat, i: Nat) -> List[Slot]:
    return Cons(Field(slot_at(b, start, i), nonneg(1)), Nil()) if holds(word_at(before, b, start, i)) else Nil()


def put_in_front(c: Bool, slot: Slot, slots: List[Slot], more: List[Slot], all: List[Slot], e: Eq[all, chained(slots, more)]) -> Eq[
    Cons(slot, all) if c else all, chained(Cons(slot, slots) if c else slots, more)
]:
    match c, e:
        case (True, Refl()):
            return Refl()
        case (False, Refl()):
            return Refl()


def same_last(before: Memory, b: Nat, start: Nat, i: Nat, j: Nat, e: Eq[i, j]) -> Eq[last_slot(before, b, start, i), last_slot(before, b, start, j)]:
    match e:
        case Refl():
            return Refl()


def reported_snoc(before: Memory, b: Nat, start: Nat, i: Nat, n: Nat) -> Eq[
    reported(before, b, start, i, suc(n)), chained(reported(before, b, start, i, n), last_slot(before, b, start, i + n))
]:
    """One slot more at the end."""
    match n:
        case 0:
            return Refl()
        case _:
            return put_in_front(
                holds(word_at(before, b, start, i)), Field(slot_at(b, start, i), nonneg(1)), reported(before, b, start, suc(i), n - 1),
                last_slot(before, b, start, i + n), reported(before, b, start, suc(i), n),
                trans(reported_snoc(before, b, start, suc(i), n - 1), cong(
                    lambda more: chained(reported(before, b, start, suc(i), n - 1), more), same_last(before, b, start, suc(i) + (n - 1), i + n, suc_add(i, n - 1))
                )),
            )


def visit_last(
    visitor: Fn[Memory, Ptr, Int, Out[Unit]], before: Memory, first: Memory, m: Memory, b: Nat, start: Nat, i: Nat, end: Out[Unit],
    reached: Eq[after_slots(visitor, before, first, b, start, i), Done(m, Tt())],
    more: Eq[visit_slots(visitor, m, last_slot(before, b, start, i)), end],
) -> Eq[after_slots(visitor, before, first, b, start, suc(i)), end]:
    return trans(
        cong(lambda slots: visit_slots(visitor, first, slots), trans(reported_snoc(before, b, start, 0, i), cong(
            lambda more: chained(reported(before, b, start, 0, i), more), same_last(before, b, start, 0 + i, i, zero_add(i))
        ))),
        trans(visit_more(visitor, first, reported(before, b, start, 0, i), last_slot(before, b, start, i)), step(reached, more)),
    )


def no_last(visitor: Fn[Memory, Ptr, Int, Out[Unit]], before: Memory, m: Memory, b: Nat, start: Nat, i: Nat, no: Eq[
    holds(word_at(before, b, start, i)), False
]) -> Eq[visit_slots(visitor, m, last_slot(before, b, start, i)), Done(m, Tt())]:
    return cong(lambda c: visit_slots(visitor, m, Cons(Field(slot_at(b, start, i), nonneg(1)), Nil()) if c else Nil()), no)


def one_last(
    visitor: Fn[Memory, Ptr, Int, Out[Unit]], before: Memory, m: Memory, b: Nat, start: Nat, i: Nat, after: Memory,
    yes: Eq[holds(word_at(before, b, start, i)), True], e: Eq[visitor(m)(slot_at(b, start, i))(nonneg(1)), Done(after, Tt())],
) -> Eq[visit_slots(visitor, m, last_slot(before, b, start, i)), Done(after, Tt())]:
    return trans(
        cong(lambda c: visit_slots(visitor, m, Cons(Field(slot_at(b, start, i), nonneg(1)), Nil()) if c else Nil()), yes), step(e, Refl())
    )


def walk_visits(
    visitor: Fn[Memory, Ptr, Int, Out[Unit]], before: Memory, first: Memory, b: Nat, start: Nat, all: Nat,
    calm: Calm[visitor, before, first, b, start, all], m: Memory, i: Nat, n: Nat,
    reached: Eq[after_slots(visitor, before, first, b, start, i), Done(m, Tt())], size: Eq[all, i + n],
) -> Eq[walk(visitor, m, b, start, i, n), visit_slots(visitor, m, reported(before, b, start, i, n))]:
    """To read each slot in its turn is to visit those that named an object at first."""
    match n:
        case 0:
            return Refl()
        case _:
            match calm:
                case Leaves(words, still):
                    match look(holds(word_at(before, b, start, i))), still(i)(m)(in_front(i, n - 1, all, size))(reached):
                        case (Inr(no), same):
                            return trans(
                                passes(
                                    m, word_at(m, b, start, i), slot_at(b, start, i), visitor, lambda m: walk(visitor, m, b, start, suc(i), n - 1),
                                    trans(cong(is_word, same), words(i)(in_front(i, n - 1, all, size))), trans(cong(holds, same), no),
                                ),
                                trans(
                                    walk_visits(
                                        visitor, before, first, b, start, all, calm, m, suc(i), n - 1,
                                        visit_last(visitor, before, first, m, b, start, i, Done(m, Tt()), reached, no_last(visitor, before, m, b, start, i, no)),
                                        one_further(i, n - 1, all, size),
                                    ),
                                    cong(lambda c: visit_slots(visitor, m, listed(before, b, start, i, n - 1, c)), sym(no)),
                                ),
                            )
                        case (Inl(yes), same):
                            return trans(
                                calls(
                                    m, word_at(m, b, start, i), slot_at(b, start, i), visitor, lambda m: walk(visitor, m, b, start, suc(i), n - 1),
                                    trans(cong(holds, same), yes),
                                ),
                                trans(
                                    go_together(
                                        visitor(m)(slot_at(b, start, i))(nonneg(1)), lambda m: walk(visitor, m, b, start, suc(i), n - 1),
                                        lambda m: visit_slots(visitor, m, reported(before, b, start, suc(i), n - 1)),
                                        lambda after: lambda e: walk_visits(
                                            visitor, before, first, b, start, all, calm, after, suc(i), n - 1,
                                            visit_last(
                                                visitor, before, first, m, b, start, i, Done(after, Tt()), reached,
                                                one_last(visitor, before, m, b, start, i, after, yes, e),
                                            ),
                                            one_further(i, n - 1, all, size),
                                        ),
                                    ),
                                    cong(lambda c: visit_slots(visitor, m, listed(before, b, start, i, n - 1, c)), sym(yes)),
                                ),
                            )


def walks_all(
    visitor: Fn[Memory, Ptr, Int, Out[Unit]], before: Memory, m: Memory, b: Nat, start: Nat, all: Nat,
    calm: Calm[visitor, before, m, b, start, all],
) -> Eq[walk(visitor, m, b, start, 0, all), visit_slots(visitor, m, reported(before, b, start, 0, all))]:
    return walk_visits(visitor, before, m, b, start, all, calm, m, 0, all, Refl(), sym(zero_add(all)))


# -- what the slots name -----------------------------------------------------

class Fill[c: Cell](Data):
    """What a slot may hold when the collector looks."""


@dataclass(frozen=True)
class Constant[c: Cell](Fill[c]):
    """Empty, or a constant of the language."""
    word: Eq[is_word(c), True]
    none: Eq[holds(c), False]


@dataclass(frozen=True)
class Names[c: Cell](Fill[c]):
    child: Nat
    word: Eq[c, Link(At(child, 0))]


def Sane(m: Memory, b: Nat, start: Nat, all: Nat) -> Type:
    return Pi[Nat, lambda j: Fn[Eq[j < all, True], Fill[word_at(m, b, start, j)]]]


def child_of(c: Cell) -> Nat:
    match c:
        case Link(At(child, _)):
            return child
        case _:
            return 0


def kids(m: Memory, b: Nat, start: Nat, i: Nat, n: Nat) -> List[Nat]:
    """The objects that these slots name, one for each slot that names one."""
    match n:
        case 0:
            return Nil()
        case _:
            return (
                Cons(child_of(word_at(m, b, start, i)), kids(m, b, start, suc(i), n - 1))
                if holds(word_at(m, b, start, i)) else kids(m, b, start, suc(i), n - 1)
            )


def fill_word(c: Cell, fill: Fill[c]) -> Eq[is_word(c), True]:
    match fill:
        case Constant(word, _):
            return word
        case Names(_, word):
            return cong(is_word, word)


def fill_child(c: Cell, fill: Fill[c], yes: Eq[holds(c), True]) -> Eq[c, Link(At(child_of(c), 0))]:
    match fill:
        case Constant(_, none):
            return absurd(true_is_false(holds(c), yes, none))
        case Names(child, word):
            return trans(word, cong(lambda c: Link(At(child_of(c), 0)), sym(word)))


def choose_reads(
    k: Layout, m: Memory, c: Bool, slot: Slot, slots: List[Slot], child: Nat, below: List[Nat],
    yes: Fn[Eq[c, True], Reads[k, m, Cons(slot, slots), Cons(child, below)]], no: Fn[Eq[c, False], Reads[k, m, slots, below]],
) -> Reads[k, m, Cons(slot, slots) if c else slots, Cons(child, below) if c else below]:
    match c:
        case True:
            return yes(Refl())
        case False:
            return no(Refl())


def reads_reported(
    k: Layout, m: Memory, b: Nat, start: Nat, all: Nat, sane: Sane(m, b, start, all), apart: Eq[k.is_node(b), False], i: Nat, n: Nat,
    size: Eq[all, i + n],
) -> Reads[k, m, reported(m, b, start, i, n), kids(m, b, start, i, n)]:
    """The premise of the theorems about the verdict holds for the reported slots."""
    match n:
        case 0:
            return NoSlots()
        case _:
            match look(holds(word_at(m, b, start, i))):
                case Inr(no):
                    return choose_reads(
                        k, m, holds(word_at(m, b, start, i)), Field(slot_at(b, start, i), nonneg(1)), reported(m, b, start, suc(i), n - 1),
                        child_of(word_at(m, b, start, i)), kids(m, b, start, suc(i), n - 1),
                        lambda yes: absurd(true_is_false(holds(word_at(m, b, start, i)), yes, no)),
                        lambda _: reads_reported(k, m, b, start, all, sane, apart, suc(i), n - 1, one_further(i, n - 1, all, size)),
                    )
                case Inl(yes):
                    return choose_reads(
                        k, m, holds(word_at(m, b, start, i)), Field(slot_at(b, start, i), nonneg(1)), reported(m, b, start, suc(i), n - 1),
                        child_of(word_at(m, b, start, i)), kids(m, b, start, suc(i), n - 1),
                        lambda _: Strong(
                            Refl(), apart, fill_child(word_at(m, b, start, i), sane(i)(in_front(i, n - 1, all, size)), yes),
                            reads_reported(k, m, b, start, all, sane, apart, suc(i), n - 1, one_further(i, n - 1, all, size)),
                        ),
                        lambda no: absurd(true_is_false(holds(word_at(m, b, start, i)), yes, no)),
                    )


# -- the subtraction ---------------------------------------------------------

def memory_of(out: Out[Unit], other: Memory) -> Memory:
    match out:
        case Done(m, _):
            return m
        case _:
            return other


def same_done(a: Memory, b: Memory, e: Eq[Done(a, Tt()), Done(b, Tt())]) -> Eq[a, b]:
    return cong(lambda out: memory_of(out, a), e)


def not_scratch(k: Layout, b: Nat, o: Nat, apart: Eq[k.is_node(b), False]) -> Eq[k.is_node(b) and scratch_word(o), False]:
    return and_left_false(k.is_node(b), scratch_word(o), apart)


def same_word(a: Memory, m: Memory, b: Nat, o: Nat, c: Cell, e: Eq[a, m], same: Eq[a.heap(b)(o), c]) -> Eq[m.heap(b)(o), c]:
    match e:
        case Refl():
            return same


def within(i: Nat, j: Nat, all: Nat, low: Eq[i < j, True], here: Eq[j < all, True]) -> Eq[i < all, True]:
    return linear(low, here)


def subtract_still(
    w: World, k: Layout, active: Flags, flags: Fn[Nat, Flags], before: Memory, m: Memory, left: Fn[Nat, Int], b: Nat, start: Nat,
    all: Nat, index: Indexed[w, k], sane: Sane(before, b, start, all), apart: Eq[k.is_node(b), False],
    scratch: Scratched[k, active, flags, m, left], frame: Frame(k, before, m), j: Nat, now: Memory, here: Eq[j < all, True],
    reached: Eq[after_slots(subtracts(w), before, m, b, start, j), Done(now, Tt())],
) -> Eq[word_at(now, b, start, j), word_at(before, b, start, j)]:
    match visits(
        w, k, active, flags, before, m, left, reported(before, b, start, 0, j), kids(before, b, start, 0, j), index,
        reads_reported(k, before, b, start, j, lambda i: lambda low: sane(i)(within(i, j, all, low, here)), apart, 0, j, sym(zero_add(j))),
        scratch, frame,
    ):
        case Ok(after, ended, _, frame2):
            return same_word(
                after, now, b, start + j * 8, word_at(before, b, start, j), same_done(after, now, trans(sym(ended), reached)),
                frame2(b)(start + j * 8)(not_scratch(k, b, start + j * 8, apart)),
            )


def subtract_calm(
    w: World, k: Layout, active: Flags, flags: Fn[Nat, Flags], before: Memory, m: Memory, left: Fn[Nat, Int], b: Nat, start: Nat,
    all: Nat, index: Indexed[w, k], sane: Sane(before, b, start, all), apart: Eq[k.is_node(b), False],
    scratch: Scratched[k, active, flags, m, left], frame: Frame(k, before, m),
) -> Calm[subtracts(w), before, m, b, start, all]:
    return Leaves(
        lambda j: lambda here: fill_word(word_at(before, b, start, j), sane(j)(here)),
        lambda j: lambda now: lambda here: lambda reached: subtract_still(
            w, k, active, flags, before, m, left, b, start, all, index, sane, apart, scratch, frame, j, now, here, reached
        ),
    )


def subtracts_counted(
    w: World, k: Layout, active: Flags, flags: Fn[Nat, Flags], before: Memory, m: Memory, left: Fn[Nat, Int], b: Nat, start: Nat,
    all: Nat, index: Indexed[w, k], sane: Sane(before, b, start, all), apart: Eq[k.is_node(b), False],
    scratch: Scratched[k, active, flags, m, left], frame: Frame(k, before, m),
) -> Eq[walk(subtracts(w), m, b, start, 0, all), visit_slots(subtracts(w), m, reported(before, b, start, 0, all))]:
    """The first pass: one from the scratch count of each named object."""
    return walks_all(subtracts(w), before, m, b, start, all, subtract_calm(
        w, k, active, flags, before, m, left, b, start, all, index, sane, apart, scratch, frame
    ))
