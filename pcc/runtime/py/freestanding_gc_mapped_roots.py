"""One slot-visitor contract for runtime-owned GC roots."""

from pcc import i64
from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    abi_constant,
    cstr,
    frame_address,
    function_addr,
    gc_backend_current,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    load_i32,
    load_i64,
    load_i8,
    load_ptr,
    free,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    realloc,
    stack_alloc,
    store_i32,
    store_i64,
    store_i8,
    store_ptr,
    unsigned_div_i64,
    write,
)


__pcc_freestanding__ = True


pcc_platform_getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)
pcc_thread_visit_native_root_frames = extern(
    "pcc_thread_visit_native_root_frames", (c_ptr, c_ptr), c_int64
)
pcc_thread_owns_stopped_world = extern("pcc_thread_owns_stopped_world", (), c_int64)
pcc_stop_the_world = extern("pcc_stop_the_world", (), c_int64)
pcc_resume_world = extern("pcc_resume_world", (), c_int64)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
pcc_gc_cycle_mark_root_slot = extern(
    "pcc_gc_cycle_mark_root_slot", (c_ptr, c_int64), c_void
)


@c_abi_export("pcc_gc_visit_mapped_root_slots")
def pcc_gc_visit_mapped_root_slots(root_count: i64, root_slots) -> i64:
    """Mark the object of every slot of a mapped root range reachable."""
    if root_count <= 0 or ptr_is_null(root_slots) != 0:
        return 0
    index: i64 = 0
    while index < root_count:
        pcc_gc_cycle_mark_root_slot(root_slots, index * 8)
        index = index + 1
    return root_count


@c_abi_export("pcc_gc_stackmap_roots_mode")
def _pcc_stackmap_roots_mode() -> i64:
    """1: the program published a table whose header is admitted, so mapped
    frames whose slots live on this thread's stack take no registry node
    (pcc_gc_frame_slots_walked); 2: the same with
    PCC_GC_STACKMAP_ROOTS=report; 0: no table is published (yet), so mapped
    frames register like the others. No setting turns the answer off, and a
    published table whose header is not admitted aborts instead of falling
    back to registration. Frames of code without records use the plain
    entries and always register."""
    setting: i64 = load_i32(global_addr("pcc_gc_stackmap_roots_setting"), 0)
    if setting < 0:
        setting = 1
        value = pcc_platform_getenv(cstr("PCC_GC_STACKMAP_ROOTS"))
        if ptr_is_null(value) == 0 and load_i8(value, 0) == 114:  # "report"
            setting = 2
        store_i32(global_addr("pcc_gc_stackmap_roots_setting"), 0, setting)
    if _pcc_stackmap_table_ready() == 0:
        if load_i64(global_addr("pcc_gc_stackmap_index_count"), 0) < 0:
            _pcc_write_text(
                cstr("pcc runtime: the published stack-map table is invalid\n"), 54
            )
            pcc_platform_abort()
        # A missing table may still be published.
        return 0
    store_i32(global_addr("pcc_gc_stackmap_walk_state"), 0, 1)
    return setting


# Shared native frame layout: previous, ranges, used, capacity, owner id.
# A range holds a slot base and signed count; negative counts are borrowed.
_NATIVE_FRAME_RANGES: i64 = 8
_NATIVE_FRAME_USED: i64 = 16
_NATIVE_RANGE_BYTES: i64 = 16


@c_abi_export("pcc_gc_visit_one_native_root_frame")
def pcc_gc_visit_one_native_root_frame(frame, context) -> None:
    ranges = load_ptr(frame, _NATIVE_FRAME_RANGES)
    index: i64 = 0
    result: i64 = 0
    while index < load_i64(frame, _NATIVE_FRAME_USED):
        entry = ptr_add(ranges, index * _NATIVE_RANGE_BYTES)
        slots = load_ptr(entry, 0)
        # A negative count says that the slots borrow what they name.
        count: i64 = load_i64(entry, 8)
        if count < 0:
            count = 0 - count
        if ptr_is_null(slots) == 0 and count > 0:
            result = result + pcc_gc_visit_mapped_root_slots(count, slots)
        index = index + 1
    store_i64(context, 0, load_i64(context, 0) + result)


@c_abi_export("pcc_gc_visit_native_root_frames")
def pcc_gc_visit_native_root_frames() -> i64:
    """Mark what the activation-local ranges of every thread name reachable.

    The world is stopped for the whole walk. No native descriptor, slot
    cursor or address outlives it. This source is independent of whether an
    application stackmap exists.
    """
    stopped_here: i64 = 0
    if pcc_thread_owns_stopped_world() == 0:
        if pcc_stop_the_world() != 0:
            pcc_platform_abort()
            return 0
        stopped_here = 1
    # One word: how many slots the visitor has seen.
    context = stack_alloc(8)
    store_i64(context, 0, 0)
    pcc_thread_visit_native_root_frames(
        function_addr("pcc_gc_visit_one_native_root_frame"), context
    )
    result: i64 = load_i64(context, 0)
    if stopped_here != 0:
        pcc_resume_world()
    return result


# pcc precise-stackmap v1.  The raw values live in the compiler-owned
# freestanding ABI table so the producer and this freestanding consumer cannot
# drift.  No host-side codec or runtime module global is needed here.


@c_abi_export("pcc_gc_stackmap_u32")
def _pcc_stackmap_u32(base, offset: i64) -> i64:
    return load_i32(base, offset) & 0xFFFFFFFF


@c_abi_export("pcc_gc_register_precise_stackmap_table")
def pcc_gc_register_precise_stackmap_table(table) -> None:
    """Record the start of the linked stack-map table for the stack walk.

    Only a table-enabled executable's ``main`` calls this, with the
    linker-owned ``pcc_precise_stackmap_table``; otherwise the pointer stays
    null and no walk reads a table.
    """
    global_store_ptr("pcc_gc_precise_stackmap_table", table)


@c_abi_export("pcc_gc_stack_diff_write_text")
def _pcc_write_text(text, length: i64) -> None:
    write(2, text, length)


@c_abi_export("pcc_gc_stackmap_header_valid")
def _pcc_stackmap_header_valid(table) -> i64:
    """Whether the header of a published table is one this runtime admits.

    Only the header is read, so admission costs the same for every
    executable. No runtime code reads a function's records: the stack walk
    that visited them was removed with collectors 1-4, and the owned Mach-O
    and ELF links validate the whole payload before they publish it.
    Checking every record again in every process cost pcc1 about 11e9
    instructions, 86% of compiling a two-line program.
    """
    if load_i64(table, 0) != abi_constant("stackmap.magic_i64"):
        return 0
    version_arch_pointer: i64 = _pcc_stackmap_u32(table, 8)
    version: i64 = version_arch_pointer & 65535
    arch: i64 = (version_arch_pointer >> 16) & 255
    if arch != 1 and arch != 2:
        return 0
    if ((version_arch_pointer >> 24) & 255) != 8:
        return 0
    function_count: i64 = _pcc_stackmap_u32(table, 12)
    if function_count <= 0 or function_count > 1000000:
        return 0
    if version == 2:
        # Version 2: the interned location count, then a reserved word.
        if _pcc_stackmap_u32(table, 16) > 128000000:
            return 0
        if _pcc_stackmap_u32(table, 20) != 0:
            return 0
        return 1
    if version != 3:
        return 0
    # Version 3: record, live-set, location and rare counts, then two
    # reserved words.
    record_count: i64 = _pcc_stackmap_u32(table, 16)
    if record_count > 128000000 or _pcc_stackmap_u32(table, 24) > 128000000:
        return 0
    if _pcc_stackmap_u32(table, 20) > record_count:
        return 0
    if _pcc_stackmap_u32(table, 28) > record_count:
        return 0
    if _pcc_stackmap_u32(table, 32) != 0 or _pcc_stackmap_u32(table, 36) != 0:
        return 0
    return 1


@c_abi_export("pcc_gc_stackmap_table_ready")
def _pcc_stackmap_table_ready() -> i64:
    """Admit the published table once, by its header.

    pcc_gc_stackmap_index_count caches the answer: the admitted table's
    function count, or -1 for a table whose header is not admitted (the
    roots mode then aborts). 0: no table has been looked at yet.
    """
    count: i64 = load_i64(global_addr("pcc_gc_stackmap_index_count"), 0)
    if count != 0:
        return 1 if count > 0 else 0
    table = global_load_ptr("pcc_gc_precise_stackmap_table")
    if ptr_is_null(table) != 0:
        return 0
    if _pcc_stackmap_header_valid(table) == 0:
        store_i64(global_addr("pcc_gc_stackmap_index_count"), 0, -1)
        return 0
    store_i64(
        global_addr("pcc_gc_stackmap_index_count"), 0, _pcc_stackmap_u32(table, 12)
    )
    return 1


