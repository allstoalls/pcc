"""``recheck_batch`` as a whole: what it leaves unmarked can be freed."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, band_right, both, nat_eq_refl, zero_add
from pcc.proof.candidate_revalidation import positive, residual
from pcc.proof.collection import Edge, First, Later, Member, Ref, clash, inside, not_true, or_cases, or_left, or_right, reclaimed, tally_hit, tally_more
from pcc.proof.collector_batch import (
    Entries, Recheck, Subset, Turn, Whole, counts_after, counts_batch, flags_after, held_flag, length, own_count, subtract_all, subtracts_batch, turned,
)
from pcc.proof.collector_marking import Known, Knows
from pcc.proof.collector_passes import Pass, Stand, false_is_true
from pcc.proof.collector_progress import Grown, Settled, covered_stays, grown_twice, lit, room, room_shrinks, seen, seen_stays
from pcc.proof.collector_refinement import (
    Clear, Frame, Indexed, Layout, Ok, Reads, Scratch, Scratched, chosen, covered, one_if, scratch_word, step, true_is_false,
)
from pcc.proof.collector_runtime import Rooted, Roots, effort, is_root, marks_runtime_roots
from pcc.proof.collector_safety import Marked, Marks, disposal_is_safe
from pcc.proof.collector_seeds import Seeded, Seeds, leaves_twice, marks_seeds, unfinished, wanted
from pcc.proof.collector_source import mark_runtime_roots, recheck_batch, recheck_batch_loop1, recheck_batch_loop2, recheck_batch_loop3
from pcc.proof.collector_verdict import (
    All, AllBlank, AllJust, AllNil, final_count, flags_value, from_object, graph, join, listed, seed_test,
)
from pcc.proof.collector_worklist import Fixed, Paint, Setting, later
from pcc.proof.heap_safety import Heap, Sound, State as Heap_, retire
from pcc.proof.memory import At, Bits, Done, Flags, Memory, Out, State, World, bind
from pcc.proof.prelude import (
    And, Both, Cons, Empty, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Or, Refl, Tt, Unit, absurd, cong, subst, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, impossible, linear, nonneg, suc


# -- the batch and its references --------------------------------------------

def all_listed(batch: Fn[Nat, Bool], items: List[Maybe[Nat]], inside_: Pi[Nat, lambda v: Fn[
    Eq[listed(v, items), True], Eq[batch(v), True]
]]) -> All[batch, items]:
    match items:
        case Nil():
            return AllNil()
        case Cons(Nothing(), rest):
            return AllBlank(all_listed(batch, rest, inside_))
        case Cons(Just(u), rest):
            return AllJust(
                inside_(u)(or_left(u == u, listed(u, rest), nat_eq_refl(u))),
                all_listed(batch, rest, lambda v: lambda e: inside_(v)(or_right(v == u, listed(v, rest), e))),
            )


def own_edge(u: Nat, refs: List[Nat], more: List[Edge], s: Nat, v: Nat, edge: Member[Ref(s, v), join(from_object(u, refs), more)]) -> Or[
    And[Eq[s, u], Member[v, refs]], Member[Ref(s, v), more]
]:
    match refs, edge:
        case (Nil(), _):
            return Inr(edge)
        case (Cons(c, rest), First()):
            return Inl(Both(Refl(), First()))
        case (Cons(c, rest), Later(below)):
            match own_edge(u, rest, more, s, v, below):
                case Inl(Both(same, m)):
                    return Inl(Both(same, Later(m)))
                case Inr(m):
                    return Inr(m)


def at_source(refs: Fn[Nat, List[Nat]], s: Nat, u: Nat, v: Nat, same: Eq[s, u], m: Member[v, refs(u)]) -> Member[v, refs(s)]:
    match same:
        case Refl():
            return m


def graph_edge(refs: Fn[Nat, List[Nat]], items: List[Maybe[Nat]], others: List[Edge], s: Nat, v: Nat, edge: Member[
    Ref(s, v), graph(refs, items, others)
]) -> Or[Member[v, refs(s)], Member[Ref(s, v), others]]:
    """A reference in the graph is one that its source reports, or one of the others."""
    match items:
        case Nil():
            return Inr(edge)
        case Cons(Nothing(), rest):
            return graph_edge(refs, rest, others, s, v, edge)
        case Cons(Just(u), rest):
            match own_edge(u, refs(u), graph(refs, rest, others), s, v, edge):
                case Inl(Both(same, m)):
                    return Inl(at_source(refs, s, u, v, same, m))
                case Inr(m):
                    return graph_edge(refs, rest, others, s, v, m)


def counted_edge(batch: Fn[Nat, Bool], edges: List[Edge], s: Nat, v: Nat, edge: Member[Ref(s, v), edges], here: Eq[batch(s), True]) -> Eq[
    1 <= inside(batch, edges, v), True
]:
    match edges, edge:
        case (Cons(_, rest), First()):
            return tally_hit(batch(s) and v == v, inside(batch, rest, v), both(here, nat_eq_refl(v)))
        case (Cons(Ref(a, b), rest), Later(below)):
            return tally_more(batch(a) and b == v, inside(batch, rest, v), counted_edge(batch, rest, s, v, below, here))


def not_zero(n: Nat, some: Eq[1 <= n, True], none: Eq[n, 0]) -> Empty:
    return linear(some, none)


def batch_edge(refs: Fn[Nat, List[Nat]], items: List[Maybe[Nat]], others: List[Edge], batch: Fn[Nat, Bool], s: Nat, v: Nat,
               none: Eq[inside(batch, others, v), 0], edge: Member[Ref(s, v), graph(refs, items, others)],
               here: Eq[batch(s), True]) -> Member[v, refs(s)]:
    match graph_edge(refs, items, others, s, v, edge):
        case Inl(m):
            return m
        case Inr(m):
            return absurd(not_zero(inside(batch, others, v), counted_edge(batch, others, s, v, m, here), none))


# -- what the source tests is what the model tests ---------------------------

def finalizer_ran(f: Flags) -> Bool:
    return not unfinished(f)


def unfinished_kept(t: Turn, f: Flags) -> Eq[unfinished(turned(t, f)), unfinished(f)]:
    match f, t:
        case (Bits(b0, b1, b2, b3, b4, b5, b6), Recheck()):
            return Refl()
        case (Bits(b0, b1, b2, b3, b4, b5, b6), Whole()):
            return Refl()
        case (Bits(b0, b1, b2, b3, b4, b5, b6), Subset()):
            match b3:
                case True:
                    return Refl()
                case False:
                    return Refl()


def unseen(t: Turn, f: Flags) -> Eq[seen(turned(t, f)), False]:
    match f, t:
        case (Bits(b0, b1, b2, b3, b4, b5, b6), Recheck()):
            return Refl()
        case (Bits(b0, b1, b2, b3, b4, b5, b6), Whole()):
            return Refl()
        case (Bits(b0, b1, b2, b3, b4, b5, b6), Subset()):
            return Refl()


def twice_not(b: Bool, e: Eq[not not b, True]) -> Eq[b, True]:
    match b:
        case True:
            return Refl()
        case False:
            return impossible(e)


def count_or_root(
    t: Turn, root: Bool, rest: Nat, here: Bool, total: Nat, f: Flags, g: Flags, count: Int, in_batch: Eq[here, True],
    same: Eq[g, turned(t, f)], agree: Eq[nonneg(0) < count, positive(rest)],
    e: Eq[root or (positive(rest) or (not here or (total == 0 and not finalizer_ran(f)))), True],
) -> Or[Eq[root, True], Eq[wanted(count, total, g), True]]:
    match or_cases(root, positive(rest) or (not here or (total == 0 and not finalizer_ran(f))), e):
        case Inl(yes):
            return Inl(yes)
        case Inr(more):
            match or_cases(positive(rest), not here or (total == 0 and not finalizer_ran(f)), more):
                case Inl(some):
                    return Inr(or_left(nonneg(0) < count, total == 0 and unfinished(g), trans(agree, some)))
                case Inr(last):
                    match or_cases(not here, total == 0 and not finalizer_ran(f), last):
                        case Inl(outside_):
                            return absurd(clash(here, in_batch, not_true(here, outside_)))
                        case Inr(ending):
                            return Inr(or_right(nonneg(0) < count, total == 0 and unfinished(g), both(
                                band_left(total == 0, not finalizer_ran(f), ending),
                                trans(
                                    trans(cong(lambda h: unfinished(h), same), unfinished_kept(t, f)),
                                    twice_not(unfinished(f), band_right(total == 0, not finalizer_ran(f), ending)),
                                ),
                            )))


# -- the whole function ------------------------------------------------------

class Judged[
    k: Layout, before: Memory, batch: Fn[Nat, Bool], edges: List[Edge], counts: Fn[Nat, Nat], held: Fn[Nat, Bool],
    rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool], base: Fn[Nat, Flags], out: Out[Unit],
](Data):
    """``out`` is a normal end. Only scratch words of nodes differ, and the marks decide the batch."""


@dataclass(frozen=True)
class Judge[
    k: Layout, before: Memory, batch: Fn[Nat, Bool], edges: List[Edge], counts: Fn[Nat, Nat], held: Fn[Nat, Bool],
    rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool], base: Fn[Nat, Flags], out: Out[Unit],
](Judged[k, before, batch, edges, counts, held, rooted, finalized, base, out]):
    after: Memory
    g: Fn[Nat, Flags]
    ended: Eq[out, Done(after, Tt())]
    kept_: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[
        Eq[b < before.next, True], Eq[k.is_node(b) and scratch_word(o), False], Eq[after.heap(b)(o), before.heap(b)(o)],
    ]]]
    states: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Eq[after.heap(k.node(v))(16), State(g(v))]]]
    words: Pi[Nat, lambda v: Fn[Eq[batch(v), True], Or[Eq[g(v), base(v)], Eq[g(v), lit(base(v))]]]]
    names: Pi[Nat, lambda x: Eq[after.globals(x), k.words(x)]]
    done: Marked[batch, edges, counts, held, rooted, finalized, lambda v: seen(g(v))]


def same_top(n: Nat, limit: Nat, b: Nat, top: Eq[limit, n], e: Eq[n <= b, True]) -> Eq[limit <= b, True]:
    return linear(top, e)


def up_to(n: Nat, limit: Nat, b: Nat, top: Eq[limit, n], e: Eq[limit <= b, True]) -> Eq[n <= b, True]:
    return linear(top, e)


def enough_seeds(r: Nat, n: Nat, e: Nat, fuel: Nat, q: Eq[r + (n + e) < fuel, True]) -> Eq[r + n < fuel, True]:
    return linear(q)


def enough_roots(a: Nat, r: Nat, n: Nat, e: Nat, fuel: Nat, p: Eq[a <= r, True], q: Eq[r + (n + e) < fuel, True]) -> Eq[
    a + e < fuel, True
]:
    return linear(p, q)


def covered_member(
    t: Turn, k: Layout, active: Flags, flags: Fn[Nat, Flags], items: List[Maybe[Nat]], v: Nat, here: Eq[listed(v, items), True],
    known: Eq[k.tracked(v), True], chosen_v: Eq[chosen(active, turned(t, flags(v))), True],
) -> Eq[covered(k, active, flags_after(t, flags, items), v), True]:
    return both(known, trans(cong(lambda f: chosen(active, f), flags_value(t, flags, items, v, here)), chosen_v))


def same_test(count: Int, t: Nat, held: Bool, b: Nat, e: Eq[count, (nonneg(t) - one_if(held)) - nonneg(b)]) -> Eq[
    nonneg(0) < count, positive(residual(t, b, held))
]:
    match e:
        case Refl():
            return seed_test(t, held, b)


def finds(
    k: Layout, active: Flags, f: Fn[Nat, Flags], g: Fn[Nat, Flags], h: Fn[Nat, Flags], v: Nat, root: Bool, want: Bool,
    grown1: Grown(f, g), grown2: Grown(g, h), cover: Eq[covered(k, active, f, v), True],
    reason: Or[Eq[root, True], Eq[want, True]],
    sees1: Fn[Eq[covered(k, active, f, v), True], Eq[want, True], Eq[seen(g(v)), True]],
    sees2: Fn[Eq[root, True], Eq[covered(k, active, g, v), True], Eq[seen(h(v)), True]],
) -> Eq[seen(h(v)), True]:
    match reason:
        case Inl(yes):
            return sees2(yes)(trans(covered_stays(k, active, f, g, grown1, v), cover))
        case Inr(yes):
            return seen_stays(g(v), h(v), grown2(v), sees1(cover)(yes))


def spreads(
    k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], f: Fn[Nat, Flags], h: Fn[Nat, Flags], u: Nat, v: Nat, grown: Grown(f, h),
    how: Or[Eq[seen(f(u)), True], Settled(k, active, refs, h, u)], new: Eq[seen(f(u)), False], edge: Member[v, refs(u)],
    cover: Eq[covered(k, active, f, v), True],
) -> Eq[seen(h(v)), True]:
    match how:
        case Inl(old):
            return absurd(true_is_false(seen(f(u)), old, new))
        case Inr(settled):
            return settled(v)(edge)(trans(covered_stays(k, active, f, h, grown, v), cover))


def setting(
    t: Turn, w: World, k: Layout, before: Memory, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], flags: Fn[Nat, Flags],
    active: Flags, left: Fn[Nat, Int], every: List[Nat], items: List[Maybe[Nat]],
) -> Setting:
    """What stays the same while the roots are marked."""
    return Fixed(
        w, k, active, refs, every, before,
        subtract_all(k, active, flags_after(t, flags, items), refs, counts_after(t, flags, total, left, items), items), 0, 0,
    )


def judged_as(
    k: Layout, before: Memory, batch: Fn[Nat, Bool], edges: List[Edge], counts: Fn[Nat, Nat], held: Fn[Nat, Bool],
    rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool], base: Fn[Nat, Flags], out: Out[Unit], end: Out[Unit], e: Eq[out, end],
    j: Judged[k, before, batch, edges, counts, held, rooted, finalized, base, end],
) -> Judged[k, before, batch, edges, counts, held, rooted, finalized, base, out]:
    match j:
        case Judge(after, g, ended, kept_, states, words, names, done):
            return Judge(after, g, trans(e, ended), kept_, states, words, names, done)


def rebased(a: Flags, b: Flags, c: Flags, p: Or[Eq[c, b], Eq[c, lit(b)]], e: Eq[b, a]) -> Or[Eq[c, a], Eq[c, lit(a)]]:
    match e:
        case Refl():
            return p


def judge(
    fuel: Nat, t: Turn, w: World, k: Layout, before: Memory, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], flags: Fn[Nat, Flags],
    active: Flags, left: Fn[Nat, Int], every: List[Nat], others: List[Edge], items: List[Maybe[Nat]], own: Fn[Nat, Flags],
    r: Roots, index: Indexed[w, k], none: Pi[Nat, lambda v: Eq[inside(lambda u: listed(u, items), others, v), 0]],
    reads: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Reads[k, before, w.slots_of(At(v, 0)), refs(v)]]],
    members: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Member[v, every]]], clear: Clear(k, before),
    top: Eq[k.limit, before.next],
    tracked: Pi[Nat, lambda v: Fn[Eq[listed(v, items), True], Eq[k.tracked(v), True]]],
    chosen_: Pi[Nat, lambda v: Fn[Eq[listed(v, items), True], Eq[chosen(active, turned(t, flags(v))), True]]],
    rooted: Rooted[setting(t, w, k, before, refs, total, flags, active, left, every, items), before, own, r],
    enough: Eq[room(k, active, flags_after(t, flags, items), every) + (length(items) + effort(r)) < fuel, True],
    out: Out[Unit],
    seeds: Seeded[
        k, active, refs, total, before,
        subtract_all(k, active, flags_after(t, flags, items), refs, counts_after(t, flags, total, left, items), items),
        flags_after(t, flags, items), items, out,
    ],
) -> Judged[
    k, before, lambda v: listed(v, items), graph(refs, items, others), total, lambda v: held_flag(flags(v)),
    lambda v: is_root(r, own, v), lambda v: finalizer_ran(flags(v)), lambda v: turned(t, flags(v)),
    bind(out, lambda m: lambda _: bind(mark_runtime_roots(fuel, w, m), lambda m: lambda _: Done(m, Tt()))),
]:
    """What follows the three loops of a pass, and what the whole pass decides."""
    match seeds:
        case Seeds(
            seeded, g, third, Scratch(counts1, states1, subset1, single1, limit1, clear1, words1), frame1, grown1,
            leaves1, sees1,
        ):
            match marks_runtime_roots(
                fuel, setting(t, w, k, before, refs, total, flags, active, left, every, items),
                before, seeded, g, own, r, rooted, Knows(index, reads, members, clear),
                Stand(
                    Paint(
                        counts1, states1, subset1, single1, limit1,
                        lambda b: lambda o: lambda _: lambda e: frame1(b)(o)(e), words1,
                    ),
                    lambda b: lambda o: lambda e: clear(b)(o)(same_top(before.next, k.limit, b, top, e)),
                    lambda b: lambda o: lambda e: clear1(b)(o)(later(k.limit, seeded.next, b, limit1, e)),
                    up_to(before.next, k.limit, seeded.next, top, limit1),
                    lambda b: lambda o: lambda _: lambda e: frame1(b)(o)(e),
                ),
                enough_roots(
                    room(k, active, g, every), room(k, active, flags_after(t, flags, items), every), length(items),
                    effort(r), fuel,
                    room_shrinks(k, active, flags_after(t, flags, items), g, grown1, every), enough,
                ),
            ):
                case Pass(after, _, h, fourth, Stand(Paint(_, states2, _, _, _, _, names2), _, _, _, kept2), grown2, leaves2, sees2):
                    return Judge(
                        after, h, step(third, step(fourth, Refl())), kept2, states2,
                        lambda v: lambda here: rebased(
                            turned(t, flags(v)), flags_after(t, flags, items)(v), h(v),
                            grown_twice(flags_after(t, flags, items), g, h, grown1, grown2)(v), flags_value(t, flags, items, v, here),
                        ),
                        names2,
                        Marks(
                            lambda v: lambda here: lambda e: finds(
                                k, active, flags_after(t, flags, items), g, h, v,
                                is_root(r, own, v),
                                wanted(
                                    subtract_all(
                                        k, active, flags_after(t, flags, items), refs,
                                        counts_after(t, flags, total, left, items), items,
                                    )(v),
                                    total(v), flags_after(t, flags, items)(v),
                                ),
                                grown1, grown2,
                                covered_member(
                                    t, k, active, flags, items, v, here, tracked(v)(here), chosen_(v)(here)
                                ),
                                count_or_root(
                                    t, is_root(r, own, v),
                                    residual(total(v), inside(
                                        lambda u: listed(u, items), graph(refs, items, others), v
                                    ), held_flag(flags(v))),
                                    listed(v, items), total(v), flags(v), flags_after(t, flags, items)(v),
                                    subtract_all(
                                        k, active, flags_after(t, flags, items), refs,
                                        counts_after(t, flags, total, left, items), items,
                                    )(v),
                                    here, flags_value(t, flags, items, v, here),
                                    same_test(
                                        subtract_all(
                                            k, active, flags_after(t, flags, items), refs,
                                            counts_after(t, flags, total, left, items), items,
                                        )(v),
                                        total(v), held_flag(flags(v)),
                                        inside(lambda u: listed(u, items), graph(refs, items, others), v),
                                        final_count(
                                            t,
                                            k, active, flags, refs, total, left, items,
                                            lambda u: listed(u, items), others, v, here, tracked(v)(here),
                                            chosen_(v)(here),
                                            all_listed(lambda u: listed(u, items), items, lambda u: lambda e: e),
                                            none(v),
                                        ),
                                    ),
                                    e,
                                ),
                                sees1(v)(here), sees2(v),
                            ),
                            lambda u: lambda v: lambda edge: lambda from_: lambda to: lambda reached: spreads(
                                k, active, refs, flags_after(t, flags, items), h, u, v,
                                grown_twice(flags_after(t, flags, items), g, h, grown1, grown2),
                                leaves_twice(
                                    k, active, refs, flags_after(t, flags, items), g, h, u, grown2, leaves1(u),
                                    leaves2(u)(reached),
                                ),
                                trans(
                                    cong(lambda f: seen(f), flags_value(t, flags, items, u, from_)), unseen(t, flags(u))
                                ),
                                batch_edge(refs, items, others, lambda u: listed(u, items), u, v, none(v), edge, from_),
                                covered_member(t, k, active, flags, items, v, to, tracked(v)(to), chosen_(v)(to)),
                            ),
                        ),
                    )


def recheck_marks(
    fuel: Nat, w: World, k: Layout, before: Memory, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], flags: Fn[Nat, Flags], active: Flags,
    left: Fn[Nat, Int], every: List[Nat], others: List[Edge], array: Nat, base: Nat, items: List[Maybe[Nat]], spare: Nat,
    own: Fn[Nat, Flags], r: Roots, index: Indexed[w, k], entries: Entries[w, k, before, refs, total, array, base, 0, items],
    scratch: Scratched[k, active, flags, before, left], apart: Eq[k.is_node(array), False],
    none: Pi[Nat, lambda v: Eq[inside(lambda u: listed(u, items), others, v), 0]],
    reads: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Reads[k, before, w.slots_of(At(v, 0)), refs(v)]]],
    members: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Member[v, every]]], clear: Clear(k, before),
    top: Eq[k.limit, before.next],
    tracked: Pi[Nat, lambda v: Fn[Eq[listed(v, items), True], Eq[k.tracked(v), True]]],
    chosen_: Pi[Nat, lambda v: Fn[Eq[listed(v, items), True], Eq[chosen(active, turned(Recheck(), flags(v))), True]]],
    rooted: Rooted[setting(Recheck(), w, k, before, refs, total, flags, active, left, every, items), before, own, r],
    size: Eq[fuel, spare + suc(length(items))], enough: Eq[
        room(k, active, flags_after(Recheck(), flags, items), every) + (length(items) + effort(r)) < fuel, True
    ],
) -> Judged[
    k, before, lambda v: listed(v, items), graph(refs, items, others), total, lambda v: held_flag(flags(v)),
    lambda v: is_root(r, own, v), lambda v: finalizer_ran(flags(v)), lambda v: turned(Recheck(), flags(v)),
    recheck_batch(fuel, w, before, At(array, base), nonneg(length(items))),
]:
    match size:
        case Refl():
            match counts_batch(
                w, k, active, flags, before, before, left, refs, total, array, base, 0, length(items), items, spare, index,
                entries, scratch, lambda b: lambda o: lambda e: Refl(), apart, sym(zero_add(length(items))),
            ):
                case Ok(middle, first, counted_, partly):
                    match subtracts_batch(
                        w, k, active, flags_after(Recheck(), flags, items), before, middle, counts_after(Recheck(), flags, total, left, items), refs,
                        total, array, base, 0, length(items), items, spare, index, entries, counted_, partly, apart,
                        sym(zero_add(length(items))),
                    ):
                        case Ok(low, second, last, frame):
                            return judged_as(
                                k, before, lambda v: listed(v, items), graph(refs, items, others), total, lambda v: held_flag(flags(v)),
                                lambda v: is_root(r, own, v), lambda v: finalizer_ran(flags(v)), lambda v: turned(Recheck(), flags(v)),
                                recheck_batch(spare + suc(length(items)), w, before, At(array, base), nonneg(length(items))),
                                bind(
                                    recheck_batch_loop3(
                                        spare + suc(length(items)), w, low, At(array, base), nonneg(length(items)), nonneg(0)
                                    ),
                                    lambda m: lambda _: bind(
                                        mark_runtime_roots(spare + suc(length(items)), w, m), lambda m: lambda _: Done(m, Tt())
                                    ),
                                ),
                                step(first, step(second, Refl())),
                                judge(
                                    spare + suc(length(items)), Recheck(), w, k, before, refs, total, flags, active, left, every, others,
                                    items, own, r, index, none, reads, members, clear, top, tracked, chosen_, rooted, enough,
                                    recheck_batch_loop3(
                                        spare + suc(length(items)), w, low, At(array, base), nonneg(length(items)), nonneg(0)
                                    ),
                                    marks_seeds(
                                spare + suc(length(items)), w, k, active, refs, every, total, before,
                                subtract_all(k, active, flags_after(Recheck(), flags, items), refs, counts_after(Recheck(), flags, total, left, items), items),
                                low, flags_after(Recheck(), flags, items), array, base, 0, length(items), items, index, reads, members, clear, entries,
                                last, frame, apart, sym(zero_add(length(items))),
                                enough_seeds(
                                    room(k, active, flags_after(Recheck(), flags, items), every), length(items), effort(r),
                                    spare + suc(length(items)), enough,
                                ),
                            ),
                                ),
                            )


# -- the verdict is safe -----------------------------------------------------

class Verdict[
    k: Layout, before: Memory, h: Heap, batch: Fn[Nat, Bool], finalized: Fn[Nat, Bool], base: Fn[Nat, Flags], out: Out[Unit],
](Data):
    """``out`` is a normal end, and the unmarked objects of the batch can all be freed."""


@dataclass(frozen=True)
class Safe[
    k: Layout, before: Memory, h: Heap, batch: Fn[Nat, Bool], finalized: Fn[Nat, Bool], base: Fn[Nat, Flags], out: Out[Unit],
](Verdict[k, before, h, batch, finalized, base, out]):
    after: Memory
    g: Fn[Nat, Flags]
    ended: Eq[out, Done(after, Tt())]
    kept_: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[
        Eq[b < before.next, True], Eq[k.is_node(b) and scratch_word(o), False], Eq[after.heap(b)(o), before.heap(b)(o)],
    ]]]
    states: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Eq[after.heap(k.node(v))(16), State(g(v))]]]
    words: Pi[Nat, lambda v: Fn[Eq[batch(v), True], Or[Eq[g(v), base(v)], Eq[g(v), lit(base(v))]]]]
    names: Pi[Nat, lambda x: Eq[after.globals(x), k.words(x)]]
    sound: Sound[retire(h, lambda v: reclaimed(batch, lambda u: seen(g(u)), v))]


def judged_safe(
    k: Layout, before: Memory, live: Fn[Nat, Bool], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], held: Fn[Nat, Bool],
    rooted: Fn[Nat, Bool], edges: List[Edge], batch: Fn[Nat, Bool], finalized: Fn[Nat, Bool], base: Fn[Nat, Flags], out: Out[Unit],
    good: Sound[Heap_(live, owners, counts, held, rooted, edges)],
    judged: Judged[k, before, batch, edges, counts, held, rooted, finalized, base, out],
) -> Verdict[k, before, Heap_(live, owners, counts, held, rooted, edges), batch, finalized, base, out]:
    """The verdict of the source meets the model: freeing what it left unmarked keeps the heap sound."""
    match judged:
        case Judge(after, g, ended, kept_, states, words, names, done):
            return Safe(after, g, ended, kept_, states, words, names, disposal_is_safe(
                live, owners, counts, held, rooted, edges, batch, finalized, lambda v: seen(g(v)), good, done
            ))
