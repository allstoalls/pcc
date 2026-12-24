"""pcc-Python runtime ported from the removed C file py_set.c.

Open-addressing hash set of PyObject* (unordered, unique).

PySetObject layout (from py_internal.h):
    offset  0   PyObjectHeader  (i64 refcount, i32 tag, i32 flags = 16)
    offset 16   size            (i64)
    offset 24   capacity        (i64)
    offset 32   fill            (i64)    (live + tombstones)
    offset 40   entries         (SetEntry*)
    total: 48 bytes

SetEntry layout:
    offset  0   hash            (i64)
    offset  8   key             (PyObject*)
    total: 16 bytes

Tombstone: a slot with key == py_set_dummy (never NULL, never a real heap object).
Empty slot: key == NULL.

Initial capacity: 8 (must be power of 2). Grow at 2/3 load factor.
Probing: CPython-style perturbation (perturb = hash; j = hash & mask;
next: perturb >>= 5; j = (j*5 + perturb + 1) & mask).
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PY_FLAG_SET_FROZEN,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    PYTUPLEOBJECT_LEN_OFFSET,
    PY_TYPE_SET,
    PY_TYPE_STR,
)
from pcc.extern import extern, c_abi_export, c_ptr, c_int32, c_int64, c_void
from pcc.unsafe import (
    cstr,
    free,
    global_load_ptr,
    global_addr,
    define_global_i32,
    ptr_add,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    logical_shift_left_i64,
    logical_shift_right_i64,
    malloc,
    memset,
    null,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    atomic_load_i64,
    atomic_rmw_i32,
    atomic_store_i64,
    store_i32,
    store_i64,
    store_ptr,
    wrapping_mul_i64,
)

py_incref            = extern("py_incref",            (c_ptr,),                     c_void)
py_decref            = extern("py_decref",            (c_ptr,),                     c_void)
pcc_gc_backend = extern("pcc_gc_backend", (), c_int64)
pcc_gc_scheduler_root_register_handle = extern(
    "pcc_gc_scheduler_root_register_handle", (c_ptr,), c_ptr
)
pcc_gc_scheduler_root_unregister_handle = extern(
    "pcc_gc_scheduler_root_unregister_handle", (c_ptr,), c_void
)
pcc_py_gc_minor_graph_lock = extern(
    "pcc_py_gc_minor_graph_lock", (), c_void
)
pcc_py_gc_minor_graph_unlock = extern(
    "pcc_py_gc_minor_graph_unlock", (), c_void
)
pcc_container_lock = extern("pcc_container_lock", (c_ptr,), c_void)
pcc_container_unlock = extern("pcc_container_unlock", (c_ptr,), c_void)
pcc_container_lock_pair = extern("pcc_container_lock_pair", (c_ptr, c_ptr), c_void)
pcc_container_unlock_pair = extern("pcc_container_unlock_pair", (c_ptr, c_ptr), c_void)
pcc_gc_try_init_ptr_locked = extern("pcc_gc_try_init_ptr_locked", (c_ptr, c_ptr), c_int64)
py_typed_method_run = extern(
    "py_typed_method_run", (c_ptr, c_ptr, c_int64, c_ptr, c_ptr), c_void
)
py_str_eq = extern("py_str_eq", (c_ptr, c_ptr), c_int32)
py_obj_hash          = extern("py_obj_hash",          (c_ptr,),                     c_int64)
py_str_hash          = extern("py_str_hash",          (c_ptr,),                     c_int64)
py_obj_eq            = extern("py_obj_eq",            (c_ptr, c_ptr),               c_int32)
py_err_occurred      = extern("py_err_occurred",      (),                           c_int64)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
py_obj_next = extern("py_obj_next", (c_ptr,), c_ptr)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_hash_key_error = extern("py_hash_key_error", (c_ptr, c_int64), c_void)
py_exc_new           = extern("py_exc_new",           (c_int64, c_ptr),             c_ptr)
py_raise             = extern("py_raise",             (c_ptr,),                     c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_gc_track          = extern("py_gc_track",          (c_ptr,),                     c_void)
pcc_gc_store_ptr     = extern("pcc_gc_store_ptr",     (c_ptr, c_ptr, c_ptr),        c_void)
pcc_gc_store_ptr_plan_init = extern(
    "pcc_gc_store_ptr_plan_init", (c_ptr, c_ptr, c_int64), c_void
)
pcc_gc_store_ptr_plan_commit_locked = extern(
    "pcc_gc_store_ptr_plan_commit_locked",
    (c_ptr, c_ptr, c_ptr, c_ptr),
    c_int64,
)
pcc_gc_store_ptr_plan_commit_sentinel_aware_locked = extern(
    "pcc_gc_store_ptr_plan_commit_sentinel_aware_locked",
    (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr),
    c_int64,
)
pcc_gc_store_ptr_plan_finish = extern(
    "pcc_gc_store_ptr_plan_finish", (c_ptr,), c_void
)
pcc_gc_load_ptr      = extern("pcc_gc_load_ptr",      (c_ptr, c_ptr),               c_ptr)
pcc_gc_alloc         = extern("pcc_gc_alloc",         (c_int64, c_int32, c_int32),  c_ptr)
py_list_new          = extern("py_list_new",          (c_int64,),                   c_ptr)
py_list_append       = extern("py_list_append",       (c_ptr, c_ptr),               c_void)
py_list_get          = extern("py_list_get",          (c_ptr, c_int64),             c_ptr)
py_list_len          = extern("py_list_len",          (c_ptr,),                     c_int64)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_root_copy_lease = extern("pcc_gc_root_copy_lease", (c_ptr, c_ptr), c_int64)
pcc_gc_root_copy_lease_prepare_locked = extern(
    "pcc_gc_root_copy_lease_prepare_locked", (c_ptr, c_ptr, c_int64, c_ptr), c_int64)
pcc_gc_root_copy_lease_finish = extern("pcc_gc_root_copy_lease_finish", (c_ptr,), c_void)
pcc_gc_resolve_root_slot_unlocked = extern(
    "pcc_gc_resolve_root_slot_unlocked", (c_ptr, c_int64), c_ptr)
pcc_gc_root_move = extern("pcc_gc_root_move", (c_ptr, c_ptr), c_int64)
pcc_gc_foreign_lease_acquire = extern("pcc_gc_foreign_lease_acquire", (c_ptr,), c_int64)
pcc_gc_foreign_lease_release = extern("pcc_gc_foreign_lease_release", (c_ptr, c_int64), c_int64)


pcc_gc_root_copy_owned_prepare_locked = extern(
    "pcc_gc_root_copy_owned_prepare_locked", (c_ptr, c_ptr, c_ptr), c_int64)
pcc_gc_store_root_plan_finish = extern("pcc_gc_store_root_plan_finish", (c_ptr,), c_void)
pcc_gc_register_continuation_root_node = extern(
    "pcc_gc_register_continuation_root_node", (c_ptr, c_ptr), c_ptr)
pcc_gc_unregister_continuation_root_node = extern(
    "pcc_gc_unregister_continuation_root_node", (c_ptr,), c_void)
pcc_gc_note_store = extern("pcc_gc_note_store", (), c_void)
define_global_i32("pcc_set_bulk_pending_map", 1)


# INITIAL_CAPACITY is intentionally NOT a module-level constant —
# pcc-Python initializes module-level integers in the auto-generated
# main(), which the Makefile strips for library .o builds. Inline 8
# at the call site instead.


def _ptr_is_set(o) -> bool:
    if ptr_is_null(o) != 0:
        return False
    if is_tagged_int(o) != 0:
        return False
    return load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_SET


def _set_table_lock(s) -> None:
    """Lock ``s``'s table in container mode (no-op otherwise).

    In container mode (GC0 without the provenance probe) every transaction
    on a set's size, capacity, fill or table holds this lock, readers and
    writers alike, and so does the concurrent collector's scan of the set.
    A pop, and a contains, a remove or an add of a tagged int or an exact
    str, hold it alone (_set_read_lock, _set_pop_gc0_locked,
    _set_scalar_gc0_locked), so carriers working on different sets do not
    queue on the graph lock. Every other transaction
    takes the graph lock outside it (_set_graph_table_lock), which also keeps
    a table replacement (_rehash frees the old table) excluded from both.
    The holder takes no other lock, runs no user code and allocates nothing.
    """
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        pcc_container_lock(s)


def _set_table_unlock(s) -> None:
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        pcc_container_unlock(s)


def _set_read_lock(s) -> None:
    """Lock ``s`` for a callback-free transaction on its table alone."""
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        pcc_container_lock(s)
        return
    pcc_py_gc_minor_graph_lock()


def _set_read_unlock(s) -> None:
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        pcc_container_unlock(s)
        return
    pcc_py_gc_minor_graph_unlock()


def _set_graph_table_lock(s) -> None:
    """The graph lock, then ``s``'s table lock: a graph-locked transaction
    that reads or writes ``s``'s table."""
    pcc_py_gc_minor_graph_lock()
    _set_table_lock(s)


def _set_graph_table_unlock(s) -> None:
    _set_table_unlock(s)
    pcc_py_gc_minor_graph_unlock()


def _set_graph_table_lock_pair(s, other) -> None:
    """The graph lock, then both sets' table locks (``other`` may be ``s``)."""
    pcc_py_gc_minor_graph_lock()
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        pcc_container_lock_pair(s, other)


def _set_graph_table_unlock_pair(s, other) -> None:
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        pcc_container_unlock_pair(s, other)
    pcc_py_gc_minor_graph_unlock()


def _set_scalar_key_kind(item) -> int:
    """1 for a tagged int, 2 for an exact str, 0 otherwise: the items whose
    hash and equality against an entry of their own kind run no callback."""
    if is_tagged_int(item) != 0:
        return 1
    if load_i32(item, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        return 2
    return 0


def _set_scalar_hash(key, kind: int) -> int:
    # A tagged int or an exact str (_set_scalar_key_kind): neither hash can
    # raise or run user code.
    if kind == 1:
        return py_obj_hash(key)
    return py_str_hash(key)


def _set_gc0_admitted_locked() -> int:
    """The GC0 retain of pcc_gc_try_init_ptr_locked applies: no foreign
    switch, no count-free backend, no runtime log (py_dict's gate)."""
    if (atomic_load_i64(global_addr("pcc_gc_foreign_lease_active"), 0, "acquire") < 0
            or load_i32(global_addr("pcc_gc_refcount_atomic"), 0) == 0
            or load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0):
        return 0
    return 1


def _set_take_entry_locked(s, entries, capacity: int, position: int):
    """Empty the live slot ``position`` and return its key with the
    reference the table had. The caller holds ``s``'s table lock."""
    key = load_ptr(entries, position * 16 + 8)
    store_ptr(entries, position * 16 + 8, global_load_ptr("py_set_dummy"))
    atomic_store_i64(s, 16, load_i64(s, 16) - 1, "release")
    _set_call_bump_version(entries, capacity)
    return key


def _set_pop_gc0_locked(s):
    """Take any entry of ``s`` in one transaction on its table, or return NULL
    with the set unchanged when it is empty or the rooted pop must decide.

    A pop hashes and compares nothing, so it runs no callback, and the
    table's reference becomes the caller's.
    """
    taken = null()
    _set_read_lock(s)
    entries = load_ptr(s, 40)
    capacity: int = load_i64(s, 24)
    if (_set_gc0_admitted_locked() != 0 and ptr_is_null(entries) == 0
            and capacity > 0 and load_i64(s, 16) > 0):
        dummy = global_load_ptr("py_set_dummy")
        # Start after the slot of the last pop, as _set_pop_owned does.
        position: int = load_i64(entries, capacity * 16 + 8)
        probes: int = 0
        while probes < capacity:
            if position >= capacity:
                position = 0
            key = load_ptr(entries, position * 16 + 8)
            if ptr_is_null(key) == 0 and ptr_eq(key, dummy) == 0:
                taken = _set_take_entry_locked(s, entries, capacity, position)
                store_i64(entries, capacity * 16 + 8, position + 1)
                break
            position = position + 1
            probes = probes + 1
    _set_read_unlock(s)
    return taken


def _set_scalar_gc0_locked(s, item, kind: int, hash_value: int, mode: int) -> int:
    """Contains (mode 0), remove (mode 1) or add (mode 2) of a tagged-int or
    exact-str item in one transaction on ``s``'s table.

    Returns 1 when the item is present (remove: was, and is removed), 0 when
    it is absent or was inserted (add), and -1, with the set unchanged, when
    the rooted operation must decide: an equal-hash entry of another type
    needs py_obj_eq, the table is past its growth threshold, the retain is
    refused, or the GC0 retain does not apply. The insert retains the item
    inside the transaction; the insert that crosses the growth threshold
    grows the table after it, under the graph lock.
    """
    sources = stack_alloc(8)
    store_ptr(sources, 0, item)
    status: int = -1
    crossed: int = 0
    removed = null()
    _set_read_lock(s)
    entries = load_ptr(s, 40)
    capacity: int = load_i64(s, 24)
    if _set_gc0_admitted_locked() != 0 and ptr_is_null(entries) == 0 and capacity > 0:
        dummy = global_load_ptr("py_set_dummy")
        mask: int = capacity - 1
        perturb: int = hash_value
        position: int = hash_value & mask
        tombstone: int = -1
        probes: int = 0
        searching: int = 1
        while searching != 0 and probes < capacity + 16:
            key = load_ptr(entries, position * 16 + 8)
            if ptr_is_null(key) != 0:
                searching = 0
                if mode != 2:
                    status = 0
                else:
                    fill: int = load_i64(s, 32)
                    target: int = position
                    if tombstone >= 0:
                        target = tombstone
                    field = ptr_add(entries, target * 16 + 8)
                    previous = load_ptr(field, 0)
                    if fill <= (capacity * 2) // 3:
                        store_ptr(field, 0, null())
                        if pcc_gc_try_init_ptr_locked(field, sources) != 0:
                            _set_call_bump_version(entries, capacity)
                            store_i64(entries, target * 16, hash_value)
                            atomic_store_i64(s, 16, load_i64(s, 16) + 1, "release")
                            if ptr_is_null(previous) != 0:
                                store_i64(s, 32, fill + 1)
                                if fill + 1 > (capacity * 2) // 3:
                                    crossed = 1
                            status = 0
                        else:
                            store_ptr(field, 0, previous)
            elif ptr_eq(key, dummy) != 0:
                if tombstone < 0:
                    tombstone = position
            elif load_i64(entries, position * 16) == hash_value:
                if ptr_eq(key, item) != 0:
                    status = 1
                    searching = 0
                elif is_tagged_int(key) == 0:
                    # Another tagged int is another value and never equals a
                    # str; a heap key compares without a callback only as a
                    # str against a str.
                    if kind == 2 and load_i32(key, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
                        if py_str_eq(key, item) != 0:
                            status = 1
                            searching = 0
                    else:
                        # 1 == True == 1.0, or a user __eq__: py_obj_eq decides.
                        searching = 0
            if searching != 0:
                perturb = _perturb_shift5(perturb)
                position = (position * 5 + perturb + 1) & mask
                probes = probes + 1
        if mode == 1 and status == 1:
            removed = _set_take_entry_locked(s, entries, capacity, position)
    _set_read_unlock(s)
    if ptr_is_null(removed) == 0:
        py_decref(removed)
    # Only the insert that crossed the threshold looks again: _maybe_grow
    # reads under the graph lock. A later insert finds the table past its
    # threshold and takes the rooted operation, which grows it.
    if crossed != 0:
        _maybe_grow(s)
    return status


def _alloc_entries(capacity: int):
    # SetEntry is 16 bytes: i64 hash + ptr key.
    # Private table trailer, not a PyObject* and not part of the GC4
    # remembered payload span. All table allocations go through this owner.
    # It detects a mutation across unlocked Python equality, including ABA
    # from allocator reuse, without altering the public 48-byte set layout.
    if capacity <= 0 or capacity > 576460752303423486:
        return null()
    total = capacity * 16 + 16
    entries = malloc(total)
    if ptr_is_null(entries) != 0:
        return entries
    memset(entries, 0, total)
    return entries


def _entry_key(s, entries, slot_off: int):
    k = load_ptr(entries, slot_off + 8)
    if ptr_is_null(k) != 0:
        return k
    if ptr_eq(k, global_load_ptr("py_set_dummy")) != 0:
        return k
    return pcc_gc_load_ptr(s, ptr_add(entries, slot_off + 8))


def _perturb_shift5(perturb: int) -> int:
    # Mirror ``(uint64_t)perturb >> 5`` while the pcc-Python runtime exposes
    # only signed i64 arithmetic.  Arithmetic shift differs from logical
    # shift by exactly 2**59 when the input's high bit is set.
    shifted: int = perturb >> 5
    if perturb < 0:
        shifted = shifted + 576460752303423488
    return shifted


def _set_call_bump_version(entries, capacity: int) -> None:
    store_i64(entries, capacity * 16, load_i64(entries, capacity * 16) + 1)


def _set_remove_rooted_slot(
    set_slot,
    set_handle,
    entries,
    capacity: int,
    slot: int,
    expected_slot,
    expected_hash: int,
) -> int:
    owner = load_ptr(set_slot, 0)
    plan = stack_alloc(128)
    pcc_gc_store_ptr_plan_init(plan, owner, pcc_gc_backend())
    _set_graph_table_lock(owner)
    s = load_ptr(set_slot, 0)
    committed: int = 0
    if ptr_eq(s, owner) != 0 and _ptr_is_set(s):
        if (
            ptr_eq(load_ptr(s, 40), entries) != 0
            and load_i64(s, 24) == capacity
            and slot >= 0
            and slot < capacity
        ):
            slot_off: int = slot * 16
            key = load_ptr(entries, slot_off + 8)
            dummy = global_load_ptr("py_set_dummy")
            matches: int = 1
            if ptr_is_null(expected_slot) == 0:
                # A successful lookup is not a reservation. Another mutator
                # can remove that entry and reuse its tombstone before this
                # lock is acquired, without changing table/capacity. The
                # expected owning root is counted-leased through this commit.
                matches = ptr_eq(key, load_ptr(expected_slot, 0))
                if load_i64(entries, slot_off) != expected_hash:
                    matches = 0
            if matches != 0 and ptr_is_null(key) == 0 and ptr_eq(key, dummy) == 0:
                # The tombstone is a sentinel, not a reference.  Storing it
                # through the ordinary commit path increfed it, and the incref
                # begins with the provenance probe, so every discard paid
                # pcc_gc_granule_is_object_start to learn that py_set_dummy is
                # not an object.  The sentinel path still releases the old key.
                committed = pcc_gc_store_ptr_plan_commit_sentinel_aware_locked(
                    plan,
                    s,
                    ptr_add(entries, slot_off + 8),
                    dummy,
                    dummy,
                )
                if committed != 0:
                    size: int = load_i64(s, 16)
                    atomic_store_i64(s, 16, size - 1, "release")
                    _set_call_bump_version(entries, capacity)
    _set_graph_table_unlock(owner)
    pcc_gc_store_ptr_plan_finish(plan)
    return committed


def _set_lookup_rooted(s, item, mode: int, hash_val: int, hash_known: int) -> int:
    return _set_scalar_rooted(s, item, mode, hash_val, hash_known)


def _rehash_find_empty_slot(
    entries, capacity: int, hash_value: int
) -> int:
    mask: int = capacity - 1
    perturb: int = hash_value
    slot: int = hash_value & mask
    probes: int = 0
    while probes < capacity + 16:
        if ptr_is_null(load_ptr(entries, slot * 16 + 8)) != 0:
            return slot
        perturb = _perturb_shift5(perturb)
        slot = (slot * 5 + perturb + 1) & mask
        probes = probes + 1
    return -1


def _rehash(s, new_capacity: int) -> int:
    """Move ``s``'s keys to a table of ``new_capacity`` slots, dropping the
    tombstones.

    The new table is allocated outside the locks and filled under them from
    the table as it is then, so keys that other carriers added or removed
    meanwhile do not matter: the new table has room for every slot of the
    old one. Returns 0 when the set got a new table, from this call or from
    another carrier, and -1, with the table unchanged, when this call could
    not allocate one.
    """
    if ptr_is_null(s) != 0 or new_capacity <= 0:
        return -1

    _set_graph_table_lock(s)
    old_entries = load_ptr(s, 40)
    old_capacity: int = load_i64(s, 24)
    old_fill: int = load_i64(s, 32)
    _set_graph_table_unlock(s)
    if ptr_is_null(old_entries) != 0 or old_capacity <= 0:
        return -1
    if new_capacity < old_capacity or old_fill <= (old_capacity * 2) // 3:
        # Another carrier replaced the table after _maybe_grow read it.
        return 0

    new_entries = _alloc_entries(new_capacity)
    slot_pairs = malloc(old_capacity * 16)
    if ptr_is_null(new_entries) != 0 or ptr_is_null(slot_pairs) != 0:
        free(slot_pairs)
        free(new_entries)
        return -1
    memset(slot_pairs, 0, old_capacity * 16)

    _set_graph_table_lock(s)
    if ptr_eq(load_ptr(s, 40), old_entries) == 0 or load_i64(s, 24) != old_capacity:
        _set_graph_table_unlock(s)
        free(slot_pairs)
        free(new_entries)
        return 0

    dummy = global_load_ptr("py_set_dummy")
    old_index: int = 0
    new_size: int = 0
    pair_count: int = 0
    copy_valid: int = 1
    while old_index < old_capacity:
        old_off: int = old_index * 16
        key = _entry_key(s, old_entries, old_off)
        if ptr_is_null(key) == 0:
            if ptr_eq(key, dummy) == 0:
                hash_value: int = load_i64(old_entries, old_off)
                target_slot: int = _rehash_find_empty_slot(
                    new_entries, new_capacity, hash_value
                )
                if target_slot < 0:
                    copy_valid = 0
                    break
                new_off: int = target_slot * 16
                store_i64(new_entries, new_off, hash_value)
                store_ptr(new_entries, new_off + 8, key)
                store_ptr(
                    slot_pairs,
                    pair_count * 16,
                    ptr_add(old_entries, old_off + 8),
                )
                store_ptr(
                    slot_pairs,
                    pair_count * 16 + 8,
                    ptr_add(new_entries, new_off + 8),
                )
                pair_count = pair_count + 1
                new_size = new_size + 1
        old_index = old_index + 1

    retargeted: int = 0
    if copy_valid != 0:
        retargeted = 1
    if copy_valid == 0 or retargeted == 0:
        _set_graph_table_unlock(s)
        free(slot_pairs)
        free(new_entries)
        return -1
    pair_index: int = 0
    while pair_index < pair_count:
        new_slot = load_ptr(slot_pairs, pair_index * 16 + 8)
        pair_index = pair_index + 1
    store_i64(new_entries, new_capacity * 16, load_i64(old_entries, old_capacity * 16) + 1)
    store_ptr(s, 40, new_entries)
    store_i64(s, 24, new_capacity)
    atomic_store_i64(s, 16, new_size, "release")
    store_i64(s, 32, new_size)
    _set_graph_table_unlock(s)
    free(old_entries)
    free(slot_pairs)
    return 0


def _maybe_grow(s) -> int:
    _set_graph_table_lock(s)
    capacity: int = load_i64(s, 24)
    fill: int = load_i64(s, 32)
    size: int = load_i64(s, 16)
    _set_graph_table_unlock(s)
    threshold: int = (capacity * 2) // 3
    if fill <= threshold:
        return 0
    new_cap: int = capacity
    if size > threshold // 2:
        new_cap = capacity * 2
    return _rehash(s, new_cap)


@c_abi_export("py_set_new")
def py_set_new():
    s = pcc_gc_alloc(48, PY_TYPE_SET, 0)  # sizeof(PySetObject), PY_TYPE_SET
    if ptr_is_null(s) != 0:
        return null()
    store_i64(s, 16, 0)    # size
    store_i64(s, 24, 0)    # capacity
    store_i64(s, 32, 0)    # fill
    store_ptr(s, 40, null())    # entries
    # Alloc initial entries table (capacity = 8, must be power of 2).
    entries = _alloc_entries(8)
    if ptr_is_null(entries) != 0:
        py_decref(s)
        return null()
    store_ptr(s, 40, entries)
    store_i64(s, 24, 8)
    py_gc_track(s)
    return s


@c_abi_export("py_set_add")
def py_set_add(s, item) -> None:
    if ptr_is_null(s) != 0:
        return
    if ptr_is_null(item) != 0:
        return
    if not _ptr_is_set(s):
        # A subclass instance behind a set annotation (py_typed_containers.py).
        py_typed_method_run(s, cstr("add"), 1, item, null())
        return
    _set_lookup_rooted(s, item, 2, 0, 0)


@c_abi_export("py_set_update")
def py_set_update(dst, src) -> None:
    if ptr_is_null(dst) != 0:
        return
    if ptr_is_null(src) != 0:
        return
    _set_scalar_rooted(dst, src, 3, 0, 0)


def _set_is_frozen(o) -> int:
    """1 when ``o`` is a frozenset: a set object carrying PY_FLAG_SET_FROZEN."""
    if not _ptr_is_set(o):
        return 0
    if (load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_SET_FROZEN) != 0:
        return 1
    return 0


@c_abi_export("py_set_freeze_unpublished")
def _set_freeze(s):
    """Mark the new, unpublished set ``s`` a frozenset and return it (NULL
    stays NULL)."""
    if ptr_is_null(s) == 0:
        atomic_rmw_i32("or", s, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_SET_FROZEN, "relaxed")
    return s


@c_abi_export("py_set_is_frozen")
def py_set_is_frozen(o) -> int:
    return _set_is_frozen(o)


@c_abi_export("py_frozenset_new")
def py_frozenset_new():
    """A new empty frozenset."""
    return _set_freeze(py_set_new())


@c_abi_export("py_frozenset_from_iterable")
def py_frozenset_from_iterable(src):
    """frozenset(src): an exact frozenset argument comes back itself, as in
    CPython; anything else gives a new frozenset of its items. NULL with the
    exception set on failure."""
    if _set_is_frozen(src) != 0:
        py_incref(src)
        return src
    return _set_freeze(py_set_from_iterable(src))


def _frozenset_shuffle(h: int) -> int:
    # 64-bit arithmetic that wraps. ``<<`` and ``*`` on an int widen to a heap
    # integer past 64 bits, which cannot be made under the graph lock.
    mixed: int = h ^ 89869747 ^ logical_shift_left_i64(h, 16)
    return wrapping_mul_i64(mixed, 3644798167)


@c_abi_export("py_frozenset_hash")
def py_frozenset_hash(s) -> int:
    """CPython's frozenset_hash, so equal frozensets of ints hash alike in
    both: the shuffled entry hashes xored together (order-free), the size
    folded in, then dispersed. A frozenset's table never changes after it is
    published, but the read lock keeps the walk off a concurrent scan."""
    hash_value: int = 0
    dummy = global_load_ptr("py_set_dummy")
    _set_read_lock(s)
    entries = load_ptr(s, 40)
    capacity: int = load_i64(s, 24)
    size: int = load_i64(s, 16)
    slot: int = 0
    while slot < capacity:
        key = load_ptr(entries, slot * 16 + 8)
        if ptr_is_null(key) == 0 and ptr_eq(key, dummy) == 0:
            hash_value = hash_value ^ _frozenset_shuffle(load_i64(entries, slot * 16))
        slot = slot + 1
    _set_read_unlock(s)
    hash_value = hash_value ^ ((size + 1) * 1927868237)
    hash_value = hash_value ^ logical_shift_right_i64(hash_value, 11) ^ logical_shift_right_i64(hash_value, 25)
    hash_value = wrapping_mul_i64(hash_value, 69069) + 907133923
    if hash_value == -1:
        return 590923713
    return hash_value


# The binary operators make a set of the left operand's kind: a frozenset
# on the left gives a frozenset, as CPython's set_or copies its left
# operand's type.
@c_abi_export("py_set_union")
def py_set_union(a, b):
    frozen: int = _set_is_frozen(a)
    result = _set_binary_owned(a, b, 0)
    if frozen != 0:
        return _set_freeze(result)
    return result


@c_abi_export("py_set_intersection")
def py_set_intersection(a, b):
    frozen: int = _set_is_frozen(a)
    result = _set_binary_owned(a, b, 1)
    if frozen != 0:
        return _set_freeze(result)
    return result


@c_abi_export("py_set_difference")
def py_set_difference(a, b):
    frozen: int = _set_is_frozen(a)
    result = _set_binary_owned(a, b, 2)
    if frozen != 0:
        return _set_freeze(result)
    return result


@c_abi_export("py_set_symmetric_difference")
def py_set_symmetric_difference(a, b):
    frozen: int = _set_is_frozen(a)
    result = _set_binary_owned(a, b, 6)
    if frozen != 0:
        return _set_freeze(result)
    return result


@c_abi_export("py_set_intersection_update")
def py_set_intersection_update(dst, other) -> None:
    _set_scalar_rooted(dst, other, 4, 0, 0)


@c_abi_export("py_set_difference_update")
def py_set_difference_update(dst, other) -> None:
    _set_scalar_rooted(dst, other, 5, 0, 0)


@c_abi_export("py_set_symmetric_difference_update")
def py_set_symmetric_difference_update(dst, other) -> None:
    _set_scalar_rooted(dst, other, 6, 0, 0)


def _set_predicate_hold(slots, index: int, value) -> int:
    store_ptr(slots, index * 8, value)
    return 1


def _set_predicate_load(slots, index: int):
    return load_ptr(slots, index * 8)


def _set_predicate_drop(slots, index: int) -> None:
    value = _set_predicate_load(slots, index)
    store_ptr(slots, index * 8, null())
    if index >= 2:
        py_decref(value)


# Constructor input, result and pending exception keep separate actual owners.
_SET_CONSTRUCTOR_SOURCE = 0
_SET_CONSTRUCTOR_RESULT = 1
_SET_CONSTRUCTOR_ERROR = 2
_SET_CONSTRUCTOR_SLOT_COUNT = 3
_SET_CONSTRUCTOR_SLOT_BYTES = 8

define_global_i32("pcc_set_constructor_borrowed_map", -1)
define_global_i32("pcc_set_constructor_owned_map", 3)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_root_copy_borrowed_lease = extern("pcc_gc_root_copy_borrowed_lease", (c_ptr, c_ptr), c_int64)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)


def _set_constructor_drop(slots: c_ptr, tokens: c_ptr, index: int) -> None:
    slot = ptr_add(slots, index * _SET_CONSTRUCTOR_SLOT_BYTES)
    token: int = load_i64(tokens, index * _SET_CONSTRUCTOR_SLOT_BYTES)
    if token >= 0:
        if pcc_gc_foreign_lease_release(slot, token) < 0:
            pcc_platform_abort()
            return
    store_i64(tokens, index * _SET_CONSTRUCTOR_SLOT_BYTES, -1)
    pcc_gc_store_root(slot, null())


@c_abi_export("py_set_from_iterable")
def py_set_from_iterable(src):
    borrowed = stack_alloc(_SET_CONSTRUCTOR_SLOT_BYTES)
    store_ptr(borrowed, 0, src)
    pcc_gc_frame_enter(global_addr("pcc_set_constructor_borrowed_map"), borrowed)
    slots = stack_alloc(_SET_CONSTRUCTOR_SLOT_COUNT * _SET_CONSTRUCTOR_SLOT_BYTES)
    tokens = stack_alloc(_SET_CONSTRUCTOR_SLOT_COUNT * _SET_CONSTRUCTOR_SLOT_BYTES)
    memset(slots, 0, _SET_CONSTRUCTOR_SLOT_COUNT * _SET_CONSTRUCTOR_SLOT_BYTES)
    index: int = 0
    while index < _SET_CONSTRUCTOR_SLOT_COUNT:
        store_i64(tokens, index * _SET_CONSTRUCTOR_SLOT_BYTES, -1)
        index = index + 1
    pcc_gc_frame_enter(global_addr("pcc_set_constructor_owned_map"), slots)
    source_slot = ptr_add(slots, _SET_CONSTRUCTOR_SOURCE * _SET_CONSTRUCTOR_SLOT_BYTES)
    result_slot = ptr_add(slots, _SET_CONSTRUCTOR_RESULT * _SET_CONSTRUCTOR_SLOT_BYTES)
    error_slot = ptr_add(slots, _SET_CONSTRUCTOR_ERROR * _SET_CONSTRUCTOR_SLOT_BYTES)
    token: int = pcc_gc_root_copy_borrowed_lease(source_slot, borrowed)
    store_i64(tokens, _SET_CONSTRUCTOR_SOURCE * _SET_CONSTRUCTOR_SLOT_BYTES, token)
    ok: int = 1
    if token < 0:
        _set_call_error(7, cstr("cannot retain set constructor input"))
        ok = 0
    if ok != 0:
        # Empty registered owner receives the actual NEW result before any call.
        store_ptr(result_slot, 0, py_set_new())
        if ptr_is_null(load_ptr(result_slot, 0)) != 0:
            _set_call_error(19, cstr("cannot allocate set"))
            ok = 0
        else:
            token = pcc_gc_foreign_lease_acquire(result_slot)
            store_i64(tokens, _SET_CONSTRUCTOR_RESULT * _SET_CONSTRUCTOR_SLOT_BYTES, token)
            if token < 0:
                _set_call_error(7, cstr("cannot lease set constructor result"))
                ok = 0
    if ok != 0:
        py_set_update(load_ptr(result_slot, 0), load_ptr(source_slot, 0))
        if py_err_occurred() != 0:
            ok = 0
    py_tls_exc_swap_slot(error_slot)
    store_ptr(borrowed, 0, null())
    _set_constructor_drop(slots, tokens, _SET_CONSTRUCTOR_SOURCE)
    if ok == 0:
        _set_constructor_drop(slots, tokens, _SET_CONSTRUCTOR_RESULT)
    py_clear_exception()
    py_tls_exc_swap_slot(error_slot)
    # The only raw return transfer happens after every callback-capable cleanup.
    token = load_i64(tokens, _SET_CONSTRUCTOR_RESULT * _SET_CONSTRUCTOR_SLOT_BYTES)
    if token >= 0:
        if pcc_gc_foreign_lease_release(result_slot, token) < 0:
            pcc_platform_abort()
            return null()
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(result_slot)


def _set_predicate_iterable(a, b, superset: int) -> int:
    # Borrowed receiver/input, owned iterator/matched-set/current item.
    slots = stack_alloc(40)
    memset(slots, 0, 40)
    ok: int = _set_predicate_hold(slots, 0, a)
    if ok != 0:
        ok = _set_predicate_hold(slots, 1, b)
    if ok != 0:
        iterator = py_obj_iter(_set_predicate_load(slots, 1))
        ok = _set_predicate_hold(slots, 2, iterator)
        if ptr_is_null(iterator) != 0:
            ok = 0
    if ok != 0 and superset == 0:
        matched = py_set_new()
        ok = _set_predicate_hold(slots, 3, matched)
        if ptr_is_null(matched) != 0:
            py_raise_owned(py_exc_new(19, cstr("cannot allocate set predicate state")))
            ok = 0
    result: int = 0
    while ok != 0:
        item = py_obj_next(_set_predicate_load(slots, 2))
        if ptr_is_null(item) != 0:
            if py_err_occurred() != 0:
                if py_exc_matches(py_current_exception(), py_exc_builtin_class(8)) != 0:
                    py_clear_exception()
                    if superset != 0:
                        result = 1
                    elif py_set_len(_set_predicate_load(slots, 3)) == py_set_len(_set_predicate_load(slots, 0)):
                        result = 1
            else:
                py_raise_owned(py_exc_new(7, cstr("set predicate iterator returned NULL without an exception")))
            break
        ok = _set_predicate_hold(slots, 4, item)
        if ok != 0:
            hash_val: int = py_obj_hash(_set_predicate_load(slots, 4))
            if superset != 0 and py_err_occurred() != 0:
                # issuperset looks each item up as a set element; issubset
                # builds an intersection, whose hash error CPython keeps.
                py_hash_key_error(_set_predicate_load(slots, 4), 0)
            found: int = 0
            if py_err_occurred() == 0:
                found = py_set_contains_hash(_set_predicate_load(slots, 0),
                                              _set_predicate_load(slots, 4), hash_val)
            if py_err_occurred() != 0:
                ok = 0
            elif superset != 0 and found == 0:
                break
            elif superset == 0 and found != 0:
                py_set_add_hash(_set_predicate_load(slots, 3),
                                _set_predicate_load(slots, 4), hash_val)
                if py_err_occurred() != 0:
                    ok = 0
                elif py_set_len(_set_predicate_load(slots, 3)) == py_set_len(_set_predicate_load(slots, 0)):
                    result = 1
                    break
        _set_predicate_drop(slots, 4)
    index: int = 4
    while index >= 0:
        _set_predicate_drop(slots, index)
        index = index - 1
    return result


@c_abi_export("py_set_issubset")
def py_set_issubset(a, b) -> int:
    if not _ptr_is_set(a):
        return 0
    if not _ptr_is_set(b):
        return _set_predicate_iterable(a, b, 0)
    return _set_scalar_rooted(a, b, 8, 0, 0)


@c_abi_export("py_set_tables_equal")
def py_set_tables_equal(a, b) -> int:
    return _set_scalar_rooted(a, b, 9, 0, 0)


@c_abi_export("py_set_issuperset")
def py_set_issuperset(a, b) -> int:
    if not _ptr_is_set(a):
        return 0
    if not _ptr_is_set(b):
        return _set_predicate_iterable(a, b, 1)
    return py_set_issubset(b, a)


@c_abi_export("py_set_items")
def py_set_items(s):
    return _set_snapshot_owned(s)


@c_abi_export("py_set_clear")
def py_set_clear(s) -> None:
    if _ptr_is_set(s):
        _set_scalar_rooted(s, null(), 7, 0, 0)


@c_abi_export("py_set_pop")
def py_set_pop(s):
    if _ptr_is_set(s):
        taken = _set_pop_gc0_locked(s)
        if ptr_is_null(taken) == 0:
            return taken
    return _set_pop_owned(s)


@c_abi_export("py_set_contains")
def py_set_contains(s, item) -> int:
    if ptr_is_null(s) != 0:
        return 0
    if ptr_is_null(item) != 0:
        return 0
    return _set_lookup_rooted(s, item, 0, 0, 0)


@c_abi_export("py_set_contains_hash")
def py_set_contains_hash(s, item, hash_val: int) -> int:
    return _set_lookup_rooted(s, item, 0, hash_val, 1)


@c_abi_export("py_set_add_hash")
def py_set_add_hash(s, item, hash_val: int) -> None:
    _set_lookup_rooted(s, item, 2, hash_val, 1)


@c_abi_export("py_set_remove")
def py_set_remove(s, item) -> int:
    if ptr_is_null(s) != 0:
        return -1
    if ptr_is_null(item) != 0:
        return -1
    if _set_lookup_rooted(s, item, 1, 0, 0) != 0:
        return 0
    return -1


@c_abi_export("py_set_len")
def py_set_len(s) -> int:
    if ptr_is_null(s) != 0:
        return 0
    # This leaf accepts a raw borrowed ABI address; acquiring a lock here
    # could park before registering it. Read the published count in place.
    return atomic_load_i64(s, 16, "acquire")


# Slot-based algebra-call binder. These IDs are shared with set_lowering.py:
# union/intersection/difference/update/intersection_update/difference_update/
# symmetric_difference/symmetric_difference_update = 0..7.
# Every internal slot is registered EMPTY, then receives an owning reference.
# Tokens are counted address leases, never legacy Boolean pin flags.
def _set_call_error(kind: int, message) -> None:
    if py_err_occurred() == 0:
        py_raise_owned(py_exc_new(kind, message))


def _set_call_load(slots, index: int):
    return pcc_gc_load_ptr(null(), ptr_add(slots, index * 8))


def _set_call_lease(slots, tokens, index: int) -> int:
    token: int = pcc_gc_foreign_lease_acquire(ptr_add(slots, index * 8))
    store_i64(tokens, index * 8, token)
    if token < 0:
        _set_call_error(15 if token == -2 else 7, cstr("cannot lease set call operand"))
        return 0
    return 1


def _set_call_copy(slots, tokens, index: int, source_slot) -> int:
    token: int = pcc_gc_root_copy_lease(ptr_add(slots, index * 8), source_slot)
    store_i64(tokens, index * 8, token)
    if token < 0:
        _set_call_error(15 if token == -2 else 7, cstr("cannot retain set call operand"))
        return 0
    return 1


def _set_call_copy_prepare(slots, tokens, index: int, source_slot, plan) -> int:
    # Selection from a mutable payload and retention are one graph transaction.
    # Finish (including diagnostics/finalizers) must happen after outer unlock.
    token: int = pcc_gc_root_copy_lease_prepare_locked(
        ptr_add(slots, index * 8), source_slot, 0, plan)
    store_i64(tokens, index * 8, token)
    return token


def _set_call_copy_finish(plan, token: int) -> int:
    pcc_gc_root_copy_lease_finish(plan)
    if token < 0:
        _set_call_error(15 if token == -2 else 7, cstr("cannot retain set call operand"))
        return 0
    return 1


def _set_call_drop(slots, tokens, index: int) -> None:
    if py_err_occurred() == 0:
        _set_call_drop_one(slots, tokens, index)
        return
    # An equality, __next__, or hash exception belongs to the caller. A
    # callback while retiring its leased item must not overwrite that error.
    saved = stack_alloc(8)
    store_ptr(saved, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_set_bulk_pending_map"), saved)
    py_tls_exc_swap_slot(saved)
    _set_call_drop_one(slots, tokens, index)
    py_clear_exception()
    py_tls_exc_swap_slot(saved)
    pcc_gc_frame_leave(saved)


def _set_call_drop_one(slots, tokens, index: int) -> None:
    slot = ptr_add(slots, index * 8)
    token: int = load_i64(tokens, index * 8)
    if token >= 0:
        status: int = pcc_gc_foreign_lease_release(slot, token)
        if status < 0:
            _set_call_error(7, cstr("set call address lease cleanup failed"))
    store_i64(tokens, index * 8, -1)
    pcc_gc_store_root(slot, null())


def _set_call_new(slots, tokens, index: int) -> int:
    # No helper, safepoint or callback between the owned return and its store.
    store_ptr(slots, index * 8, py_set_new())
    if ptr_is_null(load_ptr(slots, index * 8)) != 0:
        _set_call_error(19, cstr("cannot allocate set call result"))
        return 0
    return _set_call_lease(slots, tokens, index)


def _set_call_move(slots, tokens, destination: int, source: int) -> int:
    status: int = pcc_gc_root_move(ptr_add(slots, destination * 8),
                                  ptr_add(slots, source * 8))
    if status < 0:
        _set_call_error(7, cstr("cannot transfer set call result"))
        return 0
    store_i64(tokens, destination * 8, load_i64(tokens, source * 8))
    store_i64(tokens, source * 8, -1)
    return 1


def _set_call_insert_prepare(slots, target: int, entries, capacity: int,
                             position: int, hash_value: int, plan) -> int:
    # Lookup still owns the graph and table locks. Releasing them before
    # insertion would let a concurrent equal key occupy an earlier newly
    # created tombstone, even while this selected slot remains empty in the
    # same table.
    s = _set_call_load(slots, target)
    pcc_gc_store_ptr_plan_init(plan, s, pcc_gc_backend())
    if ptr_eq(load_ptr(s, 40), entries) == 0 or load_i64(s, 24) != capacity:
        return 0
    key_slot = ptr_add(entries, position * 16 + 8)
    old = load_ptr(key_slot, 0)
    dummy = global_load_ptr("py_set_dummy")
    was_empty: int = ptr_is_null(old)
    if was_empty == 0 and ptr_eq(old, dummy) == 0:
        return 0
    committed: int = pcc_gc_store_ptr_plan_commit_sentinel_aware_locked(
        plan, s, key_slot, _set_call_load(slots, 7), dummy)
    if committed != 0:
        _set_call_bump_version(entries, capacity)
        store_i64(entries, position * 16, hash_value)
        atomic_store_i64(s, 16, load_i64(s, 16) + 1, "release")
        if was_empty != 0:
            store_i64(s, 32, load_i64(s, 32) + 1)
    return committed


def _set_call_insert_finish(slots, target: int, plan, committed: int) -> None:
    # Deferred diagnostics/refcounts and growth happen after outermost unlock.
    # The caller's counted target lease survives both operations.
    pcc_gc_store_ptr_plan_finish(plan)
    if committed != 0:
        _maybe_grow(_set_call_load(slots, target))
    else:
        _set_call_error(7, cstr("cannot commit set call insertion"))


def _set_call_lookup(slots, tokens, target: int, hash_value: int, mode: int) -> int:
    # The target and item (slot 7) already have counted leases. Candidate
    # equality may mutate/rehash the target; revalidate before any commit.
    # No raw table/key pointer survives an unlocked callback unprotected.
    candidate_plan = stack_alloc(256)
    insertion_plan = stack_alloc(128)
    while py_err_occurred() == 0:
        # The target's leased slot never changes during the call.
        s = _set_call_load(slots, target)
        _set_graph_table_lock(s)
        item = _set_call_load(slots, 7)
        entries = load_ptr(s, 40)
        capacity: int = load_i64(s, 24)
        version: int = load_i64(entries, capacity * 16)
        mask: int = capacity - 1
        perturb: int = hash_value
        position: int = hash_value & mask
        tombstone: int = -1
        probes: int = 0
        restart: int = 0
        dummy = global_load_ptr("py_set_dummy")
        while probes < capacity + 16:
            # Peeking for sentinels/hash does not heal an owning entry through
            # the borrowed load barrier. Retain/lease below resolves ownership.
            key = load_ptr(entries, position * 16 + 8)
            if ptr_is_null(key) != 0:
                if tombstone >= 0:
                    position = tombstone
                if mode == 2:
                    committed: int = _set_call_insert_prepare(slots, target, entries,
                        capacity, position, hash_value, insertion_plan)
                    _set_graph_table_unlock(s)
                    _set_call_insert_finish(slots, target, insertion_plan, committed)
                    if committed == 0:
                        restart = 1
                        break
                else:
                    _set_graph_table_unlock(s)
                return 0
            if ptr_eq(key, dummy) != 0:
                if tombstone < 0:
                    tombstone = position
            elif load_i64(entries, position * 16) == hash_value:
                equal: int = ptr_eq(key, item)
                if not (is_tagged_int(key) != 0 and is_tagged_int(item) != 0):
                    token: int = _set_call_copy_prepare(slots, tokens, 9,
                        ptr_add(entries, position * 16 + 8), candidate_plan)
                    _set_graph_table_unlock(s)
                    copied: int = _set_call_copy_finish(candidate_plan, token)
                    if copied == 0:
                        return 0
                    equal = ptr_eq(_set_call_load(slots, 9), _set_call_load(slots, 7))
                    if equal == 0:
                        equal = py_obj_eq(_set_call_load(slots, 9), _set_call_load(slots, 7))
                    _set_graph_table_lock(s)
                    stable: int = 0
                    if ptr_eq(load_ptr(s, 40), entries) != 0 and load_i64(s, 24) == capacity:
                        if (load_i64(entries, position * 16) == hash_value
                            and ptr_eq(load_ptr(entries, position * 16 + 8), _set_call_load(slots, 9)) != 0):
                            stable = 1
                    _set_graph_table_unlock(s)
                    if stable != 0 and equal != 0 and py_err_occurred() == 0:
                        if mode == 1:
                            stable = _set_remove_rooted_slot(ptr_add(slots, target * 8),
                                null(), entries, capacity, position, ptr_add(slots, 72), hash_value)
                        _set_call_drop(slots, tokens, 9)
                        if stable != 0:
                            return 1
                        restart = 1
                        break
                    _set_call_drop(slots, tokens, 9)
                    if py_err_occurred() != 0:
                        return 0
                    # Candidate teardown itself may run a finalizer. Restart
                    # even on inequality; remember its proven slot only while
                    # another graph lease revalidates the same table entry.
                    _set_graph_table_lock(s)
                    if (stable == 0 or ptr_eq(load_ptr(s, 40), entries) == 0
                            or load_i64(s, 24) != capacity or load_i64(entries, capacity * 16) != version):
                        _set_graph_table_unlock(s)
                        restart = 1
                        break
                elif equal != 0:
                    _set_graph_table_unlock(s)
                    if mode == 1:
                        if _set_remove_rooted_slot(ptr_add(slots, target * 8), null(),
                            entries, capacity, position, ptr_add(slots, 56), hash_value) == 0:
                            restart = 1
                            break
                    return 1
            perturb = _perturb_shift5(perturb)
            position = (position * 5 + perturb + 1) & mask
            probes = probes + 1
        if restart == 0:
            # Every slot was probed and none was empty. An insert grows the
            # table after its transaction, so inserts of other carriers can
            # fill it first.
            if mode != 2:
                _set_graph_table_unlock(s)
                return 0
            if tombstone >= 0:
                committed = _set_call_insert_prepare(slots, target, entries,
                    capacity, tombstone, hash_value, insertion_plan)
                _set_graph_table_unlock(s)
                _set_call_insert_finish(slots, target, insertion_plan, committed)
                if committed != 0:
                    return 0
            else:
                _set_graph_table_unlock(s)
                if _maybe_grow(_set_call_load(slots, target)) < 0:
                    _set_call_error(19, cstr("set table allocation failed"))
                    return 0
    return 0


# The root registry accepts positive frame-map widths up to 100000. Use real
# contiguous owning root ranges, not an array of untraced PyObject* pointers.
# The caller allocates stable descriptors/slots; registrations outlive all
# releases, so any later key's finalizer may collect before it is released.
def _set_call_bulk_register(owners, groups, capacity: int) -> int:
    offset: int = 0
    group: int = 0
    while offset < capacity:
        width: int = capacity - offset
        if width > 65536:
            width = 65536
        descriptor = ptr_add(groups, group * 16)
        store_i32(descriptor, 0, width)
        node = pcc_gc_register_continuation_root_node(descriptor, ptr_add(owners, offset * 8))
        if ptr_is_null(node) != 0:
            return 0
        store_ptr(descriptor, 8, node)
        offset = offset + width
        group = group + 1
    return 1


def _set_call_bulk_retire(owners, groups, capacity: int) -> None:
    offset: int = 0
    group: int = 0
    while offset < capacity:
        descriptor = ptr_add(groups, group * 16)
        node = load_ptr(descriptor, 8)
        if ptr_is_null(node) != 0:
            break
        width: int = load_i32(descriptor, 0)
        i: int = 0
        while i < width:
            slot = ptr_add(owners, (offset + i) * 8)
            if ptr_is_null(load_ptr(slot, 0)) == 0:
                pcc_gc_store_root(slot, null())
            i = i + 1
        store_ptr(descriptor, 8, null())
        pcc_gc_unregister_continuation_root_node(node)
        offset = offset + width
        group = group + 1


def _set_call_exchange_locked(owner, field, root, dummy, backend: int) -> None:
    # Both slots OWN their values. Move, don't retain/release: all fallible
    # preparations precede the first exchange. A set tombstone owns nothing.
    # Field identity never changes: GC4's owner/remembered span remains valid.
    old = load_ptr(field, 0)
    if ptr_eq(old, dummy) != 0:
        old = null()
    elif ptr_is_null(old) == 0:
        old = pcc_gc_resolve_root_slot_unlocked(field, 0)
    new = pcc_gc_resolve_root_slot_unlocked(root, 0)
    if backend != 0:
        pcc_gc_note_store()
    store_ptr(root, 0, old)
    store_ptr(field, 0, new)


def _set_call_replace(slots, target: int, source: int) -> int:
    # source=-1 is clear. The caller leases both real sets for the whole
    # operation. Stage retained new owners first; either snapshot is complete
    # or the original receiver is unchanged. Preparation can never partially
    # publish. Only after unlocking do retired owners run any finalizers.
    while True:
        target_set = _set_call_load(slots, target)
        source_set = target_set
        if source >= 0:
            source_set = _set_call_load(slots, source)
        _set_graph_table_lock_pair(target_set, source_set)
        capacity: int = load_i64(target_set, 24)
        needed: int = 0
        if source >= 0:
            if ptr_eq(target_set, source_set) != 0:
                _set_graph_table_unlock_pair(target_set, source_set)
                return 1
            if load_i64(source_set, 16) >= capacity:
                needed = load_i64(source_set, 24)
                if needed <= capacity:
                    if capacity > 288230376151711743:
                        _set_graph_table_unlock_pair(target_set, source_set)
                        _set_call_error(19, cstr("set call replacement is too large"))
                        return 0
                    needed = capacity * 2
        elif load_i64(target_set, 16) == 0 and load_i64(target_set, 32) == 0:
            _set_graph_table_unlock_pair(target_set, source_set)
            return 1
        _set_graph_table_unlock_pair(target_set, source_set)
        old_capacity: int = capacity
        if needed > capacity:
            capacity = needed
        if capacity <= 0 or capacity > 72057594037927935:
            _set_call_error(19, cstr("set call replacement is too large"))
            return 0
        result: int = _set_call_replace_capacity(slots, target, source, old_capacity, capacity)
        if result >= 0:
            return result
        # A concurrent growth finished while preparing scratch storage. The
        # receiver was not touched. Recompute from its active table.


def _set_call_prepare_growth_locked(owner, old, old_capacity: int,
        target, capacity: int, pairs, dummy, backend: int) -> int:
    # Build a private borrowed image in the same positions. On a failed
    # preflight, all original slot owners, their order, and capacity survive.
    # The retarget pair names the *real* old/new owner fields; both are in
    # this one receiver's graph domain, not fields of another set.
    i: int = 0
    count: int = 0
    while i < old_capacity:
        old_slot = ptr_add(old, i * 16 + 8)
        key = load_ptr(old_slot, 0)
        if ptr_is_null(key) == 0 and ptr_eq(key, dummy) == 0:
            key = pcc_gc_resolve_root_slot_unlocked(old_slot, 0)
            new_slot = ptr_add(target, i * 16 + 8)
            store_ptr(new_slot, 0, key)
            store_ptr(pairs, count * 16, old_slot)
            store_ptr(pairs, count * 16 + 8, new_slot)
            count = count + 1
        i = i + 1
    # Provision a missing *old* span before retargeting. On counted GC4 this
    # makes a successful retarget cover the exact existing span, with no late
    # allocation or fallible registration after the commit point. Count-free
    # and non-GC4 simply have no old slot metadata to transfer.
    if backend == 4:
        return 0
    status: int = 1
    return status


def _set_call_replace_capacity(slots, target: int, source: int, old_capacity: int, capacity: int) -> int:
    group_bytes: int = ((capacity + 65535) // 65536) * 16
    owners = malloc(capacity * 8)
    groups = malloc(group_bytes)
    replacement = null()
    plans = null()
    expanded = null()
    retired = null()
    pairs = null()
    if capacity > old_capacity:
        expanded = _alloc_entries(capacity)
        pairs = malloc(old_capacity * 16)
    if source >= 0:
        replacement = _alloc_entries(capacity)
        plans = malloc(capacity * 128)
    if (ptr_is_null(owners) != 0 or ptr_is_null(groups) != 0
            or (source >= 0 and (ptr_is_null(replacement) != 0 or ptr_is_null(plans) != 0))
            or (capacity > old_capacity and (ptr_is_null(expanded) != 0 or ptr_is_null(pairs) != 0))):
        free(pairs)
        free(expanded)
        free(plans)
        free(replacement)
        free(groups)
        free(owners)
        _set_call_error(19, cstr("cannot allocate set call replacement"))
        return 0
    memset(owners, 0, capacity * 8)
    memset(groups, 0, group_bytes)
    result: int = _set_call_bulk_register(owners, groups, capacity)
    prepared: int = 0
    if result == 0:
        _set_call_error(19, cstr("cannot register set replacement owners"))
    else:
        target_set = _set_call_load(slots, target)
        source_set = target_set
        if source >= 0:
            source_set = _set_call_load(slots, source)
        _set_graph_table_lock_pair(target_set, source_set)
        new_size: int = 0
        if load_i64(target_set, 24) != old_capacity:
            result = -1
        dummy = global_load_ptr("py_set_dummy")
        if source >= 0 and result == 1:
            new_size = load_i64(source_set, 16)
            if new_size >= capacity:
                result = -1
            source_cap: int = load_i64(source_set, 24)
            source_entries = load_ptr(source_set, 40)
            i: int = 0
            while i < source_cap and result == 1:
                field = ptr_add(source_entries, i * 16 + 8)
                key = load_ptr(field, 0)
                if ptr_is_null(key) == 0 and ptr_eq(key, dummy) == 0:
                    h: int = load_i64(source_entries, i * 16)
                    pos: int = _rehash_find_empty_slot(replacement, capacity, h)
                    if pos < 0:
                        result = 0
                    else:
                        # Only the occupancy and cached hash are needed. Never
                        # leave an untraced actual key in this raw scratch.
                        store_ptr(replacement, pos * 16 + 8, dummy)
                        store_i64(replacement, pos * 16, h)
                        status: int = pcc_gc_root_copy_owned_prepare_locked(
                            ptr_add(owners, pos * 8), field, ptr_add(plans, prepared * 128))
                        prepared = prepared + 1
                        if status != 0:
                            result = 0
                i = i + 1
        backend: int = pcc_gc_backend()
        entries = load_ptr(target_set, 40)
        if result == 1 and capacity > old_capacity:
            if _set_call_prepare_growth_locked(target_set, entries, old_capacity,
                    expanded, capacity, pairs, dummy, backend) == 0:
                result = 0
            else:
                # All remaining actions are infallible ownership moves. The
                # old malloc payload is released only after unlocking.
                retired = entries
                store_i64(expanded, capacity * 16, load_i64(entries, old_capacity * 16))
                entries = expanded
                expanded = null()
                store_ptr(target_set, 40, entries)
                store_i64(target_set, 24, capacity)
        if result == 1:
            i = 0
            while i < capacity:
                field = ptr_add(entries, i * 16 + 8)
                _set_call_exchange_locked(target_set, field, ptr_add(owners, i * 8), dummy, backend)
                new_hash: int = 0
                if source >= 0:
                    new_hash = load_i64(replacement, i * 16)
                store_i64(entries, i * 16, new_hash)
                i = i + 1
            atomic_store_i64(target_set, 16, new_size, "release")
            store_i64(target_set, 32, new_size)
            _set_call_bump_version(entries, capacity)
        _set_graph_table_unlock_pair(target_set, source_set)
        free(retired)
        i = 0
        while i < prepared:
            pcc_gc_store_root_plan_finish(ptr_add(plans, i * 128))
            i = i + 1
        if result == 0:
            _set_call_error(7, cstr("cannot retain set replacement contents"))
    error = stack_alloc(8)
    store_ptr(error, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_set_bulk_pending_map"), error)
    py_tls_exc_swap_slot(error)
    _set_call_bulk_retire(owners, groups, capacity)
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    pcc_gc_frame_leave(error)
    free(pairs)
    free(expanded)
    free(plans)
    free(replacement)
    free(groups)
    free(owners)
    return result


def _set_call_apply(slots, tokens, target: int, source: int, mode: int, match: int = 3) -> int:
    # Modes: add, discard, intersection into target (against match), xor,
    # difference into target (against match), full-scan binary intersection,
    # or first intersection only (mode 6: 1=no common key, 2=common key).
    # Exact sets carry cached hashes. Other iterables invoke __hash__ once
    # for each delivered item, and preserve errors/partial mutation.
    is_set: int = 1 if _ptr_is_set(_set_call_load(slots, source)) else 0
    if is_set != 0 and ptr_eq(_set_call_load(slots, target), _set_call_load(slots, source)) != 0:
        if mode == 0:
            return 1
        if mode == 1 or mode == 3:
            if _set_call_new(slots, tokens, 5) == 0:
                return 0
            ok: int = _set_call_replace(slots, target, 5)
            _set_call_drop(slots, tokens, 5)
            return ok
    if is_set == 0:
        store_ptr(slots, 48, py_obj_iter(_set_call_load(slots, source)))
        if ptr_is_null(load_ptr(slots, 48)) != 0:
            _set_call_error(3, cstr("object is not iterable"))
            return 0
        if _set_call_lease(slots, tokens, 6) == 0:
            return 0
    item_plan = stack_alloc(256)
    index: int = 0
    while py_err_occurred() == 0:
        hash_value: int = 0
        matched: int = 0
        if is_set != 0:
            other = _set_call_load(slots, source)
            _set_graph_table_lock(other)
            capacity: int = load_i64(other, 24)
            entries = load_ptr(other, 40)
            selected: int = 0
            token: int = -1
            while index < capacity:
                position: int = index
                index = index + 1
                key = load_ptr(entries, position * 16 + 8)
                if ptr_is_null(key) == 0 and ptr_eq(key, global_load_ptr("py_set_dummy")) == 0:
                    hash_value = load_i64(entries, position * 16)
                    selected = 1
                    token = _set_call_copy_prepare(slots, tokens, 7,
                        ptr_add(entries, position * 16 + 8), item_plan)
                    break
            _set_graph_table_unlock(other)
            if selected == 0:
                break
            if _set_call_copy_finish(item_plan, token) == 0:
                break
        else:
            store_ptr(slots, 56, py_obj_next(_set_call_load(slots, 6)))
            if ptr_is_null(load_ptr(slots, 56)) != 0:
                if py_err_occurred() != 0:
                    if py_exc_matches(py_current_exception(), py_exc_builtin_class(8)) != 0:
                        py_clear_exception()
                else:
                    _set_call_error(7, cstr("set iterator returned NULL without an exception"))
                break
            if _set_call_lease(slots, tokens, 7) == 0:
                break
            hash_value = py_obj_hash(_set_call_load(slots, 7))
            if mode != 2 and mode != 5 and py_err_occurred() != 0:
                # An intersection (modes 2 and 5) keeps the bare hash error,
                # as CPython's set_intersection does.
                py_hash_key_error(_set_call_load(slots, 7), 0)
        if py_err_occurred() == 0:
            if mode == 0:
                _set_call_lookup(slots, tokens, target, hash_value, 2)
            elif mode == 1:
                _set_call_lookup(slots, tokens, target, hash_value, 1)
            elif mode == 6 or mode == 7:
                # Both inputs and the current key are leased. Do not fetch
                # another item or allocate a result container after a hit.
                found: int = _set_call_lookup(slots, tokens, target, hash_value, 0)
                if py_err_occurred() == 0 and ((mode == 6 and found != 0) or (mode == 7 and found == 0)):
                    return 2
            elif mode == 2 or mode == 4 or mode == 5:
                found: int = _set_call_lookup(slots, tokens, match, hash_value, 0)
                selected_match: int = 1 - found if mode == 4 else found
                if selected_match != 0 and py_err_occurred() == 0:
                    _set_call_lookup(slots, tokens, target, hash_value, 2)
                    matched = 1
            else:
                found = _set_call_lookup(slots, tokens, target, hash_value, 1)
                if found == 0 and py_err_occurred() == 0:
                    _set_call_lookup(slots, tokens, target, hash_value, 2)
        if (mode == 6 or mode == 7) and py_err_occurred() != 0:
            return 0  # outer owner saves the error before retiring any item
        _set_call_drop(slots, tokens, 7)
        if mode == 2 and matched != 0 and py_err_occurred() == 0:
            if py_set_len(_set_call_load(slots, target)) == py_set_len(_set_call_load(slots, match)):
                break
    if mode == 6 or mode == 7:
        return 1 if py_err_occurred() == 0 else 0
    _set_call_drop(slots, tokens, 7)
    _set_call_drop(slots, tokens, 6)
    return 1 if py_err_occurred() == 0 else 0


def _set_call_algebra(slots, tokens, method: int) -> int:
    kwargs = _set_call_load(slots, 2)
    if ptr_is_null(kwargs) == 0 and ptr_eq(kwargs, global_load_ptr("py_None")) == 0:
        if py_dict_len(kwargs) != 0:
            _set_call_error(3, cstr("set methods take no keyword arguments"))
            return 0
    args = _set_call_load(slots, 1)
    count: int = load_i64(args, PYTUPLEOBJECT_LEN_OFFSET)
    if method < 0 or method > 7:
        _set_call_error(7, cstr("unknown set algebra method"))
        return 0
    if method >= 6 and count != 1:
        _set_call_error(3, cstr("set symmetric difference takes exactly one argument"))
        return 0
    if not _ptr_is_set(_set_call_load(slots, 0)):
        _set_call_error(3, cstr("set method requires a set receiver"))
        return 0
    if method == 3 or method == 5 or method == 7:
        if _set_call_copy(slots, tokens, 3, slots) == 0:
            return 0
    else:
        if _set_call_new(slots, tokens, 3) == 0:
            return 0
        if _set_call_replace(slots, 3, 0) == 0:
            return 0
    index: int = 0
    while index < count and py_err_occurred() == 0:
        # The argument tuple is leased and immutable, so its element slot is
        # stable while root_copy_lease acquires its own graph transaction.
        args = _set_call_load(slots, 1)
        copied: int = _set_call_copy(slots, tokens, 4,
                                    ptr_add(args, PYTUPLEOBJECT_ITEMS_OFFSET + index * 8))
        if copied == 0:
            return 0
        if method == 0 or method == 3:
            _set_call_apply(slots, tokens, 3, 4, 0)
        elif method == 1 or method == 4:
            if _set_call_new(slots, tokens, 5) == 0:
                return 0
            if (_ptr_is_set(_set_call_load(slots, 4))
                    and py_set_len(_set_call_load(slots, 4)) > py_set_len(_set_call_load(slots, 3))):
                _set_call_apply(slots, tokens, 5, 3, 2, 4)
            else:
                _set_call_apply(slots, tokens, 5, 4, 2)
            if py_err_occurred() == 0:
                _set_call_drop(slots, tokens, 3)
                _set_call_move(slots, tokens, 3, 5)
        elif method == 2 or method == 5:
            _set_call_apply(slots, tokens, 3, 4, 1)
        else:
            # Repeated iterable items are deduplicated BEFORE toggling; an
            # iterator/hash failure here must leave the receiver unchanged.
            if _set_call_new(slots, tokens, 8) == 0:
                return 0
            if _ptr_is_set(_set_call_load(slots, 4)):
                _set_call_replace(slots, 8, 4)
            else:
                _set_call_apply(slots, tokens, 8, 4, 0)
            if py_err_occurred() == 0:
                if ptr_eq(_set_call_load(slots, 3), _set_call_load(slots, 4)) != 0:
                    _set_call_apply(slots, tokens, 3, 4, 3)
                else:
                    _set_call_apply(slots, tokens, 3, 8, 3)
            _set_call_drop(slots, tokens, 8)
        _set_call_drop(slots, tokens, 4)
        index = index + 1
    if py_err_occurred() != 0:
        return 0
    if method == 4:
        if _set_call_replace(slots, 0, 3) == 0:
            return 0
    return 1


@c_abi_export("py_set_call_method_slots")
def py_set_call_method_slots(receiver_slot, method: int, args_slot, kwargs_slot, result_slot) -> int:
    """Bind a set algebra call from authoritative caller slots.

    Caller owns/roots all inputs and an EMPTY output for the entire call.
    The result reference is transferred into that output before cleanup.
    Returns 0 on success, -1 on failure (and leaves output empty on failure).
    """
    slots = stack_alloc(80)
    handles = stack_alloc(80)
    tokens = stack_alloc(80)
    memset(slots, 0, 80)
    memset(handles, 0, 80)
    index: int = 0
    while index < 10:
        store_i64(tokens, index * 8, -1)
        index = index + 1
    index = 0
    ok: int = 1
    while index < 10:
        handle = pcc_gc_scheduler_root_register_handle(ptr_add(slots, index * 8))
        store_ptr(handles, index * 8, handle)
        if ptr_is_null(handle) != 0:
            _set_call_error(19, cstr("cannot register set call roots"))
            ok = 0
            break
        index = index + 1
    # frozenset.union and its kin answer a frozenset, as set_or does.
    frozen: int = _set_is_frozen(load_ptr(receiver_slot, 0))
    if ok != 0:
        ok = _set_call_copy(slots, tokens, 0, receiver_slot)
    if ok != 0:
        ok = _set_call_copy(slots, tokens, 1, args_slot)
    if ok != 0:
        ok = _set_call_copy(slots, tokens, 2, kwargs_slot)
    if ok != 0:
        ok = _set_call_algebra(slots, tokens, method)
    if ok != 0 and py_err_occurred() == 0:
        if method == 0 or method == 1 or method == 2 or method == 6:
            token: int = load_i64(tokens, 24)
            if pcc_gc_root_move(result_slot, ptr_add(slots, 24)) < 0:
                _set_call_error(7, cstr("cannot publish set call result"))
            else:
                store_i64(tokens, 24, -1)
                if pcc_gc_foreign_lease_release(result_slot, token) < 0:
                    _set_call_error(7, cstr("set result address lease cleanup failed"))
                elif frozen != 0:
                    _set_freeze(load_ptr(result_slot, 0))
        else:
            # The immortal None object needs no lease/refcount increment.
            store_ptr(result_slot, 0, global_load_ptr("py_None"))
    index = 9
    while index >= 0:
        _set_call_drop(slots, tokens, index)
        handle = load_ptr(handles, index * 8)
        if ptr_is_null(handle) == 0:
            pcc_gc_scheduler_root_unregister_handle(handle)
        index = index - 1
    if py_err_occurred() != 0:
        pcc_gc_store_root(result_slot, null())
        return -1
    return 0


# Reuse the algebra core's first ten slots. The pending exception has its own
# extra owner so candidate-key cleanup cannot overwrite the saved exception.
_SET_BINARY_LEFT = 0
_SET_BINARY_RIGHT = 4
_SET_BINARY_RESULT = 3
_SET_BINARY_ERROR = 10
_SET_BINARY_SLOT_COUNT = 11
_SET_BINARY_INCOMING_COUNT = 2
_SET_BINARY_SLOT_BYTES = 8

define_global_i32("pcc_set_binary_borrowed_map", -2)
define_global_i32("pcc_set_binary_owned_map", 11)


def _set_hold_binary_operands(slots, tokens, borrowed) -> int:
    left_slot = ptr_add(slots, _SET_BINARY_LEFT * _SET_BINARY_SLOT_BYTES)
    right_slot = ptr_add(slots, _SET_BINARY_RIGHT * _SET_BINARY_SLOT_BYTES)
    token: int = pcc_gc_root_copy_borrowed_lease(left_slot, borrowed)
    store_i64(tokens, _SET_BINARY_LEFT * _SET_BINARY_SLOT_BYTES, token)
    ok: int = 1
    if token < 0:
        _set_call_error(7, cstr("cannot retain left set operand"))
        ok = 0
    if ok != 0:
        token = pcc_gc_root_copy_borrowed_lease(right_slot,
            ptr_add(borrowed, _SET_BINARY_SLOT_BYTES))
        store_i64(tokens, _SET_BINARY_RIGHT * _SET_BINARY_SLOT_BYTES, token)
        if token < 0:
            _set_call_error(7, cstr("cannot retain right set operand"))
            ok = 0
    return ok


def _set_binary_owned(a, b, operation: int):
    borrowed = stack_alloc(_SET_BINARY_INCOMING_COUNT * _SET_BINARY_SLOT_BYTES)
    store_ptr(borrowed, 0, a)
    store_ptr(borrowed, _SET_BINARY_SLOT_BYTES, b)
    pcc_gc_frame_enter(global_addr("pcc_set_binary_borrowed_map"), borrowed)
    slots = stack_alloc(_SET_BINARY_SLOT_COUNT * _SET_BINARY_SLOT_BYTES)
    tokens = stack_alloc(_SET_BINARY_SLOT_COUNT * _SET_BINARY_SLOT_BYTES)
    memset(slots, 0, _SET_BINARY_SLOT_COUNT * _SET_BINARY_SLOT_BYTES)
    index: int = 0
    while index < _SET_BINARY_SLOT_COUNT:
        store_i64(tokens, index * _SET_BINARY_SLOT_BYTES, -1)
        index = index + 1
    pcc_gc_frame_enter(global_addr("pcc_set_binary_owned_map"), slots)
    result_slot = ptr_add(slots, _SET_BINARY_RESULT * _SET_BINARY_SLOT_BYTES)
    error_slot = ptr_add(slots, _SET_BINARY_ERROR * _SET_BINARY_SLOT_BYTES)
    ok: int = _set_hold_binary_operands(slots, tokens, borrowed)
    # IDs match the slot-based algebra binder. Each operation keeps the
    # original operand owners; callback mutation must not swap source aliases.
    if ok != 0 and operation != 0 and operation != 1 and operation != 2 and operation != 6:
        _set_call_error(7, cstr("unknown binary set operation"))
        ok = 0
    if ok != 0:
        ok = _set_call_new(slots, tokens, _SET_BINARY_RESULT)
    if ok != 0 and operation == 0:
        # The dispatcher admits two exact sets. Keep update order and retain
        # both original source owners across every insertion callback.
        if not _ptr_is_set(_set_call_load(slots, _SET_BINARY_LEFT)) or not _ptr_is_set(_set_call_load(slots, _SET_BINARY_RIGHT)):
            _set_call_error(3, cstr("set union requires set operands"))
            ok = 0
        else:
            ok = _set_call_apply(slots, tokens, _SET_BINARY_RESULT,
                                 _SET_BINARY_LEFT, 0)
            if ok != 0:
                ok = _set_call_apply(slots, tokens, _SET_BINARY_RESULT,
                                     _SET_BINARY_RIGHT, 0)
    elif ok != 0 and _ptr_is_set(_set_call_load(slots, _SET_BINARY_LEFT)):
        if _ptr_is_set(_set_call_load(slots, _SET_BINARY_RIGHT)):
            # Preserve left iteration/right lookup and the left key identity.
            # Binary intersection visits the whole left table, even after the
            # result reaches the right set's size. XOR then scans the right
            # against the original left, rather than toggling a copied result.
            mode: int = 5 if operation == 1 else 4
            ok = _set_call_apply(slots, tokens, _SET_BINARY_RESULT,
                                 _SET_BINARY_LEFT, mode, _SET_BINARY_RIGHT)
        elif operation != 1:
            ok = _set_call_replace(slots, _SET_BINARY_RESULT, _SET_BINARY_LEFT)
    if ok != 0 and operation == 6 and _ptr_is_set(_set_call_load(slots, _SET_BINARY_RIGHT)):
        if _ptr_is_set(_set_call_load(slots, _SET_BINARY_LEFT)):
            ok = _set_call_apply(slots, tokens, _SET_BINARY_RESULT,
                                 _SET_BINARY_RIGHT, 4, _SET_BINARY_LEFT)
        else:
            ok = _set_call_replace(slots, _SET_BINARY_RESULT, _SET_BINARY_RIGHT)
    if py_err_occurred() != 0:
        ok = 0
    py_tls_exc_swap_slot(error_slot)
    store_ptr(borrowed, 0, null())
    store_ptr(borrowed, _SET_BINARY_SLOT_BYTES, null())
    index = _SET_BINARY_ERROR - 1
    while index >= 0:
        if index != _SET_BINARY_RESULT:
            _set_constructor_drop(slots, tokens, index)
        index = index - 1
    if ok == 0:
        _set_constructor_drop(slots, tokens, _SET_BINARY_RESULT)
    py_clear_exception()
    py_tls_exc_swap_slot(error_slot)
    token = load_i64(tokens, _SET_BINARY_RESULT * _SET_BINARY_SLOT_BYTES)
    if token >= 0:
        if pcc_gc_foreign_lease_release(result_slot, token) < 0:
            pcc_platform_abort()
            return null()
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(result_slot)


@c_abi_export("py_set_isdisjoint")
def py_set_isdisjoint(a, b) -> int:
    borrowed = stack_alloc(_SET_BINARY_INCOMING_COUNT * _SET_BINARY_SLOT_BYTES)
    store_ptr(borrowed, 0, a)
    store_ptr(borrowed, _SET_BINARY_SLOT_BYTES, b)
    pcc_gc_frame_enter(global_addr("pcc_set_binary_borrowed_map"), borrowed)
    slots = stack_alloc(_SET_BINARY_SLOT_COUNT * _SET_BINARY_SLOT_BYTES)
    tokens = stack_alloc(_SET_BINARY_SLOT_COUNT * _SET_BINARY_SLOT_BYTES)
    memset(slots, 0, _SET_BINARY_SLOT_COUNT * _SET_BINARY_SLOT_BYTES)
    index: int = 0
    while index < _SET_BINARY_SLOT_COUNT:
        store_i64(tokens, index * _SET_BINARY_SLOT_BYTES, -1)
        index = index + 1
    pcc_gc_frame_enter(global_addr("pcc_set_binary_owned_map"), slots)
    error_slot = ptr_add(slots, _SET_BINARY_ERROR * _SET_BINARY_SLOT_BYTES)
    ok: int = _set_hold_binary_operands(slots, tokens, borrowed)
    disjoint: int = 0
    if ok != 0:
        left = _set_call_load(slots, _SET_BINARY_LEFT)
        right = _set_call_load(slots, _SET_BINARY_RIGHT)
        valid: int = 1 if _ptr_is_set(left) else 0
        identical: int = 1 if ptr_eq(left, right) != 0 else 0
        target: int = _SET_BINARY_LEFT
        source: int = _SET_BINARY_RIGHT
        if valid != 0:
            # The published sizes (py_set_len) only choose the side to walk.
            left_size: int = py_set_len(left)
            if identical != 0:
                disjoint = 1 if left_size == 0 else 0
            elif _ptr_is_set(right):
                # With two exact set tables CPython walks the smaller one,
                # using the entry's cached hash and the other table's equality.
                if py_set_len(right) > left_size:
                    target = _SET_BINARY_RIGHT
                    source = _SET_BINARY_LEFT
        if valid == 0:
            _set_call_error(3, cstr("isdisjoint requires a set receiver"))
        elif identical == 0:
            outcome: int = _set_call_apply(slots, tokens, target, source, 6)
            disjoint = 1 if outcome == 1 else 0
    # Preserve __iter__/__next__/hash/equality exceptions and discard only
    # errors raised while releasing the iterator/key leases.
    py_tls_exc_swap_slot(error_slot)
    index = _SET_BINARY_ERROR - 1
    while index >= 0:
        _set_constructor_drop(slots, tokens, index)
        index = index - 1
    py_clear_exception()
    py_tls_exc_swap_slot(error_slot)
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return disjoint


def _set_scalar_rooted(a, b, mode: int, hash_value: int, hash_known: int) -> int:
    # Raw C ABI inputs are borrowed. Register incoming slots before retaining
    # either operand: even a hash callback can collect or re-enter the receiver.
    # Modes 0..2 are contains/remove/add, 3..6 are the public legacy mutating
    # algebra ABI and mode 7 is clear (no source). One lookup authority also
    # owns all variadic/captured mutator paths.
    # A contains, a remove or an add of a tagged int or an exact str is one
    # transaction on the table: neither its hash nor its equality runs a
    # callback, so no operand needs a root slot (_set_scalar_gc0_locked).
    if mode <= 2 and ptr_is_null(b) == 0 and _ptr_is_set(a):
        kind: int = _set_scalar_key_kind(b)
        if kind != 0:
            if hash_known == 0:
                hash_value = _set_scalar_hash(b, kind)
                hash_known = 1
            decided: int = _set_scalar_gc0_locked(a, b, kind, hash_value, mode)
            if decided >= 0:
                return decided
    borrowed = stack_alloc(_SET_BINARY_INCOMING_COUNT * _SET_BINARY_SLOT_BYTES)
    store_ptr(borrowed, 0, a)
    store_ptr(borrowed, _SET_BINARY_SLOT_BYTES, b)
    pcc_gc_frame_enter(global_addr("pcc_set_binary_borrowed_map"), borrowed)
    slots = stack_alloc(_SET_BINARY_SLOT_COUNT * _SET_BINARY_SLOT_BYTES)
    tokens = stack_alloc(_SET_BINARY_SLOT_COUNT * _SET_BINARY_SLOT_BYTES)
    memset(slots, 0, _SET_BINARY_SLOT_COUNT * _SET_BINARY_SLOT_BYTES)
    i: int = 0
    while i < _SET_BINARY_SLOT_COUNT:
        store_i64(tokens, i * _SET_BINARY_SLOT_BYTES, -1)
        i = i + 1
    pcc_gc_frame_enter(global_addr("pcc_set_binary_owned_map"), slots)
    ok: int = _set_hold_binary_operands(slots, tokens, borrowed)
    result: int = 0
    if ok != 0 and _ptr_is_set(_set_call_load(slots, 0)):
        if mode == 7:
            _set_call_replace(slots, 0, -1)
        elif mode <= 2:
            ok = _set_call_move(slots, tokens, 7, 4)
            if ok != 0:
                if hash_known == 0:
                    hash_value = py_obj_hash(_set_call_load(slots, 7))
                    if py_err_occurred() != 0:
                        py_hash_key_error(_set_call_load(slots, 7), 0)
                if py_err_occurred() == 0:
                    result = _set_call_lookup(slots, tokens, 0, hash_value, mode)
        elif mode == 3:
            # py_set_update's C ABI consumes an exact set's original keys in
            # table order.  A destination equality callback can add to or
            # replace the *source*; never import such later keys.  A traced,
            # coherent snapshot also prevents retaining a raw table across it.
            if _ptr_is_set(_set_call_load(slots, 4)):
                store_ptr(slots, 5 * _SET_BINARY_SLOT_BYTES,
                          _set_snapshot_owned(_set_call_load(slots, 4)))
                if ptr_is_null(_set_call_load(slots, 5)) != 0:
                    _set_call_error(19, cstr("cannot snapshot set update source"))
                elif _set_call_lease(slots, tokens, 5) != 0:
                    _set_call_apply(slots, tokens, 0, 5, 0)
            else:
                _set_call_apply(slots, tokens, 0, 4, 0)
        elif mode == 4:
            if _set_call_new(slots, tokens, 5) != 0:
                if (_ptr_is_set(_set_call_load(slots, 4))
                        and py_set_len(_set_call_load(slots, 4)) > py_set_len(_set_call_load(slots, 0))):
                    ok = _set_call_apply(slots, tokens, 5, 0, 2, 4)
                else:
                    ok = _set_call_apply(slots, tokens, 5, 4, 2, 0)
                if ok != 0:
                    _set_call_replace(slots, 0, 5)
        elif mode == 5:
            _set_call_apply(slots, tokens, 0, 4, 1)
        elif mode == 6:
            if _set_call_new(slots, tokens, 8) != 0:
                if _ptr_is_set(_set_call_load(slots, 4)):
                    ok = _set_call_replace(slots, 8, 4)
                else:
                    ok = _set_call_apply(slots, tokens, 8, 4, 0)
                if ok != 0:
                    if ptr_eq(_set_call_load(slots, 0), _set_call_load(slots, 4)) != 0:
                        _set_call_replace(slots, 0, -1)
                    else:
                        _set_call_apply(slots, tokens, 0, 8, 3)
        elif (mode == 8 or mode == 9) and _ptr_is_set(_set_call_load(slots, 4)):
            left_size: int = py_set_len(_set_call_load(slots, 0))
            right_size: int = py_set_len(_set_call_load(slots, 4))
            if left_size <= right_size and (mode != 9 or left_size == right_size):
                result = 1 if _set_call_apply(slots, tokens, 4, 0, 7) == 1 else 0
    error_slot = ptr_add(slots, _SET_BINARY_ERROR * _SET_BINARY_SLOT_BYTES)
    py_tls_exc_swap_slot(error_slot)
    memset(borrowed, 0, _SET_BINARY_INCOMING_COUNT * _SET_BINARY_SLOT_BYTES)
    i = _SET_BINARY_ERROR - 1
    while i >= 0:
        _set_constructor_drop(slots, tokens, i)
        i = i - 1
    py_clear_exception()
    py_tls_exc_swap_slot(error_slot)
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return result


def _set_pop_owned(s):
    borrowed = stack_alloc(_SET_CONSTRUCTOR_SLOT_BYTES)
    store_ptr(borrowed, 0, s)
    pcc_gc_frame_enter(global_addr("pcc_set_constructor_borrowed_map"), borrowed)
    slots = stack_alloc(_SET_CONSTRUCTOR_SLOT_COUNT * _SET_CONSTRUCTOR_SLOT_BYTES)
    tokens = stack_alloc(_SET_CONSTRUCTOR_SLOT_COUNT * _SET_CONSTRUCTOR_SLOT_BYTES)
    memset(slots, 0, _SET_CONSTRUCTOR_SLOT_COUNT * _SET_CONSTRUCTOR_SLOT_BYTES)
    i: int = 0
    while i < _SET_CONSTRUCTOR_SLOT_COUNT:
        store_i64(tokens, i * _SET_CONSTRUCTOR_SLOT_BYTES, -1)
        i = i + 1
    pcc_gc_frame_enter(global_addr("pcc_set_constructor_owned_map"), slots)
    output = ptr_add(slots, _SET_CONSTRUCTOR_RESULT * _SET_CONSTRUCTOR_SLOT_BYTES)
    error = ptr_add(slots, _SET_CONSTRUCTOR_ERROR * _SET_CONSTRUCTOR_SLOT_BYTES)
    token: int = pcc_gc_root_copy_borrowed_lease(slots, borrowed)
    store_i64(tokens, 0, token)
    if token < 0:
        _set_call_error(7, cstr("cannot retain set pop receiver"))
    elif _ptr_is_set(_set_call_load(slots, _SET_CONSTRUCTOR_SOURCE)):
        leaseplan = stack_alloc(256)
        storeplan = stack_alloc(128)
        selected: int = 0
        token = -1
        committed: int = 0
        s = _set_call_load(slots, _SET_CONSTRUCTOR_SOURCE)
        _set_graph_table_lock(s)
        dummy = global_load_ptr("py_set_dummy")
        entries = load_ptr(s, 40)
        capacity: int = load_i64(s, 24)
        # Start after the slot of the last pop: a search from the first slot
        # would step over everything popped before.
        i = load_i64(entries, capacity * 16 + 8) if capacity > 0 else 0
        probes: int = 0
        while probes < capacity:
            if i >= capacity:
                i = 0
            field = ptr_add(entries, i * 16 + 8)
            key = load_ptr(field, 0)
            if ptr_is_null(key) == 0 and ptr_eq(key, dummy) == 0:
                selected = 1
                # The NEW return has its own registered, counted address lease
                # before the table relinquishes its owner; do not rehash or
                # compare the selected key, or use a borrowed raw return.
                token = pcc_gc_root_copy_lease_prepare_locked(output, field, 0, leaseplan)
                store_i64(tokens, _SET_CONSTRUCTOR_RESULT * _SET_CONSTRUCTOR_SLOT_BYTES, token)
                if token >= 0:
                    pcc_gc_store_ptr_plan_init(storeplan, s, pcc_gc_backend())
                    committed = pcc_gc_store_ptr_plan_commit_sentinel_aware_locked(
                        storeplan, s, field, dummy, dummy)
                    if committed != 0:
                        atomic_store_i64(s, 16, load_i64(s, 16) - 1, "release")
                        _set_call_bump_version(entries, capacity)
                        store_i64(entries, capacity * 16 + 8, i + 1)
                break
            i = i + 1
            probes = probes + 1
        _set_graph_table_unlock(s)
        if selected == 0:
            _set_call_error(4, cstr("pop from an empty set"))
        else:
            pcc_gc_root_copy_lease_finish(leaseplan)
            if token >= 0:
                pcc_gc_store_ptr_plan_finish(storeplan)
            if committed == 0:
                _set_call_error(15 if token == -2 else 7, cstr("cannot retain set pop result"))
    ok: int = 0 if py_err_occurred() != 0 else 1
    py_tls_exc_swap_slot(error)
    store_ptr(borrowed, 0, null())
    _set_constructor_drop(slots, tokens, _SET_CONSTRUCTOR_SOURCE)
    if ok == 0:
        _set_constructor_drop(slots, tokens, _SET_CONSTRUCTOR_RESULT)
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    token = load_i64(tokens, _SET_CONSTRUCTOR_RESULT * _SET_CONSTRUCTOR_SLOT_BYTES)
    if token >= 0:
        if pcc_gc_foreign_lease_release(output, token) < 0:
            pcc_platform_abort()
            return null()
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(output)




def _set_snapshot_into(slots, tokens) -> int:
    # Slot 0 is the leased set, slot 3 the private leased output list. Copy
    # keys in actual iteration order in *one* table transaction. Heap scratch
    # is fully registered, even when frame roots on conservative stacks can
    # be elided. List operations run afterwards, without the table lock.
    while True:
        capacity: int = py_set_len(_set_call_load(slots, 0))
        if capacity == 0:
            return 1
        if capacity < 0 or capacity > 72057594037927935:
            _set_call_error(19, cstr("set snapshot is too large"))
            return 0
        owners = malloc(capacity * 8)
        plans = malloc(capacity * 128)
        group_bytes: int = ((capacity + 65535) // 65536) * 16
        groups = malloc(group_bytes)
        if ptr_is_null(owners) != 0 or ptr_is_null(plans) != 0 or ptr_is_null(groups) != 0:
            free(groups)
            free(plans)
            free(owners)
            _set_call_error(19, cstr("cannot allocate set snapshot"))
            return 0
        memset(owners, 0, capacity * 8)
        memset(groups, 0, group_bytes)
        prepared: int = 0
        ok: int = _set_call_bulk_register(owners, groups, capacity)
        if ok == 0:
            _set_call_error(19, cstr("cannot register set snapshot"))
        else:
            s = _set_call_load(slots, 0)
            _set_graph_table_lock(s)
            if load_i64(s, 16) > capacity:
                ok = -1
            else:
                entries = load_ptr(s, 40)
                bound: int = load_i64(s, 24)
                dummy = global_load_ptr("py_set_dummy")
                i: int = 0
                while i < bound:
                    field = ptr_add(entries, i * 16 + 8)
                    key = load_ptr(field, 0)
                    if ptr_is_null(key) == 0 and ptr_eq(key, dummy) == 0:
                        status: int = pcc_gc_root_copy_owned_prepare_locked(
                            ptr_add(owners, prepared * 8), field, ptr_add(plans, prepared * 128))
                        prepared = prepared + 1
                        if status != 0:
                            ok = 0
                            break
                    i = i + 1
            _set_graph_table_unlock(s)
            i = 0
            while i < prepared:
                pcc_gc_store_root_plan_finish(ptr_add(plans, i * 128))
                i = i + 1
            if ok == 0:
                _set_call_error(7, cstr("cannot retain set snapshot key"))
            i = 0
            while i < prepared and ok == 1 and py_err_occurred() == 0:
                owner = ptr_add(owners, i * 8)
                token: int = pcc_gc_foreign_lease_acquire(owner)
                if token < 0:
                    _set_call_error(15 if token == -2 else 7, cstr("cannot lease set snapshot key"))
                    ok = 0
                else:
                    py_list_append(_set_call_load(slots, 3), load_ptr(owner, 0))
                    if pcc_gc_foreign_lease_release(owner, token) != 0:
                        pcc_platform_abort()
                i = i + 1
        error = ptr_add(slots, _SET_BINARY_ERROR * _SET_BINARY_SLOT_BYTES)
        py_tls_exc_swap_slot(error)
        _set_call_bulk_retire(owners, groups, capacity)
        py_clear_exception()
        py_tls_exc_swap_slot(error)
        free(groups)
        free(plans)
        free(owners)
        if ok >= 0:
            return 1 if ok != 0 and py_err_occurred() == 0 else 0


def _set_snapshot_owned(s):
    borrowed = stack_alloc(_SET_BINARY_INCOMING_COUNT * _SET_BINARY_SLOT_BYTES)
    store_ptr(borrowed, 0, s)
    store_ptr(borrowed, _SET_BINARY_SLOT_BYTES, null())
    pcc_gc_frame_enter(global_addr("pcc_set_binary_borrowed_map"), borrowed)
    slots = stack_alloc(_SET_BINARY_SLOT_COUNT * _SET_BINARY_SLOT_BYTES)
    tokens = stack_alloc(_SET_BINARY_SLOT_COUNT * _SET_BINARY_SLOT_BYTES)
    memset(slots, 0, _SET_BINARY_SLOT_COUNT * _SET_BINARY_SLOT_BYTES)
    i: int = 0
    while i < _SET_BINARY_SLOT_COUNT:
        store_i64(tokens, i * _SET_BINARY_SLOT_BYTES, -1)
        i = i + 1
    pcc_gc_frame_enter(global_addr("pcc_set_binary_owned_map"), slots)
    ok: int = _set_hold_binary_operands(slots, tokens, borrowed)
    output = ptr_add(slots, _SET_BINARY_RESULT * _SET_BINARY_SLOT_BYTES)
    error = ptr_add(slots, _SET_BINARY_ERROR * _SET_BINARY_SLOT_BYTES)
    if ok != 0 and _ptr_is_set(_set_call_load(slots, 0)):
        hint: int = py_set_len(_set_call_load(slots, 0))
        store_ptr(output, 0, py_list_new(hint))
        if ptr_is_null(load_ptr(output, 0)) != 0:
            _set_call_error(19, cstr("cannot allocate set snapshot list"))
            ok = 0
        else:
            ok = _set_call_lease(slots, tokens, _SET_BINARY_RESULT)
        if ok != 0:
            ok = _set_snapshot_into(slots, tokens)
    py_tls_exc_swap_slot(error)
    memset(borrowed, 0, _SET_BINARY_INCOMING_COUNT * _SET_BINARY_SLOT_BYTES)
    i = _SET_BINARY_ERROR - 1
    while i >= 0:
        if i != _SET_BINARY_RESULT:
            _set_constructor_drop(slots, tokens, i)
        i = i - 1
    if ok == 0:
        _set_constructor_drop(slots, tokens, _SET_BINARY_RESULT)
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    token: int = load_i64(tokens, _SET_BINARY_RESULT * _SET_BINARY_SLOT_BYTES)
    if token >= 0 and pcc_gc_foreign_lease_release(output, token) < 0:
        pcc_platform_abort()
        return null()
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(output)
