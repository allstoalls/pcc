"""Raw public GC control and introspection ABI.

This module owns the state-only portion of ``py_obj_gc`` without depending on
managed Python objects or collector graph traversal.  The state definitions
live in ``freestanding_gc_state.py``; this object provides their stable public
C ABI.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_void, extern
from pcc.unsafe import (
    atomic_load_i32,
    atomic_load_i64,
    atomic_rmw_i64,
    global_addr,
    is_tagged_int,
    load_i32,
    ptr_add,
    ptr_is_null,
    store_i32,
)


__pcc_freestanding__ = True


pcc_gc_tracked_count_flush = extern("pcc_gc_tracked_count_flush", (), c_void)


@c_abi_export("py_gc_init")
def py_gc_init() -> None:
    store_i32(global_addr("py_gc_enabled"), 0, 1)


@c_abi_export("py_gc_enable")
def py_gc_enable() -> None:
    store_i32(global_addr("py_gc_enabled"), 0, 1)


@c_abi_export("py_gc_disable")
def py_gc_disable() -> None:
    store_i32(global_addr("py_gc_enabled"), 0, 0)


@c_abi_export("py_gc_is_enabled")
def py_gc_is_enabled() -> i64:
    if load_i32(global_addr("py_gc_enabled"), 0) != 0:
        return 1
    return 0


@c_abi_export("py_gc_is_tracked")
def py_gc_is_tracked(o) -> i64:
    if ptr_is_null(o):
        return 0
    if is_tagged_int(o):
        return 0
    flags: i64 = load_i32(o, 12)
    if (flags & 2) != 0:
        return 1
    return 0


@c_abi_export("py_gc_is_finalized")
def py_gc_is_finalized(o) -> i64:
    """Whether a collection has run the object's finalizer."""
    if ptr_is_null(o) or is_tagged_int(o):
        return 0
    return 1 if (load_i32(o, 12) & 4) != 0 else 0


@c_abi_export("py_gc_get_count")
def py_gc_get_count(generation: i64) -> i64:
    if generation == 0:
        pcc_gc_tracked_count_flush()
        return atomic_load_i32(global_addr("py_gc_tracked_count"), 0, "acquire")
    return 0


@c_abi_export("pcc_gc_note_generation")
def pcc_gc_note_generation(
    generation: i64, collections: i64, collected: i64, candidates: i64, elapsed_us: i64,
) -> None:
    """Add one collection, or one part of it, to a generation's statistics."""
    row = ptr_add(global_addr("pcc_gc_generation_stats"), generation * 32)
    atomic_rmw_i64("add", row, 0, collections, "relaxed")
    atomic_rmw_i64("add", row, 8, collected, "relaxed")
    # A young collection's population is estimated from the tracked counts;
    # what it collected was examined in any case.
    if candidates < collected:
        candidates: i64 = collected
    if candidates > 0:
        atomic_rmw_i64("add", row, 16, candidates, "relaxed")
    if elapsed_us > 0:
        atomic_rmw_i64("add", row, 24, elapsed_us, "relaxed")


@c_abi_export("py_gc_get_stat")
def py_gc_get_stat(generation: i64, field: i64) -> i64:
    if generation < 0 or generation > 2 or field < 0 or field > 3:
        return 0
    row = ptr_add(global_addr("pcc_gc_generation_stats"), generation * 32)
    return atomic_load_i64(row, field * 8, "relaxed")


@c_abi_export("py_gc_get_threshold")
def py_gc_get_threshold(generation: i64) -> i64:
    if generation == 0:
        return load_i32(global_addr("py_gc_threshold0"), 0)
    if generation == 1:
        return load_i32(global_addr("py_gc_threshold1"), 0)
    if generation == 2:
        return load_i32(global_addr("py_gc_threshold2"), 0)
    return 0


@c_abi_export("py_gc_set_threshold")
def py_gc_set_threshold(gen0: i64, gen1: i64, gen2: i64) -> None:
    if gen0 >= 0:
        store_i32(global_addr("py_gc_threshold0"), 0, gen0)
    if gen1 >= 0:
        store_i32(global_addr("py_gc_threshold1"), 0, gen1)
    if gen2 >= 0:
        store_i32(global_addr("py_gc_threshold2"), 0, gen2)


@c_abi_export("py_gc_freeze")
def py_gc_freeze() -> None:
    pcc_gc_tracked_count_flush()
    tracked: i64 = atomic_load_i32(global_addr("py_gc_tracked_count"), 0, "acquire")
    if tracked <= 0:
        tracked: i64 = 1
    store_i32(global_addr("py_gc_freeze_count"), 0, tracked)


@c_abi_export("py_gc_unfreeze")
def py_gc_unfreeze() -> None:
    store_i32(global_addr("py_gc_freeze_count"), 0, 0)


@c_abi_export("py_gc_get_freeze_count")
def py_gc_get_freeze_count() -> i64:
    return load_i32(global_addr("py_gc_freeze_count"), 0)
