"""Known-object, root gray, root resolve, and gray-counter primitives."""

from pcc import i64
from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.runtime.py.py_abi_constants import (
    PYCPYHANDLEOBJECT_C_OWNERS_OFFSET,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_REFCOUNT_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PY_FLAG_IMMORTAL,
    PY_FLAG_GC_DEALLOCATING,
    PY_TYPE_CONTINUATION,
    PY_TYPE_CEXT_TAG_BASE,
    PY_TYPE_USER,
    PY_FLAG_GC_PINNED,
    PY_TYPE_BOOL,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_COMPLEX,
    PY_TYPE_CPY_HANDLE,
    PY_TYPE_FLOAT,
    PY_TYPE_INT,
    PY_TYPE_NONE,
    PY_TYPE_STR,
)
from pcc.unsafe import (
    define_global_i64_array,
    atomic_cas_i32,
    atomic_cas_i64,
    atomic_load_i32,
    atomic_load_i64,
    atomic_rmw_i32,
    atomic_rmw_i64,
    atomic_store_i32,
    atomic_store_i64,
    define_thread_local_ptr_null,
    define_global_i64,
    define_global_null_ptr_array,
    frame_address,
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
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    store_i32,
    store_i64,
    store_ptr,
)


__pcc_freestanding__ = True


pcc_gc_forwarding_index_find = extern("pcc_gc_forwarding_index_find", (c_ptr,), c_ptr)
pcc_gc_object_index_find = extern("pcc_gc_object_index_find", (c_ptr,), c_ptr)
pcc_gc_object_index_find_stable = extern(
    "pcc_gc_object_index_find_stable", (c_ptr,), c_ptr
)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_incref = extern("py_incref", (c_ptr,), c_void)
pcc_gc_config_ensure = extern("pcc_gc_config_ensure", (), c_int64)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
pcc_gc_granule_is_object_start = extern("pcc_gc_granule_is_object_start", (c_ptr,), c_int64)
pcc_gc_managed_pointer_index_contains = extern("pcc_gc_managed_pointer_index_contains", (c_ptr,), c_int64)
pcc_gc_managed_pointer_index_seen = extern(
    "pcc_gc_managed_pointer_index_seen", (c_ptr,), c_int64
)
pcc_gc_granule_span = extern("pcc_gc_granule_span", (c_ptr,), c_ptr)


# Exact, process-lifetime image origins, not a cache of arbitrary immortals.
# Keys only change from zero to an address. A full/colliding table declines
# admission; readers then retain the original checked lease path.
STATIC_LITERAL_CAPACITY = 16384
STATIC_LITERAL_PROBES = 16
define_global_null_ptr_array("pcc_gc_static_literal_keys", 16384)
define_global_i64("pcc_gc_static_literal_low", 0)
define_global_i64("pcc_gc_static_literal_high", 0)


@c_abi_export("pcc_gc_static_literal_probe")
def _static_literal_probe(bits: i64) -> i64:
    index: i64 = (logical_shift_right_i64(bits, 4) ^ logical_shift_right_i64(bits, 12)) & (STATIC_LITERAL_CAPACITY - 1)
    keys = global_addr("pcc_gc_static_literal_keys")
    probe: i64 = 0
    while probe < STATIC_LITERAL_PROBES:
        key: i64 = atomic_load_i64(keys, index * 8, "acquire")
        if key == bits:
            return 1
        if key == 0:
            return 0
        index = (index + 1) & (STATIC_LITERAL_CAPACITY - 1)
        probe += 1
    return 0


@c_abi_export("pcc_gc_static_literal_contains")
def pcc_gc_static_literal_contains(obj) -> i64:
    bits: i64 = ptr_to_int(obj)
    low: i64 = atomic_load_i64(global_addr("pcc_gc_static_literal_low"), 0, "acquire")
    if low == 0 or bits < low:
        return 0
    if bits > atomic_load_i64(global_addr("pcc_gc_static_literal_high"), 0, "acquire"):
        return 0
    return _static_literal_probe(bits)


@c_abi_export("pcc_gc_static_literal_record")
def pcc_gc_static_literal_record(obj) -> None:
    """Trusted compiler primitive for process-lifetime scalar image headers.

    Ordinary pointer registration must succeed first. IMMORTAL by itself is
    not this origin proof. Owned allocator storage is explicitly excluded;
    foreign callers must obey the image-storage precondition as well.
    """
    if ptr_is_null(obj) != 0 or is_tagged_int(obj) != 0:
        return
    if ptr_is_null(pcc_gc_granule_span(obj)) == 0:
        return
    if (load_i32(obj, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0:
        return
    tag: i64 = load_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag != PY_TYPE_STR and tag != PY_TYPE_BYTES and tag != PY_TYPE_INT and tag != PY_TYPE_FLOAT:
        return
    bits: i64 = ptr_to_int(obj)
    low_slot = global_addr("pcc_gc_static_literal_low")
    low: i64 = atomic_load_i64(low_slot, 0, "acquire")
    while low == 0 or bits < low:
        seen: i64 = atomic_cas_i64(low_slot, 0, low, bits, "release", "relaxed")
        if seen == low:
            break
        low = seen
    high_slot = global_addr("pcc_gc_static_literal_high")
    high: i64 = atomic_load_i64(high_slot, 0, "acquire")
    while bits > high:
        seen = atomic_cas_i64(high_slot, 0, high, bits, "release", "relaxed")
        if seen == high:
            break
        high = seen
    index: i64 = (logical_shift_right_i64(bits, 4) ^ logical_shift_right_i64(bits, 12)) & (STATIC_LITERAL_CAPACITY - 1)
    keys = global_addr("pcc_gc_static_literal_keys")
    probe: i64 = 0
    while probe < STATIC_LITERAL_PROBES:
        key: i64 = atomic_cas_i64(keys, index * 8, 0, bits, "release", "relaxed")
        if key == 0 or key == bits:
            return
        index = (index + 1) & (STATIC_LITERAL_CAPACITY - 1)
        probe += 1

# Indexed leases and bounded terminal-tail operations reserve this central
# count. A negative value excludes new admission during a backend transition.
# Mode-only token-2 leases use the address-selected counters below instead;
# this scalar is no longer the total of every lease. Indexed node counts still
# require graph exclusion. Keep the central word isolated from shard writes.
define_global_i64_array(
    "pcc_gc_foreign_lease_active_isolation_before",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_i64("pcc_gc_foreign_lease_active", 0)
define_global_i64_array(
    "pcc_gc_foreign_lease_active_isolation_after",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)


# Mode-only leases protect stable addresses, so acquire and release select
# the same counter even when a root moves or another native thread releases it.
# Each counter occupies the first i64 of its own 128-byte stride. Static image
# storage cannot expire with a worker and requires no admission-time allocation.
MODE_LEASE_SHARD_COUNT = 32
MODE_LEASE_SHARD_STRIDE = 128

define_global_i64_array(
    "pcc_gc_mode_lease_shards",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)


@c_abi_export("pcc_gc_mode_lease_shard_index")
def _mode_lease_shard_index(value) -> i64:
    address: i64 = ptr_to_int(value)
    return ((address >> 4) ^ (address >> 9) ^ (address >> 14)) & 31


@c_abi_export("pcc_gc_mode_lease_reserve_shard")
def _mode_lease_reserve_shard(index: i64) -> i64:
    # Read only pointer bits before reservation, never an unprotected header.
    # A transition owns the central sentinel before freezing each zero shard.
    if atomic_load_i64(global_addr("pcc_gc_foreign_lease_active"), 0, "acquire") < 0:
        return -1
    shards = global_addr("pcc_gc_mode_lease_shards")
    offset: i64 = index * MODE_LEASE_SHARD_STRIDE
    active: i64 = atomic_load_i64(shards, offset, "acquire")
    while True:
        if active < 0:
            return -1
        # Overflow is checked per physical counter. The public ABI promises
        # -2 on counter overflow, not an aggregate INT64_MAX lease capacity.
        if active == 9223372036854775807:
            return -2
        observed: i64 = atomic_cas_i64(
            shards, offset, active, active + 1, "acq_rel", "acquire"
        )
        if observed == active:
            # A stale admission read can reach a shard already thawed at the
            # end of a switch. The central sentinel remains authoritative
            # until every shard has been released and publication is complete.
            if atomic_load_i64(global_addr("pcc_gc_foreign_lease_active"), 0, "acquire") < 0:
                if _mode_lease_release_shard(index) != 0:
                    return -3
                return -1
            return 0
        active = observed


@c_abi_export("pcc_gc_mode_lease_release_shard")
def _mode_lease_release_shard(index: i64) -> i64:
    # The caller supplies the exact reserved shard on acquisition rollback;
    # its source slot may already have been rewritten by a completed switch.
    shards = global_addr("pcc_gc_mode_lease_shards")
    offset: i64 = index * MODE_LEASE_SHARD_STRIDE
    active: i64 = atomic_load_i64(shards, offset, "acquire")
    while active > 0:
        observed: i64 = atomic_cas_i64(
            shards, offset, active, active - 1, "acq_rel", "acquire"
        )
        if observed == active:
            return 0
        active = observed
    return -3


@c_abi_export("pcc_gc_foreign_lease_count_quiescent")
def pcc_gc_foreign_lease_count_quiescent() -> i64:
    """Sum reservations only when callers have quiesced concurrent changes.

    This is a diagnostic, not a concurrent snapshot or transition admission.
    A sentinel returns -1; an unrepresentable sum returns -2 without wrapping.
    It includes the central terminal-tail reservation, as the old count did.
    """
    total: i64 = atomic_load_i64(global_addr("pcc_gc_foreign_lease_active"), 0, "acquire")
    if total < 0:
        return -1
    shards = global_addr("pcc_gc_mode_lease_shards")
    index: i64 = 0
    while index < MODE_LEASE_SHARD_COUNT:
        active: i64 = atomic_load_i64(shards, index * MODE_LEASE_SHARD_STRIDE, "acquire")
        if active < 0:
            return -1
        if active > 9223372036854775807 - total:
            return -2
        total += active
        index += 1
    return total


@c_abi_export("pcc_gc_gray_count_increment_acq_rel")
def pcc_gc_gray_count_increment_acq_rel() -> None:
    atomic_rmw_i32("add", global_addr("pcc_gc_gray_count"), 0, 1, "acq_rel")


@c_abi_export("pcc_gc_gray_count_decrement_acq_rel")
def pcc_gc_gray_count_decrement_acq_rel() -> None:
    slot = global_addr("pcc_gc_gray_count")
    old: i64 = atomic_load_i32(slot, 0, "acquire")
    while old > 0:
        desired: i64 = old - 1
        observed: i64 = atomic_cas_i32(
            slot,
            0,
            old,
            desired,
            "acq_rel",
            "acquire",
        )
        if observed == old:
            return
        old = observed


@c_abi_export("pcc_gc_shade_gray_atomic")
def pcc_gc_shade_gray_atomic(obj, allow_black: i64) -> None:
    """Make ``obj`` gray once, counting only a real transition to gray.

    A container write barrier shades without the graph lock while the marker
    and graph-locked barriers shade under it, so the color test and the
    gray-count increment must be one transition. The count is raised before
    the color CAS and returned if another shader won: it may briefly exceed
    the gray objects, never fall below them, so a drain cannot finish early
    and a late decrement cannot strand an unmatched increment. Black stays
    black unless ``allow_black`` asks for a re-scan.
    """
    old: i64 = atomic_load_i32(obj, PYOBJECTHEADER_FLAGS_OFFSET, "acquire")
    if (old & (16 | 524288)) != 0 or (
        allow_black == 0 and pcc_gc_object_is_black(obj, old) != 0
    ):
        return
    # Graying marks: an object cell's page bit is set with its colour.
    pcc_gc_page_mark_set(obj)
    pcc_gc_gray_count_increment_acq_rel()
    while True:
        if (old & (16 | 524288)) != 0 or (
            allow_black == 0 and (old & 32) != 0
            and pcc_gc_page_mark_test(obj) < 0
        ):
            pcc_gc_gray_count_decrement_acq_rel()
            return
        desired: i64 = (old & ~56) | 16
        observed: i64 = atomic_cas_i32(
            obj, PYOBJECTHEADER_FLAGS_OFFSET, old, desired, "acq_rel", "acquire"
        )
        if observed == old:
            # Caller holds the graph lock/STW or an existing no-park lease.
            # Publish work only for the winning color transition; no phase
            # gate here, because initial and resurrection seeds run inactive.
            return
        old = observed


@c_abi_export("pcc_gc_object_is_known_stable")
def pcc_gc_object_is_known_stable(obj) -> i64:
    """Known-object query for a rooted/leased caller without graph exclusion.

    Validate the matched key/node before dereferencing the node: a concurrent
    shift can otherwise substitute a different object's unprotected node.
    The caller keeps obj and its own node alive through this no-park query.
    """
    if ptr_is_null(obj) != 0 or is_tagged_int(obj) != 0:
        return 0
    node = pcc_gc_object_index_find_stable(obj)
    if ptr_is_null(node) != 0 or load_i64(node, 32) != 0:
        return 0
    return 0 if (load_i32(obj, 12) & 524288) != 0 else 1


@c_abi_export("pcc_gc_object_is_known_no_lock")
def pcc_gc_object_is_known_no_lock(obj) -> i64:
    """Known-object query under the caller's graph exclusion or quiescence."""
    if ptr_is_null(obj) != 0 or is_tagged_int(obj) != 0:
        return 0
    node = pcc_gc_object_index_find(obj)
    if ptr_is_null(node) != 0:
        return 0
    if load_i64(node, 32) != 0:
        return 0
    flags: i64 = load_i32(obj, 12)
    return 0 if (flags & 524288) != 0 else 1


@c_abi_export("pcc_gc_mark_root_gray_if_known")
def pcc_gc_mark_root_gray_if_known(obj) -> None:
    if ptr_is_null(obj) != 0 or is_tagged_int(obj) != 0:
        return
    forwarding = pcc_gc_forwarding_index_find(obj)
    if ptr_is_null(forwarding) == 0:
        resolved = load_ptr(forwarding, 8)
        if ptr_is_null(resolved) == 0 and ptr_eq(resolved, obj) == 0:
            obj = resolved
    if pcc_gc_object_is_known_no_lock(obj) == 0:
        return
    pcc_gc_shade_gray_atomic(obj, 1)
    # A stopped-world remark traces its roots from the tracer's stack.


@c_abi_export("pcc_gc_resolve_root_slot_mode")
def _resolve_root_slot_mode(slot_base, slot_offset: i64, borrowed: i64):
    value = load_ptr(slot_base, slot_offset)
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return value
    if (
        load_i32(global_addr("pcc_gc_config_initialized"), 0) != 0
        and load_i32(global_addr("pcc_gc_refcount_provenance_probe"), 0) == 0
        and load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) == 0
    ):
        # As in pcc_gc_note_relocation_read, only GC3/4 can forward a
        # managed object. A configured nonmoving collector is already the
        # identity here; no object/forwarding-index probe can change it.
        # Keep pre-configuration and diagnostic paths on the checked walk.
        return value
    known: i64 = pcc_gc_object_is_known_no_lock(value)
    flags: i64 = 0
    if known != 0:
        flags = load_i32(value, 12)
        if (flags & 2048) == 0:
            return value
    forwarding = pcc_gc_forwarding_index_find(value)
    if ptr_is_null(forwarding) != 0:
        if known != 0:
            # Graph exclusion does not serialize lock-free pin/unpin bits.
            atomic_rmw_i32("and", value, 12, ~2048, "relaxed")
        return value
    resolved = load_ptr(forwarding, 8)
    if ptr_is_null(resolved) != 0 or ptr_eq(resolved, value) != 0:
        # Preserve the historical zero-hop stale-hint repair. Once a valid
        # hop is followed, malformed metadata must never publish a prefix.
        if known != 0:
            atomic_rmw_i32("and", value, 12, ~2048, "relaxed")
        return value
    # Callers hold graph exclusion. Validate the entire chain before the
    # single slot write and ownership transfer; do not compress its edges.
    # Each hop consumes one indexed edge, so population bounds cycles too.
    remaining: i64 = load_i32(global_addr("pcc_gc_forwarding_population"), 0)
    while True:
        if remaining <= 0 or is_tagged_int(resolved) != 0:
            pcc_platform_abort()
            return value
        remaining -= 1
        forwarding = pcc_gc_forwarding_index_find(resolved)
        if ptr_is_null(forwarding) != 0:
            if pcc_gc_object_is_known_no_lock(resolved) == 0:
                pcc_platform_abort()
                return value
            break
        target = load_ptr(forwarding, 8)
        if ptr_is_null(target) != 0 or ptr_eq(target, resolved) != 0:
            pcc_platform_abort()
            return value
        resolved = target
    if borrowed != 0:
        store_ptr(slot_base, slot_offset, resolved)
        return resolved
    py_incref(resolved)
    store_ptr(slot_base, slot_offset, resolved)
    py_decref(value)
    return resolved


@c_abi_export("pcc_gc_resolve_root_slot_unlocked")
def pcc_gc_resolve_root_slot_unlocked(slot_base, slot_offset: i64):
    return _resolve_root_slot_mode(slot_base, slot_offset, 0)


@c_abi_export("pcc_gc_resolve_borrowed_root_slot_unlocked")
def pcc_gc_resolve_borrowed_root_slot_unlocked(slot_base, slot_offset: i64):
    # Resolve only an existing forwarding edge. A borrowed alias does not
    # own a reference to transfer, and a gray/rewrite visit must not oldify.
    return _resolve_root_slot_mode(slot_base, slot_offset, 1)


# Foreign-address leases are separate from legacy Boolean pin/unpin. The slot
# is already traced and owns its object. Lock acquisition can park, so reload
# only AFTER it succeeds. Return codes never alter Python exception state.
@c_abi_export("pcc_gc_foreign_lease_acquire")
def pcc_gc_foreign_lease_acquire(slot) -> i64:
    return _foreign_lease_acquire(slot, 0)


@c_abi_export("pcc_gc_borrowed_lease_acquire")
def pcc_gc_borrowed_lease_acquire(slot) -> i64:
    """Protect a traced borrowed slot whose external owner stays alive.

    The caller exclusively controls the slot and cannot rebind it until
    release. Relocation updates the borrowed address without transferring
    a refcount. The ordinary release API consumes the returned token: a
    counted lease prevents movement until that release finishes.
    """
    return _foreign_lease_acquire(slot, 1)


@c_abi_export("pcc_gc_slot_lease_acquire")
def _foreign_lease_acquire(slot, borrowed: i64) -> i64:
    if ptr_is_null(slot) != 0:
        return -1
    # Collectors 0-3 never move an object, and none can be replaced once an
    # object exists (pcc_gc_set_backend), so an address lease there guards
    # nothing: its mode reservation only fenced a collector switch. Every
    # value answers 0 there, so decide before reading the slot. The refcount
    # provenance probe keeps the checked path below.
    if (
        load_i32(global_addr('pcc_gc_config_initialized'), 0) != 0 and load_i32(global_addr('pcc_gc_refcount_provenance_probe'), 0) == 0
    ):
        return 0
    # The caller keeps its owning slot stable while leased. In this thread's
    # stack it names its object to every count-free collector's conservative
    # scan, which keeps that object alive and in place for the whole lease,
    # wherever the callee keeps its address: the lease guards nothing.
    # The caller keeps its owning slot stable while leased. Collectors can
    # rewrite only object pointers: NULL/tagged words carry no address and
    # need neither relocation protection nor a backend-mode reservation.
    # Do not inspect a heap header here: heap values still take the guarded
    # path and are reloaded after any parking lock acquisition below.
    immediate = load_ptr(slot, 0)
    if ptr_is_null(immediate) != 0 or is_tagged_int(immediate) != 0:
        return 0
    # These exact objects are headers defined in static image storage by
    # py_substrate, not allocated immortals. Their addresses survive every
    # backend transition. Compare addresses only: an arbitrary heap operand
    # still must reserve a mode and reload before its header can be read.
    if (ptr_eq(immediate, global_addr("py_none_storage")) != 0
            or ptr_eq(immediate, global_addr("py_true_storage")) != 0
            or ptr_eq(immediate, global_addr("py_false_storage")) != 0
            or ptr_eq(immediate, global_addr("py_notimplemented_storage")) != 0
            or ptr_eq(immediate, global_addr("py_ellipsis_storage")) != 0
            or ptr_eq(immediate, global_addr("pcc_empty_tuple_storage")) != 0):
        return 0
    if pcc_gc_static_literal_contains(immediate) != 0:
        return 0
    # Reserve a mode guard before reading any heap header. Only address bits
    # select its shard. A completed transition may rewrite the source before
    # reservation, so recheck mode and pointer-to-shard agreement afterwards.
    if load_i32(global_addr("pcc_gc_refcount_atomic"), 0) != 0:
        fast_shard: i64 = _mode_lease_shard_index(immediate)
        reserved: i64 = _mode_lease_reserve_shard(fast_shard)
        if reserved < 0:
            return reserved
        if load_i32(global_addr("pcc_gc_refcount_atomic"), 0) != 0:
            fast = load_ptr(slot, 0)
            if ptr_is_null(fast) == 0 and is_tagged_int(fast) == 0:
                # The usual stable slot needs no second address hash. Any
                # changed pointer, including a hash collision, releases the
                # exact original reservation and uses locked revalidation.
                if ptr_eq(fast, immediate) != 0:
                    if (load_i32(fast, PYOBJECTHEADER_FLAGS_OFFSET) & 524288) == 0:
                        # Both readers prove provenance without parking. The
                        # owner plus this mode reservation keep the value live
                        # and nonmoving. Unknown origins keep the locked path.
                        if pcc_gc_granule_is_object_start(fast) == 1:
                            return 2
                        if pcc_gc_managed_pointer_index_seen(fast) == 1:
                            return 2
        # Release the original shard, not the possibly rewritten slot's shard.
        # Intrinsic/special values and admission misses retain full validation.
        if _mode_lease_release_shard(fast_shard) != 0:
            return -3
    pcc_gc_config_ensure()
    pcc_py_gc_minor_graph_lock()
    if atomic_load_i64(global_addr("pcc_gc_foreign_lease_active"), 0, "acquire") < 0:
        pcc_py_gc_minor_graph_unlock()
        return -1
    obj = null()
    if borrowed != 0:
        obj = pcc_gc_resolve_borrowed_root_slot_unlocked(slot, 0)
    else:
        obj = pcc_gc_resolve_root_slot_unlocked(slot, 0)
    status: i64 = -1
    node = null()
    if ptr_is_null(obj) != 0 or is_tagged_int(obj) != 0:
        status = 0
    else:
        # ABI precondition: a compiler-proven initialized managed object.
        # Literal/immortal objects need no allocator entry and never move.
        flags: i64 = load_i32(obj, PYOBJECTHEADER_FLAGS_OFFSET)
        node = pcc_gc_object_index_find(obj)
        if (flags & 524288) == 0 and ptr_is_null(node) == 0:
            # Tracked immortals still participate in relocation. Only
            # untracked intrinsic immortals qualify for a no-op token.
            if load_i64(node, 32) == 0:
                count: i64 = load_i64(node, 80)
                if count >= 0 and count < 9223372036854775807:
                    status = 1
                else:
                    status = -2
        elif ((flags & 1) != 0 and (flags & (2048 | 524288)) == 0
              and pcc_gc_granule_is_object_start(obj) != 1
              and pcc_gc_managed_pointer_index_contains(obj) == 0):
            # Only an unregistered static immortal is intrinsically stable.
            # Heap immortals still need a mode guard: a backend transition
            # may register/move an allocator-backed nonleaf object later.
            status = 0
        elif (flags & 524288) == 0 and (pcc_gc_granule_is_object_start(obj) == 1
                  or pcc_gc_managed_pointer_index_contains(obj) != 0):
            tag: i64 = load_i32(obj, 8)
            # GC0-GC3 never move. GC4 no-node malloc graph leaves are
            # intentionally refcount-only; zpage owners are not.
            # A no-node immortal (the malloc'd standard streams and object
            # class roots) is stable storage outside the object graph, so
            # GC4 never moves it either.
            status = 2
    if status == 2:
        # Graph exclusion fixes this resolved value through publication. Token
        # 2 keeps its public meaning; release derives the same stable address.
        mode_status: i64 = _mode_lease_reserve_shard(_mode_lease_shard_index(obj))
        if mode_status < 0:
            status = mode_status
    elif status == 1:
        counter = global_addr("pcc_gc_foreign_lease_active")
        active: i64 = atomic_load_i64(counter, 0, "acquire")
        while True:
            if active < 0 or active == 9223372036854775807:
                status = -2
                break
            observed: i64 = atomic_cas_i64(
                counter, 0, active, active + 1, "acq_rel", "acquire"
            )
            if observed == active:
                if status == 1:
                    store_i64(node, 80, load_i64(node, 80) + 1)
                    _notice_callback_pin(flags)
                break
            active = observed
    pcc_py_gc_minor_graph_unlock()
    return status


@c_abi_export("pcc_gc_foreign_lease_release")
def pcc_gc_foreign_lease_release(slot, acquired: i64) -> i64:
    # A no-op token must never decrement a counted node registered later.
    if acquired == 0:
        return 0
    if ptr_is_null(slot) != 0 or (acquired != 1 and acquired != 2):
        return -1
    # A mode-only token has no object-index entry. Its owning slot preserves
    # the leased object's stable address; root moves and cross-thread release
    # keep those pointer bits. No header or current-thread state is inspected.
    if acquired == 2:
        value = load_ptr(slot, 0)
        if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
            return -1
        return _mode_lease_release_shard(_mode_lease_shard_index(value))
    pcc_py_gc_minor_graph_lock()
    status: i64 = -3
    active: i64 = atomic_load_i64(global_addr("pcc_gc_foreign_lease_active"), 0, "acquire")
    if active > 0:
        # Reuse exact live identity; forwarding or uncertainty must resolve
        # and look up again because resolution can rewrite the slot/call RC.
        # Exact lookup neither writes nor polls. Under graph ownership the
        # stable lease slot is unchanged, so reload instead of retaining its
        # object pointer across the lookup call.
        node = pcc_gc_object_index_find(load_ptr(slot, 0))
        if (ptr_is_null(node) != 0
                or load_i64(node, 32) != 0
                or (load_i32(load_ptr(slot, 0), PYOBJECTHEADER_FLAGS_OFFSET) & (2048 | 524288)) != 0):
            obj = pcc_gc_resolve_root_slot_unlocked(slot, 0)
            node = pcc_gc_object_index_find(obj)
        if ptr_is_null(node) == 0 and load_i64(node, 32) == 0:
            count: i64 = load_i64(node, 80)
            if count > 0:
                counter = global_addr("pcc_gc_foreign_lease_active")
                while active > 0:
                    observed: i64 = atomic_cas_i64(
                        counter, 0, active, active - 1, "acq_rel", "acquire"
                    )
                    if observed == active:
                        store_i64(node, 80, count - 1)
                        status = 0
                        break
                    active = observed
    pcc_py_gc_minor_graph_unlock()
    return status


pcc_gc_page_mark_set = extern("pcc_gc_page_mark_set", (c_ptr,), c_int64)
pcc_gc_object_is_black = extern("pcc_gc_object_is_black", (c_ptr, c_int64), c_int64)
pcc_gc_page_mark_test = extern("pcc_gc_page_mark_test", (c_ptr,), c_int64)


@c_abi_export("pcc_gc_try_init_ptr_locked")
def pcc_gc_try_init_ptr_locked(destination, source) -> i64:
    """Retain an authoritative source into a private, unowned new field.

    Caller holds the graph lock and publishes the containing object's length
    only after success. Neither root is consumed. No callback, allocation or
    safepoint occurs; a miss leaves both slots and counts untouched. Tracing,
    moving, diagnostic, dying and contended cases keep the ordinary protocol.
    """
    if (load_i32(global_addr('pcc_gc_refcount_atomic'), 0) == 0 or load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0) != 0 or atomic_load_i64(global_addr('pcc_gc_foreign_lease_active'), 0, 'acquire') < 0):
        return 0
    return pcc_gc_init_admitted_ptr_locked(destination, source)


@c_abi_export("pcc_gc_init_admitted_ptr_locked")
def pcc_gc_init_admitted_ptr_locked(destination, source) -> i64:
    """Initialize a fresh field under its owner's lock after atomic-mode admission."""
    if ptr_is_null(destination) != 0 or ptr_is_null(source) != 0 or ptr_eq(destination, source) != 0:
        return 0
    value = load_ptr(source, 0)
    if ptr_is_null(value) == 0 and is_tagged_int(value) == 0:
        tag: i64 = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
        if not ((tag >= PY_TYPE_NONE and tag < PY_TYPE_CONTINUATION)
                or tag == PY_TYPE_CPY_HANDLE
                or (tag >= PY_TYPE_USER and tag < PY_TYPE_CEXT_TAG_BASE)):
            return 0
        flags: i64 = load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET)
        if (flags & PY_FLAG_GC_DEALLOCATING) != 0:
            return 0
        if (flags & PY_FLAG_IMMORTAL) == 0:
            references: i64 = atomic_load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, "relaxed")
            if references <= 0 or references == 9223372036854775807:
                return 0
            if atomic_cas_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET,
                    references, references + 1, "relaxed", "relaxed") != references:
                return 0
    store_ptr(destination, 0, value)
    return 1


@c_abi_export("pcc_gc_release_nonterminal_alone")
def _release_nonterminal_alone(slots, count: i64) -> i64:
    """What follows in pcc_gc_release_nonterminal_tail, for the only thread:
    nobody else changes a count between its load and its store
    (pcc/proof/lone_transaction.py), and no switch of the collector waits."""
    remaining: i64 = count
    last: i64 = count - 64 if count > 64 else 0
    while remaining > last:
        value = load_ptr(slots, (remaining - 1) * 8)
        if ptr_is_null(value) == 0 and is_tagged_int(value) == 0:
            tag: i64 = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
            if not ((tag >= PY_TYPE_NONE and tag < PY_TYPE_CONTINUATION)
                    or tag == PY_TYPE_CPY_HANDLE
                    or (tag >= PY_TYPE_USER and tag < PY_TYPE_CEXT_TAG_BASE)):
                return remaining
            flags: i64 = load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET)
            if (flags & PY_FLAG_IMMORTAL) == 0:
                references: i64 = load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET)
                if (flags & 524288) != 0 or references <= 1:
                    return remaining
                store_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, references - 1)
        remaining = remaining - 1
    return remaining


@c_abi_export("pcc_gc_release_nonterminal_tail")
def pcc_gc_release_nonterminal_tail(slots, count: i64) -> i64:
    """Retire at most 64 trailing owned fields without running callbacks.

    The caller is destroying a private contiguous owner array. Return the
    unconsumed prefix length; a terminal/unknown reference stays untouched
    for the caller's ordinary barrier/decref path. This is precisely the
    existing GC0 atomic, no-probe/no-log admission, not a new Dyn trust rule.
    """
    if count <= 0 or ptr_is_null(slots) != 0:
        return count
    if load_i32(global_addr("pcc_gc_refcount_atomic"), 0) == 0:
        return count
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        return count
    if load_i32(global_addr("pcc_sole_thread"), 0) == 1:
        return _release_nonterminal_alone(slots, count)
    # A mode-lease reservation only fences a collector switch. Once an
    # object exists the collector is fixed (pcc_gc_set_backend refuses every
    # other one) and GC0 never moves an object, so a destroyed owner's raw
    # field addresses need no reservation; every list and tuple deallocation
    # comes here. Before the freeze, reserve this owner array's shard (not
    # the central counter): a switch freezes every shard.
    shard: i64 = _mode_lease_shard_index(slots)
    reserved: i64 = 0
    if atomic_load_i32(global_addr("pcc_gc_backend_frozen"), 0, "acquire") == 0:
        if _mode_lease_reserve_shard(shard) != 0:
            return count
        reserved = 1
    # A switch may have completed between the first gate and reservation.
    # Holding the reservation now keeps every raw field address nonmoving.
    remaining: i64 = count
    scanned: i64 = 0
    if (load_i32(global_addr("pcc_gc_refcount_atomic"), 0) != 0
            and load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) == 0):
        while remaining > 0 and scanned < 64:
            value = load_ptr(slots, (remaining - 1) * 8)
            consumed: i64 = 0
            if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
                consumed = 1
            else:
                tag: i64 = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
                if ((tag >= PY_TYPE_NONE and tag < PY_TYPE_CONTINUATION)
                        or tag == PY_TYPE_CPY_HANDLE
                        or (tag >= PY_TYPE_USER and tag < PY_TYPE_CEXT_TAG_BASE)):
                    flags: i64 = load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET)
                    if (flags & PY_FLAG_IMMORTAL) != 0:
                        consumed = 1
                    elif (flags & 524288) == 0:
                        references: i64 = atomic_load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, "relaxed")
                        if references > 1:
                            observed: i64 = atomic_cas_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET,
                                references, references - 1, "release", "relaxed")
                            if observed == references:
                                consumed = 1
            if consumed == 0:
                break
            remaining -= 1
            scanned += 1
    if reserved != 0:
        _mode_lease_release_shard(shard)
    return remaining


@c_abi_export("pcc_gc_object_is_address_pinned")
def pcc_gc_object_is_address_pinned(obj) -> i64:
    # Collector callers hold the graph lock (or own stopped-world traversal).
    if ptr_is_null(obj) != 0 or is_tagged_int(obj) != 0:
        return 0
    if pcc_gc_static_literal_contains(obj) != 0:
        return 1
    if (load_i32(obj, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_PINNED) != 0:
        return 1
    node = pcc_gc_object_index_find(obj)
    if ptr_is_null(node) == 0:
        return 1 if load_i64(node, 80) != 0 else 0
    return 0


# Hot per-operation statistics: the pin balance at offset 0 and the
# allocation count at offset 8 and store count at offset 16 of one
# 128-byte stride per shard. A thread
# updates the shard of its own stack region, so cores do not share one
# written word on every pin, unpin and allocation; readers sum the shards.
define_global_i64_array(
    "pcc_gc_metric_shards",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)


@c_abi_export("pcc_gc_metric_shard")
def pcc_gc_metric_shard() -> i64:
    # One stride per 512 KiB stack region: thread stacks are disjoint.
    region: i64 = logical_shift_right_i64(ptr_to_int(frame_address()), 19)
    return ((region ^ logical_shift_right_i64(region, 6)) & 63) * 128


@c_abi_export("pcc_gc_metric_shard_sum")
def pcc_gc_metric_shard_sum(field: i64) -> i64:
    shards = global_addr("pcc_gc_metric_shards")
    total: i64 = 0
    index: i64 = 0
    while index < 64:
        total = total + atomic_load_i64(shards, index * 128 + field, "relaxed")
        index = index + 1
    return total


@c_abi_export("pcc_gc_metric_pin_balance")
def pcc_gc_metric_pin_balance() -> i64:
    return pcc_gc_metric_shard_sum(0)


# pcc_gc_metric_allocation_count is the allocator's: every managed
# allocation takes an object-family cell, counted in the allocating
# thread's cache page (freestanding_allocator.py).


@c_abi_export("pcc_gc_metric_store_count")
def pcc_gc_metric_store_count() -> i64:
    return pcc_gc_metric_shard_sum(16)


# Candidate and callback-phase flags are stable until a cooperative stop.
# Only an owning transition on a pending candidate needs to notify the
# stopped callback remark. There is no per-write journal.
_CALLBACK_PIN_CANDIDATE = 1024
_CALLBACK_PIN_MARK_WINDOW = 2


@c_abi_export("pcc_gc_notice_callback_pin")
def _notice_callback_pin(flags: i64) -> None:
    if ((flags & _CALLBACK_PIN_CANDIDATE) != 0
            and atomic_load_i32(global_addr("pcc_gc_mark_active"), 0, "acquire") == _CALLBACK_PIN_MARK_WINDOW):
        atomic_store_i32(global_addr("pcc_gc_callback_candidate_pin_dirty"), 0, 1, "release")


@c_abi_export("pcc_gc_reassert_pin")
def pcc_gc_reassert_pin(obj) -> None:
    """Set the Boolean header pin without changing the balance metric.

    For the nonparking return/exception paths that restore a prior pin
    flag (or transfer the raw pin on a result), not the normal pin API.
    The caller has already validated the header.
    """
    previous: i64 = atomic_rmw_i32("or", obj, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_GC_PINNED, "relaxed")
    _notice_callback_pin(previous)


# Pin acquisition/release must not park before touching their raw object arg.
# Keep this existing header/metric protocol in the strict primitive owner.
@c_abi_export("pcc_gc_pin")
def pcc_gc_pin(o) -> None:
    # GC0 never moves an object and reads no pin (pcc_gc_pins_inert).
    if load_i32(global_addr("pcc_gc_pins_inert"), 0) != 0:
        return
    if ptr_is_null(o) != 0:
        return
    if is_tagged_int(o) != 0:
        return
    # Exact image-defined singleton storage is intrinsically nonmoving.
    # Match the address-only foreign-lease admission; a heap object merely
    # carrying IMMORTAL must retain its ordinary pin/count protocol.
    if (ptr_eq(o, global_addr("py_true_storage")) != 0
            or ptr_eq(o, global_addr("py_false_storage")) != 0
            or ptr_eq(o, global_addr("py_none_storage")) != 0
            or ptr_eq(o, global_addr("py_notimplemented_storage")) != 0
            or ptr_eq(o, global_addr("py_ellipsis_storage")) != 0
            or ptr_eq(o, global_addr("pcc_empty_tuple_storage")) != 0):
        return
    # Other threads and collector workers update the same flags word: the
    # pin bit is one atomic or, never a lost read-modify-write.
    pcc_gc_reassert_pin(o)
    # pcc_gc_note_pin(1), inline: codegen pins around most calls. The shard
    # is computed here too, so pinning calls nothing before it returns.
    region: i64 = logical_shift_right_i64(ptr_to_int(frame_address()), 19)
    shard: i64 = ((region ^ logical_shift_right_i64(region, 6)) & 63) * 128
    atomic_rmw_i64("add", global_addr("pcc_gc_metric_shards"), shard, 1, "relaxed")
    return


@c_abi_export("pcc_gc_unpin")
def pcc_gc_unpin(o) -> None:
    if load_i32(global_addr("pcc_gc_pins_inert"), 0) != 0:
        return
    if ptr_is_null(o) != 0:
        return
    if is_tagged_int(o) != 0:
        return
    # Exact image-defined singleton storage is intrinsically nonmoving.
    # Match the address-only foreign-lease admission; a heap object merely
    # carrying IMMORTAL must retain its ordinary pin/count protocol.
    if (ptr_eq(o, global_addr("py_true_storage")) != 0
            or ptr_eq(o, global_addr("py_false_storage")) != 0
            or ptr_eq(o, global_addr("py_none_storage")) != 0
            or ptr_eq(o, global_addr("py_notimplemented_storage")) != 0
            or ptr_eq(o, global_addr("py_ellipsis_storage")) != 0
            or ptr_eq(o, global_addr("pcc_empty_tuple_storage")) != 0):
        return
    atomic_rmw_i32("and", o, PYOBJECTHEADER_FLAGS_OFFSET, ~PY_FLAG_GC_PINNED, "relaxed")
    # pcc_gc_note_pin(-1), inline, with the same inline shard selection.
    region: i64 = logical_shift_right_i64(ptr_to_int(frame_address()), 19)
    shard: i64 = ((region ^ logical_shift_right_i64(region, 6)) & 63) * 128
    atomic_rmw_i64("sub", global_addr("pcc_gc_metric_shards"), shard, 1, "relaxed")
    return




@c_abi_export("pcc_gc_take_slot")
def pcc_gc_take_slot(slot):
    # The one collector's take: the caller owns one reference stored in this
    # stable slot and has finished every operation that can park, including
    # frame unregistration. Transfer it out without a callback, park or
    # refcount change. No object moves and none is pinned, so there is no
    # pin to drop or prior pin to restore.
    if ptr_is_null(slot) != 0:
        return null()
    value = load_ptr(slot, 0)
    store_ptr(slot, 0, null())
    return value


@c_abi_export("pcc_gc_take_pinned_slot")
def pcc_gc_take_pinned_slot(slot, prior_pin: i64):
    # The caller owns one pinned reference stored in this stable slot and has
    # finished every operation that can park, including frame unregistration.
    # Transfer that reference without another callback/park or refcount change.
    if ptr_is_null(slot) != 0:
        return null()
    value = load_ptr(slot, 0)
    store_ptr(slot, 0, null())
    pcc_gc_unpin(value)
    if (prior_pin & PY_FLAG_GC_PINNED) != 0:
        if ptr_is_null(value) == 0 and is_tagged_int(value) == 0:
            pcc_gc_reassert_pin(value)
    return value


# Handler records name live activation roots. A null slot separates generator
# contexts. An explicitly installed thread owner has a self link and a
# registered root maintained by py_substrate. These accessors never park.
define_thread_local_ptr_null("pcc_tls_handled_exception_context")


@c_abi_export("py_handled_context_push")
def py_handled_context_push(record: c_ptr, exception_slot: c_ptr) -> None:
    store_ptr(record, 0, global_load_ptr("pcc_tls_handled_exception_context"))
    store_ptr(record, 8, exception_slot)
    global_store_ptr("pcc_tls_handled_exception_context", record)


@c_abi_export("py_handled_context_pop")
def py_handled_context_pop(record: c_ptr) -> i64:
    current = global_load_ptr("pcc_tls_handled_exception_context")
    if ptr_eq(current, record) == 0:
        # Shared exceptional cleanup may revisit an already retired scope.
        return 0
    global_store_ptr("pcc_tls_handled_exception_context", load_ptr(record, 0))
    store_ptr(record, 0, null())
    store_ptr(record, 8, null())
    return 1


@c_abi_export("py_handled_context_enter")
def py_handled_context_enter(records: c_ptr, exception_slot: c_ptr) -> i64:
    """Push the two records of a generator's activation: the boundary, which
    has no slot, and the generator's own, ``exception_slot``.

    The result is the address where this thread keeps its innermost record,
    for py_handled_context_leave: a resume enters and leaves on one thread.
    It is a number, as the body keeps it across its safepoints."""
    innermost = global_addr("pcc_tls_handled_exception_context")
    own = ptr_add(records, 16)
    store_ptr(records, 0, load_ptr(innermost, 0))
    store_ptr(records, 8, null())
    store_ptr(own, 0, records)
    store_ptr(own, 8, exception_slot)
    store_ptr(innermost, 0, own)
    return ptr_to_int(innermost)


@c_abi_export("py_handled_context_leave")
def py_handled_context_leave(records: c_ptr, address: i64) -> None:
    innermost = int_to_ptr(address)
    own = ptr_add(records, 16)
    if ptr_eq(load_ptr(innermost, 0), own) == 0:
        # As in py_handled_context_pop: the activation already left.
        return
    store_ptr(innermost, 0, load_ptr(records, 0))
    store_ptr(records, 0, null())
    store_ptr(own, 0, null())
    store_ptr(own, 8, null())


@c_abi_export("py_handled_exception_slot")
def py_handled_exception_slot() -> c_ptr:
    current = global_load_ptr("pcc_tls_handled_exception_context")
    cleared: i64 = 0
    while ptr_is_null(current) == 0:
        slot = load_ptr(current, 8)
        if ptr_is_null(slot) != 0:
            # An empty generator state inherits the resumer's exception.
            cleared = 0
        elif cleared == 0:
            value = load_ptr(slot, 0)
            if ptr_eq(value, global_addr("py_none_storage")) != 0:
                # An explicit clear masks earlier handlers in the same
                # context, even across a suspension within this handler.
                cleared = 1
            elif ptr_is_null(value) == 0:
                return slot
        previous = load_ptr(current, 0)
        if ptr_eq(previous, current) != 0:
            return null()
        current = previous
    return null()


@c_abi_export("py_handled_context_head")
def py_handled_context_head() -> c_ptr:
    return global_load_ptr("pcc_tls_handled_exception_context")


@c_abi_export("py_handled_context_swap")
def py_handled_context_swap(context: c_ptr) -> c_ptr:
    previous = global_load_ptr("pcc_tls_handled_exception_context")
    global_store_ptr("pcc_tls_handled_exception_context", context)
    return previous
