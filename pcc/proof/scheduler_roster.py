"""Actual cached scheduler-root mutation and collector roster bridge.

One normally entered runtime thread, valid private slots/handles and stable
small signed counts; no competing mutation or observation. Completion of
thread entry's TLS store and direct callback/teardown source order are proved,
not the global thread-safepoint protocol. Cold/pool/lock/drain and duplicate
registration, allocator failure, root-map completeness and GC concurrency
remain outside this source projection.
"""
from __future__ import annotations

from pcc.proof.collector_refinement import reads_ptr, stores_count, stored
from pcc.proof.described_copy import reads_number
from pcc.proof.memory import At, Cell, Count, Done, Fault, Global, Link, Memory, Null, Out, Ptr, World, bind, cell, put, same_ptr, store
from pcc.proof.prelude import Eq, Refl, Tt, Unit, cong, trans
from pcc.proof.root_transfer import put_away, put_here, stores_link
from pcc.proof.runtime import Bool, Fn, Int, Nat, Pi, Type, linear, nonneg, rewrite
from pcc.proof.scheduler_roster_source import (
    pcc_gc_cycle_requested_store_release, pcc_gc_scheduler_root_register_handle,
    pcc_gc_scheduler_root_unregister_handle, pcc_thread_exit_unregisters,
    trampoline_callback_position, trampoline_cleanup_position, trampoline_mark_position,
    trampoline_marks_exit,
)


def trampoline_marks_before_callback() -> Eq[trampoline_mark_position() < trampoline_callback_position(), True]:
    return Refl()


def trampoline_callback_before_cleanup() -> Eq[trampoline_callback_position() < trampoline_cleanup_position(), True]:
    return Refl()


def trampoline_mark_result(w: World, m: Memory, previous: Int,
                            present: Eq[cell(m, Global(11), 0), Count(previous)]) -> Eq[
        trampoline_marks_exit(w, m), Done(put(m, Global(11), 0, Count(nonneg(1))), Tt())]:
    return rewrite(stores_count(m, Global(11), 0, previous, nonneg(1), present), Refl())


def exit_unregisters_result(w: World, m: Memory,
                           marked: Eq[cell(m, Global(11), 0), Count(nonneg(1))]) -> Eq[
        pcc_thread_exit_unregisters(w, m), Done(m, nonneg(1))]:
    return rewrite(reads_number(m, Global(11), 0, nonneg(1), marked), Refl())


def marked_getter(w: World, m: Memory) -> Eq[
        pcc_thread_exit_unregisters(w, put(m, Global(11), 0, Count(nonneg(1)))),
        Done(put(m, Global(11), 0, Count(nonneg(1))), nonneg(1))]:
    return exit_unregisters_result(w, put(m, Global(11), 0, Count(nonneg(1))), Refl())


def request_word(already: Bool) -> Int:
    return nonneg(1) if already else nonneg(0)


def requested(m: Memory, already: Bool) -> Memory:
    return m if already else put(m, Global(12), 0, Count(nonneg(1)))


def request_result(w: World, m: Memory, already: Bool,
                   present: Eq[cell(m, Global(12), 0), Count(request_word(already))]) -> Eq[
        pcc_gc_cycle_requested_store_release(w, m, nonneg(1)), Done(requested(m, already), Tt())]:
    match already:
        case True:
            return rewrite(reads_number(m, Global(12), 0, nonneg(1), present), Refl())
        case False:
            return rewrite(reads_number(m, Global(12), 0, nonneg(0), present),
                rewrite(stores_count(m, Global(12), 0, nonneg(0), nonneg(1), present), Refl()))


def stores_pointer(m: Memory, p: Ptr, o: Nat, old: Ptr, new: Ptr,
                   e: Eq[cell(m, p, o), Link(old)]) -> Eq[
        store(m, p, o, Link(new)), Done(put(m, p, o, Link(new)), Tt())]:
    return cong(lambda c: stored(m, p, o, Link(new), c), e)


def cache_popped(m: Memory, following: Ptr) -> Memory:
    return put(m, Global(13), 0, Link(following))


def count_reduced(m: Memory, following: Ptr, n: Nat) -> Memory:
    return put(cache_popped(m, following), Global(14), 0, Count(nonneg(n)-nonneg(1)))


def cache_detached(m: Memory, h: Nat, following: Ptr, n: Nat) -> Memory:
    return put(count_reduced(m, following, n), At(h, 24), 0, Link(Null()))


def cache_published(m: Memory, h: Nat, following: Ptr, n: Nat, slot: Ptr) -> Memory:
    return put(cache_detached(m, h, following, n), At(h, 0), 0, Link(slot))


def registered(m: Memory, h: Nat, following: Ptr, n: Nat, slot: Ptr, pending: Bool) -> Memory:
    return requested(cache_published(m, h, following, n, slot), pending)


def register_result(w: World, m: Memory, h: Nat, following: Ptr, n: Nat, sb: Nat, so: Nat, pending: Bool,
                    positive: Eq[0<n, True], bounded: Eq[n<=64, True],
                    cache_head: Eq[cell(m, Global(13), 0), Link(At(h, 0))],
                    cache_count: Eq[cell(m, Global(14), 0), Count(nonneg(n))],
                    cache_link: Eq[cell(m, At(h, 24), 0), Link(following)],
                    empty_slot: Eq[cell(m, At(h, 0), 0), Link(Null())],
                    cycle: Eq[cell(m, Global(12), 0), Count(request_word(pending))]) -> Eq[
        pcc_gc_scheduler_root_register_handle(w, m, At(sb, so)),
        Done(registered(m, h, following, n, At(sb, so), pending), At(h, 0))]:
    popped = cache_popped(m, following)
    reduced = count_reduced(m, following, n)
    detached = cache_detached(m, h, following, n)
    published = cache_published(m, h, following, n, At(sb, so))
    return rewrite(reads_ptr(m, Global(13), 0, At(h, 0), cache_head),
        rewrite(reads_ptr(m, At(h, 0), 24, following, cache_link),
        rewrite(stores_link(m, Global(13), At(h, 0), following, cache_head),
        rewrite(reads_number(popped, Global(14), 0, nonneg(n), cache_count),
        rewrite(stores_count(popped, Global(14), 0, nonneg(n), nonneg(n)-nonneg(1), cache_count),
        rewrite(stores_pointer(reduced, At(h, 0), 24, following, Null(), cache_link),
        rewrite(stores_link(detached, At(h, 0), Null(), At(sb, so), empty_slot),
        rewrite(request_result(w, published, pending, cycle), Refl()))))))))


def cached_count_bound(n: Nat, positive: Eq[0<n, True], bounded: Eq[n<=64, True]) -> Eq[
        nonneg(0)<=nonneg(n)-nonneg(1) and nonneg(n)-nonneg(1)<nonneg(64), True]:
    lower: Eq[nonneg(0)<=nonneg(n)-nonneg(1), True] = linear(positive)
    upper: Eq[nonneg(n)-nonneg(1)<nonneg(64), True] = linear(bounded)
    return rewrite(lower, rewrite(upper, Refl()))


def clear_registered_slot(m: Memory, h: Nat) -> Memory:
    return put(m, At(h, 0), 0, Link(Null()))


def chain_to_cache(m: Memory, h: Nat, cache: Ptr) -> Memory:
    return put(clear_registered_slot(m, h), At(h, 24), 0, Link(cache))


def cache_new_head(m: Memory, h: Nat, cache: Ptr) -> Memory:
    return put(chain_to_cache(m, h, cache), Global(13), 0, Link(At(h, 0)))


def count_increased(m: Memory, h: Nat, cache: Ptr, n: Nat) -> Memory:
    return put(cache_new_head(m, h, cache), Global(14), 0, Count(nonneg(n)+nonneg(1)))


def unregistered(m: Memory, h: Nat, cache: Ptr, n: Nat, pending: Bool) -> Memory:
    return requested(count_increased(m, h, cache, n), pending)


def unregister_result(w: World, m: Memory, h: Nat, cache: Ptr, n: Nat, sb: Nat, so: Nat, pending: Bool,
                      below: Eq[n<64, True],
                      cache_head: Eq[cell(m, Global(13), 0), Link(cache)],
                      cache_count: Eq[cell(m, Global(14), 0), Count(nonneg(n))],
                      cache_link: Eq[cell(m, At(h, 24), 0), Link(Null())],
                      registered_slot: Eq[cell(m, At(h, 0), 0), Link(At(sb, so))],
                      marked: Eq[cell(m, Global(11), 0), Count(nonneg(1))],
                      cycle: Eq[cell(m, Global(12), 0), Count(request_word(pending))]) -> Eq[
        pcc_gc_scheduler_root_unregister_handle(w, m, At(h, 0)),
        Done(unregistered(m, h, cache, n, pending), Tt())]:
    cleared = clear_registered_slot(m, h)
    linked = chain_to_cache(m, h, cache)
    pushed = cache_new_head(m, h, cache)
    counted = count_increased(m, h, cache, n)
    under: Eq[nonneg(n)<nonneg(64), True] = linear(below)
    return rewrite(reads_number(m, Global(14), 0, nonneg(n), cache_count),
        rewrite(under, rewrite(exit_unregisters_result(w, m, marked),
        rewrite(stores_link(m, At(h, 0), At(sb, so), Null(), registered_slot),
        rewrite(reads_ptr(cleared, Global(13), 0, cache, cache_head),
        rewrite(stores_pointer(cleared, At(h, 0), 24, Null(), cache, cache_link),
        rewrite(stores_link(linked, Global(13), cache, At(h, 0), cache_head),
        rewrite(stores_count(pushed, Global(14), 0, nonneg(n), nonneg(n)+nonneg(1), cache_count),
        rewrite(request_result(w, counted, pending, cycle), Refl())))))))))


def register_null(w: World, m: Memory) -> Eq[pcc_gc_scheduler_root_register_handle(w, m, Null()), Done(m, Null())]:
    return Refl()


def unregister_null(w: World, m: Memory) -> Eq[pcc_gc_scheduler_root_unregister_handle(w, m, Null()), Done(m, Tt())]:
    return Refl()


def unregister_sentinel(w: World, m: Memory) -> Eq[pcc_gc_scheduler_root_unregister_handle(w, m, Global(15)), Done(m, Tt())]:
    return Refl()


def cold_unmodeled(w: World, m: Memory, sb: Nat, so: Nat, empty: Eq[cell(m, Global(13), 0), Link(Null())]) -> Eq[
        pcc_gc_scheduler_root_register_handle(w, m, At(sb, so)), Fault()]:
    return rewrite(reads_ptr(m, Global(13), 0, Null(), empty), Refl())


def full_cache_unmodeled(w: World, m: Memory, h: Nat, present: Eq[cell(m, Global(14), 0), Count(nonneg(64))]) -> Eq[
        pcc_gc_scheduler_root_unregister_handle(w, m, At(h, 0)), Fault()]:
    return rewrite(reads_number(m, Global(14), 0, nonneg(64), present), Refl())


def foreign_thread_unmodeled(w: World, m: Memory, h: Nat, n: Nat, lower: Eq[n<64, True],
                            present: Eq[cell(m, Global(14), 0), Count(nonneg(n))],
                            not_marked: Eq[cell(m, Global(11), 0), Count(nonneg(0))]) -> Eq[
        pcc_gc_scheduler_root_unregister_handle(w, m, At(h, 0)), Fault()]:
    under: Eq[nonneg(n)<nonneg(64), True] = linear(lower)
    return rewrite(reads_number(m, Global(14), 0, nonneg(n), present), rewrite(under,
        rewrite(reads_number(m, Global(11), 0, nonneg(0), not_marked), Refl())))


# -- The exact poststate preserves every heap word except the handle's two
# mutable fields. Other list links and the root value itself are not written.


def OtherWords(m: Memory, after: Memory, h: Nat) -> Type:
    return Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[
        Eq[same_ptr(At(b, o), At(h, 0)), False], Fn[
        Eq[same_ptr(At(b, o), At(h, 24)), False],
        Eq[after.heap(b)(o), m.heap(b)(o)]]]]]


def published_other(m: Memory, h: Nat, following: Ptr, n: Nat, slot: Ptr) -> OtherWords(
        m, cache_published(m, h, following, n, slot), h):
    return lambda b: lambda o: lambda away0: lambda away24: trans(
        put_away(cache_detached(m, h, following, n), h, 0, Link(slot), b, o, away0),
        put_away(count_reduced(m, following, n), h, 24, Link(Null()), b, o, away24))


def registered_other(m: Memory, h: Nat, following: Ptr, n: Nat, slot: Ptr, pending: Bool) -> OtherWords(
        m, registered(m, h, following, n, slot, pending), h):
    match pending:
        case True:
            return published_other(m, h, following, n, slot)
        case False:
            return published_other(m, h, following, n, slot)


def withdrawn_other(m: Memory, h: Nat, cache: Ptr, n: Nat) -> OtherWords(m, count_increased(m, h, cache, n), h):
    return lambda b: lambda o: lambda away0: lambda away24: trans(
        put_away(clear_registered_slot(m, h), h, 24, Link(cache), b, o, away24),
        put_away(m, h, 0, Link(Null()), b, o, away0))


def unregistered_other(m: Memory, h: Nat, cache: Ptr, n: Nat, pending: Bool) -> OtherWords(
        m, unregistered(m, h, cache, n, pending), h):
    match pending:
        case True:
            return withdrawn_other(m, h, cache, n)
        case False:
            return withdrawn_other(m, h, cache, n)


def registered_link(m: Memory, h: Nat, following: Ptr, n: Nat, slot: Ptr, pending: Bool) -> Eq[
        registered(m, h, following, n, slot, pending).heap(h)(0), Link(slot)]:
    match pending:
        case True:
            return put_here(cache_detached(m, h, following, n), h, 0, Link(slot))
        case False:
            return put_here(cache_detached(m, h, following, n), h, 0, Link(slot))


def unregistered_link(m: Memory, h: Nat, cache: Ptr, n: Nat, pending: Bool) -> Eq[
        unregistered(m, h, cache, n, pending).heap(h)(0), Link(Null())]:
    preserved = trans(put_away(clear_registered_slot(m, h), h, 24, Link(cache), h, 0, Refl()),
                      put_here(m, h, 0, Link(Null())))
    match pending:
        case True:
            return preserved
        case False:
            return preserved


def registered_head_unchanged(m: Memory, h: Nat, following: Ptr, n: Nat, slot: Ptr, pending: Bool) -> Eq[
        cell(registered(m, h, following, n, slot, pending), Global(3), 0), cell(m, Global(3), 0)]:
    match pending:
        case True:
            return Refl()
        case False:
            return Refl()


def unregistered_head_unchanged(m: Memory, h: Nat, cache: Ptr, n: Nat, pending: Bool) -> Eq[
        cell(unregistered(m, h, cache, n, pending), Global(3), 0), cell(m, Global(3), 0)]:
    match pending:
        case True:
            return Refl()
        case False:
            return Refl()


def registered_cached_next(m: Memory, h: Nat, following: Ptr, n: Nat, slot: Ptr, pending: Bool) -> Eq[
        cell(registered(m, h, following, n, slot, pending), Global(13), 0), Link(following)]:
    match pending:
        case True:
            return Refl()
        case False:
            return Refl()


def registered_count_predecessor(m: Memory, h: Nat, following: Ptr, n: Nat, slot: Ptr, pending: Bool) -> Eq[
        cell(registered(m, h, following, n+1, slot, pending), Global(14), 0), Count(nonneg(n))]:
    arithmetic: Eq[nonneg(n+1)-nonneg(1), nonneg(n)] = linear()
    match pending:
        case True:
            return rewrite(arithmetic, Refl())
        case False:
            return rewrite(arithmetic, Refl())


def registered_cache_link_empty(m: Memory, h: Nat, following: Ptr, n: Nat, slot: Ptr, pending: Bool) -> Eq[
        cell(registered(m, h, following, n, slot, pending), At(h, 24), 0), Link(Null())]:
    unchanged = trans(put_away(cache_detached(m, h, following, n), h, 0, Link(slot), h, 24, Refl()),
                      put_here(count_reduced(m, following, n), h, 24, Link(Null())))
    match pending:
        case True:
            return unchanged
        case False:
            return unchanged


def registered_exit_mark(m: Memory, h: Nat, following: Ptr, n: Nat, slot: Ptr, pending: Bool,
                         marked: Eq[cell(m, Global(11), 0), Count(nonneg(1))]) -> Eq[
        cell(registered(m, h, following, n, slot, pending), Global(11), 0), Count(nonneg(1))]:
    match pending:
        case True:
            return marked
        case False:
            return marked


def registered_requested(m: Memory, h: Nat, following: Ptr, n: Nat, slot: Ptr, pending: Bool,
                         cycle: Eq[cell(m, Global(12), 0), Count(request_word(pending))]) -> Eq[
        cell(registered(m, h, following, n, slot, pending), Global(12), 0), Count(nonneg(1))]:
    match pending:
        case True:
            return cycle
        case False:
            return Refl()


def unregistered_cache_head(m: Memory, h: Nat, cache: Ptr, n: Nat, pending: Bool) -> Eq[
        cell(unregistered(m, h, cache, n, pending), Global(13), 0), Link(At(h, 0))]:
    match pending:
        case True:
            return Refl()
        case False:
            return Refl()


def unregistered_count(m: Memory, h: Nat, cache: Ptr, n: Nat, pending: Bool) -> Eq[
        cell(unregistered(m, h, cache, n, pending), Global(14), 0), Count(nonneg(n+1))]:
    arithmetic: Eq[nonneg(n)+nonneg(1), nonneg(n+1)] = linear()
    match pending:
        case True:
            return rewrite(arithmetic, Refl())
        case False:
            return rewrite(arithmetic, Refl())


def unregistered_cache_link(m: Memory, h: Nat, cache: Ptr, n: Nat, pending: Bool) -> Eq[
        cell(unregistered(m, h, cache, n, pending), At(h, 24), 0), Link(cache)]:
    match pending:
        case True:
            return put_here(clear_registered_slot(m, h), h, 24, Link(cache))
        case False:
            return put_here(clear_registered_slot(m, h), h, 24, Link(cache))


def roundtrip(m: Memory, h: Nat, following: Ptr, n: Nat, slot: Ptr, pending: Bool) -> Memory:
    return unregistered(registered(m, h, following, n+1, slot, pending), h, following, n, True)


def register_then_unregister(w: World, m: Memory, slot: Ptr) -> Out[Unit]:
    return bind(pcc_gc_scheduler_root_register_handle(w, m, slot),
        lambda after: lambda handle: pcc_gc_scheduler_root_unregister_handle(w, after, handle))


def roundtrip_result(w: World, m: Memory, h: Nat, following: Ptr, n: Nat, sb: Nat, so: Nat, pending: Bool,
                    below: Eq[n<64, True],
                    cache_head: Eq[cell(m, Global(13), 0), Link(At(h, 0))],
                    cache_count: Eq[cell(m, Global(14), 0), Count(nonneg(n+1))],
                    cache_link: Eq[cell(m, At(h, 24), 0), Link(following)],
                    empty_slot: Eq[cell(m, At(h, 0), 0), Link(Null())],
                    marked: Eq[cell(m, Global(11), 0), Count(nonneg(1))],
                    cycle: Eq[cell(m, Global(12), 0), Count(request_word(pending))]) -> Eq[
        register_then_unregister(w, m, At(sb, so)), Done(roundtrip(m, h, following, n, At(sb, so), pending), Tt())]:
    positive: Eq[0<n+1, True] = linear()
    bounded: Eq[n+1<=64, True] = linear(below)
    slot = At(sb, so)
    after = registered(m, h, following, n+1, slot, pending)
    reg = register_result(w, m, h, following, n+1, sb, so, pending, positive, bounded,
            cache_head, cache_count, cache_link, empty_slot, cycle)
    withdraw = unregister_result(w, after, h, following, n, sb, so, True, below,
            registered_cached_next(m,h,following,n+1,slot,pending),
            registered_count_predecessor(m,h,following,n,slot,pending),
            registered_cache_link_empty(m,h,following,n+1,slot,pending),
            registered_link(m,h,following,n+1,slot,pending),
            registered_exit_mark(m,h,following,n+1,slot,pending,marked),
            registered_requested(m,h,following,n+1,slot,pending,cycle))
    return rewrite(reg, rewrite(withdraw, Refl()))


def roundtrip_cache_head(m: Memory, h: Nat, following: Ptr, n: Nat, slot: Ptr, pending: Bool) -> Eq[
        cell(roundtrip(m,h,following,n,slot,pending),Global(13),0), Link(At(h,0))]:
    return unregistered_cache_head(registered(m,h,following,n+1,slot,pending), h, following, n, True)


def roundtrip_cache_count(m: Memory, h: Nat, following: Ptr, n: Nat, slot: Ptr, pending: Bool) -> Eq[
        cell(roundtrip(m,h,following,n,slot,pending),Global(14),0), Count(nonneg(n+1))]:
    return unregistered_count(registered(m,h,following,n+1,slot,pending), h, following, n, True)


def roundtrip_cache_next(m: Memory, h: Nat, following: Ptr, n: Nat, slot: Ptr, pending: Bool) -> Eq[
        cell(roundtrip(m,h,following,n,slot,pending),At(h,24),0), Link(following)]:
    return unregistered_cache_link(registered(m,h,following,n+1,slot,pending), h, following, n, True)
