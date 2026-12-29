"""The permanent generation: what ``gc.freeze()`` keeps out of collections.

A program that has loaded what it needs for good calls ``gc.freeze()``, and
later collections leave all of that alone. An object of this generation has
the permanent flag in place of the tracked one and is not young. So:

- no collection gives it a node, and what it refers to counts as used from
  outside, because nothing takes its references away;
- it still dies with its last reference. The tracked population does not count
  it, so there is nothing to undo then;
- ``gc.is_tracked`` still says yes, and ``gc.unfreeze()`` makes it an old
  tracked object again.

A task object is only recognised while it is tracked, and a C extension may
untrack its own objects at any time: both stay tracked, so a collection looks
at them as before. The flags change in the stopped world while no collection
has nodes. pcc/proof/permanent_generation.py.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    abi_constant,
    atomic_load_i32,
    atomic_rmw_i32,
    atomic_store_i64,
    global_addr,
    load_i32,
    load_i64,
    load_ptr,
    stack_alloc,
    store_i32,
    store_i64,
)

__pcc_freestanding__ = True

pcc_gc_fix_backend = extern("pcc_gc_fix_backend", (), c_void)
pcc_thread_owns_stopped_world = extern("pcc_thread_owns_stopped_world", (), c_int64)
pcc_stop_the_world = extern("pcc_stop_the_world", (), c_int64)
pcc_resume_world = extern("pcc_resume_world", (), c_int64)
pcc_thread_safepoint = extern("pcc_thread_safepoint", (), c_void)
pcc_gc_default_table_lock = extern("pcc_gc_default_table_lock", (), c_void)
pcc_gc_default_table_unlock = extern("pcc_gc_default_table_unlock", (), c_void)
pcc_gc_backend0_full_abort = extern("pcc_gc_backend0_full_abort", (), c_void)
pcc_gc_tracked_count_flush = extern("pcc_gc_tracked_count_flush", (), c_void)
pcc_capi_is_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,), c_int64)
pcc_allocator_object_cells_enumerate_slice = extern(
    "pcc_allocator_object_cells_enumerate_slice",
    (c_ptr, c_int64, c_int64, c_int64, c_ptr, c_int64), c_int64
)
pcc_gc_managed_pointer_index_enumerate_slice = extern(
    "pcc_gc_managed_pointer_index_enumerate_slice",
    (c_ptr, c_int64, c_int64, c_int64, c_ptr, c_int64), c_int64
)

_TRACKED: i64 = 2
_PERMANENT: i64 = 4096
_DEALLOCATING: i64 = 524288
_BATCH: i64 = 256
_BATCH_BYTES: i64 = 2048
_BUDGET: i64 = 65536


@c_abi_export("pcc_gc_permanent_enter")
def _enter() -> i64:
    """Stop the world, if this thread has not stopped it, and take the table."""
    owned: i64 = 0
    if pcc_thread_owns_stopped_world() == 0:
        while pcc_stop_the_world() != 0:
            pcc_thread_safepoint()
        owned = 1
    pcc_gc_default_table_lock()
    return owned


@c_abi_export("pcc_gc_permanent_leave")
def _leave(owned: i64) -> None:
    pcc_gc_default_table_unlock()
    if owned != 0:
        pcc_resume_world()


@c_abi_export("pcc_gc_permanent_each")
def _each(held: i64, kept_out: i64, taken: i64, given: i64) -> i64:
    """Let every object that has the flags ``held`` and none of ``kept_out``
    lose ``taken`` and then get ``given``; return how many there are."""
    batch = stack_alloc(_BATCH_BYTES)
    cursor = stack_alloc(32)
    count: i64 = 0
    source: i64 = 0
    while source < 2:
        # Objects in cells, then the ones outside. The last word of each
        # cursor says that the walk is over.
        store_i64(cursor, 0, 0)
        store_i64(cursor, 8, 0)
        store_i64(cursor, 16, 0)
        store_i64(cursor, 24, 0)
        over: i64 = 24 if source == 0 else 16
        while load_i64(cursor, over) == 0:
            found: i64 = 0
            if source == 0:
                found = pcc_allocator_object_cells_enumerate_slice(
                    batch, _BATCH, held, kept_out, cursor, _BUDGET
                )
            else:
                found = pcc_gc_managed_pointer_index_enumerate_slice(
                    batch, _BATCH, held, kept_out, cursor, _BUDGET
                )
            index: i64 = 0
            while index < found:
                obj = load_ptr(batch, index * 8)
                index = index + 1
                tag: i64 = load_i32(obj, 8)
                if (tag == abi_constant("object.type.continuation")
                        or tag == abi_constant("object.type.virtual_thread")
                        or tag == abi_constant("object.type.vthread_channel")
                        or pcc_capi_is_cext_type_tag(tag) != 0):
                    continue
                store_i32(obj, 12, (load_i32(obj, 12) & ~taken) | given)
                count = count + 1
        source = source + 1
    return count


@c_abi_export("pcc_gc_permanent_change")
def _change(freeze: i64) -> None:
    pcc_gc_fix_backend()
    if atomic_load_i32(global_addr("pcc_gc_tracking_flag_mode"), 0, "acquire") == 0:
        return
    owned: i64 = _enter()
    if atomic_load_i32(global_addr("pcc_gc_tracking_materialized"), 0, "acquire") == 0:
        # A finalizer or a callback of a collection finds its nodes here: the
        # generations stay then as they are.
        if atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") != 0:
            pcc_gc_backend0_full_abort()
        pcc_gc_tracked_count_flush()
        moved: i64 = 0
        if freeze != 0:
            young: i64 = atomic_load_i32(global_addr("pcc_gc_tracking_young_bit"), 0, "acquire")
            moved = -_each(_TRACKED, _DEALLOCATING, _TRACKED | young, _PERMANENT)
        else:
            # What was tracked again meanwhile is counted already.
            _each(_PERMANENT | _TRACKED, _DEALLOCATING, _PERMANENT, 0)
            moved = _each(_PERMANENT, _DEALLOCATING, _PERMANENT, _TRACKED)
        tracked: i64 = atomic_rmw_i32("add", global_addr("py_gc_tracked_count"), 0, moved, "acq_rel") + moved
        # The next collections come after new objects, not after as many as
        # there were.
        atomic_store_i64(global_addr("pcc_gc_tracked_after_collect"), 0, tracked, "relaxed")
        atomic_store_i64(global_addr("pcc_gc_tracked_full_base"), 0, tracked, "relaxed")
    _leave(owned)


@c_abi_export("py_gc_freeze")
def py_gc_freeze() -> None:
    _change(1)


@c_abi_export("py_gc_unfreeze")
def py_gc_unfreeze() -> None:
    _change(0)


@c_abi_export("py_gc_get_freeze_count")
def py_gc_get_freeze_count() -> i64:
    if atomic_load_i32(global_addr("pcc_gc_tracking_flag_mode"), 0, "acquire") == 0:
        return 0
    owned: i64 = _enter()
    count: i64 = _each(_PERMANENT, _TRACKED | _DEALLOCATING, 0, 0)
    _leave(owned)
    return count
