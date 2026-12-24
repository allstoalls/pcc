"""tracemalloc: which compiled lines allocated the blocks that are in use.

The allocator (freestanding_allocator) calls ``pcc_memory_trace_hook`` for
every block while a trace is on. The hook may run anywhere in the runtime,
under any of its locks, so it takes only its own lock and keeps its tables in
pages of its own; no thread stops for a collector while it holds that lock.

A block's traceback is the chain of frame records (py_recursion_runtime) of
the allocating thread. Equal tracebacks share one record. A block that was
allocated before the trace began, or whose traceback finds no memory, is not
counted at all.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_cas_i32,
    atomic_load_i32,
    atomic_store_i32,
    define_global_i32,
    define_global_i64,
    define_global_ptr_null,
    define_thread_local_i32,
    function_addr,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    load_i32,
    load_i64,
    load_ptr,
    null,
    page_alloc,
    page_free,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    store_i32,
    store_i64,
    store_ptr,
)

__pcc_freestanding__ = True

frame_top = extern("py_frame_top", (), c_ptr)
set_trace_function = extern("pcc_allocator_set_trace_function", (c_ptr,), c_void)

define_global_i32("pcc_memory_trace_lock", 0)
define_global_i64("pcc_memory_trace_limit", 1)
define_global_i64("pcc_memory_trace_current", 0)
define_global_i64("pcc_memory_trace_peak", 0)
# The memory of these tables.
define_global_i64("pcc_memory_trace_own_bytes", 0)
# Blocks: an open-addressed table of {address, size, traceback}.
define_global_ptr_null("pcc_memory_trace_blocks")
define_global_i64("pcc_memory_trace_capacity", 0)
define_global_i64("pcc_memory_trace_count", 0)
# Tracebacks: 4096 lists of {next, hash, total frames, kept frames,
# (descriptor, line)...}, in a list of arenas {previous, size, used}.
define_global_ptr_null("pcc_memory_trace_buckets")
define_global_ptr_null("pcc_memory_trace_arena")
# This thread's own blocks are not traced: it reads the tables.
define_thread_local_i32("pcc_memory_trace_paused", 0)

_ENTRY: i64 = 24
_BUCKETS: i64 = 4096
_ARENA_HEADER: i64 = 24
_ARENA_BYTES: i64 = 262144
_RECORD_HEADER: i64 = 32


@c_abi_export("pcc_memory_trace_acquire")
def _acquire() -> None:
    lock = global_addr("pcc_memory_trace_lock")
    while atomic_cas_i32(lock, 0, 0, 1, "acquire", "relaxed") != 0:
        while atomic_load_i32(lock, 0, "relaxed") != 0:
            pass


@c_abi_export("pcc_memory_trace_release")
def _release() -> None:
    atomic_store_i32(global_addr("pcc_memory_trace_lock"), 0, 0, "release")


@c_abi_export("pcc_memory_trace_pages")
def _pages(size: i64):
    memory = page_alloc(size)
    if not ptr_is_null(memory):
        own = global_addr("pcc_memory_trace_own_bytes")
        store_i64(own, 0, load_i64(own, 0) + size)
    return memory


@c_abi_export("pcc_memory_trace_pages_free")
def _pages_free(memory, size: i64) -> None:
    if page_free(memory, size) == 0:
        own = global_addr("pcc_memory_trace_own_bytes")
        store_i64(own, 0, load_i64(own, 0) - size)


@c_abi_export("pcc_memory_trace_place")
def _place(blocks, capacity: i64, address: i64):
    """The entry of an address, or the free one where it belongs."""
    slot: i64 = ((address >> 4) ^ (address >> 17)) & (capacity - 1)
    while True:
        entry = ptr_add(blocks, slot * _ENTRY)
        found: i64 = load_i64(entry, 0)
        if found == address or found == 0:
            return entry
        slot = (slot + 1) & (capacity - 1)


@c_abi_export("pcc_memory_trace_grow")
def _grow() -> i64:
    old = global_load_ptr("pcc_memory_trace_blocks")
    capacity: i64 = load_i64(global_addr("pcc_memory_trace_capacity"), 0)
    wanted: i64 = capacity * 2 if capacity > 0 else 32768
    blocks = _pages(wanted * _ENTRY)
    if ptr_is_null(blocks):
        return 0
    index: i64 = 0
    while index < capacity:
        entry = ptr_add(old, index * _ENTRY)
        address: i64 = load_i64(entry, 0)
        if address != 0:
            place = _place(blocks, wanted, address)
            store_i64(place, 0, address)
            store_i64(place, 8, load_i64(entry, 8))
            store_i64(place, 16, load_i64(entry, 16))
        index = index + 1
    if capacity > 0:
        _pages_free(old, capacity * _ENTRY)
    global_store_ptr("pcc_memory_trace_blocks", blocks)
    store_i64(global_addr("pcc_memory_trace_capacity"), 0, wanted)
    return 1


@c_abi_export("pcc_memory_trace_take_out")
def _take_out(address: i64) -> None:
    """Forget a block. The entries behind it move up, so a search never
    meets a hole."""
    capacity: i64 = load_i64(global_addr("pcc_memory_trace_capacity"), 0)
    if capacity == 0:
        return
    blocks = global_load_ptr("pcc_memory_trace_blocks")
    hole = _place(blocks, capacity, address)
    if load_i64(hole, 0) == 0:
        return
    current = global_addr("pcc_memory_trace_current")
    store_i64(current, 0, load_i64(current, 0) - load_i64(hole, 8))
    count = global_addr("pcc_memory_trace_count")
    store_i64(count, 0, load_i64(count, 0) - 1)
    empty: i64 = (ptr_to_int(hole) - ptr_to_int(blocks)) // _ENTRY
    slot: i64 = empty
    while True:
        slot = (slot + 1) & (capacity - 1)
        entry = ptr_add(blocks, slot * _ENTRY)
        moved: i64 = load_i64(entry, 0)
        if moved == 0:
            break
        home: i64 = ((moved >> 4) ^ (moved >> 17)) & (capacity - 1)
        # Its search begins at home: it can move when the hole is on the way.
        if ((slot - home) & (capacity - 1)) >= ((slot - empty) & (capacity - 1)):
            target = ptr_add(blocks, empty * _ENTRY)
            store_i64(target, 0, moved)
            store_i64(target, 8, load_i64(entry, 8))
            store_i64(target, 16, load_i64(entry, 16))
            empty = slot
    store_i64(ptr_add(blocks, empty * _ENTRY), 0, 0)


@c_abi_export("pcc_memory_trace_arena_take")
def _arena_take(size: i64):
    arena = global_load_ptr("pcc_memory_trace_arena")
    if not ptr_is_null(arena):
        used: i64 = load_i64(arena, 16)
        if used + size <= load_i64(arena, 8):
            store_i64(arena, 16, used + size)
            return ptr_add(arena, used)
    whole: i64 = _ARENA_BYTES
    if size + _ARENA_HEADER > whole:
        whole = (size + _ARENA_HEADER + 65535) & -65536
    fresh = _pages(whole)
    if ptr_is_null(fresh):
        return null()
    store_ptr(fresh, 0, arena)
    store_i64(fresh, 8, whole)
    store_i64(fresh, 16, _ARENA_HEADER + size)
    global_store_ptr("pcc_memory_trace_arena", fresh)
    return ptr_add(fresh, _ARENA_HEADER)


@c_abi_export("pcc_memory_trace_line")
def _line(record) -> i64:
    line: i64 = load_i64(record, 0)
    if line == 0:
        return load_i64(load_ptr(record, 16), 32)
    return line


@c_abi_export("pcc_memory_trace_traceback")
def _traceback():
    """The record of this thread's frames, the innermost first."""
    limit: i64 = load_i64(global_addr("pcc_memory_trace_limit"), 0)
    top = frame_top()
    total: i64 = 0
    code: i64 = 5381
    record = top
    while not ptr_is_null(record):
        if total < limit:
            code = (code * 31 + (ptr_to_int(load_ptr(record, 16)) >> 3)) & 1152921504606846975
            code = (code * 31 + _line(record)) & 1152921504606846975
        total = total + 1
        record = load_ptr(record, 8)
    kept: i64 = total if total < limit else limit
    buckets = global_load_ptr("pcc_memory_trace_buckets")
    if ptr_is_null(buckets):
        buckets = _pages(_BUCKETS * 8)
        if ptr_is_null(buckets):
            return null()
        global_store_ptr("pcc_memory_trace_buckets", buckets)
    bucket = ptr_add(buckets, ((code ^ (code >> 12) ^ (code >> 24)) & (_BUCKETS - 1)) * 8)
    known = load_ptr(bucket, 0)
    while not ptr_is_null(known):
        if load_i64(known, 8) == code and load_i64(known, 16) == total and load_i64(known, 24) == kept:
            index: i64 = 0
            record = top
            while index < kept:
                frame = ptr_add(known, _RECORD_HEADER + index * 16)
                if (ptr_eq(load_ptr(frame, 0), load_ptr(record, 16)) == 0
                        or load_i64(frame, 8) != _line(record)):
                    break
                record = load_ptr(record, 8)
                index = index + 1
            if index == kept:
                return known
        known = load_ptr(known, 0)
    known = _arena_take(_RECORD_HEADER + kept * 16)
    if ptr_is_null(known):
        return null()
    store_ptr(known, 0, load_ptr(bucket, 0))
    store_i64(known, 8, code)
    store_i64(known, 16, total)
    store_i64(known, 24, kept)
    index = 0
    record = top
    while index < kept:
        store_ptr(known, _RECORD_HEADER + index * 16, load_ptr(record, 16))
        store_i64(known, _RECORD_HEADER + index * 16 + 8, _line(record))
        record = load_ptr(record, 8)
        index = index + 1
    store_ptr(bucket, 0, known)
    return known


@c_abi_export("pcc_memory_trace_hook")
def pcc_memory_trace_hook(block, size: i64) -> None:
    """The allocator returned a block of ``size`` bytes, or takes the block
    back when ``size`` is -1."""
    address: i64 = ptr_to_int(block)
    if size < 0:
        _acquire()
        _take_out(address)
        _release()
        return
    if load_i32(global_addr("pcc_memory_trace_paused"), 0) != 0:
        return
    _acquire()
    _take_out(address)
    count = global_addr("pcc_memory_trace_count")
    capacity: i64 = load_i64(global_addr("pcc_memory_trace_capacity"), 0)
    room: i64 = 1
    if (load_i64(count, 0) + 1) * 2 > capacity:
        room = _grow()
    if room != 0:
        traceback = _traceback()
        if not ptr_is_null(traceback):
            entry = _place(global_load_ptr("pcc_memory_trace_blocks"),
                           load_i64(global_addr("pcc_memory_trace_capacity"), 0), address)
            store_i64(entry, 0, address)
            store_i64(entry, 8, size)
            store_ptr(entry, 16, traceback)
            store_i64(count, 0, load_i64(count, 0) + 1)
            current = global_addr("pcc_memory_trace_current")
            now: i64 = load_i64(current, 0) + size
            store_i64(current, 0, now)
            if now > load_i64(global_addr("pcc_memory_trace_peak"), 0):
                store_i64(global_addr("pcc_memory_trace_peak"), 0, now)
    _release()


@c_abi_export("pcc_allocator_set_trace")
def pcc_allocator_set_trace(tracing: i64) -> None:
    """Trace every block from now on, or none. The other threads are
    stopped."""
    set_trace_function(function_addr("pcc_memory_trace_hook") if tracing != 0 else null())


@c_abi_export("pcc_memory_trace_clear")
def pcc_memory_trace_clear() -> None:
    """Forget every block and every traceback."""
    _acquire()
    capacity: i64 = load_i64(global_addr("pcc_memory_trace_capacity"), 0)
    if capacity > 0:
        _pages_free(global_load_ptr("pcc_memory_trace_blocks"), capacity * _ENTRY)
        global_store_ptr("pcc_memory_trace_blocks", null())
        store_i64(global_addr("pcc_memory_trace_capacity"), 0, 0)
    store_i64(global_addr("pcc_memory_trace_count"), 0, 0)
    store_i64(global_addr("pcc_memory_trace_current"), 0, 0)
    store_i64(global_addr("pcc_memory_trace_peak"), 0, 0)
    buckets = global_load_ptr("pcc_memory_trace_buckets")
    if not ptr_is_null(buckets):
        _pages_free(buckets, _BUCKETS * 8)
        global_store_ptr("pcc_memory_trace_buckets", null())
    arena = global_load_ptr("pcc_memory_trace_arena")
    while not ptr_is_null(arena):
        previous = load_ptr(arena, 0)
        _pages_free(arena, load_i64(arena, 8))
        arena = previous
    global_store_ptr("pcc_memory_trace_arena", null())
    _release()


@c_abi_export("pcc_memory_trace_pause")
def pcc_memory_trace_pause(paused: i64) -> None:
    store_i32(global_addr("pcc_memory_trace_paused"), 0, paused)


@c_abi_export("pcc_memory_trace_set_limit")
def pcc_memory_trace_set_limit(limit: i64) -> None:
    store_i64(global_addr("pcc_memory_trace_limit"), 0, limit)


@c_abi_export("pcc_memory_trace_number")
def pcc_memory_trace_number(which: i64) -> i64:
    """0 the bytes of the traced blocks, 1 their peak, 2 the bytes of the
    tables, 3 the number of blocks."""
    _acquire()
    result: i64 = 0
    if which == 0:
        result = load_i64(global_addr("pcc_memory_trace_current"), 0)
    elif which == 1:
        result = load_i64(global_addr("pcc_memory_trace_peak"), 0)
    elif which == 2:
        result = load_i64(global_addr("pcc_memory_trace_own_bytes"), 0)
    else:
        result = load_i64(global_addr("pcc_memory_trace_count"), 0)
    _release()
    return result


@c_abi_export("pcc_memory_trace_reset_peak")
def pcc_memory_trace_reset_peak() -> None:
    _acquire()
    store_i64(global_addr("pcc_memory_trace_peak"), 0,
              load_i64(global_addr("pcc_memory_trace_current"), 0))
    _release()


@c_abi_export("pcc_memory_trace_copy")
def pcc_memory_trace_copy(output, capacity: i64) -> i64:
    """Copy (size, traceback) of at most ``capacity`` blocks; the number."""
    _acquire()
    blocks = global_load_ptr("pcc_memory_trace_blocks")
    slots: i64 = load_i64(global_addr("pcc_memory_trace_capacity"), 0)
    index: i64 = 0
    count: i64 = 0
    while index < slots and count < capacity:
        entry = ptr_add(blocks, index * _ENTRY)
        if load_i64(entry, 0) != 0:
            store_i64(output, count * 16, load_i64(entry, 8))
            store_i64(output, count * 16 + 8, load_i64(entry, 16))
            count = count + 1
        index = index + 1
    _release()
    return count


@c_abi_export("pcc_memory_trace_find")
def pcc_memory_trace_find(address: i64) -> i64:
    """The traceback of the block at an address, or 0."""
    _acquire()
    result: i64 = 0
    capacity: i64 = load_i64(global_addr("pcc_memory_trace_capacity"), 0)
    if capacity > 0 and address != 0:
        entry = _place(global_load_ptr("pcc_memory_trace_blocks"), capacity, address)
        if load_i64(entry, 0) != 0:
            result = load_i64(entry, 16)
    _release()
    return result
