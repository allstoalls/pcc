"""``recompute_reachability`` as a whole, for every node and for the recorded subset."""
from __future__ import annotations

from pcc.proof.arithmetic import zero_add
from pcc.proof.collection import Edge, Member, inside
from pcc.proof.collector_batch import Subset, Turn, Whole, counts_after, flags_after, held_flag, length, subtract_all, turned
from pcc.proof.collector_lists import Pairs, negated, positive
from pcc.proof.collector_recheck import Judged, enough_seeds, finalizer_ran, judge, judged_as, setting
from pcc.proof.collector_progress import room
from pcc.proof.collector_refinement import (
    Clear, Indexed, Layout, Ok, Reads, Scratched, branch, chosen, names_of, otherwise, reads_count, reads_flags, reads_ptr, step,
    subset_of,
)
from pcc.proof.collector_runtime import Rooted, Roots, effort, is_root
from pcc.proof.collector_source import (
    mark_runtime_roots, recompute_reachability, recompute_reachability_loop3, recompute_subset,
    recompute_subset_loop1, recompute_subset_loop2, recompute_subset_loop3,
)
from pcc.proof.collector_verdict import graph, listed
from pcc.proof.collector_walk import (
    Details, Line, counts_line, counts_pairs, seeds_line, seeds_pairs, subtracts_line, subtracts_pairs,
)
from pcc.proof.memory import At, Count, Done, Fault, Flags, Global, Link, Memory, Out, Ptr, Unfinished, World, bind, flags_zero
from pcc.proof.prelude import Eq, List, Maybe, Refl, Tt, Unit, cong, sym, trans
from pcc.proof.runtime import Bool, Fn, Int, Nat, Pi, nonneg, suc


def again(out: Out[Unit]) -> Eq[
    bind(bind(out, lambda m: lambda _: Done(m, Tt())), lambda m: lambda _: Done(m, Tt())),
    bind(out, lambda m: lambda _: Done(m, Tt())),
]:
    match out:
        case Done(_, _):
            return Refl()
        case Fault():
            return Refl()
        case Unfinished():
            return Refl()


def flat(out: Out[Unit], more: Fn[Memory, Out[Unit]]) -> Eq[
    bind(
        bind(out, lambda m: lambda _: bind(more(m), lambda m: lambda _: Done(m, Tt()))), lambda m: lambda _: Done(m, Tt())
    ),
    bind(out, lambda m: lambda _: bind(more(m), lambda m: lambda _: Done(m, Tt()))),
]:
    """A call that ends in ``Done`` needs no second one."""
    match out:
        case Done(m, _):
            return again(more(m))
        case Fault():
            return Refl()
        case Unfinished():
            return Refl()


def subset_runs(
    fuel: Nat, w: World, before: Memory, middle: Memory, low: Memory, n: Int, number: Eq[before.globals(5), Count(n)],
    first: Eq[recompute_subset_loop1(fuel, w, before, n, nonneg(0)), Done(middle, Tt())],
    second: Eq[recompute_subset_loop2(fuel, w, middle, n, nonneg(0)), Done(low, Tt())],
) -> Eq[
    recompute_subset(fuel, w, before),
    bind(
        recompute_subset_loop3(fuel, w, low, n, nonneg(0)),
        lambda m: lambda _: bind(mark_runtime_roots(fuel, w, m), lambda m: lambda _: Done(m, Tt())),
    ),
]:
    return step(reads_count(before, Global(5), 0, n, number), step(first, step(second, Refl())))


def recompute_marks(
    fuel: Nat, w: World, k: Layout, before: Memory, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], flags: Fn[Nat, Flags], active: Flags,
    left: Fn[Nat, Int], every: List[Nat], others: List[Edge], p: Ptr, items: List[Maybe[Nat]], spare: Nat,
    own: Fn[Nat, Flags], r: Roots, index: Indexed[w, k], none_active: Eq[flags_zero(active), True],
    head: Eq[k.words(6), Link(p)], line: Line[w, k, before, refs, total, p, items],
    scratch: Scratched[k, active, flags, before, left],
    none: Pi[Nat, lambda v: Eq[inside(lambda u: listed(u, items), others, v), 0]],
    reads: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Reads[k, before, w.slots_of(At(v, 0)), refs(v)]]],
    members: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Member[v, every]]], clear: Clear(k, before),
    top: Eq[k.limit, before.next],
    tracked: Pi[Nat, lambda v: Fn[Eq[listed(v, items), True], Eq[k.tracked(v), True]]],
    chosen_: Pi[Nat, lambda v: Fn[Eq[listed(v, items), True], Eq[chosen(active, turned(Whole(), flags(v))), True]]],
    rooted: Rooted[setting(Whole(), w, k, before, refs, total, flags, active, left, every, items), before, own, r],
    size: Eq[fuel, spare + suc(length(items))], enough: Eq[
        room(k, active, flags_after(Whole(), flags, items), every) + (length(items) + effort(r)) < fuel, True
    ],
) -> Judged[
    k, before, lambda v: listed(v, items), graph(refs, items, others), total, lambda v: held_flag(flags(v)),
    lambda v: is_root(r, own, v), lambda v: finalizer_ran(flags(v)), lambda v: turned(Whole(), flags(v)),
    recompute_reachability(fuel, w, before),
]:
    """The whole-heap verdict: ``items`` are the objects of all the nodes."""
    match size:
        case Refl():
            match counts_line(
                w, k, active, flags, before, before, left, refs, total, p, items, spare, index, line, scratch,
                lambda b: lambda o: lambda e: Refl(),
            ):
                case Ok(middle, first, counted_, partly):
                    match subtracts_line(
                        w, k, active, flags_after(Whole(), flags, items), before, middle,
                        counts_after(Whole(), flags, total, left, items), refs, total, p, items, spare, index, line, counted_, partly,
                    ):
                        case Ok(low, second, last, frame):
                            return judged_as(
                                k, before, lambda v: listed(v, items), graph(refs, items, others), total, lambda v: held_flag(flags(v)),
                                lambda v: is_root(r, own, v), lambda v: finalizer_ran(flags(v)), lambda v: turned(Whole(), flags(v)),
                                recompute_reachability(spare + suc(length(items)), w, before),
                                bind(
                                    recompute_reachability_loop3(spare + suc(length(items)), w, low, p),
                                    lambda m: lambda _: bind(
                                        mark_runtime_roots(spare + suc(length(items)), w, m), lambda m: lambda _: Done(m, Tt())
                                    ),
                                ),
                                step(reads_flags(before, Global(0), 0, active, subset_of(scratch)), otherwise(
                                    positive(flags_zero(active), none_active),
                                    step(reads_ptr(before, Global(6), 0, p, trans(names_of(scratch)(6), head)), step(first, step(
                                        reads_ptr(middle, Global(6), 0, p, trans(names_of(counted_)(6), head)),
                                        step(second, step(reads_ptr(low, Global(6), 0, p, trans(names_of(last)(6), head)), Refl())),
                                    ))),
                                )),
                                judge(
                                    spare + suc(length(items)), Whole(), w, k, before, refs, total, flags, active, left, every, others,
                                    items, own, r, index, none, reads, members, clear, top, tracked, chosen_, rooted, enough,
                                    recompute_reachability_loop3(spare + suc(length(items)), w, low, p),
                                    seeds_line(
                                        spare + suc(length(items)), w, k, active, refs, every, total, before,
                                        subtract_all(
                                            k, active, flags_after(Whole(), flags, items), refs,
                                            counts_after(Whole(), flags, total, left, items), items,
                                        ),
                                        low, flags_after(Whole(), flags, items), p, items, index, reads, members, clear, line, last, frame,
                                        enough_seeds(
                                            room(k, active, flags_after(Whole(), flags, items), every), length(items), effort(r),
                                            spare + suc(length(items)), enough,
                                        ),
                                    ),
                                ),
                            )


def subset_marks(
    fuel: Nat, w: World, k: Layout, before: Memory, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], flags: Fn[Nat, Flags], active: Flags,
    left: Fn[Nat, Int], every: List[Nat], others: List[Edge], b: Nat, o: Nat, items: List[Maybe[Nat]], spare: Nat,
    own: Fn[Nat, Flags], r: Roots, index: Indexed[w, k], some_active: Eq[flags_zero(active), False],
    pairs: Eq[k.words(2), Link(At(b, o))], number: Eq[k.words(5), Count(nonneg(length(items)))],
    records: Pairs[w, k, before, own, b, o, 0, items], details: Details[w, k, before, refs, total, items],
    scratch: Scratched[k, active, flags, before, left],
    none: Pi[Nat, lambda v: Eq[inside(lambda u: listed(u, items), others, v), 0]],
    reads: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Reads[k, before, w.slots_of(At(v, 0)), refs(v)]]],
    members: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Member[v, every]]], clear: Clear(k, before),
    top: Eq[k.limit, before.next],
    tracked: Pi[Nat, lambda v: Fn[Eq[listed(v, items), True], Eq[k.tracked(v), True]]],
    chosen_: Pi[Nat, lambda v: Fn[Eq[listed(v, items), True], Eq[chosen(active, turned(Subset(), flags(v))), True]]],
    rooted: Rooted[setting(Subset(), w, k, before, refs, total, flags, active, left, every, items), before, own, r],
    size: Eq[fuel, spare + suc(length(items))], enough: Eq[
        room(k, active, flags_after(Subset(), flags, items), every) + (length(items) + effort(r)) < fuel, True
    ],
) -> Judged[
    k, before, lambda v: listed(v, items), graph(refs, items, others), total, lambda v: held_flag(flags(v)),
    lambda v: is_root(r, own, v), lambda v: finalizer_ran(flags(v)), lambda v: turned(Subset(), flags(v)),
    recompute_reachability(fuel, w, before),
]:
    """The subset's verdict: ``items`` are the objects that the records still describe."""
    match size:
        case Refl():
            match counts_pairs(
                w, k, active, flags, before, before, left, refs, total, own, b, o, 0, length(items), items, spare, index, pairs, records,
                details, scratch, lambda b: lambda o: lambda e: Refl(), sym(zero_add(length(items))),
            ):
                case Ok(middle, first, counted_, partly):
                    match subtracts_pairs(
                        w, k, active, flags_after(Subset(), flags, items), before, middle,
                        counts_after(Subset(), flags, total, left, items), refs, total, own, b, o, 0, length(items), items, spare, index,
                        pairs, records, details, counted_, partly, sym(zero_add(length(items))),
                    ):
                        case Ok(low, second, last, frame):
                            return judged_as(
                                k, before, lambda v: listed(v, items), graph(refs, items, others), total, lambda v: held_flag(flags(v)),
                                lambda v: is_root(r, own, v), lambda v: finalizer_ran(flags(v)), lambda v: turned(Subset(), flags(v)),
                                recompute_reachability(spare + suc(length(items)), w, before),
                                bind(
                                    recompute_subset_loop3(spare + suc(length(items)), w, low, nonneg(length(items)), nonneg(0)),
                                    lambda m: lambda _: bind(
                                        mark_runtime_roots(spare + suc(length(items)), w, m), lambda m: lambda _: Done(m, Tt())
                                    ),
                                ),
                                step(reads_flags(before, Global(0), 0, active, subset_of(scratch)), branch(
                                    negated(flags_zero(active), some_active),
                                    trans(
                                        cong(
                                            lambda out: bind(out, lambda m: lambda _: Done(m, Tt())),
                                            subset_runs(
                                                spare + suc(length(items)), w, before, middle, low, nonneg(length(items)),
                                                trans(names_of(scratch)(5), number), first, second,
                                            ),
                                        ),
                                        flat(
                                            recompute_subset_loop3(spare + suc(length(items)), w, low, nonneg(length(items)), nonneg(0)),
                                            lambda m: mark_runtime_roots(spare + suc(length(items)), w, m),
                                        ),
                                    ),
                                )),
                                judge(
                                    spare + suc(length(items)), Subset(), w, k, before, refs, total, flags, active, left, every, others,
                                    items, own, r, index, none, reads, members, clear, top, tracked, chosen_, rooted, enough,
                                    recompute_subset_loop3(spare + suc(length(items)), w, low, nonneg(length(items)), nonneg(0)),
                                    seeds_pairs(
                                        spare + suc(length(items)), w, k, active, refs, every, total, before,
                                        subtract_all(
                                            k, active, flags_after(Subset(), flags, items), refs,
                                            counts_after(Subset(), flags, total, left, items), items,
                                        ),
                                        low, flags_after(Subset(), flags, items), own, b, o, 0, length(items), items, index, pairs, reads,
                                        members, clear, records, details, last, frame, sym(zero_add(length(items))),
                                        enough_seeds(
                                            room(k, active, flags_after(Subset(), flags, items), every), length(items), effort(r),
                                            spare + suc(length(items)), enough,
                                        ),
                                    ),
                                ),
                            )
