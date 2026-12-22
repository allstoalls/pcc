"""The third loop of the recheck: it marks every seed of the batch and all that the seeds lead to."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import both, nat_eq_true, zero_add
from pcc.proof.collection import Member
from pcc.proof.collector_batch import (
    Blank, Cleared as Emptied, End, Entries, Object, array_word, inside_array, length, next_size, node_owner, own, past_array,
)
from pcc.proof.collector_marking import Known, Knows
from pcc.proof.collector_progress import (
    Grown, Settled, covered_stays, grown_same, grown_twice, lit, room, room_shrinks, seen, seen_stays, settled_stays,
)
from pcc.proof.collector_reach import Reach, fixed, mark_reachable_marks
from pcc.proof.collector_refinement import (
    Clear, Frame, Indexed, Layout, Reads, Scratched, branch, count_of, covered, look, otherwise, reads_count, reads_flags,
    reads_ptr, state_of, step, true_is_false,
)
from pcc.proof.collector_source import pcc_gc_backend0_mark_reachable, recheck_batch_loop3
from pcc.proof.collector_verdict import listed
from pcc.proof.memory import (
    At, Bits, Count, Done, Flags, Link, Memory, Null, Out, Ptr, State, World, bind, flags_and, flags_zero, load_i32,
    load_i64, load_ptr,
)
from pcc.proof.prelude import (
    Cons, Empty, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Or, Refl, Tt, Unit, absurd, cong, subst, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, linear, nonneg, suc


# -- one node ----------------------------------------------------------------

def unfinished(f: Flags) -> Bool:
    """The source's test that no finalizer ran for the object."""
    return flags_zero(flags_and(f, Bits(False, False, False, True, False, False, False)))


def wanted(count: Int, total: Nat, f: Flags) -> Bool:
    """Whether the loop starts a marking pass at the object."""
    return nonneg(0) < count or (total == 0 and unfinished(f))


def ask(m: Memory, node: Ptr, o: Ptr, count: Int) -> Out[Bool]:
    return Done(m, True) if nonneg(0) < count else bind(load_i64(m, o, 0), lambda m: lambda total: bind(
        bind(load_i32(m, node, 16), lambda m: lambda bits: Done(
            m, flags_zero(flags_and(bits, Bits(False, False, False, True, False, False, False)))
        )) if total == nonneg(0) else Done(m, False),
        lambda m: lambda answer: Done(m, answer),
    ))


def act(fuel: Nat, w: World, m: Memory, o: Ptr, go: Bool) -> Out[Unit]:
    return (
        bind(pcc_gc_backend0_mark_reachable(fuel, w, m, o), lambda m: lambda _: Done(m, Tt())) if go else Done(m, Tt())
    )


def visit_node(fuel: Nat, w: World, m: Memory, node: Ptr) -> Out[Unit]:
    return bind(load_ptr(m, node, 0), lambda m: lambda o: bind(
        load_i64(m, node, 8), lambda m: lambda count: bind(ask(m, node, o, count), lambda m: lambda go: bind(
            act(fuel, w, m, o, go), lambda m: lambda _: Done(m, Tt())
        ))
    ))


def asks_total(m: Memory, n: Nat, total: Nat, f: Flags, state: Eq[m.heap(n)(16), State(f)]) -> Eq[
    bind(
        bind(load_i32(m, At(n, 0), 16), lambda m: lambda bits: Done(
            m, flags_zero(flags_and(bits, Bits(False, False, False, True, False, False, False)))
        )) if nonneg(total) == nonneg(0) else Done(m, False),
        lambda m: lambda answer: Done(m, answer),
    ),
    Done(m, total == 0 and unfinished(f)),
]:
    match total:
        case 0:
            return step(step(reads_flags(m, At(n, 0), 16, f, state), Refl()), Refl())
        case _:
            return Refl()


def asks_when(
    m: Memory, n: Nat, u: Nat, count: Int, total: Nat, f: Flags, state: Eq[m.heap(n)(16), State(f)],
    counted: Eq[m.heap(u)(0), Count(nonneg(total))], more: Bool, e: Eq[nonneg(0) < count, more],
) -> Eq[ask(m, At(n, 0), At(u, 0), count), Done(m, wanted(count, total, f))]:
    match more:
        case True:
            return trans(branch(e, Refl()), cong(lambda b: Done(m, b or (total == 0 and unfinished(f))), sym(e)))
        case False:
            return trans(
                otherwise(e, step(reads_count(m, At(u, 0), 0, nonneg(total), counted), asks_total(m, n, total, f, state))),
                cong(lambda b: Done(m, b or (total == 0 and unfinished(f))), sym(e)),
            )


def asks(
    m: Memory, n: Nat, u: Nat, count: Int, total: Nat, f: Flags, state: Eq[m.heap(n)(16), State(f)],
    counted: Eq[m.heap(u)(0), Count(nonneg(total))],
) -> Eq[ask(m, At(n, 0), At(u, 0), count), Done(m, wanted(count, total, f))]:
    return asks_when(m, n, u, count, total, f, state, counted, nonneg(0) < count, Refl())


def visits_node(
    fuel: Nat, w: World, m: Memory, n: Nat, u: Nat, count: Int, total: Nat, f: Flags, go: Bool, end: Memory,
    owner: Eq[load_ptr(m, At(n, 0), 0), Done(m, At(u, 0))], scratch: Eq[m.heap(n)(8), Count(count)],
    state: Eq[m.heap(n)(16), State(f)], counted: Eq[m.heap(u)(0), Count(nonneg(total))],
    e: Eq[wanted(count, total, f), go], ended: Eq[act(fuel, w, m, At(u, 0), go), Done(end, Tt())],
) -> Eq[visit_node(fuel, w, m, At(n, 0)), Done(end, Tt())]:
    return step(owner, step(reads_count(m, At(n, 0), 8, count, scratch), step(
        trans(asks(m, n, u, count, total, f, state, counted), cong(lambda b: Done(m, b), e)), step(ended, Refl())
    )))


# -- marks do not change the answer ------------------------------------------

def lit_unfinished(f: Flags) -> Eq[unfinished(lit(f)), unfinished(f)]:
    match f:
        case Bits(_, _, _, _, _, _, _):
            return Refl()


def unfinished_stays(a: Flags, b: Flags, p: Or[Eq[b, a], Eq[b, lit(a)]]) -> Eq[unfinished(b), unfinished(a)]:
    match p:
        case Inl(x):
            return cong(lambda f: unfinished(f), x)
        case Inr(x):
            return trans(cong(lambda f: unfinished(f), x), lit_unfinished(a))


def wanted_stays(count: Int, total: Nat, a: Flags, b: Flags, p: Or[Eq[b, a], Eq[b, lit(a)]]) -> Eq[
    wanted(count, total, b), wanted(count, total, a)
]:
    return cong(lambda u: nonneg(0) < count or (total == 0 and u), unfinished_stays(a, b, p))


# -- the loop ----------------------------------------------------------------

class Seeded[
    k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], before: Memory, left: Fn[Nat, Int],
    f: Fn[Nat, Flags], items: List[Maybe[Nat]], out: Out[Unit],
](Data):
    """``out`` is a normal end; every wanted object of ``items`` is marked, and new marks are closed."""


@dataclass(frozen=True)
class Seeds[
    k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], before: Memory, left: Fn[Nat, Int],
    f: Fn[Nat, Flags], items: List[Maybe[Nat]], out: Out[Unit],
](Seeded[k, active, refs, total, before, left, f, items, out]):
    after: Memory
    g: Fn[Nat, Flags]
    ended: Eq[out, Done(after, Tt())]
    scratch: Scratched[k, active, g, after, left]
    frame: Frame(k, before, after)
    grown: Grown(f, g)
    leaves: Pi[Nat, lambda v: Fn[
        Eq[seen(g(v)), True], Or[Eq[seen(f(v)), True], Settled(k, active, refs, g, v)]
    ]]
    sees: Pi[Nat, lambda v: Fn[
        Eq[listed(v, items), True], Eq[covered(k, active, f, v), True], Eq[wanted(left(v), total(v), f(v)), True],
        Eq[seen(g(v)), True],
    ]]


def leaves_twice(
    k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], f: Fn[Nat, Flags], g: Fn[Nat, Flags], h: Fn[Nat, Flags], v: Nat,
    grown: Grown(g, h), first: Fn[Eq[seen(g(v)), True], Or[Eq[seen(f(v)), True], Settled(k, active, refs, g, v)]],
    second: Or[Eq[seen(g(v)), True], Settled(k, active, refs, h, v)],
) -> Or[Eq[seen(f(v)), True], Settled(k, active, refs, h, v)]:
    match second:
        case Inr(settled):
            return Inr(settled)
        case Inl(old):
            match first(old):
                case Inl(older):
                    return Inl(older)
                case Inr(settled):
                    return Inr(settled_stays(k, active, refs, g, h, grown, v, settled))


def listed_later(same: Bool, later: Bool, e: Eq[same or later, True], no: Eq[same, False]) -> Eq[later, True]:
    match no:
        case Refl():
            return e


def sees_twice(
    k: Layout, active: Flags, total: Fn[Nat, Nat], left: Fn[Nat, Int], f: Fn[Nat, Flags], g: Fn[Nat, Flags],
    h: Fn[Nat, Flags], u: Nat, rest: List[Maybe[Nat]], v: Nat, grown: Grown(f, g), grown2: Grown(g, h),
    here: Eq[listed(v, Cons(Just(u), rest)), True], cover: Eq[covered(k, active, f, v), True],
    want: Eq[wanted(left(v), total(v), f(v)), True],
    first: Fn[Eq[covered(k, active, f, u), True], Eq[wanted(left(u), total(u), f(u)), True], Eq[seen(g(u)), True]],
    others: Fn[
        Eq[listed(v, rest), True], Eq[covered(k, active, g, v), True], Eq[wanted(left(v), total(v), g(v)), True],
        Eq[seen(h(v)), True],
    ],
) -> Eq[seen(h(v)), True]:
    match look(v == u):
        case Inl(same):
            return seen_stays(g(v), h(v), grown2(v), subst(
                lambda x: Fn[
                    Eq[covered(k, active, f, x), True], Eq[wanted(left(x), total(x), f(x)), True], Eq[seen(g(x)), True]
                ],
                sym(nat_eq_true(v, u, same)), first,
            )(cover)(want))
        case Inr(other):
            return others(listed_later(v == u, listed(v, rest), here, other))(
                trans(covered_stays(k, active, f, g, grown, v), cover)
            )(trans(wanted_stays(left(v), total(v), f(v), g(v), grown(v)), want))


def fuel_left(a: Nat, b: Nat, n: Nat, fuel: Nat, p: Eq[a <= b, True], q: Eq[b + suc(n) < suc(fuel), True]) -> Eq[
    a + n < fuel, True
]:
    return linear(p, q)


def fuel_same(b: Nat, n: Nat, fuel: Nat, q: Eq[b + suc(n) < suc(fuel), True]) -> Eq[b + n < fuel, True]:
    return linear(q)


def fuel_room(b: Nat, n: Nat, fuel: Nat, q: Eq[b + n < fuel, True]) -> Eq[b < fuel, True]:
    return linear(q)


def no_fuel_left(n: Nat, e: Eq[n < 0, True]) -> Empty:
    return linear(e)


def marks_seeds(
    fuel: Nat, w: World, k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], every: List[Nat], total: Fn[Nat, Nat],
    before: Memory, left: Fn[Nat, Int], m: Memory, f: Fn[Nat, Flags], array: Nat, base: Nat, i: Nat, n: Nat,
    items: List[Maybe[Nat]], index: Indexed[w, k],
    reads: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Reads[k, before, w.slots_of(At(v, 0)), refs(v)]]],
    members: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Member[v, every]]], clear: Clear(k, before),
    entries: Entries[w, k, before, refs, total, array, base, i, items], scratch: Scratched[k, active, f, m, left],
    frame: Frame(k, before, m), apart: Eq[k.is_node(array), False], size: Eq[n, i + length(items)],
    enough: Eq[room(k, active, f, every) + length(items) < fuel, True],
) -> Seeded[
    k, active, refs, total, before, left, f, items,
    recheck_batch_loop3(fuel, w, m, At(array, base), nonneg(n), nonneg(i)),
]:
    match fuel, items, entries:
        case (0, _, _):
            return absurd(no_fuel_left(room(k, active, f, every) + length(items), enough))
        case (_, Nil(), End()):
            return Seeds(
                m, f, otherwise(past_array(i, n, size), Refl()), scratch, frame, grown_same(f), lambda v: lambda e: Inl(e),
                lambda v: lambda here: lambda _: lambda _: absurd(true_is_false(False, here, Refl())),
            )
        case (_, Cons(Nothing(), rest), Blank(word, more)):
            match marks_seeds(
                fuel - 1, w, k, active, refs, every, total, before, left, m, f, array, base, suc(i), n, rest, index, reads,
                members, clear, more, scratch, frame, apart, next_size(i, n, length(rest), size),
                fuel_same(room(k, active, f, every), length(rest), fuel - 1, enough),
            ):
                case Seeds(after, g, ended, last, whole, grown, leaves, sees):
                    return Seeds(after, g, branch(inside_array(i, n, length(rest), size), step(
                        reads_ptr(m, At(array, base + i * 8), 0, Null(), trans(
                            array_word(k, before, m, frame, array, base + i * 8, apart), word
                        )),
                        ended,
                    )), last, whole, grown, leaves, sees)
        case (_, Cons(Nothing(), rest), Emptied(b, word, empty, more)):
            match marks_seeds(
                fuel - 1, w, k, active, refs, every, total, before, left, m, f, array, base, suc(i), n, rest, index, reads,
                members, clear, more, scratch, frame, apart, next_size(i, n, length(rest), size),
                fuel_same(room(k, active, f, every), length(rest), fuel - 1, enough),
            ):
                case Seeds(after, g, ended, last, whole, grown, leaves, sees):
                    return Seeds(after, g, branch(inside_array(i, n, length(rest), size), step(
                        reads_ptr(m, At(array, base + i * 8), 0, At(b, 0), trans(
                            array_word(k, before, m, frame, array, base + i * 8, apart), word
                        )),
                        step(
                            step(reads_ptr(m, At(b, 0), 0, Null(), trans(node_owner(k, before, m, frame, b), empty)), Refl()),
                            ended,
                        ),
                    )), last, whole, grown, leaves, sees)
        case (_, Cons(Just(u), rest), Object(known, word, owner, plain, counted, _, more)):
            match look(wanted(left(u), total(u), f(u))):
                case Inr(skip):
                    match marks_seeds(
                        fuel - 1, w, k, active, refs, every, total, before, left, m, f, array, base, suc(i), n, rest, index,
                        reads, members, clear, more, scratch, frame, apart, next_size(i, n, length(rest), size),
                        fuel_same(room(k, active, f, every), length(rest), fuel - 1, enough),
                    ):
                        case Seeds(after, g, ended, last, whole, grown, leaves, sees):
                            return Seeds(
                                after, g,
                                branch(inside_array(i, n, length(rest), size), step(
                                    reads_ptr(m, At(array, base + i * 8), 0, At(k.node(u), 0), trans(
                                        array_word(k, before, m, frame, array, base + i * 8, apart), word
                                    )),
                                    step(step(own(k, before, m, frame, u, owner), Refl()), step(
                                        visits_node(
                                            fuel, w, m, k.node(u), u, left(u), total(u), f(u), False, m,
                                            own(k, before, m, frame, u, owner), count_of(scratch, u, known),
                                            state_of(scratch, u, known),
                                            trans(array_word(k, before, m, frame, u, 0, plain), counted), skip, Refl(),
                                        ),
                                        ended,
                                    )),
                                )),
                                last, whole, grown, leaves,
                                lambda v: lambda here: lambda cover: lambda want: sees_twice(
                                    k, active, total, left, f, f, g, u, rest, v, grown_same(f), grown, here, cover, want,
                                    lambda _: lambda yes: absurd(true_is_false(wanted(left(u), total(u), f(u)), yes, skip)),
                                    sees(v),
                                ),
                            )
                case Inl(go):
                    match mark_reachable_marks(
                        fuel, w, k, active, refs, every, before, left, m, f, u, Knows(index, reads, members, clear), scratch,
                        frame, fuel_room(room(k, active, f, every), suc(length(rest)), fuel, enough),
                    ):
                        case Reach(middle, h, ended1, scratch1, frame1, grown1, leaves1, sees1):
                            match marks_seeds(
                                fuel - 1, w, k, active, refs, every, total, before, left, middle, h, array, base, suc(i), n,
                                rest, index, reads, members, clear, more, scratch1, frame1, apart,
                                next_size(i, n, length(rest), size),
                                fuel_left(
                                    room(k, active, h, every), room(k, active, f, every), length(rest), fuel - 1,
                                    room_shrinks(k, active, f, h, grown1, every), enough,
                                ),
                            ):
                                case Seeds(after, g, ended, last, whole, grown, leaves, sees):
                                    return Seeds(
                                        after, g,
                                        branch(inside_array(i, n, length(rest), size), step(
                                            reads_ptr(m, At(array, base + i * 8), 0, At(k.node(u), 0), trans(
                                                array_word(k, before, m, frame, array, base + i * 8, apart), word
                                            )),
                                            step(step(own(k, before, m, frame, u, owner), Refl()), step(
                                                visits_node(
                                                    fuel, w, m, k.node(u), u, left(u), total(u), f(u), True, middle,
                                                    own(k, before, m, frame, u, owner), count_of(scratch, u, known),
                                                    state_of(scratch, u, known),
                                                    trans(array_word(k, before, m, frame, u, 0, plain), counted), go,
                                                    step(ended1, Refl()),
                                                ),
                                                ended,
                                            )),
                                        )),
                                        last, whole, grown_twice(f, h, g, grown1, grown),
                                        lambda v: lambda e: leaves_twice(
                                            k, active, refs, f, h, g, v, grown, leaves1(v), leaves(v)(e)
                                        ),
                                        lambda v: lambda here: lambda cover: lambda want: sees_twice(
                                            k, active, total, left, f, h, g, u, rest, v, grown1, grown, here, cover, want,
                                            lambda c: lambda _: sees1(c), sees(v),
                                        ),
                                    )
