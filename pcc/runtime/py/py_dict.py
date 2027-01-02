"""pcc-Python runtime ported from the removed C file py_dict.c.

Compact-dict: indices[] is the open-addressing probe table holding
i64 slots that are either PY_DICT_EMPTY (-1), PY_DICT_TOMBSTONE (-2),
or an index into entries[]. entries[] is insertion-ordered for
deterministic iteration.

The concrete PyDictObject and DictEntry layouts are consumed exclusively via
the generated C-header-derived ``py_abi_constants`` module below.  Numeric
layout copies do not belong in this docstring because the generator cannot
update prose.

PY_DICT_EMPTY    = -1
PY_DICT_TOMBSTONE= -2
INITIAL_CAPACITY = 8 (must be power of 2). Public object layout and type tags
come from the generated C-header-derived py_abi_constants module.
"""

__pcc_runtime_port__ = True

from pcc import i64
from pcc.extern import (
    extern,
    c_abi_export,
    c_ptr,
    c_int32,
    c_int64,
    c_void,
)
from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    DICTENTRY_HASH_OFFSET,
    DICTENTRY_KEY_OFFSET,
    DICTENTRY_SIZE,
    DICTENTRY_VALUE_OFFSET,
    PYDICTOBJECT_CAPACITY_OFFSET,
    PYDICTOBJECT_ENTRIES_OFFSET,
    PYDICTOBJECT_ENTRIES_USED_OFFSET,
    PYDICTOBJECT_INDICES_OFFSET,
    PYDICTOBJECT_ITEM_COUNT_OFFSET,
    PYDICTOBJECT_SIZE,
    PYBYTESOBJECT_BYTE_LEN_OFFSET,
    PYBYTESOBJECT_DATA_OFFSET,
    PYFLOATOBJECT_VALUE_OFFSET,
    PYSTROBJECT_BYTE_LEN_OFFSET,
    PYSTROBJECT_DATA_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PYLISTOBJECT_ITEMS_OFFSET,
    PYLISTOBJECT_LENGTH_OFFSET,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    PYTUPLEOBJECT_LEN_OFFSET,
    PY_TYPE_BOOL,
    PY_TYPE_BYTES,
    PY_TYPE_DICT,
    PY_TYPE_FLOAT,
    PY_TYPE_GEN,
    PY_TYPE_INT,
    PY_TYPE_ITER,
    PY_TYPE_SET,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
    PY_TYPE_LIST,
    PY_TYPE_INSTANCE,
    PY_TYPE_USER_CLASS_START,
)
from pcc.unsafe import (
    cstr,
    define_global_i32,
    define_global_i64_array,
    free,
    global_addr,
    global_load_ptr,
    int_to_ptr,
    atomic_cas_i64,
    atomic_load_i32,
    atomic_load_i64,
    atomic_rmw_i32,
    is_tagged_int,
    load_f64,
    load_i8,
    load_i32,
    ptr_add,
    load_i64,
    load_ptr,
    malloc,
    memset,
    null,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_i8,
    store_i32,
    store_i64,
    store_ptr,
    unsigned_div_i64,
    untag_int,
)

# Fixed internal C ABI notification. Its implementation only updates native
# class metadata and the cache epoch while the dictionary commit lock is held.
py_class_namespace_validate_locked = extern(
    "py_class_namespace_validate_locked", (c_ptr, c_ptr), c_int64,
)
py_class_namespace_commit_locked = extern(
    "py_class_namespace_commit_locked", (c_ptr, c_ptr), c_void,
)

py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
pcc_gc_backend = extern("pcc_gc_backend", (), c_int64)
pcc_gc_immortalize = extern("pcc_gc_immortalize", (c_ptr,), c_void)
pcc_gc_try_init_ptr_locked = extern("pcc_gc_try_init_ptr_locked", (c_ptr, c_ptr), c_int64)
pcc_gc_retain_alone = extern("pcc_gc_retain_alone", (c_ptr,), c_int64)
pcc_gc_counts_alone = extern("pcc_gc_counts_alone", (), c_int64)
pcc_py_gc_minor_graph_lock = extern(
    "pcc_py_gc_minor_graph_lock", (), c_void
)
pcc_py_gc_minor_graph_unlock = extern(
    "pcc_py_gc_minor_graph_unlock", (), c_void
)
pcc_container_lock = extern("pcc_container_lock", (c_ptr,), c_void)
pcc_container_unlock = extern("pcc_container_unlock", (c_ptr,), c_void)
pcc_gc_store_ptr_plan_init = extern(
    "pcc_gc_store_ptr_plan_init", (c_ptr, c_ptr, c_int64), c_void
)
pcc_gc_store_ptr_plan_commit_locked = extern(
    "pcc_gc_store_ptr_plan_commit_locked",
    (c_ptr, c_ptr, c_ptr, c_ptr),
    c_int64,
)
pcc_gc_store_ptr_plan_finish = extern(
    "pcc_gc_store_ptr_plan_finish", (c_ptr,), c_void
)
py_obj_hash = extern("py_obj_hash", (c_ptr,), c_int64)
py_obj_plain_hash = extern("py_obj_plain_hash", (c_ptr, c_ptr), c_int64)
py_obj_eq = extern("py_obj_eq", (c_ptr, c_ptr), c_int32)
py_str_eq = extern("py_str_eq", (c_ptr, c_ptr), c_int32)
py_str_hash = extern("py_str_hash", (c_ptr,), c_int64)
_memcmp = extern("memcmp", (c_ptr, c_ptr, c_int64), c_int32)
_memcpy = extern("memcpy", (c_ptr, c_ptr, c_int64), c_ptr)
pcc_set_keep_source = extern("pcc_set_keep_source", (c_ptr, c_ptr), c_ptr)
py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)

py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int32)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_list_extend = extern("py_list_extend", (c_ptr, c_ptr), c_void)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_tuple_from_owned_roots = extern("py_tuple_from_owned_roots", (c_ptr, c_int64, c_ptr), c_int64)
py_exc_new_with_value = extern("py_exc_new_with_value", (c_int64, c_ptr), c_ptr)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs the exception it stores in TLS, so a caller that created
# it still owns a reference.  py_raise_owned raises and releases that
# caller reference in one step, matching the C runtime.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
pcc_list_lock = extern("pcc_list_lock", (c_ptr,), c_void)
pcc_list_unlock = extern("pcc_list_unlock", (c_ptr,), c_void)
py_obj_iter_next = extern("py_obj_iter_next", (c_ptr,), c_ptr)
py_iter_adapter_kind = extern("py_iter_adapter_kind", (c_ptr,), c_int64)
pcc_gc_share_run = extern("pcc_gc_share_run", (c_ptr, c_int64, c_int64, c_ptr), c_void)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_raise_conversion_result_error = extern(
    "py_raise_conversion_result_error", (c_ptr, c_ptr, c_ptr), c_ptr
)
py_obj_getitem = extern("py_obj_getitem", (c_ptr, c_ptr), c_ptr)
# What a receiver that is not an exact dict gets.
py_obj_subscript = extern("py_obj_subscript", (c_ptr, c_ptr), c_ptr)
py_obj_assign_subscript = extern("py_obj_assign_subscript", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_contains = extern("py_obj_contains", (c_ptr, c_ptr), c_int64)
py_typed_method_call = extern(
    "py_typed_method_call", (c_ptr, c_ptr, c_int64, c_ptr, c_ptr), c_ptr
)
py_typed_method_run = extern(
    "py_typed_method_run", (c_ptr, c_ptr, c_int64, c_ptr, c_ptr), c_void
)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_hash_key_error = extern("py_hash_key_error", (c_ptr, c_int64), c_void)
py_runtime_error_if_unset = extern(
    "py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr
)


pcc_gc_pointer_is_managed = extern(
    "pcc_gc_pointer_is_managed", (c_ptr,), c_int64
)


def _ptr_can_have_header(o) -> bool:
    """Whether the Python value ``o`` has a readable header.

    Every caller passes a value it holds (a dict operand or one read from a
    rooted slot), so ``o`` is NULL, a tagged integer or an object: once the
    debug cache is known off, that is the answer, as pcc_gc_store_root
    reads headers. PCC_DEBUG_RUNTIME validates a value before reading its
    header, so it keeps the provenance probe (45 instructions a call).
    """
    if load_i32(global_addr("pcc_debug_runtime_enabled_cache"), 0) == 0:
        return ptr_is_null(o) == 0 and is_tagged_int(o) == 0
    return pcc_gc_pointer_is_managed(o) != 0


def _ptr_is_dict(o) -> bool:
    if not _ptr_can_have_header(o):
        return False
    return load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_DICT


def _is_typed_receiver(o) -> int:
    """Whether ``o`` is an instance: a value a program types ``dict`` may be
    one of a subclass, and py_typed_containers.py serves it."""
    if not _ptr_can_have_header(o):
        return 0
    tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    return 1 if tag == PY_TYPE_INSTANCE or tag >= PY_TYPE_USER_CLASS_START else 0


# Every dict that has had no entry shares these tables and never changes them:
# one index slot, empty, then the generation 0, then one entry, a removed one.
# So a lookup finds nothing, as in any dict, and an insert finds no room, as in
# any full one. It gets tables of the dict's own from _dict_first_tables, the
# only way from these to others, and there is none back.
# pcc/proof/dict_tables.py.
define_global_i64_array("pcc_dict_no_tables", -1, 0, 0, 0, 0)
# Their capacity. What gives back or counts tables asks for it.
_DICT_NO_TABLES = 1
# The capacity of the first tables that an insert gives a dict.
_FIRST_CAPACITY = 8


def _tables_entries(indices, capacity: int):
    """The entries of the tables that start at ``indices``."""
    return ptr_add(indices, capacity * 8 + 8)


def _tables_room(capacity: int):
    """Memory for tables of ``capacity``, which one free of their indices
    gives back: the index slots, the generation and the entries. NULL when
    there is none."""
    return malloc(capacity * (8 + DICTENTRY_SIZE) + 8)


def _alloc_tables(capacity: int, generation: int):
    """Tables of ``capacity`` with empty index slots. Nothing reads an entry
    past the used ones, so those stay as they are. NULL without memory.

    Whatever replaces a dict's tables or starts them again (_rehash,
    py_dict_clear) adds one to the generation. An operation that has released
    the lock can so tell the tables it read from later ones, also when the
    allocator put those at the same address.
    """
    indices = _tables_room(capacity)
    if ptr_is_null(indices) != 0:
        return indices
    i: int = 0
    while i < capacity:
        store_i64(indices, i * 8, -1)
        i = i + 1
    store_i64(indices, capacity * 8, generation)
    return indices


def _dict_same_tables_locked(d, indices, capacity: int, generation: int) -> int:
    """1 while ``d`` has the tables an earlier transaction read."""
    if ptr_eq(load_ptr(d, PYDICTOBJECT_INDICES_OFFSET), indices) == 0:
        return 0
    if load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET) != capacity:
        return 0
    if load_i64(indices, capacity * 8) != generation:
        return 0
    return 1


def _dict_first_tables(d, capacity: int) -> int:
    """Give ``d`` tables of its own with at least ``capacity`` places when it
    has those that all empty dicts share: 0, or -1 without memory. They are
    allocated outside the locks, so another carrier can be first."""
    if capacity < _FIRST_CAPACITY:
        capacity = _FIRST_CAPACITY
    indices = _alloc_tables(capacity, 1)
    if ptr_is_null(indices) != 0:
        return -1
    given: int = 0
    alone: int = pcc_gc_counts_alone()
    if alone == 0:
        _dict_graph_table_lock(d)
    if load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET) == _DICT_NO_TABLES:
        store_ptr(d, PYDICTOBJECT_INDICES_OFFSET, indices)
        store_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET, _tables_entries(indices, capacity))
        store_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET, 0)
        store_i64(d, PYDICTOBJECT_CAPACITY_OFFSET, capacity)
        given = 1
    if alone == 0:
        _dict_graph_table_unlock(d)
    if given == 0:
        free(indices)
    return 0


def _perturb_shift5(perturb: int) -> int:
    # Mirror ``(uint64_t)perturb >> 5`` while the pcc-Python runtime exposes
    # only signed i64 arithmetic.  Arithmetic shift differs from logical
    # shift by exactly 2**59 when the input's high bit is set.
    shifted: int = perturb >> 5
    if perturb < 0:
        shifted = shifted + 576460752303423488
    return shifted


def _entry_key(d, entries, entry_off: int):
    slot = ptr_add(entries, entry_off + DICTENTRY_KEY_OFFSET)
    return load_ptr(slot, 0)


def _entry_value(d, entries, entry_off: int):
    slot = ptr_add(entries, entry_off + DICTENTRY_VALUE_OFFSET)
    return load_ptr(slot, 0)


# The kind of a key that is neither, once its hash is known: only the hash of
# such a key, and an equality that _dict_plain_key_eq_locked cannot tell, can
# run code of the program.
_KEY_HASHED = 4
# How many entries _dict_put_words stores in one transaction.
_PUT_ENTRIES = 256


def _dict_fast0_key_kind(key) -> int:
    # 1 = tagged small int, 2 = str, 0 = everything else, whose hash
    # py_obj_hash computes before the transaction (_KEY_HASHED).
    if is_tagged_int(key) != 0:
        return 1
    if load_i32(key, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        return 2
    return 0


def _dict_fast0_hash(key, kind: int) -> int:
    # Neither hash can raise or run user code.
    if kind == 1:
        # A small int is its own hash, but for the last few powers of two.
        value: int = untag_int(key)
        return value if value >= 0 and value < 2305843009213693951 else py_obj_hash(key)
    return py_str_hash(key)


def _dict_probe_fast0(d, key, kind: int, hash_val: int, insert_slot, raw_length: int) -> int:
    """Refcount-backend (GC0) probe for a str or tagged-int key, or for any
    other whose hash the caller has (_KEY_HASHED).

    Nothing here allocates, runs user code or collects, so no root, lock,
    reload or plan is needed: the rooted operation below spent ~10x the
    lookup itself on that protocol for a ``d[str_key]`` hit.  Returns the
    entry index of the match; -1 when the key is absent (``insert_slot``
    then holds the index slot an insert would take, or -1 when the probe
    budget ran out); -3 when an equal-hash entry of another type needs
    ``py_obj_eq`` (``True``/``1.0`` against ``1``, a user ``__eq__`` against a
    str), which only the rooted path may run.

    Most lookups end at the first place of the probe order, and most others
    at the second. These two are looked at here, so that a usual lookup needs
    neither the loop's state nor its registers; _dict_probe_rounds starts at
    the first place again. pcc/proof/dict_first.py.
    """
    capacity: int = load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET)
    if capacity > 0:
        indices = load_ptr(d, PYDICTOBJECT_INDICES_OFFSET)
        entries = load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET)
        if ptr_is_null(indices) == 0 and ptr_is_null(entries) == 0:
            entries_used: int = load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)
            mask: int = capacity - 1
            j: int = hash_val & mask
            ix: int = load_i64(indices, j * 8)
            if ix >= 0 and ix < entries_used and load_i64(entries, ix * DICTENTRY_SIZE + DICTENTRY_HASH_OFFSET) != hash_val:
                j = (j * 5 + _perturb_shift5(hash_val) + 1) & mask
                ix = load_i64(indices, j * 8)
            if ix == -1:
                store_i64(insert_slot, 0, j)
                return -1
            if ix >= 0 and ix < entries_used:
                entry = ptr_add(entries, ix * DICTENTRY_SIZE)
                if load_i64(entry, DICTENTRY_HASH_OFFSET) == hash_val:
                    if _dict_key_is_there(load_ptr(entry, DICTENTRY_KEY_OFFSET), key, kind, raw_length) != 0:
                        store_i64(insert_slot, 0, -1)
                        return ix
    return _dict_probe_rounds(d, key, kind, hash_val, insert_slot, raw_length)


def _dict_key_is_there(entry_key, key, kind: int, raw_length: int) -> int:
    """Whether an entry with the hash of ``key`` has that key, as one round of
    _dict_probe_rounds finds. 0 also where only that round can tell."""
    if kind != 3:
        if ptr_eq(entry_key, key) != 0:
            return 1 if ptr_is_null(entry_key) == 0 else 0
        if kind != 2:
            return 0
    if ptr_is_null(entry_key) != 0 or is_tagged_int(entry_key) != 0:
        return 0
    if load_i32(entry_key, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
        return 0
    text = key
    length: int = raw_length
    if kind != 3:
        text = ptr_add(key, PYSTROBJECT_DATA_OFFSET)
        length = load_i64(key, PYSTROBJECT_BYTE_LEN_OFFSET)
    if load_i64(entry_key, PYSTROBJECT_BYTE_LEN_OFFSET) != length:
        return 0
    return 1 if length == 0 or _memcmp(ptr_add(entry_key, PYSTROBJECT_DATA_OFFSET), text, length) == 0 else 0


def _dict_probe_rounds(d, key, kind: int, hash_val: int, insert_slot, raw_length: int) -> int:
    """_dict_probe_fast0 over all places of the probe order."""
    capacity: int = load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET)
    indices = load_ptr(d, PYDICTOBJECT_INDICES_OFFSET)
    entries = load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET)
    entries_used: int = load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)
    store_i64(insert_slot, 0, -1)
    if capacity <= 0 or ptr_is_null(indices) != 0 or ptr_is_null(entries) != 0:
        return -1
    mask: int = capacity - 1
    perturb: int = hash_val
    j: int = hash_val & mask
    probes: int = 0
    first_tombstone: int = -1
    while probes < capacity + 16:
        ix: int = load_i64(indices, j * 8)
        if ix == -1:
            if first_tombstone >= 0:
                store_i64(insert_slot, 0, first_tombstone)
            else:
                store_i64(insert_slot, 0, j)
            return -1
        if ix == -2:
            if first_tombstone < 0:
                first_tombstone = j
        elif ix >= 0 and ix < entries_used:
            entry_off: int = ix * DICTENTRY_SIZE
            entry_key = load_ptr(entries, entry_off + DICTENTRY_KEY_OFFSET)
            if (
                ptr_is_null(entry_key) == 0
                and load_i64(entries, entry_off + DICTENTRY_HASH_OFFSET) == hash_val
            ):
                if kind != 3 and ptr_eq(entry_key, key) != 0:
                    return ix
                entry_tagged: int = is_tagged_int(entry_key)
                if kind == _KEY_HASHED:
                    alike: int = _dict_plain_key_eq_locked(entry_key, key, 0)
                    if alike > 0:
                        return ix
                    if alike < 0:
                        return -3
                elif kind == 1:
                    if entry_tagged == 0:
                        return -3
                    # Two distinct tagged ints sharing a hash (-1/-2) differ.
                elif entry_tagged == 0:
                    if load_i32(entry_key, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
                        if kind == 3:
                            if load_i64(entry_key, PYSTROBJECT_BYTE_LEN_OFFSET) == raw_length:
                                if raw_length == 0 or _memcmp(ptr_add(entry_key, PYSTROBJECT_DATA_OFFSET), key, raw_length) == 0:
                                    return ix
                        elif py_str_eq(entry_key, key) != 0:
                            return ix
                    else:
                        return -3
                # A tagged entry never equals a str key.
        perturb = _perturb_shift5(perturb)
        j = (j * 5 + perturb + 1) & mask
        probes = probes + 1
    return -1


def _dict_insert_fast0(d, key, value, slot: int, hash_val: int) -> int:
    # GC0 insert into a probed-free index slot; mirrors
    # _dict_insert_rooted_slot without the plans and the lock (the barrier
    # is the balanced pcc_gc_store_ptr).  Returns 0 when the entry table has
    # no room, which the rooted path then handles.
    capacity: int = load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET)
    ei: int = load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)
    if ei < 0 or ei >= capacity:
        return 0
    indices = load_ptr(d, PYDICTOBJECT_INDICES_OFFSET)
    entries = load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET)
    entry_off: int = ei * DICTENTRY_SIZE
    store_i64(entries, entry_off + DICTENTRY_HASH_OFFSET, hash_val)
    store_ptr(entries, entry_off + DICTENTRY_KEY_OFFSET, null())
    store_ptr(entries, entry_off + DICTENTRY_VALUE_OFFSET, null())
    pcc_gc_store_ptr(d, ptr_add(entries, entry_off + DICTENTRY_KEY_OFFSET), key)
    pcc_gc_store_ptr(d, ptr_add(entries, entry_off + DICTENTRY_VALUE_OFFSET), value)
    store_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET, ei + 1)
    store_i64(indices, slot * 8, ei)
    size: int = load_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET)
    store_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET, size + 1)
    _maybe_grow(d)
    return 1




def _dict_table_lock(d) -> None:
    """Lock ``d``'s tables in container mode (no-op otherwise).

    In container mode (GC0 and the count-free tracers, without the
    provenance probe) every transaction on ``d``'s indices, entries or
    counts holds this lock, readers and writers alike. A lookup, an eager
    keys/values/items copy, a str/tagged-int set or delete, a popitem and the
    clear of a small dict hold it alone when the dict is an ordinary one
    (_dict_read_lock, _dict_set_needs_graph_lock), so carriers working on
    different dicts do not queue on the graph lock. Every other transaction
    takes the graph lock outside it, as before, which keeps a class
    namespace (_DICT_CLASS_NAMESPACE_FLAG) and a table replacement (_rehash)
    excluded from the graph-lock readers outside this module. The holder
    takes no other lock, runs no user code and allocates nothing.
    """
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        pcc_container_lock(d)


def _dict_table_unlock(d) -> None:
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        pcc_container_unlock(d)


def _dict_read_lock(d) -> None:
    """Lock ``d`` for a transaction that only reads its tables."""
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        pcc_container_lock(d)
        return
    pcc_py_gc_minor_graph_lock()


def _dict_read_unlock(d) -> None:
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        pcc_container_unlock(d)
        return
    pcc_py_gc_minor_graph_unlock()


# Header flag of a dict installed as a class namespace (a type-specific bit:
# classes use the same value for PY_FLAG_CLASS_SLOTS_ONLY). Attribute lookup
# reads a namespace's entry slots under the graph lock alone and copies the
# selected value there (py_class _special_lookup_locked), so every writer of
# a namespace keeps the graph lock even where an ordinary dict's set holds
# only its container lock.
_DICT_CLASS_NAMESPACE_FLAG = 2097152

# Optimistic attempts of one rooted operation before it reports a failure;
# each failed attempt means another writer committed meanwhile.
_DICT_OPERATION_ATTEMPT_LIMIT = 1048576


@c_abi_export("py_dict_mark_class_namespace")
def py_dict_mark_class_namespace(d) -> None:
    """Mark ``d`` before it is published as a class namespace."""
    if _ptr_is_dict(d):
        atomic_rmw_i32("or", d, PYOBJECTHEADER_FLAGS_OFFSET, _DICT_CLASS_NAMESPACE_FLAG, "release")


def _dict_set_needs_graph_lock(d) -> int:
    """1 when a set, delete, popitem or clear of ``d`` must take the graph
    lock outside its table lock."""
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) == 0:
        return 1
    if (atomic_load_i32(d, PYOBJECTHEADER_FLAGS_OFFSET, "acquire") & _DICT_CLASS_NAMESPACE_FLAG) != 0:
        return 1
    return 0


def _dict_graph_table_lock(d) -> None:
    """The graph lock, then ``d``'s table lock: a graph-locked transaction
    that reads or writes ``d``'s tables."""
    pcc_py_gc_minor_graph_lock()
    _dict_table_lock(d)


def _dict_graph_table_unlock(d) -> None:
    _dict_table_unlock(d)
    pcc_py_gc_minor_graph_unlock()


def _dict_insert_rooted_slot(
    dict_slot,
    dict_handle,
    key_slot,
    key_handle,
    value_slot,
    value_handle,
    indices,
    entries,
    capacity: int,
    generation: int,
    entries_used: int,
    slot: int,
    hash_val: int,
    namespace_commit_context: int = 0,
) -> int:
    # Publish key, value, index and size under one graph lock.  A store plan
    # commits exactly one slot, so key and value need one plan each; both are
    # initialized before the lock and finished after it, keeping every
    # incref/decref finalizer outside the locked transaction.
    d = load_ptr(dict_slot, 0)
    key_plan = stack_alloc(128)
    value_plan = stack_alloc(128)
    backend: int = pcc_gc_backend()
    pcc_gc_store_ptr_plan_init(key_plan, d, backend)
    pcc_gc_store_ptr_plan_init(value_plan, d, backend)
    pcc_py_gc_minor_graph_lock()
    d = load_ptr(dict_slot, 0)
    key = load_ptr(key_slot, 0)
    value = load_ptr(value_slot, 0)
    _dict_table_lock(d)
    committed: int = 0
    namespace_valid: int = 1
    if namespace_commit_context != 0:
        namespace_valid = py_class_namespace_validate_locked(int_to_ptr(namespace_commit_context), d)
    if namespace_valid == 0:
        committed = -2
    elif _ptr_is_dict(d):
        if (
            _dict_same_tables_locked(d, indices, capacity, generation) != 0
            and load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET) == entries_used
            and slot >= 0
            and slot < capacity
            and entries_used >= 0
            and entries_used < capacity
            and (load_i64(indices, slot * 8) == -1 or load_i64(indices, slot * 8) == -2)
        ):
            ei: int = entries_used
            entry_off: int = ei * DICTENTRY_SIZE
            store_i64(entries, entry_off + DICTENTRY_HASH_OFFSET, hash_val)
            store_ptr(entries, entry_off + DICTENTRY_KEY_OFFSET, null())
            store_ptr(entries, entry_off + DICTENTRY_VALUE_OFFSET, null())
            key_ok: int = pcc_gc_store_ptr_plan_commit_locked(
                key_plan,
                d,
                ptr_add(entries, entry_off + DICTENTRY_KEY_OFFSET),
                key,
            )
            value_ok: int = pcc_gc_store_ptr_plan_commit_locked(
                value_plan,
                d,
                ptr_add(entries, entry_off + DICTENTRY_VALUE_OFFSET),
                value,
            )
            if key_ok != 0 and value_ok != 0:
                store_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET, ei + 1)
                store_i64(indices, slot * 8, ei)
                size: int = load_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET)
                store_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET, size + 1)
                committed = 1
                if namespace_commit_context != 0:
                    py_class_namespace_commit_locked(int_to_ptr(namespace_commit_context), d)
            else:
                # The entry was never indexed, so it stays unreachable; plan
                # finish still balances any partial store.
                store_i64(entries, entry_off + DICTENTRY_HASH_OFFSET, 0)
    _dict_table_unlock(d)
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_store_ptr_plan_finish(key_plan)
    pcc_gc_store_ptr_plan_finish(value_plan)
    if committed > 0:
        d = load_ptr(dict_slot, 0)
        if _ptr_is_dict(d):
            _maybe_grow(d)
    return committed


def _dict_replace_value_rooted_slot(
    dict_slot,
    dict_handle,
    value_slot,
    value_handle,
    indices,
    entries,
    capacity: int,
    generation: int,
    slot: int,
    ix: int,
    hash_val: int,
    namespace_commit_context: int = 0,
) -> int:
    # `d[k] = v` keeps the original stored key object, so this never writes the
    # key slot.  The displaced value is released in plan finish, after unlock.
    d = load_ptr(dict_slot, 0)
    plan = stack_alloc(128)
    pcc_gc_store_ptr_plan_init(plan, d, pcc_gc_backend())
    pcc_py_gc_minor_graph_lock()
    d = load_ptr(dict_slot, 0)
    value = load_ptr(value_slot, 0)
    _dict_table_lock(d)
    committed: int = 0
    namespace_valid: int = 1
    if namespace_commit_context != 0:
        namespace_valid = py_class_namespace_validate_locked(int_to_ptr(namespace_commit_context), d)
    if namespace_valid == 0:
        committed = -2
    elif _ptr_is_dict(d):
        entry_off: int = ix * DICTENTRY_SIZE
        if (
            _dict_same_tables_locked(d, indices, capacity, generation) != 0
            and slot >= 0
            and slot < capacity
            and load_i64(indices, slot * 8) == ix
            and ix >= 0
            and ix < load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)
            and load_i64(entries, entry_off + DICTENTRY_HASH_OFFSET) == hash_val
            and ptr_is_null(_entry_key(d, entries, entry_off)) == 0
        ):
            committed = pcc_gc_store_ptr_plan_commit_locked(
                plan,
                d,
                ptr_add(entries, entry_off + DICTENTRY_VALUE_OFFSET),
                value,
            )
    if committed > 0:
        if namespace_commit_context != 0:
            py_class_namespace_commit_locked(int_to_ptr(namespace_commit_context), d)
    _dict_table_unlock(d)
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_store_ptr_plan_finish(plan)
    return committed


def _dict_del_rooted_slot(
    dict_slot,
    dict_handle,
    indices,
    entries,
    capacity: int,
    generation: int,
    slot: int,
    ix: int,
    namespace_commit_context: int = 0,
) -> int:
    # Key, value, index tombstone and size all publish under one graph lock;
    # both releases run in plan finish after unlock.  The legacy path decref'd
    # key and value first, so a finalizer re-entering the dict could observe a
    # freed key behind a still-live index.
    d = load_ptr(dict_slot, 0)
    key_plan = stack_alloc(128)
    value_plan = stack_alloc(128)
    backend: int = pcc_gc_backend()
    pcc_gc_store_ptr_plan_init(key_plan, d, backend)
    pcc_gc_store_ptr_plan_init(value_plan, d, backend)
    pcc_py_gc_minor_graph_lock()
    d = load_ptr(dict_slot, 0)
    _dict_table_lock(d)
    committed: int = 0
    namespace_valid: int = 1
    if namespace_commit_context != 0:
        namespace_valid = py_class_namespace_validate_locked(int_to_ptr(namespace_commit_context), d)
    if namespace_valid == 0:
        committed = -2
    elif _ptr_is_dict(d):
        entry_off: int = ix * DICTENTRY_SIZE
        if (
            _dict_same_tables_locked(d, indices, capacity, generation) != 0
            and slot >= 0
            and slot < capacity
            and load_i64(indices, slot * 8) == ix
            and ix >= 0
            and ix < load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)
            and ptr_is_null(_entry_key(d, entries, entry_off)) == 0
        ):
            key_ok: int = pcc_gc_store_ptr_plan_commit_locked(
                key_plan,
                d,
                ptr_add(entries, entry_off + DICTENTRY_KEY_OFFSET),
                null(),
            )
            value_ok: int = pcc_gc_store_ptr_plan_commit_locked(
                value_plan,
                d,
                ptr_add(entries, entry_off + DICTENTRY_VALUE_OFFSET),
                null(),
            )
            if key_ok != 0:
                _dict_mark_removed_locked(entries, ix)
            if key_ok != 0 and value_ok != 0:
                store_i64(indices, slot * 8, -2)  # PY_DICT_TOMBSTONE
                size: int = load_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET)
                store_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET, size - 1)
                committed = 1
                if namespace_commit_context != 0:
                    py_class_namespace_commit_locked(int_to_ptr(namespace_commit_context), d)
    _dict_table_unlock(d)
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_store_ptr_plan_finish(key_plan)
    pcc_gc_store_ptr_plan_finish(value_plan)
    return committed


def _dict_retain_locked(destination, source, plan, graph: int) -> int:
    """Retain the entry field ``source`` into the empty ``destination``.

    Returns 0 when it cannot: without the graph lock the count may be
    contended or its object special, so the caller takes that lock. With it,
    the caller finishes ``plan`` after the unlock.
    """
    if graph == 0:
        return pcc_gc_try_init_ptr_locked(destination, source)
    if pcc_gc_root_copy_owned_prepare_locked(destination, source, plan) < 0:
        return 0
    return 1


def _dict_probe_lock(d, graph: int) -> None:
    """Lock ``d``'s tables, with ``graph`` inside the graph lock."""
    if graph != 0:
        _dict_graph_table_lock(d)
    else:
        _dict_read_lock(d)


def _dict_probe_unlock(d, graph: int) -> None:
    if graph != 0:
        _dict_graph_table_unlock(d)
    else:
        _dict_read_unlock(d)


# What a probe found, for the commit that follows it.
_DICT_FOUND_INDICES = 0
_DICT_FOUND_ENTRIES = 1
_DICT_FOUND_CAPACITY = 2
_DICT_FOUND_GENERATION = 3
_DICT_FOUND_USED = 4
_DICT_FOUND_SLOT = 5
_DICT_FOUND_ENTRY = 6
_DICT_FOUND_COUNT = 7
_DICT_PROBE_RAISED = -1
_DICT_PROBE_CHANGED = -2
_DICT_PROBE_NEEDS_GRAPH = -3
_DICT_PROBE_NO_TABLES = -4


# How deep in a tuple _dict_plain_key_eq_locked follows other tuples.
_PLAIN_KEY_DEPTH = 8


@c_abi_export("pcc_plain_key_eq_locked")
def _dict_plain_key_eq_locked(a, b, depth: int) -> int:
    """Compare two unequal pointers without running user code: 1 or 0, or -1
    when only py_obj_eq can tell.

    It knows a str, a small int, a float, bytes, and a tuple in which these
    and identical objects decide. These are the common keys; comparing them
    in the transaction saves leaving and entering the lock.
    """
    if is_tagged_int(a) != 0 or is_tagged_int(b) != 0:
        return 0 if is_tagged_int(a) == is_tagged_int(b) else -1
    tag: int = load_i32(a, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if load_i32(b, PYOBJECTHEADER_TYPE_TAG_OFFSET) != tag:
        return -1
    if tag == PY_TYPE_STR:
        return py_str_eq(a, b)
    if tag == PY_TYPE_FLOAT:
        return 1 if load_f64(a, PYFLOATOBJECT_VALUE_OFFSET) == load_f64(b, PYFLOATOBJECT_VALUE_OFFSET) else 0
    if tag == PY_TYPE_BYTES:
        size: int = load_i64(a, PYBYTESOBJECT_BYTE_LEN_OFFSET)
        if load_i64(b, PYBYTESOBJECT_BYTE_LEN_OFFSET) != size:
            return 0
        if size == 0 or _memcmp(ptr_add(a, PYBYTESOBJECT_DATA_OFFSET), ptr_add(b, PYBYTESOBJECT_DATA_OFFSET), size) == 0:
            return 1
        return 0
    if tag != PY_TYPE_TUPLE or depth == _PLAIN_KEY_DEPTH:
        return -1
    length: int = load_i64(a, PYTUPLEOBJECT_LEN_OFFSET)
    if load_i64(b, PYTUPLEOBJECT_LEN_OFFSET) != length:
        return -1
    index: int = 0
    while index < length:
        offset: int = PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE
        left = load_ptr(a, offset)
        right = load_ptr(b, offset)
        if ptr_eq(left, right) == 0:
            if ptr_is_null(left) != 0 or ptr_is_null(right) != 0:
                return -1
            alike: int = _dict_plain_key_eq_locked(left, right, depth + 1)
            if alike != 1:
                return alike
        index = index + 1
    return 1


def _dict_mark_removed_locked(entries, ix: int) -> None:
    """Note in the hash field of the removed entry ``ix`` where its run of
    removed entries begins, as far as known, so that popitem can step over the
    run at once. Every removed entry has such a note."""
    start: int = ix
    if ix > 0:
        before = ptr_add(entries, (ix - 1) * DICTENTRY_SIZE)
        if ptr_is_null(load_ptr(before, DICTENTRY_KEY_OFFSET)) != 0:
            start = load_i64(before, DICTENTRY_HASH_OFFSET)
    store_i64(entries, ix * DICTENTRY_SIZE + DICTENTRY_HASH_OFFSET, start)


def _dict_take_entry_locked(d, ix: int, taken) -> None:
    """Remove entry ``ix`` from ``d``.

    Its key and value move to taken[0] and taken[1]. The caller holds the
    dict's table lock, and the graph lock where _dict_set_needs_graph_lock
    says so. It releases the two references after the unlock, where a
    finalizer may run.
    """
    entries = load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET)
    entry = ptr_add(entries, ix * DICTENTRY_SIZE)
    # The stored hash leads to the index slot that names the entry.
    indices = load_ptr(d, PYDICTOBJECT_INDICES_OFFSET)
    mask: int = load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET) - 1
    perturb: int = load_i64(entry, DICTENTRY_HASH_OFFSET)
    slot: int = perturb & mask
    while load_i64(indices, slot * 8) != ix:
        perturb = _perturb_shift5(perturb)
        slot = (slot * 5 + perturb + 1) & mask
    store_i64(indices, slot * 8, -2)  # PY_DICT_TOMBSTONE
    store_ptr(taken, 0, load_ptr(entry, DICTENTRY_KEY_OFFSET))
    store_ptr(taken, C_POINTER_SIZE, load_ptr(entry, DICTENTRY_VALUE_OFFSET))
    store_ptr(entry, DICTENTRY_KEY_OFFSET, null())
    store_ptr(entry, DICTENTRY_VALUE_OFFSET, null())
    _dict_mark_removed_locked(entries, ix)
    store_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET, load_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET) - 1)


def _dict_probe_rooted(d, key, hash_val: int, found, result_slot, taken, graph: int) -> int:
    """Look ``key`` up where an equality may run user code.

    The tables are read only under the dict's read lock (with ``graph``, the
    graph lock and the dict's), so growth in another carrier cannot free them
    meanwhile. A user __eq__ runs without the lock on a retained key, and the
    probe goes on only if its entry is still in place.

    Returns 1 for a match and 0 when no entry matches; the answer was true at
    one moment of the call. A negative result is one of the _DICT_PROBE_
    codes, with nothing retained. Each of these may be NULL: ``result_slot``
    gets the matching entry's value, retained. ``taken`` gets the entry
    itself, removed in the same transaction (_dict_take_entry_locked); if it
    comes with a value, an entry with another value stays and is no match.
    ``found`` describes the tables and the slot to a commit, which checks
    them again.
    """
    plan = stack_alloc(128)
    candidate_slot = stack_alloc(C_POINTER_SIZE)
    _dict_probe_lock(d, graph)
    capacity: int = load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET)
    indices = load_ptr(d, PYDICTOBJECT_INDICES_OFFSET)
    entries = load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET)
    if capacity <= 0 or ptr_is_null(indices) != 0 or ptr_is_null(entries) != 0:
        _dict_probe_unlock(d, graph)
        return _DICT_PROBE_NO_TABLES
    generation: int = load_i64(indices, capacity * 8)
    used: int = load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)
    limit: int = used
    mask: int = capacity - 1
    perturb: int = hash_val
    j: int = hash_val & mask
    probes: int = 0
    first_tombstone: int = -1
    slot: int = -1
    entry: int = -1
    searching: int = 1
    while searching != 0 and probes < capacity + 16:
        ix: int = load_i64(indices, j * 8)
        equal: int = 0
        if ix == -1:
            slot = j
            searching = 0
        elif ix == -2:
            if first_tombstone < 0:
                first_tombstone = j
        elif ix >= 0 and ix < limit:
            entry_off: int = ix * DICTENTRY_SIZE
            entry_key = _entry_key(d, entries, entry_off)
            if ptr_is_null(entry_key) == 0 and load_i64(entries, entry_off + DICTENTRY_HASH_OFFSET) == hash_val:
                equal = 1
                if ptr_eq(entry_key, key) == 0:
                    equal = _dict_plain_key_eq_locked(entry_key, key, 0)
                if equal < 0:
                    store_ptr(candidate_slot, 0, null())
                    if _dict_retain_locked(
                        candidate_slot, ptr_add(entries, entry_off + DICTENTRY_KEY_OFFSET), plan, graph
                    ) == 0:
                        _dict_probe_unlock(d, graph)
                        if graph != 0:
                            pcc_gc_store_root_plan_finish(plan)
                        return _DICT_PROBE_NEEDS_GRAPH
                    _dict_probe_unlock(d, graph)
                    if graph != 0:
                        pcc_gc_store_root_plan_finish(plan)
                    candidate = load_ptr(candidate_slot, 0)
                    equal = py_obj_eq(candidate, key)
                    py_decref(candidate)
                    if py_err_occurred() != 0:
                        # A raising __eq__ answers 0. Treating that as "not
                        # equal" would keep probing and, for d[k] = v, insert:
                        # mutating the dict though the statement raises.
                        return _DICT_PROBE_RAISED
                    _dict_probe_lock(d, graph)
                    # An entry's index slot names it until it is removed, and
                    # no entry is used twice in one generation of the tables.
                    if (
                        _dict_same_tables_locked(d, indices, capacity, generation) == 0
                        or load_i64(indices, j * 8) != ix
                    ):
                        _dict_probe_unlock(d, graph)
                        return _DICT_PROBE_CHANGED
                    limit = load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)
        if equal != 0:
            slot = j
            entry = ix
            searching = 0
        elif searching != 0:
            perturb = _perturb_shift5(perturb)
            j = (j * 5 + perturb + 1) & mask
            probes = probes + 1
    status: int = 0
    if entry >= 0:
        status = 1
        if ptr_is_null(result_slot) == 0:
            if _dict_retain_locked(
                result_slot, ptr_add(entries, entry * DICTENTRY_SIZE + DICTENTRY_VALUE_OFFSET), plan, graph
            ) == 0:
                status = _DICT_PROBE_NEEDS_GRAPH
        elif ptr_is_null(taken) == 0:
            wanted = load_ptr(taken, C_POINTER_SIZE)
            if (ptr_is_null(wanted) != 0
                    or ptr_eq(load_ptr(entries, entry * DICTENTRY_SIZE + DICTENTRY_VALUE_OFFSET), wanted) != 0):
                _dict_take_entry_locked(d, entry, taken)
            else:
                status = 0
    elif first_tombstone >= 0:
        slot = first_tombstone
    if ptr_is_null(found) == 0:
        store_ptr(found, _DICT_FOUND_INDICES * 8, indices)
        store_ptr(found, _DICT_FOUND_ENTRIES * 8, entries)
        store_i64(found, _DICT_FOUND_CAPACITY * 8, capacity)
        store_i64(found, _DICT_FOUND_GENERATION * 8, generation)
        store_i64(found, _DICT_FOUND_USED * 8, used)
        store_i64(found, _DICT_FOUND_SLOT * 8, slot)
        store_i64(found, _DICT_FOUND_ENTRY * 8, entry)
    _dict_probe_unlock(d, graph)
    if entry >= 0 and graph != 0 and ptr_is_null(result_slot) == 0:
        pcc_gc_store_root_plan_finish(plan)
    return status


_DICT_OP_GET = 0
_DICT_OP_DELETE = 1
_DICT_OP_SET = 2
_DICT_OP_POP = 3
# Added to a get, a delete or a pop: an absent key is a KeyError.
_DICT_OP_MISSING = 4


def _dict_rooted_op(d, key, value, mode: int, status_slot, namespace_commit_context: int = 0):
    # Get returns an owned value.  Pop deletes and returns the removed value,
    # owned.  Delete (only of an entry with ``value``, unless that is null())
    # and set (a fresh insert or a value replacement) return null().  All but get report through status_slot when it is non-null: 1
    # when done, -2 when the class namespace is no longer the class's.
    if ptr_is_null(status_slot) == 0:
        store_i64(status_slot, 0, 0)
    needed: int = mode & _DICT_OP_MISSING
    mode = mode & 3
    space = stack_alloc(2 * C_POINTER_SIZE)
    known_hash = stack_alloc(8)
    plain: int = py_obj_plain_hash(key, known_hash)
    if plain != 0 and namespace_commit_context == 0:
        if _dict_hashed_op(d, key, value, mode, status_slot, load_i64(known_hash, 0), space) != 0:
            if needed != 0:
                _dict_key_needed(key, load_ptr(space, 0), status_slot)
            return load_ptr(space, 0)
    # A hash or an equality that is code of the program can drop the caller's
    # owners, where the operands are the values of global names.
    py_incref(d)
    py_incref(key)
    py_incref(value)
    result = null()
    hash_val: int = load_i64(known_hash, 0) if plain != 0 else py_obj_hash(key)
    if plain == 0 and py_err_occurred() != 0:
        py_hash_key_error(key, 1)
    elif (plain == 0 and namespace_commit_context == 0
            and _dict_hashed_op(d, key, value, mode, status_slot, hash_val, space) != 0):
        result = load_ptr(space, 0)
    else:
        result = _dict_rooted_attempts(d, key, value, mode, status_slot, namespace_commit_context, hash_val)
    if needed != 0 and py_err_occurred() == 0:
        _dict_key_needed(key, result, status_slot)
    py_decref(value)
    py_decref(key)
    py_decref(d)
    return result


def _dict_key_needed(key, result, status_slot) -> None:
    """KeyError(key) after a get or a pop without ``result``, or a delete that
    its status says found nothing."""
    if ptr_is_null(result) == 0:
        return
    if ptr_is_null(status_slot) != 0 or load_i64(status_slot, 0) == 0:
        py_raise_owned(py_exc_new_with_value(4, key))  # PY_EXC_KEYERROR


def _dict_hashed_op(d, key, value, mode: int, status_slot, hash_val: int, space) -> int:
    """_dict_rooted_op in one transaction for a key with a known hash: 1 with
    the result in ``space``, which has two words, or 0 with nothing done
    where code of the program must compare the key with one of the same hash."""
    found: int = -1
    store_ptr(space, 0, null())
    if mode == _DICT_OP_SET:
        if _dict_set_gc0_locked(d, key, value, _KEY_HASHED, null(), hash_val) == 0:
            return 0
        found = 1
    elif mode == _DICT_OP_GET:
        if pcc_gc_counts_alone() != 0:
            found = _dict_value_alone(d, key, _KEY_HASHED, hash_val, 0, space)
        if found < 0:
            found = _dict_get_gc0_locked(d, key, _KEY_HASHED, space, hash_val)
        return 1 if found >= 0 else 0
    elif ptr_is_null(value) != 0:
        found = _dict_take_gc0_locked(d, key, _KEY_HASHED, space, hash_val)
        if found > 0:
            taken_key = load_ptr(space, 0)
            taken_value = load_ptr(space, C_POINTER_SIZE)
            store_ptr(space, 0, null())
            py_decref(taken_key)
            if mode == _DICT_OP_POP:
                store_ptr(space, 0, taken_value)
            else:
                py_decref(taken_value)
        elif found == 0:
            store_ptr(space, 0, null())
    if found > 0 and ptr_is_null(status_slot) == 0:
        store_i64(status_slot, 0, 1)
    return 1 if found >= 0 else 0


def _dict_rooted_attempts(d, key, value, mode: int, status_slot, namespace_commit_context: int, hash_val: int):
    """_dict_rooted_op after the hash, where an equality may run user code."""
    dict_slot = stack_alloc(8)
    key_slot = stack_alloc(8)
    value_slot = stack_alloc(8)
    store_ptr(dict_slot, 0, d)
    store_ptr(key_slot, 0, key)
    store_ptr(value_slot, 0, value)
    found_space = stack_alloc(_DICT_FOUND_COUNT * 8)
    result_space = stack_alloc(8)
    taken_space = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(taken_space, C_POINTER_SIZE, value)
    found = null()
    result_slot = null()
    taken = null()
    graph: int = 0
    if mode == _DICT_OP_GET:
        result_slot = result_space
    elif mode == _DICT_OP_SET or namespace_commit_context != 0:
        # A set may need room or a plan; a namespace delete also changes the
        # class's method records. Their commits follow the probe.
        found = found_space
    else:
        taken = taken_space
        graph = _dict_set_needs_graph_lock(d)
    attempts: int = 0
    # A commit checks what the probe found, so an attempt fails only when
    # another writer changed the dict meanwhile: retry until the operation
    # completes. Giving up after a few attempts dropped a set (or reported a
    # present key missing) with no error while other carriers kept inserting.
    while attempts < _DICT_OPERATION_ATTEMPT_LIMIT:
        attempts = attempts + 1
        if not _ptr_is_dict(d):
            return null()
        store_ptr(result_space, 0, null())
        state: int = _dict_probe_rooted(d, key, hash_val, found, result_slot, taken, graph)
        if state == _DICT_PROBE_RAISED or state == _DICT_PROBE_NO_TABLES:
            return null()
        if state == _DICT_PROBE_NEEDS_GRAPH:
            if graph != 0:
                py_runtime_error_if_unset(
                    cstr("dictionary operation"),
                    cstr("an entry of the dictionary is being destroyed"),
                )
                return null()
            graph = 1
        elif state >= 0:
            if mode == _DICT_OP_GET:
                return load_ptr(result_space, 0)
            if state == 0 and mode != _DICT_OP_SET:
                return null()
            if ptr_is_null(taken) == 0:
                if ptr_is_null(status_slot) == 0:
                    store_i64(status_slot, 0, 1)
                py_decref(load_ptr(taken, 0))
                if mode == _DICT_OP_POP:
                    return load_ptr(taken, C_POINTER_SIZE)
                py_decref(load_ptr(taken, C_POINTER_SIZE))
                return null()
            indices = load_ptr(found, _DICT_FOUND_INDICES * 8)
            entries = load_ptr(found, _DICT_FOUND_ENTRIES * 8)
            capacity: int = load_i64(found, _DICT_FOUND_CAPACITY * 8)
            generation: int = load_i64(found, _DICT_FOUND_GENERATION * 8)
            used: int = load_i64(found, _DICT_FOUND_USED * 8)
            slot: int = load_i64(found, _DICT_FOUND_SLOT * 8)
            entry: int = load_i64(found, _DICT_FOUND_ENTRY * 8)
            committed: int = 0
            if mode != _DICT_OP_SET:
                committed = _dict_del_rooted_slot(
                    dict_slot, null(), indices, entries, capacity,
                    generation, slot, entry, namespace_commit_context,
                )
            elif state != 0:
                committed = _dict_replace_value_rooted_slot(
                    dict_slot, null(), value_slot, null(), indices, entries, capacity,
                    generation, slot, entry, hash_val, namespace_commit_context,
                )
            elif slot < 0 or used >= capacity:
                # No free index or entry slot: grow the table (a concurrent
                # grower may already have), then probe the new one.
                if _maybe_grow(d) < 0:
                    py_raise_owned(py_exc_new(19, cstr("dictionary entry storage allocation failed")))
                    return null()
            else:
                committed = _dict_insert_rooted_slot(
                    dict_slot, null(), key_slot, null(), value_slot, null(), indices, entries,
                    capacity, generation, used, slot, hash_val, namespace_commit_context,
                )
            if committed != 0:
                if ptr_is_null(status_slot) == 0:
                    store_i64(status_slot, 0, -2 if committed < 0 else 1)
                return null()
    py_runtime_error_if_unset(
        cstr("dictionary operation"),
        cstr("the dictionary changed during every attempt of the operation"),
    )
    return null()


def _dict_take_gc0_locked(d, key, kind: int, taken, known_hash: int = 0) -> int:
    """Remove a key in one transaction. ``known_hash`` is for _KEY_HASHED.

    Returns 1 with the entry's key and value moved to ``taken``
    (_dict_take_entry_locked), 0 when the key is absent, or -1 with the dict
    unchanged when the rooted operation must decide.
    """
    hash_val: int = known_hash if kind == _KEY_HASHED else _dict_fast0_hash(key, kind)
    insert_slot = stack_alloc(8)
    status: int = -1
    graph: int = _dict_set_needs_graph_lock(d)
    _dict_probe_lock(d, graph)
    if _dict_gc0_admitted_locked() != 0:
        ix: int = _dict_probe_fast0(d, key, kind, hash_val, insert_slot, 0)
        if ix >= 0:
            _dict_take_entry_locked(d, ix, taken)
            status = 1
        elif ix == -1:
            status = 0
    _dict_probe_unlock(d, graph)
    return status


def _rehash_find_empty_slot(indices, capacity: int, hash_val: int) -> int:
    mask: int = capacity - 1
    perturb: int = hash_val
    slot: int = hash_val & mask
    probes: int = 0
    while probes < capacity + 16:
        if load_i64(indices, slot * 8) == -1:
            return slot
        perturb = _perturb_shift5(perturb)
        slot = (slot * 5 + perturb + 1) & mask
        probes = probes + 1
    return -1


def _rehash(d, new_capacity: int, more: int) -> int:
    """Give ``d`` tables of ``new_capacity``, unless the present ones have
    room for ``more`` entries."""
    if ptr_is_null(d) != 0 or new_capacity <= 0:
        return -1
    if load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET) == _DICT_NO_TABLES:
        return _dict_first_tables(d, new_capacity)
    owner_slot = stack_alloc(8)
    store_ptr(owner_slot, 0, d)

    # The new tables are allocated outside the locks and the snapshot is
    # revalidated under them, so an attempt fails only when another writer
    # changed the tables meanwhile. Inserts stop once the table is full, so
    # retrying converges; giving up after eight attempts left a full table
    # that every later insert failed on.
    attempt: int = 0
    while attempt < _DICT_OPERATION_ATTEMPT_LIMIT:
        attempt = attempt + 1
        pcc_py_gc_minor_graph_lock()
        _dict_table_lock(d)
        old_entries = load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET)
        old_indices = load_ptr(d, PYDICTOBJECT_INDICES_OFFSET)
        old_capacity: int = load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET)
        old_entries_used: int = load_i64(
            d, PYDICTOBJECT_ENTRIES_USED_OFFSET
        )
        old_size: int = load_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET)
        _dict_graph_table_unlock(d)
        if ptr_is_null(old_entries) != 0 or ptr_is_null(old_indices) != 0:
            break
        if old_capacity <= 0:
            break
        if new_capacity < old_capacity or old_entries_used + more <= (old_capacity * 2) // 3:
            # Another grower already replaced the tables.
            return 0
        if old_entries_used < 0 or old_entries_used > old_capacity:
            break
        if old_size < 0 or old_size > new_capacity:
            break

        new_indices = _alloc_tables(new_capacity, 0)
        if ptr_is_null(new_indices) != 0:
            break
        new_entries = _tables_entries(new_indices, new_capacity)

        pcc_py_gc_minor_graph_lock()
        # The copy and the installation are one table transaction: a set
        # holding only the table lock cannot change an old entry after it
        # was copied, nor release a value the new tables still name.
        _dict_table_lock(d)
        if (
            ptr_eq(load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET), old_entries) == 0
            or ptr_eq(load_ptr(d, PYDICTOBJECT_INDICES_OFFSET), old_indices) == 0
            or load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET) != old_capacity
            or load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET) != old_entries_used
            or load_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET) != old_size
        ):
            _dict_graph_table_unlock(d)
            free(new_indices)
            continue

        new_entries_used: int = 0
        copy_valid: int = 1
        old_index: int = 0
        while old_index < old_entries_used:
            old_off: int = old_index * DICTENTRY_SIZE
            key = pcc_gc_resolve_root_slot_unlocked(ptr_add(old_entries, old_off + DICTENTRY_KEY_OFFSET), 0)
            if ptr_is_null(key) == 0:
                hash_value: int = load_i64(
                    old_entries, old_off + DICTENTRY_HASH_OFFSET
                )
                value = pcc_gc_resolve_root_slot_unlocked(ptr_add(old_entries, old_off + DICTENTRY_VALUE_OFFSET), 0)
                target_slot: int = _rehash_find_empty_slot(
                    new_indices, new_capacity, hash_value
                )
                if target_slot < 0:
                    copy_valid = 0
                    break
                new_off: int = new_entries_used * DICTENTRY_SIZE
                store_i64(
                    new_entries,
                    new_off + DICTENTRY_HASH_OFFSET,
                    hash_value,
                )
                store_ptr(new_entries, new_off + DICTENTRY_KEY_OFFSET, key)
                store_ptr(new_entries, new_off + DICTENTRY_VALUE_OFFSET, value)
                store_i64(new_indices, target_slot * 8, new_entries_used)
                new_entries_used = new_entries_used + 1
            old_index = old_index + 1

        if copy_valid == 0:
            _dict_graph_table_unlock(d)
            free(new_indices)
            break
        # A reader under the container lock sees the old tables or the new
        # ones; the old ones are freed below, after it has left.
        store_i64(new_indices, new_capacity * 8, load_i64(old_indices, old_capacity * 8) + 1)
        store_ptr(d, PYDICTOBJECT_INDICES_OFFSET, new_indices)
        store_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET, new_entries)
        store_i64(d, PYDICTOBJECT_CAPACITY_OFFSET, new_capacity)
        store_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET, new_entries_used)
        store_i64(
            d, PYDICTOBJECT_ENTRIES_USED_OFFSET, new_entries_used
        )
        _dict_table_unlock(d)
        pcc_py_gc_minor_graph_unlock()
        free(old_indices)
        return 0

    return -1


def _maybe_grow(d) -> int:
    capacity: int = load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET)
    entries_used: int = load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)
    threshold: int = (capacity * 2) // 3
    if entries_used <= threshold:
        return 0
    new_cap: int = capacity
    size: int = load_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET)
    if size > threshold // 2:
        new_cap = capacity * 2
    return _rehash(d, new_cap, 0)


def _dict_with_tables(indices, entries, capacity: int, used: int):
    """A new dict with no item and these tables. NULL without memory."""
    d = pcc_gc_alloc(PYDICTOBJECT_SIZE, PY_TYPE_DICT, 0)
    if ptr_is_null(d) != 0:
        return null()
    store_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET, 0)
    store_i64(d, PYDICTOBJECT_CAPACITY_OFFSET, capacity)
    store_ptr(d, PYDICTOBJECT_INDICES_OFFSET, indices)
    store_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET, entries)
    store_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET, used)
    py_gc_track(d)
    return d


def _dict_new_with_capacity(capacity: int):
    indices = _alloc_tables(capacity, 0)
    if ptr_is_null(indices) != 0:
        return null()
    d = _dict_with_tables(indices, _tables_entries(indices, capacity), capacity, 0)
    if ptr_is_null(d) != 0:
        free(indices)
    return d


@c_abi_export("py_dict_new")
def py_dict_new():
    tables = global_addr("pcc_dict_no_tables")
    return _dict_with_tables(tables, _tables_entries(tables, _DICT_NO_TABLES), _DICT_NO_TABLES, 1)


@c_abi_export("py_dict_new_presized")
def py_dict_new_presized(expected_items: int):
    """Allocate for a known literal length using the ordinary growth limit.

    Four slots suffice for up to two initial entries. Larger literals avoid
    repeated table growth; subsequent mutations use the same dict machinery.
    The bound keeps table byte counts within signed machine-size arithmetic.
    """
    if expected_items > 0x10000000000000:
        return null()
    if expected_items <= 0:
        return py_dict_new()
    capacity: int = 4
    while expected_items > (capacity * 2) // 3:
        capacity = capacity * 2
    return _dict_new_with_capacity(capacity)


@c_abi_export("py_dict_set")
def py_dict_set(d, key, value) -> None:
    if not _ptr_is_dict(d):
        if _is_typed_receiver(d) != 0 and ptr_is_null(key) == 0:
            py_obj_assign_subscript(d, key, value)
        return
    if ptr_is_null(key) != 0:
        return
    kind: int = _dict_fast0_key_kind(key)
    if kind != 0:
        if _dict_set_gc0_locked(d, key, value, kind, null()) != 0:
            return
    _dict_rooted_op(d, key, value, _DICT_OP_SET, null())


def _dict_set_fast0(d, key, value, kind: int) -> int:
    """Single-threaded GC0 set for a str or tagged-int key; 0 if unhandled."""
    insert_slot = stack_alloc(8)
    hash_val: int = _dict_fast0_hash(key, kind)
    ix: int = _dict_probe_fast0(d, key, kind, hash_val, insert_slot, 0)
    if ix >= 0:
        # ``d[k] = v`` keeps the stored key object; replace the value.
        entries = load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET)
        pcc_gc_store_ptr(
            d,
            ptr_add(entries, ix * DICTENTRY_SIZE + DICTENTRY_VALUE_OFFSET),
            value,
        )
        return 1
    if ix == -1:
        target: int = load_i64(insert_slot, 0)
        if target >= 0 and _dict_insert_fast0(d, key, value, target, hash_val) != 0:
            return 1
    return 0


def _dict_gc0_admitted_locked() -> int:
    """The graph-locked retain applies: no switch, probe or log."""
    if (atomic_load_i64(global_addr('pcc_gc_foreign_lease_active'), 0, 'acquire') < 0 or load_i32(global_addr('pcc_gc_refcount_atomic'), 0) == 0 or load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0) != 0):
        return 0
    return 1


def _dict_set_gc0_locked(d, key, value, kind: int, kept, known_hash: int = 0) -> int:
    """Threaded GC0 set in one transaction. ``known_hash`` is for _KEY_HASHED.

    The probe runs no callback; the new value (and on insert the key) is
    retained under the lock, and a replaced value is released after it,
    where its finalizer may run. Returns 0 with the dict unchanged when the
    rooted operation must decide (equality callbacks, no room, a refused
    retain). In container mode an ordinary dict holds only its table lock:
    the transaction neither replaces the tables (growth runs after it, in
    _rehash) nor touches another object's memory, and every reader of the
    tables holds that lock too. A class namespace keeps the graph lock.

    With ``kept`` (NULL for a plain set) this is setdefault: a present value
    stays, and the empty owner ``kept`` takes the value the dict holds in
    the end. The caller owns ``value`` throughout.
    """
    hash_val: int = known_hash if kind == _KEY_HASHED else _dict_fast0_hash(key, kind)
    insert_slot = stack_alloc(8)
    sources = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(sources, 0, key)
    store_ptr(sources, C_POINTER_SIZE, value)
    retained = stack_alloc(C_POINTER_SIZE)
    released = null()
    done: int = 0
    if load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET) == _DICT_NO_TABLES:
        # Without memory the rooted operation raises the exception.
        _dict_first_tables(d, _FIRST_CAPACITY)
    graph_locked: int = _dict_set_needs_graph_lock(d)
    if graph_locked != 0:
        pcc_py_gc_minor_graph_lock()
    _dict_table_lock(d)
    if _dict_gc0_admitted_locked() != 0:
        ix: int = _dict_probe_fast0(d, key, kind, hash_val, insert_slot, 0)
        entries = load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET)
        if ix >= 0:
            field = ptr_add(entries, ix * DICTENTRY_SIZE + DICTENTRY_VALUE_OFFSET)
            if ptr_is_null(kept) == 0:
                if ptr_is_null(load_ptr(field, 0)) == 0 and pcc_gc_try_init_ptr_locked(kept, field) != 0:
                    done = 1
            elif ptr_eq(load_ptr(field, 0), value) != 0:
                done = 1
            elif pcc_gc_try_init_ptr_locked(retained, ptr_add(sources, C_POINTER_SIZE)) != 0:
                released = load_ptr(field, 0)
                store_ptr(field, 0, load_ptr(retained, 0))
                done = 1
        elif ix == -1:
            target: int = load_i64(insert_slot, 0)
            used: int = load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)
            if target >= 0 and used >= 0 and used < load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET):
                entry = ptr_add(entries, used * DICTENTRY_SIZE)
                key_field = ptr_add(entry, DICTENTRY_KEY_OFFSET)
                value_field = ptr_add(entry, DICTENTRY_VALUE_OFFSET)
                store_ptr(key_field, 0, null())
                store_ptr(value_field, 0, null())
                if pcc_gc_try_init_ptr_locked(key_field, sources) != 0:
                    if pcc_gc_try_init_ptr_locked(value_field, ptr_add(sources, C_POINTER_SIZE)) != 0:
                        store_i64(entry, DICTENTRY_HASH_OFFSET, hash_val)
                        store_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET, used + 1)
                        store_i64(load_ptr(d, PYDICTOBJECT_INDICES_OFFSET), target * 8, used)
                        store_i64(
                            d, PYDICTOBJECT_ITEM_COUNT_OFFSET,
                            load_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET) + 1,
                        )
                        done = 2
                    else:
                        # Unpublished: take the retained key back out.
                        released = load_ptr(key_field, 0)
                        store_ptr(key_field, 0, null())
    _dict_table_unlock(d)
    if graph_locked != 0:
        pcc_py_gc_minor_graph_unlock()
    if ptr_is_null(released) == 0:
        py_decref(released)
    if done == 2:
        if ptr_is_null(kept) == 0:
            py_incref(value)
            store_ptr(kept, 0, value)
        _maybe_grow(d)
    if done != 0:
        return 1
    return 0


def _dict_get_gc0_locked(d, key, kind: int, result_slot, known_hash: int = 0) -> int:
    """Threaded GC0 lookup in one transaction. ``known_hash`` is for _KEY_HASHED.

    Returns 1 with the found value retained in result_slot, 0 when the key
    is absent, or -1 when the rooted operation must decide.
    """
    hash_val: int = known_hash if kind == _KEY_HASHED else _dict_fast0_hash(key, kind)
    insert_slot = stack_alloc(8)
    status: int = -1
    _dict_read_lock(d)
    if _dict_gc0_admitted_locked() != 0:
        ix: int = _dict_probe_fast0(d, key, kind, hash_val, insert_slot, 0)
        if ix >= 0:
            field = ptr_add(
                load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET),
                ix * DICTENTRY_SIZE + DICTENTRY_VALUE_OFFSET,
            )
            if ptr_is_null(load_ptr(field, 0)) == 0:
                if pcc_gc_try_init_ptr_locked(result_slot, field) != 0:
                    status = 1
        elif ix == -1:
            status = 0
    _dict_read_unlock(d)
    return status


def _dict_get_default_gc0_locked(d, key, kind: int, default_slot, result_slot, known_hash: int = 0) -> int:
    """Threaded GC0 ``d.get(key, default)`` in one lookup transaction.
    ``known_hash`` is for _KEY_HASHED.

    Retains the found value, or the default when the key is absent, into the
    caller's empty result owner and returns 1. Returns -1 with nothing
    published when the rooted operation must decide: an equality callback,
    an exhausted probe budget, a refused retain or an unadmitted state.
    """
    hash_val: int = known_hash if kind == _KEY_HASHED else _dict_fast0_hash(key, kind)
    insert_slot = stack_alloc(8)
    status: int = -1
    _dict_read_lock(d)
    if _dict_gc0_admitted_locked() != 0:
        ix: int = _dict_probe_fast0(d, key, kind, hash_val, insert_slot, 0)
        source = null()
        if ix >= 0:
            field = ptr_add(
                load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET),
                ix * DICTENTRY_SIZE + DICTENTRY_VALUE_OFFSET,
            )
            if ptr_is_null(load_ptr(field, 0)) == 0:
                source = field
        elif ix == -1 and load_i64(insert_slot, 0) >= 0:
            source = default_slot
        if ptr_is_null(source) == 0:
            if pcc_gc_try_init_ptr_locked(result_slot, source) != 0:
                status = 1
    _dict_read_unlock(d)
    return status


@c_abi_export("pcc_name_hash")
def pcc_name_hash(text, length: int) -> int:
    """The hash of the str with these bytes."""
    h: int = -3750763034362895579
    i: int = 0
    while i < length:
        h = (h ^ (load_i8(text, i) & 255)) * 1099511628211
        i = i + 1
    return -2 if h == -1 else h


@c_abi_export("pcc_dict_get_name_bytes")
def pcc_dict_get_name_bytes(d, text, length: int, result_slot) -> int:
    """Exact byte lookup. Negative means caller must construct its original
    owned key and use the full rooted path; no callback runs here."""
    if not _ptr_is_dict(d) or ptr_is_null(text) != 0 or length < 0:
        return -1
    h: int = pcc_name_hash(text, length)
    insert_slot = stack_alloc(8)
    status: int = -1
    _dict_read_lock(d)
    if _dict_gc0_admitted_locked() != 0:
        ix: int = _dict_probe_fast0(d, text, 3, h, insert_slot, length)
        if ix >= 0:
            field = ptr_add(load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET), ix * DICTENTRY_SIZE + DICTENTRY_VALUE_OFFSET)
            if ptr_is_null(load_ptr(field, 0)) == 0:
                if pcc_gc_try_init_ptr_locked(result_slot, field) != 0:
                    status = 1
        elif ix == -1 and load_i64(insert_slot, 0) >= 0:
            status = 0
    _dict_read_unlock(d)
    return status


@c_abi_export("pcc_dict_name_value_alone")
def pcc_dict_name_value_alone(d, text, length: int, h: int, result_slot) -> int:
    """pcc_dict_get_name_bytes for a caller that knows the hash ``h`` of the
    name and that no other thread runs (pcc_gc_counts_alone)."""
    if not _ptr_is_dict(d):
        return -1
    return _dict_value_alone(d, text, 3, h, length, result_slot)


@c_abi_export("pcc_dict_lacks_name")
def pcc_dict_lacks_name(d, text, length: int, h: int) -> int:
    """1 when ``d`` is a dict without the str with these bytes, whose hash is
    ``h``; 0 when it has it or only the rooted path can tell. For a caller
    that knows that no other thread runs."""
    if not _ptr_is_dict(d):
        return 0
    insert_slot = stack_alloc(8)
    if _dict_probe_fast0(d, text, 3, h, insert_slot, length) != -1:
        return 0
    return 1 if load_i64(insert_slot, 0) >= 0 else 0


def _dict_value_alone(d, key, kind: int, h: int, length: int, result_slot) -> int:
    """_dict_get_gc0_locked, or pcc_dict_get_name_bytes, for the only thread:
    nothing changes the table between the probe and the count, so it takes no
    lock, and an object that this thread cannot count goes to those."""
    insert_slot = stack_alloc(8)
    ix: int = _dict_probe_fast0(d, key, kind, h, insert_slot, length)
    if ix < 0:
        return 0 if ix == -1 and load_i64(insert_slot, 0) >= 0 else -1
    value = load_ptr(load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET), ix * DICTENTRY_SIZE + DICTENTRY_VALUE_OFFSET)
    if ptr_is_null(value) != 0 or (is_tagged_int(value) == 0 and pcc_gc_retain_alone(value) == 0):
        return -1
    store_ptr(result_slot, 0, value)
    return 1


def _dict_has_alone(d, key, kind: int, h: int) -> int:
    """Whether _dict_value_alone finds ``key``, or -1 when that has to ask
    elsewhere. Nothing takes the value, so nothing counts it.
    pcc/proof/dict_presence.py."""
    insert_slot = stack_alloc(8)
    ix: int = _dict_probe_fast0(d, key, kind, h, insert_slot, 0)
    if ix < 0:
        return 0 if ix == -1 and load_i64(insert_slot, 0) >= 0 else -1
    if ptr_is_null(load_ptr(load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET), ix * DICTENTRY_SIZE + DICTENTRY_VALUE_OFFSET)) != 0:
        return -1
    return 1


@c_abi_export("pcc_dict_place_of_name")
def pcc_dict_place_of_name(d, key) -> int:
    """The number of the entry of ``d`` whose key is the object ``key``, a
    str, or -1 when there is none: an equal key can be another object. The
    caller has asked pcc_gc_counts_alone."""
    insert_slot = stack_alloc(8)
    ix: int = _dict_probe_fast0(d, key, _dict_fast0_key_kind(key), py_str_hash(key), insert_slot, 0)
    if ix < 0 or ptr_eq(load_ptr(load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET), ix * DICTENTRY_SIZE + DICTENTRY_KEY_OFFSET), key) == 0:
        return -1
    return ix


@c_abi_export("pcc_dict_value_at_place")
def pcc_dict_value_at_place(d, key, place: int):
    """A new reference to the value of ``key`` in ``d`` when the entry with the
    number ``place`` has it, else NULL, and the caller has to look for it.

    An entry keeps its number until the table is rebuilt, and no two entries
    have the same key. So the entry that has the object ``key`` now is the one
    that a lookup finds, whatever happened since ``place`` was noted. The
    caller has asked pcc_gc_counts_alone. pcc/proof/dict_place.py."""
    if place < 0 or place >= load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET):
        return null()
    entry = ptr_add(load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET), place * DICTENTRY_SIZE)
    if ptr_eq(load_ptr(entry, DICTENTRY_KEY_OFFSET), key) == 0:
        return null()
    value = load_ptr(entry, DICTENTRY_VALUE_OFFSET)
    if ptr_is_null(value) != 0 or (is_tagged_int(value) == 0 and pcc_gc_retain_alone(value) == 0):
        return null()
    return value


@c_abi_export("py_dict_from_static_pairs")
def py_dict_from_static_pairs(pairs, count: int):
    """Build a dict from a static ``[k0, v0, k1, v1, ...]`` pointer array.

    A module-level constant table lowered to one ``py_dict_set`` per pair
    *plus* the rooted-temporary protocol around each one.  Measured on
    ``pcc/frontends/c/parse/c_parsetab.py`` (561-entry ACTION map, 16,213 pairs): 300,891
    calls in the module initialiser, of which 16,213 were the inserts and
    263,032 -- 87% -- were pin/store_root/load_ptr/frame_leave/unpin/release
    bookkeeping around temporaries.  301 KB of source became 37.5 MB of IR
    and 4.4 MB of machine code.

    Every element here is a compile-time constant: keys are pooled static
    literal objects, small-int values are tagged immediates.  The array is
    immortal data, so the loop needs no rooting at all and the pairs are
    handed straight to the insert path.
    """
    d = py_dict_new()
    if ptr_is_null(d) != 0:
        return null()
    if count <= 0:
        return d
    # No pre-sizing: growth through the normal insert path is a startup-only
    # cost; the win here is the ~18x drop in *emitted* calls, not in rehashing.
    # The new dict is private until it is returned: insert unlocked.
    private0: int = 0
    private0 = 1
    index: int = 0
    while index < count:
        key = load_ptr(pairs, index * 16)
        value = load_ptr(pairs, index * 16 + 8)
        kind: int = 0
        if private0 != 0:
            kind = _dict_fast0_key_kind(key)
        if kind == 0 or _dict_set_fast0(d, key, value, kind) == 0:
            py_dict_set(d, key, value)
        index = index + 1
    return d


def _static_agg_header_kind(word) -> int:
    """2 = dict, 4 = tuple, 6 = list, 0 = a leaf.

    Leaves are tagged ints (odd), 8-aligned object pointers, or the singleton
    markers 10/12/14 (None/False/True), so the even, non-8-aligned values
    2/4/6 are unambiguous header markers.
    """
    bits: int = ptr_to_int(word)
    if bits == 2 or bits == 4 or bits == 6:
        return bits
    return 0


def _static_agg_element(desc, cursor, owned_slot):
    """Next element at *cursor*: a borrowed leaf, or a new nested aggregate.

    owned_slot receives 1 when the result is a new reference the caller must
    release after storing it, 0 for an immortal leaf.
    """
    index: int = load_i64(cursor, 0)
    word = load_ptr(desc, index * 8)
    if _static_agg_header_kind(word) != 0:
        store_i64(owned_slot, 0, 1)
        return _static_agg_at(desc, cursor)
    store_i64(cursor, 0, index + 1)
    store_i64(owned_slot, 0, 0)
    bits: int = ptr_to_int(word)
    if bits == 10:
        return global_load_ptr("py_None")
    if bits == 12:
        return global_load_ptr("py_False")
    if bits == 14:
        return global_load_ptr("py_True")
    return word


def _static_agg_dict(desc, cursor, count: int):
    # Keep empty literal allocation identical to the ordinary lowering.
    # No immutable/singleton shortcut: each entry remains independently mutable.
    if count == 0:
        return py_dict_new_presized(0)
    dict_slot = stack_alloc(8)
    owned_slot = stack_alloc(8)
    d = py_dict_new()
    if ptr_is_null(d) != 0:
        return null()
    store_ptr(dict_slot, 0, d)
    index: int = 0
    while index < count:
        key = _static_agg_element(desc, cursor, owned_slot)
        value = _static_agg_element(desc, cursor, owned_slot)
        value_owned: int = load_i64(owned_slot, 0)
        if ptr_is_null(value) != 0:
            # Discard the partial parent; nested owners already stored in it
            # retire through its ordinary destruction path.
            py_decref(load_ptr(dict_slot, 0))
            return null()
        # The nested build above may have allocated and moved the container.
        d = load_ptr(dict_slot, 0)
        py_dict_set(d, key, value)
        if value_owned != 0:
            py_decref(value)
        index = index + 1
    d = load_ptr(dict_slot, 0)
    return d


def _static_agg_sequence(desc, cursor, count: int, is_tuple: int):
    seq_slot = stack_alloc(8)
    owned_slot = stack_alloc(8)
    if is_tuple != 0:
        seq = py_tuple_new(count)
    else:
        seq = py_list_new(count)
    if ptr_is_null(seq) != 0:
        return null()
    store_ptr(seq_slot, 0, seq)
    index: int = 0
    while index < count:
        value = _static_agg_element(desc, cursor, owned_slot)
        value_owned: int = load_i64(owned_slot, 0)
        if ptr_is_null(value) != 0:
            py_decref(load_ptr(seq_slot, 0))
            return null()
        seq = load_ptr(seq_slot, 0)
        if is_tuple != 0:
            py_tuple_set_item(seq, index, value)
        else:
            py_list_append(seq, value)
        if value_owned != 0:
            py_decref(value)
        index = index + 1
    seq = load_ptr(seq_slot, 0)
    return seq


def _static_agg_at(desc, cursor):
    index: int = load_i64(cursor, 0)
    kind: int = _static_agg_header_kind(load_ptr(desc, index * 8))
    count: int = untag_int(load_ptr(desc, (index + 1) * 8))
    store_i64(cursor, 0, index + 2)
    if kind == 2:
        return _static_agg_dict(desc, cursor, count)
    if kind == 4:
        return _static_agg_sequence(desc, cursor, count, 1)
    if kind == 6:
        return _static_agg_sequence(desc, cursor, count, 0)
    return null()


@c_abi_export("py_static_aggregate_build")
def py_static_aggregate_build(desc):
    """Build a nested constant dict/tuple/list from a static descriptor.

    Codegen emits the descriptor as one read-only global holding only tagged
    ints, pooled static str objects and header markers -- no heap pointers --
    plus this single call.  Every level is constructed here, with the
    container under construction held in the same moving-root protocol
    `_dict_rooted_op` uses, so nothing the collector cannot see ever holds a
    live object.  On c_parsetab this replaces ~18 emitted calls per outer
    pair with 16 bytes of data.
    """
    if ptr_is_null(desc) != 0:
        return null()
    if ptr_to_int(load_ptr(desc, 0)) == _STATIC_AGG_ONCE:
        return _static_agg_once(desc)
    cursor = stack_alloc(8)
    store_i64(cursor, 0, 0)
    return _static_agg_at(desc, cursor)


# A descriptor that starts with this marker has the address of a cell after
# it, and then the words of a tuple that nothing in the runtime writes to and no
# program can: every evaluation gives the same object, which the cell holds.
_STATIC_AGG_ONCE = 8


def _static_agg_once(desc):
    cell = load_ptr(desc, 8)
    made: int = atomic_load_i64(cell, 0, "acquire")
    if made == 0:
        cursor = stack_alloc(8)
        store_i64(cursor, 0, 2)
        fresh = _static_agg_at(desc, cursor)
        if ptr_is_null(fresh) != 0:
            return null()
        _static_agg_keep(fresh)
        made = atomic_cas_i64(cell, 0, 0, ptr_to_int(fresh), "acq_rel", "acquire")
        if made == 0:
            return fresh
        # Another thread was first. What this one made stays, unused.
    return int_to_ptr(made)


def _static_agg_keep(made) -> None:
    """Let a new constant tuple and the tuples in it live for good."""
    index: int = 0
    while index < load_i64(made, PYTUPLEOBJECT_LEN_OFFSET):
        item = load_ptr(made, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)
        if is_tagged_int(item) == 0 and load_i32(item, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE:
            _static_agg_keep(item)
        index = index + 1
    pcc_gc_immortalize(made)


@c_abi_export("py_dict_get")
def py_dict_get(d, key):
    if not _ptr_is_dict(d):
        return null()
    if ptr_is_null(key) != 0:
        return null()
    return _dict_find(d, key, 0)


def _dict_find(d, key, missing: int):
    """The value of ``key`` (NEW), or NULL: with a KeyError when ``missing``
    is _DICT_OP_MISSING, and without one when it is 0."""
    kind: int = _dict_fast0_key_kind(key)
    if kind != 0:
        result_slot = stack_alloc(8)
        store_ptr(result_slot, 0, null())
        status: int = -1
        if pcc_gc_counts_alone() != 0:
            status = _dict_value_alone(d, key, kind, _dict_fast0_hash(key, kind), 0, result_slot)
        if status < 0:
            status = _dict_get_gc0_locked(d, key, kind, result_slot)
        if status > 0:
            return load_ptr(result_slot, 0)
        if status == 0:
            if missing != 0:
                _dict_key_needed(key, null(), null())
            return null()
    return _dict_rooted_op(d, key, null(), _DICT_OP_GET + missing, null())


@c_abi_export("py_dict_get_default")
def py_dict_get_default(d, key, default_value):
    v = py_dict_get(d, key)
    if ptr_is_null(v) == 0:
        return v
    if py_err_occurred() != 0:
        return null()
    py_incref(default_value)
    return default_value


@c_abi_export("py_dict_getitem")
def py_dict_getitem(d, key):
    # d[key] subscript: like py_dict_get but raises KeyError (carrying the key)
    # when absent, so try/except can catch it. py_dict_get stays non-raising
    # for dict.get()/setdefault().
    if ptr_is_null(d) != 0 or ptr_is_null(key) != 0:
        if py_err_occurred() == 0:
            _dict_key_needed(key, null(), null())
        return null()
    if not _ptr_is_dict(d):
        return py_obj_subscript(d, key)
    return _dict_find(d, key, _DICT_OP_MISSING)


@c_abi_export("py_dict_fromkeys")
def py_dict_fromkeys(iterable, value):
    # dict.fromkeys(iterable, value): new dict, each element -> value (caller
    # passes None when omitted). Iterator protocol; clears a terminal
    # StopIteration. No break -> use a done flag.
    d = py_dict_new()
    if ptr_is_null(d) != 0:
        return null()
    plain: int = _dict_fromkeys_plain(d, iterable, value)
    if plain != 0:
        if plain < 0:
            py_decref(d)
            return null()
        return d
    it = py_obj_iter(iterable)
    if ptr_is_null(it) != 0:
        py_runtime_error_if_unset(
            cstr("py_obj_iter"),
            cstr("dict.fromkeys could not create an iterator"),
        )
        py_decref(d)
        return null()
    done: int = 0
    while done == 0:
        k = py_obj_iter_next(it)
        if ptr_is_null(k) != 0:
            if py_err_occurred() != 0:
                cur = py_current_exception()
                stop = py_exc_builtin_class(8)  # PY_EXC_STOPITERATION
                if py_exc_matches(cur, stop) != 0:
                    py_clear_exception()
                else:
                    py_decref(it)
                    py_decref(d)
                    return null()
            done = 1
        else:
            py_dict_set(d, k, value)
            if py_err_occurred() != 0:
                py_decref(k)
                py_decref(it)
                py_decref(d)
                return null()
            py_decref(k)
    py_decref(it)
    return d


@c_abi_export("py_dict_take")
def py_dict_take(d, key):
    """Remove ``key`` and return its value, a NEW reference.

    NULL when the key is absent, or with the exception set when its hash or
    an equality raised. The value is the one the entry had when it was
    removed, and only one of several carriers gets it.
    """
    if not _ptr_is_dict(d):
        return null()
    if ptr_is_null(key) != 0:
        return null()
    return _dict_take_key(d, key, 0)


def _dict_take_key(d, key, missing: int):
    """py_dict_take, where ``missing`` is as in _dict_find."""
    kind: int = _dict_fast0_key_kind(key)
    if kind != 0:
        taken = stack_alloc(2 * C_POINTER_SIZE)
        status: int = _dict_take_gc0_locked(d, key, kind, taken)
        if status > 0:
            py_decref(load_ptr(taken, 0))
            return load_ptr(taken, C_POINTER_SIZE)
        if status == 0:
            if missing != 0:
                _dict_key_needed(key, null(), null())
            return null()
    return _dict_rooted_op(d, key, null(), _DICT_OP_POP + missing, null())


@c_abi_export("py_dict_discard")
def py_dict_discard(d, key, value) -> None:
    """Remove ``key`` if its value is the object ``value``, in one step."""
    _dict_rooted_op(d, key, value, _DICT_OP_DELETE, null())


@c_abi_export("py_dict_pop")
def py_dict_pop(d, key):
    if _ptr_is_dict(d) and ptr_is_null(key) == 0:
        return _dict_take_key(d, key, _DICT_OP_MISSING)
    if py_err_occurred() != 0:
        return null()
    if _is_typed_receiver(d) != 0:
        return py_typed_method_call(d, cstr("pop"), 1, key, null())
    _dict_key_needed(key, null(), null())
    return null()


def _dict_take_last_locked(d, taken) -> int:
    """Remove the last entry in one transaction: 1 with its key and value in
    ``taken`` (_dict_take_entry_locked), 0 when the dict is empty."""
    entries = load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET)
    top: int = load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET) - 1
    ix: int = top
    while ix >= 0 and ptr_is_null(load_ptr(entries, ix * DICTENTRY_SIZE + DICTENTRY_KEY_OFFSET)) != 0:
        ix = load_i64(entries, ix * DICTENTRY_SIZE + DICTENTRY_HASH_OFFSET) - 1
    if ix < 0:
        return 0
    _dict_take_entry_locked(d, ix, taken)
    # The next call starts at the top again and steps over all of it.
    store_i64(entries, top * DICTENTRY_SIZE + DICTENTRY_HASH_OFFSET,
              load_i64(entries, ix * DICTENTRY_SIZE + DICTENTRY_HASH_OFFSET))
    return 1


@c_abi_export("py_dict_popitem")
def py_dict_popitem(d):
    # Remove and return the last-inserted (key, value) as a 2-tuple (dicts are
    # insertion-ordered); KeyError if empty. The tuple is allocated first, so
    # a failed allocation loses no entry.
    if not _ptr_is_dict(d):
        if _is_typed_receiver(d) != 0:
            return py_typed_method_call(d, cstr("popitem"), 0, null(), null())
        return null()
    pair = py_tuple_new(2)
    if ptr_is_null(pair) != 0:
        return null()
    taken = stack_alloc(2 * C_POINTER_SIZE)
    graph: int = _dict_set_needs_graph_lock(d)
    _dict_probe_lock(d, graph)
    found: int = _dict_take_last_locked(d, taken)
    _dict_probe_unlock(d, graph)
    if found == 0:
        py_decref(pair)
        py_raise_owned(py_exc_new(4, cstr("popitem(): dictionary is empty")))
        return null()
    # py_tuple_set_item retains: the entry's own references are released.
    py_tuple_set_item(pair, 0, load_ptr(taken, 0))
    py_tuple_set_item(pair, 1, load_ptr(taken, C_POINTER_SIZE))
    py_decref(load_ptr(taken, 0))
    py_decref(load_ptr(taken, C_POINTER_SIZE))
    return pair


@c_abi_export("py_dict_contains")
def py_dict_contains(d, key) -> int:
    if not _ptr_is_dict(d):
        return py_obj_contains(d, key) if _is_typed_receiver(d) != 0 else 0
    if ptr_is_null(key) != 0:
        return 0
    kind: int = _dict_fast0_key_kind(key)
    if kind != 0 and pcc_gc_counts_alone() != 0:
        has: int = _dict_has_alone(d, key, kind, _dict_fast0_hash(key, kind))
        if has >= 0:
            return has
    value = py_dict_get(d, key)
    if ptr_is_null(value) != 0:
        return 0
    py_decref(value)
    return 1


@c_abi_export("py_dict_del")
def py_dict_del(d, key) -> int:
    if not _ptr_is_dict(d):
        return -1
    if ptr_is_null(key) != 0:
        return -1
    return _dict_del_key(d, key, 0)


@c_abi_export("py_dict_delitem")
def py_dict_delitem(d, key) -> int:
    """``del d[key]`` of a dict: 0, or -1 with the exception."""
    return _dict_del_key(d, key, _DICT_OP_MISSING)


def _dict_del_key(d, key, missing: int) -> int:
    """0 when ``key`` was there, else -1, where ``missing`` is as in _dict_find."""
    kind: int = _dict_fast0_key_kind(key)
    if kind != 0:
        taken = stack_alloc(2 * C_POINTER_SIZE)
        removed: int = _dict_take_gc0_locked(d, key, kind, taken)
        if removed > 0:
            py_decref(load_ptr(taken, 0))
            py_decref(load_ptr(taken, C_POINTER_SIZE))
            return 0
        if removed == 0:
            if missing != 0:
                _dict_key_needed(key, null(), null())
            return -1
    status = stack_alloc(8)
    store_i64(status, 0, 0)
    _dict_rooted_op(d, key, null(), _DICT_OP_DELETE + missing, status)
    if load_i64(status, 0) != 0:
        return 0
    return -1


def _dict_release_entries(entries, count: int) -> None:
    """Release the references of ``count`` entries no dict has any more."""
    i: int = 0
    while i < count:
        entry = ptr_add(entries, i * DICTENTRY_SIZE)
        key = load_ptr(entry, DICTENTRY_KEY_OFFSET)
        if ptr_is_null(key) == 0:
            value = load_ptr(entry, DICTENTRY_VALUE_OFFSET)
            py_decref(key)
            py_decref(value)
        i = i + 1


# A dict up to this size is cleared in place.
_DICT_CLEAR_SMALL_CAPACITY = 8


def _dict_clear_small_locked(d, taken) -> int:
    """Empty a small dict in its own tables and move its entries to
    ``taken``. Returns how many there are, or -1 for a larger dict."""
    capacity: int = load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET)
    if capacity > _DICT_CLEAR_SMALL_CAPACITY:
        return -1
    if capacity == _DICT_NO_TABLES:
        return 0
    used: int = load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)
    entries = load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET)
    indices = load_ptr(d, PYDICTOBJECT_INDICES_OFFSET)
    i: int = 0
    while i < used:
        offset: int = i * DICTENTRY_SIZE
        store_ptr(taken, offset + DICTENTRY_KEY_OFFSET, load_ptr(entries, offset + DICTENTRY_KEY_OFFSET))
        store_ptr(taken, offset + DICTENTRY_VALUE_OFFSET, load_ptr(entries, offset + DICTENTRY_VALUE_OFFSET))
        i = i + 1
    i = 0
    while i < capacity:
        store_i64(indices, i * 8, -1)
        i = i + 1
    # The entries will be used again: these are other tables now.
    store_i64(indices, capacity * 8, load_i64(indices, capacity * 8) + 1)
    store_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET, 0)
    store_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET, 0)
    return used


@c_abi_export("py_dict_clear")
def py_dict_clear(d) -> None:
    # The entries leave the dict in one transaction and are released after
    # it: a finalizer, like every other carrier, finds the dict empty and may
    # fill it again.
    if not _ptr_is_dict(d):
        if _is_typed_receiver(d) != 0:
            py_typed_method_run(d, cstr("clear"), 0, null(), null())
        return
    taken = stack_alloc(_DICT_CLEAR_SMALL_CAPACITY * DICTENTRY_SIZE)
    graph: int = _dict_set_needs_graph_lock(d)
    _dict_probe_lock(d, graph)
    count: int = _dict_clear_small_locked(d, taken)
    capacity: int = load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET)
    used: int = load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)
    _dict_probe_unlock(d, graph)
    if count >= 0:
        _dict_release_entries(taken, count)
        return
    if used == 0:
        return
    # Empty tables take the place of the old ones.
    indices = _alloc_tables(capacity, 0)
    if ptr_is_null(indices) != 0:
        py_raise_owned(py_exc_new(19, cstr("dictionary entry storage allocation failed")))
        return
    _dict_graph_table_lock(d)
    old_indices = load_ptr(d, PYDICTOBJECT_INDICES_OFFSET)
    old_entries = load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET)
    old_used: int = load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)
    old_capacity: int = load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET)
    store_i64(indices, capacity * 8, load_i64(old_indices, old_capacity * 8) + 1)
    store_ptr(d, PYDICTOBJECT_INDICES_OFFSET, indices)
    store_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET, _tables_entries(indices, capacity))
    store_i64(d, PYDICTOBJECT_CAPACITY_OFFSET, capacity)
    store_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET, 0)
    store_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET, 0)
    _dict_graph_table_unlock(d)
    _dict_release_entries(old_entries, old_used)
    free(old_indices)


@c_abi_export("py_dict_len")
def py_dict_len(d) -> int:
    if not _ptr_is_dict(d):
        return 0
    return load_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET)


@c_abi_export("py_dict_entries_used")
def py_dict_entries_used(d) -> int:
    if not _ptr_is_dict(d):
        return 0
    return load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)


@c_abi_export("py_dict_entry_key_at")
def py_dict_entry_key_at(d, i: int):
    if not _ptr_is_dict(d):
        return null()
    if i < 0:
        return null()
    entries_used: int = load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)
    if i >= entries_used:
        return null()
    entries = load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET)
    k = _entry_key(d, entries, i * DICTENTRY_SIZE)
    if ptr_is_null(k) == 0:
        py_incref(k)
    return k


@c_abi_export("py_dict_entry_value_at")
def py_dict_entry_value_at(d, i: int):
    if not _ptr_is_dict(d):
        return null()
    if i < 0:
        return null()
    entries_used: int = load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)
    if i >= entries_used:
        return null()
    entries = load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET)
    off: int = i * DICTENTRY_SIZE
    k = _entry_key(d, entries, off)
    if ptr_is_null(k) != 0:
        return null()
    v = _entry_value(d, entries, off)
    if ptr_is_null(v) == 0:
        py_incref(v)
    return v


@c_abi_export("py_dict_entry_step")
def py_dict_entry_step(d, position: int, step: int, key_slot, value_slot) -> int:
    """The first entry in use from ``position`` on, going ``step`` (1 or -1).

    Stores its key and value, each a NEW reference, in the slots that are not
    NULL, and answers its position, or -1 past the last one. The entry is
    found and retained in one transaction, so a concurrent store or resize
    cannot free what it reads.
    """
    if not _ptr_is_dict(d):
        return -1
    status: int = 1
    _dict_read_lock(d)
    used: int = load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)
    if step < 0 and position >= used:
        position = used - 1
    entry = null()
    searching: int = 1
    while searching != 0:
        if position < 0 or position >= used:
            searching = 0
            status = -1
        else:
            entry = ptr_add(load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET), position * DICTENTRY_SIZE)
            if ptr_is_null(load_ptr(entry, DICTENTRY_KEY_OFFSET)) == 0:
                searching = 0
            else:
                position = position + step
    if status > 0:
        if _dict_gc0_admitted_locked() == 0:
            status = 0
        else:
            if ptr_is_null(key_slot) == 0:
                if pcc_gc_try_init_ptr_locked(key_slot, ptr_add(entry, DICTENTRY_KEY_OFFSET)) == 0:
                    store_ptr(key_slot, 0, null())
                    status = 0
            if status > 0 and ptr_is_null(value_slot) == 0:
                if pcc_gc_try_init_ptr_locked(value_slot, ptr_add(entry, DICTENTRY_VALUE_OFFSET)) == 0:
                    store_ptr(value_slot, 0, null())
                    status = 0
    _dict_read_unlock(d)
    if status > 0:
        return position
    if status < 0:
        return -1
    # A read the transaction does not admit takes the general readers.
    if ptr_is_null(key_slot) == 0:
        if ptr_is_null(load_ptr(key_slot, 0)) == 0:
            py_decref(load_ptr(key_slot, 0))
        store_ptr(key_slot, 0, py_dict_entry_key_at(d, position))
    if ptr_is_null(value_slot) == 0:
        store_ptr(value_slot, 0, py_dict_entry_value_at(d, position))
    return position


@c_abi_export("py_dict_keys")
def py_dict_keys(d):
    return _dict_materialize_raw(d, _DICT_MATERIALIZE_KEYS)


@c_abi_export("py_dict_values")
def py_dict_values(d):
    return _dict_materialize_raw(d, _DICT_MATERIALIZE_VALUES)


@c_abi_export("py_dict_items")
def py_dict_items(d):
    return _dict_materialize_raw(d, _DICT_MATERIALIZE_ITEMS)


@c_abi_export("py_dict_update")
def py_dict_update(dst, src) -> None:
    # Legacy raw entry, retaining its existing borrowed-root admission. Slot
    # callers never use this adapter; raw callers must keep their operands
    # stable through admission. Both routes share the update implementation.
    if _is_typed_receiver(dst) != 0:
        py_typed_method_run(dst, cstr("update"), 1, src, null())
        return
    dst_slot = stack_alloc(C_POINTER_SIZE)
    src_slot = stack_alloc(C_POINTER_SIZE)
    store_ptr(dst_slot, 0, dst)
    store_ptr(src_slot, 0, src)
    _dict_slot_update_bound(dst_slot, src_slot, 1, 0)


# Authoritative slot entries. Raw APIs below remain compatibility boundaries;
# callers which already own roots must use these entries instead of publishing
# another raw copy in a callee. Scratch owners are registered while empty.
pcc_gc_root_copy_borrowed_lease = extern("pcc_gc_root_copy_borrowed_lease", (c_ptr, c_ptr), c_int64)
pcc_gc_root_move = extern("pcc_gc_root_move", (c_ptr, c_ptr), c_int64)
pcc_gc_root_copy_lease = extern("pcc_gc_root_copy_lease", (c_ptr, c_ptr), c_int64)
pcc_gc_root_copy_lease_prepare_locked = extern("pcc_gc_root_copy_lease_prepare_locked", (c_ptr, c_ptr, c_int64, c_ptr), c_int64)
pcc_gc_root_copy_owned_prepare_locked = extern("pcc_gc_root_copy_owned_prepare_locked", (c_ptr, c_ptr, c_ptr), c_int64)
pcc_gc_store_root_plan_finish = extern("pcc_gc_store_root_plan_finish", (c_ptr,), c_void)
py_list_append_from_slots = extern("py_list_append_from_slots", (c_ptr, c_ptr, c_int64), c_void)
pcc_gc_root_copy_lease_finish = extern("pcc_gc_root_copy_lease_finish", (c_ptr,), c_void)
pcc_gc_foreign_lease_acquire = extern("pcc_gc_foreign_lease_acquire", (c_ptr,), c_int64)
pcc_gc_foreign_lease_release = extern("pcc_gc_foreign_lease_release", (c_ptr, c_int64), c_int64)
pcc_gc_resolve_root_slot_unlocked = extern("pcc_gc_resolve_root_slot_unlocked", (c_ptr, c_int64), c_ptr)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
py_inherited_operand = extern("py_inherited_operand", (c_ptr, c_ptr, c_int64), c_ptr)
py_obj_call_slots = extern("py_obj_call_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)


pcc_gc_register_continuation_root_node = extern(
    "pcc_gc_register_continuation_root_node", (c_ptr, c_ptr), c_ptr
)
pcc_gc_unregister_continuation_root_node = extern(
    "pcc_gc_unregister_continuation_root_node", (c_ptr,), c_void
)


def _dict_slot_open(slots, tokens, handles, width: int) -> int:
    # Root-group state in handles: an owning map in word 0, the checked node
    # in word 1. Both live until close; registration always sees empty roots.
    # The existing mapped-root visitor covers all collectors, including GC0
    # with optional compiler-frame registration disabled.
    memset(slots, 0, width * C_POINTER_SIZE)
    memset(tokens, 0, width * C_POINTER_SIZE)
    memset(handles, 0, 2 * C_POINTER_SIZE)
    store_i32(handles, 0, width)
    node = pcc_gc_register_continuation_root_node(handles, slots)
    if ptr_is_null(node) != 0:
        return 0
    store_ptr(handles, C_POINTER_SIZE, node)
    return width


def _dict_slot_error(message) -> int:
    py_runtime_error_if_unset(cstr("dictionary slot operation"), message)
    return -1


def _dict_slot_copy(slots, tokens, index: int, source) -> int:
    if ptr_is_null(source) != 0:
        return _dict_slot_error(cstr("dictionary operation requires an authoritative source slot"))
    token: int = pcc_gc_root_copy_lease(ptr_add(slots, index * C_POINTER_SIZE), source)
    if token < 0:
        return _dict_slot_error(cstr("dictionary source root transfer failed"))
    store_i64(tokens, index * C_POINTER_SIZE, token)
    return 0


def _dict_slot_adopt(slots, tokens, index: int) -> int:
    slot = ptr_add(slots, index * C_POINTER_SIZE)
    if ptr_is_null(load_ptr(slot, 0)) != 0:
        return _dict_slot_error(cstr("dictionary callback returned NULL without an exception"))
    token: int = pcc_gc_foreign_lease_acquire(slot)
    if token < 0:
        return _dict_slot_error(cstr("dictionary result lease failed"))
    store_i64(tokens, index * C_POINTER_SIZE, token)
    if py_err_occurred() != 0:
        return -1
    return 0


def _dict_slot_drop(slots, tokens, index: int) -> None:
    slot = ptr_add(slots, index * C_POINTER_SIZE)
    if pcc_gc_foreign_lease_release(slot, load_i64(tokens, index * C_POINTER_SIZE)) != 0:
        pcc_platform_abort()
        return
    store_i64(tokens, index * C_POINTER_SIZE, 0)
    pcc_gc_store_root(slot, null())


def _dict_slot_close(slots, tokens, handles, count: int, suspended: int, width: int) -> None:
    last: int = width - 1
    if suspended != 0:
        py_tls_exc_swap_slot(ptr_add(slots, last * C_POINTER_SIZE))
    index: int = last - 1
    while index > 0:
        _dict_slot_drop(slots, tokens, index)
        index = index - 1
    if suspended != 0:
        py_clear_exception()
        if ptr_is_null(load_ptr(slots, last * C_POINTER_SIZE)) == 0:
            pcc_gc_store_root(slots, null())
            py_clear_exception()
            py_tls_exc_swap_slot(ptr_add(slots, last * C_POINTER_SIZE))
        else:
            py_tls_exc_swap_slot(slots)
    if count != 0:
        node = load_ptr(handles, C_POINTER_SIZE)
        store_ptr(handles, C_POINTER_SIZE, null())
        pcc_gc_unregister_continuation_root_node(node)


# Read-only lookup shares the checked probe and copied-result owner.
_DICT_SLOT_GET_ONLY = 2
# Get/set frame: 0 caller's exception, 1 dict, 2 key, 3 value, 4 probed
# candidate key, 5 result, 6 the operation's exception.
_DICT_SLOT_SET_COUNT = 7


def _dict_slot_set_core(slots, tokens, known_hash: int, hash_value: int, keep_existing: int, namespace_commit_context: int = 0) -> int:
    # 1 destination, 2 key, 3 value, 4 collision candidate. All four own
    # independently counted address leases whenever nonempty.
    if not _ptr_is_dict(load_ptr(slots, C_POINTER_SIZE)):
        py_raise_owned(py_exc_new(3, cstr("dictionary destination must be a dict")))
        return -1
    if ptr_is_null(load_ptr(slots, 2 * C_POINTER_SIZE)) != 0:
        return _dict_slot_error(cstr("dictionary key is NULL"))
    if known_hash == 0:
        hash_value = py_obj_hash(load_ptr(slots, 2 * C_POINTER_SIZE))
        if py_err_occurred() != 0:
            py_hash_key_error(load_ptr(slots, 2 * C_POINTER_SIZE), 1)
    if py_err_occurred() != 0:
        return -1
    plan = stack_alloc(256)
    write_plan = stack_alloc(256)
    while True:
        owner = load_ptr(slots, C_POINTER_SIZE)
        _dict_graph_table_lock(owner)
        capacity: int = load_i64(owner, PYDICTOBJECT_CAPACITY_OFFSET)
        entries = load_ptr(owner, PYDICTOBJECT_ENTRIES_OFFSET)
        indices = load_ptr(owner, PYDICTOBJECT_INDICES_OFFSET)
        used: int = load_i64(owner, PYDICTOBJECT_ENTRIES_USED_OFFSET)
        generation: int = 0
        if capacity > 0:
            generation = load_i64(indices, capacity * 8)
        _dict_graph_table_unlock(owner)
        if capacity <= 0:
            return _dict_slot_error(cstr("dictionary has no hash table"))
        mask: int = capacity - 1
        perturb: int = hash_value
        bucket: int = hash_value & mask
        tombstone: int = -1
        restart: int = 0
        probes: int = 0
        while probes < capacity + 16 and restart == 0:
            prepared: int = 0
            token: int = 0
            entry: int = -3
            owner = load_ptr(slots, C_POINTER_SIZE)
            _dict_graph_table_lock(owner)
            if (_dict_same_tables_locked(owner, indices, capacity, generation) == 0
                or load_i64(owner, PYDICTOBJECT_ENTRIES_USED_OFFSET) != used):
                restart = 1
            else:
                entry = load_i64(indices, bucket * 8)
                if entry >= 0 and entry < used:
                    offset: int = entry * DICTENTRY_SIZE
                    if load_i64(entries, offset + DICTENTRY_HASH_OFFSET) == hash_value:
                        token = pcc_gc_root_copy_lease_prepare_locked(
                            ptr_add(slots, 4 * C_POINTER_SIZE),
                            ptr_add(entries, offset + DICTENTRY_KEY_OFFSET), 0, plan)
                        prepared = 1
                        if token >= 0:
                            store_i64(tokens, 4 * C_POINTER_SIZE, token)
            _dict_graph_table_unlock(owner)
            if prepared != 0:
                pcc_gc_root_copy_lease_finish(plan)
                if token < 0:
                    return _dict_slot_error(cstr("dictionary candidate root transfer failed"))
            if restart != 0:
                break
            if entry == -1:
                if keep_existing == _DICT_SLOT_GET_ONLY:
                    return _dict_slot_copy(slots, tokens, 5, ptr_add(slots, 3 * C_POINTER_SIZE))
                if used >= capacity:
                    if _maybe_grow(load_ptr(slots, C_POINTER_SIZE)) != 0:
                        py_raise_owned(py_exc_new(19, cstr("dictionary entry storage allocation failed")))
                        return -1
                    restart = 1
                    break
                target: int = bucket if tombstone < 0 else tombstone
                inserted: int = _dict_insert_rooted_slot(
                    ptr_add(slots, C_POINTER_SIZE), null(),
                    ptr_add(slots, 2 * C_POINTER_SIZE), null(),
                    ptr_add(slots, 3 * C_POINTER_SIZE), null(),
                    indices, entries, capacity, generation, used, target, hash_value, namespace_commit_context)
                if inserted < 0:
                    return -2
                if inserted > 0:
                    if py_err_occurred() != 0:
                        return -1
                    if keep_existing != 0:
                        return _dict_slot_copy(slots, tokens, 5, ptr_add(slots, 3 * C_POINTER_SIZE))
                    return 0
                restart = 1
            elif entry == -2:
                if tombstone < 0:
                    tombstone = bucket
            elif prepared != 0:
                equal: int = py_obj_eq(load_ptr(slots, 4 * C_POINTER_SIZE), load_ptr(slots, 2 * C_POINTER_SIZE))
                if py_err_occurred() != 0:
                    return -1
                pcc_gc_store_ptr_plan_init(write_plan, load_ptr(slots, C_POINTER_SIZE), pcc_gc_backend())
                copied: int = 0
                committed: int = 0
                owner = load_ptr(slots, C_POINTER_SIZE)
                _dict_graph_table_lock(owner)
                namespace_valid: int = 1
                if namespace_commit_context != 0:
                    namespace_valid = py_class_namespace_validate_locked(int_to_ptr(namespace_commit_context), owner)
                if namespace_valid == 0:
                    committed = -2
                elif (_dict_same_tables_locked(owner, indices, capacity, generation) == 0
                    or load_i64(indices, bucket * 8) != entry):
                    restart = 1
                elif ptr_eq(pcc_gc_resolve_root_slot_unlocked(
                    ptr_add(entries, entry * DICTENTRY_SIZE + DICTENTRY_KEY_OFFSET), 0),
                    load_ptr(slots, 4 * C_POINTER_SIZE)) == 0:
                    restart = 1
                elif equal != 0:
                    if keep_existing != 0:
                        result_token: int = pcc_gc_root_copy_lease_prepare_locked(
                            ptr_add(slots, 5 * C_POINTER_SIZE),
                            ptr_add(entries, entry * DICTENTRY_SIZE + DICTENTRY_VALUE_OFFSET), 0, write_plan)
                        copied = 1
                        if result_token >= 0:
                            store_i64(tokens, 5 * C_POINTER_SIZE, result_token)
                            committed = 1
                    else:
                        committed = pcc_gc_store_ptr_plan_commit_locked(write_plan, owner,
                            ptr_add(entries, entry * DICTENTRY_SIZE + DICTENTRY_VALUE_OFFSET),
                            load_ptr(slots, 3 * C_POINTER_SIZE))
                    if committed == 0:
                        restart = 1
                if committed > 0 and keep_existing == 0 and namespace_commit_context != 0:
                    py_class_namespace_commit_locked(int_to_ptr(namespace_commit_context), owner)
                _dict_graph_table_unlock(owner)
                if copied != 0:
                    pcc_gc_root_copy_lease_finish(write_plan)
                else:
                    pcc_gc_store_ptr_plan_finish(write_plan)
                _dict_slot_drop(slots, tokens, 4)
                if committed < 0:
                    return -2
                if copied != 0 and committed == 0:
                    return _dict_slot_error(cstr("dictionary existing value transfer failed"))
                if committed != 0:
                    return -1 if py_err_occurred() != 0 else 0
            perturb = _perturb_shift5(perturb)
            bucket = (bucket * 5 + perturb + 1) & mask
            probes = probes + 1
        if restart == 0:
            if keep_existing == _DICT_SLOT_GET_ONLY:
                return _dict_slot_copy(slots, tokens, 5, ptr_add(slots, 3 * C_POINTER_SIZE))
            if used >= capacity:
                if _maybe_grow(load_ptr(slots, C_POINTER_SIZE)) != 0:
                    py_raise_owned(py_exc_new(19, cstr("dictionary entry storage allocation failed")))
                    return -1
            else:
                return _dict_slot_error(cstr("dictionary probe found no insertion slot"))
    return -1


def _dict_slot_set_bound(dict_slot, key_slot, value_slot, known_hash: int, hash_value: int, keep_existing: int, result_slot, namespace_commit_context: int = 0) -> int:
    slots = stack_alloc(_DICT_SLOT_SET_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_DICT_SLOT_SET_COUNT * C_POINTER_SIZE)
    handles = stack_alloc(_DICT_SLOT_SET_COUNT * C_POINTER_SIZE)
    count: int = _dict_slot_open(slots, tokens, handles, _DICT_SLOT_SET_COUNT)
    suspended: int = 0
    status: int = -1
    if count == _DICT_SLOT_SET_COUNT:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _dict_slot_copy(slots, tokens, 1, dict_slot)
        if status == 0:
            status = _dict_slot_copy(slots, tokens, 2, key_slot)
        if status == 0:
            status = _dict_slot_copy(slots, tokens, 3, value_slot)
        if status == 0:
            status = _dict_slot_set_core(slots, tokens, known_hash, hash_value, keep_existing, namespace_commit_context)
        if status == 0 and keep_existing != 0:
            status = pcc_gc_root_move(result_slot, ptr_add(slots, 5 * C_POINTER_SIZE))
            if status == 0:
                token: int = load_i64(tokens, 5 * C_POINTER_SIZE)
                store_i64(tokens, 5 * C_POINTER_SIZE, 0)
                if pcc_gc_foreign_lease_release(result_slot, token) != 0:
                    pcc_platform_abort()
                    status = -1
    if status != 0 and status != -2:
        _dict_slot_error(cstr("dictionary set failed without an exception"))
    _dict_slot_close(slots, tokens, handles, count, suspended, _DICT_SLOT_SET_COUNT)
    return status


def _dict_hashed_slots_done(d, key, default_slot, result_slot, keep_existing: int, hash_val: int) -> int:
    """Whether one transaction gave the value or the default to ``result_slot``."""
    if keep_existing == _DICT_SLOT_GET_ONLY:
        return 1 if _dict_get_default_gc0_locked(d, key, _KEY_HASHED, default_slot, result_slot, hash_val) > 0 else 0
    return _dict_set_gc0_locked(d, key, load_ptr(default_slot, 0), _KEY_HASHED, result_slot, hash_val)


def _dict_hashed_slots(dict_slot, key_slot, default_slot, result_slot, keep_existing: int) -> int:
    """py_dict_get_default_slots, or py_dict_setdefault_slots, of an exact
    dict for a key that is neither a str nor a small int.

    The hash can run code of the program, which can give other values to the
    variables that the slots are, so the operands get owners of their own
    first. After the hash one transaction does the rest, unless code of the
    program must compare two keys.
    """
    known_hash = stack_alloc(8)
    if py_obj_plain_hash(load_ptr(key_slot, 0), known_hash) != 0:
        if _dict_hashed_slots_done(
                load_ptr(dict_slot, 0), load_ptr(key_slot, 0), default_slot, result_slot, keep_existing,
                load_i64(known_hash, 0)) != 0:
            return 0
        return _dict_slot_set_bound(
            dict_slot, key_slot, default_slot, 1, load_i64(known_hash, 0), keep_existing, result_slot)
    if py_err_occurred() != 0:
        return _dict_slot_set_bound(dict_slot, key_slot, default_slot, 0, 0, keep_existing, result_slot)
    owned = stack_alloc(3 * C_POINTER_SIZE)
    key = load_ptr(key_slot, 0)
    d = load_ptr(dict_slot, 0)
    default_value = load_ptr(default_slot, 0)
    store_ptr(owned, 0, d)
    store_ptr(owned, C_POINTER_SIZE, key)
    store_ptr(owned, 2 * C_POINTER_SIZE, default_value)
    py_incref(d)
    py_incref(key)
    py_incref(default_value)
    status: int = 0
    hash_val: int = py_obj_hash(key)
    if py_err_occurred() != 0:
        py_hash_key_error(key, 1)
        status = -1
    elif _dict_hashed_slots_done(
            d, key, ptr_add(owned, 2 * C_POINTER_SIZE), result_slot, keep_existing, hash_val) == 0:
        status = _dict_slot_set_bound(
            owned, ptr_add(owned, C_POINTER_SIZE), ptr_add(owned, 2 * C_POINTER_SIZE),
            1, hash_val, keep_existing, result_slot)
    py_decref(default_value)
    py_decref(key)
    py_decref(d)
    return status


@c_abi_export("py_dict_get_default_slots")
def py_dict_get_default_slots(dict_slot, key_slot, default_slot, result_slot) -> int:
    """Copy the found value/default into the caller's empty registered owner.

    Get-only mode never inserts, replaces, grows or notifies namespace writers.
    The legacy set/setdefault namespace context and -2 retry paths are unchanged.
    """
    # For a str or tagged-int key the GC0 probe runs no Python code and
    # nothing moves, so the scratch root frame, the leases and the exception
    # swap of the transaction below protect nothing: publish the found value
    # or the default into the empty result owner directly. On the threaded
    # runtime (py_incref's fast gate closed) the probe and the retain are one
    # transaction under the dict's read lock (_dict_get_default_gc0_locked).
    # With one thread on backend 0 and no runtime log they need no lock. A
    # probe that needs __eq__, a dict that is not exact, or a state the
    # locked lookup does not admit takes the rooted transaction.
    if (
        ptr_is_null(dict_slot) == 0 and ptr_is_null(key_slot) == 0
        and ptr_is_null(default_slot) == 0 and ptr_is_null(result_slot) == 0
        and ptr_is_null(load_ptr(result_slot, 0)) != 0
    ):
        fast_dict = load_ptr(dict_slot, 0)
        fast_key = load_ptr(key_slot, 0)
        kind: int = 0
        if (
            ptr_is_null(fast_key) == 0
            and ptr_is_null(fast_dict) == 0
            and is_tagged_int(fast_dict) == 0
            and load_i32(fast_dict, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_DICT
        ):
            kind = _dict_fast0_key_kind(fast_key)
            if kind == 0:
                return _dict_hashed_slots(dict_slot, key_slot, default_slot, result_slot, _DICT_SLOT_GET_ONLY)
        if kind != 0 and load_i32(global_addr("pcc_gc_refcount_fast"), 0) == 0:
            if _dict_get_default_gc0_locked(fast_dict, fast_key, kind, default_slot, result_slot) > 0:
                return 0
        elif kind != 0 and load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) == 0:
            insert_slot = stack_alloc(8)
            ix: int = _dict_probe_fast0(
                fast_dict, fast_key, kind, _dict_fast0_hash(fast_key, kind), insert_slot, 0
            )
            fast_value = null()
            decided: int = 0
            if ix >= 0:
                entries = load_ptr(fast_dict, PYDICTOBJECT_ENTRIES_OFFSET)
                fast_value = load_ptr(entries, ix * DICTENTRY_SIZE + DICTENTRY_VALUE_OFFSET)
                if ptr_is_null(fast_value) == 0:
                    decided = 1
            elif ix == -1:
                fast_value = load_ptr(default_slot, 0)
                decided = 1
            if decided != 0:
                py_incref(fast_value)
                store_ptr(result_slot, 0, fast_value)
                return 0
    return _dict_slot_set_bound(
        dict_slot, key_slot, default_slot, 0, 0, _DICT_SLOT_GET_ONLY, result_slot,
    )


@c_abi_export("py_dict_set_slots")
def py_dict_set_slots(dict_slot, key_slot, value_slot) -> int:
    return _dict_slot_set_bound(dict_slot, key_slot, value_slot, 0, 0, 0, null())


@c_abi_export("py_dict_namespace_set_slots")
def py_dict_namespace_set_slots(dict_slot, key_slot, value_slot, commit_context) -> int:
    """Internal class writer: sources own leases; context is raw stack data.

    The fixed notification runs only after a successful insertion/replacement,
    inside that commit's graph transaction and before displaced-owner disposal.
    """
    return _dict_slot_set_bound(
        dict_slot, key_slot, value_slot, 0, 0, 0, null(), ptr_to_int(commit_context),
    )


@c_abi_export("py_dict_namespace_del_slots")
def py_dict_namespace_del_slots(dict_slot, key_slot, commit_context) -> int:
    # Caller holds counted leases for these actual owning input slots. There
    # is no NEW result in delete mode to cross the legacy probe's cleanup.
    status = stack_alloc(C_POINTER_SIZE)
    store_i64(status, 0, 0)
    _dict_rooted_op(
        load_ptr(dict_slot, 0), load_ptr(key_slot, 0), null(), _DICT_OP_DELETE, status,
        ptr_to_int(commit_context),
    )
    if py_err_occurred() != 0:
        return -1
    if load_i64(status, 0) == -2:
        return -2
    if load_i64(status, 0) == 0:
        return 1
    return 0


def _dict_slot_next(slots, tokens, iterator_index: int, output_index: int) -> int:
    # 1 item, 0 exhausted, -1 failed.
    store_ptr(slots, output_index * C_POINTER_SIZE,
              py_obj_iter_next(load_ptr(slots, iterator_index * C_POINTER_SIZE)))
    if ptr_is_null(load_ptr(slots, output_index * C_POINTER_SIZE)) == 0:
        return 1 if _dict_slot_adopt(slots, tokens, output_index) == 0 else -1
    if py_err_occurred() != 0:
        if py_exc_matches(py_current_exception(), py_exc_builtin_class(8)) != 0:
            py_clear_exception()
            return 0
        return -1
    return 0


def _dict_decimal_append(buf, pos: int, value: int) -> int:
    digits = stack_alloc(24)
    count: int = 0
    while count == 0 or value > 0:
        quotient: int = unsigned_div_i64(value, 10)
        store_i8(digits, 23 - count, 48 + value - quotient * 10)
        value = quotient
        count = count + 1
    while count > 0:
        store_i8(buf, pos, load_i8(digits, 24 - count))
        pos = pos + 1
        count = count - 1
    return pos


def _dict_text_append(buf, pos: int, text) -> int:
    index: int = 0
    while load_i8(text, index) != 0:
        store_i8(buf, pos, load_i8(text, index))
        pos = pos + 1
        index = index + 1
    return pos


def _dict_note_sequence_element(error, element: int) -> None:
    """Add CPython's note about sequence element ``element`` to ``error``.
    No exception is set when this is called."""
    buf = stack_alloc(128)
    pos: int = _dict_text_append(buf, 0, cstr("Cannot convert dictionary update sequence element #"))
    pos = _dict_decimal_append(buf, pos, element)
    pos = _dict_text_append(buf, pos, cstr(" to a sequence"))
    note = py_str_new(buf, pos)
    notes = py_obj_getattr(error, cstr("__notes__"))
    fresh: int = 0
    if ptr_is_null(notes) != 0:
        py_clear_exception()
        notes = py_list_new(0)
        fresh = 1
    if ptr_is_null(notes) == 0 and ptr_is_null(note) == 0 and load_i32(notes, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_LIST:
        py_list_append(notes, note)
        if fresh != 0:
            py_obj_setattr(error, cstr("__notes__"), notes)
    py_decref(note)
    py_decref(notes)


def _dict_raise_sequence_element(element: int, length: int) -> int:
    """CPython's dict_merge_from_seq2 errors for sequence element ``element``.

    A negative ``length`` is an element that is not iterable: a TypeError
    with a note that tells which one.
    """
    if length < 0:
        error = py_exc_new(3, cstr("object is not iterable"))  # TypeError
        if ptr_is_null(error) == 0:
            _dict_note_sequence_element(error, element)
            py_raise_owned(error)
        return -1
    buf = stack_alloc(128)
    pos: int = 0
    pos = _dict_text_append(buf, pos, cstr("dictionary update sequence element #"))
    pos = _dict_decimal_append(buf, pos, element)
    pos = _dict_text_append(buf, pos, cstr(" has length "))
    pos = _dict_decimal_append(buf, pos, length)
    pos = _dict_text_append(buf, pos, cstr("; 2 is required"))
    store_i8(buf, pos, 0)
    py_raise_owned(py_exc_new(2, buf))  # ValueError
    return -1


def _dict_slot_plain_pair(slots, pair) -> int:
    """The length of a list or tuple, whose two items the empty slots 5 and 6
    then own; -1 for any other object. The caller keeps ``pair`` alive."""
    if is_tagged_int(pair) != 0:
        return -1
    tag: int = load_i32(pair, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    length: int = -1
    if tag == PY_TYPE_TUPLE:
        length = load_i64(pair, PYTUPLEOBJECT_LEN_OFFSET)
        if length == 2:
            pcc_gc_share_run(ptr_add(pair, PYTUPLEOBJECT_ITEMS_OFFSET), 2, 1, ptr_add(slots, 5 * C_POINTER_SIZE))
    elif tag == PY_TYPE_LIST:
        pcc_list_lock(pair)
        length = load_i64(pair, PYLISTOBJECT_LENGTH_OFFSET)
        if length == 2:
            pcc_gc_share_run(load_ptr(pair, PYLISTOBJECT_ITEMS_OFFSET), 2, 1, ptr_add(slots, 5 * C_POINTER_SIZE))
        pcc_list_unlock(pair)
    return length


def _dict_store_pair(d, pair) -> int:
    """d[pair[0]] = pair[1] for a tuple of two whose key is a small int or a
    str: 1, or 0 with nothing done. The caller keeps ``pair`` alive, and its
    items never change."""
    if (is_tagged_int(pair) != 0 or load_i32(pair, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE
            or load_i64(pair, PYTUPLEOBJECT_LEN_OFFSET) != 2):
        return 0
    key = load_ptr(pair, PYTUPLEOBJECT_ITEMS_OFFSET)
    kind: int = _dict_fast0_key_kind(key)
    if kind == 0:
        return 0
    return _dict_set_gc0_locked(d, key, load_ptr(pair, PYTUPLEOBJECT_ITEMS_OFFSET + C_POINTER_SIZE), kind, null())


def _dict_source_has_no_keys(source) -> int:
    """1 for a builtin iterable that has no attribute ``keys``."""
    if is_tagged_int(source) != 0:
        return 0
    tag: int = load_i32(source, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE or tag == PY_TYPE_ITER or tag == PY_TYPE_GEN:
        return 1
    return 1 if py_iter_adapter_kind(source) >= 0 else 0


def _dict_slot_pair(slots, tokens, element: int) -> int:
    # CPython takes the items of a list or tuple as they are.
    length: int = _dict_slot_plain_pair(slots, load_ptr(slots, 8 * C_POINTER_SIZE))
    if length == 2:
        if _dict_slot_adopt(slots, tokens, 5) != 0:
            return -1
        return _dict_slot_adopt(slots, tokens, 6)
    if length >= 0:
        return _dict_raise_sequence_element(element, length)
    # Keep every yielded object until conversion completes, including third
    # and later values. Early decref can run a finalizer while the iterator
    # is still producing values and change its behavior or exception.
    store_ptr(slots, 13 * C_POINTER_SIZE, py_list_new(0))
    if _dict_slot_adopt(slots, tokens, 13) != 0:
        return -1
    store_ptr(slots, 11 * C_POINTER_SIZE, py_obj_iter(load_ptr(slots, 8 * C_POINTER_SIZE)))
    if (ptr_is_null(load_ptr(slots, 11 * C_POINTER_SIZE)) != 0 and py_err_occurred() != 0
            and py_exc_matches(py_current_exception(), py_exc_builtin_class(3)) != 0):
        py_clear_exception()
        return _dict_raise_sequence_element(element, -1)
    if _dict_slot_adopt(slots, tokens, 11) != 0:
        return -1
    while True:
        state: int = _dict_slot_next(slots, tokens, 11, 12)
        if state < 0:
            if py_exc_matches(py_current_exception(), py_exc_builtin_class(3)) != 0:
                error_slot = ptr_add(slots, 14 * C_POINTER_SIZE)
                py_tls_exc_swap_slot(error_slot)
                _dict_note_sequence_element(load_ptr(error_slot, 0), element)
                py_clear_exception()
                py_tls_exc_swap_slot(error_slot)
            return -1
        if state == 0:
            break
        py_list_append(load_ptr(slots, 13 * C_POINTER_SIZE), load_ptr(slots, 12 * C_POINTER_SIZE))
        if py_err_occurred() != 0:
            return -1
        _dict_slot_drop(slots, tokens, 12)
    _dict_slot_drop(slots, tokens, 11)
    length = py_list_len(load_ptr(slots, 13 * C_POINTER_SIZE))
    if length != 2:
        return _dict_raise_sequence_element(element, length)
    items = load_ptr(load_ptr(slots, 13 * C_POINTER_SIZE), PYLISTOBJECT_ITEMS_OFFSET)
    if _dict_slot_copy(slots, tokens, 5, items) != 0:
        return -1
    items = load_ptr(load_ptr(slots, 13 * C_POINTER_SIZE), PYLISTOBJECT_ITEMS_OFFSET)
    if _dict_slot_copy(slots, tokens, 6, ptr_add(items, C_POINTER_SIZE)) != 0:
        return -1
    _dict_slot_drop(slots, tokens, 13)
    return 0


_DICT_SLOT_CAPI_MAPPING = 2


def _dict_slot_update_protocol(slots, tokens, mapping_only: int) -> int:
    # Ordinary keys attribute lookup intentionally honors properties,
    # instance attributes and __getattr__; it is not special-method lookup.
    mapping: int = 0
    plain: int = 0
    if mapping_only == 0:
        plain = _dict_source_has_no_keys(load_ptr(slots, 2 * C_POINTER_SIZE))
    if plain == 0:
        store_ptr(slots, 3 * C_POINTER_SIZE,
                  py_obj_getattr(load_ptr(slots, 2 * C_POINTER_SIZE), cstr("keys")))
    if plain != 0:
        mapping = 0
    elif ptr_is_null(load_ptr(slots, 3 * C_POINTER_SIZE)) != 0:
        # PyDict_Update requires a mapping and propagates the lookup's
        # AttributeError. The Python display and update protocols differ.
        if mapping_only == _DICT_SLOT_CAPI_MAPPING:
            return -1
        if py_err_occurred() != 0:
            if py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) == 0:
                return -1
            py_clear_exception()
        if mapping_only != 0:
            py_raise_type_named_error(
                cstr("'"), load_ptr(slots, 2 * C_POINTER_SIZE), cstr("' object is not a mapping"))
            return -1
    else:
        mapping = 1
        if _dict_slot_adopt(slots, tokens, 3) != 0:
            return -1
        # Only dict.__init__/update probe before PyMapping_Keys. A display
        # calls the first result directly and propagates errors from keys().
        if mapping_only == 0:
            _dict_slot_drop(slots, tokens, 3)
            store_ptr(slots, 3 * C_POINTER_SIZE,
                      py_obj_getattr(load_ptr(slots, 2 * C_POINTER_SIZE), cstr("keys")))
            if _dict_slot_adopt(slots, tokens, 3) != 0:
                return -1
        store_ptr(slots, 4 * C_POINTER_SIZE, py_tuple_new(0))
        if _dict_slot_adopt(slots, tokens, 4) != 0:
            return -1
        if py_obj_call_slots(ptr_add(slots, 3 * C_POINTER_SIZE),
                             ptr_add(slots, 4 * C_POINTER_SIZE), null(),
                             ptr_add(slots, 10 * C_POINTER_SIZE)) != 0:
            return -1
        if _dict_slot_adopt(slots, tokens, 10) != 0:
            return -1
    source_index: int = 10 if mapping != 0 else 2
    if mapping != 0 and (is_tagged_int(load_ptr(slots, 10 * C_POINTER_SIZE)) != 0
            or load_i32(load_ptr(slots, 10 * C_POINTER_SIZE), PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_LIST):
        # PyMapping_Keys materializes non-list method results before the
        # first __getitem__ or destination mutation. Keep its error boundary.
        store_ptr(slots, 9 * C_POINTER_SIZE, py_list_new(0))
        if _dict_slot_adopt(slots, tokens, 9) != 0:
            return -1
        store_ptr(slots, 7 * C_POINTER_SIZE, py_obj_iter(load_ptr(slots, 10 * C_POINTER_SIZE)))
        # PyMapping_Keys translates only a TypeError obtaining the iterator.
        # Exceptions raised by keys() or while advancing it keep their identity.
        if (ptr_is_null(load_ptr(slots, 7 * C_POINTER_SIZE)) != 0
                and py_err_occurred() != 0
                and py_exc_matches(py_current_exception(), py_exc_builtin_class(3)) != 0):
            py_clear_exception()
            py_raise_conversion_result_error(
                load_ptr(slots, 2 * C_POINTER_SIZE),
                cstr(".keys() must return an iterable, not "),
                load_ptr(slots, 10 * C_POINTER_SIZE),
            )
            return -1
        if _dict_slot_adopt(slots, tokens, 7) != 0:
            return -1
        while True:
            next_state: int = _dict_slot_next(slots, tokens, 7, 8)
            if next_state < 0:
                return -1
            if next_state == 0:
                break
            py_list_append(load_ptr(slots, 9 * C_POINTER_SIZE), load_ptr(slots, 8 * C_POINTER_SIZE))
            if py_err_occurred() != 0:
                return -1
            _dict_slot_drop(slots, tokens, 8)
        _dict_slot_drop(slots, tokens, 7)
        source_index = 9
    store_ptr(slots, 7 * C_POINTER_SIZE,
              py_obj_iter(load_ptr(slots, source_index * C_POINTER_SIZE)))
    if _dict_slot_adopt(slots, tokens, 7) != 0:
        return -1
    _dict_slot_drop(slots, tokens, 10)
    _dict_slot_drop(slots, tokens, 9)
    _dict_slot_drop(slots, tokens, 4)
    _dict_slot_drop(slots, tokens, 3)
    element: int = 0
    while True:
        state: int = _dict_slot_next(slots, tokens, 7, 8)
        if state <= 0:
            return state
        if mapping == 0 and _dict_store_pair(load_ptr(slots, C_POINTER_SIZE), load_ptr(slots, 8 * C_POINTER_SIZE)) != 0:
            _dict_slot_drop(slots, tokens, 8)
            element = element + 1
            continue
        if mapping != 0:
            if _dict_slot_copy(slots, tokens, 5, ptr_add(slots, 8 * C_POINTER_SIZE)) != 0:
                return -1
            store_ptr(slots, 6 * C_POINTER_SIZE,
                      py_obj_getitem(load_ptr(slots, 2 * C_POINTER_SIZE),
                                     load_ptr(slots, 5 * C_POINTER_SIZE)))
            if _dict_slot_adopt(slots, tokens, 6) != 0:
                return -1
        elif _dict_slot_pair(slots, tokens, element) != 0:
            return -1
        if py_dict_set_slots(ptr_add(slots, C_POINTER_SIZE),
                             ptr_add(slots, 5 * C_POINTER_SIZE),
                             ptr_add(slots, 6 * C_POINTER_SIZE)) != 0:
            return -1
        _dict_slot_drop(slots, tokens, 8)
        _dict_slot_drop(slots, tokens, 6)
        _dict_slot_drop(slots, tokens, 5)
        element = element + 1
    return 0


# The mapping protocol and exact merges use the same operation frame.
# Only the current pair can outlive the source lock during an exact merge.
_DICT_SLOT_UPDATE_COUNT = 16
_DICT_SLOT_UPDATE_DESTINATION = 1
_DICT_SLOT_UPDATE_SOURCE = 2
_DICT_SLOT_UPDATE_KEY = 3
_DICT_SLOT_UPDATE_VALUE = 4


def _dict_slot_update_exact(slots, tokens, skip: int, expected: int) -> int:
    """Resume after ``skip`` live entries, then follow the physical cursor.

    The prefix used cached hashes and ran no Python. Once a comparison or
    release can run Python, fetch each later pair from the source as it is
    then. An overwrite can change a future value without changing the size.
    Check the size after the last store too. No table address crosses a call.
    """
    target = ptr_add(slots, _DICT_SLOT_UPDATE_DESTINATION * C_POINTER_SIZE)
    key_slot = ptr_add(slots, _DICT_SLOT_UPDATE_KEY * C_POINTER_SIZE)
    value_slot = ptr_add(slots, _DICT_SLOT_UPDATE_VALUE * C_POINTER_SIZE)
    key_plan = stack_alloc(256)
    value_plan = stack_alloc(256)
    position: int = 0
    while True:
        key_token: int = 0
        value_token: int = 0
        hash_value: int = 0
        prepared: int = 0
        source = load_ptr(slots, _DICT_SLOT_UPDATE_SOURCE * C_POINTER_SIZE)
        _dict_graph_table_lock(source)
        size: int = load_i64(source, PYDICTOBJECT_ITEM_COUNT_OFFSET)
        if expected < 0:
            expected = size
        used: int = load_i64(source, PYDICTOBJECT_ENTRIES_USED_OFFSET)
        entries = load_ptr(source, PYDICTOBJECT_ENTRIES_OFFSET)
        while size == expected and position < used:
            entry = ptr_add(entries, position * DICTENTRY_SIZE)
            position = position + 1
            if ptr_is_null(load_ptr(entry, DICTENTRY_KEY_OFFSET)) != 0:
                continue
            if skip > 0:
                skip = skip - 1
                continue
            hash_value = load_i64(entry, DICTENTRY_HASH_OFFSET)
            key_token = pcc_gc_root_copy_lease_prepare_locked(
                key_slot, ptr_add(entry, DICTENTRY_KEY_OFFSET), 0, key_plan)
            value_token = pcc_gc_root_copy_lease_prepare_locked(
                value_slot, ptr_add(entry, DICTENTRY_VALUE_OFFSET), 0, value_plan)
            if key_token >= 0:
                store_i64(tokens, _DICT_SLOT_UPDATE_KEY * C_POINTER_SIZE, key_token)
            if value_token >= 0:
                store_i64(tokens, _DICT_SLOT_UPDATE_VALUE * C_POINTER_SIZE, value_token)
            prepared = 1
            break
        _dict_graph_table_unlock(source)
        if size != expected:
            py_raise_owned(py_exc_new(7, cstr("dict mutated during update")))
            return -1
        if prepared == 0:
            return 0
        pcc_gc_root_copy_lease_finish(key_plan)
        pcc_gc_root_copy_lease_finish(value_plan)
        if key_token < 0 or value_token < 0:
            return _dict_slot_error(cstr("dictionary update entry transfer failed"))
        if _dict_slot_set_bound(target, key_slot, value_slot, 1, hash_value, 0, null()) != 0:
            # Close the frame with the original exception still pending.
            return -1
        _dict_slot_drop(slots, tokens, _DICT_SLOT_UPDATE_VALUE)
        _dict_slot_drop(slots, tokens, _DICT_SLOT_UPDATE_KEY)


# How a source's entries are kept (_dict_keep_entries): words of ``kept``.
_KEPT_ENTRIES = 0
_KEPT_COUNT = 1
_KEPT_CAPACITY = 2
_KEPT_INDICES = 3
_KEPT_WORDS = 4


def _dict_keep_run(entries, used: int, out) -> int:
    """Copy the entries that have a key to ``out``, one after the other, each
    key and each value with an owner of its own: how many. The caller holds
    the lock of the dict."""
    index: int = 0
    count: int = 0
    while index < used:
        entry = ptr_add(entries, index * DICTENTRY_SIZE)
        key = load_ptr(entry, DICTENTRY_KEY_OFFSET)
        value = load_ptr(entry, DICTENTRY_VALUE_OFFSET)
        if ptr_is_null(key) == 0 and ptr_is_null(value) == 0:
            py_incref(key)
            py_incref(value)
            word = ptr_add(out, count * DICTENTRY_SIZE)
            store_i64(word, DICTENTRY_HASH_OFFSET, load_i64(entry, DICTENTRY_HASH_OFFSET))
            store_ptr(word, DICTENTRY_KEY_OFFSET, key)
            store_ptr(word, DICTENTRY_VALUE_OFFSET, value)
            count = count + 1
        index = index + 1
    return count


def _dict_keep_entries(source, kept) -> int:
    """Keep the entries of ``source`` as tables that another dict can take:
    1, or 0 with nothing kept. One transaction on ``source`` reads all."""
    attempt: int = 0
    while attempt < _DICT_OPERATION_ATTEMPT_LIMIT:
        attempt = attempt + 1
        size: int = atomic_load_i64(source, PYDICTOBJECT_ITEM_COUNT_OFFSET, "relaxed")
        capacity: int = 8
        while size > (capacity * 2) // 3:
            capacity = capacity * 2
        indices = _tables_room(capacity)
        if ptr_is_null(indices) != 0:
            return 0
        out = _tables_entries(indices, capacity)
        status: int = 0
        count: int = 0
        whole: int = 0
        _dict_read_lock(source)
        if _dict_gc0_admitted_locked() != 0:
            entries = load_ptr(source, PYDICTOBJECT_ENTRIES_OFFSET)
            used: int = load_i64(source, PYDICTOBJECT_ENTRIES_USED_OFFSET)
            status = 2
            if load_i64(source, PYDICTOBJECT_ITEM_COUNT_OFFSET) == size:
                count = _dict_keep_run(entries, used, out)
                status = 1
                if count == used and capacity == load_i64(source, PYDICTOBJECT_CAPACITY_OFFSET):
                    _memcpy(indices, load_ptr(source, PYDICTOBJECT_INDICES_OFFSET), capacity * 8)
                    whole = 1
        _dict_read_unlock(source)
        if status == 1:
            if whole == 0:
                _dict_index_entries(indices, capacity, out, count)
            store_ptr(kept, _KEPT_ENTRIES * 8, out)
            store_i64(kept, _KEPT_COUNT * 8, count)
            store_i64(kept, _KEPT_CAPACITY * 8, capacity)
            store_ptr(kept, _KEPT_INDICES * 8, indices)
            return 1
        free(indices)
        if status == 0:
            return 0
    return 0


@c_abi_export("pcc_dict_keep_keys")
def _dict_keep_keys(source, words, room: int) -> int:
    """Write the keys of ``source`` with their hashes to ``room`` words, each
    with an owner of its own: 1, 2 with nothing kept when it has another
    number of keys by now, or 0 when the keys must be read one by one. One
    transaction reads them all."""
    status: int = 0
    count: int = 0
    _dict_read_lock(source)
    if _dict_gc0_admitted_locked() != 0:
        status = 1 if load_i64(source, PYDICTOBJECT_ITEM_COUNT_OFFSET) == room else 2
        entries = load_ptr(source, PYDICTOBJECT_ENTRIES_OFFSET)
        index: int = 0
        while status == 1 and count < room:
            entry = ptr_add(entries, index * DICTENTRY_SIZE)
            key = load_ptr(entry, DICTENTRY_KEY_OFFSET)
            if ptr_is_null(key) == 0:
                py_incref(key)
                store_i64(words, count * 16, load_i64(entry, DICTENTRY_HASH_OFFSET))
                store_ptr(words, count * 16 + 8, key)
                count = count + 1
            index = index + 1
    _dict_read_unlock(source)
    return status


def _dict_value_words(keys, count: int, value, entries) -> None:
    """Move the owners of ``count`` kept keys to entries that each have an
    owner of ``value``."""
    index: int = 0
    while index < count:
        entry = ptr_add(entries, index * DICTENTRY_SIZE)
        py_incref(value)
        store_i64(entry, DICTENTRY_HASH_OFFSET, load_i64(keys, index * 16))
        store_ptr(entry, DICTENTRY_KEY_OFFSET, load_ptr(keys, index * 16 + 8))
        store_ptr(entry, DICTENTRY_VALUE_OFFSET, value)
        index = index + 1


def _dict_fromkeys_plain(d, source, value) -> int:
    """Fill the new dict ``d`` for dict.fromkeys(source, value): 1, -1 with an
    exception, or 0 with nothing changed for a source that must be iterated."""
    counted = stack_alloc(8)
    keys = pcc_set_keep_source(source, counted)
    if ptr_is_null(keys) != 0:
        return 0
    count: int = load_i64(counted, 0)
    capacity: int = 8
    while count > (capacity * 2) // 3:
        capacity = capacity * 2
    indices = _tables_room(capacity)
    if ptr_is_null(indices) != 0:
        while count > 0:
            count = count - 1
            py_decref(load_ptr(keys, count * 16 + 8))
        free(keys)
        return 0
    entries = _tables_entries(indices, capacity)
    _dict_value_words(keys, count, value, entries)
    free(keys)
    tag: int = load_i32(source, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_DICT or tag == PY_TYPE_SET:
        # The keys are known to be different.
        _dict_index_entries(indices, capacity, entries, count)
        kept = stack_alloc(_KEPT_WORDS * 8)
        store_ptr(kept, _KEPT_ENTRIES * 8, entries)
        store_i64(kept, _KEPT_COUNT * 8, count)
        store_i64(kept, _KEPT_CAPACITY * 8, capacity)
        store_ptr(kept, _KEPT_INDICES * 8, indices)
        if _dict_take_tables(d, kept) != 0:
            return 1
    done: int = _dict_put_words(d, entries, count, 0)
    _dict_drop_run(entries, 0, count)
    free(indices)
    return 1 if done == count else -1


def _dict_index_entries(indices, capacity: int, entries, count: int) -> None:
    """Fill the index of ``count`` entries with different keys."""
    index: int = 0
    while index < capacity:
        store_i64(indices, index * 8, -1)
        index = index + 1
    index = 0
    while index < count:
        hash_value: int = load_i64(entries, index * DICTENTRY_SIZE + DICTENTRY_HASH_OFFSET)
        slot: int = hash_value & (capacity - 1)
        if load_i64(indices, slot * 8) != -1:
            slot = _rehash_find_empty_slot(indices, capacity, hash_value)
        store_i64(indices, slot * 8, index)
        index = index + 1


def _dict_take_tables(d, kept) -> int:
    """Give ``d`` the kept tables with all their owners when it never had an
    entry: 1, or 0 with nothing changed."""
    taken: int = 0
    indices = load_ptr(kept, _KEPT_INDICES * 8)
    capacity: int = load_i64(kept, _KEPT_CAPACITY * 8)
    count: int = load_i64(kept, _KEPT_COUNT * 8)
    _dict_graph_table_lock(d)
    old_indices = load_ptr(d, PYDICTOBJECT_INDICES_OFFSET)
    old_capacity: int = load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET)
    if (ptr_is_null(old_indices) == 0
            and (old_capacity == _DICT_NO_TABLES or load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET) == 0)):
        generation: int = load_i64(old_indices, old_capacity * 8)
        store_i64(indices, capacity * 8, generation + 1)
        store_ptr(d, PYDICTOBJECT_INDICES_OFFSET, indices)
        store_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET, load_ptr(kept, _KEPT_ENTRIES * 8))
        store_i64(d, PYDICTOBJECT_CAPACITY_OFFSET, capacity)
        store_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET, count)
        store_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET, count)
        taken = 1
    _dict_graph_table_unlock(d)
    if taken != 0 and old_capacity != _DICT_NO_TABLES:
        # No reader has them any more, as in _rehash.
        free(old_indices)
    return taken


def _dict_fill_alone(d, source) -> int:
    """Copy the entries of ``source`` to the first tables of ``d``, which has
    no entry, for the only thread: 1, or 0 with nothing changed. Nothing runs
    in between, so there is no lock and there are no words."""
    if pcc_gc_counts_alone() == 0:
        return 0
    if load_i64(source, PYDICTOBJECT_ITEM_COUNT_OFFSET) > 5:
        return 0
    if load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET) == _DICT_NO_TABLES:
        if _dict_first_tables(d, 8) != 0:
            return 0
    if load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET) != 8 or load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET) != 0:
        return 0
    entries = load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET)
    count: int = _dict_keep_run(
        load_ptr(source, PYDICTOBJECT_ENTRIES_OFFSET), load_i64(source, PYDICTOBJECT_ENTRIES_USED_OFFSET), entries)
    _dict_index_entries(load_ptr(d, PYDICTOBJECT_INDICES_OFFSET), 8, entries, count)
    store_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET, count)
    store_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET, count)
    return 1


def _dict_release_is_quiet(value) -> int:
    """Can the displaced owner wait until the end of the transaction?

    A count above one is insufficient. Other entries in this very batch
    may hold all the remaining references to the same finalizable object.
    """
    if is_tagged_int(value) != 0:
        return 1
    tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_STR or tag == PY_TYPE_FLOAT or tag == PY_TYPE_INT or tag == PY_TYPE_BYTES:
        return 1
    return 1 if tag == PY_TYPE_BOOL or ptr_eq(value, global_load_ptr("py_None")) != 0 else 0


def _dict_put_run(d, words, first: int, last: int) -> int:
    """Move the owners in the entries ``first`` to ``last`` into the tables of
    ``d``. The entry of a key that ``d`` has keeps the owner of its key, and
    gets that of the value it replaces.

    Return the first uncommitted entry. Stop before an equality callback
    or a replacement that could run a finalizer, while the remaining
    entries still hold their original owners.
    """
    index: int = first
    insert_slot = stack_alloc(8)
    graph: int = _dict_set_needs_graph_lock(d)
    _dict_probe_lock(d, graph)
    if _dict_gc0_admitted_locked() != 0:
        entries = load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET)
        indices = load_ptr(d, PYDICTOBJECT_INDICES_OFFSET)
        limit: int = (load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET) * 2) // 3
        used: int = load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)
        place: int = 0
        while index < last and used <= limit and place != -3:
            word = ptr_add(words, index * DICTENTRY_SIZE)
            key = load_ptr(word, DICTENTRY_KEY_OFFSET)
            hash_value: int = load_i64(word, DICTENTRY_HASH_OFFSET)
            place = _dict_probe_fast0(d, key, _KEY_HASHED, hash_value, insert_slot, 0)
            if place >= 0:
                field = ptr_add(entries, place * DICTENTRY_SIZE + DICTENTRY_VALUE_OFFSET)
                old = load_ptr(field, 0)
                if _dict_release_is_quiet(old) == 0 and ptr_eq(old, load_ptr(word, DICTENTRY_VALUE_OFFSET)) == 0:
                    break
                store_ptr(field, 0, load_ptr(word, DICTENTRY_VALUE_OFFSET))
                store_ptr(word, DICTENTRY_VALUE_OFFSET, old)
                index = index + 1
            elif place == -1 and load_i64(insert_slot, 0) >= 0:
                entry = ptr_add(entries, used * DICTENTRY_SIZE)
                store_i64(entry, DICTENTRY_HASH_OFFSET, hash_value)
                store_ptr(entry, DICTENTRY_KEY_OFFSET, key)
                store_ptr(entry, DICTENTRY_VALUE_OFFSET, load_ptr(word, DICTENTRY_VALUE_OFFSET))
                store_ptr(word, DICTENTRY_KEY_OFFSET, null())
                store_ptr(word, DICTENTRY_VALUE_OFFSET, null())
                store_i64(indices, load_i64(insert_slot, 0) * 8, used)
                used = used + 1
                store_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET, used)
                store_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET, load_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET) + 1)
                index = index + 1
            else:
                place = -3
    _dict_probe_unlock(d, graph)
    return index


def _dict_put_words(d, words, count: int, merging: int) -> int:
    """Return the committed prefix length, or -1 on a fromkeys error.

    A merge must release the unconsumed snapshot before a callback. The
    caller resumes from that prefix with the live source. For fromkeys
    the kept keys are the input and the value is fixed.
    """
    if count == 0:
        return 0
    capacity: int = load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET)
    wanted: int = load_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET) + count
    if count > capacity // 3 and wanted > (capacity * 2) // 3:
        while wanted > (capacity * 2) // 3:
            capacity = capacity * 2
        _rehash(d, capacity, count)
    index: int = 0
    while index < count:
        last: int = index + _PUT_ENTRIES
        if last > count:
            last = count
        reached: int = _dict_put_run(d, words, index, last)
        _dict_drop_run(words, index, reached)
        if reached < last:
            _maybe_grow(d)
            if reached == index:
                if merging != 0:
                    return index
                word = ptr_add(words, index * DICTENTRY_SIZE)
                _dict_rooted_attempts(
                    d, load_ptr(word, DICTENTRY_KEY_OFFSET), load_ptr(word, DICTENTRY_VALUE_OFFSET),
                    _DICT_OP_SET, null(), 0, load_i64(word, DICTENTRY_HASH_OFFSET))
                if py_err_occurred() != 0:
                    return -1
                reached = index + 1
        index = reached
    # As one insert does: the last ones may have crossed the threshold.
    _maybe_grow(d)
    return count


def _dict_drop_run(words, first: int, last: int) -> None:
    """Release the owners that the kept entries ``first`` to ``last`` have."""
    index: int = first
    while index < last:
        word = ptr_add(words, index * DICTENTRY_SIZE)
        key = load_ptr(word, DICTENTRY_KEY_OFFSET)
        value = load_ptr(word, DICTENTRY_VALUE_OFFSET)
        store_ptr(word, DICTENTRY_KEY_OFFSET, null())
        store_ptr(word, DICTENTRY_VALUE_OFFSET, null())
        py_decref(value)
        py_decref(key)
        index = index + 1


def _dict_update_plain(d, source) -> int:
    """d.update(source) of two dicts: 1 when it is done, -1 with an
    exception, 0 with nothing changed."""
    if ptr_eq(d, source) != 0:
        return 1
    if py_err_occurred() != 0 or (atomic_load_i32(d, PYOBJECTHEADER_FLAGS_OFFSET, "acquire") & _DICT_CLASS_NAMESPACE_FLAG) != 0:
        return 0
    if atomic_load_i64(source, PYDICTOBJECT_ITEM_COUNT_OFFSET, "relaxed") == 0:
        return 1
    if _dict_fill_alone(d, source) != 0:
        return 1
    kept = stack_alloc(_KEPT_WORDS * 8)
    if _dict_keep_entries(source, kept) == 0:
        return 0
    if _dict_take_tables(d, kept) != 0:
        return 1
    # Either operand can lose the caller's reference during a callback.
    py_incref(d)
    py_incref(source)
    words = load_ptr(kept, _KEPT_ENTRIES * 8)
    count: int = load_i64(kept, _KEPT_COUNT * 8)
    done: int = _dict_put_words(d, words, count, 1)
    _dict_drop_run(words, 0, count)
    free(load_ptr(kept, _KEPT_INDICES * 8))
    status: int = 0
    if done < count:
        destination_slot = stack_alloc(C_POINTER_SIZE)
        source_slot = stack_alloc(C_POINTER_SIZE)
        store_ptr(destination_slot, 0, d)
        store_ptr(source_slot, 0, source)
        status = _dict_slot_update_rooted(destination_slot, source_slot, 1, 0, done, count)
    py_decref(source)
    py_decref(d)
    return 1 if status == 0 else -1


def _dict_slot_update_bound(dict_slot, source_slot, borrowed: int, mapping_only: int) -> int:
    source = load_ptr(source_slot, 0)
    if _ptr_is_dict(load_ptr(dict_slot, 0)):
        kept: int = 0
        if not _ptr_is_dict(source):
            # The items of a dict subclass are copied as they are when its
            # __iter__ is dict's, whatever its keys and __getitem__ do. The
            # instance in the source slot owns the dict with them.
            source = py_inherited_operand(source, cstr("__iter__"), 0)
            kept = 1
        if _ptr_is_dict(source):
            done: int = _dict_update_plain(load_ptr(dict_slot, 0), source)
            if done != 0:
                return 0 if done > 0 else -1
            if kept != 0:
                kept_slot = stack_alloc(C_POINTER_SIZE)
                store_ptr(kept_slot, 0, source)
                return _dict_slot_update_rooted(dict_slot, kept_slot, 1, mapping_only, 0, -1)
    return _dict_slot_update_rooted(dict_slot, source_slot, borrowed, mapping_only, 0, -1)


def _dict_slot_update_rooted(
    dict_slot, source_slot, borrowed: int, mapping_only: int, skip: int, expected: int,
) -> int:
    slots = stack_alloc(_DICT_SLOT_UPDATE_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_DICT_SLOT_UPDATE_COUNT * C_POINTER_SIZE)
    handles = stack_alloc(_DICT_SLOT_UPDATE_COUNT * C_POINTER_SIZE)
    count: int = _dict_slot_open(slots, tokens, handles, _DICT_SLOT_UPDATE_COUNT)
    suspended: int = 0
    status: int = -1
    if count == _DICT_SLOT_UPDATE_COUNT:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        if borrowed != 0:
            first: int = pcc_gc_root_copy_borrowed_lease(ptr_add(slots, C_POINTER_SIZE), dict_slot)
            second: int = pcc_gc_root_copy_borrowed_lease(ptr_add(slots, 2 * C_POINTER_SIZE), source_slot)
            if first >= 0:
                store_i64(tokens, C_POINTER_SIZE, first)
            if second >= 0:
                store_i64(tokens, 2 * C_POINTER_SIZE, second)
            status = 0 if first >= 0 and second >= 0 else -1
        else:
            status = _dict_slot_copy(slots, tokens, 1, dict_slot)
            if status == 0:
                status = _dict_slot_copy(slots, tokens, 2, source_slot)
        if status == 0:
            if not _ptr_is_dict(load_ptr(slots, C_POINTER_SIZE)):
                py_raise_owned(py_exc_new(3, cstr("dictionary update destination must be a dict")))
                status = -1
            elif _ptr_is_dict(load_ptr(slots, 2 * C_POINTER_SIZE)):
                if ptr_eq(load_ptr(slots, C_POINTER_SIZE), load_ptr(slots, 2 * C_POINTER_SIZE)) != 0:
                    status = 0
                else:
                    status = _dict_slot_update_exact(slots, tokens, skip, expected)
            else:
                status = _dict_slot_update_protocol(slots, tokens, mapping_only)
    if status != 0:
        _dict_slot_error(cstr("dictionary update failed without an exception"))
    _dict_slot_close(slots, tokens, handles, count, suspended, _DICT_SLOT_UPDATE_COUNT)
    return status


@c_abi_export("py_dict_update_slots")
def py_dict_update_slots(dict_slot, source_slot) -> int:
    return _dict_slot_update_bound(dict_slot, source_slot, 0, 0)


@c_abi_export("py_dict_update_object")
def py_dict_update_object(dst, src) -> int:
    """``dst.update(src)`` for borrowed operands: 0, or -1 with an exception."""
    dst_slot = stack_alloc(C_POINTER_SIZE)
    src_slot = stack_alloc(C_POINTER_SIZE)
    store_ptr(dst_slot, 0, dst)
    store_ptr(src_slot, 0, src)
    return _dict_slot_update_bound(dst_slot, src_slot, 1, 0)


@c_abi_export("py_dict_merge_mapping_slots")
def py_dict_merge_mapping_slots(dict_slot, source_slot) -> int:
    """Dictionary display **source: overwrite, never iterate pairs."""
    return _dict_slot_update_bound(dict_slot, source_slot, 0, 1)


@c_abi_export("py_dict_update_mapping")
def py_dict_update_mapping(dst, src) -> int:
    """Admit the C API's borrowed operands before any mapping callback."""
    dst_slot = stack_alloc(C_POINTER_SIZE)
    src_slot = stack_alloc(C_POINTER_SIZE)
    store_ptr(dst_slot, 0, dst)
    store_ptr(src_slot, 0, src)
    return _dict_slot_update_bound(dst_slot, src_slot, 1, _DICT_SLOT_CAPI_MAPPING)


@c_abi_export("py_dict_setdefault_slots")
def py_dict_setdefault_slots(dict_slot, key_slot, default_slot, result_slot) -> int:
    # A str or tagged-int key is found and inserted in one transaction
    # (_dict_set_gc0_locked), as py_dict_set does; the caller's slots own all
    # three operands meanwhile. Anything else takes the rooted transaction.
    if (
        ptr_is_null(dict_slot) == 0 and ptr_is_null(key_slot) == 0
        and ptr_is_null(default_slot) == 0 and ptr_is_null(result_slot) == 0
        and ptr_is_null(load_ptr(result_slot, 0)) != 0
        and ptr_is_null(load_ptr(default_slot, 0)) == 0
    ):
        d = load_ptr(dict_slot, 0)
        key = load_ptr(key_slot, 0)
        if _ptr_is_dict(d) and ptr_is_null(key) == 0:
            kind: int = _dict_fast0_key_kind(key)
            if kind == 0:
                return _dict_hashed_slots(dict_slot, key_slot, default_slot, result_slot, 1)
            if _dict_set_gc0_locked(d, key, load_ptr(default_slot, 0), kind, result_slot) != 0:
                return 0
    return _dict_slot_set_bound(dict_slot, key_slot, default_slot, 0, 0, 1, result_slot)


# Materialization reuses the existing dictionary slot frame and its TLS/error
# cleanup protocol. Each role has one owner and independently counted lease.
_DICT_MATERIALIZE_RECEIVER = 1
_DICT_MATERIALIZE_OUTPUT = 2
_DICT_MATERIALIZE_KEY = 3
_DICT_MATERIALIZE_VALUE = 4
_DICT_MATERIALIZE_PAIR = 5
_DICT_MATERIALIZE_KEYS = 0
_DICT_MATERIALIZE_VALUES = 1
_DICT_MATERIALIZE_ITEMS = 2
_DICT_MATERIALIZE_SLOT_COUNT = 16

pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
pcc_gc_mode_lease_shard_index = extern("pcc_gc_mode_lease_shard_index", (c_ptr,), c_int64)
pcc_gc_mode_lease_reserve_shard = extern("pcc_gc_mode_lease_reserve_shard", (c_int64,), c_int64)
pcc_gc_mode_lease_release_shard = extern("pcc_gc_mode_lease_release_shard", (c_int64,), c_int64)
pcc_tuple_item_can_participate_in_cycle = extern(
    "pcc_tuple_item_can_participate_in_cycle", (c_ptr,), c_int64
)
define_global_i32("pcc_dict_materialize_borrowed_map", -1)
define_global_i32("pcc_dict_materialize_result_map", 2)


def _dict_gc0_materialize(receiver, kind: int, output) -> int:
    """GC0 eager keys/values/items without the slot frame.

    GC0 never relocates and its cycle collector derives roots from reference
    counts, so the counted references held here keep the private partial
    list and pairs alive across allocation. Until the collector is fixed,
    one mode-lease reservation keeps a backend switch out until return. Each
    entry is retained inside one
    graph transaction by pcc_gc_try_init_ptr_locked, as a GC0 list append
    retains its item. A retain it refuses releases everything built so far
    and returns 0, and the caller runs the general protocol from the start.
    Returns 1 with the new list in output, 0 when this path does not apply,
    -1 with an exception after an allocation failure.
    """
    if (load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0) != 0 or load_i32(global_addr('pcc_gc_refcount_atomic'), 0) == 0):
        return 0
    # The reservation only fences a collector switch, which no thread can
    # start once an object exists (pcc_gc_set_backend refuses it).
    shard: int = pcc_gc_mode_lease_shard_index(receiver)
    reserved: int = 0
    if atomic_load_i32(global_addr("pcc_gc_backend_frozen"), 0, "acquire") == 0:
        if pcc_gc_mode_lease_reserve_shard(shard) != 0:
            return 0
        reserved = 1
    status: int = 1
    # A switch may have completed between the gate and the reservation.
    if load_i32(global_addr('pcc_gc_refcount_atomic'), 0) == 0:
        status = 0
    limit: int = 0
    if status == 1:
        _dict_read_lock(receiver)
        limit = load_i64(receiver, PYDICTOBJECT_ENTRIES_USED_OFFSET)
        _dict_read_unlock(receiver)
    out = null()
    if status == 1:
        # Capacity for every used entry: appends never grow the private list.
        out = py_list_new(limit)
        if ptr_is_null(out) != 0:
            status = -1
    pair = null()
    index: int = 0
    while status == 1 and index < limit:
        if kind == _DICT_MATERIALIZE_ITEMS and ptr_is_null(pair) != 0:
            pair = py_tuple_new(2)
            if ptr_is_null(pair) != 0:
                status = -1
        if status == 1:
            selected: int = 0
            _dict_read_lock(receiver)
            # Reload the current table: it may have been replaced or shrunk.
            if index < load_i64(receiver, PYDICTOBJECT_ENTRIES_USED_OFFSET):
                entry = ptr_add(load_ptr(receiver, PYDICTOBJECT_ENTRIES_OFFSET), index * DICTENTRY_SIZE)
                if ptr_is_null(load_ptr(entry, DICTENTRY_KEY_OFFSET)) == 0:
                    length: int = load_i64(out, PYLISTOBJECT_LENGTH_OFFSET)
                    destination = ptr_add(load_ptr(out, PYLISTOBJECT_ITEMS_OFFSET), length * C_POINTER_SIZE)
                    selected = 1
                    if kind == _DICT_MATERIALIZE_ITEMS:
                        pair_items = ptr_add(pair, PYTUPLEOBJECT_ITEMS_OFFSET)
                        if pcc_gc_try_init_ptr_locked(pair_items, ptr_add(entry, DICTENTRY_KEY_OFFSET)) == 0:
                            selected = -1
                        elif pcc_gc_try_init_ptr_locked(
                                ptr_add(pair_items, C_POINTER_SIZE),
                                ptr_add(entry, DICTENTRY_VALUE_OFFSET)) == 0:
                            selected = -1
                        else:
                            store_ptr(destination, 0, pair)
                    else:
                        field: int = DICTENTRY_KEY_OFFSET
                        if kind == _DICT_MATERIALIZE_VALUES:
                            field = DICTENTRY_VALUE_OFFSET
                        if pcc_gc_try_init_ptr_locked(destination, ptr_add(entry, field)) == 0:
                            selected = -1
                    if selected == 1:
                        store_i64(out, PYLISTOBJECT_LENGTH_OFFSET, length + 1)
            _dict_read_unlock(receiver)
            if selected < 0:
                status = 0
            elif selected == 1 and kind == _DICT_MATERIALIZE_ITEMS:
                # The list owns the pair now; track it as tuple construction does.
                if (pcc_tuple_item_can_participate_in_cycle(load_ptr(pair, PYTUPLEOBJECT_ITEMS_OFFSET)) != 0
                        or pcc_tuple_item_can_participate_in_cycle(
                            load_ptr(pair, PYTUPLEOBJECT_ITEMS_OFFSET + C_POINTER_SIZE)) != 0):
                    py_gc_track(pair)
                pair = null()
        index = index + 1
    # An unused or partly retained pair releases what it holds.
    if ptr_is_null(pair) == 0:
        py_decref(pair)
    if status == 1:
        store_ptr(output, 0, out)
    elif ptr_is_null(out) == 0:
        py_decref(out)
    if status < 0 and py_err_occurred() == 0:
        py_raise_owned(py_exc_new(19, cstr("dictionary materialization: out of memory")))
    if reserved != 0 and pcc_gc_mode_lease_release_shard(shard) != 0:
        pcc_platform_abort()
        return -1
    return status


def _dict_materialize_entry(slots, tokens, index: int, kind: int, key_plan, value_plan) -> int:
    # Select only the required children from the actual current owning table
    # under one graph transaction. Keys/values do not need an extra owner for
    # the unused sibling; items still snapshots both sides before unlock.
    # No table address or borrowed child crosses unlock.
    key_slot = ptr_add(slots, _DICT_MATERIALIZE_KEY * C_POINTER_SIZE)
    value_slot = ptr_add(slots, _DICT_MATERIALIZE_VALUE * C_POINTER_SIZE)
    prepared: int = 0
    key_token: int = 0
    value_token: int = 0
    receiver = load_ptr(slots, _DICT_MATERIALIZE_RECEIVER * C_POINTER_SIZE)
    _dict_graph_table_lock(receiver)
    if index < load_i64(receiver, PYDICTOBJECT_ENTRIES_USED_OFFSET):
        entries = load_ptr(receiver, PYDICTOBJECT_ENTRIES_OFFSET)
        offset: int = index * DICTENTRY_SIZE
        key_source = ptr_add(entries, offset + DICTENTRY_KEY_OFFSET)
        if ptr_is_null(load_ptr(key_source, 0)) == 0:
            if kind != _DICT_MATERIALIZE_VALUES:
                key_token = pcc_gc_root_copy_owned_prepare_locked(key_slot, key_source, key_plan)
                prepared = 1
                if key_token >= 0:
                    store_i64(tokens, _DICT_MATERIALIZE_KEY * C_POINTER_SIZE, key_token)
            if key_token >= 0 and kind != _DICT_MATERIALIZE_KEYS:
                value_token = pcc_gc_root_copy_owned_prepare_locked(
                    value_slot, ptr_add(entries, offset + DICTENTRY_VALUE_OFFSET), value_plan)
                prepared = prepared | 2
                if value_token >= 0:
                    store_i64(tokens, _DICT_MATERIALIZE_VALUE * C_POINTER_SIZE, value_token)
    _dict_graph_table_unlock(receiver)
    if prepared & 1:
        pcc_gc_store_root_plan_finish(key_plan)
    if prepared & 2:
        pcc_gc_store_root_plan_finish(value_plan)
    if key_token < 0 or value_token < 0:
        return _dict_slot_error(cstr("dictionary materialization item transfer failed"))
    return 1 if prepared != 0 else 0


def _dict_materialize_body(slots, tokens, kind: int) -> int:
    receiver = load_ptr(slots, _DICT_MATERIALIZE_RECEIVER * C_POINTER_SIZE)
    capacity: int = load_i64(receiver, PYDICTOBJECT_ITEM_COUNT_OFFSET)
    if capacity <= 0:
        capacity = 4
    store_ptr(slots, _DICT_MATERIALIZE_OUTPUT * C_POINTER_SIZE, py_list_new(capacity))
    if _dict_slot_adopt(slots, tokens, _DICT_MATERIALIZE_OUTPUT) != 0:
        return -1
    # Preserve the existing eager materialization's bounded entry count. Each
    # later selection reloads the current table instead of retaining a stale
    # payload pointer across list/tuple allocation or an append callback.
    limit_source = load_ptr(slots, _DICT_MATERIALIZE_RECEIVER * C_POINTER_SIZE)
    _dict_graph_table_lock(limit_source)
    limit: int = load_i64(limit_source, PYDICTOBJECT_ENTRIES_USED_OFFSET)
    _dict_graph_table_unlock(limit_source)
    key_plan = stack_alloc(128)
    value_plan = stack_alloc(128)
    slot_stride: i64 = i64(C_POINTER_SIZE)
    first_pair_source: i64 = i64(_DICT_MATERIALIZE_KEY)
    pair_sources = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(pair_sources, 0, ptr_add(slots, _DICT_MATERIALIZE_KEY * C_POINTER_SIZE))
    store_ptr(pair_sources, C_POINTER_SIZE, ptr_add(slots, _DICT_MATERIALIZE_VALUE * C_POINTER_SIZE))
    index: int = 0
    while index < limit:
        selected: int = _dict_materialize_entry(slots, tokens, index, kind, key_plan, value_plan)
        if selected < 0:
            return -1
        if selected != 0:
            item: int = _DICT_MATERIALIZE_KEY
            if kind == _DICT_MATERIALIZE_VALUES:
                item = _DICT_MATERIALIZE_VALUE
            elif kind == _DICT_MATERIALIZE_ITEMS:
                # Copying from the dictionary created two traced owners,
                # without address leases. The existing token cleanup also
                # keeps partial/error states balanced before moving them.
                selected_index: i64 = i64(_DICT_MATERIALIZE_VALUE)
                while selected_index >= first_pair_source:
                    selected_slot = ptr_add(slots, selected_index * slot_stride)
                    selected_token: int = load_i64(tokens, selected_index * slot_stride)
                    if pcc_gc_foreign_lease_release(selected_slot, selected_token) != 0:
                        pcc_platform_abort()
                        return -1
                    store_i64(tokens, selected_index * slot_stride, 0)
                    selected_index -= 1
                if py_tuple_from_owned_roots(pair_sources, 2,
                        ptr_add(slots, _DICT_MATERIALIZE_PAIR * C_POINTER_SIZE)) < 0:
                    return -1
                # The pair's slot owns it through the retaining append; the
                # one collector's constructor takes no lease (token 0).
                store_i64(tokens, _DICT_MATERIALIZE_PAIR * C_POINTER_SIZE, 0)
                if py_err_occurred() != 0:
                    return -1
                item = _DICT_MATERIALIZE_PAIR
            # The selected child remains in a traced owning slot. The append
            # reads that slot inside its graph transaction, so no child raw
            # address needs to survive allocation, lock waits or collection.
            py_list_append_from_slots(ptr_add(slots, _DICT_MATERIALIZE_OUTPUT * C_POINTER_SIZE),
                ptr_add(slots, item * C_POINTER_SIZE), 0)
            if py_err_occurred() != 0:
                return -1
            if kind == _DICT_MATERIALIZE_ITEMS:
                _dict_slot_drop(slots, tokens, _DICT_MATERIALIZE_PAIR)
            if kind == _DICT_MATERIALIZE_VALUES:
                _dict_slot_drop(slots, tokens, _DICT_MATERIALIZE_VALUE)
            if kind == _DICT_MATERIALIZE_KEYS:
                _dict_slot_drop(slots, tokens, _DICT_MATERIALIZE_KEY)
        index = index + 1
    return 0


def _dict_materialize_bound(source_slot, result_slot, kind: int) -> int:
    slots = stack_alloc(_DICT_MATERIALIZE_SLOT_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_DICT_MATERIALIZE_SLOT_COUNT * C_POINTER_SIZE)
    handles = stack_alloc(_DICT_MATERIALIZE_SLOT_COUNT * C_POINTER_SIZE)
    count: int = _dict_slot_open(slots, tokens, handles, _DICT_MATERIALIZE_SLOT_COUNT)
    suspended: int = 0
    status: int = -1
    if count == _DICT_MATERIALIZE_SLOT_COUNT:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        token: int = pcc_gc_root_copy_borrowed_lease(
            ptr_add(slots, _DICT_MATERIALIZE_RECEIVER * C_POINTER_SIZE), source_slot)
        if token >= 0:
            store_i64(tokens, _DICT_MATERIALIZE_RECEIVER * C_POINTER_SIZE, token)
            status = _dict_materialize_body(slots, tokens, kind)
        if status == 0:
            status = pcc_gc_root_move(result_slot, ptr_add(slots, _DICT_MATERIALIZE_OUTPUT * C_POINTER_SIZE))
            if status == 0:
                token = load_i64(tokens, _DICT_MATERIALIZE_OUTPUT * C_POINTER_SIZE)
                store_i64(tokens, _DICT_MATERIALIZE_OUTPUT * C_POINTER_SIZE, 0)
                if pcc_gc_foreign_lease_release(result_slot, token) != 0:
                    pcc_platform_abort()
                    return -1
    if status != 0:
        _dict_slot_error(cstr("dictionary materialization failed without an exception"))
    _dict_slot_close(slots, tokens, handles, count, suspended, _DICT_MATERIALIZE_SLOT_COUNT)
    return status


def _dict_materialize_raw(receiver, kind: int):
    # Existing raw ABI: the caller keeps this borrowed input alive and stable
    # through entry. Once linked, the borrowed frame is the authoritative input
    # across scratch registration; it is never relabeled as a NEW reference.
    if not _ptr_is_dict(receiver):
        return null()
    fast = stack_alloc(C_POINTER_SIZE)
    store_ptr(fast, 0, null())
    fast_status: int = _dict_gc0_materialize(receiver, kind, fast)
    if fast_status > 0:
        return load_ptr(fast, 0)
    if fast_status < 0:
        return null()
    borrowed = stack_alloc(C_POINTER_SIZE)
    store_ptr(borrowed, 0, receiver)
    pcc_gc_frame_enter(global_addr("pcc_dict_materialize_borrowed_map"), borrowed)
    result_slot = stack_alloc(2 * C_POINTER_SIZE)
    memset(result_slot, 0, 2 * C_POINTER_SIZE)
    error_slot = ptr_add(result_slot, C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_dict_materialize_result_map"), result_slot)
    _dict_materialize_bound(borrowed, result_slot, kind)
    token: int = pcc_gc_foreign_lease_acquire(result_slot)
    if token < 0:
        _dict_slot_error(cstr("dictionary result return lease failed"))
        py_tls_exc_swap_slot(error_slot)
        pcc_gc_store_root(result_slot, null())
        py_clear_exception()
        py_tls_exc_swap_slot(error_slot)
        token = 0
    pcc_gc_frame_leave(result_slot)
    pcc_gc_frame_leave(borrowed)
    if pcc_gc_foreign_lease_release(result_slot, token) != 0:
        pcc_platform_abort()
        return null()
    return pcc_gc_take_slot(result_slot)
