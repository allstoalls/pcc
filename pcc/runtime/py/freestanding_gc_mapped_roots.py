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


pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern(
    "pcc_py_gc_minor_graph_unlock", (), c_void
)
pcc_gc_root_slot_count_from_map = extern(
    "pcc_gc_root_slot_count_from_map", (c_ptr,), c_int64
)
pcc_gc_root_map_is_borrowed = extern(
    "pcc_gc_root_map_is_borrowed", (c_ptr,), c_int64
)
pcc_gc_mark_root_gray_if_known = extern(
    "pcc_gc_mark_root_gray_if_known", (c_ptr,), c_void
)
pcc_gc_generational_retain_closed_young = extern("pcc_gc_generational_retain_closed_young", (c_ptr,), c_void)
pcc_gc_promote_cached_frame_slot = extern("pcc_gc_promote_cached_frame_slot", (c_ptr, c_int64, c_ptr, c_int64), c_void)
pcc_gc_resolve_root_slot_unlocked = extern(
    "pcc_gc_resolve_root_slot_unlocked", (c_ptr, c_int64), c_ptr
)
pcc_gc_resolve_borrowed_root_slot_unlocked = extern(
    "pcc_gc_resolve_borrowed_root_slot_unlocked", (c_ptr, c_int64), c_ptr
)
pcc_platform_getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)
pcc_gc_pointer_is_managed = extern("pcc_gc_pointer_is_managed", (c_ptr,), c_int64)
pcc_thread_visit_native_root_frames = extern(
    "pcc_thread_visit_native_root_frames", (c_ptr, c_ptr), c_int64
)
pcc_thread_all_stopped_at_gates = extern(
    "pcc_thread_all_stopped_at_gates", (), c_int64
)
pcc_thread_owns_stopped_world = extern("pcc_thread_owns_stopped_world", (), c_int64)
pcc_stop_the_world = extern("pcc_stop_the_world", (), c_int64)
pcc_resume_world = extern("pcc_resume_world", (), c_int64)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
pcc_gc_backend0_mark_root_slot = extern(
    "pcc_gc_backend0_mark_root_slot", (c_ptr, c_int64), c_void
)


@c_abi_export("pcc_gc_visit_mapped_root_slot")
def pcc_gc_visit_mapped_root_slot(
    slot_base,
    slot_offset: i64,
    stable_base,
    borrowed: i64,
    mode: i64,
    resolve: i64,
) -> i64:
    if mode == 1:  # gray
        root = load_ptr(slot_base, slot_offset)
        if resolve != 0:
            if borrowed != 0:
                root = pcc_gc_resolve_borrowed_root_slot_unlocked(slot_base, slot_offset)
            else:
                root = pcc_gc_resolve_root_slot_unlocked(slot_base, slot_offset)
        pcc_gc_mark_root_gray_if_known(root)
        return 0
    if mode == 2:  # promote
        pcc_gc_promote_cached_frame_slot(
            slot_base, slot_offset, stable_base, borrowed
        )
        return 0
    if mode == 7:  # complete uncached, nonmoving young liveness cut
        # The cold owner suspends copying for this entire stopped boundary.
        # A stable-cache hit is not evidence for this object's current lifetime.
        pcc_gc_generational_retain_closed_young(load_ptr(slot_base, slot_offset))
        return 0
    if mode == 6:  # GC0 reachability (frame roots enabled)
        pcc_gc_backend0_mark_root_slot(slot_base, slot_offset)
        return 0
    if mode == 3:  # rewrite
        before = load_ptr(slot_base, slot_offset)
        after = before
        if borrowed != 0:
            after = pcc_gc_resolve_borrowed_root_slot_unlocked(slot_base, slot_offset)
        else:
            after = pcc_gc_resolve_root_slot_unlocked(slot_base, slot_offset)
        if ptr_eq(before, after) == 0:
            return 1
    if mode == 5:  # verify: a mapped object that no registered root holds
        value = load_ptr(slot_base, slot_offset)
        if ptr_is_null(value) != 0 or pcc_gc_pointer_is_managed(value) == 0:
            return 0
        _pcc_stack_diff_note_mapped(value)
        if _pcc_registered_roots_hold(value) != 0:
            return 0
        return 1
    return 0


@c_abi_export("pcc_gc_stack_diff_note_mapped")
def _pcc_stack_diff_note_mapped(value) -> None:
    """Remember a mapped managed object for the reverse (coverage) check."""
    count: i64 = load_i64(global_addr("pcc_gc_stack_diff_count"), 0)
    capacity: i64 = load_i64(global_addr("pcc_gc_stack_diff_capacity"), 0)
    values = global_load_ptr("pcc_gc_stack_diff_values")
    if count >= capacity:
        grown: i64 = 256 if capacity == 0 else capacity * 2
        replacement = realloc(values, grown * 8)
        if ptr_is_null(replacement) != 0:
            return
        values = replacement
        global_store_ptr("pcc_gc_stack_diff_values", values)
        store_i64(global_addr("pcc_gc_stack_diff_capacity"), 0, grown)
    store_ptr(values, count * 8, value)
    store_i64(global_addr("pcc_gc_stack_diff_count"), 0, count + 1)


@c_abi_export("pcc_gc_registered_roots_hold")
def _pcc_registered_roots_hold(value) -> i64:
    """Whether some registered frame root slot holds ``value`` (linear scan)."""
    found: i64 = 0
    node = global_load_ptr("pcc_gc_frame_head")
    while ptr_is_null(node) == 0 and found == 0:
        slots = load_ptr(node, 8)
        count: i64 = load_i64(node, 40)
        index: i64 = 0
        while index < count and found == 0:
            if ptr_eq(load_ptr(slots, index * 8), value) != 0:
                found = 1
            index = index + 1
        node = load_ptr(node, 16)
    return found


@c_abi_export("pcc_gc_visit_mapped_root_slots")
def pcc_gc_visit_mapped_root_slots(
    root_count: i64,
    root_slots,
    stable_values,
    borrowed: i64,
    mode: i64,
    resolve: i64,
) -> i64:
    if root_count <= 0 or ptr_is_null(root_slots) != 0:
        return 0
    result: i64 = 0
    index: i64 = 0
    while index < root_count:
        slot_result: i64 = pcc_gc_visit_mapped_root_slot(
            root_slots,
            index * 8,
            stable_values,
            borrowed,
            mode,
            resolve,
        )
        if mode == 3:
            result = result + slot_result
        index = index + 1
    if mode == 3:
        return result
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
_NATIVE_VISIT_MODE: i64 = 0
_NATIVE_VISIT_RESOLVE: i64 = 8
_NATIVE_VISIT_RESULT: i64 = 16
_NATIVE_VISIT_BYTES: i64 = 24


@c_abi_export("pcc_gc_visit_one_native_root_frame")
def pcc_gc_visit_one_native_root_frame(frame, context) -> None:
    mode: i64 = load_i64(context, _NATIVE_VISIT_MODE)
    resolve: i64 = load_i64(context, _NATIVE_VISIT_RESOLVE)
    ranges = load_ptr(frame, _NATIVE_FRAME_RANGES)
    index: i64 = 0
    result: i64 = 0
    while index < load_i64(frame, _NATIVE_FRAME_USED):
        entry = ptr_add(ranges, index * _NATIVE_RANGE_BYTES)
        slots = load_ptr(entry, 0)
        count: i64 = load_i64(entry, 8)
        borrowed: i64 = 0
        if count < 0:
            borrowed = 1
            count = 0 - count
        if ptr_is_null(slots) == 0 and count > 0:
            result = result + pcc_gc_visit_mapped_root_slots(
                count, slots, null(), borrowed, mode, resolve
            )
        index = index + 1
    store_i64(context, _NATIVE_VISIT_RESULT,
              load_i64(context, _NATIVE_VISIT_RESULT) + result)


@c_abi_export("pcc_gc_visit_native_root_frames")
def pcc_gc_visit_native_root_frames(mode: i64, resolve: i64) -> i64:
    """Walk activation-local ranges within one stopped-world cut.

    GC3 calls this at its existing stopped stack-walk boundary. No native
    descriptor, slot cursor or address survives into a resumed minor slice.
    This source is independent of whether an application stackmap exists.
    """
    stopped_here: i64 = 0
    if pcc_thread_owns_stopped_world() == 0:
        if pcc_stop_the_world() != 0:
            pcc_platform_abort()
            return 0
        stopped_here = 1
    # Nursery-refill promotion can reach this cut without the public step
    # dispatcher's guard. Local handles do not make raw runtime aliases safe
    # to move: preserve in-place promotion at nongated native parks.
    oldify_suspended: i64 = load_i32(global_addr("pcc_gc_backend3_oldify_suspended"), 0)
    if mode == 2 and pcc_thread_all_stopped_at_gates() == 0:
        store_i32(global_addr("pcc_gc_backend3_oldify_suspended"), 0, 1)
    context = stack_alloc(_NATIVE_VISIT_BYTES)
    store_i64(context, _NATIVE_VISIT_MODE, mode)
    store_i64(context, _NATIVE_VISIT_RESOLVE, resolve)
    store_i64(context, _NATIVE_VISIT_RESULT, 0)
    pcc_thread_visit_native_root_frames(
        function_addr("pcc_gc_visit_one_native_root_frame"), context
    )
    result: i64 = load_i64(context, _NATIVE_VISIT_RESULT)
    if mode == 2:
        store_i32(global_addr("pcc_gc_backend3_oldify_suspended"), 0, oldify_suspended)
    if stopped_here != 0:
        pcc_resume_world()
    return result


@c_abi_export("pcc_gc_gray_mapped_roots")
def pcc_gc_gray_mapped_roots(frame_map, root_slots, resolve: i64) -> i64:
    return pcc_gc_visit_mapped_root_slots(
        pcc_gc_root_slot_count_from_map(frame_map),
        root_slots,
        null(),
        pcc_gc_root_map_is_borrowed(frame_map),
        1,
        resolve,
    )


# pcc precise-stackmap v1.  The raw values live in the compiler-owned
# freestanding ABI table so the producer and this freestanding consumer cannot
# drift.  No host-side codec or runtime module global is needed here.


@c_abi_export("pcc_gc_stackmap_u32")
def _pcc_stackmap_u32(base, offset: i64) -> i64:
    return load_i32(base, offset) & 0xFFFFFFFF


@c_abi_export("pcc_gc_stackmap_range_fits")
def _pcc_stackmap_range_fits(
    offset: i64, count: i64, stride: i64, payload_size: i64
) -> i64:
    if offset < 0 or count < 0 or stride <= 0 or payload_size < 0:
        return 0
    if offset > payload_size:
        return 0
    if count > unsigned_div_i64(payload_size - offset, stride):
        return 0
    return 1


@c_abi_export("pcc_gc_stackmap_u64_strictly_after")
def _pcc_stackmap_u64_strictly_after(
    current: i64, previous: i64, have_previous: i64
) -> i64:
    """Compare signed i64 loads as the ABI's little-endian uint64 values."""
    if current == 0:
        return 0
    if have_previous == 0:
        return 1
    if previous >= 0:
        if current < 0:
            return 1
        return 1 if current > previous else 0
    if current >= 0:
        return 0
    return 1 if current > previous else 0


@c_abi_export("pcc_gc_stackmap_validate_location")
def _pcc_stackmap_validate_location(
    location,
    frame_size: i64,
    expected_frame_register: i64,
) -> i64:
    kind_flags_size: i64 = _pcc_stackmap_u32(location, 0)
    kind: i64 = kind_flags_size & 255
    flags: i64 = (kind_flags_size >> 8) & 255
    size: i64 = (kind_flags_size >> 16) & 65535
    register_base: i64 = _pcc_stackmap_u32(location, 4)
    register: i64 = register_base & 65535
    base_index: i64 = (register_base >> 16) & 65535
    stack_offset: i64 = load_i32(location, 8)
    extent: i64 = _pcc_stackmap_u32(location, 12)
    if (
        kind != abi_constant("stackmap.location.stack_indirect")
        or (flags & abi_constant("stackmap.location.managed")) == 0
        or (flags & ~3) != 0
        or size != 8
        or extent != 8
        or register != expected_frame_register
        or base_index != 65535
        or stack_offset >= 0
        or -stack_offset > frame_size
        or ((-stack_offset) & 7) != 0
    ):
        return 0
    return 1


@c_abi_export("pcc_gc_register_precise_stackmap_table")
def pcc_gc_register_precise_stackmap_table(table) -> None:
    """Record the start of the linked stack-map table for the stack walk.

    Only a table-enabled executable's ``main`` calls this, with the
    linker-owned ``pcc_precise_stackmap_table``; otherwise the pointer stays
    null and no walk reads a table.
    """
    global_store_ptr("pcc_gc_precise_stackmap_table", table)


@c_abi_export("pcc_gc_consume_precise_stackmap")
def pcc_gc_consume_precise_stackmap(
    payload,
    payload_size: i64,
    program_counter: i64,
    frame_pointer,
    expected_arch: i64,
    mode: i64,
) -> i64:
    """Validate one table and visit the exact record for ``program_counter``.

    Every collector reads the table: the stack walk is the root source of
    the frames it describes.

    ``mode`` shares ``pcc_gc_visit_mapped_root_slot``: 1 marks, 3 rewrites.
    A negative result is a fail-closed ABI/PC error; a non-negative result is
    the number of locations visited (or rewritten for mode 3).
    """
    if (
        ptr_is_null(payload) != 0
        or ptr_is_null(frame_pointer) != 0
        or payload_size < abi_constant("stackmap.header_size")
        or (expected_arch != 1 and expected_arch != 2)
        or (mode != 1 and mode != 3 and mode != 5 and mode != 7)
    ):
        return -1
    if load_i64(payload, 0) != abi_constant("stackmap.magic_i64"):
        return -2
    version_arch_pointer: i64 = _pcc_stackmap_u32(payload, 8)
    if (
        (version_arch_pointer & 65535) != 2
        or ((version_arch_pointer >> 16) & 255) != expected_arch
        or ((version_arch_pointer >> 24) & 255) != 8
    ):
        return -3
    function_count: i64 = _pcc_stackmap_u32(payload, 12)
    if function_count > 1000000:
        return -4
    # v2: every record names a slice of one interned location table that
    # follows the last function, instead of carrying locations inline.
    table_count: i64 = _pcc_stackmap_u32(payload, 16)
    if table_count > 128000000 or _pcc_stackmap_u32(payload, 20) != 0:
        return -4

    # The interned table is the payload's tail, so its base is known before
    # the walk and each record can be checked as it is read.
    table_base: i64 = payload_size - table_count * abi_constant(
        "stackmap.location_size"
    )
    if table_base < abi_constant("stackmap.header_size"):
        return -9
    cursor: i64 = abi_constant("stackmap.header_size")
    target_location_index: i64 = 0
    function_index: i64 = 0
    previous_function_id: i64 = 0
    have_previous_function: i64 = 0
    target_record = null()
    target_frame_size: i64 = 0
    target_location_count: i64 = 0
    while function_index < function_count:
        if _pcc_stackmap_range_fits(
            cursor, 1, abi_constant("stackmap.function_size"), payload_size
        ) == 0:
            return -5
        function = ptr_add(payload, cursor)
        current_function_id: i64 = load_i64(function, 0)
        function_address: i64 = load_i64(function, 8)
        code_size: i64 = _pcc_stackmap_u32(function, 16)
        frame_size: i64 = _pcc_stackmap_u32(function, 20)
        record_count: i64 = _pcc_stackmap_u32(function, 24)
        function_flags: i64 = _pcc_stackmap_u32(function, 28)
        if (
            _pcc_stackmap_u64_strictly_after(
                current_function_id,
                previous_function_id,
                have_previous_function,
            ) == 0
            or function_address == 0
            or code_size <= 0
            or (frame_size & 15) != 0
            or function_flags != 0
        ):
            return -6
        previous_function_id = current_function_id
        have_previous_function: i64 = 1
        cursor = cursor + abi_constant("stackmap.function_size")
        previous_instruction_offset: i64 = -1
        record_index: i64 = 0
        while record_index < record_count:
            if _pcc_stackmap_range_fits(
                cursor, 1, abi_constant("stackmap.record_size"), payload_size
            ) == 0:
                return -7
            record = ptr_add(payload, cursor)
            instruction_offset: i64 = _pcc_stackmap_u32(record, 8)
            exceptional_offset: i64 = _pcc_stackmap_u32(record, 12)
            continuation_id: i64 = _pcc_stackmap_u32(record, 16)
            count_reserved: i64 = _pcc_stackmap_u32(record, 20)
            location_count: i64 = count_reserved & 65535
            record_shape: i64 = _pcc_stackmap_u32(record, 24)
            record_location_index: i64 = _pcc_stackmap_u32(record, 28)
            kind: i64 = record_shape & 255
            flags: i64 = (record_shape >> 8) & 255
            if (
                load_i64(record, 0) == 0
                or record_location_index + location_count > table_count
                or (count_reserved >> 16) != 0
                or (record_shape >> 16) != 0
                or instruction_offset <= previous_instruction_offset
                or instruction_offset >= code_size
                or kind < 1
                or kind > 5
                or (flags & ~3) != 0
                or (
                    exceptional_offset != abi_constant("stackmap.no_offset")
                    and exceptional_offset >= code_size
                )
                or (
                    ((flags & 1) != 0)
                    != (
                        exceptional_offset
                        != abi_constant("stackmap.no_offset")
                    )
                )
                or ((kind == 5) != (continuation_id != 0))
                or (((flags & 2) != 0) != (kind == 5))
            ):
                return -8
            previous_instruction_offset = instruction_offset
            cursor = cursor + abi_constant("stackmap.record_size")
            # Validate this record's slice of the shared table against THIS
            # function's frame size.  The table is shared across functions
            # with different frames, so it must be checked per referencing
            # record, exactly as the inline v1 locations were.
            location_position: i64 = 0
            while location_position < location_count:
                location = ptr_add(
                    payload,
                    table_base
                    + (record_location_index + location_position)
                    * abi_constant("stackmap.location_size"),
                )
                expected_frame_register: i64 = 29
                if expected_arch == 2:
                    expected_frame_register: i64 = 6
                if _pcc_stackmap_validate_location(
                    location, frame_size, expected_frame_register
                ) == 0:
                    return -10
                location_position = location_position + 1
            if program_counter == function_address + instruction_offset:
                if ptr_is_null(target_record) == 0:
                    return -11
                target_record = record
                target_frame_size = frame_size
                target_location_count = location_count
                target_location_index = record_location_index
            record_index = record_index + 1
        function_index = function_index + 1
    if cursor != table_base:
        return -12
    if ptr_is_null(target_record) != 0:
        return -13

    result: i64 = 0
    # v2: the matched record's locations live in the shared table, not
    # immediately after the record.
    locations = ptr_add(
        payload,
        table_base
        + target_location_index * abi_constant("stackmap.location_size"),
    )
    location_index: i64 = 0
    while location_index < target_location_count:
        location = ptr_add(
            locations,
            location_index * abi_constant("stackmap.location_size"),
        )
        if _pcc_stackmap_validate_location(
            location,
            target_frame_size,
            29 if expected_arch == 1 else 6,
        ) == 0:
            return -14
        flags: i64 = (_pcc_stackmap_u32(location, 0) >> 8) & 255
        borrowed: i64 = 1
        if (flags & abi_constant("stackmap.location.owned")) != 0:
            borrowed: i64 = 0
        result = result + pcc_gc_visit_mapped_root_slot(
            frame_pointer,
            load_i32(location, 8),
            null(),
            borrowed,
            mode,
            0,
        )
        if mode == 1 or mode == 7:
            result = result + 1
        location_index = location_index + 1
    return result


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


@c_abi_export("pcc_gc_trace_continuation_roots")
def pcc_gc_trace_continuation_roots() -> i64:
    gc_backend_current()
    traced: i64 = 0
    pcc_py_gc_minor_graph_lock()
    node = global_load_ptr("pcc_gc_continuation_root_head")
    while ptr_is_null(node) == 0:
        traced = traced + pcc_gc_gray_mapped_roots(
            load_ptr(node, 0), load_ptr(node, 8), 0
        )
        node = load_ptr(node, 16)
    pcc_py_gc_minor_graph_unlock()
    return traced
