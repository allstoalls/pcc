"""The runtime's roots: the frames of native code, which a visitor walks through a record on the stack."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import zero_add
from pcc.proof.collector_batch import inside_array, next_size, past_array
from pcc.proof.collector_marking import Known
from pcc.proof.collector_passes import (
    Fresh, Pass, Passed, Stand, Stands, and_then, ends_as, nobody, nothing_done, word_now,
)
from pcc.proof.collector_progress import Grown, Settled, room, seen
from pcc.proof.collector_refinement import (
    Layout, and_false, branch, covered, otherwise, reads_count, reads_ptr, scratch_word, step,
)
from pcc.proof.collector_roots import (
    Slots, Holds, NoMore, closing, head_fuel, in_groups, is_item, itself, many, marks_slot, named, none_left, part_fuel,
    plain_apart, rest_fuel, tail_fuel, work,
)
from pcc.proof.collector_source import (
    mark_root_slot, pcc_gc_visit_mapped_root_slots, pcc_gc_visit_mapped_root_slots_loop1,
    pcc_gc_visit_one_native_root_frame_loop1,
)
from pcc.proof.collector_worklist import Setting
from pcc.proof.memory import (
    At, Cell, Count, Done, Flags, Link, Memory, Null, Out, Ptr, World, bind, is_gone, is_null,
)
from pcc.proof.prelude import (
    Cons, Empty, Eq, Inl, Inr, List, Maybe, Nil, Or, Refl, Tt, Unit, absurd, subst, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, linear, nonneg, suc


# -- words that were there before the visit ----------------------------------

def Held(s: Setting, old: Memory, base: Memory) -> Type:
    """What ``old`` holds outside the scratch words, ``base`` holds too."""
    return Pi[Nat, lambda b: Pi[Nat, lambda o: Pi[Cell, lambda c: Fn[
        Eq[s.k.is_node(b) and scratch_word(o), False], Eq[is_gone(c), False], Eq[old.heap(b)(o), c], Eq[base.heap(b)(o), c],
    ]]]]


def held_word(
    s: Setting, old: Memory, base: Memory, g: Fn[Nat, Flags], m: Memory, held: Held(s, old, base), stands: Stands[s, base, g, m],
    b: Nat, o: Nat, c: Cell, apart: Eq[s.k.is_node(b), False], some: Eq[is_gone(c), False], word: Eq[old.heap(b)(o), c],
) -> Eq[m.heap(b)(o), c]:
    return word_now(
        s, base, g, m, stands, b, o, c, plain_apart(s.k.is_node(b), scratch_word(o), apart), some,
        held(b)(o)(c)(plain_apart(s.k.is_node(b), scratch_word(o), apart))(some)(word),
    )


# -- one array of slots ------------------------------------------------------

def slot_loop(fuel: Nat, w: World, m: Memory, b: Nat, o: Nat, n: Nat, borrowed: Int, result: Int, i: Nat) -> Out[Int]:
    return pcc_gc_visit_mapped_root_slots_loop1(
        fuel, w, m, nonneg(n), At(b, o), Null(), borrowed, nonneg(6), nonneg(0), result, nonneg(i)
    )


def visits_slots(
    fuel: Nat, s: Setting, old: Memory, base: Memory, held: Held(s, old, base), m: Memory, f: Fn[Nat, Flags], b: Nat, o: Nat,
    borrowed: Int, result: Int, i: Nat, n: Nat, items: List[Maybe[Nat]], rows: Slots[s.k, old, b, o, i, items],
    size: Eq[n, i + many(items)], known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + many(items) < fuel, True],
) -> Passed[s, base, f, lambda v: named(v, items), Int, slot_loop(fuel, s.w, m, b, o, n, borrowed, result, i)]:
    match fuel, items, rows:
        case (0, _, _):
            return absurd(none_left(room(s.k, s.active, f, s.every) + many(items), enough))
        case (_, Nil(), NoMore()):
            return nothing_done(
                s, base, f, m, result, slot_loop(fuel, s.w, m, b, o, n, borrowed, result, i),
                otherwise(past_array(i, n, size), Refl()), stands,
            )
        case (_, Cons(first, rest), Holds(q, apart, word, names, more)):
            return ends_as(
                s, base, f, lambda v: named(v, items), slot_loop(fuel, s.w, m, b, o, n, borrowed, result, i),
                bind(
                    bind(mark_root_slot(fuel, s.w, m, At(b, o), nonneg(i) * nonneg(8)), lambda m: lambda _: Done(m, nonneg(0))),
                    lambda m: lambda _: slot_loop(fuel - 1, s.w, m, b, o, n, borrowed, result, suc(i)),
                ),
                branch(inside_array(i, n, many(rest), size), Refl()),
                and_then(
                    s, base, f, lambda v: is_item(v, first), lambda v: named(v, rest),
                    bind(mark_root_slot(fuel, s.w, m, At(b, o), nonneg(i) * nonneg(8)), lambda m: lambda _: Done(m, nonneg(0))),
                    lambda m: lambda _: slot_loop(fuel - 1, s.w, m, b, o, n, borrowed, result, suc(i)),
                    closing(
                        s, base, f, lambda v: is_item(v, first), lambda _: nonneg(0),
                        marks_slot(
                            fuel, s, base, m, f, b, o, nonneg(i) * nonneg(8), q, first,
                            reads_ptr(m, At(b, o + i * 8), 0, q, held_word(
                                s, old, base, f, m, held, stands, b, o + i * 8, Link(q), apart, Refl(), word,
                            )),
                            names, known, stands, head_fuel(room(s.k, s.active, f, s.every), many(items), fuel, enough),
                        ),
                    ),
                    lambda m2: lambda _: lambda g: lambda stands2: lambda less: visits_slots(
                        fuel - 1, s, old, base, held, m2, g, b, o, borrowed, result, suc(i), n, rest, more,
                        next_size(i, n, many(rest), size), known, stands2,
                        tail_fuel(
                            room(s.k, s.active, g, s.every), room(s.k, s.active, f, s.every), many(rest), fuel - 1, less, enough
                        ),
                    ),
                ),
            )


def visit(fuel: Nat, w: World, m: Memory, n: Nat, slots: Ptr, borrowed: Int) -> Out[Int]:
    return pcc_gc_visit_mapped_root_slots(fuel, w, m, nonneg(n), slots, Null(), borrowed, nonneg(6), nonneg(0))


def visits_array(
    fuel: Nat, s: Setting, old: Memory, base: Memory, held: Held(s, old, base), m: Memory, f: Fn[Nat, Flags], b: Nat, o: Nat,
    borrowed: Int, p: Nat, first: Maybe[Nat], rest: List[Maybe[Nat]], rows: Slots[s.k, old, b, o, 0, Cons(first, rest)],
    size: Eq[p, many(rest)], known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + suc(many(rest)) < fuel, True],
) -> Passed[s, base, f, lambda v: named(v, Cons(first, rest)), Int, visit(fuel, s.w, m, suc(p), At(b, o), borrowed)]:
    match size:
        case Refl():
            return closing(
                s, base, f, lambda v: named(v, Cons(first, rest)), lambda _: nonneg(suc(p)),
                visits_slots(
                    fuel, s, old, base, held, m, f, b, o, borrowed, nonneg(0), 0, suc(p), Cons(first, rest), rows,
                    sym(zero_add(suc(p))), known, stands, enough,
                ),
            )


# -- the ranges of one frame -------------------------------------------------

class Range[k: Layout, m: Memory, q: Ptr, z: Int, items: List[Maybe[Nat]]](Data):
    """The slots at ``q``. The count ``z`` is negative when the frame borrows them."""


@dataclass(frozen=True)
class NoArray[k: Layout, m: Memory, z: Int](Range[k, m, Null(), z, Nil()]):
    pass


@dataclass(frozen=True)
class NoItems[k: Layout, m: Memory, q: Ptr](Range[k, m, q, nonneg(0), Nil()]):
    pass


@dataclass(frozen=True)
class Array[k: Layout, m: Memory, b: Nat, o: Nat, z: Int, first: Maybe[Nat], rest: List[Maybe[Nat]]](
    Range[k, m, At(b, o), z, Cons(first, rest)]
):
    signed: Or[Eq[z, nonneg(suc(many(rest)))], Eq[z, nonneg(0) - nonneg(suc(many(rest)))]]
    rows: Slots[k, m, b, o, 0, Cons(first, rest)]


class Ranges[k: Layout, m: Memory, b: Nat, o: Nat, i: Nat, groups: List[List[Maybe[Nat]]]](Data):
    """A table of ranges from index ``i`` on."""


@dataclass(frozen=True)
class NoRange[k: Layout, m: Memory, b: Nat, o: Nat, i: Nat](Ranges[k, m, b, o, i, Nil()]):
    pass


@dataclass(frozen=True)
class ARange[k: Layout, m: Memory, b: Nat, o: Nat, i: Nat, items: List[Maybe[Nat]], rest: List[List[Maybe[Nat]]]](
    Ranges[k, m, b, o, i, Cons(items, rest)]
):
    q: Ptr
    z: Int
    apart: Eq[k.is_node(b), False]
    has_slots: Eq[m.heap(b)(o + i * 16), Link(q)]
    has_count: Eq[m.heap(b)(o + i * 16 + 8), Count(z)]
    range_: Range[k, m, q, z, items]
    more: Ranges[k, m, b, o, suc(i), rest]


def range_loop(fuel: Nat, w: World, m: Memory, frame: Ptr, table: Ptr, i: Nat, result: Int) -> Out[Int]:
    return pcc_gc_visit_one_native_root_frame_loop1(
        fuel, w, m, frame, nonneg(6), nonneg(0), table, nonneg(i), result
    )


def add_array(fuel: Nat, w: World, m: Memory, q: Ptr, z: Int, borrowed: Int, result: Int) -> Out[Int]:
    return bind(
        pcc_gc_visit_mapped_root_slots(fuel, w, m, z, q, Null(), borrowed, nonneg(6), nonneg(0)),
        lambda m: lambda t: Done(m, result + t),
    ) if not is_null(q) and nonneg(0) < z else Done(m, result)


def one_range(fuel: Nat, w: World, m: Memory, q: Ptr, z: Int, result: Int) -> Out[Int]:
    return (
        add_array(fuel, w, m, q, nonneg(0) - z, nonneg(1), result) if z < nonneg(0)
        else add_array(fuel, w, m, q, z, nonneg(0), result)
    )


def one_way[A: Type](b: Bool, x: A) -> Eq[x if b else x, x]:
    match b:
        case True:
            return Refl()
        case False:
            return Refl()


def plus(a: Int, b: Int) -> Int:
    return a + b


def never[A: Type](a: Bool, x: A, y: A) -> Eq[x if a and False else y, y]:
    return otherwise(and_false(a), Refl())


def visits_range(
    fuel: Nat, s: Setting, old: Memory, base: Memory, held: Held(s, old, base), m: Memory, f: Fn[Nat, Flags], q: Ptr, z: Int,
    result: Int, items: List[Maybe[Nat]], range_: Range[s.k, old, q, z, items], known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + many(items) < fuel, True],
) -> Passed[s, base, f, lambda v: named(v, items), Int, one_range(fuel, s.w, m, q, z, result)]:
    match q, z, items, range_:
        case (Null(), _, Nil(), NoArray()):
            return nothing_done(
                s, base, f, m, result, one_range(fuel, s.w, m, q, z, result), one_way(z < nonneg(0), Done(m, result)), stands
            )
        case (_, _, Nil(), NoItems()):
            return nothing_done(
                s, base, f, m, result, one_range(fuel, s.w, m, q, nonneg(0), result),
                never(not is_null(q), Done(m, result + nonneg(0)), Done(m, result)), stands,
            )
        case (At(b, o), _, Cons(first, rest), Array(Inl(Refl()), rows)):
            return closing(
                s, base, f, lambda v: named(v, items), lambda t: plus(result, t),
                visits_array(
                    fuel, s, old, base, held, m, f, b, o, nonneg(0), many(rest), first, rest, rows, Refl(), known, stands, enough
                ),
            )
        case (At(b, o), _, Cons(first, rest), Array(Inr(Refl()), rows)):
            return closing(
                s, base, f, lambda v: named(v, items), lambda t: plus(result, t),
                visits_array(
                    fuel, s, old, base, held, m, f, b, o, nonneg(1), 0 + many(rest), first, rest, rows, zero_add(many(rest)),
                    known, stands, enough,
                ),
            )


def either_way[A: Type, B: Type](b: Bool, x: Out[A], y: Out[A], then: Fn[Memory, A, Out[B]]) -> Eq[
    bind(x, then) if b else bind(y, then), bind(x if b else y, then)
]:
    match b:
        case True:
            return Refl()
        case False:
            return Refl()


def split_range[A: Type](fuel: Nat, w: World, m: Memory, q: Ptr, z: Int, result: Int, then: Fn[Memory, Int, Out[A]]) -> Eq[
    bind(add_array(fuel, w, m, q, nonneg(0) - z, nonneg(1), result), then) if z < nonneg(0)
    else bind(add_array(fuel, w, m, q, z, nonneg(0), result), then),
    bind(one_range(fuel, w, m, q, z, result), then),
]:
    return either_way(
        z < nonneg(0), add_array(fuel, w, m, q, nonneg(0) - z, nonneg(1), result),
        add_array(fuel, w, m, q, z, nonneg(0), result), then,
    )


def visits_ranges(
    fuel: Nat, s: Setting, old: Memory, base: Memory, held: Held(s, old, base), m: Memory, f: Fn[Nat, Flags], a: Nat, d: Nat,
    b: Nat, o: Nat, i: Nat, n: Nat, result: Int, groups: List[List[Maybe[Nat]]], outside: Eq[s.k.is_node(a), False],
    has_size: Eq[old.heap(a)(d + 16), Count(nonneg(n))], table: Ranges[s.k, old, b, o, i, groups],
    size: Eq[n, i + many(groups)], known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + work(groups) < fuel, True],
) -> Passed[s, base, f, lambda v: in_groups(v, groups), Int, range_loop(fuel, s.w, m, At(a, d), At(b, o), i, result)]:
    match fuel, groups, table:
        case (0, _, _):
            return absurd(none_left(room(s.k, s.active, f, s.every) + work(groups), enough))
        case (_, Nil(), NoRange()):
            return nothing_done(
                s, base, f, m, result, range_loop(fuel, s.w, m, At(a, d), At(b, o), i, result),
                step(
                    reads_count(m, At(a, d), 16, nonneg(n), held_word(
                        s, old, base, f, m, held, stands, a, d + 16, Count(nonneg(n)), outside, Refl(), has_size
                    )),
                    otherwise(past_array(i, n, size), Refl()),
                ),
                stands,
            )
        case (_, Cons(items, rest), ARange(q, z, apart, has_slots, has_count, range_, more)):
            return ends_as(
                s, base, f, lambda v: in_groups(v, groups), range_loop(fuel, s.w, m, At(a, d), At(b, o), i, result),
                bind(
                    one_range(fuel, s.w, m, q, z, result),
                    lambda m: lambda r: range_loop(fuel - 1, s.w, m, At(a, d), At(b, o), suc(i), r),
                ),
                step(
                    reads_count(m, At(a, d), 16, nonneg(n), held_word(
                        s, old, base, f, m, held, stands, a, d + 16, Count(nonneg(n)), outside, Refl(), has_size
                    )),
                    branch(
                        inside_array(i, n, many(rest), size),
                        step(
                            reads_ptr(m, At(b, o + i * 16), 0, q, held_word(
                                s, old, base, f, m, held, stands, b, o + i * 16, Link(q), apart, Refl(), has_slots
                            )),
                            step(
                                reads_count(m, At(b, o + i * 16), 8, z, held_word(
                                    s, old, base, f, m, held, stands, b, o + i * 16 + 8, Count(z), apart, Refl(), has_count
                                )),
                                split_range(
                                    fuel, s.w, m, q, z, result,
                                    lambda m: lambda r: range_loop(fuel - 1, s.w, m, At(a, d), At(b, o), suc(i), r),
                                ),
                            ),
                        ),
                    ),
                ),
                and_then(
                    s, base, f, lambda v: named(v, items), lambda v: in_groups(v, rest), one_range(fuel, s.w, m, q, z, result),
                    lambda m: lambda r: range_loop(fuel - 1, s.w, m, At(a, d), At(b, o), suc(i), r),
                    visits_range(
                        fuel, s, old, base, held, m, f, q, z, result, items, range_, known, stands,
                        part_fuel(room(s.k, s.active, f, s.every), many(items), work(rest), fuel, enough),
                    ),
                    lambda m2: lambda r: lambda g: lambda stands2: lambda less: visits_ranges(
                        fuel - 1, s, old, base, held, m2, g, a, d, b, o, suc(i), n, r, rest, outside, has_size, more,
                        next_size(i, n, many(rest), size), known, stands2,
                        rest_fuel(
                            room(s.k, s.active, g, s.every), room(s.k, s.active, f, s.every), many(items), work(rest), fuel - 1,
                            less, enough,
                        ),
                    ),
                ),
            )
