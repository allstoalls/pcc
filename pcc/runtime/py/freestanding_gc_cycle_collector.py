"""Backend-0 stop-the-world cycle-collector orchestration.

Object geometry is owned by ``freestanding_gc_object_slots.py`` and the
subtract/mark/clear actions are owned by ``freestanding_gc_cycle_slots.py``.
This module owns only the raw backend-0 collection state machine.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.runtime.py.py_abi_constants import (
    PY_FLAG_GC_DEALLOCATING, PY_FLAG_GC_TRACKED, PY_TYPE_CEXT_TAG_BASE, PY_TYPE_DESCRIBED_LAYOUT,
    PY_TYPE_DICT, PY_TYPE_INSTANCE, PY_TYPE_LIST, PY_TYPE_SET, PY_TYPE_TUPLE, PY_TYPE_USER_CLASS_START,
    PY_TYPE_VALUEBOX,
)
from pcc.unsafe import (
    atomic_load_i32,
    atomic_load_i64,
    atomic_store_i32,
    abi_constant,
    define_global_i32,
    define_thread_local_ptr_null,
    free,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_i8,
    load_ptr,
    malloc,
    memset,
    null,
    ptr_add,
    ptr_is_null,
    ptr_eq,
    stack_alloc,
    store_i32,
    store_i64,
    store_i8,
    store_ptr,
)


__pcc_freestanding__ = True


py_dealloc_int = extern("py_dealloc_int", (c_ptr,), c_void)
py_dealloc_float = extern("py_dealloc_float", (c_ptr,), c_void)
py_dealloc_str = extern("py_dealloc_str", (c_ptr,), c_void)
py_dealloc_bytearray = extern("py_dealloc_bytearray", (c_ptr,), c_void)
py_dealloc_list = extern("py_dealloc_list", (c_ptr,), c_void)
py_dealloc_tuple = extern("py_dealloc_tuple", (c_ptr,), c_void)
py_dealloc_described_layout = extern("py_dealloc_described_layout", (c_ptr,), c_void)
py_dealloc_dict = extern("py_dealloc_dict", (c_ptr,), c_void)
py_dealloc_set = extern("py_dealloc_set", (c_ptr,), c_void)
py_dealloc_func = extern("py_dealloc_func", (c_ptr,), c_void)
py_class_dealloc = extern("py_class_dealloc", (c_ptr,), c_void)
py_instance_dealloc = extern("py_instance_dealloc", (c_ptr,), c_void)
py_descriptor_dealloc = extern("py_descriptor_dealloc", (c_ptr,), c_void)
py_dealloc_exc = extern("py_dealloc_exc", (c_ptr,), c_void)
py_dealloc_iter = extern("py_dealloc_iter", (c_ptr,), c_void)
py_dealloc_gen = extern("py_dealloc_gen", (c_ptr,), c_void)
py_dealloc_coroutine = extern("py_dealloc_coroutine", (c_ptr,), c_void)
py_dealloc_continuation = extern("py_dealloc_continuation", (c_ptr,), c_void)
py_dealloc_task = extern("py_dealloc_task", (c_ptr,), c_void)
py_dealloc_virtual_thread = extern("py_dealloc_virtual_thread", (c_ptr,), c_void)
py_dealloc_vthread_channel = extern(
    "py_dealloc_vthread_channel", (c_ptr,), c_void
)
py_dealloc_memoryview = extern("py_dealloc_memoryview", (c_ptr,), c_void)
py_dealloc_managed_buffer = extern("py_dealloc_managed_buffer", (c_ptr,), c_void)
pcc_capi_managed_buffer_take = extern("pcc_capi_managed_buffer_take", (c_ptr,), c_ptr)
pcc_capi_managed_buffer_drop_record = extern("pcc_capi_managed_buffer_drop_record", (c_ptr,), c_void)
pcc_py_gc_minor_graph_lock_depth = extern("pcc_py_gc_minor_graph_lock_depth", (), c_int64)
py_dealloc_file = extern("py_dealloc_file", (c_ptr,), c_void)
pcc_memoryview_gc_has_exports = extern("pcc_memoryview_gc_has_exports", (c_ptr,), c_int64)
pcc_gc_cycle_is_unreachable = extern("pcc_gc_cycle_is_unreachable", (c_ptr,), c_int64)
pcc_memoryview_gc_prepare_clear = extern("pcc_memoryview_gc_prepare_clear", (c_ptr,), c_void)
py_dealloc_weakref = extern("py_dealloc_weakref", (c_ptr,), c_void)
py_dealloc_generic = extern("py_dealloc_generic", (c_ptr,), c_void)
py_user_del_dispatch = extern("py_user_del_dispatch", (c_ptr,), c_void)
py_weakref_invalidate = extern("py_weakref_invalidate", (c_ptr,), c_void)
py_weakref_clear_gc0_candidates = extern(
    "py_weakref_clear_gc0_candidates", (), c_int64
)
py_weakref_clear_gc0_candidates_open = extern(
    "py_weakref_clear_gc0_candidates_open", (), c_int64
)
pcc_gc_note_object_freeing = extern(
    "pcc_gc_note_object_freeing", (c_ptr,), c_void
)
pcc_thread_owns_stopped_world = extern("pcc_thread_owns_stopped_world", (), c_int64)
pcc_stop_the_world = extern("pcc_stop_the_world", (), c_int64)
pcc_resume_world = extern("pcc_resume_world", (), c_int64)
pcc_platform_monotonic_us = extern("pcc_platform_monotonic_us", (), c_int64)
pcc_gc_record_collection_stw_pause = extern(
    "pcc_gc_record_collection_stw_pause", (c_int64, c_int64), c_void
)
pcc_gc_reclaim_retired_index_tables = extern(
    "pcc_gc_reclaim_retired_index_tables", (), c_int64
)
pcc_thread_safepoint = extern("pcc_thread_safepoint", (), c_void)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_capi_is_cext_type_tag = extern(
    "pcc_capi_is_cext_type_tag", (c_int64,), c_int64
)
pcc_capi_dealloc_cext_object = extern("pcc_capi_dealloc_cext_object", (c_ptr, c_int64), c_int64)
py_gc_index_find = extern("py_gc_index_find", (c_ptr,), c_ptr)
py_gc_index_remove = extern("py_gc_index_remove", (c_ptr,), c_ptr)
pcc_gc_default_unlink_tracked_node = extern(
    "pcc_gc_default_unlink_tracked_node", (c_ptr,), c_void
)
pcc_gc_default_table_lock = extern("pcc_gc_default_table_lock", (), c_void)
py_incref = extern("py_incref", (c_ptr,), c_void)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_user_del_pending = extern("py_user_del_pending", (c_ptr,), c_int64)
pcc_capi_cext_finalize_pending = extern("pcc_capi_cext_finalize_pending", (c_ptr,), c_int64)
pcc_capi_finalize_cext_object = extern("pcc_capi_finalize_cext_object", (c_ptr,), c_int64)
pcc_capi_cext_clear_pending = extern("pcc_capi_cext_clear_pending", (c_ptr,), c_int64)
pcc_capi_clear_cext_object = extern("pcc_capi_clear_cext_object", (c_ptr,), c_int64)
pcc_capi_visit_cext_object_edges = extern("pcc_capi_visit_cext_object_edges", (c_ptr, c_ptr, c_ptr), c_int32)
pcc_gc_cycle_cext_edge_mode = extern("pcc_gc_cycle_cext_edge_mode", (c_int64,), c_int64)
py_weakref_queue_gc0_batch = extern(
    "py_weakref_queue_gc0_batch", (c_ptr, c_ptr, c_int64), c_int64
)
py_weakref_run_queued_callbacks = extern(
    "py_weakref_run_queued_callbacks", (c_ptr, c_int64), c_void
)
pcc_gc_default_table_release_held = extern("pcc_gc_default_table_release_held", (), c_int64)
pcc_gc_default_table_reacquire_held = extern(
    "pcc_gc_default_table_reacquire_held", (c_int64,), c_void
)
pcc_thread_world_release_held = extern("pcc_thread_world_release_held", (), c_int64)
pcc_thread_world_reacquire_held = extern(
    "pcc_thread_world_reacquire_held", (c_int64,), c_void
)
pcc_gc_tracked_materialize = extern("pcc_gc_tracked_materialize", (), c_int64)
pcc_gc_tracked_dematerialize = extern("pcc_gc_tracked_dematerialize", (c_int64,), c_void)
pcc_gc_default_table_unlock = extern(
    "pcc_gc_default_table_unlock", (), c_void
)
pcc_gc_cycle_direct_dispose_tag = extern("pcc_gc_cycle_direct_dispose_tag", (c_int64,), c_int64)
pcc_thread_gc_release_hold = extern("pcc_thread_gc_release_hold", (c_ptr,), c_int64)
pcc_capi_cext_release_hold = extern("pcc_capi_cext_release_hold", (c_ptr,), c_int64)
pcc_gc_cycle_visit_subtract = extern(
    "pcc_gc_cycle_visit_subtract", (c_ptr,), c_void
)
pcc_gc_visit_native_root_frames = extern(
    "pcc_gc_visit_native_root_frames", (), c_int64
)
pcc_gc_cycle_mark_reachable = extern(
    "pcc_gc_cycle_mark_reachable", (c_ptr,), c_void
)
pcc_gc_cycle_clear_referents = extern(
    "pcc_gc_cycle_clear_referents", (c_ptr,), c_void
)


# A candidate record is two raw identities, never an extra object owner.
# Validate the current index before dereferencing a saved node; stale entries,
# duplicate entries, and recycled addresses cannot prove garbage by themselves.
_SUBSET_NODE = 0
_SUBSET_OBJECT = 8
_RETIRED_NODE_POLL_INTERVAL = 64
_SUBSET_RECORD_BYTES = 16
_SUBSET_CANDIDATE = 4
_SUBSET_REACHABLE = 1
# This cycle collector owns zeros produced by its own finalizers. They are
# distinct from a mutator parked after a last decrement and before untrack.
_COLLECTOR_FINALIZED_ZERO = 8
# The fixed disposal set for early callbacks and silent late weakref clearing.
_COLLECTOR_WEAK_CANDIDATE = 16
# The collection holds one reference to each member of its batch while
# finalizers and weak callbacks run with the world resumed (CPython's
# unreachable worklist reference); reachability discounts it.
_COLLECTOR_HELD = 32


pcc_gc_tracked_count_flush = extern("pcc_gc_tracked_count_flush", (), c_void)


@c_abi_export("pcc_gc_cycle_is_weak_candidate")
def pcc_gc_cycle_is_weak_candidate(obj) -> i64:
    if ptr_is_null(obj) != 0 or is_tagged_int(obj) != 0:
        return 0
    if atomic_load_i32(global_addr("py_gc_collecting"), 0, "acquire") == 0:
        return 0
    node = py_gc_index_find(obj)
    if ptr_is_null(node) != 0 or ptr_eq(load_ptr(node, 0), obj) == 0:
        return 0
    return 1 if (load_i32(node, 16) & _COLLECTOR_WEAK_CANDIDATE) != 0 else 0


@c_abi_export("pcc_gc_cycle_subset_node")
def _subset_node(index: i64):
    pairs = global_load_ptr("pcc_gc_cycle_subset_pairs")
    record = ptr_add(pairs, index * _SUBSET_RECORD_BYTES)
    obj = load_ptr(record, _SUBSET_OBJECT)
    node = py_gc_index_find(obj)
    if ptr_is_null(node) != 0 or ptr_eq(node, load_ptr(record, _SUBSET_NODE)) == 0:
        return null()
    if ptr_eq(load_ptr(node, 0), obj) == 0:
        return null()
    return node


@c_abi_export("pcc_gc_cycle_subset_prepare")
def _prepare_subset(pairs, count: i64) -> i64:
    owned = malloc(count * _SUBSET_RECORD_BYTES)
    if ptr_is_null(owned) != 0:
        return -1
    valid: i64 = 0
    index: i64 = 0
    while index < count:
        source = ptr_add(pairs, index * _SUBSET_RECORD_BYTES)
        obj = load_ptr(source, _SUBSET_OBJECT)
        node = py_gc_index_find(obj)
        if ptr_is_null(node) == 0 and ptr_eq(node, load_ptr(source, _SUBSET_NODE)) != 0:
            # 64: the node of a full collection in bounded stops is in no
            # stopped-world view, so it is no candidate record either.
            if ptr_eq(load_ptr(node, 0), obj) != 0 and (load_i32(node, 16) & (_SUBSET_CANDIDATE | 64)) == 0:
                destination = ptr_add(owned, valid * _SUBSET_RECORD_BYTES)
                store_ptr(destination, _SUBSET_NODE, node)
                store_ptr(destination, _SUBSET_OBJECT, obj)
                store_i32(node, 16, _SUBSET_CANDIDATE)
                valid = valid + 1
        index = index + 1
    global_store_ptr("pcc_gc_cycle_subset_pairs", owned)
    store_i64(global_addr("pcc_gc_cycle_subset_count"), 0, valid)
    store_i32(global_addr("pcc_gc_cycle_subset_active"), 0, 1)
    return valid


@c_abi_export("pcc_gc_cycle_subset_finish")
def _finish_subset() -> None:
    if load_i32(global_addr("pcc_gc_cycle_subset_active"), 0) == 0:
        return
    count: i64 = load_i64(global_addr("pcc_gc_cycle_subset_count"), 0)
    index: i64 = 0
    while index < count:
        node = _subset_node(index)
        if ptr_is_null(node) == 0:
            store_i32(node, 16, load_i32(node, 16) & ~_SUBSET_CANDIDATE)
        index = index + 1
    pairs = global_load_ptr("pcc_gc_cycle_subset_pairs")
    global_store_ptr("pcc_gc_cycle_subset_pairs", null())
    store_i64(global_addr("pcc_gc_cycle_subset_count"), 0, 0)
    store_i32(global_addr("pcc_gc_cycle_subset_active"), 0, 0)
    free(pairs)


@c_abi_export("pcc_gc_cycle_subset_recompute")
def _recompute_subset() -> None:
    count: i64 = load_i64(global_addr("pcc_gc_cycle_subset_count"), 0)
    index: i64 = 0
    while index < count:
        node = _subset_node(index)
        if ptr_is_null(node) == 0:
            obj = load_ptr(node, 0)
            kept: i64 = load_i32(node, 16) & (_COLLECTOR_FINALIZED_ZERO | _COLLECTOR_HELD)
            held: i64 = 0
            if (kept & _COLLECTOR_HELD) != 0:
                held = 1
            store_i64(node, 8, load_i64(obj, 0) - held)
            store_i32(node, 16, _SUBSET_CANDIDATE | kept)
        index = index + 1
    index = 0
    while index < count:
        node = _subset_node(index)
        if ptr_is_null(node) == 0:
            pcc_gc_cycle_visit_subtract(load_ptr(node, 0))
        index = index + 1
    index = 0
    while index < count:
        node = _subset_node(index)
        if ptr_is_null(node) == 0:
            obj = load_ptr(node, 0)
            if load_i64(node, 8) > 0 or (
                load_i64(obj, 0) == 0
                and (load_i32(node, 16) & _COLLECTOR_FINALIZED_ZERO) == 0
            ):
                pcc_gc_cycle_mark_reachable(obj)
        index = index + 1
    _mark_runtime_roots()


@c_abi_export("pcc_gc_cycle_mapped_root_count")
def _mapped_root_count(frame_map) -> i64:
    if ptr_is_null(frame_map) != 0:
        return 0
    root_count: i64 = load_i32(frame_map, 0)
    if root_count == -2147483648:
        return 0
    if root_count < 0:
        root_count = 0 - root_count
    if root_count > 100000:
        return 0
    return root_count


@c_abi_export("pcc_gc_cycle_mark_root_slot")
@c_abi_export("pcc_gc_cycle_mark_root_slot")
def _mark_root_slot(slot_base, slot_offset: i64) -> None:
    if ptr_is_null(slot_base) != 0:
        return
    child = pcc_gc_load_ptr(null(), ptr_add(slot_base, slot_offset))
    pcc_gc_cycle_mark_reachable(child)


@c_abi_export("pcc_gc_cycle_mark_root_slots")
def _mark_root_slots(root_slots, root_count: i64) -> i64:
    if ptr_is_null(root_slots) != 0:
        return 0
    if root_count <= 0 or root_count > 100000:
        return 0
    i: i64 = 0
    while i < root_count:
        _mark_root_slot(root_slots, i * 8)
        i = i + 1
    return root_count


@c_abi_export("pcc_gc_cycle_visit_mapped_root_slots")
def _visit_mapped_root_slots(frame_map, root_slots) -> i64:
    root_count: i64 = _mapped_root_count(frame_map)
    return _mark_root_slots(root_slots, root_count)


@c_abi_export("pcc_gc_cycle_visit_scheduler_root_slots")
def _visit_scheduler_root_slots() -> i64:
    visited: i64 = 0
    node = global_load_ptr("pcc_gc_scheduler_root_head")
    while ptr_is_null(node) == 0:
        slot = load_ptr(node, 0)
        if ptr_is_null(slot) == 0:
            _mark_root_slot(slot, 0)
            visited = visited + 1
        node = load_ptr(node, 8)
    return visited


@c_abi_export("pcc_gc_cycle_mark_runtime_roots")
def _mark_runtime_roots() -> None:
    if load_i32(global_addr("pcc_gc_cycle_subset_active"), 0) != 0:
        count: i64 = load_i64(global_addr("pcc_gc_cycle_subset_count"), 0)
        index: i64 = 0
        while index < count:
            node = _subset_node(index)
            if ptr_is_null(node) == 0:
                obj = load_ptr(node, 0)
                if (load_i32(obj, 12) & 64) != 0:
                    pcc_gc_cycle_mark_reachable(obj)
            index = index + 1
    else:
        node = global_load_ptr("py_gc_head")
        while ptr_is_null(node) == 0:
            obj = load_ptr(node, 0)
            if ptr_is_null(obj) == 0 and is_tagged_int(obj) == 0:
                if (load_i32(obj, 12) & 64) != 0:
                    pcc_gc_cycle_mark_reachable(obj)
            node = load_ptr(node, 32)

    # Mapped stack frames of every mutator (they do not register while the
    # precise walk is active), then the registered frames. Without frame
    # roots, GC0 finds stack references through their counts and its frames
    # register nothing, so it does not walk.
    # Native handles replace scheduler roots and remain roots even when
    # optional compiled frame roots are disabled. Optional native frame
    # groups are omitted at binding, preserving the GC0 policy.
    pcc_gc_visit_native_root_frames()
    frame = global_load_ptr("pcc_gc_frame_head")
    while ptr_is_null(frame) == 0:
        frame_map = load_ptr(frame, 0)
        slots = load_ptr(frame, 8)
        if ptr_is_null(frame_map) == 0:
            _visit_mapped_root_slots(frame_map, slots)
        frame = load_ptr(frame, 16)

    continuation = global_load_ptr("pcc_gc_continuation_root_head")
    while ptr_is_null(continuation) == 0:
        frame_map = load_ptr(continuation, 0)
        slots = load_ptr(continuation, 8)
        if ptr_is_null(frame_map) == 0:
            _visit_mapped_root_slots(frame_map, slots)
        continuation = load_ptr(continuation, 16)

    _visit_scheduler_root_slots()


@c_abi_export("pcc_gc_cycle_recompute_reachability")
def _recompute_reachability() -> None:
    if load_i32(global_addr("pcc_gc_cycle_subset_active"), 0) != 0:
        _recompute_subset()
        return
    node = global_load_ptr("py_gc_head")
    while ptr_is_null(node) == 0:
        obj = load_ptr(node, 0)
        kept: i64 = load_i32(node, 16) & (_COLLECTOR_FINALIZED_ZERO | _COLLECTOR_HELD)
        held: i64 = 0
        if (kept & _COLLECTOR_HELD) != 0:
            held = 1
        store_i64(node, 8, load_i64(obj, 0) - held)
        store_i32(node, 16, kept)
        node = load_ptr(node, 32)

    node = global_load_ptr("py_gc_head")
    while ptr_is_null(node) == 0:
        pcc_gc_cycle_visit_subtract(load_ptr(node, 0))
        node = load_ptr(node, 32)

    node = global_load_ptr("py_gc_head")
    while ptr_is_null(node) == 0:
        obj = load_ptr(node, 0)
        # A last decref may park after reaching zero and before untrack.
        # Its fields still own their references until that thread resumes
        # disposal. Subtraction above counted those edges, so retain the
        # whole pending owner's graph instead of collecting its children.
        # Positive-count cycles still require an external or runtime root.
        if load_i64(node, 8) > 0 or (
            load_i64(obj, 0) == 0
            and (load_i32(node, 16) & _COLLECTOR_FINALIZED_ZERO) == 0
        ):
            pcc_gc_cycle_mark_reachable(obj)
        node = load_ptr(node, 32)
    _mark_runtime_roots()


@c_abi_export("pcc_gc_cycle_recheck_batch")
def _recheck_batch(unreachable, count: i64) -> None:
    """The verdict on the batch again, after callbacks or finalizers ran.

    Only references from the batch are subtracted. Any other object counts
    as an owner, even one that became garbage meanwhile: it is not freed
    with the batch and its own finalizer may still read what it refers to.
    """
    i: i64 = 0
    while i < count:
        node = load_ptr(unreachable, i * 8)
        if ptr_is_null(node) == 0 and ptr_is_null(load_ptr(node, 0)) == 0:
            held: i64 = 0
            if (load_i32(node, 16) & _COLLECTOR_HELD) != 0:
                held = 1
            store_i64(node, 8, load_i64(load_ptr(node, 0), 0) - held)
            store_i32(node, 16, load_i32(node, 16) & (
                _SUBSET_CANDIDATE | _COLLECTOR_FINALIZED_ZERO | _COLLECTOR_HELD
            ))
        i = i + 1
    i = 0
    while i < count:
        node = load_ptr(unreachable, i * 8)
        if ptr_is_null(node) == 0 and ptr_is_null(load_ptr(node, 0)) == 0:
            # A decrement that lands outside the batch changes only a scratch
            # count, which the next collection computes afresh.
            pcc_gc_cycle_visit_subtract(load_ptr(node, 0))
        i = i + 1
    i = 0
    while i < count:
        node = load_ptr(unreachable, i * 8)
        if ptr_is_null(node) == 0 and ptr_is_null(load_ptr(node, 0)) == 0:
            obj = load_ptr(node, 0)
            if load_i64(node, 8) > 0 or (
                load_i64(obj, 0) == 0
                and (load_i32(node, 16) & _COLLECTOR_FINALIZED_ZERO) == 0
            ):
                pcc_gc_cycle_mark_reachable(obj)
        i = i + 1
    _mark_runtime_roots()


# Callback-time identities are owned objects, not borrowed tracked-node
# pointers. An explicit untrack may recycle a node while the world is running.
_CALLBACK_RECORD_BYTES = 16
_CALLBACK_OBJECT = 0
_CALLBACK_STATE = 8
_CALLBACK_ZERO = 1
_CALLBACK_DROPPED = 2


@c_abi_export("pcc_gc_cycle_capture_callback_holds")
def _capture_callback_holds(unreachable, count: i64):
    if count <= 0:
        return null()
    if count > 576460752303423487:
        pcc_platform_abort()
        return null()
    records = malloc(count * _CALLBACK_RECORD_BYTES)
    if ptr_is_null(records) != 0:
        pcc_platform_abort()
        return null()
    i: i64 = 0
    while i < count:
        node = load_ptr(unreachable, i * 8)
        obj = null()
        if ptr_is_null(node) == 0:
            obj = load_ptr(node, 0)
        record = ptr_add(records, i * _CALLBACK_RECORD_BYTES)
        store_ptr(record, _CALLBACK_OBJECT, obj)
        store_i64(record, _CALLBACK_STATE, 0)
        i = i + 1
    return records


@c_abi_export("pcc_gc_cycle_maybe_finalize_unreachable")
def _maybe_finalize_unreachable(records, count: i64) -> i64:
    finalized: i64 = 0
    i: i64 = 0
    while i < count:
        record = ptr_add(records, i * _CALLBACK_RECORD_BYTES)
        obj = load_ptr(record, _CALLBACK_OBJECT)
        if ptr_is_null(obj) == 0 and is_tagged_int(obj) == 0:
            tag: i64 = load_i32(obj, 8)
            if pcc_capi_is_cext_type_tag(tag) != 0:
                # The actual batch hold keeps the object alive even if its
                # tracked node is removed by another finalizer or mutator.
                if pcc_capi_finalize_cext_object(obj) != 0:
                    finalized = 1
            elif (
                (
                    tag == abi_constant("object.type.instance")
                    or tag == abi_constant("object.type.gen")
                    or tag == abi_constant("object.type.file")
                    or tag >= abi_constant("object.type.user_class_start")
                )
                and pcc_capi_is_cext_type_tag(tag) == 0
            ):
                flags_before: i64 = load_i32(obj, 12)
                py_user_del_dispatch(obj)
                if load_i64(obj, 0) == 0:
                    # Record the zero on the held identity, not a node that
                    # may have been recycled while the callback ran.
                    store_i64(record, _CALLBACK_STATE, _CALLBACK_ZERO)
                    finalized = 1
                if (flags_before & 4) == 0 and (load_i32(obj, 12) & 4) != 0:
                    finalized = 1
        i = i + 1
    return finalized


@c_abi_export("pcc_gc_cycle_revalidate_callback_holds")
def _revalidate_callback_holds(records, unreachable, count: i64) -> None:
    # The world and table are held again. Never dereference a saved node:
    # lookup the owned object and require the current node/owner/hold to
    # agree first. Any changed tracking identity conservatively leaves this
    # cut, but its actual hold still belongs to the collector.
    i: i64 = 0
    while i < count:
        record = ptr_add(records, i * _CALLBACK_RECORD_BYTES)
        obj = load_ptr(record, _CALLBACK_OBJECT)
        if ptr_is_null(obj) != 0:
            store_ptr(unreachable, i * 8, null())
        else:
            node = py_gc_index_find(obj)
            if (
                ptr_is_null(node) == 0
                and ptr_eq(node, load_ptr(unreachable, i * 8)) != 0
                and ptr_eq(load_ptr(node, 0), obj) != 0
                and (load_i32(node, 16) & _COLLECTOR_HELD) != 0
            ):
                if load_i64(record, _CALLBACK_STATE) == _CALLBACK_ZERO:
                    store_i32(node, 16, load_i32(node, 16) | _COLLECTOR_FINALIZED_ZERO)
            else:
                store_ptr(unreachable, i * 8, null())
                store_i64(record, _CALLBACK_STATE, _CALLBACK_DROPPED)
        i = i + 1


@c_abi_export("pcc_gc_cycle_pending_finalizer_index")
def _pending_finalizer_index(unreachable, count: i64, start: i64) -> i64:
    i: i64 = start
    while i < count:
        node = load_ptr(unreachable, i * 8)
        if (ptr_is_null(node) == 0 and ptr_is_null(load_ptr(node, 0)) == 0
                and (load_i32(node, 16) & _SUBSET_REACHABLE) == 0):
            obj = load_ptr(node, 0)
            if py_user_del_pending(obj) != 0 or pcc_capi_cext_finalize_pending(obj) != 0:
                return i
        i = i + 1
    return count


@c_abi_export("pcc_gc_cycle_recheck_batch_mode")
def _recheck_batch_mode(unreachable, count: i64, value_mode: i64) -> None:
    pcc_gc_cycle_cext_edge_mode(value_mode)
    _recheck_batch(unreachable, count)
    pcc_gc_cycle_cext_edge_mode(0)


@c_abi_export("pcc_gc_cycle_settle_late_finalizers")
def _settle_late_finalizers(records, unreachable, count: i64, deferred_drops, collection_stw_start: i64, value_mode: i64) -> i64:
    # Earlier callbacks can install a finalizer on an already examined
    # object. Reconsider the current unreachable set, never a stale node.
    # Every retry returns all leases before calling user code and restores
    # them before the next graph verdict. In the quiescent case a successful
    # finalizer sets its own finalized bit and cannot run twice.
    index: i64 = _pending_finalizer_index(unreachable, count, 0)
    attempts: i64 = 0
    while index < count and attempts < count:
        record = ptr_add(records, index * _CALLBACK_RECORD_BYTES)
        _close_deferred_drops(deferred_drops)
        table_depth: i64 = pcc_gc_default_table_release_held()
        pcc_gc_record_collection_stw_pause(collection_stw_start, pcc_platform_monotonic_us())
        depth: i64 = pcc_thread_world_release_held()
        _maybe_finalize_unreachable(record, 1)
        pcc_thread_world_reacquire_held(depth)
        collection_stw_start = pcc_platform_monotonic_us()
        pcc_gc_default_table_reacquire_held(table_depth)
        _open_deferred_drops(deferred_drops)
        _revalidate_callback_holds(records, unreachable, count)
        _recheck_batch_mode(unreachable, count, value_mode)
        attempts = attempts + 1
        index = _pending_finalizer_index(unreachable, count, 0)

    # Hostile concurrent class changes can prevent a selected finalizer
    # from running in its unlocked window. Do not retry forever or clear
    # the graph underneath a still-pending finalizer. Conservatively keep
    # each remaining pending object's graph intact for a later collection.
    pcc_gc_cycle_cext_edge_mode(value_mode)
    while index < count:
        node = load_ptr(unreachable, index * 8)
        pcc_gc_cycle_mark_reachable(load_ptr(node, 0))
        if (load_i32(node, 16) & _SUBSET_REACHABLE) == 0:
            pcc_platform_abort()
        index = _pending_finalizer_index(unreachable, count, index + 1)
    pcc_gc_cycle_cext_edge_mode(0)
    return collection_stw_start


@c_abi_export("pcc_gc_cycle_ignore_value_edge")
def _ignore_value_edge(child, context) -> None:
    return


@c_abi_export("pcc_gc_cycle_rearm_raw_weak_candidates")
def _rearm_raw_weak_candidates(unreachable, count: i64) -> None:
    # A recheck erased the candidate bit. Only the current still-dead
    # identities of this original owned batch may lose weak targets.
    i: i64 = 0
    while i < count:
        node = load_ptr(unreachable, i * 8)
        if ptr_is_null(node) == 0 and ptr_is_null(load_ptr(node, 0)) == 0:
            flags: i64 = load_i32(node, 16) & ~_COLLECTOR_WEAK_CANDIDATE
            if (flags & _SUBSET_REACHABLE) == 0:
                flags = flags | _COLLECTOR_WEAK_CANDIDATE
            store_i32(node, 16, flags)
        i = i + 1


@c_abi_export("pcc_gc_cycle_settle_value_only_clear")
def _settle_value_only_clear(records, unreachable, count: i64, deferred_drops, collection_stw_start: i64) -> i64:
    # At most one attempt per still-current batch identity. Every callback
    # owns a real collection hold, never a borrowed saved node. Recheck the
    # current value graph at each restored boundary before considering the
    # next destructive callback.
    i: i64 = 0
    while i < count:
        node = load_ptr(unreachable, i * 8)
        if (ptr_is_null(node) == 0 and ptr_is_null(load_ptr(node, 0)) == 0
                and (load_i32(node, 16) & _SUBSET_REACHABLE) == 0
                and (load_i32(node, 16) & _COLLECTOR_HELD) != 0):
            obj = load_ptr(node, 0)
            if (load_i64(obj, 0) > 0 and pcc_capi_cext_clear_pending(obj) != 0
                    and pcc_capi_visit_cext_object_edges(obj, _ignore_value_edge, null()) == 2):
                record = ptr_add(records, i * _CALLBACK_RECORD_BYTES)
                if ptr_eq(obj, load_ptr(record, _CALLBACK_OBJECT)) == 0:
                    pcc_platform_abort()
                # Each actual raw callback is preceded by a fresh pending
                # check and silent late-ref clear. No global repeated scan
                # for rows without a value-only callback.
                if _pending_finalizer_index(unreachable, count, 0) < count:
                    return collection_stw_start
                _rearm_raw_weak_candidates(unreachable, count)
                py_weakref_clear_gc0_candidates_open()
                _close_deferred_drops(deferred_drops)
                table_depth: i64 = pcc_gc_default_table_release_held()
                pcc_gc_record_collection_stw_pause(collection_stw_start, pcc_platform_monotonic_us())
                depth: i64 = pcc_thread_world_release_held()
                pcc_capi_clear_cext_object(load_ptr(record, _CALLBACK_OBJECT))
                pcc_thread_world_reacquire_held(depth)
                collection_stw_start = pcc_platform_monotonic_us()
                pcc_gc_default_table_reacquire_held(table_depth)
                _open_deferred_drops(deferred_drops)
                _revalidate_callback_holds(records, unreachable, count)
                _recheck_batch_mode(unreachable, count, 1)
        i = i + 1
    return collection_stw_start


@c_abi_export("pcc_gc_cycle_pending_managed_buffer")
def _pending_managed_buffer(unreachable, count: i64, start: i64) -> i64:
    i: i64 = start
    while i < count:
        node = load_ptr(unreachable, i * 8)
        if (ptr_is_null(node) == 0 and ptr_is_null(load_ptr(node, 0)) == 0
                and (load_i32(node, 16) & _SUBSET_REACHABLE) == 0
                and (load_i32(node, 16) & _COLLECTOR_HELD) != 0):
            obj = load_ptr(node, 0)
            if (load_i32(obj, 8) == abi_constant("object.type.managed_buffer")
                    and ptr_is_null(load_ptr(obj, 24)) == 0):
                return i
        i = i + 1
    return count


@c_abi_export("pcc_gc_cycle_managed_buffer_views_admitted")
def _managed_buffer_views_admitted(unreachable, count: i64, base) -> i64:
    # A reachable or leased view must retain its base. Check first, without
    # touching ANY view; a failure keeps the entire resource graph intact.
    i: i64 = 0
    while i < count:
        node = load_ptr(unreachable, i * 8)
        if ptr_is_null(node) == 0 and ptr_is_null(load_ptr(node, 0)) == 0:
            view = load_ptr(node, 0)
            if (load_i32(view, 8) == abi_constant("object.type.memoryview")
                    and ptr_eq(load_ptr(view, 16), base) != 0):
                if (load_i32(node, 16) & _SUBSET_REACHABLE) != 0:
                    pcc_gc_cycle_mark_reachable(base)
                    return 0
                # Internal leases are dependencies, not roots. Return their
                # other managed resource first, then retry the inner view.
                if pcc_memoryview_gc_has_exports(view) != 0:
                    return 0
        i = i + 1
    return 1


@c_abi_export("pcc_gc_cycle_close_managed_buffer_views")
def _close_managed_buffer_views(unreachable, count: i64, base) -> None:
    # Every other live view contributes an outside count to the resource
    # and prevents its selection. The selected views may later resurrect:
    # close admission AND give back their counted base before user code.
    # The base itself has the actual collector hold, so these drops cannot
    # run its destructor while the world/table are owned.
    i: i64 = 0
    while i < count:
        node = load_ptr(unreachable, i * 8)
        if ptr_is_null(node) == 0 and ptr_is_null(load_ptr(node, 0)) == 0:
            view = load_ptr(node, 0)
            if (load_i32(view, 8) == abi_constant("object.type.memoryview")
                    and ptr_eq(load_ptr(view, 16), base) != 0):
                store_ptr(view, 32, null())
                store_ptr(view, 16, null())
                py_decref(base)
        i = i + 1


@c_abi_export("pcc_gc_cycle_settle_managed_buffers")
def _settle_managed_buffers(records, unreachable, count: i64, deferred_drops, collection_stw_start: i64) -> i64:
    # Resource clear, NOT a user finalizer. It runs after the full finalizer
    # and C-extension clear rechecks. Close selected views before detaching
    # the intact raw record (its original returned obj still owns a count).
    # Each released record is unique; after any callback a fresh verdict
    # protects resurrected owners and newly visible leases.
    _retain_external_buffer_views()
    index: i64 = _pending_managed_buffer(unreachable, count, 0)
    attempts: i64 = 0
    while index < count and attempts < count:
        node = load_ptr(unreachable, index * 8)
        base = load_ptr(node, 0)
        record = ptr_add(records, index * _CALLBACK_RECORD_BYTES)
        if ptr_eq(base, load_ptr(record, _CALLBACK_OBJECT)) == 0:
            pcc_platform_abort()
        if pcc_py_gc_minor_graph_lock_depth() != 0:
            pcc_gc_cycle_mark_reachable(base)
        elif _managed_buffer_views_admitted(unreachable, count, base) != 0:
            _rearm_raw_weak_candidates(unreachable, count)
            py_weakref_clear_gc0_candidates_open()
            _close_managed_buffer_views(unreachable, count, base)
            buffer = pcc_capi_managed_buffer_take(base)
            if ptr_is_null(buffer) != 0:
                pcc_platform_abort()
            _close_deferred_drops(deferred_drops)
            table_depth: i64 = pcc_gc_default_table_release_held()
            pcc_gc_record_collection_stw_pause(collection_stw_start, pcc_platform_monotonic_us())
            depth: i64 = pcc_thread_world_release_held()
            pcc_capi_managed_buffer_drop_record(buffer)
            pcc_thread_world_reacquire_held(depth)
            collection_stw_start = pcc_platform_monotonic_us()
            pcc_gc_default_table_reacquire_held(table_depth)
            _open_deferred_drops(deferred_drops)
            _revalidate_callback_holds(records, unreachable, count)
            _recheck_batch_mode(unreachable, count, 0)
            collection_stw_start = _settle_late_finalizers(records, unreachable, count, deferred_drops, collection_stw_start, 0)
            _retain_external_buffer_views()
            attempts = attempts + 1
            # A returned resource may have unlocked an earlier dependency.
            index = _pending_managed_buffer(unreachable, count, 0)
            continue
        index = _pending_managed_buffer(unreachable, count, index + 1)
    # No further progress in a pass, or the callback bound was reached.
    # Retain unresolved dependencies rather than clearing active storage.
    index = _pending_managed_buffer(unreachable, count, 0)
    while index < count:
        node = load_ptr(unreachable, index * 8)
        pcc_gc_cycle_mark_reachable(load_ptr(node, 0))
        if (load_i32(node, 16) & _SUBSET_REACHABLE) == 0:
            pcc_platform_abort()
        index = _pending_managed_buffer(unreachable, count, index + 1)
    _rearm_raw_weak_candidates(unreachable, count)
    return collection_stw_start


@c_abi_export("pcc_gc_cycle_append_dropped_holds")
def _append_dropped_holds(records, count: i64, survivors, survivor_count: i64) -> i64:
    # The disposal loop emitted surviving nodes in the validated batch.
    # Every dropped record had a null candidate entry, so append its
    # original actual hold exactly once for release after world resume.
    if ptr_is_null(records) == 0:
        i: i64 = 0
        while i < count:
            record = ptr_add(records, i * _CALLBACK_RECORD_BYTES)
            if load_i64(record, _CALLBACK_STATE) == _CALLBACK_DROPPED:
                store_ptr(survivors, survivor_count * 8, load_ptr(record, _CALLBACK_OBJECT))
                survivor_count = survivor_count + 1
            i = i + 1
        free(records)
    return survivor_count


@c_abi_export("pcc_gc_cycle_dealloc_unreachable")
def _dealloc_unreachable(obj) -> None:
    tag: i64 = load_i32(obj, 8)
    if tag == abi_constant("object.type.int"):
        py_dealloc_int(obj)
    elif tag == abi_constant("object.type.float"):
        py_dealloc_float(obj)
    elif tag == abi_constant("object.type.str"):
        py_dealloc_str(obj)
    elif tag == abi_constant("object.type.bytearray"):
        py_dealloc_bytearray(obj)
    elif tag == abi_constant("object.type.list"):
        py_dealloc_list(obj)
    elif tag == abi_constant("object.type.tuple"):
        py_dealloc_tuple(obj)
    elif tag == abi_constant("object.type.described_layout"):
        py_dealloc_described_layout(obj)
    elif tag == abi_constant("object.type.dict"):
        py_dealloc_dict(obj)
    elif tag == abi_constant("object.type.set"):
        py_dealloc_set(obj)
    elif tag == abi_constant("object.type.func"):
        py_dealloc_func(obj)
    elif tag == abi_constant("object.type.class"):
        py_class_dealloc(obj)
    elif (
        tag == abi_constant("object.type.instance")
        or tag == abi_constant("object.type.valuebox")
    ):
        py_instance_dealloc(obj)
    elif tag == abi_constant("object.type.exc"):
        py_dealloc_exc(obj)
    elif tag == abi_constant("object.type.iter"):
        py_dealloc_iter(obj)
    elif tag == abi_constant("object.type.gen"):
        py_dealloc_gen(obj)
    elif tag == abi_constant("object.type.coroutine"):
        py_dealloc_coroutine(obj)
    elif tag == abi_constant("object.type.continuation"):
        py_dealloc_continuation(obj)
    elif tag == abi_constant("object.type.task"):
        py_dealloc_task(obj)
    elif tag == abi_constant("object.type.virtual_thread"):
        py_dealloc_virtual_thread(obj)
    elif tag == abi_constant("object.type.vthread_channel"):
        py_dealloc_vthread_channel(obj)
    elif tag == abi_constant("object.type.memoryview"):
        py_dealloc_memoryview(obj)
    elif tag == abi_constant("object.type.managed_buffer"):
        if ptr_is_null(load_ptr(obj, 24)) == 0:
            pcc_platform_abort()
        py_dealloc_managed_buffer(obj)
    elif tag == abi_constant("object.type.file"):
        py_dealloc_file(obj)
    elif tag == abi_constant("object.type.weakref"):
        py_dealloc_weakref(obj)
    elif (
        tag == abi_constant("object.type.property")
        or tag == abi_constant("object.type.classmethod")
        or tag == abi_constant("object.type.staticmethod")
    ):
        py_descriptor_dealloc(obj)
    elif pcc_capi_dealloc_cext_object(obj, tag) != 0:
        return
    elif tag >= abi_constant("object.type.user_class_start"):
        py_instance_dealloc(obj)
    else:
        py_dealloc_generic(obj)


@c_abi_export("pcc_gc_cycle_mark_cext_survivor")
def _mark_cext_survivor(pending, capacity: i64, index: i64) -> None:
    # A private byte per survivor index, allocated only if the batch contains
    # a still-unreachable extension. It is not an additional object owner.
    marks = load_ptr(pending, 0)
    if index < 0 or index >= capacity:
        pcc_platform_abort()
        return
    if ptr_is_null(marks) != 0:
        marks = malloc(capacity)
        if ptr_is_null(marks) != 0:
            pcc_platform_abort()
            return
        memset(marks, 0, capacity)
        store_ptr(pending, 0, marks)
    store_i8(marks, index, 1)


@c_abi_export("pcc_gc_cycle_release_survivor")
def _release_survivor(obj, marks, index: i64) -> i64:
    if ptr_is_null(marks) == 0 and load_i8(marks, index) != 0:
        # A selected extension still owns the actual GC hold. Returning
        # that hold uses the ordinary refcount/deallocation protocol, so a
        # concurrent new owner prevents death. Status 1 records a terminal
        # deallocator completion, not resurrection or a remaining owner.
        if load_i32(obj, 8) == abi_constant("object.type.thread"):
            return pcc_thread_gc_release_hold(obj)
        return 1 if pcc_capi_cext_release_hold(obj) == 1 else 0
    py_decref(obj)
    return 0


# This TLS pointer is published only inside the collector's stopped,
# table-owned phases. It points into the current collector frame, never
# into the heap or another thread's storage.
define_thread_local_ptr_null("pcc_gc_deferred_drop_scope")
# 1 while such a scope is open. Its thread has stopped the others, so this is
# its own answer to whether pcc_gc_defer_last_drop would take an owner now,
# and the only thread asks here instead of finding its thread-local word.
define_global_i32("pcc_last_drops_deferred", 0)


@c_abi_export("pcc_gc_cycle_open_deferred_drops")
def _open_deferred_drops(pending) -> None:
    if ptr_is_null(pending) != 0 or pcc_thread_owns_stopped_world() == 0 or (
        ptr_is_null(global_load_ptr("pcc_gc_deferred_drop_scope")) == 0
    ):
        pcc_platform_abort()
        return
    global_store_ptr("pcc_gc_deferred_drop_scope", pending)
    store_i32(global_addr("pcc_last_drops_deferred"), 0, 1)


@c_abi_export("pcc_gc_cycle_close_deferred_drops")
def _close_deferred_drops(pending) -> None:
    if ptr_eq(global_load_ptr("pcc_gc_deferred_drop_scope"), pending) == 0:
        pcc_platform_abort()
        return
    global_store_ptr("pcc_gc_deferred_drop_scope", null())
    store_i32(global_addr("pcc_last_drops_deferred"), 0, 0)


@c_abi_export("pcc_gc_defer_last_drop")
def pcc_gc_defer_last_drop(o) -> i64:
    """Move the caller's actual last counted owner into the local queue.

    The stopped collector cannot run a last-drop finalizer or a weakref
    callback. The caller has consumed a reference, but instead of changing
    1 to 0 here, transfer that owner to a FIFO record. No other mutator runs
    while this scope is active. After resume the owner is a real external
    reference to the object, even if another collection begins first.
    """
    pending = global_load_ptr("pcc_gc_deferred_drop_scope")
    if ptr_is_null(pending) != 0:
        return 0
    if pcc_thread_owns_stopped_world() == 0 or load_i64(o, 0) != 1:
        pcc_platform_abort()
        return 0
    cell = malloc(16)
    if ptr_is_null(cell) != 0:
        pcc_platform_abort()
        return 0
    store_ptr(cell, 0, null())
    store_ptr(cell, 8, o)
    tail = load_ptr(pending, 8)
    if ptr_is_null(tail) != 0:
        store_ptr(pending, 0, cell)
    else:
        store_ptr(tail, 0, cell)
    store_ptr(pending, 8, cell)
    return 1


@c_abi_export("pcc_gc_cycle_drain_deferred_drops")
def _drain_deferred_drops(pending) -> None:
    cell = load_ptr(pending, 0)
    store_ptr(pending, 0, null())
    store_ptr(pending, 8, null())
    while ptr_is_null(cell) == 0:
        following = load_ptr(cell, 0)
        py_decref(load_ptr(cell, 8))
        free(cell)
        cell = following


@c_abi_export("py_gc_collect")
def py_gc_collect() -> i64:
    return _collect(null(), 0)


@c_abi_export("pcc_gc_cycle_collect_candidates")
def pcc_gc_cycle_collect_candidates(pairs, count: i64) -> i64:
    """Revalidate a private candidate snapshot without retaining its objects.

    This internal entry does not replace explicit gc.collect(). It is a
    reclamation boundary for a future concurrent discovery pass, not proof
    that GC0 discovery is already concurrent.
    """
    if ptr_is_null(pairs) != 0 or count <= 0 or count > 134217728:
        return 0
    return _collect(pairs, count)


@c_abi_export("pcc_gc_cycle_retain_exported_views")
def _retain_exported_views(unreachable, count: i64) -> i64:
    # Positive: at least one still-dead view. Negative: at least one
    # active C buffer was conservatively marked, so the cut changed.
    result: i64 = 0
    i: i64 = 0
    while i < count:
        node = load_ptr(unreachable, i * 8)
        if (ptr_is_null(node) == 0 and ptr_is_null(load_ptr(node, 0)) == 0
                and (load_i32(node, 16) & _SUBSET_REACHABLE) == 0):
            obj = load_ptr(node, 0)
            if load_i32(obj, 8) == abi_constant("object.type.memoryview"):
                if pcc_memoryview_gc_has_exports(obj) != 0:
                    pcc_gc_cycle_mark_reachable(obj)
                    result = -1
                elif result == 0:
                    result = 1
        i = i + 1
    return result


@c_abi_export("pcc_gc_cycle_retain_external_buffer_views")
def _retain_external_buffer_views() -> i64:
    # Publication and removal of the lease list use the graph lease; a
    # stopped world cannot race those operations. External records are
    # roots. Internal ones are traced through their authenticated owners.
    if pcc_thread_owns_stopped_world() == 0:
        pcc_platform_abort()
    changed: i64 = 0
    meta = global_load_ptr("pcc_capi_buffer_lease_head")
    while ptr_is_null(meta) == 0:
        if atomic_load_i64(meta, 40, "acquire") == 0:
            obj = load_ptr(meta, 24)
            if (ptr_is_null(obj) == 0 and is_tagged_int(obj) == 0
                    and load_i32(obj, 8) == abi_constant("object.type.memoryview")
                    and pcc_gc_cycle_is_unreachable(obj) != 0):
                pcc_gc_cycle_mark_reachable(obj)
                changed = 1
        meta = load_ptr(meta, 32)
    return changed


@c_abi_export("pcc_gc_cycle_filter_exported_views")
def _filter_exported_views(unreachable, count: i64) -> i64:
    # Do not clear weak links or acquire callback holds for graph members
    # needed by an active buffer. Compact before capturing any identities.
    if _retain_external_buffer_views() == 0:
        return count
    kept: i64 = 0
    i: i64 = 0
    while i < count:
        node = load_ptr(unreachable, i * 8)
        if (load_i32(node, 16) & _SUBSET_REACHABLE) == 0:
            store_ptr(unreachable, kept * 8, node)
            kept = kept + 1
        i = i + 1
    return kept


@c_abi_export("pcc_gc_cycle_prepare_memoryview_exports")
def _prepare_memoryview_exports(unreachable, count: i64) -> None:
    # After callbacks, never compact the array (records use its positions).
    admitted: i64 = _retain_exported_views(unreachable, count)
    if admitted == 0:
        return
    if admitted < 0:
        _rearm_raw_weak_candidates(unreachable, count)
    # All still-dead views give back their resize exclusions before ANY
    # owner can lose its payload. This does not unlink or debit a base edge.
    i: i64 = 0
    while i < count:
        node = load_ptr(unreachable, i * 8)
        if (ptr_is_null(node) == 0 and ptr_is_null(load_ptr(node, 0)) == 0
                and (load_i32(node, 16) & _SUBSET_REACHABLE) == 0):
            obj = load_ptr(node, 0)
            if load_i32(obj, 8) == abi_constant("object.type.memoryview"):
                pcc_memoryview_gc_prepare_clear(obj)
        i = i + 1


@c_abi_export("pcc_gc_cycle_collect_impl")
def _collect(pairs, candidate_count: i64) -> i64:
    collecting_slot = global_addr("py_gc_collecting")
    if atomic_load_i32(collecting_slot, 0, "acquire") != 0:
        return 0
    stw: i64 = pcc_stop_the_world()
    while stw != 0:
        pcc_thread_safepoint()
        stw = pcc_stop_the_world()
    if atomic_load_i32(collecting_slot, 0, "acquire") != 0:
        # This thread asked for the stop while another collection had the
        # world stopped, and got it where that one lets its finalizers run.
        # The table and its batch belong to that collection until it ends.
        pcc_resume_world()
        return 0
    # This is the start of the current stopped interval, not of the
    # inclusive collect call. Each all-depth callback window records its
    # preceding interval and replaces this token after reacquisition.
    collection_stw_start: i64 = pcc_platform_monotonic_us()
    pcc_gc_reclaim_retired_index_tables()
    pcc_gc_default_table_lock()
    atomic_store_i32(collecting_slot, 0, 1, "release")

    # Flag-only tracking keeps no nodes between collections: a full
    # collection first builds them from the live objects carrying the
    # tracked flag (a no-op returning 0 outside flag mode).
    materialized: i64 = 0
    materialization_owned: i64 = 0
    if ptr_is_null(pairs) != 0:
        if (atomic_load_i32(global_addr("pcc_gc_tracking_flag_mode"), 0, "acquire") != 0
                and atomic_load_i32(global_addr("pcc_gc_tracking_materialized"), 0, "acquire") == 0):
            materialization_owned = 1
        materialized = pcc_gc_tracked_materialize()
        if materialized < 0:
            materialization_owned = 0
    pcc_gc_tracked_count_flush()
    tracked: i64 = atomic_load_i32(global_addr("py_gc_tracked_count"), 0, "acquire")
    # An acquired view counts every node in this verdict, even when empty.
    if materialization_owned != 0 or materialized > tracked:
        tracked = materialized
    if ptr_is_null(pairs) == 0:
        tracked = _prepare_subset(pairs, candidate_count)
    if materialized < 0 or tracked <= 0:
        _finish_subset()
        atomic_store_i32(collecting_slot, 0, 0, "release")
        pcc_gc_tracked_dematerialize(materialization_owned)
        pcc_gc_default_table_unlock()
        pcc_gc_record_collection_stw_pause(collection_stw_start, pcc_platform_monotonic_us())
        pcc_resume_world()
        return 0

    unreachable = malloc(tracked * 8)
    if ptr_is_null(unreachable):
        _finish_subset()
        atomic_store_i32(collecting_slot, 0, 0, "release")
        pcc_gc_tracked_dematerialize(materialization_owned)
        pcc_gc_default_table_unlock()
        pcc_gc_record_collection_stw_pause(collection_stw_start, pcc_platform_monotonic_us())
        pcc_resume_world()
        return 0

    pcc_gc_cycle_cext_edge_mode(1)
    _recompute_reachability()

    count: i64 = 0
    if load_i32(global_addr("pcc_gc_cycle_subset_active"), 0) != 0:
        index: i64 = 0
        while index < tracked:
            node = _subset_node(index)
            if ptr_is_null(node) == 0 and (load_i32(node, 16) & _SUBSET_REACHABLE) == 0:
                if load_i64(load_ptr(node, 0), 0) > 0:
                    store_ptr(unreachable, count * 8, node)
                    count = count + 1
            index = index + 1
    else:
        node = global_load_ptr("py_gc_head")
        while ptr_is_null(node) == 0:
            if load_i32(node, 16) == 0:
                # rc==0 belongs to a py_decref parked before untrack.  Genuine
                # cycle garbage has a positive internal refcount.
                obj_n = load_ptr(node, 0)
                if load_i64(obj_n, 0) > 0:
                    store_ptr(unreachable, count * 8, node)
                    count = count + 1
            node = load_ptr(node, 32)
    # Keep the initial read-only C edge mode for this additional reachability.
    # Restore writable-only mode before acquiring callback holds.
    count = _filter_exported_views(unreachable, count)
    raw_seen: i64 = pcc_gc_cycle_cext_edge_mode(0)
    i: i64 = 0
    while i < count:
        node = load_ptr(unreachable, i * 8)
        if ptr_is_null(node) == 0 and ptr_is_null(load_ptr(node, 0)) == 0:
            store_i32(node, 16, load_i32(node, 16) | _COLLECTOR_WEAK_CANDIDATE)
        i = i + 1
    # Hold every member of the batch (CPython's unreachable worklist
    # reference): with the world resumed below, a mutator that reaches one
    # through a late weak ref and drops it again must not free it under the
    # collection. Reachability discounts the hold (_COLLECTOR_HELD).
    user_code: i64 = 0
    managed_buffers: i64 = 0
    i = 0
    while i < count:
        node = load_ptr(unreachable, i * 8)
        if ptr_is_null(node) == 0 and ptr_is_null(load_ptr(node, 0)) == 0:
            obj = load_ptr(node, 0)
            py_incref(obj)
            store_i32(node, 16, load_i32(node, 16) | _COLLECTOR_HELD)
            if load_i32(obj, 8) == abi_constant("object.type.managed_buffer"):
                managed_buffers = 1
            if user_code == 0 and (
                py_user_del_pending(obj) != 0
                or pcc_capi_cext_finalize_pending(obj) != 0
            ):
                user_code = 1
        i = i + 1
    # Clear the entire isolate's weak links before any weakref callback or
    # finalizer can observe another still-live link. Callbacks on weakrefs
    # which are themselves in this isolate are suppressed.
    deferred_drops = stack_alloc(16)
    store_ptr(deferred_drops, 0, null())
    store_ptr(deferred_drops, 8, null())
    _open_deferred_drops(deferred_drops)
    pending_cell = stack_alloc(16)
    store_ptr(pending_cell, 0, null())
    store_ptr(pending_cell, 8, null())
    # Visits only the batch members' own refs (target directory), not every
    # live weakref in the process on each collection.
    weak_callbacks: i64 = py_weakref_queue_gc0_batch(pending_cell, unreachable, count)
    finalized: i64 = 0
    callback_holds = null()
    if weak_callbacks > 0 or user_code != 0:
        # Callbacks and finalizers are user code: they run with the world
        # resumed and the table unlocked, as CPython's gc_collect_internal
        # calls them after _PyEval_StartTheWorld. One may wait for a lock a
        # parked mutator holds. py_gc_collecting keeps every other GC0
        # collection out until this one ends. A candidate collection may
        # borrow a recursively held table and world; release every level,
        # not just the collector's own, and restore both exact depths.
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
        # Mutators ran: any of them may have resurrected a member.
        finalized = 1
    if raw_seen != 0:
        if ptr_is_null(callback_holds) != 0:
            callback_holds = _capture_callback_holds(unreachable, count)
        if finalized != 0:
            # Ordinary weak callbacks/finalizers run before any clear.
            # Restore the complete read-only verdict and settle newly
            # pending finalizers, keeping the late weak window open.
            _recheck_batch_mode(unreachable, count, 1)
            collection_stw_start = _settle_late_finalizers(callback_holds, unreachable, count, deferred_drops, collection_stw_start, 1)
        collection_stw_start = _settle_value_only_clear(callback_holds, unreachable, count, deferred_drops, collection_stw_start)
        # The final verdict deliberately returns to writable slots only.
        # Any unresolved addressless edge contributes an external count,
        # retaining its target. Never force-free from discovery alone.
        finalized = 1
    if weak_callbacks != 0 or finalized != 0:
        _recheck_batch(unreachable, count)
        collection_stw_start = _settle_late_finalizers(callback_holds, unreachable, count, deferred_drops, collection_stw_start, 0)
        # The recheck erased the batch bit; rearm only the original disposal
        # set's still-unreachable members. Resurrected and newly allocated
        # targets do not belong to this cut.
        i = 0
        while i < count:
            node = load_ptr(unreachable, i * 8)
            if (
                ptr_is_null(node) == 0
                and ptr_is_null(load_ptr(node, 0)) == 0
                and (load_i32(node, 16) & _SUBSET_REACHABLE) == 0
            ):
                store_i32(node, 16, load_i32(node, 16) | _COLLECTOR_WEAK_CANDIDATE)
            i = i + 1
    if managed_buffers != 0:
        if ptr_is_null(callback_holds) != 0:
            callback_holds = _capture_callback_holds(unreachable, count)
        collection_stw_start = _settle_managed_buffers(callback_holds, unreachable, count, deferred_drops, collection_stw_start)
        finalized = 1
    # As in CPython 3.15, refs without callbacks kept their targets through
    # finalizers, and finalizers or callbacks may have created refs: clear
    # those to still-dead targets silently before any tp_clear-equivalent
    # work can expose a partially cleared peer. The early pass's late list
    # holds exactly these refs, so this visits no other weakref.
    _prepare_memoryview_exports(unreachable, count)
    py_weakref_clear_gc0_candidates()

    i: i64 = 0
    while i < count:
        node = load_ptr(unreachable, i * 8)
        if ptr_is_null(node) == 0 and ptr_is_null(load_ptr(node, 0)) == 0:
            # Revalidation is complete. Clear this collection-only distinction
            # even on resurrected survivors before callbacks can create new
            # terminal ownership; never carry it into a future collection.
            store_i32(node, 16, load_i32(node, 16)
                      & ~(_COLLECTOR_FINALIZED_ZERO | _COLLECTOR_WEAK_CANDIDATE
                          | _COLLECTOR_HELD))
        if (
            ptr_is_null(node) == 0
            and ptr_is_null(load_ptr(node, 0)) == 0
            and (load_i32(node, 16) & _SUBSET_REACHABLE) == 0
        ):
            obj = load_ptr(node, 0)
            py_weakref_invalidate(obj)
            pcc_gc_cycle_clear_referents(obj)
        i = i + 1

    # Classes and C-extension objects are not forcibly freed here. Classes
    # are read by live instances and subclasses, and extension deallocators
    # are user code. Every incoming edge to these objects was really debited;
    # they keep their actual counted hold until the world runs again.
    # A freed member's hold ends with its storage. Every other member (a
    # resurrected one, a class) keeps its hold until the world runs again:
    # releasing it there may finalize or free, which is user code.
    i: i64 = 0
    collected: i64 = 0
    survivors = malloc((count + 1) * 8)
    if ptr_is_null(survivors) != 0:
        pcc_platform_abort()
    cext_pending = stack_alloc(8)
    store_ptr(cext_pending, 0, null())
    survivor_count: i64 = 0
    while i < count:
        node = load_ptr(unreachable, i * 8)
        if (
            ptr_is_null(node) == 0
            and ptr_is_null(load_ptr(node, 0)) == 0
            and (load_i32(node, 16) & _SUBSET_REACHABLE) == 0
            and pcc_gc_cycle_direct_dispose_tag(load_i32(load_ptr(node, 0), 8)) != 0
        ):
            obj = load_ptr(node, 0)
            pcc_gc_default_unlink_tracked_node(node)
            py_gc_index_remove(obj)
            flags: i64 = load_i32(obj, 12) & ~PY_FLAG_GC_TRACKED
            tag: i64 = load_i32(obj, 8)
            if tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE or tag == PY_TYPE_DICT or tag == PY_TYPE_SET or tag == PY_TYPE_DESCRIBED_LAYOUT:
                # The exact verdict is final and these built-ins have had
                # their owning slots cleared. Publish terminal ownership as
                # the ordinary last decrement does. The free owner still
                # checks exact provenance, identity and free-watch state.
                flags = flags | PY_FLAG_GC_DEALLOCATING
            elif (
                finalized == 0 and weak_callbacks == 0
                and (tag == PY_TYPE_INSTANCE or (
                    tag >= PY_TYPE_USER_CLASS_START and tag < PY_TYPE_CEXT_TAG_BASE and tag != PY_TYPE_VALUEBOX
                ))
                and (flags == 0 or flags == atomic_load_i32(global_addr("pcc_gc_tracking_young_bit"), 0, "acquire"))
                and load_i32(global_addr("pcc_class_del_defined_count"), 0) == 0
            ):
                # The world stayed stopped for this whole batch. Only a
                # generation bit can remain and __del__ dispatch will
                # return without calling Python. py_instance_dealloc
                # still releases the class and checks the free guards.
                flags = flags | PY_FLAG_GC_DEALLOCATING
            store_i32(obj, 12, flags)
            store_i64(obj, 0, 0)
            # The verdict array has no further readers of its consumed
            # prefix. Compact just the detached node pointers there (collected
            # <= i), not object addresses or nodes that are still indexed.
            store_ptr(unreachable, collected * 8, node)
            pcc_gc_note_object_freeing(obj)
            _dealloc_unreachable(obj)
            collected = collected + 1
        elif ptr_is_null(node) == 0 and ptr_is_null(load_ptr(node, 0)) == 0:
            store_ptr(survivors, survivor_count * 8, load_ptr(node, 0))
            if (load_i32(node, 16) & _SUBSET_REACHABLE) == 0:
                extension_obj = load_ptr(node, 0)
                extension_tag: i64 = load_i32(extension_obj, 8)
                if extension_tag == abi_constant("object.type.thread") or (extension_tag >= PY_TYPE_CEXT_TAG_BASE and pcc_capi_is_cext_type_tag(extension_tag) != 0):
                    _mark_cext_survivor(cext_pending, count + 1, survivor_count)
            survivor_count = survivor_count + 1
        i = i + 1
    survivor_count = _append_dropped_holds(callback_holds, count, survivors, survivor_count)

    _finish_subset()
    atomic_store_i32(collecting_slot, 0, 0, "release")
    pcc_gc_tracked_dematerialize(materialization_owned)
    _close_deferred_drops(deferred_drops)
    pcc_gc_default_table_unlock()
    pcc_gc_record_collection_stw_pause(collection_stw_start, pcc_platform_monotonic_us())
    pcc_resume_world()
    # Private metadata only. Object destruction above and survivor release
    # below keep their original order. By now even the subset's cached node
    # identities are gone; a later collection cannot see this retired batch.
    # Poll between release batches so that a new stop need not wait for
    # the whole private drain (raw free need not poll).
    i = 0
    while i < collected:
        free(load_ptr(unreachable, i * 8))
        i = i + 1
        if (i & (_RETIRED_NODE_POLL_INTERVAL - 1)) == 0:
            pcc_thread_safepoint()
    free(unreachable)
    # Dropping a survivor's private hold may run a weakref callback or a
    # finalizer. A borrowed outer table/world still exists after the one
    # collector-level unlock/resume above. Release those levels only when
    # there are holds to return; the private arrays and actual RC owners no
    # longer depend on the collector's now-completed verdict.
    tail_table_depth: i64 = 0
    tail_world_depth: i64 = 0
    pending_drops: i64 = 0 if ptr_is_null(load_ptr(deferred_drops, 0)) != 0 else 1
    if survivor_count > 0 or pending_drops != 0:
        tail_table_depth = pcc_gc_default_table_release_held()
        tail_world_depth = pcc_thread_world_release_held()
    _drain_deferred_drops(deferred_drops)
    cext_marks = load_ptr(cext_pending, 0)
    i = 0
    while i < survivor_count:
        collected = collected + _release_survivor(load_ptr(survivors, i * 8), cext_marks, i)
        i = i + 1
    if ptr_is_null(cext_marks) == 0:
        free(cext_marks)
    free(survivors)
    if survivor_count > 0 or pending_drops != 0:
        pcc_thread_world_reacquire_held(tail_world_depth)
        pcc_gc_default_table_reacquire_held(tail_table_depth)
    return collected
