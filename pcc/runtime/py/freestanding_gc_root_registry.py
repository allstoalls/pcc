"""Scheduler and suspended-continuation root registry ownership.

This strict module owns registry mutation and root-map metadata decoding.  The
mapped-root trace/rewrite walker remains in ``py_gc_backend.py`` until its
collector resolver can move as one slot-contract slice.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_cas_i32,
    atomic_cas_i64,
    atomic_load_i32,
    atomic_load_i64,
    atomic_store_i32,
    define_global_i32,
    define_global_ptr_null,
    define_thread_local_i32,
    define_thread_local_ptr_null,
    frame_address,
    free,
    gc_backend_current,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    store_i32,
    store_i64,
    store_ptr,
)


__pcc_freestanding__ = True



pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern(
    "pcc_py_gc_minor_graph_unlock", (), c_void
)
pcc_thread_exit_unregisters = extern("pcc_thread_exit_unregisters", (), c_int64)


# The scheduler-root list is changed only under this word, held for a few
# loads and stores and never across a safepoint, so no holder parks. The
# tracing collectors normally also hold the graph lock around each change.
# GC0 and admitted fixed GC4 NoRC handle writers use this word alone: their
# full GC walks stop the world, and introspection holds this word throughout.
# GC3's incremental cursor retains its graph protocol. Cold/non-running GC4
# callers do not gain fast admission from an existing thread ID. Freed nodes
# ([0] slot, [8] next, [16] previous, [24] this thread's cache link)
# are kept for reuse, up to 4096.
define_global_i32("pcc_py_gc_scheduler_root_spin", 0)
define_global_ptr_null("pcc_py_gc_scheduler_root_free_head")
define_global_i32("pcc_py_gc_scheduler_root_free_count", 0)
# A thread whose exit unregisters it (pcc_thread_start) keeps up to 64 of its
# unregistered nodes linked in the list with an empty slot and reuses them:
# every walker skips an empty slot, so a registration or an unregistration
# then writes only the node's slot word, without the list word every thread
# contended on (a closure's construction registered and unregistered two
# slot frames). pcc_gc_scheduler_root_tls_cache_drain unlinks them at exit.
define_thread_local_ptr_null("pcc_gc_scheduler_root_tls_cache")
define_thread_local_i32("pcc_gc_scheduler_root_tls_cache_count", 0)
# The handle of a slot the count-free collectors already root through the
# thread's conservative stack scan: its address, never linked or freed.
define_global_ptr_null("pcc_py_gc_scheduler_root_stack_handle")


# The continuation-root list is changed under this word, as the scheduler
# list is: a few loads and stores, never across a safepoint, so no holder
# parks. Once the collector is fixed without the provenance probe (container
# mode) its writers hold this word alone: every collector walks the list
# with the world stopped (root seeding and remark, GC0's cycle collection,
# GC4's relocation and remap) and introspection holds this word. Otherwise
# writers hold the graph lock around it, for GC3's incremental scan cursor.
define_global_i32("pcc_py_gc_continuation_root_spin", 0)
# A thread whose exit unregisters it (pcc_thread_start) keeps up to 64 of its
# unregistered continuation nodes linked and emptied (null frame map and
# slots, no roots), chained through [56], and reuses the first one whose
# capacity [36] fits the next registration, as it does scheduler nodes.
# py_obj_call_slots registers one node per call: the list word it took twice
# per call was what eight threads constructing objects waited on most. Every
# walker skips an emptied node, and only container-mode writers, which hold
# the list word alone, cache. pcc_gc_continuation_root_tls_cache_drain
# unlinks and frees them at exit.
define_thread_local_ptr_null("pcc_gc_continuation_root_tls_cache")
define_thread_local_i32("pcc_gc_continuation_root_tls_cache_count", 0)


@c_abi_export("pcc_gc_continuation_root_list_acquire")
def _continuation_root_spin_acquire() -> None:
    word = global_addr("pcc_py_gc_continuation_root_spin")
    while atomic_cas_i32(word, 0, 0, 1, "acq_rel", "acquire") != 0:
        while atomic_load_i32(word, 0, "relaxed") != 0:
            word = global_addr("pcc_py_gc_continuation_root_spin")


@c_abi_export("pcc_gc_continuation_root_list_release")
def _continuation_root_spin_release() -> None:
    atomic_store_i32(global_addr("pcc_py_gc_continuation_root_spin"), 0, 0, "release")


@c_abi_export("pcc_gc_continuation_root_writers_need_graph")
def _continuation_writers_need_graph() -> i64:
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        return 0
    return 1


@c_abi_export("pcc_gc_scheduler_root_list_acquire")
def _scheduler_root_spin_acquire() -> None:
    """Hold the list word around a change or a walk of the list."""
    word = global_addr("pcc_py_gc_scheduler_root_spin")
    while atomic_cas_i32(word, 0, 0, 1, "acq_rel", "acquire") != 0:
        while atomic_load_i32(word, 0, "relaxed") != 0:
            word = global_addr("pcc_py_gc_scheduler_root_spin")


@c_abi_export("pcc_gc_scheduler_root_list_release")
def _scheduler_root_spin_release() -> None:
    atomic_store_i32(global_addr("pcc_py_gc_scheduler_root_spin"), 0, 0, "release")


@c_abi_export("pcc_gc_scheduler_root_node_take")
def _scheduler_root_node_take(slot):
    """A cleared node for ``slot``, reused when one is free."""
    _scheduler_root_spin_acquire()
    node = global_load_ptr("pcc_py_gc_scheduler_root_free_head")
    if ptr_is_null(node) == 0:
        global_store_ptr("pcc_py_gc_scheduler_root_free_head", load_ptr(node, 8))
        store_i32(
            global_addr("pcc_py_gc_scheduler_root_free_count"),
            0,
            load_i32(global_addr("pcc_py_gc_scheduler_root_free_count"), 0) - 1,
        )
    _scheduler_root_spin_release()
    if ptr_is_null(node) != 0:
        node = malloc(32)
        if ptr_is_null(node) != 0:
            return node
    memset(node, 0, 32)
    store_ptr(node, 0, slot)
    return node


@c_abi_export("pcc_gc_scheduler_root_node_give")
def _scheduler_root_node_give(node) -> None:
    _scheduler_root_spin_acquire()
    count: i64 = load_i32(global_addr("pcc_py_gc_scheduler_root_free_count"), 0)
    if count < 4096:
        store_ptr(node, 8, global_load_ptr("pcc_py_gc_scheduler_root_free_head"))
        global_store_ptr("pcc_py_gc_scheduler_root_free_head", node)
        store_i32(global_addr("pcc_py_gc_scheduler_root_free_count"), 0, count + 1)
        node = null()
    _scheduler_root_spin_release()
    if ptr_is_null(node) == 0:
        free(node)


@c_abi_export("pcc_gc_cycle_requested_store_release")
def pcc_gc_cycle_requested_store_release(value: i64) -> None:
    slot = global_addr("pcc_gc_cycle_requested")
    # Every root registration and unregistration of every thread requests a
    # cycle; storing a value the word already holds made its line bounce
    # between carriers for nothing.
    if atomic_load_i32(slot, 0, "acquire") == value:
        return
    atomic_store_i32(slot, 0, value, "release")


@c_abi_export("pcc_gc_root_registry_note_mutation_locked")
def pcc_gc_root_registry_note_mutation_locked() -> None:
    slot = global_addr("pcc_gc_root_registry_revision")
    # GC0 and count-free GC4 scheduler handles, and in container mode the
    # continuation writers, change roots without the graph lock while frame
    # writers hold it. Preserve all of their invalidations.
    revision: i64 = atomic_load_i64(slot, 0, "acquire")
    while True:
        replacement: i64 = 1
        if revision == 9223372036854775807:
            replacement = 1
        else:
            replacement = revision + 1
        observed: i64 = atomic_cas_i64(
            slot, 0, revision, replacement, "acq_rel", "acquire"
        )
        if observed == revision:
            return
        revision = observed


@c_abi_export("pcc_gc_root_slot_count_from_map")
def pcc_gc_root_slot_count_from_map(frame_map) -> i64:
    if ptr_is_null(frame_map) != 0:
        return 0
    root_count: i64 = load_i32(frame_map, 0)
    if root_count == -2147483648:
        return 0
    if root_count < 0:
        root_count = 0 - root_count
    if root_count <= 0 or root_count > 100000:
        return 0
    return root_count


@c_abi_export("pcc_gc_root_map_is_borrowed")
def pcc_gc_root_map_is_borrowed(frame_map) -> i64:
    if ptr_is_null(frame_map) != 0:
        return 0
    if load_i32(frame_map, 0) < 0:
        return 1
    return 0


@c_abi_export("pcc_gc_scheduler_root_link_locked")
def pcc_gc_scheduler_root_link_locked(node) -> None:
    if ptr_is_null(node) != 0:
        return
    _scheduler_root_spin_acquire()
    _scheduler_root_link(node)
    _scheduler_root_spin_release()


@c_abi_export("pcc_gc_scheduler_root_link_held")
def _scheduler_root_link(node) -> None:
    head = global_load_ptr("pcc_gc_scheduler_root_head")
    store_ptr(node, 8, head)
    store_ptr(node, 16, null())
    if ptr_is_null(head) == 0:
        store_ptr(head, 16, node)
    global_store_ptr("pcc_gc_scheduler_root_head", node)
    pcc_gc_root_registry_note_mutation_locked()


@c_abi_export("pcc_gc_scheduler_root_unlink_locked")
def pcc_gc_scheduler_root_unlink_locked(node) -> i64:
    if ptr_is_null(node) != 0:
        return 0
    _scheduler_root_spin_acquire()
    unlinked: i64 = _scheduler_root_unlink(node)
    _scheduler_root_spin_release()
    return unlinked


@c_abi_export("pcc_gc_scheduler_root_unlink_held")
def _scheduler_root_unlink(node) -> i64:
    previous = load_ptr(node, 16)
    next_node = load_ptr(node, 8)
    if ptr_eq(
        global_load_ptr("pcc_gc_backend3_scheduler_root_scan_cursor"),
        node,
    ) != 0:
        global_store_ptr(
            "pcc_gc_backend3_scheduler_root_scan_cursor", next_node
        )
        store_i64(
            global_addr("pcc_gc_backend3_scheduler_root_scan_slot"), 0, 0
        )
    if ptr_is_null(previous) == 0:
        store_ptr(previous, 8, next_node)
    elif ptr_eq(global_load_ptr("pcc_gc_scheduler_root_head"), node) != 0:
        global_store_ptr("pcc_gc_scheduler_root_head", next_node)
    else:
        cursor_previous = null()
        cursor = global_load_ptr("pcc_gc_scheduler_root_head")
        while ptr_is_null(cursor) == 0 and ptr_eq(cursor, node) == 0:
            cursor_previous = cursor
            cursor = load_ptr(cursor, 8)
        if ptr_is_null(cursor) != 0:
            return 0
        if ptr_is_null(cursor_previous) != 0:
            global_store_ptr("pcc_gc_scheduler_root_head", next_node)
        else:
            store_ptr(cursor_previous, 8, next_node)
    if ptr_is_null(next_node) == 0:
        store_ptr(next_node, 16, previous)
    store_ptr(node, 8, null())
    store_ptr(node, 16, null())
    pcc_gc_root_registry_note_mutation_locked()
    return 1


@c_abi_export("pcc_gc_scheduler_root_register_handle")
def pcc_gc_scheduler_root_register_handle(slot) -> c_ptr:
    if ptr_is_null(slot) != 0:
        return null()
    cached = global_load_ptr("pcc_gc_scheduler_root_tls_cache")
    if ptr_is_null(cached) == 0:
        # Still linked with an empty slot: publishing the slot registers
        # it. Every walker of this list stops the world or holds the list
        # word, and no poll separates the pop from the store.
        global_store_ptr("pcc_gc_scheduler_root_tls_cache", load_ptr(cached, 24))
        store_i32(
            global_addr("pcc_gc_scheduler_root_tls_cache_count"), 0,
            load_i32(global_addr("pcc_gc_scheduler_root_tls_cache_count"), 0) - 1,
        )
        store_ptr(cached, 24, null())
        store_ptr(cached, 0, slot)
        pcc_gc_cycle_requested_store_release(1)
        return cached
    # Reuse and publish under one list acquisition. Splitting these two
    # tiny changes made the one global word bounce between carriers twice
    # per registration even though no allocation was needed.
    _scheduler_root_spin_acquire()
    reused = global_load_ptr("pcc_py_gc_scheduler_root_free_head")
    if ptr_is_null(reused) == 0:
        global_store_ptr(
            "pcc_py_gc_scheduler_root_free_head", load_ptr(reused, 8)
        )
        store_i32(
            global_addr("pcc_py_gc_scheduler_root_free_count"),
            0,
            load_i32(global_addr("pcc_py_gc_scheduler_root_free_count"), 0) - 1,
        )
        store_ptr(reused, 0, slot)
        # Linking initializes both remaining node words before unlock.
        _scheduler_root_link(reused)
        _scheduler_root_spin_release()
        pcc_gc_cycle_requested_store_release(1)
        return reused
    _scheduler_root_spin_release()
    # Empty pools allocate outside the list word. Recheck admission after
    # allocation through the same path used by cold/counting callers.
    node = _scheduler_root_node_take(slot)
    if ptr_is_null(node) != 0:
        # Unchecked wrappers can otherwise hide a missing persistent root.
        return null()
    pcc_gc_scheduler_root_link_locked(node)
    pcc_gc_cycle_requested_store_release(1)
    return node


@c_abi_export("pcc_gc_scheduler_root_register")
def pcc_gc_scheduler_root_register(slot) -> None:
    pcc_gc_scheduler_root_register_handle(slot)


@c_abi_export("pcc_gc_scheduler_root_unregister_handle")
def pcc_gc_scheduler_root_unregister_handle(handle) -> None:
    if ptr_is_null(handle) != 0:
        return
    if ptr_eq(handle, global_addr("pcc_py_gc_scheduler_root_stack_handle")) != 0:
        return
    cache_count: i64 = load_i32(global_addr("pcc_gc_scheduler_root_tls_cache_count"), 0)
    if cache_count < 64 and pcc_thread_exit_unregisters() != 0:
        # Empty the slot and keep the node linked for this thread's next
        # registration (see pcc_gc_scheduler_root_tls_cache).
        store_ptr(handle, 0, null())
        store_ptr(handle, 24, global_load_ptr("pcc_gc_scheduler_root_tls_cache"))
        global_store_ptr("pcc_gc_scheduler_root_tls_cache", handle)
        store_i32(global_addr("pcc_gc_scheduler_root_tls_cache_count"), 0, cache_count + 1)
        pcc_gc_cycle_requested_store_release(1)
        return
    # Detach and recycle in the same critical section. Neither operation
    # allocates or polls; a full pool frees only after dropping the word.
    _scheduler_root_spin_acquire()
    _scheduler_root_unlink(handle)
    count: i64 = load_i32(global_addr("pcc_py_gc_scheduler_root_free_count"), 0)
    dead = handle
    if count < 4096:
        store_ptr(handle, 8, global_load_ptr("pcc_py_gc_scheduler_root_free_head"))
        global_store_ptr("pcc_py_gc_scheduler_root_free_head", handle)
        store_i32(global_addr("pcc_py_gc_scheduler_root_free_count"), 0, count + 1)
        dead = null()
    _scheduler_root_spin_release()
    if ptr_is_null(dead) == 0:
        free(dead)
    pcc_gc_cycle_requested_store_release(1)


@c_abi_export("pcc_gc_scheduler_root_tls_cache_drain")
def pcc_gc_scheduler_root_tls_cache_drain() -> None:
    """Unlink this thread's cached empty nodes; called as the thread exits."""
    node = global_load_ptr("pcc_gc_scheduler_root_tls_cache")
    if ptr_is_null(node) != 0:
        return
    global_store_ptr("pcc_gc_scheduler_root_tls_cache", null())
    store_i32(global_addr("pcc_gc_scheduler_root_tls_cache_count"), 0, 0)
    while ptr_is_null(node) == 0:
        following = load_ptr(node, 24)
        store_ptr(node, 24, null())
        _scheduler_root_spin_acquire()
        _scheduler_root_unlink(node)
        _scheduler_root_spin_release()
        _scheduler_root_node_give(node)
        node = following


@c_abi_export("pcc_gc_scheduler_root_unregister")
def pcc_gc_scheduler_root_unregister(slot) -> None:
    if ptr_is_null(slot) != 0:
        return
    dead = null()
    _scheduler_root_spin_acquire()
    node = global_load_ptr("pcc_gc_scheduler_root_head")
    while ptr_is_null(node) == 0 and ptr_is_null(dead) != 0:
        if ptr_eq(load_ptr(node, 0), slot) != 0:
            dead = node
            _scheduler_root_unlink(node)
        else:
            node = load_ptr(node, 8)
    _scheduler_root_spin_release()
    if ptr_is_null(dead) == 0:
        _scheduler_root_node_give(dead)
        pcc_gc_cycle_requested_store_release(1)


# PccGcContinuationRootNode layout:
#   [0] frame_map   [8] slots        [16] next   [24] root_count
#   [32] borrowed (i32)   [36] capacity (i32)   [40] stable_values -> [64]
#   [48] prev       [56] this thread's cache link
# ``prev`` exists so a caller holding the node can unlink in O(1).  Every
# other reader reaches the slot storage through [40], never by recomputing an
# offset, so growing the header from 56 to 64 is contained to this function.
# The 64 is written literally at both use sites: a module-scope constant is
# rejected here (freestanding modules take no executable module statements)
# and pcc-Python module-level ints read back as zero in stripped .o builds.
# ``capacity`` is the root count the node was allocated for; a reused node
# keeps it while ``root_count`` is that of its current registration.


@c_abi_export("pcc_gc_register_continuation_root_node")
def pcc_gc_register_continuation_root_node(frame_map, slots):
    """Register and return the node, so removal need not search for it.

    ``pcc_gc_unregister_continuation_root`` was the largest single self-time
    consumer on the virtual-thread gateway workload (12.8%), because it walked
    this list under the graph lock comparing each node's slots.  With ~200 live
    continuation roots at concurrency 100 and one walk per await completion,
    the cost per batch grew with the square of concurrency.  See
    docs/investigations/vthread-asyncio-throughput-gap.md.
    """
    gc_backend_current()
    if ptr_is_null(frame_map) != 0 or ptr_is_null(slots) != 0:
        return null()
    root_count: i64 = pcc_gc_root_slot_count_from_map(frame_map)
    if root_count <= 0:
        return null()
    graph: i64 = _continuation_writers_need_graph()
    if graph == 0:
        cached = global_load_ptr("pcc_gc_continuation_root_tls_cache")
        if ptr_is_null(cached) == 0 and load_i32(cached, 36) >= root_count:
            # Still linked and emptied: filling it registers it, without the
            # list word. The collector walks the list only with the world
            # stopped, and no poll separates the pop from these stores.
            # Introspection, under the list word, reads the slots and count
            # words alone and tolerates a stale value; an unregistration by
            # slots never matches another thread's slots.
            global_store_ptr(
                "pcc_gc_continuation_root_tls_cache", load_ptr(cached, 56)
            )
            store_i32(
                global_addr("pcc_gc_continuation_root_tls_cache_count"), 0,
                load_i32(global_addr("pcc_gc_continuation_root_tls_cache_count"), 0) - 1,
            )
            store_ptr(cached, 56, null())
            store_ptr(cached, 8, slots)
            store_i64(cached, 24, root_count)
            store_i32(cached, 32, pcc_gc_root_map_is_borrowed(frame_map))
            store_ptr(cached, 0, frame_map)
            pcc_gc_cycle_requested_store_release(1)
            return cached
    node_size: i64 = 64 + root_count * 8
    node = malloc(node_size)
    if ptr_is_null(node) != 0:
        # Unchecked wrappers can otherwise hide a missing persistent root.
        return null()
    memset(node, 0, node_size)
    store_ptr(node, 0, frame_map)
    store_ptr(node, 8, slots)
    store_i64(node, 24, root_count)
    store_i32(node, 32, pcc_gc_root_map_is_borrowed(frame_map))
    store_i32(node, 36, root_count)
    store_ptr(node, 40, ptr_add(node, 64))
    store_ptr(node, 48, null())
    if graph != 0:
        pcc_py_gc_minor_graph_lock()
    _continuation_root_spin_acquire()
    head = global_load_ptr("pcc_gc_continuation_root_head")
    store_ptr(node, 16, head)
    if ptr_is_null(head) == 0:
        store_ptr(head, 48, node)
    global_store_ptr("pcc_gc_continuation_root_head", node)
    pcc_gc_root_registry_note_mutation_locked()
    _continuation_root_spin_release()
    pcc_gc_cycle_requested_store_release(1)
    if graph != 0:
        pcc_py_gc_minor_graph_unlock()
    return node


@c_abi_export("pcc_gc_register_continuation_root")
def pcc_gc_register_continuation_root(frame_map, slots) -> None:
    """Node-discarding form, retained for callers that do not keep it."""
    node = pcc_gc_register_continuation_root_node(frame_map, slots)


@c_abi_export("pcc_gc_continuation_root_unlink_locked")
def pcc_gc_continuation_root_unlink_locked(node) -> None:
    """Detach one node from the doubly-linked list.

    The caller holds the list word, and the graph lock as well when
    writers need it (_continuation_writers_need_graph).

    Same shape as pcc_gc_scheduler_root_unlink_locked above: scheduler roots
    have been doubly linked with a register-handle entry point all along, and
    continuation roots now follow it.
    """
    next_node = load_ptr(node, 16)
    previous = load_ptr(node, 48)
    if ptr_eq(
        global_load_ptr("pcc_gc_backend3_continuation_root_scan_cursor"),
        node,
    ) != 0:
        global_store_ptr(
            "pcc_gc_backend3_continuation_root_scan_cursor", next_node
        )
        store_i64(
            global_addr("pcc_gc_backend3_frame_root_scan_slot"), 0, 0
        )
    if ptr_is_null(previous) != 0:
        global_store_ptr("pcc_gc_continuation_root_head", next_node)
    else:
        store_ptr(previous, 16, next_node)
    if ptr_is_null(next_node) == 0:
        store_ptr(next_node, 48, previous)
    pcc_gc_root_registry_note_mutation_locked()
    pcc_gc_cycle_requested_store_release(1)


@c_abi_export("pcc_gc_unregister_continuation_root_node")
def pcc_gc_unregister_continuation_root_node(node) -> None:
    """O(1) removal for a caller that kept the node from registration.

    The caller must clear its stored pointer before calling: the node is freed
    here, so a second call on the same pointer is a use-after-free.
    """
    gc_backend_current()
    if ptr_is_null(node) != 0:
        return
    graph: i64 = _continuation_writers_need_graph()
    if graph == 0:
        cache_count: i64 = load_i32(
            global_addr("pcc_gc_continuation_root_tls_cache_count"), 0
        )
        if cache_count < 64 and pcc_thread_exit_unregisters() != 0:
            # Empty the node and keep it linked for this thread's next
            # registration (see pcc_gc_continuation_root_tls_cache); the
            # collector skips a node without a frame map.
            store_ptr(node, 0, null())
            store_ptr(node, 8, null())
            store_i64(node, 24, 0)
            store_ptr(node, 56, global_load_ptr("pcc_gc_continuation_root_tls_cache"))
            global_store_ptr("pcc_gc_continuation_root_tls_cache", node)
            store_i32(
                global_addr("pcc_gc_continuation_root_tls_cache_count"), 0,
                cache_count + 1,
            )
            pcc_gc_cycle_requested_store_release(1)
            return
    if graph != 0:
        pcc_py_gc_minor_graph_lock()
    _continuation_root_spin_acquire()
    pcc_gc_continuation_root_unlink_locked(node)
    _continuation_root_spin_release()
    if graph != 0:
        pcc_py_gc_minor_graph_unlock()
    free(node)


@c_abi_export("pcc_gc_continuation_root_tls_cache_drain")
def pcc_gc_continuation_root_tls_cache_drain() -> None:
    """Unlink and free this thread's cached empty nodes; called as it exits."""
    node = global_load_ptr("pcc_gc_continuation_root_tls_cache")
    if ptr_is_null(node) != 0:
        return
    global_store_ptr("pcc_gc_continuation_root_tls_cache", null())
    store_i32(global_addr("pcc_gc_continuation_root_tls_cache_count"), 0, 0)
    while ptr_is_null(node) == 0:
        following = load_ptr(node, 56)
        # Only container-mode writers cache, and they hold the word alone.
        _continuation_root_spin_acquire()
        pcc_gc_continuation_root_unlink_locked(node)
        _continuation_root_spin_release()
        free(node)
        node = following


@c_abi_export("pcc_gc_unregister_continuation_root")
def pcc_gc_unregister_continuation_root(slots) -> None:
    gc_backend_current()
    if ptr_is_null(slots) != 0:
        return
    dead = null()
    graph: i64 = _continuation_writers_need_graph()
    if graph != 0:
        pcc_py_gc_minor_graph_lock()
    _continuation_root_spin_acquire()
    node = global_load_ptr("pcc_gc_continuation_root_head")
    while ptr_is_null(node) == 0:
        next_node = load_ptr(node, 16)
        if ptr_eq(load_ptr(node, 8), slots) != 0:
            pcc_gc_continuation_root_unlink_locked(node)
            dead = node
            node = null()
        else:
            node = next_node
    _continuation_root_spin_release()
    if graph != 0:
        pcc_py_gc_minor_graph_unlock()
    if ptr_is_null(dead) == 0:
        free(dead)
