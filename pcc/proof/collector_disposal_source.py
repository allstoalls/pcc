"""How a batch is chosen, held, cleared and freed, translated from the runtime's source.

Written by ``python -m pcc.proof.extract disposal``. Do not edit: change
``freestanding_gc_cycle_slots.py`` or
``freestanding_gc_sweep_slots.py`` or
``freestanding_gc_cycle_collector.py`` and write it again. The names of globals are in ``collector_source.py``.

These functions are the counted-reference and direct-disposal projection
of the loops of ``_collect``. Classes and C-extension tags are deferred
counted owners. The private extension marker and the actual terminal
completion count are separately checked in ``cext_terminal``. A projected
release is a logical debit; the actual collector may transfer a last
counted owner into the private deferred-drop FIFO (proved separately in
``deferred_drop_scope``), leaving the physical count positive until resume.
This is the
rest of it:

    @c_abi_export('pcc_gc_cycle_collect_impl')
    def _collect(pairs, candidate_count: i64) -> i64:
        collecting_slot = global_addr('py_gc_collecting')
        if atomic_load_i32(collecting_slot, 0, 'acquire') != 0:
            return 0
        stw: i64 = pcc_stop_the_world()
        while stw != 0:
            pcc_thread_safepoint()
            stw = pcc_stop_the_world()
        if atomic_load_i32(collecting_slot, 0, 'acquire') != 0:
            pcc_resume_world()
            return 0
        collection_stw_start: i64 = pcc_platform_monotonic_us()
        pcc_gc_reclaim_retired_index_tables()
        pcc_gc_default_table_lock()
        atomic_store_i32(collecting_slot, 0, 1, 'release')
        materialized: i64 = 0
        materialization_owned: i64 = 0
        if ptr_is_null(pairs) != 0:
            if atomic_load_i32(global_addr('pcc_gc_tracking_flag_mode'), 0, 'acquire') != 0 and atomic_load_i32(global_addr('pcc_gc_tracking_materialized'), 0, 'acquire') == 0:
                materialization_owned = 1
            materialized = pcc_gc_tracked_materialize()
            if materialized < 0:
                materialization_owned = 0
        pcc_gc_tracked_count_flush()
        tracked: i64 = atomic_load_i32(global_addr('py_gc_tracked_count'), 0, 'acquire')
        if materialization_owned != 0 or materialized > tracked:
            tracked = materialized
        if ptr_is_null(pairs) == 0:
            tracked = _prepare_subset(pairs, candidate_count)
        if materialized < 0 or tracked <= 0:
            _finish_subset()
            atomic_store_i32(collecting_slot, 0, 0, 'release')
            pcc_gc_tracked_dematerialize(materialization_owned)
            pcc_gc_default_table_unlock()
            pcc_gc_record_collection_stw_pause(collection_stw_start, pcc_platform_monotonic_us())
            pcc_resume_world()
            return 0
        unreachable = malloc(tracked * 8)
        if ptr_is_null(unreachable):
            _finish_subset()
            atomic_store_i32(collecting_slot, 0, 0, 'release')
            pcc_gc_tracked_dematerialize(materialization_owned)
            pcc_gc_default_table_unlock()
            pcc_gc_record_collection_stw_pause(collection_stw_start, pcc_platform_monotonic_us())
            pcc_resume_world()
            return 0
        pcc_gc_cycle_cext_edge_mode(1)
        _recompute_reachability()
        count = collect_select(tracked, unreachable)
        count = _filter_exported_views(unreachable, count)
        raw_seen: i64 = pcc_gc_cycle_cext_edge_mode(0)
        collect_flag(count, unreachable)
        user_code = collect_hold(count, unreachable)
        deferred_drops = stack_alloc(16)
        store_ptr(deferred_drops, 0, null())
        store_ptr(deferred_drops, 8, null())
        _open_deferred_drops(deferred_drops)
        pending_cell = stack_alloc(16)
        store_ptr(pending_cell, 0, null())
        store_ptr(pending_cell, 8, null())
        weak_callbacks: i64 = py_weakref_queue_gc0_batch(pending_cell, unreachable, count)
        finalized: i64 = 0
        callback_holds = null()
        if weak_callbacks > 0 or user_code != 0:
            callback_holds = _capture_callback_holds(unreachable, count)
            _close_deferred_drops(deferred_drops)
            table_depth: i64 = pcc_gc_default_table_release_held()
            pcc_gc_record_collection_stw_pause(collection_stw_start, pcc_platform_monotonic_us())
            depth: i64 = pcc_thread_world_release_held()
            if weak_callbacks > 0:
                py_weakref_run_queued_callbacks(pending_cell, 1)
            _maybe_finalize_unreachable(callback_holds, count)
            pcc_thread_world_reacquire_held(depth)
            collection_stw_start = pcc_platform_monotonic_us()
            pcc_gc_default_table_reacquire_held(table_depth)
            _open_deferred_drops(deferred_drops)
            _revalidate_callback_holds(callback_holds, unreachable, count)
            finalized = 1
        if raw_seen != 0:
            if ptr_is_null(callback_holds) != 0:
                callback_holds = _capture_callback_holds(unreachable, count)
            if finalized != 0:
                _recheck_batch_mode(unreachable, count, 1)
                collection_stw_start = _settle_late_finalizers(callback_holds, unreachable, count, deferred_drops, collection_stw_start, 1)
            collection_stw_start = _settle_value_only_clear(callback_holds, unreachable, count, deferred_drops, collection_stw_start)
            finalized = 1
        if weak_callbacks != 0 or finalized != 0:
            _recheck_batch(unreachable, count)
            collection_stw_start = _settle_late_finalizers(callback_holds, unreachable, count, deferred_drops, collection_stw_start, 0)
            collect_rearm(count, unreachable)
        if managed_buffers != 0:
            if ptr_is_null(callback_holds) != 0:
                callback_holds = _capture_callback_holds(unreachable, count)
            collection_stw_start = _settle_managed_buffers(callback_holds, unreachable, count, deferred_drops, collection_stw_start)
            finalized = 1
        _prepare_memoryview_exports(unreachable, count)
        py_weakref_clear_gc0_candidates()
        collect_clear(count, unreachable)
        i: i64 = 0
        collected: i64 = 0
        survivors = malloc((count + 1) * 8)
        if ptr_is_null(survivors) != 0:
            pcc_platform_abort()
        cext_pending = stack_alloc(8)
        store_ptr(cext_pending, 0, null())
        collected, survivor_count = collect_free(i, count, unreachable, collected, survivors)
        survivor_count = _append_dropped_holds(callback_holds, count, survivors, survivor_count)
        _finish_subset()
        atomic_store_i32(collecting_slot, 0, 0, 'release')
        pcc_gc_tracked_dematerialize(materialization_owned)
        _close_deferred_drops(deferred_drops)
        pcc_gc_default_table_unlock()
        pcc_gc_record_collection_stw_pause(collection_stw_start, pcc_platform_monotonic_us())
        pcc_resume_world()
        collect_drain(collected, unreachable)
        free(unreachable)
        tail_table_depth: i64 = 0
        tail_world_depth: i64 = 0
        pending_drops: i64 = 0 if ptr_is_null(load_ptr(deferred_drops, 0)) != 0 else 1
        if survivor_count > 0 or pending_drops != 0:
            tail_table_depth = pcc_gc_default_table_release_held()
            tail_world_depth = pcc_thread_world_release_held()
        _drain_deferred_drops(deferred_drops)
        cext_marks = load_ptr(cext_pending, 0)
        collect_release(survivor_count, survivors)
        if ptr_is_null(cext_marks) == 0:
            free(cext_marks)
        free(survivors)
        if survivor_count > 0 or pending_drops != 0:
            pcc_thread_world_reacquire_held(tail_world_depth)
            pcc_gc_default_table_reacquire_held(tail_table_depth)
        return collected

The loops are translated without these statements:

    flags: i64 = load_i32(obj, 12) & ~PY_FLAG_GC_TRACKED
    tag: i64 = load_i32(obj, 8)
    if tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE or tag == PY_TYPE_DICT or (tag == PY_TYPE_SET) or (tag == PY_TYPE_DESCRIBED_LAYOUT):
        flags = flags | PY_FLAG_GC_DEALLOCATING
    elif finalized == 0 and weak_callbacks == 0 and (tag == PY_TYPE_INSTANCE or (tag >= PY_TYPE_USER_CLASS_START and tag < PY_TYPE_CEXT_TAG_BASE and (tag != PY_TYPE_VALUEBOX))) and (flags == 0 or flags == atomic_load_i32(global_addr('pcc_gc_tracking_young_bit'), 0, 'acquire')) and (load_i32(global_addr('pcc_class_del_defined_count'), 0) == 0):
        flags = flags | PY_FLAG_GC_DEALLOCATING
    store_i32(obj, 12, flags)
    if load_i32(node, 16) & _SUBSET_REACHABLE == 0:
        extension_obj = load_ptr(node, 0)
        extension_tag: i64 = load_i32(extension_obj, 8)
        if extension_tag == abi_constant('object.type.thread') or (extension_tag >= PY_TYPE_CEXT_TAG_BASE and pcc_capi_is_cext_type_tag(extension_tag) != 0):
            _mark_cext_survivor(cext_pending, count + 1, survivor_count)
    managed_buffers: i64 = 0
    if load_i32(obj, 8) == abi_constant('object.type.managed_buffer'):
        managed_buffers = 1
    if i & _RETIRED_NODE_POLL_INTERVAL - 1 == 0:
        pcc_thread_safepoint()
"""
from __future__ import annotations

from pcc.proof.collector_source import in_collection, subset_node
from pcc.proof.collector_disposal_kind import deferred_kind
from pcc.proof.integer import int_add, int_eq, int_lt, int_mul, int_sub
from pcc.proof.memory import (
    Bits, Count, Done, Global, Link, Memory, Null, Out, Ptr, State, Unfinished, World, bind, dispose, flags_and, flags_not,
    flags_or, flags_zero, free, is_null, is_tagged, item, load_i32, load_i64, load_number, load_ptr, release, retain, store, visit_slots,
)
from pcc.proof.prelude import And, Both, Tt, Unit
from pcc.proof.runtime import Int, Nat, nonneg


def pcc_gc_cycle_is_unreachable(w: World, m: Memory, o: Ptr) -> Out[Int]:
    return (Done(m, nonneg(0)) if (is_null(o) or is_tagged(o)) else bind(Done(m, w.node_of(o)), lambda m: lambda node: bind(in_collection(w, m, node), lambda m: lambda t1: (Done(m, nonneg(0)) if (t1 == nonneg(0)) else bind(load_i32(m, node, 16), lambda m: lambda t2: (Done(m, nonneg(1)) if flags_zero(flags_and(t2, Bits(True, False, False, False, False, False, False))) else Done(m, nonneg(0))))))))


def pcc_gc_cycle_clear_slot(w: World, m: Memory, slot: Ptr, role: Int, context: Ptr) -> Out[Unit]:
    return (Done(m, Tt()) if (not (role == nonneg(1))) else bind(load_ptr(m, slot, 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda child: bind(store(m, slot, 0, Link(Null())), lambda m: lambda _: (Done(m, Tt()) if (is_null(child) or is_tagged(child)) else bind(pcc_gc_cycle_is_unreachable(w, m, child), lambda m: lambda t2: bind((bind(load_number(m, child, 8), lambda m: lambda t3: Done(m, (not deferred_kind(t3)))) if (not (t2 == nonneg(0))) else Done(m, False)), lambda m: lambda t4: (Done(m, Tt()) if t4 else bind(release(m, child), lambda m: lambda _: Done(m, Tt()))))))))))


def pcc_gc_cycle_clear_referents(w: World, m: Memory, obj: Ptr) -> Out[Unit]:
    return (Done(m, Tt()) if (is_null(obj) or is_tagged(obj)) else bind(load_number(m, obj, 8), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda tag: bind(visit_slots(lambda m: lambda slot: lambda role: pcc_gc_cycle_clear_slot(w, m, slot, role, Null()), m, w.slots_of(obj)), lambda m: lambda _: bind(Done(m, nonneg(1)), lambda m: lambda handled: bind((Done(m, Tt()) if (not (handled == nonneg(0))) else Done(m, Tt())), lambda m: lambda _: Done(m, Tt())))))))


def collect_select_loop1(fuel: Nat, w: World, m: Memory, tracked: Int, unreachable: Ptr, count: Int, index: Int) -> Out[Int]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(subset_node(w, m, index), lambda m: lambda t2: bind(Done(m, t2), lambda m: lambda node: bind((bind(load_i32(m, node, 16), lambda m: lambda t3: Done(m, flags_zero(flags_and(t3, Bits(True, False, False, False, False, False, False))))) if (not is_null(node)) else Done(m, False)), lambda m: lambda t4: bind((bind(load_ptr(m, node, 0), lambda m: lambda t6: bind(load_i64(m, t6, 0), lambda m: lambda t5: bind((bind(store(m, item(unreachable, (count * nonneg(8))), 0, Link(node)), lambda m: lambda _: bind(Done(m, (count + nonneg(1))), lambda m: lambda count: Done(m, count))) if (nonneg(0) < t5) else Done(m, count)), lambda m: lambda count: Done(m, count)))) if t4 else Done(m, count)), lambda m: lambda count: bind(Done(m, (index + nonneg(1))), lambda m: lambda index: collect_select_loop1(fuel - 1, w, m, tracked, unreachable, count, index)))))) if (index < tracked) else Done(m, count))


def collect_select_loop2(fuel: Nat, w: World, m: Memory, unreachable: Ptr, count: Int, node: Ptr) -> Out[Int]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_i32(m, node, 16), lambda m: lambda t8: bind((bind(load_ptr(m, node, 0), lambda m: lambda t9: bind(Done(m, t9), lambda m: lambda obj_n: bind(load_i64(m, obj_n, 0), lambda m: lambda t10: bind((bind(store(m, item(unreachable, (count * nonneg(8))), 0, Link(node)), lambda m: lambda _: bind(Done(m, (count + nonneg(1))), lambda m: lambda count: Done(m, count))) if (nonneg(0) < t10) else Done(m, count)), lambda m: lambda count: Done(m, count))))) if flags_zero(t8) else Done(m, count)), lambda m: lambda count: bind(load_ptr(m, node, 32), lambda m: lambda t11: bind(Done(m, t11), lambda m: lambda node: collect_select_loop2(fuel - 1, w, m, unreachable, count, node))))) if (not is_null(node)) else Done(m, count))


def collect_select(fuel: Nat, w: World, m: Memory, tracked: Int, unreachable: Ptr) -> Out[Int]:
    return bind(Done(m, nonneg(0)), lambda m: lambda count: bind(load_i32(m, Global(0), 0), lambda m: lambda t1: bind((bind(Done(m, nonneg(0)), lambda m: lambda index: bind(collect_select_loop1(fuel, w, m, tracked, unreachable, count, index), lambda m: lambda count: Done(m, count))) if (not flags_zero(t1)) else bind(load_ptr(m, Global(6), 0), lambda m: lambda t7: bind(Done(m, t7), lambda m: lambda node: bind(collect_select_loop2(fuel, w, m, unreachable, count, node), lambda m: lambda count: Done(m, count))))), lambda m: lambda count: Done(m, count))))


def collect_flag_loop1(fuel: Nat, w: World, m: Memory, count: Int, unreachable: Ptr, i: Int) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, item(unreachable, (i * nonneg(8))), 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t2: Done(m, (not is_null(t2)))) if (not is_null(node)) else Done(m, False)), lambda m: lambda t3: bind((bind(load_i32(m, node, 16), lambda m: lambda t4: bind(store(m, node, 16, State(flags_or(t4, Bits(False, False, False, False, True, False, False)))), lambda m: lambda _: Done(m, Tt()))) if t3 else Done(m, Tt())), lambda m: lambda _: bind(Done(m, (i + nonneg(1))), lambda m: lambda i: collect_flag_loop1(fuel - 1, w, m, count, unreachable, i)))))) if (i < count) else Done(m, Tt()))


def collect_flag(fuel: Nat, w: World, m: Memory, count: Int, unreachable: Ptr) -> Out[Unit]:
    return bind(Done(m, nonneg(0)), lambda m: lambda i: bind(collect_flag_loop1(fuel, w, m, count, unreachable, i), lambda m: lambda _: Done(m, Tt())))


def collect_hold_loop1(fuel: Nat, w: World, m: Memory, count: Int, unreachable: Ptr, user_code: Int, i: Int) -> Out[Int]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, item(unreachable, (i * nonneg(8))), 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t2: Done(m, (not is_null(t2)))) if (not is_null(node)) else Done(m, False)), lambda m: lambda t3: bind((bind(load_ptr(m, node, 0), lambda m: lambda t4: bind(Done(m, t4), lambda m: lambda obj: bind(retain(m, obj), lambda m: lambda _: bind(load_i32(m, node, 16), lambda m: lambda t5: bind(store(m, node, 16, State(flags_or(t5, Bits(False, False, False, False, False, True, False)))), lambda m: lambda _: bind((bind((Done(m, True) if (not ((nonneg(1) if w.pending(0)(obj) else nonneg(0)) == nonneg(0))) else Done(m, (not ((nonneg(1) if w.pending(1)(obj) else nonneg(0)) == nonneg(0))))), lambda m: lambda t6: Done(m, t6)) if (user_code == nonneg(0)) else Done(m, False)), lambda m: lambda t7: bind((bind(Done(m, nonneg(1)), lambda m: lambda user_code: Done(m, user_code)) if t7 else Done(m, user_code)), lambda m: lambda user_code: Done(m, user_code)))))))) if t3 else Done(m, user_code)), lambda m: lambda user_code: bind(Done(m, (i + nonneg(1))), lambda m: lambda i: collect_hold_loop1(fuel - 1, w, m, count, unreachable, user_code, i)))))) if (i < count) else Done(m, user_code))


def collect_hold(fuel: Nat, w: World, m: Memory, count: Int, unreachable: Ptr) -> Out[Int]:
    return bind(Done(m, nonneg(0)), lambda m: lambda user_code: bind(Done(m, nonneg(0)), lambda m: lambda i: bind(collect_hold_loop1(fuel, w, m, count, unreachable, user_code, i), lambda m: lambda user_code: Done(m, user_code))))


def collect_rearm_loop1(fuel: Nat, w: World, m: Memory, count: Int, unreachable: Ptr, i: Int) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, item(unreachable, (i * nonneg(8))), 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t2: bind((bind(load_i32(m, node, 16), lambda m: lambda t3: Done(m, flags_zero(flags_and(t3, Bits(True, False, False, False, False, False, False))))) if (not is_null(t2)) else Done(m, False)), lambda m: lambda t4: Done(m, t4))) if (not is_null(node)) else Done(m, False)), lambda m: lambda t5: bind((bind(load_i32(m, node, 16), lambda m: lambda t6: bind(store(m, node, 16, State(flags_or(t6, Bits(False, False, False, False, True, False, False)))), lambda m: lambda _: Done(m, Tt()))) if t5 else Done(m, Tt())), lambda m: lambda _: bind(Done(m, (i + nonneg(1))), lambda m: lambda i: collect_rearm_loop1(fuel - 1, w, m, count, unreachable, i)))))) if (i < count) else Done(m, Tt()))


def collect_rearm(fuel: Nat, w: World, m: Memory, count: Int, unreachable: Ptr) -> Out[Unit]:
    return bind(Done(m, nonneg(0)), lambda m: lambda i: bind(collect_rearm_loop1(fuel, w, m, count, unreachable, i), lambda m: lambda _: Done(m, Tt())))


def collect_clear_loop1(fuel: Nat, w: World, m: Memory, count: Int, unreachable: Ptr, i: Int) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, item(unreachable, (i * nonneg(8))), 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t2: Done(m, (not is_null(t2)))) if (not is_null(node)) else Done(m, False)), lambda m: lambda t3: bind((bind(load_i32(m, node, 16), lambda m: lambda t4: bind(store(m, node, 16, State(flags_and(t4, flags_not(Bits(False, False, False, True, True, True, False))))), lambda m: lambda _: Done(m, Tt()))) if t3 else Done(m, Tt())), lambda m: lambda _: bind((bind(load_ptr(m, node, 0), lambda m: lambda t5: bind((bind(load_i32(m, node, 16), lambda m: lambda t6: Done(m, flags_zero(flags_and(t6, Bits(True, False, False, False, False, False, False))))) if (not is_null(t5)) else Done(m, False)), lambda m: lambda t7: Done(m, t7))) if (not is_null(node)) else Done(m, False)), lambda m: lambda t8: bind((bind(load_ptr(m, node, 0), lambda m: lambda t9: bind(Done(m, t9), lambda m: lambda obj: bind(pcc_gc_cycle_clear_referents(w, m, obj), lambda m: lambda _: Done(m, Tt())))) if t8 else Done(m, Tt())), lambda m: lambda _: bind(Done(m, (i + nonneg(1))), lambda m: lambda i: collect_clear_loop1(fuel - 1, w, m, count, unreachable, i)))))))) if (i < count) else Done(m, Tt()))


def collect_clear(fuel: Nat, w: World, m: Memory, count: Int, unreachable: Ptr) -> Out[Unit]:
    return bind(Done(m, nonneg(0)), lambda m: lambda i: bind(collect_clear_loop1(fuel, w, m, count, unreachable, i), lambda m: lambda _: Done(m, Tt())))


def collect_free_loop1(fuel: Nat, w: World, m: Memory, i: Int, count: Int, unreachable: Ptr, collected: Int, survivors: Ptr, survivor_count: Int) -> Out[And[Int, Int]]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, item(unreachable, (i * nonneg(8))), 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t2: bind((bind(load_i32(m, node, 16), lambda m: lambda t3: bind((bind(load_ptr(m, node, 0), lambda m: lambda t5: bind(load_number(m, t5, 8), lambda m: lambda t4: Done(m, (not deferred_kind(t4))))) if flags_zero(flags_and(t3, Bits(True, False, False, False, False, False, False))) else Done(m, False)), lambda m: lambda t6: Done(m, t6))) if (not is_null(t2)) else Done(m, False)), lambda m: lambda t7: Done(m, t7))) if (not is_null(node)) else Done(m, False)), lambda m: lambda t8: (bind(load_ptr(m, node, 0), lambda m: lambda t9: bind(Done(m, t9), lambda m: lambda obj: bind(store(m, obj, 0, Count(nonneg(0))), lambda m: lambda _: bind(store(m, item(unreachable, (collected * nonneg(8))), 0, Link(node)), lambda m: lambda _: bind(dispose(w, m, obj), lambda m: lambda _: bind(Done(m, (collected + nonneg(1))), lambda m: lambda collected: bind(Done(m, (i + nonneg(1))), lambda m: lambda i: collect_free_loop1(fuel - 1, w, m, i, count, unreachable, collected, survivors, survivor_count)))))))) if t8 else bind((bind(load_ptr(m, node, 0), lambda m: lambda t10: Done(m, (not is_null(t10)))) if (not is_null(node)) else Done(m, False)), lambda m: lambda t11: bind((bind(load_ptr(m, node, 0), lambda m: lambda t12: bind(store(m, item(survivors, (survivor_count * nonneg(8))), 0, Link(t12)), lambda m: lambda _: bind(Done(m, (survivor_count + nonneg(1))), lambda m: lambda survivor_count: Done(m, survivor_count)))) if t11 else Done(m, survivor_count)), lambda m: lambda survivor_count: bind(Done(m, (i + nonneg(1))), lambda m: lambda i: collect_free_loop1(fuel - 1, w, m, i, count, unreachable, collected, survivors, survivor_count)))))))) if (i < count) else Done(m, Both(collected, survivor_count)))


def collect_free(fuel: Nat, w: World, m: Memory, i: Int, count: Int, unreachable: Ptr, collected: Int, survivors: Ptr) -> Out[And[Int, Int]]:
    return bind(Done(m, nonneg(0)), lambda m: lambda survivor_count: bind(collect_free_loop1(fuel, w, m, i, count, unreachable, collected, survivors, survivor_count), lambda m: lambda t13: Done(m, t13)))


def collect_drain_loop1(fuel: Nat, w: World, m: Memory, collected: Int, unreachable: Ptr, i: Int) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, item(unreachable, (i * nonneg(8))), 0), lambda m: lambda t1: bind(free(m, t1), lambda m: lambda _: bind(Done(m, (i + nonneg(1))), lambda m: lambda i: collect_drain_loop1(fuel - 1, w, m, collected, unreachable, i)))) if (i < collected) else Done(m, Tt()))


def collect_drain(fuel: Nat, w: World, m: Memory, collected: Int, unreachable: Ptr) -> Out[Unit]:
    return bind(Done(m, nonneg(0)), lambda m: lambda i: bind(collect_drain_loop1(fuel, w, m, collected, unreachable, i), lambda m: lambda _: Done(m, Tt())))


def collect_release_loop1(fuel: Nat, w: World, m: Memory, survivor_count: Int, survivors: Ptr, i: Int) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, item(survivors, (i * nonneg(8))), 0), lambda m: lambda t1: bind(release(m, t1), lambda m: lambda _: bind(Done(m, (i + nonneg(1))), lambda m: lambda i: collect_release_loop1(fuel - 1, w, m, survivor_count, survivors, i)))) if (i < survivor_count) else Done(m, Tt()))


def collect_release(fuel: Nat, w: World, m: Memory, survivor_count: Int, survivors: Ptr) -> Out[Unit]:
    return bind(Done(m, nonneg(0)), lambda m: lambda i: bind(collect_release_loop1(fuel, w, m, survivor_count, survivors, i), lambda m: lambda _: Done(m, Tt())))
