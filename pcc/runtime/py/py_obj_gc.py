"""pcc-Python runtime ported from the removed C file py_obj_gc.c.

This mirrors the C runtime's default CPython-style backend: immediate
refcounting plus a side-table cycle collector for tracked containers.

PyGcNode layout (40 bytes):
    offset  0  obj       PyObject*
    offset  8  gc_refs   i64
    offset 16  reachable i32
    offset 24  prev      PyGcNode*
    offset 32  next      PyGcNode*
"""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_ptr, c_int64, c_void
from pcc.runtime.py.py_abi_constants import (
    DICTENTRY_SIZE,
    PY_TYPE_WEAKREF,
    PYDICTOBJECT_CAPACITY_OFFSET,
    PYDICTOBJECT_ENTRIES_OFFSET,
    PYDICTOBJECT_INDICES_OFFSET,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_REFCOUNT_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PY_FLAG_GC_DEALLOCATING,
    PY_FLAG_GC_TRACKED,
    PY_FLAG_IMMORTAL,
    PY_TYPE_DICT,
    PY_TYPE_DESCRIBED_LAYOUT,
    PY_TYPE_NONE,
    PY_TYPE_USER,
    PY_TYPE_CEXT_TAG_BASE,
    PY_TYPE_LIST,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
)
from pcc.unsafe import (
    atomic_load_i32,
    atomic_load_i64,
    cstr,
    global_addr,
    global_load_ptr,
    int_to_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    store_i64,
    store_ptr,
)


py_decref = extern("py_decref", (c_ptr,), c_void)
py_weakref_is_owned = extern("py_weakref_is_owned", (c_ptr,), c_int64)
pcc_gc_load_ptr_extern = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_visit_object_slots = extern(
    "pcc_gc_visit_object_slots", (c_ptr, c_ptr, c_ptr), c_int64
)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_copy = extern("py_list_copy", (c_ptr,), c_ptr)
py_list_reverse = extern("py_list_reverse", (c_ptr,), c_void)
py_dict_entry_step = extern("py_dict_entry_step", (c_ptr, c_int64, c_int64, c_ptr, c_ptr), c_int64)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
pcc_gc_fix_backend = extern("pcc_gc_fix_backend", (), c_void)
pcc_stop_the_world = extern("pcc_stop_the_world", (), c_int64)
pcc_resume_world = extern("pcc_resume_world", (), c_void)
pcc_thread_owns_stopped_world = extern("pcc_thread_owns_stopped_world", (), c_int64)
pcc_thread_safepoint = extern("pcc_thread_safepoint", (), c_void)
pcc_gc_default_table_lock = extern("pcc_gc_default_table_lock", (), c_void)
pcc_gc_default_table_unlock = extern("pcc_gc_default_table_unlock", (), c_void)
pcc_gc_tracked_materialize = extern("pcc_gc_tracked_materialize", (), c_int64)
pcc_gc_tracked_dematerialize = extern("pcc_gc_tracked_dematerialize", (c_int64,), c_void)

pcc_allocator_object_cells_enumerate_slice = extern(
    "pcc_allocator_object_cells_enumerate_slice",
    (c_ptr, c_int64, c_int64, c_int64, c_ptr, c_int64), c_int64,
)
pcc_gc_managed_pointer_index_enumerate_slice = extern(
    "pcc_gc_managed_pointer_index_enumerate_slice",
    (c_ptr, c_int64, c_int64, c_int64, c_ptr, c_int64), c_int64,
)
malloc_usable_size = extern("malloc_usable_size", (c_ptr,), c_int64)
pcc_allocator_live_object_size_snapshot_stopped = extern(
    "pcc_allocator_live_object_size_snapshot_stopped", (c_ptr,), c_int64
)


def _dict_storage_snapshot_add(obj, out) -> int:
    if load_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_DICT:
        return 0
    flags: int = load_i32(obj, PYOBJECTHEADER_FLAGS_OFFSET)
    # Like gc.get_objects, do not read the fields of a terminal object whose
    # owner can already be clearing storage. The tracked bit is set only
    # after both tables and the capacity have been initialized.
    if (flags & PY_FLAG_GC_DEALLOCATING) != 0:
        return 0
    if (flags & PY_FLAG_IMMORTAL) == 0 and load_i64(obj, PYOBJECTHEADER_REFCOUNT_OFFSET) <= 0:
        return 0
    capacity: int = load_i64(obj, PYDICTOBJECT_CAPACITY_OFFSET)
    if capacity < 4 or capacity > 144115188075855872 or (capacity & (capacity - 1)) != 0:
        return -1
    indices = load_ptr(obj, PYDICTOBJECT_INDICES_OFFSET)
    entries = load_ptr(obj, PYDICTOBJECT_ENTRIES_OFFSET)
    # The current dictionary storage ABI owns two separate raw bases.
    # Reject an interior entries address before reading its allocator header
    # if a future layout changes that contract.
    if (ptr_is_null(indices) != 0 or ptr_is_null(entries) != 0
            or ptr_eq(indices, entries) != 0
            or ptr_eq(ptr_add(indices, capacity * 8), entries) != 0):
        return -1
    index_usable: int = malloc_usable_size(indices)
    entry_usable: int = malloc_usable_size(entries)
    if index_usable < capacity * 8 or entry_usable < capacity * DICTENTRY_SIZE:
        return -1
    lane: int = 0
    size: int = capacity
    while size > 4:
        size = size >> 1
        lane = lane + 1
    off: int = lane * 32
    store_i64(out, off, load_i64(out, off) + 1)
    store_i64(out, off + 8, load_i64(out, off + 8) + 2)
    store_i64(out, off + 16, load_i64(out, off + 16) + capacity * (8 + DICTENTRY_SIZE))
    store_i64(out, off + 24, load_i64(out, off + 24) + index_usable + entry_usable)
    return 0


def _dict_storage_snapshot_walk(out, batch, cursor, outside_slabs: int) -> int:
    # Keep the world stopped across every slice: releasing it would let
    # registrations rehash or backshift the cursors, losing exact counts.
    memset(cursor, 0, 32)
    done_offset: int = 24
    if outside_slabs != 0:
        done_offset = 16
    while load_i64(cursor, done_offset) == 0:
        count: int = 0
        if outside_slabs != 0:
            count = pcc_gc_managed_pointer_index_enumerate_slice(
                batch, 256, PY_FLAG_GC_TRACKED, PY_FLAG_GC_DEALLOCATING, cursor, 4096
            )
        else:
            count = pcc_allocator_object_cells_enumerate_slice(
                batch, 256, PY_FLAG_GC_TRACKED, PY_FLAG_GC_DEALLOCATING, cursor, 4096
            )
        if count < 0 or count > 256:
            return -1
        index: int = 0
        while index < count:
            if _dict_storage_snapshot_add(load_ptr(batch, index * 8), out) != 0:
                return -1
            index = index + 1
    return 0


@c_abi_export("pcc_gc_live_dict_storage_snapshot")
def pcc_gc_live_dict_storage_snapshot(output_address: int) -> int:
    """Cold diagnostic: count LIVE tracked dicts and their raw table bytes.

    The caller provides 56 zero-independent bins, 32 bytes each, for powers
    of two from 4 to 2**57. Each bin stores dict count, raw table block count,
    requested bytes and allocator user-usable bytes. No allocation, root
    retention, collection, materialization, or address publication in the
    walk. The caller discards the entire result on -1; this is not RSS.
    """
    if output_address == 0:
        return -1
    out = int_to_ptr(output_address)
    batch = stack_alloc(2048)
    cursor = stack_alloc(32)
    memset(out, 0, 1792)
    owns_world: int = 0
    if pcc_thread_owns_stopped_world() == 0:
        if pcc_stop_the_world() != 0:
            return -1
        owns_world = 1
    # These raw helpers report failure by status; no Python exception or
    # cleanup root frame belongs in this stopped-world diagnostic.
    result: int = _dict_storage_snapshot_walk(out, batch, cursor, 0)
    if result == 0:
        # The managed pointer index enumerates objects outside object slabs,
        # so the two allocator owners are disjoint under the same stop.
        result = _dict_storage_snapshot_walk(out, batch, cursor, 1)
    if owns_world != 0:
        pcc_resume_world()
    return result


@c_abi_export("pcc_gc_live_managed_size_snapshot")
def pcc_gc_live_managed_size_snapshot(output_address: int, output_bytes: int) -> int:
    """Cold LIVE object-family slab size histogram; not a heap/RSS total."""
    if output_address == 0 or (output_address & 7) != 0 or output_bytes != 1184:
        return -1
    out = int_to_ptr(output_address)
    owns_world: int = 0
    if pcc_thread_owns_stopped_world() == 0:
        if pcc_stop_the_world() != 0:
            return -1
        owns_world = 1
    result: int = pcc_allocator_live_object_size_snapshot_stopped(out)
    if owns_world != 0:
        pcc_resume_world()
    return result


pcc_allocator_live_object_requested_stopped = extern(
    "pcc_allocator_live_object_requested_stopped", (c_ptr,), c_int64
)
# Header observations only, NOT a reachability test. Built-in tags 0..35
# retain their exact rows; 36 is user-shaped and 37 is unknown/external.
# Per row: count, requested, tracked, deallocating, nonimmortal_nonpositive,
# both_deallocating_and_nonpositive, immortal_unflagged, positive_unflagged.
_LIVE48_TYPES = 38
_LIVE48_ROW = 64
_LIVE48_BYTES = 2432
_LIVE48_MAX = 9223372036854775807


def _live48_header_add(obj, out) -> int:
    requested: int = pcc_allocator_live_object_requested_stopped(obj)
    if requested < 0:
        return -1
    if requested < 33 or requested > 48:
        return 0
    tag: int = load_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    row: int = 37
    if tag >= PY_TYPE_NONE and tag <= PY_TYPE_DESCRIBED_LAYOUT:
        row = tag
    elif tag >= PY_TYPE_USER and tag < PY_TYPE_CEXT_TAG_BASE:
        row = 36
    off: int = row * _LIVE48_ROW
    count: int = load_i64(out, off)
    total: int = load_i64(out, off + 8)
    if count < 0 or count == _LIVE48_MAX or total < 0 or total > _LIVE48_MAX - requested:
        return -1
    # Do not interpret arbitrary unknown/external payloads as PyObject flags.
    if row != 37:
        flags: int = load_i32(obj, PYOBJECTHEADER_FLAGS_OFFSET)
        rc: int = atomic_load_i64(obj, PYOBJECTHEADER_REFCOUNT_OFFSET, "acquire")
        immortal: int = int((flags & PY_FLAG_IMMORTAL) != 0)
        deallocating: int = int((flags & PY_FLAG_GC_DEALLOCATING) != 0)
        nonpositive: int = int(immortal == 0 and rc <= 0)
        tracked: int = int((flags & PY_FLAG_GC_TRACKED) != 0)
        both: int = deallocating * nonpositive
        immortal_unflagged: int = immortal * (1 - deallocating)
        positive_unflagged: int = (1 - immortal) * (1 - nonpositive) * (1 - deallocating)
        # Bins start at zero; no category increments by more than one.
        # Check previous values against the old population before updating.
        field: int = 16
        while field < _LIVE48_ROW:
            previous: int = load_i64(out, off + field)
            if previous < 0 or previous > count:
                return -1
            field = field + 8
        store_i64(out, off + 16, load_i64(out, off + 16) + tracked)
        store_i64(out, off + 24, load_i64(out, off + 24) + deallocating)
        store_i64(out, off + 32, load_i64(out, off + 32) + nonpositive)
        store_i64(out, off + 40, load_i64(out, off + 40) + both)
        store_i64(out, off + 48, load_i64(out, off + 48) + immortal_unflagged)
        store_i64(out, off + 56, load_i64(out, off + 56) + positive_unflagged)
    store_i64(out, off, count + 1)
    store_i64(out, off + 8, total + requested)
    return 0


def _live48_header_walk(out, batch, cursor) -> int:
    memset(cursor, 0, 32)
    while load_i64(cursor, 24) == 0:
        count: int = pcc_allocator_object_cells_enumerate_slice(
            batch, 256, 0, 0, cursor, 4096
        )
        if count < 0 or count > 256:
            return -1
        index: int = 0
        while index < count:
            if _live48_header_add(load_ptr(batch, index * 8), out) != 0:
                return -1
            index = index + 1
    return 0


@c_abi_export("pcc_gc_live_48_header_snapshot")
def pcc_gc_live_48_header_snapshot(output_address: int, output_bytes: int) -> int:
    """Stopped-world physical LIVE 33..48-byte requested cells only.

    No heap allocation, tracing/collection, retirement or address output.
    The caller discards every row on any nonzero status. This is not a
    reachability ledger; a positive refcount can be an orphaned retain.
    """
    if output_address == 0 or (output_address & 7) != 0 or output_bytes != _LIVE48_BYTES:
        return -1
    out = int_to_ptr(output_address)
    batch = stack_alloc(2048)
    cursor = stack_alloc(32)
    memset(out, 0, _LIVE48_BYTES)
    owns_world: int = 0
    if pcc_thread_owns_stopped_world() == 0:
        if pcc_stop_the_world() != 0:
            return -1
        owns_world = 1
    result: int = _live48_header_walk(out, batch, cursor)
    if owns_world != 0:
        pcc_resume_world()
    return result


def _tracked_snapshot_enter() -> int:
    # The result list would fix the backend on its first managed allocation.
    # Do that before retaining a cursor: entering GC0 flag mode discards any
    # pre-freeze tracking nodes (e.g. registered static images).
    pcc_gc_fix_backend()
    owns_world: int = 0
    if pcc_thread_owns_stopped_world() == 0:
        stopped: int = pcc_stop_the_world()
        while stopped != 0:
            pcc_thread_safepoint()
            stopped = pcc_stop_the_world()
        owns_world = 1
    pcc_gc_default_table_lock()
    # Flag-only tracking builds the tracked list for this cold snapshot.
    acquired: int = 0
    if (atomic_load_i32(global_addr("pcc_gc_tracking_flag_mode"), 0, "acquire") != 0
            and atomic_load_i32(global_addr("pcc_gc_tracking_materialized"), 0, "acquire") == 0):
        acquired = 1
    materialized: int = pcc_gc_tracked_materialize()
    if materialized < 0:
        pcc_gc_default_table_unlock()
        if owns_world != 0:
            pcc_resume_world()
        # PY_EXC_MEMORYERROR, from the public py_runtime.h exception ABI.
        py_raise_owned(py_exc_new(19, cstr("gc snapshot: out of memory")))
        return -1
    # Bit 0 owns STW, bit 1 owns the materialized view. Nesting can borrow
    # either independently; in particular a nested snapshot owns neither.
    return owns_world | (acquired << 1)


def _tracked_snapshot_leave(ownership: int) -> None:
    pcc_gc_tracked_dematerialize(ownership >> 1)
    pcc_gc_default_table_unlock()
    if (ownership & 1) != 0:
        pcc_resume_world()


def _is_payload_weakref(o) -> int:
    """Whether ``o`` is the weak reference that a ReferenceType subclass
    instance or a proxy keeps: a part of that object, not one of its own."""
    if (is_tagged_int(o) != 0
            or load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_WEAKREF):
        return 0
    return py_weakref_is_owned(o)


def _append_referent(out, child) -> None:
    if ptr_is_null(child) or _is_payload_weakref(child) != 0:
        return
    py_list_append(out, child)


def _py_obj_gc_visit_append_slot(slot, role: int, ctx) -> None:
    if role != 3:
        child = pcc_gc_load_ptr_extern(null(), slot)
        _append_referent(ctx, child)


def _append_referents_to(o, out) -> None:
    pcc_gc_visit_object_slots(o, _py_obj_gc_visit_append_slot, out)


pcc_gc_tracked_count_flush = extern("pcc_gc_tracked_count_flush", (), c_void)


def _append_dict_referents(o, out) -> None:
    """The values, and for a dict with a key that is no str each key after its
    value: CPython's collector does not visit str keys."""
    pair = stack_alloc(16)
    general: int = 0
    step: int = 0
    while step < 2:
        position: int = 0
        while position >= 0:
            store_ptr(pair, 0, null())
            store_ptr(pair, 8, null())
            position = py_dict_entry_step(o, position, 1, pair, ptr_add(pair, 8))
            if position >= 0:
                key = load_ptr(pair, 0)
                value = load_ptr(pair, 8)
                if step == 0:
                    if is_tagged_int(key) != 0 or load_i32(key, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
                        general = 1
                else:
                    py_list_append(out, value)
                    if general != 0:
                        py_list_append(out, key)
                py_decref(key)
                py_decref(value)
                position = position + 1
        step = step + 1


@c_abi_export("py_gc_get_referents")
def py_gc_get_referents(o):
    # A list's referents are its items from the last on. Another thread may
    # change a shared list, so they come from one transaction on it
    # (py_list_copy) rather than from visiting its slots unlocked.
    tag: int = 0 if ptr_is_null(o) or is_tagged_int(o) != 0 else load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_LIST:
        items = py_list_copy(o)
        if ptr_is_null(items) == 0:
            py_list_reverse(items)
        return items
    out = py_list_new(0)
    if ptr_is_null(out) != 0:
        return null()
    if tag == PY_TYPE_DICT:
        _append_dict_referents(o, out)
        if py_err_occurred() != 0:
            py_decref(out)
            return null()
        return out
    _append_referents_to(o, out)
    if py_err_occurred() != 0:
        py_decref(out)
        return null()
    if tag == PY_TYPE_TUPLE:
        py_list_reverse(out)
    return out


def _list_has_identical_item(lst, target) -> int:
    length: int = load_i64(lst, 16)
    items = load_ptr(lst, 32)
    i: int = 0
    while i < length:
        if ptr_eq(load_ptr(items, i * 8), target) != 0:
            return 1
        i = i + 1
    return 0


@c_abi_export("py_gc_get_objects")
def py_gc_get_objects():
    ownership = _tracked_snapshot_enter()
    if ownership < 0:
        return null()
    try:
        pcc_gc_tracked_count_flush()
        tracked = atomic_load_i32(global_addr("py_gc_tracked_count"), 0, "acquire")
        n = global_load_ptr("py_gc_head")
        out = py_list_new(tracked)
        if ptr_is_null(out) != 0:
            return null()
        while ptr_is_null(n) == 0:
            obj = load_ptr(n, 0)
            if ptr_is_null(obj) == 0:
                # A stopped releasing thread may have already dropped the
                # last owner or started clearing fields. Match collector
                # traversal: never resurrect or inspect that partial object.
                # Active finalizers carry a temporary positive owner and
                # clear DEALLOCATING; FINALIZED alone does not exclude them.
                flags: int = load_i32(obj, PYOBJECTHEADER_FLAGS_OFFSET)
                if (flags & PY_FLAG_GC_DEALLOCATING) == 0 and (
                    (flags & PY_FLAG_IMMORTAL) != 0
                    or load_i64(obj, PYOBJECTHEADER_REFCOUNT_OFFSET) > 0
                ) and _is_payload_weakref(obj) == 0:
                    py_list_append(out, obj)
                    if py_err_occurred() != 0:
                        py_decref(out)
                        return null()
            n = load_ptr(n, 32)
        return out
    finally:
        _tracked_snapshot_leave(ownership)


@c_abi_export("py_gc_get_referrers")
def py_gc_get_referrers(target):
    # The snapshot owns its objects before callbacks run. A C tp_traverse
    # callback may re-enter GC and untrack a node, so do not carry a naked
    # tracked-list cursor through that callback.
    objects = py_gc_get_objects()
    if ptr_is_null(objects) != 0:
        return null()
    out = null()
    complete: int = 0
    try:
        out = py_list_new(0)
        if ptr_is_null(out) != 0:
            return null()
        count: int = py_list_len(objects)
        i: int = 0
        while i < count:
            obj = py_list_get(objects, i)
            if ptr_is_null(obj) != 0:
                return null()
            refs = null()
            try:
                refs = py_gc_get_referents(obj)
                if ptr_is_null(refs) != 0:
                    return null()
                if _list_has_identical_item(refs, target) != 0:
                    py_list_append(out, obj)
                    if py_err_occurred() != 0:
                        return null()
            finally:
                py_decref(refs)
                py_decref(obj)
            i = i + 1
        complete = 1
        return out
    finally:
        py_decref(objects)
        if complete == 0:
            py_decref(out)
