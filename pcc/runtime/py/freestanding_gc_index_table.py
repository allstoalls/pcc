"""Freestanding pointer indexes shared by all production GC backends.

The tables are open-addressed arrays of 16-byte slots::

    key: ptr, node: ptr

NULL keys mark empty slots. Keys are never NULL on insertion and backward-
shift deletion leaves no tombstones, so a separate occupancy byte is redundant.
The relocation-member index uses the value word as an i64 multiplicity;
rehashing and backward-shift deletion preserve that word without dereferencing it.

They depend on ``pcc.unsafe`` raw memory operations, the freestanding
allocator ABI and the tracking kernel's address-selected primary-index
storage. The production pcc-Python archive links this module.

The primary (tracked-object) index is split by key provenance: an exact
object-family allocator cell keeps its node in that slab's side array
(``pcc_allocator_object_side_slot``), a constant-time slot, and only other
keys -- large or raw allocations, static objects -- use that address's shard
hash table. A key's provenance never changes while it is live, so each key
lives in exactly one of the two places. Primary find/insert/remove callers
must hold the address's tracking shard or all tracking locks, or establish
quiescence; a returned node may not outlive that protection without a
separate lifetime guarantee. These functions do not acquire another lock.

The tracing collectors' object index is split the same way. An exact
object-family cell's object node is that cell's record in its slab's record
array (``pcc_allocator_object_node_record_find``), and the record's index-key word
holds the cell's address while the node is indexed, NULL otherwise: finding,
inserting and removing it is one word, and no node is allocated for it. Only
other keys use the object hash table. Writers hold the graph lock; the key
word is release-stored after the node's fields, so an unlocked reader that
acquires the key sees the node it indexes, and a NULL key is an exact miss.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_fence,
    atomic_load_i64,
    atomic_store_i64,
    calloc,
    define_global_i64,
    define_global_ptr_null,
    free,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    int_to_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    logical_shift_right_i64,
    null,
    wrapping_mul_i64,
    ptr_add,
    ptr_diff,
    ptr_eq,
    ptr_is_null,
    store_i64,
    store_ptr,
)

__pcc_freestanding__ = True


pcc_allocator_object_side_slot = extern(
    "pcc_allocator_object_side_slot", (c_ptr, c_int64), c_ptr
)
pcc_allocator_granule_object_slot = extern(
    "pcc_allocator_granule_object_slot", (c_ptr,), c_ptr
)
pcc_allocator_object_node_record_find = extern(
    "pcc_allocator_object_node_record_find", (c_ptr,), c_ptr
)
pcc_gc_tracked_primary_index_cells = extern(
    "pcc_gc_tracked_primary_index_cells", (c_ptr,), c_ptr
)

# Offsets within the 32-byte primary-index record supplied by tracking.
_PRIMARY_SLOTS: i64 = 0
_PRIMARY_CAPACITY: i64 = 8
_PRIMARY_COUNT: i64 = 16
_PRIMARY_USED: i64 = 24

define_global_ptr_null("pcc_py_gc_object_slots")
define_global_i64("pcc_py_gc_object_cap", 0)
define_global_i64("pcc_py_gc_object_count", 0)
define_global_i64("pcc_py_gc_object_used", 0)
# Sequence for exact negative membership reads; graph-serialized writers
# publish odd before any key/topology change and even after all changes.
define_global_i64("pcc_gc_object_index_generation", 0)

pcc_platform_abort = extern("pcc_platform_abort", (), c_void)

# The index-key word of an object-node record, just past the node itself
# (allocator OBJECT_NODE_RECORD_BYTES; node layout in freestanding_gc_object_nodes).
RECORD_INDEX_KEY = 88


@c_abi_export("pcc_gc_object_index_record_find")
def _object_index_record_find(record: c_ptr, obj: c_ptr) -> c_ptr:
    """``record`` when its key word holds ``obj``, else NULL (an exact miss)."""
    if atomic_load_i64(record, RECORD_INDEX_KEY, "acquire") == ptr_diff(obj, null()):
        return record
    return null()


@c_abi_export("pcc_gc_object_index_write_begin")
def _object_index_write_begin() -> i64:
    slot = global_addr("pcc_gc_object_index_generation")
    generation: i64 = atomic_load_i64(slot, 0, "relaxed")
    # A nested raw rehash/publication belongs to the existing graph owner.
    # These raw index operations never poll or invoke managed callbacks.
    if generation < 0:
        pcc_platform_abort()
        return -1
    if (generation & 1) != 0:
        return 0
    if generation > 9223372036854775804:
        pcc_platform_abort()
        return -1
    atomic_store_i64(slot, 0, generation + 1, "relaxed")
    # The odd publication must precede following key writes, not just prior
    # operations. A release store alone would not provide that ordering.
    atomic_fence("release")
    return generation + 1


@c_abi_export("pcc_gc_object_index_write_end")
def _object_index_write_end(generation: i64) -> None:
    if generation <= 0:
        return
    if (generation & 1) == 0:
        pcc_platform_abort()
        return
    slot = global_addr("pcc_gc_object_index_generation")
    if atomic_load_i64(slot, 0, "relaxed") != generation:
        pcc_platform_abort()
        return
    atomic_store_i64(slot, 0, generation + 1, "release")


# Key-only provenance set for managed objects that deliberately have no GC
# object node (backend 0, graph leaves, and explicitly registered runtime
# objects).  A slot is either NULL or one exact managed pointer; writers and
# the full lookup hold the common GC graph lock, so lookup never needs to
# inspect the candidate's header or guess from its virtual address.
define_global_ptr_null("pcc_py_gc_managed_pointer_slots")
define_global_i64("pcc_py_gc_managed_pointer_cap", 0)
define_global_i64("pcc_py_gc_managed_pointer_count", 0)

# Indexes read without the graph lock (see _index_published_cell) publish
# each table with its capacity as one immutable 16-byte record {slots, cap},
# and retire the table and record they replace: a list of 16-byte nodes
# {next, block}, freed by pcc_gc_index_reclaim_retired.
define_global_ptr_null("pcc_py_gc_object_published")
define_global_ptr_null("pcc_py_gc_managed_pointer_published")
define_global_ptr_null("pcc_py_gc_forwarding_published")
define_global_ptr_null("pcc_py_gc_forwarding_target_published")
define_global_ptr_null("pcc_py_gc_index_retired_tables")

define_global_ptr_null("pcc_py_gc_forwarding_slots")
define_global_i64("pcc_py_gc_forwarding_cap", 0)
define_global_i64("pcc_py_gc_forwarding_count", 0)
define_global_i64("pcc_py_gc_forwarding_used", 0)

define_global_ptr_null("pcc_py_gc_forwarding_target_slots")
define_global_i64("pcc_py_gc_forwarding_target_cap", 0)
define_global_i64("pcc_py_gc_forwarding_target_count", 0)
define_global_i64("pcc_py_gc_forwarding_target_used", 0)

define_global_ptr_null("pcc_py_gc_identity_slots")
define_global_i64("pcc_py_gc_identity_cap", 0)
define_global_i64("pcc_py_gc_identity_count", 0)
define_global_i64("pcc_py_gc_identity_used", 0)

define_global_ptr_null("pcc_py_gc_frame_slots")
define_global_i64("pcc_py_gc_frame_cap", 0)
define_global_i64("pcc_py_gc_frame_count", 0)
define_global_i64("pcc_py_gc_frame_used", 0)

define_global_ptr_null("pcc_py_gc_zpage_owner_slots")
define_global_i64("pcc_py_gc_zpage_owner_cap", 0)
define_global_i64("pcc_py_gc_zpage_owner_count", 0)
define_global_i64("pcc_py_gc_zpage_owner_used", 0)

define_global_ptr_null("pcc_py_gc_zpage_page_slots")
define_global_i64("pcc_py_gc_zpage_page_cap", 0)
define_global_i64("pcc_py_gc_zpage_page_count", 0)
define_global_i64("pcc_py_gc_zpage_page_used", 0)

# Exact multiplicities for the GC4 relocation list, using each existing
# 16-byte slot's value word. Selector admission can create duplicate list
# entries after a read barrier clears the candidate hint, so membership is
# not a boolean. count/used still count distinct keys, not list entries.
# These raw internal APIs require the GC graph lock: note follows one
# committed insertion, forget follows one committed unlink, and clear is
# allowed only after the caller proves the whole relocation list empty.
# Allocation failure, overflow, or inconsistent bookkeeping makes the epoch
# incomplete. Queries then require the original list walk until an explicit
# empty-list clear; a later successful operation cannot repair missing history.
define_global_ptr_null("pcc_py_gc_relocation_member_slots")
define_global_i64("pcc_py_gc_relocation_member_cap", 0)
define_global_i64("pcc_py_gc_relocation_member_count", 0)
define_global_i64("pcc_py_gc_relocation_member_used", 0)
define_global_i64("pcc_py_gc_relocation_member_incomplete", 0)


# Conservative owner superset for GC4 remembered slots. A key may remain after
# slot/card deletion or retarget; forget is allowed only after a callback-free
# list walk proves that owner absent. All calls require the GC graph lock.
# Reentrant allocator callbacks cannot inspect a half-published table: busy
# queries scan the list, and a nested mutation taints the epoch until an
# authoritative empty-list clear. Neither object headers nor slot addresses
# establish negative membership.
define_global_ptr_null("pcc_py_gc_remembered_member_slots")
define_global_i64("pcc_py_gc_remembered_member_cap", 0)
define_global_i64("pcc_py_gc_remembered_member_count", 0)
define_global_i64("pcc_py_gc_remembered_member_used", 0)
define_global_i64("pcc_py_gc_remembered_member_incomplete", 0)
define_global_i64("pcc_py_gc_remembered_member_busy", 0)

# Exact owner set for GC4 store-buffer entries in both queues. note follows
# an enqueue, forget follows removal of every entry of that owner, and clear
# follows emptying both queues. Allocation failure (or an entry dropped by a
# failed medium flush) makes the epoch incomplete; queries then walk the
# queues until the next clear. All calls hold the GC graph lock. A pcc1 GC4
# compile walked an 8,384-entry store buffer on every object free and
# counted its distinct owners quadratically on every enqueue.
define_global_ptr_null("pcc_py_gc_store_buffer_member_slots")
define_global_i64("pcc_py_gc_store_buffer_member_cap", 0)
define_global_i64("pcc_py_gc_store_buffer_member_count", 0)
define_global_i64("pcc_py_gc_store_buffer_member_used", 0)
define_global_i64("pcc_py_gc_store_buffer_member_incomplete", 0)
# GC4 store-buffer entries by owner (an i64 multiplicity in the value word)
# and by recorded slot (presence). Both mirror the two store-buffer queues; a
# path that cannot keep them exact marks them incomplete, and callers walk
# the queues until the next clear.
define_global_ptr_null("pcc_py_gc_store_buffer_owner_slots")
define_global_i64("pcc_py_gc_store_buffer_owner_cap", 0)
define_global_i64("pcc_py_gc_store_buffer_owner_count", 0)
define_global_i64("pcc_py_gc_store_buffer_owner_used", 0)
define_global_ptr_null("pcc_py_gc_store_buffer_slot_slots")
define_global_i64("pcc_py_gc_store_buffer_slot_cap", 0)
define_global_i64("pcc_py_gc_store_buffer_slot_count", 0)
define_global_i64("pcc_py_gc_store_buffer_slot_used", 0)
define_global_i64("pcc_py_gc_store_buffer_index_incomplete", 0)



@c_abi_export("pcc_gc_index_py_hash_ptr")
def pcc_gc_index_py_hash_ptr(key: c_ptr) -> i64:
    # Fibonacci multiply: consecutive (bump-allocated) addresses previously
    # landed in consecutive slots and linear probing degenerated into giant
    # primary clusters (find_slot dominated GC3/GC4 profiles).
    # -7046029254386353131 == 0x9E3779B97F4A7C15 as a two's-complement i64.
    value: i64 = logical_shift_right_i64(ptr_diff(key, null()), 3)
    value = wrapping_mul_i64(value, -7046029254386353131)
    return value ^ logical_shift_right_i64(value, 32)


@c_abi_export("pcc_gc_index_published_cell")
def _index_published_cell(slots_cell: c_ptr) -> c_ptr:
    """The publication cell of an index read without the graph lock, else NULL.

    The GC4 load barrier (pcc_gc_load_ptr -> pcc_gc_backend4_slot_needs_resolve)
    looks up the forwarding and object indexes without the lock, and
    pcc_gc_pointer_is_managed probes the object and managed-pointer indexes
    with pcc_gc_index_py_seen. Their tables are published with their
    capacity in one record and retired, not freed, when replaced.
    """
    if ptr_eq(slots_cell, global_addr("pcc_py_gc_object_slots")) != 0:
        return global_addr("pcc_py_gc_object_published")
    if ptr_eq(slots_cell, global_addr("pcc_py_gc_managed_pointer_slots")) != 0:
        return global_addr("pcc_py_gc_managed_pointer_published")
    if ptr_eq(slots_cell, global_addr("pcc_py_gc_forwarding_slots")) != 0:
        return global_addr("pcc_py_gc_forwarding_published")
    if ptr_eq(slots_cell, global_addr("pcc_py_gc_forwarding_target_slots")) != 0:
        return global_addr("pcc_py_gc_forwarding_target_published")
    return null()


@c_abi_export("pcc_gc_index_retire")
def _index_retire(block) -> None:
    """Keep ``block`` until the holder of a stopped world frees it."""
    if ptr_is_null(block) != 0:
        return
    node = calloc(1, 16)
    if ptr_is_null(node) != 0:
        # A block that cannot be retired leaks: freeing it could free memory
        # a reader is probing.
        return
    _index_retire_prepared(block, node)


@c_abi_export("pcc_gc_index_retire_prepared")
def _index_retire_prepared(block: c_ptr, node: c_ptr) -> None:
    """Link an owned block and retirement node without allocating or freeing.

    The caller holds the graph lock and supplies two non-NULL allocations.
    Both remain owned by the retired list until stopped-world reclamation.
    """
    store_ptr(node, 0, global_load_ptr("pcc_py_gc_index_retired_tables"))
    store_ptr(node, 8, block)
    global_store_ptr("pcc_py_gc_index_retired_tables", node)


@c_abi_export("pcc_gc_index_table_publish")
def _index_table_publish(slots_cell: c_ptr, cap_cell: c_ptr, slots, cap: i64) -> None:
    """Install ``slots`` and ``cap``; the caller holds the graph lock.

    An index read without the lock also gets a new record {slots, cap}: a
    reader loads the record once, so it never pairs a table with another
    table's capacity (which would probe the wrong slots or past the end).
    The record it replaces is retired with the replaced table. Without a
    record (no memory) positive-only probes report unknown. The object-node
    lookup validates the authoritative table through its write generation;
    forwarding growth uses _forwarding_table_publish_prepared instead, since
    its node readers cannot treat an absent record as an exact miss.
    """
    write_generation: i64 = 0
    if ptr_eq(slots_cell, global_addr("pcc_py_gc_object_slots")) != 0:
        write_generation = _object_index_write_begin()
    if write_generation < 0:
        return
    store_ptr(slots_cell, 0, slots)
    store_i64(cap_cell, 0, cap)
    published_cell = _index_published_cell(slots_cell)
    if ptr_is_null(published_cell) != 0:
        if write_generation > 0:
            _object_index_write_end(write_generation)
        return
    record = null()
    if ptr_is_null(slots) == 0 and cap > 0:
        record = calloc(1, 16)
        if ptr_is_null(record) == 0:
            store_ptr(record, 0, slots)
            store_i64(record, 8, cap)
    old_record = load_ptr(published_cell, 0)
    atomic_store_i64(published_cell, 0, ptr_diff(record, null()), "release")
    _index_retire(old_record)
    if write_generation > 0:
        _object_index_write_end(write_generation)


@c_abi_export("pcc_gc_forwarding_table_publish_prepared")
def _forwarding_table_publish_prepared(
    slots_cell: c_ptr, cap_cell: c_ptr, slots, cap: i64, record
) -> None:
    """Ordinary rehash owns a reader record; retirement may allocate or leak.

    Strict preallocated commits call the same publication core, but supply
    their retirement nodes rather than entering this allocating wrapper.
    """
    old_record = _forwarding_table_publish_record(
        slots_cell, cap_cell, slots, cap, record
    )
    _index_retire(old_record)


@c_abi_export("pcc_gc_forwarding_table_publish_record")
def _forwarding_table_publish_record(
    slots_cell: c_ptr, cap_cell: c_ptr, slots: c_ptr, cap: i64, record: c_ptr
) -> c_ptr:
    """Publish an owned reader record and return the still-live old record.

    The graph owner prepared a non-NULL record before copying any slots.
    Its immutable {slots, cap} pair becomes visible in one release store.
    The caller must retire, never immediately free, the returned record.
    """
    store_ptr(record, 0, slots)
    store_i64(record, 8, cap)
    store_ptr(slots_cell, 0, slots)
    store_i64(cap_cell, 0, cap)
    published_cell = _index_published_cell(slots_cell)
    old_record = load_ptr(published_cell, 0)
    atomic_store_i64(published_cell, 0, ptr_diff(record, null()), "release")
    return old_record


@c_abi_export("pcc_gc_index_table_release")
def _index_table_release(slots_cell: c_ptr, table) -> None:
    """Free a replaced table, or retire it when unlocked readers may hold it."""
    if ptr_is_null(table) != 0:
        return
    if ptr_is_null(_index_published_cell(slots_cell)) != 0:
        free(table)
        return
    _index_retire(table)


@c_abi_export("pcc_gc_index_py_seen")
def pcc_gc_index_py_seen(published_cell: c_ptr, key: c_ptr, stride: i64) -> i64:
    """1 when ``key`` is in the index, read without the graph lock; 0 = unknown.

    For an index published through ``published_cell`` (_index_published_cell).
    ``stride`` is the slot size: 16 for key/node tables, 8 for the
    managed-pointer set. A 1 is exact: a slot only ever holds a key that was
    inserted, written with one 8-byte store, so finding ``key`` means it was
    present when the slot was read (a concurrent removal is the free of an
    object the caller still references, which no caller may race). A 0
    decides nothing: a backward-shift removal may move a key past the probe,
    so callers then take the locked lookup. The probe ends at an empty slot,
    which a table at most half full always has (a retired table is no longer
    written), and never runs past one lap.

    This module is freestanding, so its functions carry no implicit stop
    polls (pipeline.py): no thread parks between loading a record here and
    its last slot read. Every thread a stopped world parked or exited is
    therefore outside this probe, which is what lets the world's holder free
    retired tables (pcc_gc_index_reclaim_retired).
    """
    key_bits: i64 = ptr_diff(key, null())
    if key_bits == 0 or (key_bits & 1) != 0:
        return 0
    record_bits: i64 = atomic_load_i64(published_cell, 0, "acquire")
    if record_bits == 0:
        return 0
    record = int_to_ptr(record_bits)
    slots = load_ptr(record, 0)
    cap: i64 = load_i64(record, 8)
    mask: i64 = cap - 1
    index: i64 = pcc_gc_index_py_hash_ptr(key) & mask
    probes: i64 = 0
    while probes < cap:
        candidate: i64 = atomic_load_i64(slots, index * stride, "relaxed")
        if candidate == key_bits:
            return 1
        if candidate == 0:
            return 0
        index = (index + 1) & mask
        probes = probes + 1
    return 0


@c_abi_export("pcc_gc_index_py_find_published")
def pcc_gc_index_py_find_published(published_cell: c_ptr, key: c_ptr) -> c_ptr:
    """pcc_gc_index_py_find for an index that callers also read without the lock.

    The table and capacity come from one published record (see
    pcc_gc_index_py_seen). An unlocked caller can still pair a key with a
    node word that a concurrent backward-shift removal is moving; under the
    lock the answer is exact. The object index also has a generation-checked
    authoritative fallback when its optional publication record was OOM.
    """
    if ptr_is_null(key) or is_tagged_int(key):
        return null()
    record_bits: i64 = atomic_load_i64(published_cell, 0, "acquire")
    if record_bits == 0:
        if ptr_eq(published_cell, global_addr("pcc_py_gc_object_published")) != 0:
            return pcc_gc_object_index_find_unpublished(key)
        return null()
    record = int_to_ptr(record_bits)
    slots = load_ptr(record, 0)
    result: i64 = pcc_gc_index_py_find_slot(slots, load_i64(record, 8), key)
    if result < 0:
        return null()
    return load_ptr(slots, result * 16 + 8)


@c_abi_export("pcc_gc_object_index_find_unpublished")
def pcc_gc_object_index_find_unpublished(obj: c_ptr) -> c_ptr:
    """Read an authoritative object node with generation validation.

    Validate slots/capacity before dereferencing either, then validate the
    key/value pair after probing. The generation and retired-table protocol
    are the same as seen_stable. Do not dereference the returned node here:
    its lifetime still belongs to the caller's graph ownership/quiescence or
    separate guarantee. Unlocked probes remain no-park until they finish.
    Raw index writers do not poll or invoke managed callbacks, so this lookup
    must not be reentered inside the same thread's odd write generation.
    """
    if ptr_is_null(obj) != 0 or is_tagged_int(obj) != 0:
        return null()
    record = pcc_allocator_object_node_record_find(obj)
    if ptr_is_null(record) == 0:
        return _object_index_record_find(record, obj)
    sequence = global_addr("pcc_gc_object_index_generation")
    key_bits: i64 = ptr_diff(obj, null())
    while True:
        before: i64 = atomic_load_i64(sequence, 0, "acquire")
        if before < 0:
            pcc_platform_abort()
            return null()
        if (before & 1) != 0:
            continue
        slots = int_to_ptr(atomic_load_i64(global_addr("pcc_py_gc_object_slots"), 0, "relaxed"))
        cap: i64 = atomic_load_i64(global_addr("pcc_py_gc_object_cap"), 0, "relaxed")
        atomic_fence("acquire")
        if atomic_load_i64(sequence, 0, "relaxed") != before:
            continue
        found = null()
        if ptr_is_null(slots) == 0 and cap > 0:
            mask: i64 = cap - 1
            index: i64 = pcc_gc_index_py_hash_ptr(obj) & mask
            probes: i64 = 0
            while probes < cap:
                candidate: i64 = atomic_load_i64(slots, index * 16, "relaxed")
                if candidate == key_bits:
                    found = int_to_ptr(atomic_load_i64(slots, index * 16 + 8, "relaxed"))
                    break
                if candidate == 0:
                    break
                index = (index + 1) & mask
                probes = probes + 1
        atomic_fence("acquire")
        if atomic_load_i64(sequence, 0, "relaxed") == before:
            return found


@c_abi_export("pcc_gc_object_index_find_stable")
def pcc_gc_object_index_find_stable(obj: c_ptr) -> c_ptr:
    """Match key and node across concurrent shifts, without acquiring a lock.

    A non-NULL publication record does not stabilize its mutable key/node
    slots. Use the same versioned protocol as the no-record fallback. The
    caller must separately keep this object's node alive after the lookup
    and remain no-park through its use; this is not a node lifetime lease.
    """
    return pcc_gc_object_index_find_unpublished(obj)


@c_abi_export("pcc_gc_index_reclaim_retired")
def pcc_gc_index_reclaim_retired() -> i64:
    """Free the retired tables; returns how many.

    Only the holder of a stopped world may call this (see
    pcc_gc_reclaim_retired_index_tables): every other mutator is parked or
    exited, so none is inside an unlocked probe, and none can load a retired
    table again because its replacement was published before it was retired.
    """
    freed: i64 = 0
    node = global_load_ptr("pcc_py_gc_index_retired_tables")
    global_store_ptr("pcc_py_gc_index_retired_tables", null())
    while ptr_is_null(node) == 0:
        older = load_ptr(node, 0)
        free(load_ptr(node, 8))
        free(node)
        freed = freed + 1
        node = older
    return freed


@c_abi_export("pcc_gc_index_slot_size")
def pcc_gc_index_slot_size() -> i64:
    """Bytes per opaque index slot, also used by preallocated GC plans."""
    return 16


@c_abi_export("pcc_gc_index_py_next_pow2")
def pcc_gc_index_py_next_pow2(value: i64) -> i64:
    if value < 8:
        return 8
    power: i64 = 1
    while power < value:
        power = power * 2
    return power


@c_abi_export("pcc_gc_index_py_rehash_capacity")
def pcc_gc_index_py_rehash_capacity(
    cap: i64, count: i64, minimum: i64
) -> i64:
    desired: i64 = (count + 1) * 4
    # At the half-full growth boundary, rounding 4 * (count + 1)
    # up to a power of two quadruples the old capacity. A doubled table
    # already restores quarter occupancy and preserves lookup headroom.
    if count + 1 > logical_shift_right_i64(cap, 1):
        desired = (count + 1) * 2
    if desired < minimum:
        desired = minimum
    compact: i64 = pcc_gc_index_py_next_pow2(desired)
    if count + 1 > logical_shift_right_i64(cap, 1):
        grown: i64 = cap * 2
        if grown > compact:
            return grown
        return compact
    if compact < cap:
        return compact
    return cap


@c_abi_export("pcc_gc_index_py_find_slot")
def pcc_gc_index_py_find_slot(slots: c_ptr, cap: i64, key: c_ptr) -> i64:
    # Non-negative means occupied; negative encodes ``-insertion_index - 1``.
    # Backward-shift deletion keeps probe chains gap-free, so slot state is
    # only 0 (empty) or 1 (occupied): churn workloads no longer accumulate
    # tombstones that force same-capacity rehashes (calloc+memset dominated
    # the GC4 longrun profile) or lengthen probe runs.
    mask: i64 = cap - 1
    index: i64 = pcc_gc_index_py_hash_ptr(key) & mask
    while True:
        offset: i64 = index * 16
        candidate = load_ptr(slots, offset)
        if ptr_is_null(candidate) != 0:
            return -index - 1
        if ptr_eq(candidate, key):
            return index
        index = (index + 1) & mask


@c_abi_export("pcc_gc_index_py_rehash_slots")
def pcc_gc_index_py_rehash_slots(
    slots_cell: c_ptr,
    cap_cell: c_ptr,
    used_cell: c_ptr,
    requested_cap: i64,
) -> i64:
    write_generation: i64 = 0
    if ptr_eq(slots_cell, global_addr("pcc_py_gc_object_slots")) != 0:
        write_generation = _object_index_write_begin()
    if write_generation < 0:
        return -1
    new_cap: i64 = pcc_gc_index_py_next_pow2(requested_cap)
    new_slots = calloc(new_cap, 16)
    if ptr_is_null(new_slots):
        if write_generation > 0:
            _object_index_write_end(write_generation)
        return -1

    record = null()
    if (
        ptr_eq(slots_cell, global_addr("pcc_py_gc_forwarding_slots")) != 0
        or ptr_eq(slots_cell, global_addr("pcc_py_gc_forwarding_target_slots")) != 0
    ):
        record = calloc(1, 16)
        if ptr_is_null(record) != 0:
            free(new_slots)
            return -1

    old_slots = load_ptr(slots_cell, 0)
    old_cap: i64 = load_i64(cap_cell, 0)
    new_used: i64 = 0
    if ptr_is_null(old_slots) == 0:
        index: i64 = 0
        while index < old_cap:
            old_offset: i64 = index * 16
            if (
                ptr_is_null(load_ptr(old_slots, old_offset)) == 0
            ):
                key = load_ptr(old_slots, old_offset)
                result: i64 = pcc_gc_index_py_find_slot(new_slots, new_cap, key)
                new_index: i64 = -result - 1
                new_offset: i64 = new_index * 16
                store_ptr(new_slots, new_offset, key)
                store_ptr(
                    new_slots,
                    new_offset + 8,
                    load_ptr(old_slots, old_offset + 8),
                )
                new_used = new_used + 1
            index = index + 1

    if ptr_is_null(record) == 0:
        _forwarding_table_publish_prepared(
            slots_cell, cap_cell, new_slots, new_cap, record
        )
    else:
        _index_table_publish(slots_cell, cap_cell, new_slots, new_cap)
    store_i64(used_cell, 0, new_used)
    _index_table_release(slots_cell, old_slots)
    if write_generation > 0:
        _object_index_write_end(write_generation)
    return 0


@c_abi_export("pcc_gc_index_py_find")
def pcc_gc_index_py_find(
    slots_cell: c_ptr, cap_cell: c_ptr, key: c_ptr, reject_tagged: i64
) -> c_ptr:
    slots = load_ptr(slots_cell, 0)
    if ptr_is_null(slots) or ptr_is_null(key):
        return null()
    if reject_tagged != 0 and is_tagged_int(key):
        return null()
    result: i64 = pcc_gc_index_py_find_slot(slots, load_i64(cap_cell, 0), key)
    if result < 0:
        return null()
    return load_ptr(
        slots,
        result * 16 + 8,
    )


@c_abi_export("pcc_gc_index_py_insert")
def pcc_gc_index_py_insert(
    slots_cell: c_ptr,
    cap_cell: c_ptr,
    count_cell: c_ptr,
    used_cell: c_ptr,
    key: c_ptr,
    node: c_ptr,
    reject_tagged: i64,
    require_node: i64,
    initial_cap: i64,
) -> i64:
    write_generation: i64 = 0
    if ptr_eq(slots_cell, global_addr("pcc_py_gc_object_slots")) != 0:
        write_generation = _object_index_write_begin()
    if write_generation < 0:
        return -1
    if ptr_is_null(key):
        if write_generation > 0:
            _object_index_write_end(write_generation)
        return -1
    if reject_tagged != 0 and is_tagged_int(key):
        if write_generation > 0:
            _object_index_write_end(write_generation)
        return -1
    if require_node != 0 and ptr_is_null(node):
        if write_generation > 0:
            _object_index_write_end(write_generation)
        return -1

    slots = load_ptr(slots_cell, 0)
    if ptr_is_null(slots):
        if (
            pcc_gc_index_py_rehash_slots(
                slots_cell, cap_cell, used_cell, initial_cap
            )
            != 0
        ):
            if write_generation > 0:
                _object_index_write_end(write_generation)
            return -1
        slots = load_ptr(slots_cell, 0)

    cap: i64 = load_i64(cap_cell, 0)
    result: i64 = pcc_gc_index_py_find_slot(slots, cap, key)
    if result >= 0:
        if write_generation > 0:
            _object_index_write_end(write_generation)
        return 0

    used: i64 = load_i64(used_cell, 0)
    count: i64 = load_i64(count_cell, 0)
    if used + 1 > logical_shift_right_i64(cap, 1):
        new_cap: i64 = pcc_gc_index_py_rehash_capacity(cap, count, initial_cap)
        if (
            pcc_gc_index_py_rehash_slots(
                slots_cell, cap_cell, used_cell, new_cap
            )
            != 0
        ):
            if write_generation > 0:
                _object_index_write_end(write_generation)
            return -1
        slots = load_ptr(slots_cell, 0)
        cap = load_i64(cap_cell, 0)
        used = load_i64(used_cell, 0)
        result = pcc_gc_index_py_find_slot(slots, cap, key)

    index: i64 = -result - 1
    offset: i64 = index * 16
    if ptr_is_null(load_ptr(slots, offset)) != 0:
        store_i64(used_cell, 0, used + 1)
    store_ptr(slots, offset, key)
    store_ptr(slots, offset + 8, node)
    store_i64(count_cell, 0, count + 1)
    if write_generation > 0:
        _object_index_write_end(write_generation)
    return 1


@c_abi_export("pcc_gc_index_py_replace_raw")
def pcc_gc_index_py_replace_raw(
    slots_cell: c_ptr,
    cap_cell: c_ptr,
    count_cell: c_ptr,
    used_cell: c_ptr,
    key: c_ptr,
    node: c_ptr,
    initial_cap: i64,
) -> c_ptr:
    write_generation: i64 = 0
    if ptr_eq(slots_cell, global_addr("pcc_py_gc_object_slots")) != 0:
        write_generation = _object_index_write_begin()
    if write_generation < 0:
        return null()
    if ptr_is_null(key) or ptr_is_null(node):
        if write_generation > 0:
            _object_index_write_end(write_generation)
        return node

    slots = load_ptr(slots_cell, 0)
    if ptr_is_null(slots):
        if (
            pcc_gc_index_py_rehash_slots(
                slots_cell, cap_cell, used_cell, initial_cap
            )
            != 0
        ):
            if write_generation > 0:
                _object_index_write_end(write_generation)
            return node
        slots = load_ptr(slots_cell, 0)

    cap: i64 = load_i64(cap_cell, 0)
    result: i64 = pcc_gc_index_py_find_slot(slots, cap, key)
    if result >= 0:
        offset: i64 = result * 16
        old = load_ptr(slots, offset + 8)
        store_ptr(slots, offset + 8, node)
        if write_generation > 0:
            _object_index_write_end(write_generation)
        return old

    used: i64 = load_i64(used_cell, 0)
    count: i64 = load_i64(count_cell, 0)
    if used + 1 > logical_shift_right_i64(cap, 1):
        new_cap: i64 = pcc_gc_index_py_rehash_capacity(cap, count, initial_cap)
        if (
            pcc_gc_index_py_rehash_slots(
                slots_cell, cap_cell, used_cell, new_cap
            )
            != 0
        ):
            if write_generation > 0:
                _object_index_write_end(write_generation)
            return node
        slots = load_ptr(slots_cell, 0)
        cap = load_i64(cap_cell, 0)
        used = load_i64(used_cell, 0)
        result = pcc_gc_index_py_find_slot(slots, cap, key)

    index: i64 = -result - 1
    offset = index * 16
    if ptr_is_null(load_ptr(slots, offset)) != 0:
        store_i64(used_cell, 0, used + 1)
    store_ptr(slots, offset, key)
    store_ptr(slots, offset + 8, node)
    store_i64(count_cell, 0, count + 1)
    if write_generation > 0:
        _object_index_write_end(write_generation)
    return null()


@c_abi_export("pcc_gc_index_py_remove")
def pcc_gc_index_py_remove(
    slots_cell: c_ptr,
    cap_cell: c_ptr,
    count_cell: c_ptr,
    used_cell: c_ptr,
    key: c_ptr,
    reject_tagged: i64,
) -> c_ptr:
    write_generation: i64 = 0
    if ptr_eq(slots_cell, global_addr("pcc_py_gc_object_slots")) != 0:
        write_generation = _object_index_write_begin()
    if write_generation < 0:
        return null()
    slots = load_ptr(slots_cell, 0)
    if ptr_is_null(slots) or ptr_is_null(key):
        if write_generation > 0:
            _object_index_write_end(write_generation)
        return null()
    if reject_tagged != 0 and is_tagged_int(key):
        if write_generation > 0:
            _object_index_write_end(write_generation)
        return null()
    # An empty index cannot hold the key; every object free probes the
    # identity index this way, and almost no program registers identities.
    if load_i64(count_cell, 0) <= 0:
        if write_generation > 0:
            _object_index_write_end(write_generation)
        return null()
    cap: i64 = load_i64(cap_cell, 0)
    result: i64 = pcc_gc_index_py_find_slot(slots, cap, key)
    if result < 0:
        if write_generation > 0:
            _object_index_write_end(write_generation)
        return null()
    node = load_ptr(slots, result * 16 + 8)
    # Backward-shift deletion: close the probe-chain gap instead of writing
    # a tombstone. An entry at ``probe`` (home slot ``home``) may fill the
    # hole iff its home lies cyclically outside (hole, probe], i.e.
    # (probe - home) mod cap >= (probe - hole) mod cap. Loop cost is the
    # probe-run length past the hole (short at <=50% load with the
    # Fibonacci hash). No engine caller iterates slots across removes, so
    # moving entries here is safe for every index instance.
    mask: i64 = cap - 1
    hole: i64 = result
    probe: i64 = result
    done: i64 = 0
    while done == 0:
        probe = (probe + 1) & mask
        probe_off: i64 = probe * 16
        if ptr_is_null(load_ptr(slots, probe_off)) != 0:
            done: i64 = 1
        else:
            probe_key = load_ptr(slots, probe_off)
            home: i64 = pcc_gc_index_py_hash_ptr(probe_key) & mask
            if ((probe - home) & mask) >= ((probe - hole) & mask):
                hole_off: i64 = hole * 16
                store_ptr(slots, hole_off, probe_key)
                store_ptr(
                    slots,
                    hole_off + 8,
                    load_ptr(slots, probe_off + 8),
                )
                hole = probe
    clear_off: i64 = hole * 16
    store_ptr(slots, clear_off, null())
    store_ptr(slots, clear_off + 8, null())
    store_i64(count_cell, 0, load_i64(count_cell, 0) - 1)
    store_i64(used_cell, 0, load_i64(used_cell, 0) - 1)
    if write_generation > 0:
        _object_index_write_end(write_generation)
    return node


@c_abi_export("pcc_gc_index_py_clear")
def pcc_gc_index_py_clear(
    slots_cell: c_ptr,
    cap_cell: c_ptr,
    count_cell: c_ptr,
    used_cell: c_ptr,
) -> None:
    write_generation: i64 = 0
    if ptr_eq(slots_cell, global_addr("pcc_py_gc_object_slots")) != 0:
        write_generation = _object_index_write_begin()
    if write_generation < 0:
        return
    old_slots = load_ptr(slots_cell, 0)
    _index_table_publish(slots_cell, cap_cell, null(), 0)
    store_i64(count_cell, 0, 0)
    store_i64(used_cell, 0, 0)
    _index_table_release(slots_cell, old_slots)
    if write_generation > 0:
        _object_index_write_end(write_generation)


@c_abi_export("pcc_gc_managed_pointer_find_slot")
def _managed_pointer_find_slot(slots, cap: i64, key) -> i64:
    # Non-negative means occupied; negative encodes ``-insertion_index - 1``.
    mask: i64 = cap - 1
    index: i64 = pcc_gc_index_py_hash_ptr(key) & mask
    while True:
        candidate = load_ptr(slots, index * 8)
        if ptr_is_null(candidate) != 0:
            return -index - 1
        if ptr_eq(candidate, key) != 0:
            return index
        index = (index + 1) & mask


@c_abi_export("pcc_gc_managed_pointer_rehash")
def _managed_pointer_rehash(requested_cap: i64) -> i64:
    new_cap: i64 = pcc_gc_index_py_next_pow2(requested_cap)
    new_slots = calloc(new_cap, 8)
    if ptr_is_null(new_slots) != 0:
        return -1
    slots_cell = global_addr("pcc_py_gc_managed_pointer_slots")
    old_slots = load_ptr(slots_cell, 0)
    old_cap: i64 = load_i64(global_addr("pcc_py_gc_managed_pointer_cap"), 0)
    index: i64 = 0
    while index < old_cap:
        key = load_ptr(old_slots, index * 8)
        if ptr_is_null(key) == 0:
            result: i64 = _managed_pointer_find_slot(new_slots, new_cap, key)
            store_ptr(new_slots, (-result - 1) * 8, key)
        index = index + 1
    _index_table_publish(
        slots_cell, global_addr("pcc_py_gc_managed_pointer_cap"), new_slots, new_cap
    )
    _index_table_release(slots_cell, old_slots)
    return 0


@c_abi_export("pcc_gc_managed_pointer_index_seen")
def pcc_gc_managed_pointer_index_seen(obj) -> i64:
    """1 when ``obj`` is in the managed-pointer set, without the graph lock.

    0 = unknown; see pcc_gc_index_py_seen.
    """
    return pcc_gc_index_py_seen(
        global_addr("pcc_py_gc_managed_pointer_published"), obj, 8
    )


@c_abi_export("pcc_gc_object_index_seen")
def pcc_gc_object_index_seen(obj) -> i64:
    """1 when ``obj`` has a GC1-4 object node, without the graph lock.

    0 = unknown; see pcc_gc_index_py_seen.
    """
    if ptr_is_null(obj) != 0 or is_tagged_int(obj) != 0:
        return 0
    record = pcc_allocator_object_node_record_find(obj)
    if ptr_is_null(record) == 0:
        if ptr_is_null(_object_index_record_find(record, obj)) == 0:
            return 1
        return 0
    return pcc_gc_index_py_seen(
        global_addr("pcc_py_gc_object_published"), obj, 16
    )


@c_abi_export("pcc_gc_managed_pointer_index_contains")
def pcc_gc_managed_pointer_index_contains(obj) -> i64:
    slots = global_load_ptr("pcc_py_gc_managed_pointer_slots")
    if ptr_is_null(slots) != 0 or ptr_is_null(obj) != 0:
        return 0
    if is_tagged_int(obj) != 0:
        return 0
    result: i64 = _managed_pointer_find_slot(
        slots,
        load_i64(global_addr("pcc_py_gc_managed_pointer_cap"), 0),
        obj,
    )
    if result >= 0:
        return 1
    return 0


@c_abi_export("pcc_gc_managed_pointer_index_insert")
def pcc_gc_managed_pointer_index_insert(obj) -> i64:
    if ptr_is_null(obj) != 0 or is_tagged_int(obj) != 0:
        return -1
    slots = global_load_ptr("pcc_py_gc_managed_pointer_slots")
    if ptr_is_null(slots) != 0:
        if _managed_pointer_rehash(256) != 0:
            return -1
        slots = global_load_ptr("pcc_py_gc_managed_pointer_slots")
    cap: i64 = load_i64(global_addr("pcc_py_gc_managed_pointer_cap"), 0)
    result: i64 = _managed_pointer_find_slot(slots, cap, obj)
    if result >= 0:
        return 0
    count: i64 = load_i64(global_addr("pcc_py_gc_managed_pointer_count"), 0)
    if count + 1 > logical_shift_right_i64(cap, 1):
        if _managed_pointer_rehash(cap * 2) != 0:
            return -1
        slots = global_load_ptr("pcc_py_gc_managed_pointer_slots")
        cap = load_i64(global_addr("pcc_py_gc_managed_pointer_cap"), 0)
        result = _managed_pointer_find_slot(slots, cap, obj)
    store_ptr(slots, (-result - 1) * 8, obj)
    store_i64(global_addr("pcc_py_gc_managed_pointer_count"), 0, count + 1)
    return 1


@c_abi_export("pcc_gc_managed_pointer_index_remove")
def pcc_gc_managed_pointer_index_remove(obj) -> i64:
    slots = global_load_ptr("pcc_py_gc_managed_pointer_slots")
    if ptr_is_null(slots) != 0 or ptr_is_null(obj) != 0:
        return 0
    if is_tagged_int(obj) != 0:
        return 0
    cap: i64 = load_i64(global_addr("pcc_py_gc_managed_pointer_cap"), 0)
    hole: i64 = _managed_pointer_find_slot(slots, cap, obj)
    if hole < 0:
        return 0
    mask: i64 = cap - 1
    probe: i64 = hole
    done: i64 = 0
    while done == 0:
        probe = (probe + 1) & mask
        key = load_ptr(slots, probe * 8)
        if ptr_is_null(key) != 0:
            done: i64 = 1
        else:
            home: i64 = pcc_gc_index_py_hash_ptr(key) & mask
            if ((probe - home) & mask) >= ((probe - hole) & mask):
                store_ptr(slots, hole * 8, key)
                hole = probe
    store_ptr(slots, hole * 8, null())
    count: i64 = load_i64(global_addr("pcc_py_gc_managed_pointer_count"), 0)
    store_i64(global_addr("pcc_py_gc_managed_pointer_count"), 0, count - 1)
    return 1


@c_abi_export("pcc_gc_managed_pointer_index_enumerate")
def pcc_gc_managed_pointer_index_enumerate(out, capacity: i64, required_flags: i64) -> i64:
    """Collect the registered objects outside object slabs (large objects and
    other per-object registrations) whose header flags hold every bit of
    ``required_flags``. GC0 registers its large objects here; the tracing
    collectors index every object in their own object index instead.

    Same contract as pcc_allocator_object_cells_enumerate: at most
    ``capacity`` pointers go to ``out``, the return value counts every match,
    and the caller has stopped the world. Removal back-shifts entries rather
    than leaving tombstones, so every non-null slot is a registered object.
    """
    slots = global_load_ptr("pcc_py_gc_managed_pointer_slots")
    if ptr_is_null(slots) != 0:
        return 0
    cap: i64 = load_i64(global_addr("pcc_py_gc_managed_pointer_cap"), 0)
    total: i64 = 0
    index: i64 = 0
    while index < cap:
        obj = load_ptr(slots, index * 8)
        if ptr_is_null(obj) == 0:
            if (load_i32(obj, 12) & required_flags) == required_flags:
                if total < capacity:
                    store_ptr(out, total * 8, obj)
                total = total + 1
        index = index + 1
    return total


@c_abi_export("pcc_gc_managed_pointer_index_enumerate_slice")
def pcc_gc_managed_pointer_index_enumerate_slice(
    out, capacity: i64, required_flags: i64, excluded_flags: i64, cursor, budget: i64
) -> i64:
    """A bounded part of pcc_gc_managed_pointer_index_enumerate, with the
    contract of pcc_allocator_object_cells_enumerate_slice. ``cursor`` is
    three words: the slot array the position belongs to, the next slot, and
    1 once the array has been walked to the end. A removal between two
    calls back-shifts entries, which can hide one from this walk.
    """
    slots = global_load_ptr("pcc_py_gc_managed_pointer_slots")
    if ptr_is_null(slots) != 0:
        store_i64(cursor, 16, 1)
        return 0
    if ptr_diff(slots, null()) != load_i64(cursor, 0):
        store_i64(cursor, 0, ptr_diff(slots, null()))
        store_i64(cursor, 8, 0)
    cap: i64 = load_i64(global_addr("pcc_py_gc_managed_pointer_cap"), 0)
    index: i64 = load_i64(cursor, 8)
    total: i64 = 0
    examined: i64 = 0
    while index < cap and total < capacity and examined < budget:
        obj = load_ptr(slots, index * 8)
        if ptr_is_null(obj) == 0:
            flags: i64 = load_i32(obj, 12)
            if (flags & required_flags) == required_flags and (flags & excluded_flags) == 0:
                store_ptr(out, total * 8, obj)
                total = total + 1
        index = index + 1
        examined = examined + 1
    store_i64(cursor, 8, index)
    if index >= cap:
        store_i64(cursor, 16, 1)
    return total


@c_abi_export("py_gc_index_find")
def py_gc_index_find(obj: c_ptr) -> c_ptr:
    side = pcc_allocator_object_side_slot(obj, 0)
    if ptr_is_null(side) == 0:
        return int_to_ptr(atomic_load_i64(side, 0, "acquire"))
    # Not an object cell, or its slab never tracked anything: in the latter
    # case its shard hash table cannot hold the key either and the probe misses.
    cells = pcc_gc_tracked_primary_index_cells(obj)
    return pcc_gc_index_py_find(
        ptr_add(cells, _PRIMARY_SLOTS),
        ptr_add(cells, _PRIMARY_CAPACITY),
        obj,
        1,
    )


@c_abi_export("py_gc_index_insert")
def py_gc_index_insert(obj: c_ptr, node: c_ptr) -> i64:
    if ptr_is_null(obj) != 0 or is_tagged_int(obj):
        return -1
    side = pcc_allocator_object_side_slot(obj, 1)
    if ptr_is_null(side) == 0:
        if atomic_load_i64(side, 0, "acquire") != 0:
            return 0
        # A side word uses NULL for "not tracked", so it cannot hold one.
        if ptr_is_null(node):
            return -1
        # A concurrent full-view reader can acquire this published word
        # without the shard. Its node's block outlives that reader.
        atomic_store_i64(side, 0, ptr_diff(node, null()), "release")
        return 1
    # An object cell whose slab side array could not be mapped fails like a
    # hash growth failure; it must never land in the hash table, where
    # lookups through a later side array would not see it.
    if ptr_is_null(pcc_allocator_granule_object_slot(obj)) == 0:
        return -1
    cells = pcc_gc_tracked_primary_index_cells(obj)
    return pcc_gc_index_py_insert(
        ptr_add(cells, _PRIMARY_SLOTS),
        ptr_add(cells, _PRIMARY_CAPACITY),
        ptr_add(cells, _PRIMARY_COUNT),
        ptr_add(cells, _PRIMARY_USED),
        obj,
        node,
        1,
        0,
        256,
    )


@c_abi_export("py_gc_index_remove")
def py_gc_index_remove(obj: c_ptr) -> c_ptr:
    side = pcc_allocator_object_side_slot(obj, 0)
    if ptr_is_null(side) == 0:
        node = int_to_ptr(atomic_load_i64(side, 0, "acquire"))
        atomic_store_i64(side, 0, 0, "release")
        return node
    cells = pcc_gc_tracked_primary_index_cells(obj)
    return pcc_gc_index_py_remove(
        ptr_add(cells, _PRIMARY_SLOTS),
        ptr_add(cells, _PRIMARY_CAPACITY),
        ptr_add(cells, _PRIMARY_COUNT),
        ptr_add(cells, _PRIMARY_USED),
        obj,
        1,
    )


@c_abi_export("pcc_gc_object_index_find_once")
def _object_index_find_once(obj: c_ptr) -> c_ptr:
    if ptr_is_null(obj) != 0 or is_tagged_int(obj) != 0:
        return null()
    record = pcc_allocator_object_node_record_find(obj)
    if ptr_is_null(record) == 0:
        return _object_index_record_find(record, obj)
    return pcc_gc_index_py_find_published(
        global_addr("pcc_py_gc_object_published"), obj
    )


@c_abi_export("pcc_gc_object_index_find")
def pcc_gc_object_index_find(obj: c_ptr) -> c_ptr:
    # NULL and tagged integers are never registered: answer without reading
    # any table, record or the staging word.
    if ptr_is_null(obj) != 0 or is_tagged_int(obj) != 0:
        return null()
    node = _object_index_find_once(obj)
    if ptr_is_null(node) == 0:
        return node
    # A count-free GC1/GC2 allocation may still be staged in its thread's
    # ring. The lock holder registers the staged objects and looks again;
    # any other miss stands (freestanding_gc_alloc_stage). A collector that
    # does not stage reads the one enable word and keeps its miss: a
    # stopped mark or sweep misses once for every immortal referent.
    return node


@c_abi_export("pcc_gc_object_index_remove")
def pcc_gc_object_index_remove(obj: c_ptr) -> c_ptr:
    if ptr_is_null(obj) == 0 and is_tagged_int(obj) == 0:
        record = pcc_allocator_object_node_record_find(obj)
        if ptr_is_null(record) == 0:
            if ptr_is_null(_object_index_record_find(record, obj)) != 0:
                return null()
            atomic_store_i64(record, RECORD_INDEX_KEY, 0, "release")
            return record
    return pcc_gc_index_py_remove(
        global_addr("pcc_py_gc_object_slots"),
        global_addr("pcc_py_gc_object_cap"),
        global_addr("pcc_py_gc_object_count"),
        global_addr("pcc_py_gc_object_used"),
        obj,
        1,
    )


# Three pointer cells shared with forwarding_install_plan's source/target
# metadata: a reader record, an old-record retire node, an old-slots retire node.
_FORWARDING_META_RECORD: i64 = 0
_FORWARDING_META_RETIRE_RECORD: i64 = 8
_FORWARDING_META_RETIRE_SLOTS: i64 = 16


@c_abi_export("pcc_gc_forwarding_index_find")
def pcc_gc_forwarding_index_find(obj: c_ptr) -> c_ptr:
    return pcc_gc_index_py_find_published(
        global_addr("pcc_py_gc_forwarding_published"), obj
    )


@c_abi_export("pcc_gc_forwarding_target_index_find")
def pcc_gc_forwarding_target_index_find(obj: c_ptr) -> c_ptr:
    return pcc_gc_index_py_find_published(
        global_addr("pcc_py_gc_forwarding_target_published"), obj
    )


@c_abi_export("pcc_gc_identity_index_find")
def pcc_gc_identity_index_find(obj: c_ptr) -> c_ptr:
    return pcc_gc_index_py_find(
        global_addr("pcc_py_gc_identity_slots"),
        global_addr("pcc_py_gc_identity_cap"),
        obj,
        1,
    )


@c_abi_export("pcc_gc_identity_index_insert")
def pcc_gc_identity_index_insert(obj: c_ptr, node: c_ptr) -> i64:
    return pcc_gc_index_py_insert(
        global_addr("pcc_py_gc_identity_slots"),
        global_addr("pcc_py_gc_identity_cap"),
        global_addr("pcc_py_gc_identity_count"),
        global_addr("pcc_py_gc_identity_used"),
        obj,
        node,
        1,
        0,
        256,
    )


@c_abi_export("pcc_gc_identity_index_remove")
def pcc_gc_identity_index_remove(obj: c_ptr) -> c_ptr:
    return pcc_gc_index_py_remove(
        global_addr("pcc_py_gc_identity_slots"),
        global_addr("pcc_py_gc_identity_cap"),
        global_addr("pcc_py_gc_identity_count"),
        global_addr("pcc_py_gc_identity_used"),
        obj,
        1,
    )


@c_abi_export("pcc_gc_identity_index_clear")
def pcc_gc_identity_index_clear() -> None:
    pcc_gc_index_py_clear(
        global_addr("pcc_py_gc_identity_slots"),
        global_addr("pcc_py_gc_identity_cap"),
        global_addr("pcc_py_gc_identity_count"),
        global_addr("pcc_py_gc_identity_used"),
    )


@c_abi_export("pcc_gc_frame_index_find")
def pcc_gc_frame_index_find(slots: c_ptr) -> c_ptr:
    return pcc_gc_index_py_find(
        global_addr("pcc_py_gc_frame_slots"),
        global_addr("pcc_py_gc_frame_cap"),
        slots,
        0,
    )


@c_abi_export("pcc_gc_frame_index_plan_capacity")
def pcc_gc_frame_index_plan_capacity(extra: i64) -> i64:
    if extra <= 0:
        return -1
    cap: i64 = load_i64(global_addr("pcc_py_gc_frame_cap"), 0)
    count: i64 = load_i64(global_addr("pcc_py_gc_frame_count"), 0)
    used: i64 = load_i64(global_addr("pcc_py_gc_frame_used"), 0)
    if cap > 0 and used + extra <= logical_shift_right_i64(cap, 1):
        return 0
    wanted: i64 = count + extra
    desired: i64 = wanted * 4
    if cap > 0 and wanted > logical_shift_right_i64(cap, 1):
        desired = wanted * 2
    if desired < 256:
        desired = 256
    capacity: i64 = pcc_gc_index_py_next_pow2(desired)
    if cap > 0 and wanted > logical_shift_right_i64(cap, 1):
        grown: i64 = cap * 2
        if grown > capacity:
            capacity = grown
    return capacity


@c_abi_export("pcc_gc_frame_index_plan_commit")
def pcc_gc_frame_index_plan_commit(
    prepared_slots_io: c_ptr,
    prepared_cap: i64,
    extra: i64,
) -> i64:
    if ptr_is_null(prepared_slots_io) != 0:
        return -1
    required: i64 = pcc_gc_frame_index_plan_capacity(extra)
    if required < 0:
        return -1
    if required == 0:
        return 0
    new_slots = load_ptr(prepared_slots_io, 0)
    if ptr_is_null(new_slots) != 0 or prepared_cap < required:
        return -1

    slots_cell = global_addr("pcc_py_gc_frame_slots")
    cap_cell = global_addr("pcc_py_gc_frame_cap")
    used_cell = global_addr("pcc_py_gc_frame_used")
    old_slots = load_ptr(slots_cell, 0)
    old_cap: i64 = load_i64(cap_cell, 0)
    new_used: i64 = 0
    index: i64 = 0
    while index < old_cap:
        old_offset: i64 = index * 16
        if ptr_is_null(load_ptr(old_slots, old_offset)) == 0:
            key = load_ptr(old_slots, old_offset)
            result: i64 = pcc_gc_index_py_find_slot(
                new_slots, prepared_cap, key
            )
            new_offset: i64 = (-result - 1) * 16
            store_ptr(new_slots, new_offset, key)
            store_ptr(
                new_slots,
                new_offset + 8,
                load_ptr(old_slots, old_offset + 8),
            )
            new_used = new_used + 1
        index = index + 1
    _index_table_publish(slots_cell, cap_cell, new_slots, prepared_cap)
    store_i64(used_cell, 0, new_used)
    store_ptr(prepared_slots_io, 0, old_slots)
    return 1


@c_abi_export("pcc_gc_frame_index_insert")
def pcc_gc_frame_index_insert(slots: c_ptr, node: c_ptr) -> i64:
    return pcc_gc_index_py_insert(
        global_addr("pcc_py_gc_frame_slots"),
        global_addr("pcc_py_gc_frame_cap"),
        global_addr("pcc_py_gc_frame_count"),
        global_addr("pcc_py_gc_frame_used"),
        slots,
        node,
        0,
        0,
        256,
    )


@c_abi_export("pcc_gc_frame_index_replace")
def pcc_gc_frame_index_replace(slots: c_ptr, node: c_ptr) -> c_ptr:
    return pcc_gc_index_py_replace_raw(
        global_addr("pcc_py_gc_frame_slots"),
        global_addr("pcc_py_gc_frame_cap"),
        global_addr("pcc_py_gc_frame_count"),
        global_addr("pcc_py_gc_frame_used"),
        slots,
        node,
        256,
    )


@c_abi_export("pcc_gc_frame_index_replace_preallocated")
def pcc_gc_frame_index_replace_preallocated(
    slots: c_ptr, node: c_ptr
) -> c_ptr:
    if ptr_is_null(slots) != 0 or ptr_is_null(node) != 0:
        return node
    table = global_load_ptr("pcc_py_gc_frame_slots")
    if ptr_is_null(table) != 0:
        return node
    cap: i64 = load_i64(global_addr("pcc_py_gc_frame_cap"), 0)
    result: i64 = pcc_gc_index_py_find_slot(table, cap, slots)
    if result >= 0:
        offset: i64 = result * 16
        old = load_ptr(table, offset + 8)
        store_ptr(table, offset + 8, node)
        return old
    used: i64 = load_i64(global_addr("pcc_py_gc_frame_used"), 0)
    if used + 1 > logical_shift_right_i64(cap, 1):
        return node
    count: i64 = load_i64(global_addr("pcc_py_gc_frame_count"), 0)
    offset = (-result - 1) * 16
    store_ptr(table, offset, slots)
    store_ptr(table, offset + 8, node)
    store_i64(global_addr("pcc_py_gc_frame_used"), 0, used + 1)
    store_i64(global_addr("pcc_py_gc_frame_count"), 0, count + 1)
    return null()


@c_abi_export("pcc_gc_frame_index_remove")
def pcc_gc_frame_index_remove(slots: c_ptr) -> c_ptr:
    return pcc_gc_index_py_remove(
        global_addr("pcc_py_gc_frame_slots"),
        global_addr("pcc_py_gc_frame_cap"),
        global_addr("pcc_py_gc_frame_count"),
        global_addr("pcc_py_gc_frame_used"),
        slots,
        0,
    )


@c_abi_export("pcc_gc_frame_index_clear")
def pcc_gc_frame_index_clear() -> None:
    pcc_gc_index_py_clear(
        global_addr("pcc_py_gc_frame_slots"),
        global_addr("pcc_py_gc_frame_cap"),
        global_addr("pcc_py_gc_frame_count"),
        global_addr("pcc_py_gc_frame_used"),
    )


@c_abi_export("pcc_gc_zpage_owner_index_find")
def pcc_gc_zpage_owner_index_find(obj: c_ptr) -> c_ptr:
    return pcc_gc_index_py_find(
        global_addr("pcc_py_gc_zpage_owner_slots"),
        global_addr("pcc_py_gc_zpage_owner_cap"),
        obj,
        1,
    )


@c_abi_export("pcc_gc_ptr_index_tls_pool_drain")
def pcc_gc_ptr_index_tls_pool_drain() -> None:
    # Open addressing owns no thread-local chained-entry pool.
    return
