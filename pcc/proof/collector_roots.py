"""The runtime's roots: the pass over each kind of root marks what its slots name."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import zero_add
from pcc.proof.collector_batch import inside_array, next_size, past_array
from pcc.proof.collector_marking import Known
from pcc.proof.collector_passes import (
    Pass, Passed, Stands, aims, and_then, ends_as, marks_nothing, marks_object, nobody, nothing_done, word_now,
)
from pcc.proof.collector_progress import room
from pcc.proof.collector_refinement import (
    Layout, and_left_false, branch, differ, otherwise, reads_count, reads_ptr, scratch_word, step,
)
from pcc.proof.collector_source import (
    mapped_root_count, mark_root_slot, mark_root_slots, mark_root_slots_loop1, mark_runtime_roots_loop3,
    mark_runtime_roots_loop4, pcc_gc_backend0_mark_reachable, visit_mapped_root_slots, visit_scheduler_root_slots_loop1,
)
from pcc.proof.collector_worklist import Setting
from pcc.proof.memory import (
    At, Cell, Count, Done, Flags, Link, Memory, Null, Out, Ptr, World, bind, cell, is_null, is_tagged, item, load_number,
    load_ptr,
)
from pcc.proof.prelude import (
    Cons, Empty, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Or, Refl, Tt, Unit, absurd, cong, subst, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, linear, nonneg, rewrite, suc


# -- what slots name ---------------------------------------------------------

def many[A: Type](items: List[A]) -> Nat:
    match items:
        case Nil():
            return 0
        case Cons(_, rest):
            return suc(many(rest))


def is_item(v: Nat, item: Maybe[Nat]) -> Bool:
    match item:
        case Nothing():
            return False
        case Just(u):
            return v == u


def named(v: Nat, items: List[Maybe[Nat]]) -> Bool:
    match items:
        case Nil():
            return False
        case Cons(first, rest):
            return is_item(v, first) or named(v, rest)


def in_groups(v: Nat, groups: List[List[Maybe[Nat]]]) -> Bool:
    match groups:
        case Nil():
            return False
        case Cons(first, rest):
            return named(v, first) or in_groups(v, rest)


def work(groups: List[List[Maybe[Nat]]]) -> Nat:
    """A bound for the steps of a loop over ``groups``."""
    match groups:
        case Nil():
            return 0
        case Cons(first, rest):
            return suc(many(first) + work(rest))


class Names[q: Ptr, item: Maybe[Nat]](Data):
    """The object that a stored pointer names, if it names one."""


@dataclass(frozen=True)
class AnObject[u: Nat](Names[At(u, 0), Just(u)]):
    pass


@dataclass(frozen=True)
class NoObject[q: Ptr](Names[q, Nothing()]):
    plain: Eq[is_null(q) or is_tagged(q), True]


class Slots[k: Layout, m: Memory, b: Nat, o: Nat, i: Nat, items: List[Maybe[Nat]]](Data):
    """An array of pointers from index ``i`` on, and what each of them names."""


@dataclass(frozen=True)
class NoMore[k: Layout, m: Memory, b: Nat, o: Nat, i: Nat](Slots[k, m, b, o, i, Nil()]):
    pass


@dataclass(frozen=True)
class Holds[k: Layout, m: Memory, b: Nat, o: Nat, i: Nat, first: Maybe[Nat], rest: List[Maybe[Nat]]](
    Slots[k, m, b, o, i, Cons(first, rest)]
):
    q: Ptr
    apart: Eq[k.is_node(b), False]
    word: Eq[m.heap(b)(o + i * 8), Link(q)]
    names: Names[q, first]
    more: Slots[k, m, b, o, suc(i), rest]


# -- one slot ----------------------------------------------------------------

def marks_named(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], q: Ptr, item: Maybe[Nat], names: Names[q, item],
    known: Known[s], stands: Stands[s, base, f, m], enough: Eq[room(s.k, s.active, f, s.every) < fuel, True],
) -> Passed[s, base, f, lambda v: is_item(v, item), Unit, pcc_gc_backend0_mark_reachable(fuel, s.w, m, q)]:
    match item, names:
        case (Just(u), AnObject()):
            return marks_object(fuel, s, base, m, f, u, known, stands, enough)
        case (Nothing(), NoObject(plain)):
            return marks_nothing(fuel, s, base, m, f, q, stands, plain)


def closing[A: Type, B: Type, out: Out[A]](
    s: Setting, base: Memory, f: Fn[Nat, Flags], aim: Fn[Nat, Bool], answer: Fn[A, B], p: Passed[s, base, f, aim, A, out],
) -> Passed[s, base, f, aim, B, bind(out, lambda m: lambda x: Done(m, answer(x)))]:
    """Only the value changes at the end."""
    match p:
        case Pass(after, x, g, ended, stands, grown, leaves, sees):
            return Pass(after, answer(x), g, step(ended, Refl()), stands, grown, leaves, sees)


def marks_slot(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], b: Nat, o: Nat, offset: Int, q: Ptr,
    item_: Maybe[Nat], word: Eq[load_ptr(m, item(At(b, o), offset), 0), Done(m, q)], names: Names[q, item_], known: Known[s],
    stands: Stands[s, base, f, m], enough: Eq[room(s.k, s.active, f, s.every) < fuel, True],
) -> Passed[s, base, f, lambda v: is_item(v, item_), Unit, mark_root_slot(fuel, s.w, m, At(b, o), offset)]:
    return ends_as(
        s, base, f, lambda v: is_item(v, item_), mark_root_slot(fuel, s.w, m, At(b, o), offset),
        bind(pcc_gc_backend0_mark_reachable(fuel, s.w, m, q), lambda m: lambda _: Done(m, Tt())), step(word, Refl()),
        closing(
            s, base, f, lambda v: is_item(v, item_), lambda _: Tt(),
            marks_named(fuel, s, base, m, f, q, item_, names, known, stands, enough),
        ),
    )


# -- an array of slots -------------------------------------------------------

def plain_apart(b: Bool, c: Bool, e: Eq[b, False]) -> Eq[b and c, False]:
    return and_left_false(b, c, e)


def tail_fuel(a: Nat, b: Nat, n: Nat, fuel: Nat, p: Eq[a <= b, True], q: Eq[b + suc(n) < suc(fuel), True]) -> Eq[
    a + n < fuel, True
]:
    return linear(p, q)


def part_fuel(r: Nat, n: Nat, more: Nat, fuel: Nat, q: Eq[r + suc(n + more) < fuel, True]) -> Eq[r + n < fuel, True]:
    return linear(q)


def rest_fuel(a: Nat, b: Nat, n: Nat, more: Nat, fuel: Nat, p: Eq[a <= b, True], q: Eq[
    b + suc(n + more) < suc(fuel), True
]) -> Eq[a + more < fuel, True]:
    return linear(p, q)


def head_fuel(r: Nat, n: Nat, fuel: Nat, q: Eq[r + n < fuel, True]) -> Eq[r < fuel, True]:
    return linear(q)


def itself(n: Nat) -> Eq[n <= n, True]:
    return linear()


def none_left(n: Nat, e: Eq[n < 0, True]) -> Empty:
    return linear(e)


def marks_slots(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], b: Nat, o: Nat, i: Nat, n: Nat,
    items: List[Maybe[Nat]], rows: Slots[s.k, base, b, o, i, items], size: Eq[n, i + many(items)], known: Known[s],
    stands: Stands[s, base, f, m], enough: Eq[room(s.k, s.active, f, s.every) + many(items) < fuel, True],
) -> Passed[s, base, f, lambda v: named(v, items), Unit, mark_root_slots_loop1(fuel, s.w, m, At(b, o), nonneg(n), nonneg(i))]:
    match fuel, items, rows:
        case (0, _, _):
            return absurd(none_left(room(s.k, s.active, f, s.every) + many(items), enough))
        case (_, Nil(), NoMore()):
            return nothing_done(
                s, base, f, m, Tt(), mark_root_slots_loop1(fuel, s.w, m, At(b, o), nonneg(n), nonneg(i)),
                otherwise(past_array(i, n, size), Refl()), stands,
            )
        case (_, Cons(first, rest), Holds(q, apart, word, names, more)):
            return ends_as(
                s, base, f, lambda v: named(v, items), mark_root_slots_loop1(fuel, s.w, m, At(b, o), nonneg(n), nonneg(i)),
                bind(
                    mark_root_slot(fuel, s.w, m, At(b, o), nonneg(i) * nonneg(8)),
                    lambda m: lambda _: mark_root_slots_loop1(fuel - 1, s.w, m, At(b, o), nonneg(n), nonneg(suc(i))),
                ),
                branch(inside_array(i, n, many(rest), size), Refl()),
                and_then(
                    s, base, f, lambda v: is_item(v, first), lambda v: named(v, rest),
                    mark_root_slot(fuel, s.w, m, At(b, o), nonneg(i) * nonneg(8)),
                    lambda m: lambda _: mark_root_slots_loop1(fuel - 1, s.w, m, At(b, o), nonneg(n), nonneg(suc(i))),
                    marks_slot(
                        fuel, s, base, m, f, b, o, nonneg(i) * nonneg(8), q, first,
                        reads_ptr(m, At(b, o + i * 8), 0, q, word_now(
                            s, base, f, m, stands, b, o + i * 8, Link(q),
                            plain_apart(s.k.is_node(b), scratch_word(o + i * 8), apart), Refl(), word,
                        )),
                        names, known, stands, head_fuel(room(s.k, s.active, f, s.every), many(items), fuel, enough),
                    ),
                    lambda m2: lambda _: lambda g: lambda stands2: lambda less: marks_slots(
                        fuel - 1, s, base, m2, g, b, o, suc(i), n, rest, more, next_size(i, n, many(rest), size), known, stands2,
                        tail_fuel(
                            room(s.k, s.active, g, s.every), room(s.k, s.active, f, s.every), many(rest), fuel - 1, less, enough
                        ),
                    ),
                ),
            )


def not_above(n: Nat, few: Eq[n <= 100000, True]) -> Eq[100000 < n, False]:
    return linear(few)


def marks_array(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], b: Nat, o: Nat, items: List[Maybe[Nat]],
    rows: Slots[s.k, base, b, o, 0, items], few: Eq[many(items) <= 100000, True], known: Known[s],
    stands: Stands[s, base, f, m], enough: Eq[room(s.k, s.active, f, s.every) + many(items) < fuel, True],
) -> Passed[s, base, f, lambda v: named(v, items), Int, mark_root_slots(fuel, s.w, m, At(b, o), nonneg(many(items)))]:
    match items:
        case Nil():
            return nothing_done(
                s, base, f, m, nonneg(0), mark_root_slots(fuel, s.w, m, At(b, o), nonneg(many(items))), Refl(), stands
            )
        case Cons(first, rest):
            return ends_as(
                s, base, f, lambda v: named(v, items), mark_root_slots(fuel, s.w, m, At(b, o), nonneg(many(items))),
                bind(
                    mark_root_slots_loop1(fuel, s.w, m, At(b, o), nonneg(many(items)), nonneg(0)),
                    lambda m: lambda _: Done(m, nonneg(many(items))),
                ),
                otherwise(not_above(many(items), few), Refl()),
                closing(
                    s, base, f, lambda v: named(v, items), lambda _: nonneg(many(items)),
                    marks_slots(
                        fuel, s, base, m, f, b, o, 0, many(items), items, rows, sym(zero_add(many(items))), known, stands, enough
                    ),
                ),
            )


# -- frames with a map -------------------------------------------------------

def not_that(p: Nat, few: Eq[suc(p) <= 100000, True], e: Eq[p, 2147483647]) -> Empty:
    return linear(few, e)


def borrowed_count(m: Memory, p: Nat, q: Nat, same: Eq[p, q], few: Eq[suc(p) <= 100000, True]) -> Eq[
    Done(m, nonneg(0)) if p == 2147483647 else (Done(m, nonneg(0)) if 100000 < suc(q) else Done(m, nonneg(suc(q)))),
    Done(m, nonneg(suc(p))),
]:
    match same:
        case Refl():
            return otherwise(
                differ(p, 2147483647, lambda e: not_that(p, few, e)), otherwise(not_above(suc(p), few), Refl())
            )


def map_count(
    w: World, m: Memory, b: Nat, o: Nat, z: Int, n: Nat, word: Eq[m.heap(b)(o), Count(z)],
    signed: Or[Eq[z, nonneg(n)], Eq[z, nonneg(0) - nonneg(n)]], few: Eq[n <= 100000, True],
) -> Eq[mapped_root_count(w, m, At(b, o)), Done(m, nonneg(n))]:
    """A map's count is negative when its slots borrow."""
    match signed:
        case Inl(Refl()):
            return step(reads_count(m, At(b, o), 0, nonneg(n), word), otherwise(not_above(n, few), Refl()))
        case Inr(Refl()):
            match n:
                case 0:
                    return step(reads_count(m, At(b, o), 0, nonneg(0), word), Refl())
                case _:
                    return step(
                        reads_count(m, At(b, o), 0, nonneg(0) - nonneg(n), word),
                        borrowed_count(m, n - 1, 0 + (n - 1), sym(zero_add(n - 1)), few),
                    )


class Mapped[k: Layout, m: Memory, map_: Ptr, slots: Ptr, items: List[Maybe[Nat]]](Data):
    """A frame's map gives the number of its slots."""


@dataclass(frozen=True)
class Unmapped[k: Layout, m: Memory, slots: Ptr](Mapped[k, m, Null(), slots, Nil()]):
    pass


@dataclass(frozen=True)
class MapOf[k: Layout, m: Memory, c: Nat, p: Nat, b: Nat, o: Nat, items: List[Maybe[Nat]]](
    Mapped[k, m, At(c, p), At(b, o), items]
):
    z: Int
    apart: Eq[k.is_node(c), False]
    word: Eq[m.heap(c)(p), Count(z)]
    signed: Or[Eq[z, nonneg(many(items))], Eq[z, nonneg(0) - nonneg(many(items))]]
    few: Eq[many(items) <= 100000, True]
    rows: Slots[k, m, b, o, 0, items]


def visit_mapped(fuel: Nat, w: World, m: Memory, map_: Ptr, slots: Ptr) -> Out[Unit]:
    return bind(visit_mapped_root_slots(fuel, w, m, map_, slots), lambda m: lambda _: Done(m, Tt())) if not is_null(
        map_
    ) else Done(m, Tt())


def marks_mapped(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], map_: Ptr, slots: Ptr, items: List[Maybe[Nat]],
    frame: Mapped[s.k, base, map_, slots, items], known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + many(items) < fuel, True],
) -> Passed[s, base, f, lambda v: named(v, items), Unit, visit_mapped(fuel, s.w, m, map_, slots)]:
    match map_, slots, items, frame:
        case (Null(), _, Nil(), Unmapped()):
            return nothing_done(s, base, f, m, Tt(), Done(m, Tt()), Refl(), stands)
        case (At(c, p), At(b, o), _, MapOf(z, apart, word, signed, few, rows)):
            return closing(
                s, base, f, lambda v: named(v, items), lambda _: Tt(),
                ends_as(
                    s, base, f, lambda v: named(v, items), visit_mapped_root_slots(fuel, s.w, m, At(c, p), At(b, o)),
                    bind(
                        mark_root_slots(fuel, s.w, m, At(b, o), nonneg(many(items))), lambda m: lambda x: Done(m, x)
                    ),
                    step(
                        map_count(
                            s.w, m, c, p, z, many(items), word_now(
                                s, base, f, m, stands, c, p, Count(z), plain_apart(s.k.is_node(c), scratch_word(p), apart),
                                Refl(), word,
                            ), signed, few,
                        ),
                        Refl(),
                    ),
                    closing(
                        s, base, f, lambda v: named(v, items), lambda x: x,
                        marks_array(fuel, s, base, m, f, b, o, items, rows, few, known, stands, enough),
                    ),
                ),
            )


class Frames[k: Layout, m: Memory, p: Ptr, groups: List[List[Maybe[Nat]]]](Data):
    """A chain of registered frames, and what the slots of each one name."""


@dataclass(frozen=True)
class NoFrame[k: Layout, m: Memory](Frames[k, m, Null(), Nil()]):
    pass


@dataclass(frozen=True)
class Framed[k: Layout, m: Memory, b: Nat, items: List[Maybe[Nat]], rest: List[List[Maybe[Nat]]]](
    Frames[k, m, At(b, 0), Cons(items, rest)]
):
    map_: Ptr
    slots: Ptr
    next: Ptr
    apart: Eq[k.is_node(b), False]
    has_map: Eq[m.heap(b)(0), Link(map_)]
    has_slots: Eq[m.heap(b)(8), Link(slots)]
    has_next: Eq[m.heap(b)(16), Link(next)]
    frame: Mapped[k, m, map_, slots, items]
    more: Frames[k, m, next, rest]


def from_start(m: Memory, b: Nat, o: Nat, c: Cell, e: Eq[m.heap(b)(o), c]) -> Eq[cell(m, At(b, 0), o), c]:
    return rewrite(zero_add(o), e)


def link_now(
    s: Setting, base: Memory, g: Fn[Nat, Flags], m: Memory, stands: Stands[s, base, g, m], b: Nat, o: Nat, q: Ptr,
    apart: Eq[s.k.is_node(b), False], word: Eq[base.heap(b)(o), Link(q)],
) -> Eq[load_ptr(m, At(b, 0), o), Done(m, q)]:
    return reads_ptr(m, At(b, 0), o, q, from_start(m, b, o, Link(q), word_now(
        s, base, g, m, stands, b, o, Link(q), plain_apart(s.k.is_node(b), scratch_word(o), apart), Refl(), word
    )))


def marks_frames_3(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], p: Ptr, groups: List[List[Maybe[Nat]]],
    frames: Frames[s.k, base, p, groups], known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + work(groups) < fuel, True],
) -> Passed[s, base, f, lambda v: in_groups(v, groups), Unit, mark_runtime_roots_loop3(fuel, s.w, m, p)]:
    match fuel, p, groups, frames:
        case (0, _, _, _):
            return absurd(none_left(room(s.k, s.active, f, s.every) + work(groups), enough))
        case (_, Null(), Nil(), NoFrame()):
            return nothing_done(s, base, f, m, Tt(), mark_runtime_roots_loop3(fuel, s.w, m, p), Refl(), stands)
        case (_, At(b, 0), Cons(items, rest), Framed(map_, slots, next_, apart, has_map, has_slots, has_next, frame, more)):
            return ends_as(
                s, base, f, lambda v: in_groups(v, groups), mark_runtime_roots_loop3(fuel, s.w, m, p),
                bind(visit_mapped(fuel, s.w, m, map_, slots), lambda m: lambda _: bind(load_ptr(m, At(b, 0), 16), lambda m: (
                    lambda p: mark_runtime_roots_loop3(fuel - 1, s.w, m, p)
                ))),
                step(
                    link_now(s, base, f, m, stands, b, 0, map_, apart, has_map),
                    step(link_now(s, base, f, m, stands, b, 8, slots, apart, has_slots), Refl()),
                ),
                and_then(
                    s, base, f, lambda v: named(v, items), lambda v: in_groups(v, rest),
                    visit_mapped(fuel, s.w, m, map_, slots),
                    lambda m: lambda _: bind(load_ptr(m, At(b, 0), 16), lambda m: (
                        lambda p: mark_runtime_roots_loop3(fuel - 1, s.w, m, p)
                    )),
                    marks_mapped(
                        fuel, s, base, m, f, map_, slots, items, frame, known, stands,
                        part_fuel(room(s.k, s.active, f, s.every), many(items), work(rest), fuel, enough),
                    ),
                    lambda m2: lambda _: lambda g: lambda stands2: lambda less: ends_as(
                        s, base, g, lambda v: in_groups(v, rest),
                        bind(load_ptr(m2, At(b, 0), 16), lambda m: lambda p: mark_runtime_roots_loop3(fuel - 1, s.w, m, p)),
                        mark_runtime_roots_loop3(fuel - 1, s.w, m2, next_),
                        step(link_now(s, base, g, m2, stands2, b, 16, next_, apart, has_next), Refl()),
                        marks_frames_3(
                            fuel - 1, s, base, m2, g, next_, rest, more, known, stands2,
                            rest_fuel(
                                room(s.k, s.active, g, s.every), room(s.k, s.active, f, s.every), many(items), work(rest),
                                fuel - 1, less, enough,
                            ),
                        ),
                    ),
                ),
            )


def marks_frames_4(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], p: Ptr, groups: List[List[Maybe[Nat]]],
    frames: Frames[s.k, base, p, groups], known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + work(groups) < fuel, True],
) -> Passed[s, base, f, lambda v: in_groups(v, groups), Unit, mark_runtime_roots_loop4(fuel, s.w, m, p)]:
    match fuel, p, groups, frames:
        case (0, _, _, _):
            return absurd(none_left(room(s.k, s.active, f, s.every) + work(groups), enough))
        case (_, Null(), Nil(), NoFrame()):
            return nothing_done(s, base, f, m, Tt(), mark_runtime_roots_loop4(fuel, s.w, m, p), Refl(), stands)
        case (_, At(b, 0), Cons(items, rest), Framed(map_, slots, next_, apart, has_map, has_slots, has_next, frame, more)):
            return ends_as(
                s, base, f, lambda v: in_groups(v, groups), mark_runtime_roots_loop4(fuel, s.w, m, p),
                bind(visit_mapped(fuel, s.w, m, map_, slots), lambda m: lambda _: bind(load_ptr(m, At(b, 0), 16), lambda m: (
                    lambda p: mark_runtime_roots_loop4(fuel - 1, s.w, m, p)
                ))),
                step(
                    link_now(s, base, f, m, stands, b, 0, map_, apart, has_map),
                    step(link_now(s, base, f, m, stands, b, 8, slots, apart, has_slots), Refl()),
                ),
                and_then(
                    s, base, f, lambda v: named(v, items), lambda v: in_groups(v, rest),
                    visit_mapped(fuel, s.w, m, map_, slots),
                    lambda m: lambda _: bind(load_ptr(m, At(b, 0), 16), lambda m: (
                        lambda p: mark_runtime_roots_loop4(fuel - 1, s.w, m, p)
                    )),
                    marks_mapped(
                        fuel, s, base, m, f, map_, slots, items, frame, known, stands,
                        part_fuel(room(s.k, s.active, f, s.every), many(items), work(rest), fuel, enough),
                    ),
                    lambda m2: lambda _: lambda g: lambda stands2: lambda less: ends_as(
                        s, base, g, lambda v: in_groups(v, rest),
                        bind(load_ptr(m2, At(b, 0), 16), lambda m: lambda p: mark_runtime_roots_loop4(fuel - 1, s.w, m, p)),
                        mark_runtime_roots_loop4(fuel - 1, s.w, m2, next_),
                        step(link_now(s, base, g, m2, stands2, b, 16, next_, apart, has_next), Refl()),
                        marks_frames_4(
                            fuel - 1, s, base, m2, g, next_, rest, more, known, stands2,
                            rest_fuel(
                                room(s.k, s.active, g, s.every), room(s.k, s.active, f, s.every), many(items), work(rest),
                                fuel - 1, less, enough,
                            ),
                        ),
                    ),
                ),
            )


# -- handles -----------------------------------------------------------------

class Handles[k: Layout, m: Memory, p: Ptr, items: List[Maybe[Nat]]](Data):
    """The scheduler's chain of single slots."""


@dataclass(frozen=True)
class NoHandle[k: Layout, m: Memory](Handles[k, m, Null(), Nil()]):
    pass


@dataclass(frozen=True)
class Vacant[k: Layout, m: Memory, b: Nat, rest: List[Maybe[Nat]]](Handles[k, m, At(b, 0), Cons(Nothing(), rest)]):
    """A handle that its thread keeps for later."""
    next: Ptr
    apart: Eq[k.is_node(b), False]
    has_slot: Eq[m.heap(b)(0), Link(Null())]
    has_next: Eq[m.heap(b)(8), Link(next)]
    more: Handles[k, m, next, rest]


@dataclass(frozen=True)
class Handle[k: Layout, m: Memory, b: Nat, first: Maybe[Nat], rest: List[Maybe[Nat]]](
    Handles[k, m, At(b, 0), Cons(first, rest)]
):
    c: Nat
    o: Nat
    q: Ptr
    next: Ptr
    apart: Eq[k.is_node(b), False]
    has_slot: Eq[m.heap(b)(0), Link(At(c, o))]
    has_next: Eq[m.heap(b)(8), Link(next)]
    outside: Eq[k.is_node(c), False]
    word: Eq[m.heap(c)(o), Link(q)]
    names: Names[q, first]
    more: Handles[k, m, next, rest]


def follow(fuel: Nat, w: World, m: Memory, b: Nat, visited: Int) -> Out[Int]:
    return bind(load_ptr(m, At(b, 0), 8), lambda m: lambda p: visit_scheduler_root_slots_loop1(fuel, w, m, visited, p))


def marks_handles(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], p: Ptr, visited: Int, items: List[Maybe[Nat]],
    handles: Handles[s.k, base, p, items], known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + many(items) < fuel, True],
) -> Passed[s, base, f, lambda v: named(v, items), Int, visit_scheduler_root_slots_loop1(fuel, s.w, m, visited, p)]:
    match fuel, p, items, handles:
        case (0, _, _, _):
            return absurd(none_left(room(s.k, s.active, f, s.every) + many(items), enough))
        case (_, Null(), Nil(), NoHandle()):
            return ends_as(
                s, base, f, lambda v: nobody(v), visit_scheduler_root_slots_loop1(fuel, s.w, m, visited, p), Done(m, visited),
                Refl(), nothing_done(s, base, f, m, visited, Done(m, visited), Refl(), stands),
            )
        case (_, At(b, 0), Cons(Nothing(), rest), Vacant(next_, apart, has_slot, has_next, more)):
            return ends_as(
                s, base, f, lambda v: named(v, items), visit_scheduler_root_slots_loop1(fuel, s.w, m, visited, p),
                visit_scheduler_root_slots_loop1(fuel - 1, s.w, m, visited, next_),
                step(
                    link_now(s, base, f, m, stands, b, 0, Null(), apart, has_slot),
                    step(link_now(s, base, f, m, stands, b, 8, next_, apart, has_next), Refl()),
                ),
                marks_handles(
                    fuel - 1, s, base, m, f, next_, visited, rest, more, known, stands,
                    tail_fuel(
                        room(s.k, s.active, f, s.every), room(s.k, s.active, f, s.every), many(rest), fuel - 1,
                        itself(room(s.k, s.active, f, s.every)), enough,
                    ),
                ),
            )
        case (_, At(b, 0), Cons(first, rest), Handle(c, o, q, next_, apart, has_slot, has_next, outside, word, names, more)):
            return ends_as(
                s, base, f, lambda v: named(v, items), visit_scheduler_root_slots_loop1(fuel, s.w, m, visited, p),
                bind(
                    bind(mark_root_slot(fuel, s.w, m, At(c, o), nonneg(0)), lambda m: lambda _: Done(m, visited + nonneg(1))),
                    lambda m: lambda visited: follow(fuel - 1, s.w, m, b, visited),
                ),
                step(link_now(s, base, f, m, stands, b, 0, At(c, o), apart, has_slot), Refl()),
                and_then(
                    s, base, f, lambda v: is_item(v, first), lambda v: named(v, rest),
                    bind(mark_root_slot(fuel, s.w, m, At(c, o), nonneg(0)), lambda m: lambda _: Done(m, visited + nonneg(1))),
                    lambda m: lambda visited: follow(fuel - 1, s.w, m, b, visited),
                    closing(
                        s, base, f, lambda v: is_item(v, first), lambda _: visited + nonneg(1),
                        marks_slot(
                            fuel, s, base, m, f, c, o, nonneg(0), q, first,
                            reads_ptr(m, At(c, o), 0, q, word_now(
                                s, base, f, m, stands, c, o, Link(q), plain_apart(s.k.is_node(c), scratch_word(o), outside),
                                Refl(), word,
                            )),
                            names, known, stands, head_fuel(room(s.k, s.active, f, s.every), many(items), fuel, enough),
                        ),
                    ),
                    lambda m2: lambda more_: lambda g: lambda stands2: lambda less: ends_as(
                        s, base, g, lambda v: named(v, rest), follow(fuel - 1, s.w, m2, b, more_),
                        visit_scheduler_root_slots_loop1(fuel - 1, s.w, m2, more_, next_),
                        step(link_now(s, base, g, m2, stands2, b, 8, next_, apart, has_next), Refl()),
                        marks_handles(
                            fuel - 1, s, base, m2, g, next_, more_, rest, more, known, stands2,
                            tail_fuel(
                                room(s.k, s.active, g, s.every), room(s.k, s.active, f, s.every), many(rest), fuel - 1, less,
                                enough,
                            ),
                        ),
                    ),
                ),
            )
