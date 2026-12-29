"""Raw backend-0 cycle-collector actions over the shared slot contract."""

from pcc import i64
from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_load_i32,
    define_thread_local_i32,
    free,
    function_addr,
    global_addr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    memmove,
    null,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    store_i32,
    store_i64,
    store_ptr,
)


__pcc_freestanding__ = True


pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_visit_object_slots = extern(
    "pcc_gc_visit_object_slots", (c_ptr, c_ptr, c_ptr), c_int64
)
py_gc_index_find = extern("py_gc_index_find", (c_ptr,), c_ptr)

pcc_gc_visit_object_readonly_edges = extern(
    "pcc_gc_visit_object_readonly_edges", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64
)
define_thread_local_i32("pcc_gc0_cext_edge_mode", 0)
define_thread_local_i32("pcc_gc0_cext_edge_seen", 0)


@c_abi_export("pcc_gc_backend0_cext_edge_mode")
def pcc_gc_backend0_cext_edge_mode(enabled: i64) -> i64:
    # Exact collector's read-only pass only. Disable before user code.
    seen: i64 = load_i32(global_addr("pcc_gc0_cext_edge_seen"), 0)
    if enabled != 0 and atomic_load_i32(global_addr("pcc_capi_cext_type_count"), 0, "acquire") <= 0:
        enabled = 0
    store_i32(global_addr("pcc_gc0_cext_edge_mode"), 0, enabled)
    store_i32(global_addr("pcc_gc0_cext_edge_seen"), 0, 0)
    return seen


@c_abi_export("pcc_gc_backend0_readonly_edges")
def _readonly_edges(o: c_ptr, slot_visitor: c_ptr, value_visitor: c_ptr, context: c_ptr) -> None:
    if load_i32(global_addr("pcc_gc0_cext_edge_mode"), 0) != 0:
        handled: i64 = pcc_gc_visit_object_readonly_edges(o, slot_visitor, value_visitor, context)
        if handled == 2:
            store_i32(global_addr("pcc_gc0_cext_edge_seen"), 0, 1)
    else:
        pcc_gc_visit_object_slots(o, slot_visitor, context)




# Reachability bit 0 is the existing mark; bit 2 identifies this collector's
# validated subset. Ordinary full collections leave bit 2 clear everywhere.
_GC0_REACHABLE = 1
_GC0_CANDIDATE = 4
# A node of a full collection in bounded stops
# (freestanding_gc_backend0_incremental.py) is in no stopped-world view.
_GC0_FULL_VIEW = 64

pcc_gc_backend0_full_mark = extern("pcc_gc_backend0_full_mark", (c_ptr,), c_void)


@c_abi_export("pcc_gc_backend0_node_in_collection")
def _in_collection(node) -> i64:
    if ptr_is_null(node) != 0:
        return 0
    bits: i64 = load_i32(node, 16)
    if (bits & _GC0_FULL_VIEW) != 0:
        return 0
    if load_i32(global_addr("pcc_gc_backend0_subset_active"), 0) == 0:
        return 1
    return 1 if (bits & _GC0_CANDIDATE) != 0 else 0


@c_abi_export("pcc_gc_backend0_is_unreachable")
def pcc_gc_backend0_is_unreachable(o) -> i64:
    if ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return 0
    node = py_gc_index_find(o)
    if _in_collection(node) == 0:
        return 0
    if (load_i32(node, 16) & _GC0_REACHABLE) == 0:
        return 1
    return 0


@c_abi_export("pcc_gc_backend0_subtract_value")
def _subtract_value(child, context) -> None:
    if ptr_is_null(child) != 0 or is_tagged_int(child) != 0:
        return
    node = py_gc_index_find(child)
    if _in_collection(node) != 0:
        store_i64(node, 8, load_i64(node, 8) - 1)


@c_abi_export("pcc_gc_backend0_subtract_slot")
def pcc_gc_backend0_subtract_slot(slot, role: i64, context) -> None:
    if role == 3:  # borrowed update-only metadata is not a graph edge
        return
    _subtract_value(pcc_gc_load_ptr(null(), slot), context)


@c_abi_export("pcc_gc_backend0_visit_subtract")
def pcc_gc_backend0_visit_subtract(o) -> None:
    if ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return
    _readonly_edges(o, function_addr("pcc_gc_backend0_subtract_slot"), function_addr("pcc_gc_backend0_subtract_value"), null())


# Mark worklist in pcc_gc_backend0_mark_reachable's frame: marked objects
# whose slots are still to scan. It starts in the frame and moves to the heap
# once it fills.
_MARK_ITEMS = 0
_MARK_COUNT = 8
_MARK_CAPACITY = 16
_MARK_INLINE = 24
_MARK_HEADER_BYTES = 32
_MARK_INLINE_CAPACITY = 64


@c_abi_export("pcc_gc_backend0_mark_reachable")
def pcc_gc_backend0_mark_reachable(o) -> None:
    if ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return
    if atomic_load_i32(global_addr("pcc_gc_full_marking"), 0, "acquire") != 0:
        # The mark pass of a full collection in bounded stops scans the
        # runtime's roots through this entry.
        pcc_gc_backend0_full_mark(o)
        return
    node = py_gc_index_find(o)
    if _in_collection(node) == 0 or (load_i32(node, 16) & _GC0_REACHABLE) != 0:
        return
    store_i32(node, 16, load_i32(node, 16) | _GC0_REACHABLE)
    # Iterative, as CPython's collector: one recursion per reference level
    # overflowed the C stack on a 50,000-deep linked list.
    worklist = stack_alloc(_MARK_HEADER_BYTES)
    inline = stack_alloc(_MARK_INLINE_CAPACITY * 8)
    store_ptr(worklist, _MARK_ITEMS, inline)
    store_i64(worklist, _MARK_COUNT, 0)
    store_i64(worklist, _MARK_CAPACITY, _MARK_INLINE_CAPACITY)
    store_ptr(worklist, _MARK_INLINE, inline)
    _readonly_edges(o, function_addr("pcc_gc_backend0_mark_slot"), function_addr("pcc_gc_backend0_mark_value"), worklist)
    count: i64 = load_i64(worklist, _MARK_COUNT)
    while count > 0:
        count = count - 1
        store_i64(worklist, _MARK_COUNT, count)
        item = load_ptr(load_ptr(worklist, _MARK_ITEMS), count * 8)
        _readonly_edges(item, function_addr("pcc_gc_backend0_mark_slot"), function_addr("pcc_gc_backend0_mark_value"), worklist)
        count = load_i64(worklist, _MARK_COUNT)
    items = load_ptr(worklist, _MARK_ITEMS)
    if ptr_eq(items, inline) == 0:
        free(items)


@c_abi_export("pcc_gc_backend0_mark_slot")
def pcc_gc_backend0_mark_slot(slot, role: i64, context) -> None:
    if role == 3:
        return
    _mark_value(pcc_gc_load_ptr(null(), slot), context)


@c_abi_export("pcc_gc_backend0_mark_value")
def _mark_value(child, context) -> None:
    if ptr_is_null(context) != 0:
        pcc_gc_backend0_mark_reachable(child)
        return
    if ptr_is_null(child) != 0 or is_tagged_int(child) != 0:
        return
    node = py_gc_index_find(child)
    if _in_collection(node) == 0 or (load_i32(node, 16) & _GC0_REACHABLE) != 0:
        return
    store_i32(node, 16, load_i32(node, 16) | _GC0_REACHABLE)
    count: i64 = load_i64(context, _MARK_COUNT)
    capacity: i64 = load_i64(context, _MARK_CAPACITY)
    if count == capacity:
        grown = malloc(capacity * 16)
        if ptr_is_null(grown) != 0:
            # No room to defer it: scan it now, as the recursive walk did.
            _readonly_edges(child, function_addr("pcc_gc_backend0_mark_slot"), function_addr("pcc_gc_backend0_mark_value"), context)
            return
        items = load_ptr(context, _MARK_ITEMS)
        memmove(grown, items, capacity * 8)
        if ptr_eq(items, load_ptr(context, _MARK_INLINE)) == 0:
            free(items)
        store_ptr(context, _MARK_ITEMS, grown)
        store_i64(context, _MARK_CAPACITY, capacity * 2)
    store_ptr(load_ptr(context, _MARK_ITEMS), count * 8, child)
    store_i64(context, _MARK_COUNT, count + 1)
