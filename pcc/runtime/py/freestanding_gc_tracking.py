"""Address-sharded tracked lists with a merged collector/cold-snapshot view.

Every object address selects one of 32 shards without a provenance lookup.
Each shard also owns its fallback primary index; allocator side words retain
their existing exact-cell checks. The all-table owner joins every list and
pool into the legacy globals; nested callbacks use those globals until the
outermost unlock repartitions the nodes.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    int_to_ptr,
    define_global_ptr_null,
    define_thread_local_ptr_null,
    atomic_cas_i64,
    define_thread_local_i32,
    atomic_cas_i32,
    atomic_load_i32,
    atomic_load_i64,
    atomic_rmw_i32,
    atomic_store_i32,
    atomic_store_i64,
    free,
    gc_backend_current,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    logical_shift_right_i64,
    malloc,
    null,
    ptr_add,
    ptr_diff,
    ptr_eq,
    ptr_is_null,
    store_i32,
    store_i64,
    store_ptr,
)

__pcc_freestanding__ = True

pcc_thread_safepoint = extern("pcc_thread_safepoint", (), c_void)
pcc_thread_no_park_enter = extern("pcc_thread_no_park_enter", (), c_void)
pcc_thread_no_park_exit = extern("pcc_thread_no_park_exit", (), c_void)
pcc_current_thread_id = extern("pcc_current_thread_id", (), c_int64)
pcc_current_native_thread_token = extern(
    "pcc_current_native_thread_token", (), c_ptr
)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
py_gc_index_insert = extern("py_gc_index_insert", (c_ptr, c_ptr), c_int64)
py_gc_index_remove = extern("py_gc_index_remove", (c_ptr,), c_ptr)
pcc_gc_young_sieve = extern("pcc_gc_young_sieve", (c_int64, c_int64), c_int64)
pcc_allocator_object_cells_enumerate = extern(
    "pcc_allocator_object_cells_enumerate", (c_ptr, c_int64, c_int64), c_int64
)
pcc_gc_managed_pointer_index_enumerate = extern(
    "pcc_gc_managed_pointer_index_enumerate", (c_ptr, c_int64, c_int64), c_int64
)

_SHARD_COUNT: i64 = 32
_SHARD_STRIDE: i64 = 128
_SHARD_LOCK: i64 = 0
_SHARD_HEAD: i64 = 8
_SHARD_POOL: i64 = 16
_SHARD_POOL_COUNT: i64 = 24
# A primary-index record {slots, capacity, count, used}, owned by index_table.
# The record occupies bytes 32..63 and is not merged with the tracked list.
_SHARD_PRIMARY_INDEX: i64 = 32
_NODE_OBJECT: i64 = 0
_NODE_GC_REFS: i64 = 8
_NODE_REACHABLE: i64 = 16
_NODE_SHARD: i64 = 20
_NODE_PREV: i64 = 24
_NODE_NEXT: i64 = 32
_NODE_BYTES: i64 = 40
_POOL_LIMIT: i64 = 4096
_IMMORTAL: i64 = 1
_TRACKED: i64 = 2
# Node bit of a full collection in bounded stops
# (freestanding_gc_cycle_incremental.py): the node lives in that cycle's
# block, in no list, and is never recycled.
_FULL_VIEW: i64 = 64

pcc_gc_cycle_full_abort = extern("pcc_gc_cycle_full_abort", (), c_void)


@c_abi_export("pcc_gc_tracked_shard_address")
def _tracked_shard_address(index: i64) -> c_ptr:
    base = global_addr("pcc_gc_tracked_shards")
    alignment: i64 = (
        _SHARD_STRIDE - (ptr_diff(base, null()) & (_SHARD_STRIDE - 1))
    ) & (_SHARD_STRIDE - 1)
    return ptr_add(base, alignment + index * _SHARD_STRIDE)


@c_abi_export("pcc_gc_tracked_shard_index")
def _tracked_shard_index(obj: c_ptr) -> i64:
    # This only selects a lock/table; it is not evidence of managed-pointer
    # provenance and never permits a header read or bypasses index checks.
    bits: i64 = ptr_diff(obj, null())
    mixed: i64 = (
        logical_shift_right_i64(bits, 4)
        ^ logical_shift_right_i64(bits, 11)
        ^ logical_shift_right_i64(bits, 19)
    )
    return mixed & (_SHARD_COUNT - 1)


@c_abi_export("pcc_gc_tracked_primary_index_cells")
def _tracked_primary_index_cells(obj: c_ptr) -> c_ptr:
    """Primary-index record for an address, under its shard or all locks."""
    shard = _tracked_shard_address(_tracked_shard_index(obj))
    return ptr_add(shard, _SHARD_PRIMARY_INDEX)


@c_abi_export("pcc_gc_tracked_table_owned_by_current")
def _tracked_table_owned_by_current() -> i64:
    owner: i64 = atomic_load_i64(
        global_addr("pcc_gc_table_lock_owner_token"), 0, "acquire"
    )
    if owner == 0:
        return 0
    if owner == ptr_diff(pcc_current_native_thread_token(), null()):
        return 1
    return 0


@c_abi_export("pcc_gc_flag_only_tracking")
def _flag_only_tracking() -> i64:
    """Tracking is the header flag alone: flag mode with no nodes built.

    While pcc_gc_tracked_materialize's nodes exist (a stopped-world
    collection or gc-module snapshot on this thread), track and untrack keep
    them exact through the node path instead.
    """
    if atomic_load_i32(global_addr("pcc_gc_tracking_flag_mode"), 0, "acquire") == 0:
        return 0
    if atomic_load_i32(global_addr("pcc_gc_tracking_materialized"), 0, "acquire") != 0:
        return 0
    return 1


@c_abi_export("pcc_gc_tracked_shard_lock")
def _tracked_shard_lock(index: i64) -> None:
    shard = _tracked_shard_address(index)
    acquired: i64 = 0
    while acquired == 0:
        # Defensive raw-thread registration may park, so enter before taking
        # the word. A failed attempt holds nothing when exit/poll runs.
        pcc_thread_no_park_enter()
        if atomic_cas_i32(shard, _SHARD_LOCK, 0, 1, "acq_rel", "acquire") == 0:
            acquired = 1
        else:
            pcc_thread_no_park_exit()
            pcc_thread_safepoint()


@c_abi_export("pcc_gc_tracked_shard_unlock")
def _tracked_shard_unlock(index: i64) -> None:
    atomic_store_i32(_tracked_shard_address(index), _SHARD_LOCK, 0, "release")
    pcc_thread_no_park_exit()


@c_abi_export("pcc_gc_default_table_lock")
def pcc_gc_default_table_lock() -> None:
    if _tracked_table_owned_by_current() != 0:
        depth = global_addr("pcc_gc_table_lock_depth")
        store_i64(depth, 0, load_i64(depth, 0) + 1)
        return
    acquired: i64 = 0
    while acquired == 0:
        pcc_thread_no_park_enter()
        prefix: i64 = 0
        while prefix < _SHARD_COUNT:
            shard = _tracked_shard_address(prefix)
            if atomic_cas_i32(
                shard, _SHARD_LOCK, 0, 1, "acq_rel", "acquire"
            ) != 0:
                break
            prefix = prefix + 1
        if prefix == _SHARD_COUNT:
            acquired = 1
        else:
            while prefix > 0:
                prefix = prefix - 1
                atomic_store_i32(
                    _tracked_shard_address(prefix), _SHARD_LOCK, 0, "release"
                )
            pcc_thread_no_park_exit()
            pcc_thread_safepoint()
    # The shards' node lists become one list for the owner. Their free-node
    # pools stay where they are: the owner holds every shard lock and takes
    # from and returns to them directly (_tracked_node_pool_take/_recycle),
    # so lock and unlock no longer walk up to _POOL_LIMIT pooled nodes.
    merged = null()
    index: i64 = 0
    while index < _SHARD_COUNT:
        shard = _tracked_shard_address(index)
        head = load_ptr(shard, _SHARD_HEAD)
        store_ptr(shard, _SHARD_HEAD, null())
        if ptr_is_null(head) == 0:
            tail = head
            while ptr_is_null(load_ptr(tail, _NODE_NEXT)) == 0:
                tail = load_ptr(tail, _NODE_NEXT)
            store_ptr(tail, _NODE_NEXT, merged)
            if ptr_is_null(merged) == 0:
                store_ptr(merged, _NODE_PREV, tail)
            merged = head
        index = index + 1
    global_store_ptr("py_gc_head", merged)
    store_i64(global_addr("pcc_gc_table_lock_depth"), 0, 1)
    atomic_store_i64(
        global_addr("pcc_gc_table_lock_owner_token"), 0,
        ptr_diff(pcc_current_native_thread_token(), null()), "release",
    )


@c_abi_export("pcc_gc_default_table_unlock")
def pcc_gc_default_table_unlock() -> None:
    if _tracked_table_owned_by_current() == 0:
        pcc_platform_abort()
        return
    depth = global_addr("pcc_gc_table_lock_depth")
    nesting: i64 = load_i64(depth, 0)
    if nesting > 1:
        store_i64(depth, 0, nesting - 1)
        return
    if nesting != 1:
        pcc_platform_abort()
        return
    pcc_gc_default_drain_deferred_nodes()
    node = global_load_ptr("py_gc_head")
    global_store_ptr("py_gc_head", null())
    while ptr_is_null(node) == 0:
        following = load_ptr(node, _NODE_NEXT)
        index: i64 = load_i32(node, _NODE_SHARD)
        if index < 0 or index >= _SHARD_COUNT:
            pcc_platform_abort()
            return
        shard = _tracked_shard_address(index)
        head = load_ptr(shard, _SHARD_HEAD)
        store_ptr(node, _NODE_PREV, null())
        store_ptr(node, _NODE_NEXT, head)
        if ptr_is_null(head) == 0:
            store_ptr(head, _NODE_PREV, node)
        store_ptr(shard, _SHARD_HEAD, node)
        node = following
    store_i64(depth, 0, 0)
    atomic_store_i64(global_addr("pcc_gc_table_lock_owner_token"), 0, 0, "release")
    index = _SHARD_COUNT
    while index > 0:
        index = index - 1
        atomic_store_i32(
            _tracked_shard_address(index), _SHARD_LOCK, 0, "release"
        )
    pcc_thread_no_park_exit()


@c_abi_export("pcc_gc_default_table_release_held")
def pcc_gc_default_table_release_held() -> i64:
    """Drop every recursive table level before calling user code."""
    if _tracked_table_owned_by_current() == 0:
        return 0
    depth: i64 = load_i64(global_addr("pcc_gc_table_lock_depth"), 0)
    if depth <= 0:
        pcc_platform_abort()
        return 0
    released: i64 = 0
    while released < depth:
        pcc_gc_default_table_unlock()
        released = released + 1
    return depth


@c_abi_export("pcc_gc_default_table_reacquire_held")
def pcc_gc_default_table_reacquire_held(depth: i64) -> None:
    """Restore the exact recursive depth after the world is stopped again."""
    if _tracked_table_owned_by_current() != 0 or depth < 0:
        pcc_platform_abort()
        return
    acquired: i64 = 0
    while acquired < depth:
        pcc_gc_default_table_lock()
        acquired = acquired + 1


@c_abi_export("pcc_gc_default_unlink_tracked_node")
def pcc_gc_default_unlink_tracked_node(node: c_ptr) -> None:
    if ptr_is_null(node):
        return
    previous = load_ptr(node, _NODE_PREV)
    next_node = load_ptr(node, _NODE_NEXT)
    if ptr_is_null(previous) == 0:
        store_ptr(previous, _NODE_NEXT, next_node)
    elif _tracked_table_owned_by_current() != 0:
        global_store_ptr("py_gc_head", next_node)
    else:
        shard = _tracked_shard_address(load_i32(node, _NODE_SHARD))
        store_ptr(shard, _SHARD_HEAD, next_node)
    if ptr_is_null(next_node) == 0:
        store_ptr(next_node, _NODE_PREV, previous)
    store_ptr(node, _NODE_PREV, null())
    store_ptr(node, _NODE_NEXT, null())
    atomic_rmw_i32("sub", global_addr("py_gc_tracked_count"), 0, 1, "acq_rel")


@c_abi_export("pcc_gc_default_drain_deferred_nodes")
def pcc_gc_default_drain_deferred_nodes() -> None:
    node = global_load_ptr("pcc_gc_deferred_node_free_head")
    global_store_ptr("pcc_gc_deferred_node_free_head", null())
    while ptr_is_null(node) == 0:
        next_node = load_ptr(node, _NODE_NEXT)
        free(node)
        node = next_node


@c_abi_export("pcc_gc_tracked_node_pool_take")
def _tracked_node_pool_take(index: i64, merged: i64) -> c_ptr:
    """A free node from shard ``index``'s pool, or a new one.

    Pools stay in their shards: the table owner (``merged``) holds every
    shard lock, so it takes from the first non-empty pool from ``index``
    on instead of lock and unlock moving every pooled node between the
    shards and one merged list."""
    # Holding every shard excludes an in-flight reservation or drain.
    # A zero budget then rules out every donor in the merged scan.
    if merged != 0 and atomic_load_i32(
        global_addr("pcc_gc_tracked_node_pool_count"), 0, "acquire"
    ) == 0:
        return malloc(_NODE_BYTES)
    probe: i64 = 0
    while probe < _SHARD_COUNT:
        shard = _tracked_shard_address((index + probe) & (_SHARD_COUNT - 1))
        node = load_ptr(shard, _SHARD_POOL)
        if ptr_is_null(node) == 0:
            store_ptr(shard, _SHARD_POOL, load_ptr(node, _NODE_NEXT))
            store_i32(shard, _SHARD_POOL_COUNT, load_i32(shard, _SHARD_POOL_COUNT) - 1)
            atomic_rmw_i32(
                "sub", global_addr("pcc_gc_tracked_node_pool_count"), 0, 1, "acq_rel"
            )
            return node
        if merged == 0:
            probe = _SHARD_COUNT
        else:
            probe = probe + 1
    return malloc(_NODE_BYTES)


@c_abi_export("pcc_gc_tracked_node_recycle")
def _tracked_node_recycle(node: c_ptr) -> None:
    # One shared atomic budget preserves the existing total limit, rather
    # than multiplying the retained memory by the number of shards.
    count_slot = global_addr("pcc_gc_tracked_node_pool_count")
    count: i64 = atomic_load_i32(count_slot, 0, "acquire")
    reserved: i64 = 0
    while reserved == 0:
        if count >= _POOL_LIMIT:
            free(node)
            return
        observed: i64 = atomic_cas_i32(
            count_slot, 0, count, count + 1, "acq_rel", "acquire"
        )
        if observed == count:
            reserved = 1
        else:
            count = observed
    store_ptr(node, _NODE_OBJECT, null())
    store_ptr(node, _NODE_PREV, null())
    # The caller holds this node's shard lock, or every shard lock as the
    # table owner: either way the node returns to its own shard's pool.
    index: i64 = load_i32(node, _NODE_SHARD)
    if index < 0 or index >= _SHARD_COUNT:
        pcc_platform_abort()
        return
    shard = _tracked_shard_address(index)
    store_ptr(node, _NODE_NEXT, load_ptr(shard, _SHARD_POOL))
    store_ptr(shard, _SHARD_POOL, node)
    store_i32(shard, _SHARD_POOL_COUNT, load_i32(shard, _SHARD_POOL_COUNT) + 1)


@c_abi_export("pcc_gc_tracked_node_pool_cached_count")
def pcc_gc_tracked_node_pool_cached_count() -> i64:
    pcc_gc_default_table_lock()
    count: i64 = atomic_load_i32(
        global_addr("pcc_gc_tracked_node_pool_count"), 0, "acquire"
    )
    pcc_gc_default_table_unlock()
    return count


@c_abi_export("pcc_gc_tracked_node_pool_drain")
def pcc_gc_tracked_node_pool_drain() -> None:
    pcc_gc_default_table_lock()
    atomic_store_i32(global_addr("pcc_gc_tracked_node_pool_count"), 0, 0, "release")
    index: i64 = 0
    while index < _SHARD_COUNT:
        shard = _tracked_shard_address(index)
        node = load_ptr(shard, _SHARD_POOL)
        store_ptr(shard, _SHARD_POOL, null())
        store_i32(shard, _SHARD_POOL_COUNT, 0)
        while ptr_is_null(node) == 0:
            next_node = load_ptr(node, _NODE_NEXT)
            free(node)
            node = next_node
        index = index + 1
    pcc_gc_default_table_unlock()


@c_abi_export("pcc_gc_track_flags_if_mortal")
def _track_flags_if_mortal(obj: c_ptr, mask: i64) -> i64:
    # An immortal header no longer represents counted incoming edges.  It
    # must not re-enter the cycle census.  Reject it at the same atomic
    # transition that publishes TRACKED, rather than checking then ORing.
    previous: i64 = atomic_load_i32(obj, 12, "acquire")
    while (previous & _IMMORTAL) == 0:
        observed: i64 = atomic_cas_i32(obj, 12, previous, previous | mask, "acq_rel", "acquire")
        if observed == previous:
            return previous
        previous = observed
    return previous


# The first chunk of the only thread's young log, for py_gc_track and
# py_gc_untrack while pcc_counts_alone is 1: to find a thread's own word takes
# a call on some systems, and so a frame in each function that does. That
# there is a log says that the collector was fixed and collects by generation.
define_global_ptr_null("pcc_alone_young_log")
# The bit that pcc_gc_tracking_enter_flag_mode gives to new objects.
_YOUNG: i64 = 131072
# The only thread looks whether a collection is due when its log is as long as
# a multiple of 64 but for one: these are the low bits of such a length.
_ALONE_BATCH_LAST: i64 = 63


@c_abi_export("py_gc_track")
def py_gc_track(obj: c_ptr) -> None:
    if ptr_is_null(obj):
        return
    if is_tagged_int(obj):
        return
    if load_i32(global_addr("pcc_counts_alone"), 0) != 0:
        # What follows, for the only thread: the flag, the count and the log,
        # none of which another thread reads meanwhile.
        # pcc/proof/lone_tracking.py.
        log = global_load_ptr("pcc_alone_young_log")
        if ptr_is_null(log) == 0 and load_i32(global_addr("pcc_gc_tracking_materialized"), 0) == 0:
            chunk = load_ptr(log, _YOUNG_CHUNK_OWNER_CURRENT)
            used: i64 = load_i64(chunk, _YOUNG_CHUNK_USED)
            flags: i64 = load_i32(obj, 12)
            if ((flags & (_TRACKED | _IMMORTAL)) == 0 and used < _YOUNG_CHUNK_CAPACITY
                    and (used & _ALONE_BATCH_LAST) != _ALONE_BATCH_LAST):
                flags = flags | (_TRACKED | _YOUNG)
                store_i32(obj, 12, flags)
                tracked: i64 = load_i32(global_addr("py_gc_tracked_count"), 0) + 1
                store_i32(global_addr("py_gc_tracked_count"), 0, tracked)
                place = ptr_add(chunk, used * 8)
                store_ptr(place, _YOUNG_CHUNK_ITEMS, obj)
                used = used + 1
                store_i64(chunk, _YOUNG_CHUNK_USED, used)
                return
    _track_shared(obj)


@c_abi_export("pcc_gc_track_shared")
def _track_shared(obj: c_ptr) -> None:
    """py_gc_track, with other threads or where the quick way did nothing.

    A function of its own, so that the quick way needs no frame.
    """
    if load_i32(global_addr("pcc_counts_alone"), 0) != 0:
        # The next calls of the only thread find its log, if it has one.
        log = global_load_ptr("pcc_tls_young_log_chunk")
        global_store_ptr("pcc_alone_young_log", log)
        if ptr_is_null(log) == 0:
            used: i64 = load_i64(load_ptr(log, _YOUNG_CHUNK_OWNER_CURRENT), _YOUNG_CHUNK_USED)
            if (used & _ALONE_BATCH_LAST) == _ALONE_BATCH_LAST:
                _tracked_growth(load_i32(global_addr("py_gc_tracked_count"), 0))
    # An immutable image singleton has no edges or tracked heap cell.
    if ptr_eq(obj, global_addr("pcc_empty_tuple_storage")) != 0:
        return
    # The old shard entry admitted raw newcomers before touching the header.
    # Flag-only tracking needs that boundary too. An admitted caller's ID
    # lookup is TLS-only; a newcomer may wait for STW, so select the current
    # representation only AFTER it returns. No safepoint splits flag/count.
    # A thread with a young log has been admitted: this call gives it its
    # log, and its exit takes the log away before its ID.
    if ptr_is_null(global_load_ptr("pcc_tls_young_log_chunk")) != 0 and pcc_current_thread_id() == 0:
        pcc_platform_abort()
        return
    if _flag_only_tracking() != 0:
        # The successful CAS owns a fresh TRACKED transition.  Concurrent
        # immortalization makes any retry reject the object instead.
        previous: i64 = _track_flags_if_mortal(
            obj, _TRACKED | atomic_load_i32(global_addr("pcc_gc_tracking_young_bit"), 0, "acquire"),
        )
        if (previous & (_TRACKED | _IMMORTAL)) == 0:
            _tracked_count_note(1)
            if atomic_load_i32(global_addr("pcc_gc_tracking_young_bit"), 0, "acquire") != 0:
                _young_log_note(obj)
        return
    merged: i64 = _tracked_table_owned_by_current()
    index: i64 = _tracked_shard_index(obj)
    if merged == 0:
        _tracked_shard_lock(index)
        # First-allocation freeze can take every shard and enable flag mode
        # while this caller waits. Recheck under the acquired no-park lease:
        # publishing a permanent node now would outlive flag-only untrack.
        if _flag_only_tracking() != 0:
            previous: i64 = _track_flags_if_mortal(obj, _TRACKED)
            tracked: i64 = 0
            if (previous & (_TRACKED | _IMMORTAL)) == 0:
                tracked = atomic_rmw_i32(
                    "add", global_addr("py_gc_tracked_count"), 0, 1, "acq_rel"
                ) + 1
            _tracked_shard_unlock(index)
            if (previous & (_TRACKED | _IMMORTAL)) == 0:
                _tracked_growth(tracked)
            return
    # This lock owns TRACKED and membership, not color/pin/lifetime bits.
    # IMMORTAL is independently published by an atomic header writer.
    flags: i64 = atomic_load_i32(obj, 12, "acquire")
    if (flags & (_TRACKED | _IMMORTAL)) != 0:
        if merged == 0:
            _tracked_shard_unlock(index)
        return
    node = _tracked_node_pool_take(index, merged)
    if ptr_is_null(node):
        if merged == 0:
            _tracked_shard_unlock(index)
        return
    store_i32(node, _NODE_SHARD, index)
    inserted: i64 = py_gc_index_insert(obj, node)
    if inserted == 0:
        _tracked_node_recycle(node)
        atomic_rmw_i32("or", obj, 12, _TRACKED, "acq_rel")
        if merged == 0:
            _tracked_shard_unlock(index)
        return
    if inserted < 0:
        _tracked_node_recycle(node)
        if merged == 0:
            _tracked_shard_unlock(index)
        return
    store_ptr(node, _NODE_OBJECT, obj)
    store_i64(node, _NODE_GC_REFS, 0)
    store_i32(node, _NODE_REACHABLE, 0)
    store_ptr(node, _NODE_PREV, null())
    shard = _tracked_shard_address(index)
    if merged != 0:
        head = global_load_ptr("py_gc_head")
    else:
        head = load_ptr(shard, _SHARD_HEAD)
    store_ptr(node, _NODE_NEXT, head)
    if ptr_is_null(head) == 0:
        store_ptr(head, _NODE_PREV, node)
    if merged != 0:
        global_store_ptr("py_gc_head", node)
    else:
        store_ptr(shard, _SHARD_HEAD, node)
    tracked: i64 = atomic_rmw_i32(
        "add", global_addr("py_gc_tracked_count"), 0, 1, "acq_rel"
    ) + 1
    atomic_rmw_i32(
        "or", obj, 12,
        _TRACKED | atomic_load_i32(global_addr("pcc_gc_tracking_young_bit"), 0, "acquire"), "acq_rel",
    )
    if merged == 0:
        _tracked_shard_unlock(index)
    if atomic_load_i32(global_addr("pcc_gc_tracking_young_bit"), 0, "acquire") != 0:
        _young_log_note(obj)
    _tracked_growth(tracked)


# The young log of generational collection (fused collector). Each thread
# appends the containers it tracks to its own chunk; a young collection
# reads every chunk instead of walking the heap, so its cost follows the
# newcomers, not the heap. An entry is only a hint: the reader keeps it when
# the address is still a live object carrying both the tracked and young
# flags, and node insertion drops duplicates. Chunks are published once on
# pcc_gc_young_log_chunks. A thread-local word names the owner's first
# chunk, and the first chunk names the one being filled. Every reset keeps
# only each live owner's first chunk: a thread that once logged a long
# interval must not hold the chunks a thread started later needs, or the
# log stays incomplete and every young collection walks the whole heap.
# Exhaustion marks this log incomplete; the next already-requested young
# collection uses the exact object flags instead. Saturation itself must
# never request a collection.
# Packed retired blocks from freestanding_gc_cycle_incremental.
_HANDOVER_NEXT: i64 = 0
_HANDOVER_COUNT: i64 = 8
_HANDOVER_ITEMS: i64 = 16
_YOUNG_CHUNK_NEXT: i64 = 0
_YOUNG_CHUNK_USED: i64 = 8
_YOUNG_CHUNK_OWNER_NEXT: i64 = 16
_YOUNG_CHUNK_OWNER_FIRST: i64 = 24
_YOUNG_CHUNK_OWNER_RETIRED: i64 = 32
_YOUNG_CHUNK_OWNER_CURRENT: i64 = 40
_YOUNG_CHUNK_ITEMS: i64 = 48
_YOUNG_CHUNK_BYTES: i64 = 8192
_YOUNG_CHUNK_CAPACITY: i64 = 1018
# Process-wide, including exited carriers awaiting the next reset: 1 MiB, or
# room for a quarter as many hints as objects are tracked when that is more.
_YOUNG_LOG_MAX_CHUNKS: i64 = 128
define_thread_local_ptr_null("pcc_tls_young_log_chunk")
define_thread_local_i32("pcc_tls_young_log_unbuffered", 0)
# Whether this thread's collection is an automatic young one, and which: 1
# asks what was tracked since the last collection, 2 also what the last young
# ones kept, and 3 judges what a full collection handed over.
# _gc_maybe_auto_collect sets it around its pcc_gc_collect call, and the view
# built under that thread's stop (pcc_gc_tracked_materialize) reads it. It
# belongs to the requesting thread. As one process-wide word, a thread that
# had finished its young collection cleared it while another thread, which
# had set it too, still waited for its own stop; that collection then built
# a full view of every tracked object, all in one stop (eight threads
# allocating spent most of their time in about fifteen such stops, up to
# 0.4 s each). Other objects use pcc_gc_young_request_set/_requested: a
# direct reference to another object's thread-local symbol is not portable.
define_thread_local_i32("pcc_gc_cycle_young_request", 0)
pcc_allocator_granule_object_slot = extern("pcc_allocator_granule_object_slot", (c_ptr,), c_ptr)
_pcc_gc_granule_is_object_start = extern("pcc_gc_granule_is_object_start", (c_ptr,), c_int64)
_pcc_gc_managed_pointer_index_contains = extern(
    "pcc_gc_managed_pointer_index_contains", (c_ptr,), c_int64
)


@c_abi_export("pcc_gc_young_request_set")
def pcc_gc_young_request_set(value: i64) -> None:
    store_i32(global_addr("pcc_gc_cycle_young_request"), 0, value)


@c_abi_export("pcc_gc_young_requested")
def pcc_gc_young_requested() -> i64:
    return load_i32(global_addr("pcc_gc_cycle_young_request"), 0)


@c_abi_export("pcc_gc_young_log_pace_full")
def _young_log_pace_full() -> None:
    if atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") != 0:
        atomic_store_i32(global_addr("pcc_gc_full_slice_pending"), 0, 1, "release")
        atomic_store_i32(
            global_addr("pcc_gc_auto_step_pending"), 0, 1, "release"
        )


@c_abi_export("pcc_gc_young_log_allocate")
def _young_log_allocate() -> c_ptr:
    count = global_addr("pcc_gc_young_log_chunk_count")
    # A young collection that finds the log full walks the whole heap in its
    # stop. With a fixed limit that walk grows with the heap while the hints
    # that bring it about do not. With room for a quarter as many hints as
    # objects are tracked it meets fewer than four tracked objects for each
    # hint, at two bytes of log for each. pcc/proof/gc_incremental_cost.py.
    limit: i64 = atomic_load_i32(global_addr("py_gc_tracked_count"), 0, "acquire") // (4 * _YOUNG_CHUNK_CAPACITY) + 1
    if limit < _YOUNG_LOG_MAX_CHUNKS:
        limit = _YOUNG_LOG_MAX_CHUNKS
    used: i64 = atomic_load_i32(count, 0, "acquire")
    while used < limit:
        prior: i64 = atomic_cas_i32(count, 0, used, used + 1, "acq_rel", "acquire")
        if prior == used:
            chunk = malloc(_YOUNG_CHUNK_BYTES)
            if ptr_is_null(chunk):
                atomic_rmw_i32("sub", count, 0, 1, "acq_rel")
            return chunk
        used = prior
    return null()


@c_abi_export("pcc_gc_young_log_sweep")
def _young_log_sweep(first: c_ptr) -> i64:
    """Drop what the only thread logged about objects that are gone. Return 1
    when that was at least half of it, so that looking pays for itself.

    Temporary objects come and go while the tracked population stays, so no
    collection is due and only their entries pile up. No other thread runs, so
    a cell stays mapped while it is looked at. pcc/proof/swept_log.py: the
    entries of all other objects stay, in order, and there is room again."""
    young: i64 = atomic_load_i32(global_addr("pcc_gc_tracking_young_bit"), 0, "acquire")
    wanted: i64 = _TRACKED | young
    entries: i64 = 0
    stay: i64 = 0
    target = first
    kept: i64 = 0
    chunk = first
    while ptr_is_null(chunk) == 0:
        used: i64 = load_i64(chunk, _YOUNG_CHUNK_USED)
        entries = entries + used
        index: i64 = 0
        while index < used:
            obj = load_ptr(chunk, _YOUNG_CHUNK_ITEMS + index * 8)
            index = index + 1
            if _pcc_gc_granule_is_object_start(obj) == 1:
                if (load_i32(obj, 12) & wanted) != wanted:
                    continue
            elif ptr_is_null(pcc_allocator_granule_object_slot(obj)) == 0:
                # A cell without an object. What lives outside the cells
                # stays: its memory may be gone.
                continue
            if kept == _YOUNG_CHUNK_CAPACITY:
                store_i64(target, _YOUNG_CHUNK_USED, kept)
                target = load_ptr(target, _YOUNG_CHUNK_OWNER_NEXT)
                kept = 0
            store_ptr(target, _YOUNG_CHUNK_ITEMS + kept * 8, obj)
            kept = kept + 1
            stay = stay + 1
        chunk = load_ptr(chunk, _YOUNG_CHUNK_OWNER_NEXT)
    store_i64(target, _YOUNG_CHUNK_USED, kept)
    store_ptr(first, _YOUNG_CHUNK_OWNER_CURRENT, target)
    chunk = load_ptr(target, _YOUNG_CHUNK_OWNER_NEXT)
    while ptr_is_null(chunk) == 0:
        store_i64(chunk, _YOUNG_CHUNK_USED, 0)
        chunk = load_ptr(chunk, _YOUNG_CHUNK_OWNER_NEXT)
    return 1 if stay * 2 <= entries else 0


@c_abi_export("pcc_gc_young_log_note")
def _young_log_note(obj: c_ptr) -> None:
    first = global_load_ptr("pcc_tls_young_log_chunk")
    chunk = first
    if ptr_is_null(first) == 0:
        # A reset points the first chunk back at itself, empty.
        chunk = load_ptr(first, _YOUNG_CHUNK_OWNER_CURRENT)
        used: i64 = load_i64(chunk, _YOUNG_CHUNK_USED)
        if used < _YOUNG_CHUNK_CAPACITY:
            store_ptr(chunk, _YOUNG_CHUNK_ITEMS + used * 8, obj)
            store_i64(chunk, _YOUNG_CHUNK_USED, used + 1)
            return
        _young_log_pace_full()
        following = load_ptr(chunk, _YOUNG_CHUNK_OWNER_NEXT)
        if ptr_is_null(following) == 0:
            # The thread fills its chain in order: the next chunk is empty.
            store_ptr(first, _YOUNG_CHUNK_OWNER_CURRENT, following)
            store_ptr(following, _YOUNG_CHUNK_ITEMS, obj)
            store_i64(following, _YOUNG_CHUNK_USED, 1)
            return
    fresh = _young_log_allocate()
    if ptr_is_null(fresh):
        if (ptr_is_null(first) == 0 and load_i32(global_addr("pcc_counts_alone"), 0) != 0
                and atomic_load_i32(global_addr("pcc_gc_young_log_lost"), 0, "acquire") == 0
                and _young_log_sweep(first) != 0):
            _young_log_note(obj)
            return
        atomic_store_i32(global_addr("pcc_gc_young_log_lost"), 0, 1, "release")
        if ptr_is_null(chunk) == 0:
            # The incomplete log will not be consulted. Reuse this chunk so
            # an already-active full cycle still gets paced once per batch.
            store_ptr(chunk, _YOUNG_CHUNK_ITEMS, obj)
            store_i64(chunk, _YOUNG_CHUNK_USED, 1)
        else:
            ticks = global_addr("pcc_tls_young_log_unbuffered")
            used = load_i32(ticks, 0) + 1
            if used >= _YOUNG_CHUNK_CAPACITY:
                _young_log_pace_full()
                used = 0
            store_i32(ticks, 0, used)
        return
    store_ptr(fresh, _YOUNG_CHUNK_ITEMS, obj)
    store_i64(fresh, _YOUNG_CHUNK_USED, 1)
    store_ptr(fresh, _YOUNG_CHUNK_OWNER_NEXT, null())
    store_i32(fresh, _YOUNG_CHUNK_OWNER_RETIRED, 0)
    if ptr_is_null(first) == 0:
        store_ptr(fresh, _YOUNG_CHUNK_OWNER_FIRST, first)
        store_ptr(chunk, _YOUNG_CHUNK_OWNER_NEXT, fresh)
        store_ptr(first, _YOUNG_CHUNK_OWNER_CURRENT, fresh)
    else:
        store_ptr(fresh, _YOUNG_CHUNK_OWNER_FIRST, fresh)
        store_ptr(fresh, _YOUNG_CHUNK_OWNER_CURRENT, fresh)
    head_slot = global_addr("pcc_gc_young_log_chunks")
    head: i64 = atomic_load_i64(head_slot, 0, "acquire")
    published: i64 = 0
    while published == 0:
        store_i64(fresh, _YOUNG_CHUNK_NEXT, head)
        observed: i64 = atomic_cas_i64(
            head_slot, 0, head, ptr_diff(fresh, null()), "acq_rel", "acquire"
        )
        if observed == head:
            published = 1
        else:
            head = observed
    if ptr_is_null(first) != 0:
        global_store_ptr("pcc_tls_young_log_chunk", fresh)


# An untracked object's hint is dead weight: a young collection would test
# its liveness and skip it. Short-lived temporaries (a fresh default, an
# iterator, a bound method) are untracked soon after they were logged while
# net tracked growth stays flat and requests no collection, so their hints
# filled the log to its cap. The untracking thread drops the object's hint
# when it is among the last entries of its own current chunk. Order carries
# no meaning in the log, so the last entry takes the hint's place.
_YOUNG_LOG_FORGET_WINDOW: i64 = 4


@c_abi_export("pcc_gc_young_log_forget")
def _young_log_forget(obj: c_ptr) -> None:
    first = global_load_ptr("pcc_tls_young_log_chunk")
    if ptr_is_null(first) != 0:
        return
    chunk = load_ptr(first, _YOUNG_CHUNK_OWNER_CURRENT)
    used: i64 = load_i64(chunk, _YOUNG_CHUNK_USED)
    index: i64 = used - 1
    stop: i64 = used - _YOUNG_LOG_FORGET_WINDOW
    while index >= 0 and index >= stop:
        if ptr_eq(load_ptr(chunk, _YOUNG_CHUNK_ITEMS + index * 8), obj) != 0:
            last = load_ptr(chunk, _YOUNG_CHUNK_ITEMS + (used - 1) * 8)
            store_ptr(chunk, _YOUNG_CHUNK_ITEMS + index * 8, last)
            store_i64(chunk, _YOUNG_CHUNK_USED, used - 1)
            return
        index = index - 1


@c_abi_export("pcc_gc_young_log_thread_exit")
def _young_log_thread_exit() -> None:
    chunk = global_load_ptr("pcc_tls_young_log_chunk")
    global_store_ptr("pcc_tls_young_log_chunk", null())
    global_store_ptr("pcc_alone_young_log", null())
    store_i32(global_addr("pcc_tls_young_log_unbuffered"), 0, 0)
    if ptr_is_null(chunk) == 0:
        first = load_ptr(chunk, _YOUNG_CHUNK_OWNER_FIRST)
        # Keep all entries discoverable until the stopped-world reset.
        # This is the retiring owner's last access to its chain.
        atomic_store_i32(first, _YOUNG_CHUNK_OWNER_RETIRED, 1, "release")


@c_abi_export("pcc_gc_young_log_collect")
def _young_log_collect(out: c_ptr, capacity: i64, required: i64) -> i64:
    """Stopped world: the logged objects that are still live with every bit
    of ``required``. Counts with a zero capacity, as the enumerations do."""
    return _visit_young_log(out, capacity, required, 0)


@c_abi_export("pcc_gc_visit_young_log")
def _visit_young_log(out, capacity: i64, required: i64, build_view: i64) -> i64:
    total: i64 = 0
    chunk = int_to_ptr(atomic_load_i64(global_addr("pcc_gc_young_log_chunks"), 0, "acquire"))
    while ptr_is_null(chunk) == 0:
        total = _collect_logged_items(
            ptr_add(chunk, _YOUNG_CHUNK_ITEMS), load_i64(chunk, _YOUNG_CHUNK_USED),
            out, total, capacity, required, build_view,
        )
        if total < 0:
            return -1
        chunk = load_ptr(chunk, _YOUNG_CHUNK_NEXT)
    block = global_load_ptr("pcc_gc_young_handover_blocks")
    if atomic_load_i32(global_addr("pcc_gc_full_handover_active"), 0, "acquire") != 0:
        # Part of a piece: judged alone it would keep garbage of the rest.
        block = null()
    while ptr_is_null(block) == 0:
        total = _collect_logged_items(
            ptr_add(block, _HANDOVER_ITEMS), load_i64(block, _HANDOVER_COUNT),
            out, total, capacity, required, build_view,
        )
        if total < 0:
            return -1
        block = load_ptr(block, _HANDOVER_NEXT)
    return total


@c_abi_export("pcc_gc_collect_logged_items")
def _collect_logged_items(
    items, used: i64, out, total: i64, capacity: i64, required: i64, build_view: i64,
) -> i64:
    index: i64 = 0
    while index < used:
        obj = load_ptr(items, index * 8)
        live: i64 = 0
        if _pcc_gc_granule_is_object_start(obj) == 1:
            live = 1
        elif _pcc_gc_managed_pointer_index_contains(obj) != 0:
            live = 1
        if live != 0 and (load_i32(obj, 12) & required) == required:
            if build_view != 0:
                inserted: i64 = _materialize_one(obj)
                if inserted < 0:
                    return -1
                total = total + inserted
            else:
                if total < capacity:
                    store_ptr(out, total * 8, obj)
                total = total + 1
        index = index + 1
    return total


# The middle generation: blocks of the addresses of what young collections
# kept, laid out as handover blocks are. No reference is held. A middle
# collection asks each address again, and a full one makes all of them old.
_MIDDLE_BLOCK_BYTES: i64 = 8192
_MIDDLE_BLOCK_CAPACITY: i64 = 1022


@c_abi_export("pcc_gc_middle_note")
def _middle_note(obj: c_ptr) -> None:
    """Stopped world: a young collection kept this object."""
    block = global_load_ptr("pcc_gc_middle_blocks")
    used: i64 = 0
    if ptr_is_null(block) == 0:
        used = load_i64(block, _HANDOVER_COUNT)
    if ptr_is_null(block) != 0 or used >= _MIDDLE_BLOCK_CAPACITY:
        fresh = malloc(_MIDDLE_BLOCK_BYTES)
        if ptr_is_null(fresh) != 0:
            # The object is old at once: the next full collection asks it.
            return
        store_ptr(fresh, _HANDOVER_NEXT, block)
        global_store_ptr("pcc_gc_middle_blocks", fresh)
        block = fresh
        used = 0
    store_ptr(block, _HANDOVER_ITEMS + used * 8, obj)
    store_i64(block, _HANDOVER_COUNT, used + 1)


@c_abi_export("pcc_gc_middle_drop")
def pcc_gc_middle_drop() -> None:
    """Stopped world: a full collection begins, which looks at all of them."""
    block = global_load_ptr("pcc_gc_middle_blocks")
    global_store_ptr("pcc_gc_middle_blocks", null())
    while ptr_is_null(block) == 0:
        following = load_ptr(block, _HANDOVER_NEXT)
        free(block)
        block = following


@c_abi_export("pcc_gc_middle_rejoin")
def _middle_rejoin(young: i64, build_view: i64) -> i64:
    """Stopped world, no full collection: what the last young collections
    kept is young once more, as far as it still lives and is tracked. Give it
    nodes for ``build_view``, and return their number or -1."""
    total: i64 = 0
    block = global_load_ptr("pcc_gc_middle_blocks")
    global_store_ptr("pcc_gc_middle_blocks", null())
    while ptr_is_null(block) == 0:
        used: i64 = load_i64(block, _HANDOVER_COUNT)
        index: i64 = 0
        while index < used:
            obj = load_ptr(block, _HANDOVER_ITEMS + index * 8)
            live: i64 = 0
            if _pcc_gc_granule_is_object_start(obj) == 1:
                live = 1
            elif _pcc_gc_managed_pointer_index_contains(obj) != 0:
                live = 1
            if live != 0 and (load_i32(obj, 12) & _TRACKED) != 0:
                atomic_rmw_i32("or", obj, 12, young, "acq_rel")
                if build_view != 0 and total >= 0:
                    inserted: i64 = _materialize_one(obj)
                    if inserted < 0:
                        # Young without an entry in the log: the flags tell
                        # the next young collection.
                        atomic_store_i32(global_addr("pcc_gc_young_log_lost"), 0, 1, "release")
                        total = -1
                    else:
                        total = total + inserted
            index = index + 1
        following = load_ptr(block, _HANDOVER_NEXT)
        free(block)
        block = following
    return total


@c_abi_export("pcc_gc_young_log_reset")
def _young_log_reset() -> None:
    """Stopped world: clear active chains and free retired carrier chains."""
    block = null()
    if atomic_load_i32(global_addr("pcc_gc_full_handover_active"), 0, "acquire") == 0:
        block = global_load_ptr("pcc_gc_young_handover_blocks")
        global_store_ptr("pcc_gc_young_handover_blocks", null())
    while ptr_is_null(block) == 0:
        following = load_ptr(block, _HANDOVER_NEXT)
        free(block)
        block = following
    link = global_addr("pcc_gc_young_log_chunks")
    chunk = load_ptr(link, 0)
    while ptr_is_null(chunk) == 0:
        following = load_ptr(chunk, _YOUNG_CHUNK_NEXT)
        first = load_ptr(chunk, _YOUNG_CHUNK_OWNER_FIRST)
        # New chunks were pushed at the head. Every later chunk of a chain
        # is visited before its first chunk, which owns the retirement word.
        # A retired carrier's chain goes, and of a live owner's chain every
        # chunk after the first: the owner names only its first chunk, and
        # takes fresh ones when that fills again.
        if (atomic_load_i32(first, _YOUNG_CHUNK_OWNER_RETIRED, "acquire") != 0
                or ptr_eq(chunk, first) == 0):
            store_ptr(link, 0, following)
            free(chunk)
            atomic_rmw_i32("sub", global_addr("pcc_gc_young_log_chunk_count"), 0, 1, "acq_rel")
        else:
            store_i64(chunk, _YOUNG_CHUNK_USED, 0)
            store_ptr(chunk, _YOUNG_CHUNK_OWNER_NEXT, null())
            store_ptr(chunk, _YOUNG_CHUNK_OWNER_CURRENT, chunk)
            link = ptr_add(chunk, _YOUNG_CHUNK_NEXT)
        chunk = following
    atomic_store_i32(global_addr("pcc_gc_young_log_lost"), 0, 0, "release")


# Flag-only tracking counted every track and untrack on the one shared
# word py_gc_tracked_count: with four carriers that line moved between cores
# about 76 times a request (py_gc_track/py_gc_untrack cost ten times their
# one-carrier time). Each thread now keeps its changes in this word and
# publishes them 64 at a time; pcc_gc_tracked_count_flush publishes the
# caller's remainder before an exact read and at thread exit.
define_thread_local_i32("pcc_tls_tracked_delta", 0)

@c_abi_export("pcc_gc_tracked_count_note")
def _tracked_count_note(change: i64) -> None:
    slot = global_addr("pcc_tls_tracked_delta")
    pending: i64 = load_i32(slot, 0) + change
    if pending < 64 and pending > -64:
        store_i32(slot, 0, pending)
        return
    store_i32(slot, 0, 0)
    total: i64 = atomic_rmw_i32(
        "add", global_addr("py_gc_tracked_count"), 0, pending, "acq_rel"
    ) + pending
    if pending > 0:
        _tracked_growth(total)


@c_abi_export("pcc_gc_tracked_count_flush")
def pcc_gc_tracked_count_flush() -> None:
    """Publish this thread's pending tracked-count changes."""
    slot = global_addr("pcc_tls_tracked_delta")
    pending: i64 = load_i32(slot, 0)
    if pending != 0:
        store_i32(slot, 0, 0)
        atomic_rmw_i32("add", global_addr("py_gc_tracked_count"), 0, pending, "acq_rel")


@c_abi_export("pcc_gc_tracked_growth")
def _tracked_growth(tracked: i64) -> None:
    # Phase 1 retains the exact shared count and the existing growth trigger.
    # The cycle collector is scheduled by tracked-object growth.
    threshold: i64 = atomic_load_i32(global_addr("py_gc_threshold0"), 0, "acquire")
    if threshold <= 0 or atomic_load_i32(global_addr("py_gc_enabled"), 0, "acquire") == 0:
        return
    live: i64 = atomic_load_i64(
        global_addr("pcc_gc_tracked_after_collect"), 0, "relaxed"
    )
    if tracked < live and atomic_load_i32(global_addr("pcc_gc_tracking_young_bit"), 0, "acquire") != 0:
        # CPython's count of new objects falls with each one that dies, but not
        # below zero. Counting on from the old level would let garbage wait
        # until the program has made as many objects again as it dropped.
        atomic_store_i64(
            global_addr("pcc_gc_tracked_after_collect"), 0, tracked, "relaxed"
        )
        return
    growth: i64 = threshold
    if live > growth and atomic_load_i32(global_addr("pcc_gc_tracking_young_bit"), 0, "acquire") == 0:
        # Without generations every collection walks the heap: wait for it
        # to double. A young collection examines only the newcomers.
        growth = live
    if tracked - live >= growth:
        atomic_store_i32(
            global_addr("pcc_gc_auto_step_pending"), 0, 1, "release"
        )


@c_abi_export("py_gc_untrack")
def py_gc_untrack(obj: c_ptr) -> None:
    if ptr_is_null(obj):
        return
    if is_tagged_int(obj):
        return
    if load_i32(global_addr("pcc_counts_alone"), 0) != 0:
        # As in py_gc_track.
        log = global_load_ptr("pcc_alone_young_log")
        if (ptr_is_null(log) == 0 and load_i32(global_addr("pcc_gc_tracking_materialized"), 0) == 0
                and load_i32(global_addr("pcc_gc_full_view_active"), 0) == 0):
            flags: i64 = load_i32(obj, 12)
            if (flags & _TRACKED) == 0:
                return
            if (flags & _YOUNG) != 0:
                # Most objects that die young are the last that was logged, or
                # the last but one where a new one takes the place of an old
                # one. _young_log_forget has the others.
                chunk = load_ptr(log, _YOUNG_CHUNK_OWNER_CURRENT)
                used: i64 = load_i64(chunk, _YOUNG_CHUNK_USED)
                end = ptr_add(chunk, used * 8)
                last = null()
                if used >= 2:
                    last = load_ptr(end, _YOUNG_CHUNK_ITEMS - 8)
                if ptr_eq(last, obj) == 0:
                    if ptr_is_null(last) != 0 or ptr_eq(load_ptr(end, _YOUNG_CHUNK_ITEMS - 16), obj) == 0:
                        _untrack_shared(obj)
                        return
                    store_ptr(end, _YOUNG_CHUNK_ITEMS - 16, last)
                used = used - 1
                store_i64(chunk, _YOUNG_CHUNK_USED, used)
            flags = flags - _TRACKED
            store_i32(obj, 12, flags)
            tracked: i64 = load_i32(global_addr("py_gc_tracked_count"), 0) - 1
            store_i32(global_addr("py_gc_tracked_count"), 0, tracked)
            return
    _untrack_shared(obj)


@c_abi_export("pcc_gc_untrack_shared")
def _untrack_shared(obj: c_ptr) -> None:
    """py_gc_untrack, as _track_shared is to py_gc_track."""
    # An immutable image singleton has no edges or tracked heap cell.
    if ptr_eq(obj, global_addr("pcc_empty_tuple_storage")) != 0:
        return
    # Admission can wait across materialization/dematerialization. Never
    # retain a representation decision made before that wait. A young log
    # says that this thread was admitted, as in py_gc_track.
    if ptr_is_null(global_load_ptr("pcc_tls_young_log_chunk")) != 0 and pcc_current_thread_id() == 0:
        pcc_platform_abort()
        return
    # While a full collection in bounded stops has its nodes in the index,
    # the object may own one: take the node path, with the world running.
    if (_flag_only_tracking() != 0
            and atomic_load_i32(global_addr("pcc_gc_full_view_active"), 0, "acquire") == 0):
        previous: i64 = atomic_rmw_i32("and", obj, 12, ~_TRACKED, "acq_rel")
        if (previous & _TRACKED) != 0:
            _tracked_count_note(-1)
            young: i64 = atomic_load_i32(global_addr("pcc_gc_tracking_young_bit"), 0, "acquire")
            if young != 0 and (previous & young) != 0:
                _young_log_forget(obj)
        return
    merged: i64 = _tracked_table_owned_by_current()
    index: i64 = _tracked_shard_index(obj)
    if merged == 0:
        _tracked_shard_lock(index)
        # A first freeze may have removed this object's node while we waited.
        # The flag/count transition still belongs to this call exactly once.
        if (_flag_only_tracking() != 0
                and atomic_load_i32(global_addr("pcc_gc_full_view_active"), 0, "acquire") == 0):
            previous: i64 = atomic_rmw_i32("and", obj, 12, ~_TRACKED, "acq_rel")
            if (previous & _TRACKED) != 0:
                atomic_rmw_i32("sub", global_addr("py_gc_tracked_count"), 0, 1, "acq_rel")
            _tracked_shard_unlock(index)
            return
    flags: i64 = load_i32(obj, 12)
    if (flags & _TRACKED) == 0:
        if merged == 0:
            _tracked_shard_unlock(index)
        return
    node = py_gc_index_remove(obj)
    if ptr_is_null(node) != 0:
        # A young view holds nodes for young objects only, and the view of
        # a full collection in bounded stops none for the objects tracked
        # since its build: this tracked object is outside, and unlinking a
        # node is what counts.
        outside: i64 = load_i32(global_addr("pcc_gc_tracking_young_view"), 0)
        if _flag_only_tracking() != 0:
            outside = 1
        if outside != 0:
            atomic_rmw_i32("sub", global_addr("py_gc_tracked_count"), 0, 1, "acq_rel")
    elif (atomic_load_i32(node, _NODE_REACHABLE, "acquire") & _FULL_VIEW) != 0:
        # The node stays in its cycle's block. The collector may read its
        # identity and set other phase bits outside this shard.
        atomic_store_i64(node, _NODE_OBJECT, 0, "release")
        atomic_rmw_i32("sub", global_addr("py_gc_tracked_count"), 0, 1, "acq_rel")
    else:
        pcc_gc_default_unlink_tracked_node(node)
        if merged != 0:
            store_ptr(node, _NODE_OBJECT, null())
            store_ptr(node, _NODE_PREV, null())
            deferred = global_load_ptr("pcc_gc_deferred_node_free_head")
            store_ptr(node, _NODE_NEXT, deferred)
            global_store_ptr("pcc_gc_deferred_node_free_head", node)
        else:
            _tracked_node_recycle(node)
    atomic_rmw_i32("and", obj, 12, ~_TRACKED, "acq_rel")
    if merged == 0:
        _tracked_shard_unlock(index)


@c_abi_export("pcc_gc_young_kept_in_middle")
def _young_kept_in_middle() -> i64:
    """1 when the middle generation takes what this young collection keeps."""
    if atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") != 0:
        return 0
    return 1 if load_i32(global_addr("pcc_gc_cycle_young_request"), 0) == 1 else 0


@c_abi_export("pcc_gc_tracked_materialize")
def pcc_gc_tracked_materialize() -> i64:
    """Acquire a complete stopped-world tracked view, or borrow an outer one.

    The caller owns the stopped world and whole table. Return the actual
    node count, or -1 on failure (0 is also returned for ordinary tracking).
    A pre-existing view is borrowed without rebuilding its nodes. Callers
    record the pre-call flag/materialized state to distinguish an acquired
    empty view from a borrow; only an acquired view may be dematerialized.
    Neither construction nor rollback changes object flags or tracked count.
    """
    if atomic_load_i32(global_addr("pcc_gc_tracking_flag_mode"), 0, "acquire") == 0:
        return 0
    required: i64 = _TRACKED
    borrowed_young: i64 = 0
    outer_head = null()
    if atomic_load_i32(global_addr("pcc_gc_tracking_materialized"), 0, "acquire") != 0:
        if load_i32(global_addr("pcc_gc_tracking_young_view"), 0) == 0:
            count: i64 = 0
            node = global_load_ptr("py_gc_head")
            while ptr_is_null(node) == 0:
                count = count + 1
                node = load_ptr(node, _NODE_NEXT)
            return count
        # A borrower needs every tracked object (a gc-module snapshot from a
        # finalizer of a young collection): complete the young view in
        # place. Objects that already have a node are skipped below.
        borrowed_young = 1
        outer_head = global_load_ptr("py_gc_head")
    elif load_i32(global_addr("pcc_gc_cycle_young_request"), 0) != 0:
        # Admission outside the stop can race the beginning of a handover.
        # The view then leaves the incomplete piece out. After a lost log
        # the flags show its prefix too: any subset is safe to judge, and
        # the next full collection finds what this one keeps.
        young: i64 = atomic_load_i32(global_addr("pcc_gc_tracking_young_bit"), 0, "acquire")
        if young != 0:
            required = _TRACKED | young
            store_i32(global_addr("pcc_gc_tracking_young_view"), 0, 1)
    if required == _TRACKED and atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") != 0:
        # A complete view needs every tracked object as a node of its own:
        # a full collection in bounded stops gives up its nodes first.
        pcc_gc_cycle_full_abort()
    # While a full collection has its nodes in the index, the middle
    # generation stays as it is: an object can have one node only.
    middle: i64 = 0
    if (required != _TRACKED and load_i32(global_addr("pcc_gc_cycle_young_request"), 0) == 2
            and atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") == 0):
        middle = 1
    if (required != _TRACKED
            and atomic_load_i32(global_addr("pcc_gc_young_log_lost"), 0, "acquire") == 0):
        # The logged inputs are stable under this stop. Validate and index
        # once, without a count pass or an intermediate array of addresses.
        atomic_store_i32(global_addr("pcc_gc_tracking_materialized"), 0, 1, "release")
        if (load_i32(global_addr("pcc_gc_cycle_young_request"), 0) != 3
                and ptr_is_null(global_load_ptr("pcc_gc_young_handover_blocks")) != 0
                and atomic_load_i32(global_addr("pcc_gc_full_handover_active"), 0, "acquire") == 0):
            # Every object with the young flag is in the log now, or joins it.
            sieved: i64 = pcc_gc_young_sieve(middle, _young_kept_in_middle())
            if sieved >= -1:
                if sieved < 0:
                    _release_tracked_view(0, null(), 0)
                return sieved
        added: i64 = _visit_young_log(null(), 0, required, 1)
        if added >= 0 and middle != 0:
            kept: i64 = _middle_rejoin(required & ~_TRACKED, 1)
            added = -1 if kept < 0 else added + kept
        if added < 0:
            _release_tracked_view(0, null(), 0)
        return added
    if middle != 0:
        # The enumeration finds them by their flags.
        _middle_rejoin(required & ~_TRACKED, 0)
    small_cap: i64 = pcc_allocator_object_cells_enumerate(null(), 0, required)
    large_cap: i64 = pcc_gc_managed_pointer_index_enumerate(null(), 0, required)
    # Count/fill runs under STW. Reject invalid sizes or changed enumeration
    # rather than clamp away tracked objects and publish a partial snapshot.
    if small_cap < 0 or large_cap < 0:
        return -1
    if small_cap > 1152921504606846975 - large_cap:
        return -1
    capacity: i64 = small_cap + large_cap
    if capacity == 0:
        if borrowed_young != 0:
            store_i32(global_addr("pcc_gc_tracking_young_view"), 0, 0)
        atomic_store_i32(global_addr("pcc_gc_tracking_materialized"), 0, 1, "release")
        count_existing: i64 = 0
        node = global_load_ptr("py_gc_head")
        while ptr_is_null(node) == 0:
            count_existing = count_existing + 1
            node = load_ptr(node, _NODE_NEXT)
        return count_existing
    objects = malloc(capacity * 8)
    if ptr_is_null(objects):
        return -1
    small: i64 = pcc_allocator_object_cells_enumerate(objects, small_cap, required)
    if small != small_cap:
        free(objects)
        return -1
    large: i64 = pcc_gc_managed_pointer_index_enumerate(
        ptr_add(objects, small * 8), large_cap, required
    )
    if large != large_cap:
        free(objects)
        return -1
    atomic_store_i32(global_addr("pcc_gc_tracking_materialized"), 0, 1, "release")
    added: i64 = 0
    index: i64 = 0
    while index < small + large:
        obj = load_ptr(objects, index * 8)
        inserted: i64 = _materialize_one(obj)
        if inserted < 0:
            free(objects)
            _release_tracked_view(0, outer_head, borrowed_young)
            return -1
        added = added + inserted
        index = index + 1
    free(objects)
    if borrowed_young != 0:
        store_i32(global_addr("pcc_gc_tracking_young_view"), 0, 0)
    return added


@c_abi_export("pcc_gc_materialize_one")
def _materialize_one(obj: c_ptr) -> i64:
    shard: i64 = _tracked_shard_index(obj)
    node = _tracked_node_pool_take(shard, 1)
    if ptr_is_null(node):
        return -1
    store_i32(node, _NODE_SHARD, shard)
    inserted: i64 = py_gc_index_insert(obj, node)
    if inserted < 0:
        _tracked_node_recycle(node)
        return -1
    if inserted == 0:
        # The enumeration sources may overlap; the existing node already
        # represents this object, so a duplicate is not an allocation error.
        _tracked_node_recycle(node)
    else:
        store_ptr(node, _NODE_OBJECT, obj)
        store_i64(node, _NODE_GC_REFS, 0)
        store_i32(node, _NODE_REACHABLE, 0)
        store_ptr(node, _NODE_PREV, null())
        head = global_load_ptr("py_gc_head")
        store_ptr(node, _NODE_NEXT, head)
        if ptr_is_null(head) == 0:
            store_ptr(head, _NODE_PREV, node)
        global_store_ptr("py_gc_head", node)
        return 1
    return 0


@c_abi_export("pcc_gc_tracked_dematerialize")
def pcc_gc_tracked_dematerialize(acquired: i64) -> None:
    """Release only a successfully acquired view, preserving flags/count.

    Nodes of objects that died meanwhile were already unlinked by untrack.
    Their deferred storage remains owned by the outermost table unlock, not
    by this view: a collector can still hold those dead-node pointers.
    """
    if acquired > 0:
        _release_tracked_view(1, null(), 0)


@c_abi_export("pcc_gc_release_tracked_view")
def _release_tracked_view(commit_ages: i64, outer_head, borrowed_young: i64) -> None:
    """On failed widening, unlink only the prepended nodes and preserve the outer view."""
    if atomic_load_i32(global_addr("pcc_gc_tracking_materialized"), 0, "acquire") == 0:
        return
    young: i64 = atomic_load_i32(global_addr("pcc_gc_tracking_young_bit"), 0, "acquire")
    middle: i64 = 0
    if commit_ages != 0 and load_i32(global_addr("pcc_gc_tracking_young_view"), 0) != 0:
        middle = _young_kept_in_middle()
    node = global_load_ptr("py_gc_head")
    global_store_ptr("py_gc_head", outer_head)
    if ptr_is_null(outer_head) == 0:
        store_ptr(outer_head, _NODE_PREV, null())
    if commit_ages != 0 and load_i32(global_addr("pcc_gc_tracking_young_view"), 0) == 0:
        # Everything was looked at.
        pcc_gc_middle_drop()
    while ptr_eq(node, outer_head) == 0:
        next_node = load_ptr(node, _NODE_NEXT)
        obj = load_ptr(node, _NODE_OBJECT)
        if ptr_is_null(obj) == 0:
            py_gc_index_remove(obj)
            if commit_ages != 0 and young != 0:
                # Examined by this collection: no longer young.
                atomic_rmw_i32("and", obj, 12, ~young, "acq_rel")
                if middle != 0:
                    _middle_note(obj)
        _tracked_node_recycle(node)
        node = next_node
    if borrowed_young != 0:
        return
    store_i32(global_addr("pcc_gc_tracking_young_view"), 0, 0)
    if commit_ages != 0:
        _young_log_reset()
    atomic_store_i32(global_addr("pcc_gc_tracking_materialized"), 0, 0, "release")


@c_abi_export("pcc_gc_tracking_enter_flag_mode")
def pcc_gc_tracking_enter_flag_mode() -> None:
    """Switch once, when GC0 or a count-free nonmoving tracer is fixed.

    Objects tracked earlier (process images register before the collector
    is fixed) keep their flag but lose their nodes now, so no node outlives
    an object whose later death only clears the flag.
    """
    if atomic_load_i32(global_addr("pcc_gc_tracking_flag_mode"), 0, "acquire") != 0:
        return
    pcc_gc_default_table_lock()
    # Only the first exclusive owner may retire the old representation.
    # A caller that waited for all shards must recheck the publication.
    if atomic_load_i32(global_addr("pcc_gc_tracking_flag_mode"), 0, "acquire") != 0:
        pcc_gc_default_table_unlock()
        return
    atomic_store_i32(global_addr("pcc_gc_tracking_materialized"), 0, 1, "release")
    pcc_gc_tracked_dematerialize(1)
    # The fused collector collects by generation (131072: its young bit).
    atomic_store_i32(global_addr("pcc_gc_tracking_young_bit"), 0, 131072, "release")
    # Publish only after old nodes/index entries are gone and materialized is
    # clear. A fast reader's acquire must never see flag mode before teardown.
    atomic_store_i32(global_addr("pcc_gc_tracking_flag_mode"), 0, 1, "release")
    pcc_gc_default_table_unlock()
