"""Backend-0 full collection in bounded stops.

A stopped-world full collection builds a node for every tracked container,
so its stop grows with the heap. This cycle does the same discovery across
many short stops and leaves the decision to a young collection:

1. build: a cursor over the allocator's cells gives every old (not young)
   tracked container a node in the tracked index, with its reference count;
2. subtract: every node's object subtracts the references it holds to other
   nodes, so a node keeps the count of its referrers outside the view;
3. mark: nodes with outside referrers, and what they reach, are reached;
4. group: unreached nodes that a reference joins become one group;
5. sweep: the nodes leave the index. Blocks without candidates are freed;
6. pack: the candidates are written out group by group, in pieces of whole
   groups. A piece ends with the group that brings it to _PIECE_ITEMS;
7. demote: the candidates of one piece become young across stops. A young
   collection then decides about this piece before the next one starts, so
   its stop grows with the piece and not with all the garbage. A piece has
   every candidate that refers to one of its own, so no verdict keeps
   garbage because of another piece. A young collection that runs before
   the piece's handover is complete leaves the piece alone.

The world runs between two stops, so the counts and edges the cycle read
may be stale. That only changes which objects become candidates: a young
collection frees an object only when every reference to it comes from its
own view, whatever put the object there. A resumed interior scan stores an
ordinal, not an address in a container: insertions or removals may change
the approximate discovery, not the final decision. A stable unreachable
component still has every slot examined; a mutator cannot change it without
acquiring a reference to it first.

A node of this cycle carries _FULL_VIEW and belongs to no stopped-world
view. It lives in a block and is never recycled: untrack clears its object
(py_gc_untrack) and the passes skip it. A caller that needs a complete
stopped-world view first makes the cycle give up its nodes
(pcc_gc_cycle_full_abort).

The passes run in one of two ways. In a stop (pcc_gc_cycle_full_stop) a
mutator owns the stopped world and the tracked table. On the collector
thread (pcc_gc_cycle_full_worker_main, the concurrent feature of the
former GC2) the world runs, and the thread follows what mutators already
obey: it holds the object-graph lock for a batch, which structural
container changes take; it scans lists, dictionaries and instance fields under the owner's
container lock; it reaches an object only from its node under the node's
shard lock, which the object's untrack takes before the object can be
freed, and keeps it alive with a reference while it scans it. It never
dereferences a child. The runtime's roots and the hand-over to the young
generation still take a stop. Mutators assist with a stop of their own
when the work done is behind what their allocation asks for
(pcc_gc_cycle_full_step).
"""

from pcc import i64
from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.runtime.py.py_abi_constants import PY_FLAG_INSTANCE_DICT_EXPOSED
from pcc.unsafe import (
    abi_constant,
    atomic_cas_i32,
    atomic_cas_i64,
    atomic_load_i32,
    atomic_load_i64,
    atomic_rmw_i32,
    atomic_rmw_i64,
    atomic_store_i32,
    atomic_store_i64,
    free,
    function_addr,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    int_to_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    null,
    ptr_add,
    ptr_diff,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    store_i32,
    store_i64,
    store_ptr,
)


__pcc_freestanding__ = True


pcc_stop_the_world = extern("pcc_stop_the_world", (), c_int64)
pcc_resume_world = extern("pcc_resume_world", (), c_int64)
pcc_gc_middle_drop = extern("pcc_gc_middle_drop", (), c_void)
pcc_thread_safepoint = extern("pcc_thread_safepoint", (), c_void)
pcc_thread_wait_poll = extern("pcc_thread_wait_poll", (), c_void)
pcc_platform_monotonic_us = extern("pcc_platform_monotonic_us", (), c_int64)
pcc_gc_note_generation = extern(
    "pcc_gc_note_generation", (c_int64, c_int64, c_int64, c_int64, c_int64), c_void
)
pcc_gc_record_collection_stw_pause = extern(
    "pcc_gc_record_collection_stw_pause", (c_int64, c_int64), c_void
)
pcc_gc_default_table_lock = extern("pcc_gc_default_table_lock", (), c_void)
pcc_gc_default_table_unlock = extern("pcc_gc_default_table_unlock", (), c_void)
py_gc_index_find = extern("py_gc_index_find", (c_ptr,), c_ptr)
py_gc_index_insert = extern("py_gc_index_insert", (c_ptr, c_ptr), c_int64)
py_gc_index_remove = extern("py_gc_index_remove", (c_ptr,), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_capi_visit_cext_object_edges = extern("pcc_capi_visit_cext_object_edges", (c_ptr, c_ptr, c_ptr), c_int32)
pcc_gc_visit_object_slots_slice = extern(
    "pcc_gc_visit_object_slots_slice",
    (c_ptr, c_int64, c_int64, c_ptr, c_ptr, c_ptr), c_int64
)
pcc_gc_cycle_mark_runtime_roots = extern(
    "pcc_gc_cycle_mark_runtime_roots", (), c_void
)
pcc_allocator_object_cells_enumerate_slice = extern(
    "pcc_allocator_object_cells_enumerate_slice",
    (c_ptr, c_int64, c_int64, c_int64, c_ptr, c_int64), c_int64
)
pcc_gc_managed_pointer_index_enumerate_slice = extern(
    "pcc_gc_managed_pointer_index_enumerate_slice",
    (c_ptr, c_int64, c_int64, c_int64, c_ptr, c_int64), c_int64
)
pcc_gc_granule_is_object_start = extern(
    "pcc_gc_granule_is_object_start", (c_ptr,), c_int64
)
pcc_gc_managed_pointer_index_contains = extern(
    "pcc_gc_managed_pointer_index_contains", (c_ptr,), c_int64
)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
pcc_py_gc_minor_graph_lock_depth = extern("pcc_py_gc_minor_graph_lock_depth", (), c_int64)
pcc_thread_no_park_depth = extern("pcc_thread_no_park_depth", (), c_int64)
pcc_thread_owns_stopped_world = extern("pcc_thread_owns_stopped_world", (), c_int64)
pcc_container_lock = extern("pcc_container_lock", (c_ptr,), c_void)
pcc_container_unlock = extern("pcc_container_unlock", (c_ptr,), c_void)
pcc_gc_tracked_shard_index = extern("pcc_gc_tracked_shard_index", (c_ptr,), c_int64)
pcc_gc_tracked_shard_lock = extern("pcc_gc_tracked_shard_lock", (c_int64,), c_void)
pcc_gc_tracked_shard_unlock = extern("pcc_gc_tracked_shard_unlock", (c_int64,), c_void)
pcc_allocator_lock_acquire = extern("pcc_allocator_lock_acquire", (), c_void)
pcc_allocator_lock_release = extern("pcc_allocator_lock_release", (), c_void)
pcc_allocator_object_side_slot = extern(
    "pcc_allocator_object_side_slot", (c_ptr, c_int64), c_ptr
)
pcc_capi_is_cext_type_tag = extern(
    "pcc_capi_is_cext_type_tag", (c_int64,), c_int64
)
pcc_threads_enabled = extern("pcc_threads_enabled", (), c_int64)
pcc_thread_start = extern("pcc_thread_start", (c_ptr, c_ptr, c_ptr), c_int64)
pcc_thread_join = extern("pcc_thread_join", (c_ptr, c_ptr), c_int64)
pcc_thread_live_count = extern("pcc_thread_live_count", (), c_int64)
atexit = extern("atexit", (c_ptr,), c_int32)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
pcc_thread_safepoint_gate = extern("pcc_thread_safepoint_gate", (), c_void)
pcc_platform_sleep_ns = extern("pcc_platform_sleep_ns", (c_int64,), c_int64)
py_decref = extern("py_decref", (c_ptr,), c_void)


# The tracked node of freestanding_gc_tracking.py.
_NODE_OBJECT: i64 = 0
_NODE_GC_REFS: i64 = 8
_NODE_BITS: i64 = 16
_NODE_SHARD: i64 = 20
_NODE_PREV: i64 = 24
# Full-view nodes are not in the tracked list. Its next-link word belongs
# to the gray worklist; untrack only clears _NODE_OBJECT on a full-view node.
_NODE_GRAY_NEXT: i64 = 32
_NODE_BYTES: i64 = 40
# Node bits of this cycle; the stopped-world collector owns bits 1 to 32.
_FULL_VIEW: i64 = 64
_FULL_REACHED: i64 = 128
_FULL_GROUPED: i64 = 256
_FULL_PACKED: i64 = 512
# After the mark the outside count and the unused previous link hold the
# groups: a parent on the way to the group's root, and a ring of its nodes.
_NODE_PARENT: i64 = 8
_NODE_RING: i64 = 24

_IMMORTAL: i64 = 1
_TRACKED: i64 = 2
_PINNED: i64 = 64

# A block of nodes: the next block, the nodes in use, then the nodes.
_BLOCK_NEXT: i64 = 0
_BLOCK_COUNT: i64 = 8
_BLOCK_FIRST: i64 = 16
_BLOCK_NODES: i64 = 1020
_BLOCK_BYTES: i64 = 40816

# The cycle's state (pcc_gc_full_state).
_STATE_BLOCKS: i64 = 0          # first block; the sweep frees from here
_STATE_TAIL: i64 = 8            # block the build fills
_STATE_BLOCK: i64 = 16          # position of the current pass: its block
_STATE_INDEX: i64 = 24          # and the next node of that block
_STATE_CELLS: i64 = 32          # cursor over object cells (four words)
_STATE_CELLS_DONE: i64 = 56
_STATE_LARGE: i64 = 64          # cursor over large objects (three words)
_STATE_LARGE_DONE: i64 = 80
_STATE_GRAY: i64 = 88           # head of reached but unscanned block-owned nodes
_STATE_GRAY_COUNT: i64 = 96
_STATE_KEPT: i64 = 104          # swept blocks with candidates, until packed
_STATE_CANDIDATES: i64 = 112    # packed blocks of candidate addresses
_STATE_CANDIDATE_TAIL: i64 = 120
_STATE_SWEEP_SAVED: i64 = 128   # grouped nodes in the current sweep block
_STATE_ROOTS_SCANNED: i64 = 136
_STATE_DISCARD: i64 = 144       # release the view without candidates
_STATE_SLOT_CURSOR: i64 = 152   # an ordinal in the current object's current layout
_STATE_MARK_NODE: i64 = 160     # block-owned node, never a retained raw slot
_STATE_DEMOTED: i64 = 168       # publish the count only for a complete handover
_STATE_RING: i64 = 176          # next node of the group being packed
_STATE_RING_FIRST: i64 = 184
_STATE_PIECE_ITEMS: i64 = 192   # addresses in the piece being packed
_STATE_PIECE_CLOSED: i64 = 200  # the next group starts a new piece
_STATE_PIECE_OPEN: i64 = 208    # the handover of a piece has begun
_STATE_HANDED: i64 = 216        # the cycle has handed a piece over
_STATE_BYTES: i64 = 224

# A packed block: the next block, its count, then the addresses. The last
# word is 1 when the piece goes on in the next block.
_PACK_ITEMS: i64 = 1024
_PACK_MORE: i64 = 8208
_PACK_BYTES: i64 = 8216
# A piece takes whole groups until it has this many addresses.
_PIECE_ITEMS: i64 = 1024

_PHASE_BUILD: i64 = 1
_PHASE_SUBTRACT: i64 = 2
_PHASE_MARK: i64 = 3
_PHASE_GROUP: i64 = 4
_PHASE_SWEEP: i64 = 5
_PHASE_PACK: i64 = 6
_PHASE_DEMOTE: i64 = 7

_BATCH: i64 = 64
_SLOT_BATCH: i64 = 128
_SLOT_DONE: i64 = -1
_SLOT_NEEDS_STOP: i64 = -2
_SLOT_SLICE_CURSOR: i64 = 0
_SLOT_SLICE_BYTES: i64 = 16
# Outcome of a pass: out of time, complete, or at a step that needs the
# world stopped (a pass on the collector thread only).
_PASS_MORE: i64 = 0
_PASS_DONE: i64 = 1
_PASS_NEEDS_STOP: i64 = 2
_PASS_PIECE: i64 = 3
# The work one allocation tick asks of the cycle (1020 tracked containers,
# sixteen node visits each): a cycle of four passes then completes while
# the tracked population turns over by a quarter.
_PACE_UNITS: i64 = 16320


@c_abi_export("pcc_gc_cycle_full_work")
def _work(units: i64) -> None:
    atomic_rmw_i64("add", global_addr("pcc_gc_full_work_done"), 0, units, "relaxed")


@c_abi_export("pcc_gc_cycle_full_find")
def _find(child, concurrent: i64):
    """The node of ``child``, or NULL. With the world running a cell's side
    word is read as it stands (its node's memory outlives the cycle's
    passes), and a hash entry under its shard's lock, which every untrack
    that changes that table holds."""
    if concurrent == 0:
        return py_gc_index_find(child)
    side = pcc_allocator_object_side_slot(child, 0)
    if ptr_is_null(side) == 0:
        return int_to_ptr(atomic_load_i64(side, 0, "acquire"))
    if pcc_gc_granule_is_object_start(child) == 1:
        # A cell of a slab without side words: none of its cells has a node.
        return null()
    shard: i64 = pcc_gc_tracked_shard_index(child)
    pcc_gc_tracked_shard_lock(shard)
    node = py_gc_index_find(child)
    pcc_gc_tracked_shard_unlock(shard)
    return node


@c_abi_export("pcc_gc_cycle_full_hold")
def _hold(node, obj) -> i64:
    """Keep ``obj`` alive for a scan with the world running. 0: it is gone
    or its release has begun. 1: this thread took a reference. 2: it is
    immortal. While the node still names the object under this lock, its
    untrack has not passed and its memory is its own."""
    shard: i64 = pcc_gc_tracked_shard_index(obj)
    pcc_gc_tracked_shard_lock(shard)
    held: i64 = 0
    if ptr_eq(int_to_ptr(atomic_load_i64(node, _NODE_OBJECT, "acquire")), obj) != 0:
        if (atomic_load_i32(obj, 12, "acquire") & _IMMORTAL) != 0:
            held = 2
        else:
            count: i64 = atomic_load_i64(obj, 0, "acquire")
            trying: i64 = 1
            while trying != 0:
                if count <= 0:
                    trying = 0
                else:
                    observed: i64 = atomic_cas_i64(
                        obj, 0, count, count + 1, "acq_rel", "acquire"
                    )
                    if observed == count:
                        held = 1
                        trying = 0
                    else:
                        count = observed
    pcc_gc_tracked_shard_unlock(shard)
    return held


@c_abi_export("pcc_gc_cycle_full_queue_release")
def _queue_release(obj) -> None:
    cell = malloc(16)
    if ptr_is_null(cell) != 0:
        # The caller may hold the graph lock. Running a terminal
        # deallocator here on allocation failure would run program code
        # in that critical section. No safe record exists: fail-stop
        # without dropping the still-owned reference.
        pcc_platform_abort()
        return
    store_ptr(cell, 8, obj)
    head_slot = global_addr("pcc_gc_full_release_head")
    head: i64 = atomic_load_i64(head_slot, 0, "acquire")
    published: i64 = 0
    while published == 0:
        store_i64(cell, 0, head)
        observed: i64 = atomic_cas_i64(
            head_slot, 0, head, ptr_diff(cell, null()), "acq_rel", "acquire"
        )
        if observed == head:
            published = 1
        else:
            head = observed
    atomic_rmw_i32("or", global_addr("pcc_gc_auto_step_pending"), 0, 1, "release")


@c_abi_export("pcc_gc_cycle_full_release")
def _release(obj) -> None:
    """Give back _hold's reference. When it became the last one, a mutator
    releases it (pcc_gc_cycle_full_drain_releases): that may run a
    finalizer, which is the program's code."""
    count: i64 = atomic_load_i64(obj, 0, "acquire")
    trying: i64 = 1
    while trying != 0:
        if count <= 0:
            pcc_platform_abort()
            return
        if count == 1:
            trying = 0
            _queue_release(obj)
        else:
            observed: i64 = atomic_cas_i64(
                obj, 0, count, count - 1, "acq_rel", "acquire"
            )
            if observed == count:
                trying = 0
            else:
                count = observed


@c_abi_export("pcc_gc_cycle_full_drain_releases")
def pcc_gc_cycle_full_drain_releases() -> i64:
    """Release, on the calling mutator, the references the collector thread
    left behind; the number released."""
    # Every entry (including the worker-shutdown path) must preserve
    # published owners while the caller holds a no-park, graph, or world
    # lease. A later ordinary mutator gate can take the pending request.
    if (pcc_thread_no_park_depth() != 0
            or pcc_py_gc_minor_graph_lock_depth() != 0
            or pcc_thread_owns_stopped_world() != 0):
        if atomic_load_i64(global_addr("pcc_gc_full_release_head"), 0, "acquire") != 0:
            atomic_rmw_i32("or", global_addr("pcc_gc_auto_step_pending"), 0, 1, "release")
        return 0
    cell = int_to_ptr(
        atomic_rmw_i64("xchg", global_addr("pcc_gc_full_release_head"), 0, 0, "acq_rel")
    )
    released: i64 = 0
    while ptr_is_null(cell) == 0:
        following = load_ptr(cell, 0)
        py_decref(load_ptr(cell, 8))
        free(cell)
        cell = following
        released = released + 1
    return released


@c_abi_export("pcc_gc_cycle_full_time_up")
def _time_up(deadline: i64) -> i64:
    if pcc_platform_monotonic_us() >= deadline:
        return 1
    return 0


@c_abi_export("pcc_gc_cycle_full_enter")
def _enter(state, phase: i64) -> None:
    store_ptr(state, _STATE_BLOCK, load_ptr(state, _STATE_BLOCKS))
    store_i64(state, _STATE_INDEX, 0)
    store_i64(state, _STATE_SLOT_CURSOR, 0)
    store_ptr(state, _STATE_MARK_NODE, null())
    if phase == _PHASE_PACK:
        store_ptr(state, _STATE_BLOCK, load_ptr(state, _STATE_KEPT))
    if phase == _PHASE_SWEEP:
        store_ptr(state, _STATE_GRAY, null())
        store_i64(state, _STATE_GRAY_COUNT, 0)
    atomic_store_i32(global_addr("pcc_gc_full_phase"), 0, phase, "release")


@c_abi_export("pcc_gc_cycle_full_add")
def _add(state, obj) -> None:
    block = load_ptr(state, _STATE_TAIL)
    if ptr_is_null(block) != 0 or load_i64(block, _BLOCK_COUNT) >= _BLOCK_NODES:
        fresh = malloc(_BLOCK_BYTES)
        if ptr_is_null(fresh) != 0:
            store_i64(state, _STATE_DISCARD, 1)
            return
        store_ptr(fresh, _BLOCK_NEXT, null())
        store_i64(fresh, _BLOCK_COUNT, 0)
        if ptr_is_null(block) != 0:
            store_ptr(state, _STATE_BLOCKS, fresh)
        else:
            store_ptr(block, _BLOCK_NEXT, fresh)
        store_ptr(state, _STATE_TAIL, fresh)
        block = fresh
    used: i64 = load_i64(block, _BLOCK_COUNT)
    node = ptr_add(block, _BLOCK_FIRST + used * _NODE_BYTES)
    atomic_store_i64(node, _NODE_OBJECT, ptr_diff(obj, null()), "release")
    store_i64(node, _NODE_GC_REFS, atomic_load_i64(obj, 0, "acquire"))
    atomic_store_i32(node, _NODE_BITS, _FULL_VIEW, "release")
    store_i32(node, _NODE_SHARD, 0)
    store_ptr(node, _NODE_PREV, null())
    store_ptr(node, _NODE_GRAY_NEXT, null())
    # 0: the object has a node already (the cell cursor started over on a
    # grown table). Below 0: no index entry could be made. Either way the
    # slot is reused and the object stays an outside referrer.
    if py_gc_index_insert(obj, node) == 1:
        store_i64(block, _BLOCK_COUNT, used + 1)


@c_abi_export("pcc_gc_cycle_full_build")
def _build(state, deadline: i64, concurrent: i64) -> i64:
    """Give the next old tracked containers a node."""
    batch = stack_alloc(_BATCH * 8)
    young: i64 = atomic_load_i32(global_addr("pcc_gc_tracking_young_bit"), 0, "acquire")
    while load_i64(state, _STATE_DISCARD) == 0:
        found: i64 = 0
        if load_i64(state, _STATE_CELLS_DONE) == 0:
            if concurrent != 0:
                # A slab binds under the allocator's lock: the table and
                # its spans hold still for this part of the walk.
                pcc_allocator_lock_acquire()
            found = pcc_allocator_object_cells_enumerate_slice(
                batch, _BATCH, _TRACKED, young, ptr_add(state, _STATE_CELLS), 512
            )
            if concurrent != 0:
                pcc_allocator_lock_release()
        elif load_i64(state, _STATE_LARGE_DONE) == 0:
            if concurrent != 0:
                # The large-object index changes under no lock this thread
                # may take.
                return _PASS_NEEDS_STOP
            found = pcc_gc_managed_pointer_index_enumerate_slice(
                batch, _BATCH, _TRACKED, young, ptr_add(state, _STATE_LARGE), 512
            )
        else:
            return _PASS_DONE
        index: i64 = 0
        while index < found:
            obj = load_ptr(batch, index * 8)
            if concurrent != 0:
                # The cell may have died since the walk saw it. Its untrack
                # takes this lock, and a new object in the cell is young.
                shard: i64 = pcc_gc_tracked_shard_index(obj)
                pcc_gc_tracked_shard_lock(shard)
                # Validate the current LIVE publication before reading
                # header words. A tracked object cannot untrack and
                # retire while its shard is owned by this reader.
                if pcc_gc_granule_is_object_start(obj) == 1:
                    flags: i64 = atomic_load_i32(obj, 12, "acquire")
                    if (flags & _TRACKED) != 0 and (flags & young) == 0:
                        _add(state, obj)
                pcc_gc_tracked_shard_unlock(shard)
            else:
                _add(state, obj)
            index = index + 1
        _work(found + 8)
        if _time_up(deadline) != 0:
            return _PASS_MORE
    return _PASS_DONE


@c_abi_export("pcc_gc_cycle_full_subtract_slot")
def _subtract_slot(slot, role: i64, context) -> None:
    if role == 3:  # borrowed update-only metadata is not a graph edge
        return
    _subtract_value(pcc_gc_load_ptr(null(), slot), context)


@c_abi_export("pcc_gc_cycle_full_subtract_value")
def _subtract_value(child, context) -> None:
    if ptr_is_null(child) != 0 or is_tagged_int(child) != 0:
        return
    concurrent: i64 = 1
    if ptr_is_null(context) != 0:
        concurrent = 0
    node = _find(child, concurrent)
    if ptr_is_null(node) == 0 and (atomic_load_i32(node, _NODE_BITS, "acquire") & _FULL_VIEW) != 0:
        store_i64(node, _NODE_GC_REFS, load_i64(node, _NODE_GC_REFS) - 1)


@c_abi_export("pcc_gc_cycle_full_scan_requires_stop")
def _scan_requires_stop(obj, tag: i64) -> i64:
    # These owners have mutable private slots which do not participate in
    # the container/graph lock protocol. A retained object is not a lease
    # on those slots. Re-read its current slots only under the world stop.
    if pcc_capi_is_cext_type_tag(tag) != 0:
        return 1
    if (tag == abi_constant("object.type.gen")
            or tag == abi_constant("object.type.coroutine")
            or tag == abi_constant("object.type.task")
            or tag == abi_constant("object.type.continuation")
            or tag == abi_constant("object.type.virtual_thread")
            or tag == abi_constant("object.type.vthread_channel")
            or tag == abi_constant("object.type.exc")
            or tag == abi_constant("object.type.iter")
            or tag == abi_constant("object.type.thread")
            or tag == abi_constant("object.type.file")
            or tag == abi_constant("object.type.func")
            or tag == abi_constant("object.type.class")
            or tag == abi_constant("object.type.tuple")):
        return 1
    if tag == abi_constant("object.type.list"):
        if (atomic_load_i32(obj, abi_constant("object.header.flags_offset"), "acquire")
                & abi_constant("object.list.generator_frame_flag")) != 0:
            return 1
    return 0


@c_abi_export("pcc_gc_cycle_full_scan")
def _scan(state, node, cursor: i64, marking: i64, concurrent: i64) -> i64:
    """Visit one slice of the node's current slots; return the next ordinal
    or _SLOT_DONE. Reacquire all object ownership for each slice. The
    visitor subtracts (marking 0), marks (1) or groups (2)."""
    obj = int_to_ptr(atomic_load_i64(node, _NODE_OBJECT, "acquire"))
    if ptr_is_null(obj) != 0:
        return _SLOT_DONE
    context = null()
    held: i64 = 0
    locked: i64 = 0
    if concurrent != 0:
        held = _hold(node, obj)
        if held == 0:
            # Unscanned references remain outside referrers.
            return _SLOT_DONE
        context = state
        tag: i64 = load_i32(obj, 8)
        if _scan_requires_stop(obj, tag) != 0:
            if held == 1:
                _release(obj)
            # Preserve the identity and cursor for a stopped turn.
            return _SLOT_NEEDS_STOP
        if (
            tag == abi_constant("object.type.list")
            or tag == abi_constant("object.type.dict")
            or tag == abi_constant("object.type.set")
            or tag == abi_constant("object.type.valuebox")
            or tag == abi_constant("object.type.instance")
            or tag == abi_constant("object.type.property")
            or tag == abi_constant("object.type.memoryview")
            or tag == abi_constant("object.type.classmethod")
            or tag == abi_constant("object.type.staticmethod")
            # Version 1 described fields use the ordinary retaining field
            # transaction, including conditional stores. The counted v2
            # publication independently bars the concurrent worker.
            or tag == abi_constant("object.type.described_layout")
            or tag >= abi_constant("object.type.user_class_start")
        ):
            pcc_container_lock(obj)
            locked = 1
            # Publication of a writable C __dict__ slot uses this same
            # stripe. Check after acquisition, not before: an alias may
            # have escaped while this scanner was waiting for the lock.
            if (
                (tag == abi_constant("object.type.instance")
                 or (tag >= abi_constant("object.type.user_class_start")
                     and tag < abi_constant("object.type.cext_tag_base")))
                and (atomic_load_i32(obj, abi_constant("object.header.flags_offset"), "acquire")
                     & PY_FLAG_INSTANCE_DICT_EXPOSED) != 0
            ):
                pcc_container_unlock(obj)
                if held == 1:
                    _release(obj)
                return _SLOT_NEEDS_STOP

    visitor = function_addr("pcc_gc_cycle_full_subtract_slot")
    value_visitor = function_addr("pcc_gc_cycle_full_subtract_value")
    if marking == 1:
        visitor = function_addr("pcc_gc_cycle_full_mark_slot")
        value_visitor = function_addr("pcc_gc_cycle_full_mark_value")
    elif marking == 2:
        visitor = function_addr("pcc_gc_cycle_full_group_slot")
        value_visitor = function_addr("pcc_gc_cycle_full_group_value")
    slice_out = stack_alloc(_SLOT_SLICE_BYTES)
    handled: i64 = pcc_gc_visit_object_slots_slice(
        obj, cursor, _SLOT_BATCH, visitor, context, slice_out
    )
    following: i64 = _SLOT_DONE
    if handled != 0:
        following = load_i64(slice_out, _SLOT_SLICE_CURSOR)
    elif concurrent == 0:
        # A C extension's traverse callback has no resumable ABI. Keep its
        # existing stopped traversal; do not run it on the background worker.
        pcc_capi_visit_cext_object_edges(obj, value_visitor, null())
    if locked != 0:
        pcc_container_unlock(obj)
    if held == 1:
        _release(obj)
    return following


@c_abi_export("pcc_gc_cycle_full_subtract")
def _subtract(state, deadline: i64, concurrent: i64) -> i64:
    block = load_ptr(state, _STATE_BLOCK)
    index: i64 = load_i64(state, _STATE_INDEX)
    units: i64 = 0
    while ptr_is_null(block) == 0:
        count: i64 = load_i64(block, _BLOCK_COUNT)
        while index < count:
            cursor: i64 = load_i64(state, _STATE_SLOT_CURSOR)
            next_slot: i64 = _scan(
                state, ptr_add(block, _BLOCK_FIRST + index * _NODE_BYTES),
                cursor, 0, concurrent
            )
            if next_slot == _SLOT_NEEDS_STOP:
                units = units + 1
                _work(((units - 1) & 31) + 1)
                store_ptr(state, _STATE_BLOCK, block)
                store_i64(state, _STATE_INDEX, index)
                return _PASS_NEEDS_STOP
            if next_slot == _SLOT_DONE:
                store_i64(state, _STATE_SLOT_CURSOR, 0)
                index = index + 1
            else:
                store_i64(state, _STATE_SLOT_CURSOR, next_slot)
            units = units + 1
            if (units & 31) == 0:
                _work(32)
            if (next_slot != _SLOT_DONE or (units & 31) == 0) and _time_up(deadline) != 0:
                _work(units & 31)
                store_ptr(state, _STATE_BLOCK, block)
                store_i64(state, _STATE_INDEX, index)
                return _PASS_MORE
        block = load_ptr(block, _BLOCK_NEXT)
        index = 0
    _work(units & 31)
    return _PASS_DONE


@c_abi_export("pcc_gc_cycle_full_reach")
def _reach(state, node) -> None:
    atomic_store_i32(node, _NODE_BITS, atomic_load_i32(node, _NODE_BITS, "acquire") | _FULL_REACHED, "release")
    # The node is already owned by a cycle block. One link per reached
    # node suffices, even when a single object reaches the entire heap.
    store_ptr(node, _NODE_GRAY_NEXT, load_ptr(state, _STATE_GRAY))
    store_ptr(state, _STATE_GRAY, node)
    store_i64(state, _STATE_GRAY_COUNT, load_i64(state, _STATE_GRAY_COUNT) + 1)


@c_abi_export("pcc_gc_cycle_full_mark_child")
def _mark_child(o, concurrent: i64) -> None:
    if ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return
    state = global_load_ptr("pcc_gc_full_state")
    if ptr_is_null(state) != 0:
        return
    node = _find(o, concurrent)
    if ptr_is_null(node) != 0:
        return
    bits: i64 = atomic_load_i32(node, _NODE_BITS, "acquire")
    if (bits & _FULL_VIEW) != 0 and (bits & _FULL_REACHED) == 0:
        _reach(state, node)


@c_abi_export("pcc_gc_cycle_full_mark")
def pcc_gc_cycle_full_mark(o) -> None:
    """Reach ``o`` when it is an unreached node of the cycle. The root
    visitors arrive here through pcc_gc_cycle_mark_reachable while
    pcc_gc_full_marking is set, in a stop."""
    _mark_child(o, 0)


@c_abi_export("pcc_gc_cycle_full_mark_slot")
def _mark_slot(slot, role: i64, context) -> None:
    if role == 3:
        return
    _mark_value(pcc_gc_load_ptr(null(), slot), context)


@c_abi_export("pcc_gc_cycle_full_mark_value")
def _mark_value(child, context) -> None:
    concurrent: i64 = 1
    if ptr_is_null(context) != 0:
        concurrent = 0
    _mark_child(child, concurrent)


@c_abi_export("pcc_gc_cycle_full_rooted")
def _rooted(node, obj, concurrent: i64) -> i64:
    """1 when the node's object has a referrer outside the view. A count of
    zero belongs to a release that stopped before its untrack: its fields
    still own references. With the world running the object is read under
    its shard's lock, while the node still names it."""
    shard: i64 = 0
    if concurrent != 0:
        shard = pcc_gc_tracked_shard_index(obj)
        pcc_gc_tracked_shard_lock(shard)
    rooted: i64 = 0
    if ptr_eq(int_to_ptr(atomic_load_i64(node, _NODE_OBJECT, "acquire")), obj) != 0:
        if (
            load_i64(node, _NODE_GC_REFS) > 0
            or atomic_load_i64(obj, 0, "acquire") == 0
            or (atomic_load_i32(obj, 12, "acquire") & _PINNED) != 0
        ):
            rooted = 1
    if concurrent != 0:
        pcc_gc_tracked_shard_unlock(shard)
    return rooted


@c_abi_export("pcc_gc_cycle_full_mark_pass")
def _mark(state, deadline: i64, concurrent: i64) -> i64:
    """Reach the nodes with outside referrers and what they reach. One unit
    scans one gray node or examines one node as a root; the runtime's own
    roots follow once, in a stop, when both are exhausted."""
    outcome: i64 = -1
    units: i64 = 0
    while outcome < 0:
        gray: i64 = load_i64(state, _STATE_GRAY_COUNT)
        block = load_ptr(state, _STATE_BLOCK)
        scanning = load_ptr(state, _STATE_MARK_NODE)
        next_slot: i64 = _SLOT_DONE
        if ptr_is_null(scanning) == 0 or gray > 0:
            if ptr_is_null(scanning) != 0:
                gray = gray - 1
                store_i64(state, _STATE_GRAY_COUNT, gray)
                scanning = load_ptr(state, _STATE_GRAY)
                store_ptr(state, _STATE_GRAY, load_ptr(scanning, _NODE_GRAY_NEXT))
            next_slot = _scan(state, scanning, load_i64(state, _STATE_SLOT_CURSOR), 1, concurrent)
            if next_slot == _SLOT_NEEDS_STOP:
                store_ptr(state, _STATE_MARK_NODE, scanning)
                outcome = _PASS_NEEDS_STOP
            elif next_slot == _SLOT_DONE:
                store_ptr(state, _STATE_MARK_NODE, null())
                store_i64(state, _STATE_SLOT_CURSOR, 0)
            else:
                store_ptr(state, _STATE_MARK_NODE, scanning)
                store_i64(state, _STATE_SLOT_CURSOR, next_slot)
        elif ptr_is_null(block) == 0:
            index: i64 = load_i64(state, _STATE_INDEX)
            if index < load_i64(block, _BLOCK_COUNT):
                node = ptr_add(block, _BLOCK_FIRST + index * _NODE_BYTES)
                obj = int_to_ptr(atomic_load_i64(node, _NODE_OBJECT, "acquire"))
                if ptr_is_null(obj) == 0 and (atomic_load_i32(node, _NODE_BITS, "acquire") & _FULL_REACHED) == 0:
                    if _rooted(node, obj, concurrent) != 0:
                        _reach(state, node)
                store_i64(state, _STATE_INDEX, index + 1)
            else:
                store_ptr(state, _STATE_BLOCK, load_ptr(block, _BLOCK_NEXT))
                store_i64(state, _STATE_INDEX, 0)
        elif load_i64(state, _STATE_ROOTS_SCANNED) == 0:
            if concurrent != 0:
                # Stacks and frames are read with their threads stopped.
                outcome = _PASS_NEEDS_STOP
            else:
                store_i64(state, _STATE_ROOTS_SCANNED, 1)
                atomic_store_i32(global_addr("pcc_gc_full_marking"), 0, 1, "release")
                pcc_gc_cycle_mark_runtime_roots()
                atomic_store_i32(global_addr("pcc_gc_full_marking"), 0, 0, "release")
        else:
            outcome = _PASS_DONE
        if load_i64(state, _STATE_DISCARD) != 0:
            outcome = _PASS_DONE
        units = units + 1
        if (units & 31) == 0:
            _work(32)
        if outcome < 0 and (next_slot != _SLOT_DONE or (units & 31) == 0):
            if _time_up(deadline) != 0:
                outcome = _PASS_MORE
    _work(units & 31)
    return outcome


@c_abi_export("pcc_gc_cycle_full_group_root")
def _group_root(node):
    parent = load_ptr(node, _NODE_PARENT)
    while ptr_eq(parent, node) == 0:
        # Halve the way for the next caller.
        above = load_ptr(parent, _NODE_PARENT)
        store_ptr(node, _NODE_PARENT, above)
        node = above
        parent = load_ptr(node, _NODE_PARENT)
    return node


@c_abi_export("pcc_gc_cycle_full_group_start")
def _group_start(node) -> None:
    """A node seen for the first time is a group of its own."""
    bits: i64 = atomic_load_i32(node, _NODE_BITS, "acquire")
    if (bits & _FULL_GROUPED) == 0:
        atomic_store_i32(node, _NODE_BITS, bits | _FULL_GROUPED, "release")
        store_ptr(node, _NODE_PARENT, node)
        store_ptr(node, _NODE_RING, node)


@c_abi_export("pcc_gc_cycle_full_group_join")
def _group_join(first, second) -> None:
    first_root = _group_root(first)
    second_root = _group_root(second)
    if ptr_eq(first_root, second_root) != 0:
        return
    store_ptr(second_root, _NODE_PARENT, first_root)
    # Exchanging one link of each of two separate rings makes them one.
    following = load_ptr(first_root, _NODE_RING)
    store_ptr(first_root, _NODE_RING, load_ptr(second_root, _NODE_RING))
    store_ptr(second_root, _NODE_RING, following)


@c_abi_export("pcc_gc_cycle_full_group_slot")
def _group_slot(slot, role: i64, context) -> None:
    if role == 3:
        return
    _group_value(pcc_gc_load_ptr(null(), slot), context)


@c_abi_export("pcc_gc_cycle_full_group_value")
def _group_value(child, context) -> None:
    if ptr_is_null(child) != 0 or is_tagged_int(child) != 0:
        return
    concurrent: i64 = 1
    if ptr_is_null(context) != 0:
        concurrent = 0
    node = _find(child, concurrent)
    if ptr_is_null(node) != 0:
        return
    if (atomic_load_i32(node, _NODE_BITS, "acquire") & (_FULL_VIEW | _FULL_REACHED)) == _FULL_VIEW:
        _group_start(node)
        _group_join(load_ptr(global_load_ptr("pcc_gc_full_state"), _STATE_MARK_NODE), node)


@c_abi_export("pcc_gc_cycle_full_group")
def _group(state, deadline: i64, concurrent: i64) -> i64:
    """Join each unreached node to the unreached nodes it refers to."""
    block = load_ptr(state, _STATE_BLOCK)
    index: i64 = load_i64(state, _STATE_INDEX)
    units: i64 = 0
    while ptr_is_null(block) == 0:
        count: i64 = load_i64(block, _BLOCK_COUNT)
        while index < count:
            node = ptr_add(block, _BLOCK_FIRST + index * _NODE_BYTES)
            next_slot: i64 = _SLOT_DONE
            if (atomic_load_i32(node, _NODE_BITS, "acquire") & _FULL_REACHED) == 0 and ptr_is_null(int_to_ptr(atomic_load_i64(node, _NODE_OBJECT, "acquire"))) == 0:
                _group_start(node)
                store_ptr(state, _STATE_MARK_NODE, node)
                next_slot = _scan(state, node, load_i64(state, _STATE_SLOT_CURSOR), 2, concurrent)
            if next_slot == _SLOT_NEEDS_STOP:
                units = units + 1
                _work(((units - 1) & 31) + 1)
                store_ptr(state, _STATE_BLOCK, block)
                store_i64(state, _STATE_INDEX, index)
                return _PASS_NEEDS_STOP
            if next_slot == _SLOT_DONE:
                store_i64(state, _STATE_SLOT_CURSOR, 0)
                index = index + 1
            else:
                store_i64(state, _STATE_SLOT_CURSOR, next_slot)
            units = units + 1
            if (units & 31) == 0:
                _work(32)
            if (next_slot != _SLOT_DONE or (units & 31) == 0) and _time_up(deadline) != 0:
                _work(units & 31)
                store_ptr(state, _STATE_BLOCK, block)
                store_i64(state, _STATE_INDEX, index)
                return _PASS_MORE
        block = load_ptr(block, _BLOCK_NEXT)
        index = 0
    _work(units & 31)
    return _PASS_DONE


@c_abi_export("pcc_gc_cycle_full_sweep")
def _sweep(state, deadline: i64, concurrent: i64) -> i64:
    """Take the next nodes out of the index. A grouped node keeps the address
    of its object, which is only a hint from then on. The view is gone when
    the pass is done. With the world running, a node leaves the index under
    its shard's lock, so no untrack still holds it when its block is freed."""
    block = load_ptr(state, _STATE_BLOCKS)
    index: i64 = load_i64(state, _STATE_INDEX)
    saved: i64 = load_i64(state, _STATE_SWEEP_SAVED)
    units: i64 = 0
    while ptr_is_null(block) == 0:
        count: i64 = load_i64(block, _BLOCK_COUNT)
        while index < count:
            node = ptr_add(block, _BLOCK_FIRST + index * _NODE_BYTES)
            obj = int_to_ptr(atomic_load_i64(node, _NODE_OBJECT, "acquire"))
            grouped: i64 = atomic_load_i32(node, _NODE_BITS, "acquire") & _FULL_GROUPED
            if ptr_is_null(obj) == 0:
                live: i64 = 1
                if concurrent != 0:
                    shard: i64 = pcc_gc_tracked_shard_index(obj)
                    pcc_gc_tracked_shard_lock(shard)
                    if ptr_eq(int_to_ptr(atomic_load_i64(node, _NODE_OBJECT, "acquire")), obj) != 0:
                        py_gc_index_remove(obj)
                        atomic_store_i64(node, _NODE_OBJECT, 0, "release")
                    else:
                        live = 0
                    pcc_gc_tracked_shard_unlock(shard)
                else:
                    py_gc_index_remove(obj)
                    atomic_store_i64(node, _NODE_OBJECT, 0, "release")
                if live != 0 and grouped != 0:
                    atomic_store_i64(node, _NODE_OBJECT, ptr_diff(obj, null()), "release")
            if grouped != 0:
                # A dead node too: the ring of its group passes through it.
                saved = saved + 1
            index = index + 1
            units = units + 1
            if (units & 31) == 0:
                _work(32)
                if _time_up(deadline) != 0:
                    store_i64(state, _STATE_INDEX, index)
                    store_i64(state, _STATE_SWEEP_SAVED, saved)
                    return _PASS_MORE
        following = load_ptr(block, _BLOCK_NEXT)
        if saved == 0 or load_i64(state, _STATE_DISCARD) != 0:
            free(block)
        else:
            store_ptr(block, _BLOCK_NEXT, load_ptr(state, _STATE_KEPT))
            store_ptr(state, _STATE_KEPT, block)
        block = following
        index = 0
        saved = 0
        store_ptr(state, _STATE_BLOCKS, block)
        store_i64(state, _STATE_INDEX, 0)
        store_i64(state, _STATE_SWEEP_SAVED, 0)
    store_ptr(state, _STATE_TAIL, null())
    store_ptr(state, _STATE_BLOCK, null())
    atomic_store_i32(global_addr("pcc_gc_full_view_active"), 0, 0, "release")
    _work(units & 31)
    return _PASS_DONE


@c_abi_export("pcc_gc_cycle_full_pack_one")
def _pack_one(state, obj) -> None:
    tail = load_ptr(state, _STATE_CANDIDATE_TAIL)
    closed: i64 = load_i64(state, _STATE_PIECE_CLOSED)
    if ptr_is_null(tail) != 0 or closed != 0 or load_i64(tail, _BLOCK_COUNT) >= _PACK_ITEMS:
        fresh = malloc(_PACK_BYTES)
        if ptr_is_null(fresh) != 0:
            store_i64(state, _STATE_DISCARD, 1)
            return
        store_ptr(fresh, _BLOCK_NEXT, null())
        store_i64(fresh, _BLOCK_COUNT, 0)
        store_i64(fresh, _PACK_MORE, 0)
        if ptr_is_null(tail) != 0:
            store_ptr(state, _STATE_CANDIDATES, fresh)
        else:
            store_ptr(tail, _BLOCK_NEXT, fresh)
            if closed == 0:
                store_i64(tail, _PACK_MORE, 1)
        store_i64(state, _STATE_PIECE_CLOSED, 0)
        store_ptr(state, _STATE_CANDIDATE_TAIL, fresh)
        tail = fresh
    used: i64 = load_i64(tail, _BLOCK_COUNT)
    store_ptr(tail, _BLOCK_FIRST + used * 8, obj)
    store_i64(tail, _BLOCK_COUNT, used + 1)
    store_i64(state, _STATE_PIECE_ITEMS, load_i64(state, _STATE_PIECE_ITEMS) + 1)


@c_abi_export("pcc_gc_cycle_full_pack")
def _pack(state, deadline: i64) -> i64:
    """Write the candidates out, one group after the other. Nothing else
    knows these nodes, so the pass needs no stop and no lock of its own."""
    units: i64 = 0
    while load_i64(state, _STATE_DISCARD) == 0:
        node = load_ptr(state, _STATE_RING)
        block = load_ptr(state, _STATE_BLOCK)
        if ptr_is_null(node) == 0:
            atomic_store_i32(node, _NODE_BITS, atomic_load_i32(node, _NODE_BITS, "acquire") | _FULL_PACKED, "release")
            obj = int_to_ptr(atomic_load_i64(node, _NODE_OBJECT, "acquire"))
            if ptr_is_null(obj) == 0:
                _pack_one(state, obj)
            following = load_ptr(node, _NODE_RING)
            if ptr_eq(following, load_ptr(state, _STATE_RING_FIRST)) != 0:
                following = null()
                if load_i64(state, _STATE_PIECE_ITEMS) >= _PIECE_ITEMS:
                    store_i64(state, _STATE_PIECE_CLOSED, 1)
                    store_i64(state, _STATE_PIECE_ITEMS, 0)
            store_ptr(state, _STATE_RING, following)
        elif ptr_is_null(block) == 0:
            index: i64 = load_i64(state, _STATE_INDEX)
            if index < load_i64(block, _BLOCK_COUNT):
                first = ptr_add(block, _BLOCK_FIRST + index * _NODE_BYTES)
                if (atomic_load_i32(first, _NODE_BITS, "acquire") & (_FULL_GROUPED | _FULL_PACKED)) == _FULL_GROUPED:
                    store_ptr(state, _STATE_RING, first)
                    store_ptr(state, _STATE_RING_FIRST, first)
                store_i64(state, _STATE_INDEX, index + 1)
            else:
                store_ptr(state, _STATE_BLOCK, load_ptr(block, _BLOCK_NEXT))
                store_i64(state, _STATE_INDEX, 0)
        else:
            _work(units & 31)
            return _release_kept(state, deadline)
        units = units + 1
        if (units & 31) == 0:
            _work(32)
            if _time_up(deadline) != 0:
                return _PASS_MORE
    return _release_kept(state, deadline)


@c_abi_export("pcc_gc_cycle_full_release_kept")
def _release_kept(state, deadline: i64) -> i64:
    block = load_ptr(state, _STATE_KEPT)
    while ptr_is_null(block) == 0:
        following = load_ptr(block, _BLOCK_NEXT)
        free(block)
        store_ptr(state, _STATE_KEPT, following)
        block = following
        if ptr_is_null(block) == 0 and _time_up(deadline) != 0:
            return _PASS_MORE
    return _PASS_DONE


@c_abi_export("pcc_gc_cycle_full_awaits_verdict")
def _awaits_verdict(state) -> i64:
    """1 while the piece handed over last still waits for its young
    collection. The next one would only make that stop longer. Without a
    complete log the piece is known by its flags only; the collection that
    reads them completes the log again."""
    if (load_i64(state, _STATE_HANDED) == 0 or load_i64(state, _STATE_PIECE_OPEN) != 0
            or load_i64(state, _STATE_DISCARD) != 0):
        return 0
    if ptr_is_null(global_load_ptr("pcc_gc_young_handover_blocks")) == 0:
        return 1
    return atomic_load_i32(global_addr("pcc_gc_young_log_lost"), 0, "acquire")


@c_abi_export("pcc_gc_cycle_full_demote")
def _demote(state, deadline: i64) -> i64:
    """Visit one piece's candidates in bounded batches under the stopped
    world. Young collection cannot use the partial age changes. A candidate
    address counts only while it is a live tracked object."""
    if _awaits_verdict(state) != 0:
        return _PASS_MORE
    discard: i64 = load_i64(state, _STATE_DISCARD)
    young: i64 = atomic_load_i32(global_addr("pcc_gc_tracking_young_bit"), 0, "acquire")
    block = load_ptr(state, _STATE_CANDIDATES)
    demoted: i64 = load_i64(state, _STATE_DEMOTED)
    index: i64 = load_i64(state, _STATE_INDEX)
    units: i64 = 0
    if discard == 0:
        store_i64(state, _STATE_PIECE_OPEN, 1)
        atomic_store_i32(global_addr("pcc_gc_full_handover_active"), 0, 1, "release")
    while ptr_is_null(block) == 0:
        count: i64 = load_i64(block, _BLOCK_COUNT)
        while discard == 0 and index < count:
            obj = load_ptr(block, _BLOCK_FIRST + index * 8)
            live: i64 = 0
            if pcc_gc_granule_is_object_start(obj) == 1:
                live = 1
            elif pcc_gc_managed_pointer_index_contains(obj) != 0:
                live = 1
            if live != 0:
                flags: i64 = load_i32(obj, 12)
                if (flags & _TRACKED) != 0 and (flags & young) == 0:
                    atomic_rmw_i32("or", obj, 12, young, "acq_rel")
                    demoted = demoted + 1
            index = index + 1
            units = units + 1
            if (units & (_BATCH - 1)) == 0 and _time_up(deadline) != 0:
                store_i64(state, _STATE_INDEX, index)
                store_i64(state, _STATE_DEMOTED, demoted)
                return _PASS_MORE
        following = load_ptr(block, _BLOCK_NEXT)
        more: i64 = load_i64(block, _PACK_MORE)
        # The stopped young verdict revalidates these addresses against the
        # current flags, including objects allocated at a recycled address.
        if discard == 0 and atomic_load_i32(global_addr("pcc_gc_young_log_lost"), 0, "acquire") == 0:
            store_ptr(block, _BLOCK_NEXT, global_load_ptr("pcc_gc_young_handover_blocks"))
            global_store_ptr("pcc_gc_young_handover_blocks", block)
        else:
            free(block)
        block = following
        index = 0
        store_ptr(state, _STATE_CANDIDATES, block)
        store_i64(state, _STATE_INDEX, 0)
        if discard == 0 and more == 0 and ptr_is_null(block) == 0:
            store_i64(state, _STATE_PIECE_OPEN, 0)
            store_i64(state, _STATE_HANDED, 1)
            store_i64(state, _STATE_DEMOTED, 0)
            _count_candidates(demoted)
            atomic_store_i32(global_addr("pcc_gc_full_handover_active"), 0, 0, "release")
            return _PASS_PIECE
        # Freeing blocks also counts against the deadline (including discard).
        if ptr_is_null(block) == 0 and _time_up(deadline) != 0:
            store_i64(state, _STATE_DEMOTED, demoted)
            return _PASS_MORE
    _count_candidates(demoted)
    return _PASS_DONE


@c_abi_export("pcc_gc_cycle_full_count_candidates")
def _count_candidates(demoted: i64) -> None:
    atomic_rmw_i64(
        "add", global_addr("pcc_gc_full_candidates_found"), 0, demoted, "relaxed"
    )


@c_abi_export("pcc_gc_cycle_full_offer")
def _offer() -> None:
    """A mutator runs the young collection that decides among them."""
    atomic_store_i32(global_addr("pcc_gc_full_finished"), 0, 1, "release")
    atomic_store_i32(
        global_addr("pcc_gc_auto_step_pending"), 0, 1, "release"
    )


@c_abi_export("pcc_gc_cycle_full_finish")
def _finish(state) -> None:
    # Gray links belong to the node blocks, discarded during sweep/abort.
    kept = load_ptr(state, _STATE_KEPT)
    while ptr_is_null(kept) == 0:
        following = load_ptr(kept, _BLOCK_NEXT)
        free(kept)
        kept = following
    candidates = load_ptr(state, _STATE_CANDIDATES)
    while ptr_is_null(candidates) == 0:
        following = load_ptr(candidates, _BLOCK_NEXT)
        free(candidates)
        candidates = following
    free(state)
    global_store_ptr("pcc_gc_full_state", null())
    atomic_store_i32(global_addr("pcc_gc_full_marking"), 0, 0, "release")
    atomic_store_i32(global_addr("pcc_gc_full_view_active"), 0, 0, "release")
    atomic_store_i32(global_addr("pcc_gc_full_phase"), 0, 0, "release")
    atomic_store_i32(global_addr("pcc_gc_full_handover_active"), 0, 0, "release")


@c_abi_export("pcc_gc_cycle_full_abort")
def pcc_gc_cycle_full_abort() -> None:
    """Give up the cycle and its nodes. The caller has stopped the world
    and holds the tracked table: it builds a complete view next, which
    needs every tracked object as a node of its own."""
    state = global_load_ptr("pcc_gc_full_state")
    if ptr_is_null(state) != 0:
        return
    phase: i64 = atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire")
    if phase == _PHASE_DEMOTE and load_i64(state, _STATE_INDEX) > 0:
        # The unpublished prefix already carries young bits. If the exact
        # collection aborts before taking its view, retain the flag fallback.
        atomic_store_i32(global_addr("pcc_gc_young_log_lost"), 0, 1, "release")
    block = load_ptr(state, _STATE_BLOCKS)
    index: i64 = 0
    if phase == _PHASE_SWEEP:
        # The current block's swept prefix is no longer in the index.
        index = load_i64(state, _STATE_INDEX)
    while ptr_is_null(block) == 0:
        count: i64 = load_i64(block, _BLOCK_COUNT)
        while index < count:
            obj = int_to_ptr(atomic_load_i64(ptr_add(block, _BLOCK_FIRST + index * _NODE_BYTES), _NODE_OBJECT, "acquire"))
            if ptr_is_null(obj) == 0:
                py_gc_index_remove(obj)
            index = index + 1
        following = load_ptr(block, _BLOCK_NEXT)
        free(block)
        block = following
        index = 0
    _finish(state)


@c_abi_export("pcc_gc_cycle_full_start")
def _start() -> None:
    # A retiring worker must not advance a subsequent cycle, including
    # one for which the mutator has explicitly disabled concurrency.
    if atomic_load_i32(global_addr("pcc_gc_full_worker"), 0, "acquire") != 0:
        return
    if atomic_load_i32(global_addr("pcc_gc_tracking_flag_mode"), 0, "acquire") == 0:
        return
    if atomic_load_i32(global_addr("pcc_gc_tracking_young_bit"), 0, "acquire") == 0:
        return
    # A manually started second cycle may precede the first young verdict.
    # Keep at most one handover and use exact flag enumeration in that case.
    if ptr_is_null(global_load_ptr("pcc_gc_young_handover_blocks")) == 0:
        atomic_store_i32(global_addr("pcc_gc_young_log_lost"), 0, 1, "release")
    state = malloc(_STATE_BYTES)
    if ptr_is_null(state) != 0:
        return
    offset: i64 = 0
    while offset < _STATE_BYTES:
        store_i64(state, offset, 0)
        offset = offset + 8
    global_store_ptr("pcc_gc_full_state", state)
    atomic_store_i64(global_addr("pcc_gc_full_work_done"), 0, 0, "relaxed")
    atomic_store_i64(global_addr("pcc_gc_full_work_due"), 0, 0, "relaxed")
    # No node exists yet, and a thread decides how it untracks without a
    # safepoint in between: every untrack after this stop sees the view.
    atomic_store_i32(global_addr("pcc_gc_full_view_active"), 0, 1, "release")
    atomic_store_i32(global_addr("pcc_gc_full_phase"), 0, _PHASE_BUILD, "release")
    pcc_gc_middle_drop()


@c_abi_export("pcc_gc_cycle_full_advance")
def _advance(deadline: i64, concurrent: i64) -> i64:
    """Work on the cycle until ``deadline``. 1: it advanced. 2: its
    candidates were handed to the young generation and it ended. 3 (on the
    collector thread only): its next step needs the world stopped.
    2 also when it handed one piece over and has more of them."""
    state = global_load_ptr("pcc_gc_full_state")
    atomic_rmw_i64("add", global_addr("pcc_gc_full_slices"), 0, 1, "relaxed")
    if (
        atomic_load_i32(global_addr("py_gc_enabled"), 0, "acquire") == 0
        or atomic_load_i32(global_addr("py_gc_threshold0"), 0, "acquire") <= 0
    ):
        # Cancel a handover only before it has exposed any age changes.
        # An in-flight handover can finish publishing the complete batch;
        # the mutator still checks enablement before it starts collection.
        if (atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") != _PHASE_DEMOTE
                or load_i64(state, _STATE_DEMOTED) == 0):
            store_i64(state, _STATE_DISCARD, 1)
    running: i64 = 1
    while running != 0:
        phase: i64 = atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire")
        if load_i64(state, _STATE_DISCARD) != 0 and phase < _PHASE_SWEEP:
            phase = _PHASE_SWEEP
            _enter(state, phase)
        advanced: i64 = _PASS_MORE
        if phase == _PHASE_BUILD:
            advanced = _build(state, deadline, concurrent)
        elif phase == _PHASE_SUBTRACT:
            advanced = _subtract(state, deadline, concurrent)
        elif phase == _PHASE_MARK:
            advanced = _mark(state, deadline, concurrent)
        elif phase == _PHASE_SWEEP:
            advanced = _sweep(state, deadline, concurrent)
        elif phase == _PHASE_GROUP:
            advanced = _group(state, deadline, concurrent)
        elif phase == _PHASE_PACK:
            advanced = _pack(state, deadline)
        elif concurrent != 0:
            # The age writes still require the stopped world.
            return 3
        else:
            handed: i64 = _demote(state, deadline)
            if handed == _PASS_MORE:
                return 1
            if handed == _PASS_PIECE:
                _offer()
                return 2
            discarded: i64 = load_i64(state, _STATE_DISCARD)
            _finish(state)
            if discarded != 0:
                return 1
            atomic_rmw_i64("add", global_addr("pcc_gc_full_cycles"), 0, 1, "relaxed")
            _offer()
            return 2
        if advanced == _PASS_MORE:
            running = 0
        elif advanced == _PASS_NEEDS_STOP:
            return 3
        else:
            if load_i64(state, _STATE_DISCARD) != 0 and phase < _PHASE_SWEEP:
                phase = _PHASE_SWEEP - 1
            _enter(state, phase + 1)
            if _time_up(deadline) != 0:
                running = 0
    return 1


@c_abi_export("pcc_gc_cycle_full_stop")
def _stop(begin: i64) -> i64:
    stw: i64 = pcc_stop_the_world()
    while stw != 0:
        pcc_thread_safepoint()
        stw = pcc_stop_the_world()
    start: i64 = pcc_platform_monotonic_us()
    result: i64 = 0
    # A collection whose finalizers run (world resumed, py_gc_collecting
    # set) owns the tracked table's nodes: the cycle waits for its end.
    if (
        atomic_load_i32(global_addr("py_gc_collecting"), 0, "acquire") != 0
        or atomic_load_i32(global_addr("pcc_gc_tracking_materialized"), 0, "acquire") != 0
    ):
        if atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") != 0:
            result = 1
        pcc_resume_world()
        return result
    pcc_gc_default_table_lock()
    if begin != 0 and atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") == 0:
        _start()
        if atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") != 0:
            result = 1
    elif begin == 0 and atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") != 0:
        budget: i64 = atomic_load_i64(global_addr("pcc_gc_full_slice_us"), 0, "acquire")
        if budget < 0:
            budget = 0
        result = _advance(start + budget, 0)
    pcc_gc_default_table_unlock()
    stopped: i64 = pcc_platform_monotonic_us()
    pcc_gc_record_collection_stw_pause(start, stopped)
    # A slice of the full collection; the young collection that completes
    # it counts the collection itself.
    pcc_gc_note_generation(2, 0, 0, 0, stopped - start)
    pcc_resume_world()
    return result


@c_abi_export("pcc_gc_cycle_full_concurrent_batch")
def _concurrent_batch() -> i64:
    """One batch of the cycle with the world running, under the
    object-graph lock. Its holder cannot be stopped, so no collection
    begins, no stop of this cycle runs and nothing aborts it meanwhile.
    0: a stopped-world collection owns the tracked nodes, no cycle runs,
    or a mutator has yet to judge the last piece; otherwise _advance's
    result."""
    pcc_py_gc_minor_graph_lock()
    outcome: i64 = 0
    if (
        atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") != 0
        and atomic_load_i32(global_addr("py_gc_collecting"), 0, "acquire") == 0
        and atomic_load_i32(global_addr("pcc_gc_tracking_materialized"), 0, "acquire") == 0
        and (atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") != _PHASE_DEMOTE
             or _awaits_verdict(global_load_ptr("pcc_gc_full_state")) == 0)
    ):
        budget: i64 = atomic_load_i64(global_addr("pcc_gc_full_slice_us"), 0, "acquire")
        if budget < 0:
            budget = 0
        outcome = _advance(pcc_platform_monotonic_us() + budget, 1)
        atomic_rmw_i64(
            "add", global_addr("pcc_gc_full_worker_batches"), 0, 1, "relaxed"
        )
    pcc_py_gc_minor_graph_unlock()
    return outcome


@c_abi_export("pcc_gc_cycle_full_worker_main")
def pcc_gc_cycle_full_worker_main(arg):
    """The collector thread of one cycle. It keeps nothing of the cycle
    between two batches: a stop may advance or abort the cycle while this
    thread is parked. It ends with the cycle, when concurrency is switched
    off, or after two seconds of waiting for a collection that owns the
    tracked nodes; the cycle then goes on in the mutators' stops."""
    waited: i64 = 0
    while (atomic_load_i32(global_addr("pcc_gc_full_worker_shutdown"), 0, "acquire") == 0
            and atomic_load_i32(global_addr("pcc_gc_full_concurrent"), 0, "acquire") > 0
            and atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") != 0 and waited < 20000):
        outcome: i64 = _concurrent_batch()
        if outcome == 3:
            _stop(0)
            waited = 0
        elif outcome == 0:
            pcc_platform_sleep_ns(100000)
            waited = waited + 1
        else:
            waited = 0
        pcc_thread_safepoint_gate()
    atomic_store_i32(global_addr("pcc_gc_full_worker"), 0, 0, "release")
    return null()


@c_abi_export("pcc_gc_cycle_full_worker_start")
def _worker_start() -> None:
    mode: i64 = atomic_load_i32(global_addr("pcc_gc_full_concurrent"), 0, "acquire")
    if mode <= 0 or (mode == 2 and pcc_thread_live_count() <= 1):
        return
    if pcc_threads_enabled() == 0:
        return
    # The thread scans beside mutators: their counts must be atomic and
    # their lists and instances must change under container locks.
    if load_i32(global_addr("pcc_gc_refcount_atomic"), 0) == 0:
        return
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) == 0:
        return
    gate = global_addr("pcc_gc_full_worker_lifecycle")
    # A concurrent starter or shutdown owns the handle; mutators can assist.
    if atomic_cas_i32(gate, 0, 0, 1, "acq_rel", "acquire") != 0:
        return
    if (atomic_load_i32(global_addr("pcc_gc_full_worker_shutdown"), 0, "acquire") == 0
            and atomic_load_i32(global_addr("pcc_gc_full_concurrent"), 0, "acquire") > 0
            and atomic_load_i32(global_addr("pcc_gc_full_worker"), 0, "acquire") == 0):
        _join_previous_worker()
        if load_i32(global_addr("pcc_gc_full_worker_atexit"), 0) == 0:
            if atexit(function_addr("pcc_gc_cycle_worker_shutdown")) != 0:
                atomic_store_i32(gate, 0, 0, "release")
                return
            store_i32(global_addr("pcc_gc_full_worker_atexit"), 0, 1)
        atomic_store_i32(global_addr("pcc_gc_full_worker"), 0, 1, "release")
        if pcc_thread_start(
            global_addr("pcc_gc_full_worker_handle"),
            function_addr("pcc_gc_cycle_full_worker_main"),
            null(),
        ) != 0:
            atomic_store_i32(global_addr("pcc_gc_full_worker"), 0, 0, "release")
    atomic_store_i32(gate, 0, 0, "release")


@c_abi_export("pcc_gc_cycle_join_previous_worker")
def _join_previous_worker() -> None:
    handle = global_load_ptr("pcc_gc_full_worker_handle")
    if ptr_is_null(handle) == 0:
        if pcc_thread_join(handle, null()) != 0:
            pcc_platform_abort()
        global_store_ptr("pcc_gc_full_worker_handle", null())


@c_abi_export("pcc_gc_cycle_worker_shutdown")
def pcc_gc_cycle_worker_shutdown() -> None:
    """Close admission, synchronize with handle publication and join every started worker."""
    atomic_store_i32(global_addr("pcc_gc_full_worker_shutdown"), 0, 1, "release")
    gate = global_addr("pcc_gc_full_worker_lifecycle")
    while atomic_cas_i32(gate, 0, 0, 1, "acq_rel", "acquire") != 0:
        pcc_thread_wait_poll()
    _join_previous_worker()
    atomic_store_i32(gate, 0, 0, "release")
    pcc_gc_cycle_full_drain_releases()


@c_abi_export("pcc_gc_after_fork_child")
def pcc_gc_after_fork_child() -> None:
    """The collector thread is not in the new process of a fork. A cycle that
    it worked on goes on in the mutators' stops, as after its timeout, and
    joining it ends at once."""
    atomic_store_i32(global_addr("pcc_gc_full_worker"), 0, 0, "release")
    atomic_store_i32(global_addr("pcc_gc_full_worker_lifecycle"), 0, 0, "release")



@c_abi_export("pcc_gc_cycle_full_begin")
def pcc_gc_cycle_full_begin() -> i64:
    """Start a full collection; 1 when one started. Its passes then run in
    bounded stops of the mutators, or on a collector thread with the world
    running when the program is threaded and pcc_gc_full_concurrent is set."""
    if atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") != 0:
        return 0
    started: i64 = _stop(1)
    if started != 0:
        _worker_start()
    return started


@c_abi_export("pcc_gc_cycle_full_step")
def pcc_gc_cycle_full_step() -> i64:
    """A mutator's part in the running cycle, once per allocation tick or
    automatic-collection request. 0: no cycle runs. Otherwise it took one
    bounded stop (2 when that handed candidates over), or, with a collector
    thread, none because the work done covers what allocation has asked
    for so far."""
    if atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") == 0:
        return 0
    due: i64 = atomic_rmw_i64(
        "add", global_addr("pcc_gc_full_work_due"), 0, _PACE_UNITS, "relaxed"
    ) + _PACE_UNITS
    if atomic_load_i32(global_addr("pcc_gc_full_worker"), 0, "acquire") != 0:
        if atomic_load_i64(global_addr("pcc_gc_full_work_done"), 0, "relaxed") >= due:
            return 1
    return _stop(0)


@c_abi_export("pcc_gc_cycle_full_set_slice_us")
def pcc_gc_cycle_full_set_slice_us(microseconds: i64) -> i64:
    """Set the work budget of one stop or batch; the previous value. With 0
    each does the smallest unit of work of its phase."""
    slot = global_addr("pcc_gc_full_slice_us")
    if microseconds >= 0:
        return atomic_rmw_i64("xchg", slot, 0, microseconds, "acq_rel")
    return atomic_load_i64(slot, 0, "acquire")


@c_abi_export("pcc_gc_cycle_full_set_concurrent")
def pcc_gc_cycle_full_set_concurrent(enabled: i64) -> i64:
    """Let the next cycles of a threaded program run on a collector thread
    (1) or in the mutators' stops only (0), which also ends a running
    collector thread after its batch. -1 is like 0, and for good. Returns
    whether a collector thread was allowed before."""
    slot = global_addr("pcc_gc_full_concurrent")
    value: i64 = 0
    if enabled > 0:
        value = 1
    if enabled < 0:
        value = -1
    previous: i64 = atomic_load_i32(slot, 0, "acquire")
    settled: i64 = 0
    while previous >= 0 and settled == 0:
        seen: i64 = atomic_cas_i32(slot, 0, previous, value, "acq_rel", "acquire")
        if seen == previous:
            settled = 1
        previous = seen
    return 1 if previous > 0 else 0


@c_abi_export("pcc_gc_cycle_full_join_barred_worker")
def _join_barred_worker() -> None:
    # The permanent bar was published before this call. A starter already
    # inside the lifecycle lease may have read the old mode and still be
    # publishing its handle. Join only after that lease has ended.
    gate = global_addr("pcc_gc_full_worker_lifecycle")
    while atomic_cas_i32(gate, 0, 0, 1, "acq_rel", "acquire") != 0:
        pcc_thread_wait_poll()
    _join_previous_worker()
    atomic_store_i32(gate, 0, 0, "release")


@c_abi_export("pcc_gc_cycle_full_end_concurrent")
def pcc_gc_cycle_full_end_concurrent() -> None:
    """No collector thread runs from here on. Join any admitted starter."""
    pcc_gc_cycle_full_set_concurrent(-1)
    _join_barred_worker()
    while atomic_load_i32(global_addr("pcc_gc_full_worker"), 0, "acquire") != 0:
        pcc_thread_wait_poll()


@c_abi_export("pcc_gc_cycle_full_counter")
def pcc_gc_cycle_full_counter(which: i64) -> i64:
    """0: completed cycles. 1: stops and batches. 2: candidates handed to
    young collections. 3: the running cycle's phase. 4: batches of the
    collector thread. 5: 1 while a collector thread lives. 6: work done by
    the running cycle. 7: work its allocation has asked for."""
    if which == 0:
        return atomic_load_i64(global_addr("pcc_gc_full_cycles"), 0, "relaxed")
    if which == 1:
        return atomic_load_i64(global_addr("pcc_gc_full_slices"), 0, "relaxed")
    if which == 2:
        return atomic_load_i64(global_addr("pcc_gc_full_candidates_found"), 0, "relaxed")
    if which == 3:
        return atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire")
    if which == 4:
        return atomic_load_i64(global_addr("pcc_gc_full_worker_batches"), 0, "relaxed")
    if which == 5:
        return atomic_load_i32(global_addr("pcc_gc_full_worker"), 0, "acquire")
    if which == 6:
        return atomic_load_i64(global_addr("pcc_gc_full_work_done"), 0, "relaxed")
    if which == 7:
        return atomic_load_i64(global_addr("pcc_gc_full_work_due"), 0, "relaxed")
    return 0
