"""pcc-Python runtime ported from the removed C file py_list.c.

Growable PyObject* array with owned references.

PyListObject layout (from py_internal.h):
    offset  0   PyObjectHeader   (16 bytes)
    offset 16   length           (i64)
    offset 24   capacity         (i64)
    offset 32   items            (PyObject** — pointer to ptr array)
    total: 40 bytes

PyTupleObject layout:
    offset  0   PyObjectHeader   (16 bytes)
    offset 16   len              (i64)
    offset 24   items[]          (flexible-array-member of PyObject*)

Header layout and public type tags are imported from the generated
C-header-derived py_abi_constants module.
"""

__pcc_runtime_port__ = True

from pcc import i64
from pcc.extern import extern, c_abi_export, c_ptr, c_double, c_int32, c_int64, c_void
from pcc.runtime.py.py_abi_constants import PYLISTOBJECT_CAPACITY_OFFSET, PYLISTOBJECT_ITEMS_OFFSET, PYLISTOBJECT_LENGTH_OFFSET, PYLISTOBJECT_SIZE, PYOBJECTHEADER_TYPE_TAG_OFFSET, PYTUPLEOBJECT_ITEMS_OFFSET, PYTUPLEOBJECT_LEN_OFFSET, PY_TYPE_INT, PY_TYPE_LIST, PY_TYPE_TUPLE
from pcc.runtime.py.py_abi_constants import PYBYTESOBJECT_BYTE_LEN_OFFSET, PYBYTESOBJECT_DATA_OFFSET
from pcc.runtime.py.py_abi_constants import PY_TYPE_BYTEARRAY, PY_TYPE_BYTES, PY_TYPE_DICT, PY_TYPE_SET, PY_TYPE_STR
from pcc.runtime.py.py_abi_constants import PYFLOATOBJECT_VALUE_OFFSET, PYOBJECTHEADER_FLAGS_OFFSET, PY_TYPE_FLOAT
from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PY_FLAG_GC_DEALLOCATING,
)
from pcc.unsafe import (
    atomic_load_i64,
    cstr,
    define_global_i32,
    free,
    global_addr,
    global_load_ptr,
    int_to_ptr,
    is_tagged_int,
    load_f64,
    load_i32,
    load_i64,
    load_i8,
    load_ptr,
    logical_shift_right_i64,
    malloc,
    memmove,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_i32,
    store_i64,
    store_i8,
    store_ptr,
    tag_int,
    untag_int,
)

# No-poll public entries own each native temporary-root frame.
pcc_list_grow_for_mutation = extern("pcc_list_grow_for_mutation", (c_ptr, c_int64), c_ptr)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_from_static_items = extern("py_list_from_static_items", (c_ptr, c_int64), c_ptr)
py_list_from_owned_roots = extern("py_list_from_owned_roots", (c_ptr, c_int64, c_ptr), c_int64)
py_list_append_from_slots = extern("py_list_append_from_slots", (c_ptr, c_ptr, c_int64), c_void)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_append_fresh_native_instance = extern("py_list_append_fresh_native_instance", (c_ptr, c_ptr), c_void)
py_list_getitem = extern("py_list_getitem", (c_ptr, c_int64), c_ptr)
py_list_get_i64 = extern("py_list_get_i64", (c_ptr, c_int64), c_int64)
py_list_get_i64_nonnegative = extern("py_list_get_i64_nonnegative", (c_ptr, c_int64), c_int64)
py_list_set = extern("py_list_set", (c_ptr, c_int64, c_ptr), c_void)
py_list_get_for_frame = extern("py_list_get_for_frame", (c_ptr, c_int64), c_ptr)
py_list_set_from_owned_root = extern("py_list_set_from_owned_root", (c_ptr, c_int64, c_ptr, c_ptr), c_void)
py_list_setitem = extern("py_list_setitem", (c_ptr, c_int64, c_ptr), c_int64)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
pcc_gc_counts_alone = extern("pcc_gc_counts_alone", (), c_int64)
pcc_gc_hold_alone = extern("pcc_gc_hold_alone", (c_ptr,), c_int64)
pcc_gc_store_alone = extern("pcc_gc_store_alone", (c_ptr, c_ptr), c_int64)
pcc_float_write_over = extern("pcc_float_write_over", (c_ptr, c_double), c_int64)
pcc_gc_release_nonterminal_tail = extern("pcc_gc_release_nonterminal_tail", (c_ptr, c_int64), c_int64)
pcc_gc_share_steps = extern("pcc_gc_share_steps", (c_ptr, c_int64, c_int64, c_ptr, c_int64), c_void)
pcc_gc_share_run = extern("pcc_gc_share_run", (c_ptr, c_int64, c_int64, c_ptr), c_void)
pcc_plain_key_eq_locked = extern("pcc_plain_key_eq_locked", (c_ptr, c_ptr, c_int64), c_int64)
py_list_concat = extern("py_list_concat", (c_ptr, c_ptr), c_ptr)
py_list_copy = extern("py_list_copy", (c_ptr,), c_ptr)
py_list_repeat = extern("py_list_repeat", (c_ptr, c_int64), c_ptr)
py_list_contains = extern("py_list_contains", (c_ptr, c_ptr), c_int64)
py_list_slice = extern("py_list_slice", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_list_del_slice = extern("py_list_del_slice", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_list_extend = extern("py_list_extend", (c_ptr, c_ptr), c_void)
py_list_insert = extern("py_list_insert", (c_ptr, c_int64, c_ptr), c_void)
py_list_pop = extern("py_list_pop", (c_ptr, c_int64), c_ptr)
py_list_remove = extern("py_list_remove", (c_ptr, c_ptr), c_void)
py_list_clear = extern("py_list_clear", (c_ptr,), c_void)
py_list_index = extern("py_list_index", (c_ptr, c_ptr), c_int64)
py_list_index_range = extern("py_list_index_range", (c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_list_count = extern("py_list_count", (c_ptr, c_ptr), c_int64)
py_list_reverse = extern("py_list_reverse", (c_ptr,), c_void)

py_incref = extern("py_incref", (c_ptr,), c_void)
pcc_gc_init_admitted_ptr_locked = extern("pcc_gc_init_admitted_ptr_locked", (c_ptr, c_ptr), c_int64)
pcc_gc_try_init_ptr_locked = extern("pcc_gc_try_init_ptr_locked", (c_ptr, c_ptr), c_int64)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_dict_keys = extern("py_dict_keys", (c_ptr,), c_ptr)
py_dict_view_list = extern("py_dict_view_list", (c_ptr,), c_ptr)
py_set_items = extern("py_set_items", (c_ptr,), c_ptr)
py_obj_eq = extern("py_obj_eq", (c_ptr, c_ptr), c_int32)
py_str_eq = extern("py_str_eq", (c_ptr, c_ptr), c_int32)
py_int_value_i64 = extern("py_int_value_i64", (c_ptr,), c_int64)
py_method_bound_i64 = extern("py_method_bound_i64", (c_ptr, c_int64), c_int64)
py_iterable_ask_length = extern("py_iterable_ask_length", (c_ptr,), c_int64)
py_range_small_numbers = extern("py_range_small_numbers", (c_ptr, c_ptr), c_int64)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
py_obj_iter_next = extern("py_obj_iter_next", (c_ptr,), c_ptr)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
pcc_gc_try_store_ptr_take = extern("pcc_gc_try_store_ptr_take", (c_ptr, c_ptr, c_ptr), c_int64)
pcc_gc_try_take_ptr = extern("pcc_gc_try_take_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_load_borrowed_ptr = extern("pcc_gc_load_borrowed_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
pcc_gc_resolve_root_slot_unlocked = extern(
    "pcc_gc_resolve_root_slot_unlocked", (c_ptr, c_int64), c_ptr
)
py_runtime_error_if_unset = extern(
    "py_runtime_error_if_unset", (c_ptr, c_ptr), c_void
)
pcc_gc_backend = extern("pcc_gc_backend", (), c_int64)
pcc_gc_native_root_bind_range = extern(
    "pcc_gc_native_root_bind_range", (c_ptr, c_int64), c_ptr
)
pcc_gc_native_root_unbind = extern(
    "pcc_gc_native_root_unbind", (c_ptr,), c_void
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
pcc_gc_retain_plan_prepare_locked = extern(
    "pcc_gc_retain_plan_prepare_locked", (c_ptr, c_ptr), c_ptr
)
pcc_gc_retain_plan_finish = extern(
    "pcc_gc_retain_plan_finish", (c_ptr,), c_void
)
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
pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)
py_dict_clear = extern("py_dict_clear", (c_ptr,), c_void)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_set_clear = extern("py_set_clear", (c_ptr,), c_void)
py_set_is_frozen = extern("py_set_is_frozen", (c_ptr,), c_int64)
py_bytearray_clear = extern("py_bytearray_clear", (c_ptr,), c_void)
py_obj_load_method = extern("py_obj_load_method", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_call_method = extern("py_obj_call_method", (c_ptr, c_ptr, c_ptr), c_ptr)
_pcc_debug_bad_incref = extern("pcc_debug_bad_incref", (c_ptr, c_int32), c_void)
getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)
# What a receiver that is not an exact list gets (py_typed_containers.py).
py_obj_subscript_i64 = extern("py_obj_subscript_i64", (c_ptr, c_int64), c_ptr)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_obj_mul = extern("py_obj_mul", (c_ptr, c_ptr), c_ptr)
py_obj_contains = extern("py_obj_contains", (c_ptr, c_ptr), c_int64)
py_obj_slice = extern("py_obj_slice", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_del_slice = extern("py_obj_del_slice", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_typed_index_store = extern("py_typed_index_store", (c_ptr, c_int64, c_ptr), c_int64)
py_typed_index_insert = extern("py_typed_index_insert", (c_ptr, c_int64, c_ptr), c_void)
py_typed_loop_next = extern("py_typed_loop_next", (c_ptr,), c_ptr)
py_typed_method_call = extern(
    "py_typed_method_call", (c_ptr, c_ptr, c_int64, c_ptr, c_ptr), c_ptr
)
py_typed_method_i64 = extern(
    "py_typed_method_i64", (c_ptr, c_ptr, c_int64, c_ptr, c_ptr), c_int64
)
py_inherited_operand = extern("py_inherited_operand", (c_ptr, c_ptr, c_int64), c_ptr)
py_typed_index_range = extern("py_typed_index_range", (c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_typed_method_run = extern(
    "py_typed_method_run", (c_ptr, c_ptr, c_int64, c_ptr, c_ptr), c_void
)


def _debug_bad_container(o, code: int) -> None:
    if ptr_is_null(getenv(cstr("PCC_DEBUG_RUNTIME"))) == 0:
        _pcc_debug_bad_incref(o, code)


pcc_gc_pointer_is_managed = extern(
    "pcc_gc_pointer_is_managed", (c_ptr,), c_int64
)


def _ptr_can_have_header(o) -> bool:
    """Whether the Python value ``o`` has a readable header.

    Every caller passes a value it holds (an operation's operand or item),
    so ``o`` is NULL, a tagged integer or an object: once the debug cache
    is known off, that is the answer, as _gc0_owner_fast_path's owners and
    pcc_gc_store_root read headers. PCC_DEBUG_RUNTIME validates a value
    before reading its header, so it keeps the provenance probe, which was
    45 of a list.append's 412 instructions and of a list read's 284.
    """
    if load_i32(global_addr("pcc_debug_runtime_enabled_cache"), 0) == 0:
        return ptr_is_null(o) == 0 and is_tagged_int(o) == 0
    return pcc_gc_pointer_is_managed(o) != 0


def _ptr_is_list(o) -> bool:
    if not _ptr_can_have_header(o):
        return False
    return load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_LIST


def _list_lock(lst) -> None:
    """Lock ``lst`` for a transaction on its own length, capacity and items.

    pcc_gc_fix_backend sets pcc_gc_list_container_mode before the first
    object exists: without the refcount provenance probe a transaction takes
    the list's container lock; the probe (whose checked lease path takes the
    graph lock inside a transaction) keeps the graph lock. Every site that
    reads or writes a list's length, capacity or items goes through
    _list_lock or pcc_list_lock, so a list keeps one discipline for the
    process. The flag is read inline here: a mode function was not inlined,
    and its call and entry poll ran twice per transaction. A container-lock
    holder takes no other lock, runs no user code, allocates nothing and
    releases displaced values after unlocking.
    """
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        pcc_container_lock(lst)
        return
    pcc_py_gc_minor_graph_lock()


def _list_unlock(lst) -> None:
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        pcc_container_unlock(lst)
        return
    pcc_py_gc_minor_graph_unlock()


def _list_lock_pair(lst, other) -> None:
    """Lock ``lst`` and ``other`` for one transaction over both.

    ``other`` may be ``lst`` itself (a self-extend), which takes one lock.
    """
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        pcc_container_lock_pair(lst, other)
        return
    pcc_py_gc_minor_graph_lock()


def _list_unlock_pair(lst, other) -> None:
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        pcc_container_unlock_pair(lst, other)
        return
    pcc_py_gc_minor_graph_unlock()


@c_abi_export("pcc_list_lock")
def pcc_list_lock(lst) -> None:
    """_list_lock for the modules outside py_list that touch list internals."""
    _list_lock(lst)


@c_abi_export("pcc_list_unlock")
def pcc_list_unlock(lst) -> None:
    _list_unlock(lst)


def _list_type_ok(lst, code: int) -> bool:
    """Whether ``lst`` is a list, judged by its type tag alone.

    Another thread changes a shared list's length, capacity and items under
    the list's lock; read without it they may come from different updates
    and look inconsistent. _list_is_sane checks them under the lock.
    """
    if ptr_is_null(lst) != 0:
        return False
    if not _ptr_is_list(lst):
        _debug_bad_container(lst, code)
        return False
    return True


def _list_shape_ok(lst, code: int) -> bool:
    """Whether a list's length, capacity and items agree.

    Read under the list's lock, after _list_type_ok accepted the pointer:
    _list_is_sane would repeat the type and provenance probe.
    """
    length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
    capacity: int = load_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET)
    if (
        length < 0
        or capacity < length
        or capacity > 134217728
        or ptr_is_null(load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)) != 0
    ):
        _debug_bad_container(lst, code)
        return False
    return True


def _list_is_sane(lst, code: int) -> bool:
    if ptr_is_null(lst) != 0:
        return False
    if not _ptr_is_list(lst):
        _debug_bad_container(lst, code)
        return False
    length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
    capacity: int = load_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET)
    items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
    if length < 0:
        _debug_bad_container(lst, code)
        return False
    if capacity < length:
        _debug_bad_container(lst, code)
        return False
    if capacity > 134217728:
        _debug_bad_container(lst, code)
        return False
    if ptr_is_null(items) != 0:
        _debug_bad_container(lst, code)
        return False
    return True


def _type_of(obj) -> int:
    if not _ptr_can_have_header(obj):
        if is_tagged_int(obj):
            return PY_TYPE_INT
        return -1
    return load_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET)


def _is_none_or_null(o) -> int:
    if ptr_is_null(o):
        return 1
    if ptr_eq(o, global_load_ptr("py_None")):
        return 1
    return 0


def _int_to_i64_or_zero(o) -> int:
    if ptr_is_null(o) != 0:
        return 0
    if is_tagged_int(o) != 0:
        return untag_int(o)
    if load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_INT:
        return 0
    return py_int_value_i64(o)


# This is an actual no-poll entry, not a normal-poll Python shim. Every
# caller supplies the owning/borrowed role explicitly before publication.
_prepare_moving_root = extern(
    "pcc_list_native_prepare_root", (c_ptr, c_ptr, c_int64), c_int64
)


def _reload_moving_root(slot, handle_slot):
    value = load_ptr(slot, 0)
    if ptr_is_null(load_ptr(handle_slot, 0)) == 0:
        value = pcc_gc_load_ptr(null(), slot)
        store_ptr(slot, 0, value)
    return value


def _finish_moving_root(handle_slot) -> None:
    handle = load_ptr(handle_slot, 0)
    if ptr_is_null(handle) == 0:
        pcc_gc_native_root_unbind(handle)
        store_ptr(handle_slot, 0, null())


def _grow_if_needed(l, want: int):
    # Another carrier may be reading the item array, so growth publishes a
    # replacement array from a synchronized snapshot and revalidation, on
    # GC0 as on the tracing backends.
    if not _ptr_is_list(l):
        _debug_bad_container(l, -102)
        return null()

    owner_slot = stack_alloc(8)
    store_ptr(owner_slot, 0, l)
    owner_handle = null()

    # A retry means another mutator changed the list meanwhile, so the loop
    # makes progress; giving up after a fixed count reported a contended
    # growth as an allocation failure.
    while True:
        locked = load_ptr(owner_slot, 0)
        _list_lock(locked)
        if ptr_is_null(owner_handle) == 0:
            l = pcc_gc_load_ptr(null(), owner_slot)
            store_ptr(owner_slot, 0, l)
        old_items = load_ptr(l, PYLISTOBJECT_ITEMS_OFFSET)
        old_capacity: int = load_i64(l, PYLISTOBJECT_CAPACITY_OFFSET)
        old_length: int = load_i64(l, PYLISTOBJECT_LENGTH_OFFSET)
        _list_unlock(locked)
        if ptr_is_null(old_items) != 0 or old_capacity <= 0:
            break
        if old_length < 0 or old_length > old_capacity or old_capacity > 134217728:
            break
        if old_capacity >= want:
            if ptr_is_null(owner_handle) == 0:
                pcc_gc_native_root_unbind(owner_handle)
            return l
        cap: int = old_capacity
        while cap < want:
            if cap > 134217728:
                cap = -1
                break
            cap = cap * 2
        if cap <= 0:
            break
        new_items = malloc(cap * 8)
        slot_pairs = null()
        # GC0 has no read barrier, relocation or concurrent marking: its
        # owners move to the new array as raw words, with no pair table.
        if (
            ptr_is_null(new_items) != 0
        ):
            free(slot_pairs)
            free(new_items)
            break
        memset(new_items, 0, cap * 8)
        if ptr_is_null(slot_pairs) == 0:
            memset(slot_pairs, 0, old_length * 16)

        locked = load_ptr(owner_slot, 0)
        _list_lock(locked)
        if ptr_is_null(owner_handle) == 0:
            l = pcc_gc_load_ptr(null(), owner_slot)
            store_ptr(owner_slot, 0, l)
        if load_i64(l, PYLISTOBJECT_CAPACITY_OFFSET) >= want:
            # Another mutator grew the array far enough.
            _list_unlock(locked)
            free(slot_pairs)
            free(new_items)
            if ptr_is_null(owner_handle) == 0:
                pcc_gc_native_root_unbind(owner_handle)
            return l
        current_length: int = load_i64(l, PYLISTOBJECT_LENGTH_OFFSET)
        if (
            ptr_eq(load_ptr(l, PYLISTOBJECT_ITEMS_OFFSET), old_items) == 0 or load_i64(l, PYLISTOBJECT_CAPACITY_OFFSET) != old_capacity or current_length < 0 or (current_length > cap)
        ):
            _list_unlock(locked)
            free(slot_pairs)
            free(new_items)
            continue
        # Copy what the list holds now: appends or deletions since the
        # snapshot only change the count (the pair table has room for it).
        old_length = current_length
        retargeted: int = 1
        # Still GC0 under the lock (checked above).
        memmove(new_items, old_items, old_length * 8)
        # The old inline tail remains inside the live list, but it no
        # longer owns these references. Clear it under the transaction.
        old_inline: int = ptr_eq(old_items, ptr_add(l, PYLISTOBJECT_SIZE))
        store_ptr(l, PYLISTOBJECT_ITEMS_OFFSET, new_items)
        store_i64(l, PYLISTOBJECT_CAPACITY_OFFSET, cap)
        if old_inline != 0:
            memset(old_items, 0, 4 * C_POINTER_SIZE)
        _list_unlock(locked)
        if old_inline == 0:
            free(old_items)
        free(slot_pairs)
        if ptr_is_null(owner_handle) == 0:
            pcc_gc_native_root_unbind(owner_handle)
        return l

    if ptr_is_null(owner_handle) == 0:
        pcc_gc_native_root_unbind(owner_handle)
    return null()


@c_abi_export("pcc_list_body_pcc_list_grow_for_mutation")
def _native_body_pcc_list_grow_for_mutation(_native_inputs, want: int):
    l = load_ptr(_native_inputs, 0 * 8)
    return _grow_if_needed(l, want)


def _normalize_index(i: int, length: int, clip: int) -> int:
    if clip != 0:
        if i < 0:
            i = i + length
            if i < 0:
                i = 0
        if i > length:
            i = length
        return i
    if i < 0:
        i = i + length
    if i < 0 or i >= length:
        return -1
    return i


# A new list owns both its header and separately allocated items array. Keep
# the header rooted before malloc/tracking, and preserve TLS across partial
# destruction. The second slot owns only a temporarily suspended exception.
define_global_i32("pcc_list_factory_owned_map", 2)


def _list_factory_finish(slots, success: int):
    error = ptr_add(slots, 8)
    if success == 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(19, cstr("list: out of memory")))
        py_tls_exc_swap_slot(error)
        pcc_gc_store_root(slots, null())
        py_clear_exception()
        py_tls_exc_swap_slot(error)
        pcc_gc_native_frame_unbind_map(slots)
        return null()
    # Successful construction owns this private root. The one collector
    # never moves the value, so the root's owner is taken with no lease or
    # terminal pin (item 2 (d)). No shared list mutation or graph
    # transaction is needed for this handoff.
    pcc_gc_native_frame_unbind_map(slots)
    return pcc_gc_take_slot(slots)


def _list_allocate_unpublished(output, requested: i64) -> i64:
    """Allocate traceable storage in an existing root; defer public tracking.

    On failure the caller preserves its exception while retiring the
    partial owner.
    """
    cap: i64 = requested
    if cap < 4:
        cap = 4
    # A nonmoving container can own its initial four slots in the same
    # allocation. The public header/length/capacity/item-pointer ABI stays
    # identical; only this fresh owner's payload points at its zero-filled
    # tail. A future relocating container must continue to use separate
    # storage until it can retarget this self-relative pointer.
    inline: int = 0
    object_size: int = PYLISTOBJECT_SIZE
    if cap == 4 and load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        inline = 1
        object_size = object_size + 4 * C_POINTER_SIZE
    store_ptr(output, 0, pcc_gc_alloc(object_size, PY_TYPE_LIST, 0))
    if ptr_is_null(load_ptr(output, 0)) != 0:
        return -1
    # Initialize the collector-visible shape before the first parking call.
    l = load_ptr(output, 0)
    store_i64(l, PYLISTOBJECT_LENGTH_OFFSET, 0)
    store_ptr(l, PYLISTOBJECT_ITEMS_OFFSET, null())
    store_i64(l, PYLISTOBJECT_CAPACITY_OFFSET, cap)
    if inline != 0:
        # pcc_gc_alloc zeroes the entire requested object extent.
        store_ptr(l, PYLISTOBJECT_ITEMS_OFFSET, ptr_add(l, PYLISTOBJECT_SIZE))
        return 0
    stride: i64 = i64(C_POINTER_SIZE)
    items = malloc(cap * stride)
    if ptr_is_null(items):
        return -1
    l = load_ptr(output, 0)
    store_ptr(l, PYLISTOBJECT_ITEMS_OFFSET, items)
    return 0


@c_abi_export("pcc_list_body_py_list_new")
def _native_body_py_list_new(initial_capacity: int):
    if initial_capacity > 134217728:
        _debug_bad_container(null(), -100)
        return null()
    if (initial_capacity <= 4 and pcc_gc_counts_alone() != 0
            and load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0):
        # The only thread stops nowhere between the allocation and the return,
        # so no collection comes and the list needs no root. The cell is zero,
        # and with it the length. Without a cell what follows raises the error.
        # pcc/proof/list_birth.py.
        made = pcc_gc_alloc(PYLISTOBJECT_SIZE + 4 * C_POINTER_SIZE, PY_TYPE_LIST, 0)
        if ptr_is_null(made) == 0:
            store_i64(made, PYLISTOBJECT_CAPACITY_OFFSET, 4)
            inline_items = ptr_add(made, PYLISTOBJECT_SIZE)
            store_ptr(made, PYLISTOBJECT_ITEMS_OFFSET, inline_items)
            py_gc_track(made)
            return made
    slots = stack_alloc(16)
    memset(slots, 0, 16)
    pcc_gc_native_frame_bind_map(global_addr("pcc_list_factory_owned_map"), slots)
    status: i64 = _list_allocate_unpublished(slots, i64(initial_capacity))
    if status != 0:
        return _list_factory_finish(slots, 0)
    l = load_ptr(slots, 0)
    py_gc_track(l)
    return _list_factory_finish(slots, 1)


@c_abi_export("py_list_of_values")
def py_list_of_values(items, count: int, given: int):
    """A NEW list of the ``count`` words at ``items``, 1 to 64 of them, or
    NULL with MemoryError.

    The caller gives its reference to the item ``i`` where bit ``i`` of
    ``given`` is set, whatever the answer is; the list takes a new one to
    each other item. pcc/proof/display_of_values.py.
    """
    made = py_list_new(count)
    index: int = 0
    if ptr_is_null(made) != 0:
        while index < count:
            if (logical_shift_right_i64(given, index) & 1) != 0:
                py_decref(load_ptr(items, index * C_POINTER_SIZE))
            index = index + 1
        return null()
    # The list stays empty until all its words are there. Nothing here can
    # stop the thread before that.
    words = load_ptr(made, PYLISTOBJECT_ITEMS_OFFSET)
    while index < count:
        item = load_ptr(items, index * C_POINTER_SIZE)
        if (logical_shift_right_i64(given, index) & 1) == 0:
            py_incref(item)
        store_ptr(words, index * C_POINTER_SIZE, item)
        index = index + 1
    store_i64(made, PYLISTOBJECT_LENGTH_OFFSET, count)
    return made


@c_abi_export("pcc_list_body_py_list_from_static_items")
def _native_body_py_list_from_static_items(items, count: int):
    """Build a list from a static ``[i0, i1, ...]`` pointer array.

    Same contract as py_dict_from_static_pairs / py_tuple_from_static_items:
    every element is a compile-time constant object -- a pooled immortal str
    in the data segment, or a tagged small int -- so the array is immortal
    data and the loop needs no rooting.  The per-element path emitted one
    py_list_append plus the pin/store_root/unpin/release protocol around a
    temporary that was already a constant.
    """
    l = py_list_new(count)
    if ptr_is_null(l):
        return null()
    list_slot = stack_alloc(8)
    store_ptr(list_slot, 0, l)
    index: int = 0
    while index < count:
        py_list_append(load_ptr(list_slot, 0), load_ptr(items, index * 8))
        index = index + 1
    return load_ptr(list_slot, 0)


define_global_i32("pcc_list_construction_error_map", 1)


def _list_owned_construction_failed(output) -> i64:
    error = stack_alloc(C_POINTER_SIZE)
    store_ptr(error, 0, null())
    pcc_gc_native_frame_bind_map(global_addr("pcc_list_construction_error_map"), error)
    if py_err_occurred() == 0:
        py_raise_owned(py_exc_new(19, cstr("list: out of memory")))
    py_tls_exc_swap_slot(error)
    pcc_gc_store_root(output, null())
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    pcc_gc_native_frame_unbind_map(error)
    return -1


@c_abi_export("pcc_list_body_py_list_from_owned_roots")
def _native_body_py_list_from_owned_roots(sources, count: i64, output) -> i64:
    """Consume distinct owning operand roots into a newly allocated list.

    Sources is a stable array of addresses of registered owning roots.
    Output is a distinct, registered empty root. The compiler keeps every
    root registered until this returns. Each consumed source becomes
    empty; on failure the caller still owns output and all remaining sources.
    No existing/shared list is admitted by this construction-only interface.
    """
    if ptr_is_null(output) != 0 or count < 0 or count > 134217728:
        py_runtime_error_if_unset(cstr("py_list_from_owned_roots"), cstr("invalid list construction roots"))
        return -1
    if ptr_is_null(load_ptr(output, 0)) == 0 or (count > 0 and ptr_is_null(sources) != 0):
        py_runtime_error_if_unset(cstr("py_list_from_owned_roots"), cstr("list construction requires empty output"))
        return -1
    status: i64 = _list_allocate_unpublished(output, count)
    if status != 0:
        return _list_owned_construction_failed(output)
    stride: i64 = i64(C_POINTER_SIZE)
    private_gc0: int = 0
    if load_i32(global_addr('pcc_gc_list_container_mode'), 0) != 0:
        private_gc0 = 1
    index: i64 = 0
    while index < count:
        # Reload authoritative roots after the lock's possible parking edge.
        # No raw element pointer crosses a lock release or loop safepoint.
        # No collection scans this private owner concurrently.
        locked = load_ptr(output, 0)
        if private_gc0 == 0:
            _list_lock(locked)
        owner = load_ptr(output, 0)
        source = load_ptr(sources, index * stride)
        value = load_ptr(source, 0)
        if private_gc0 == 0:
            value = pcc_gc_resolve_root_slot_unlocked(source, 0)
        items = load_ptr(owner, PYLISTOBJECT_ITEMS_OFFSET)
        destination = ptr_add(items, index * stride)
        # Exactly one existing owner moves from source to the new field.
        # The list's published length advances only after that field is valid.
        store_ptr(destination, 0, value)
        store_ptr(source, 0, null())
        store_i64(owner, PYLISTOBJECT_LENGTH_OFFSET, index + 1)
        if private_gc0 == 0:
            _list_unlock(locked)
        index += 1
    # The complete list becomes publicly tracked only after all input owners
    # have moved. Collector-safe partial shape alone is not a privacy proof.
    owner = load_ptr(output, 0)
    py_gc_track(owner)
    return 0


def _append_rooted(lst, item) -> int:
    """Commit against the current length; prepare capacity outside the lock.

    Store-plan finish and moving-root teardown happen after unlocking, so
    refcount callbacks and collector bookkeeping cannot run in the commit.
    """
    list_slot = stack_alloc(8)
    list_handle_slot = stack_alloc(8)
    item_slot = stack_alloc(8)
    item_handle_slot = stack_alloc(8)
    store_ptr(list_slot, 0, lst)
    store_ptr(item_slot, 0, item)
    if _prepare_moving_root(list_slot, list_handle_slot, 0) != 0:
        return -1
    if _prepare_moving_root(item_slot, item_handle_slot, 0) != 0:
        _finish_moving_root(list_handle_slot)
        return -1
    result: int = _append_rooted_slots(
        list_slot, item_slot, list_handle_slot, item_handle_slot
    )
    _finish_moving_root(item_handle_slot)
    _finish_moving_root(list_handle_slot)
    return result


def _append_rooted_slots(
    list_slot, item_slot, list_handle_slot, item_handle_slot,
    caller_item_root: int = 0,
) -> int:
    """Append through existing authoritative roots without taking them over.

    Registration and teardown belong to the caller. The list retains the
    caller's address protection across the raw growth entry, just as at the
    public append boundary; item addresses are reloaded under the graph lock.
    """
    store_plan = stack_alloc(128)
    result: int = -1
    while True:
        pcc_gc_store_ptr_plan_init(
            store_plan, load_ptr(list_slot, 0), pcc_gc_backend()
        )
        # The list lock serializes mutations.
        locked = load_ptr(list_slot, 0)
        _list_lock(locked)
        if caller_item_root != 0:
            # The caller's list root survives growth. The item stays in its
            # traced owner until this transaction retains it into the list;
            # no raw item address crosses unlock or a growth allocation.
            lst = load_ptr(list_slot, 0)
            if caller_item_root == 2:
                item = pcc_gc_load_borrowed_ptr(null(), item_slot)
            else:
                item = pcc_gc_load_ptr(null(), item_slot)
        else:
            lst = _reload_moving_root(list_slot, list_handle_slot)
            item = _reload_moving_root(item_slot, item_handle_slot)
        if not _list_is_sane(lst, -101):
            _list_unlock(locked)
            result = -2
            break
        length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
        capacity: int = load_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET)
        if length < capacity:
            items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
            slot = ptr_add(items, length * 8)
            store_ptr(slot, 0, null())
            committed: int = pcc_gc_store_ptr_plan_commit_locked(
                store_plan, lst, slot, item
            )
            if committed != 0:
                store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length + 1)
            _list_unlock(locked)
            pcc_gc_store_ptr_plan_finish(store_plan)
            result = 0
            break
        _list_unlock(locked)
        # Another mutator may grow or append while this allocation runs.
        # Growth revalidates its snapshot, and the next commit reloads length.
        grown = _grow_if_needed(lst, length + 1)
        if ptr_is_null(grown) != 0:
            break
        store_ptr(list_slot, 0, grown)
    return result


def _container_fast_admitted() -> int:
    """Whether container transactions run under the list's own lock."""
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        return 0
    return load_i32(global_addr("pcc_gc_refcount_atomic"), 0)


def _append_mode_admitted_locked() -> int:
    """Admit the atomic initialization once for this locked append transaction."""
    if atomic_load_i64(global_addr("pcc_gc_foreign_lease_active"), 0, "acquire") < 0:
        return 0
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        return 0
    if (load_i32(global_addr('pcc_gc_refcount_atomic'), 0) == 0):
        return 0
    return 1


def _is_list_alone(lst) -> int:
    """Whether ``lst`` is a list that no other thread and no deallocation is
    about to change."""
    if pcc_gc_counts_alone() == 0 or ptr_is_null(lst) != 0 or is_tagged_int(lst) != 0:
        return 0
    return (
        load_i32(lst, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_LIST
        and (load_i32(lst, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_DEALLOCATING) == 0
    )


@c_abi_export("pcc_list_item_alone")
def pcc_list_item_alone(lst, i: int):
    """``lst[i]`` (a new reference) while the process has one thread; NULL
    when the ordinary way has to decide, and then nothing has happened: no
    list, no such item, or an item that is no ordinary object. The lock that
    is left out keeps other threads away. pcc/proof/lone_list.py."""
    if _is_list_alone(lst) == 0:
        return null()
    length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
    if i < 0:
        i = i + length
    if i < 0 or i >= length:
        return null()
    item = load_ptr(load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET), i * C_POINTER_SIZE)
    if is_tagged_int(item) != 0:
        return item
    if ptr_is_null(item) != 0 or pcc_gc_hold_alone(item) == 0:
        return null()
    return item


@c_abi_export("pcc_item_borrow_alone")
def pcc_item_borrow_alone(box, index):
    """``box[index]`` of a list or a tuple, BORROWED, for a program that looks
    at it before it does anything else; NULL when the ordinary way has to
    decide, and then nothing has happened: another container, an index that is
    no small int, or no such item. pcc/proof/borrowed_reads.py."""
    if pcc_gc_counts_alone() == 0 or ptr_is_null(box) != 0 or is_tagged_int(box) != 0 or is_tagged_int(index) == 0:
        return null()
    if (load_i32(box, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_DEALLOCATING) != 0:
        return null()
    length: int = 0
    items = null()
    tag: int = load_i32(box, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_LIST:
        length = load_i64(box, PYLISTOBJECT_LENGTH_OFFSET)
        items = load_ptr(box, PYLISTOBJECT_ITEMS_OFFSET)
    elif tag == PY_TYPE_TUPLE:
        length = load_i64(box, PYTUPLEOBJECT_LEN_OFFSET)
        items = ptr_add(box, PYTUPLEOBJECT_ITEMS_OFFSET)
    else:
        return null()
    i: int = untag_int(index)
    if i < 0:
        i = i + length
    if i < 0 or i >= length:
        return null()
    return load_ptr(items, i * C_POINTER_SIZE)


@c_abi_export("pcc_item_float_write_over")
def pcc_item_float_write_over(box, index, value: float) -> int:
    """``box[index] = value`` where the float in the list takes the value: 1. 0
    when the ordinary store has to do it, and then nothing has happened."""
    held = pcc_item_borrow_alone(box, index)
    if ptr_is_null(held) != 0 or load_i32(box, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_LIST:
        return 0
    return pcc_float_write_over(held, value)


def _bytes_extreme(source, want_max: int):
    """max() or min() of a bytes object, NULL when it is empty."""
    length: int = load_i64(source, PYBYTESOBJECT_BYTE_LEN_OFFSET)
    if length == 0:
        return null()
    most: int = load_i8(source, PYBYTESOBJECT_DATA_OFFSET) & 255
    end: int = 255 if want_max != 0 else 0
    index: int = 1
    while index < length and most != end:
        byte: int = load_i8(source, PYBYTESOBJECT_DATA_OFFSET + index) & 255
        if want_max != 0:
            if byte > most:
                most = byte
        elif byte < most:
            most = byte
        index = index + 1
    return tag_int(most)


@c_abi_export("pcc_numbers_extreme_alone")
def pcc_numbers_extreme_alone(source, want_max: int):
    """min() or max() of a bytes object, a tuple, or a list while the process
    has one thread, that has only small ints or only floats: a new reference to
    the first item that no other one is below or above. NULL when the ordinary
    way has to decide. No code of the program runs, so nothing changes meanwhile."""
    if ptr_is_null(source) != 0 or is_tagged_int(source) != 0:
        return null()
    items = ptr_add(source, PYTUPLEOBJECT_ITEMS_OFFSET)
    length: int = 0
    if load_i32(source, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE:
        length = load_i64(source, PYTUPLEOBJECT_LEN_OFFSET)
    elif load_i32(source, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_BYTES:
        return _bytes_extreme(source, want_max)
    elif _is_list_alone(source) != 0:
        length = load_i64(source, PYLISTOBJECT_LENGTH_OFFSET)
        items = load_ptr(source, PYLISTOBJECT_ITEMS_OFFSET)
    if length == 0:
        return null()
    index: int = 1
    best: int = 0
    word: int = load_i64(items, 0)
    if word & 1 != 0:
        top: int = word
        while index < length:
            word = load_i64(items, index * C_POINTER_SIZE)
            if word & 1 == 0:
                return null()
            if want_max != 0:
                if word > top:
                    top = word
            elif word < top:
                top = word
            index = index + 1
        return int_to_ptr(top)
    if word == 0 or load_i32(int_to_ptr(word), PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FLOAT:
        return null()
    high: float = load_f64(int_to_ptr(word), PYFLOATOBJECT_VALUE_OFFSET)
    while index < length:
        word = load_i64(items, index * C_POINTER_SIZE)
        if word & 1 != 0 or word == 0 or load_i32(int_to_ptr(word), PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FLOAT:
            return null()
        value: float = load_f64(int_to_ptr(word), PYFLOATOBJECT_VALUE_OFFSET)
        if want_max != 0:
            if value > high:
                high = value
                best = index
        elif value < high:
            high = value
            best = index
        index = index + 1
    found = load_ptr(items, best * C_POINTER_SIZE)
    py_incref(found)
    return found


@c_abi_export("pcc_list_append_alone")
def pcc_list_append_alone(lst, item) -> int:
    """``lst.append(item)`` where the list has room, while the process has one
    thread; 0 when the ordinary way has to decide, and then nothing has
    happened."""
    if ptr_is_null(item) != 0 or _is_list_alone(lst) == 0:
        return 0
    length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
    if length >= load_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET):
        return 0
    if is_tagged_int(item) == 0 and pcc_gc_hold_alone(item) == 0:
        return 0
    store_ptr(load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET), length * C_POINTER_SIZE, item)
    store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length + 1)
    return 1


@c_abi_export("pcc_list_append_take")
def pcc_list_append_take(lst, item) -> None:
    """``lst.append(item)`` of a value that the caller owns: the list takes
    that reference over, or it is let go of when the append raises."""
    if ptr_is_null(item) == 0 and _is_list_alone(lst) != 0:
        length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
        if length < load_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET):
            store_ptr(load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET), length * C_POINTER_SIZE, item)
            store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length + 1)
            return
    py_list_append(lst, item)
    py_decref(item)


@c_abi_export("pcc_list_store_alone")
def pcc_list_store_alone(lst, i: int, item) -> int:
    """``lst[i] = item`` while the process has one thread; 0 when the ordinary
    way has to decide, and then nothing has happened. The last step lets go of
    the item that was there."""
    if ptr_is_null(item) != 0 or _is_list_alone(lst) == 0:
        return 0
    length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
    if i < 0:
        i = i + length
    if i < 0 or i >= length:
        return 0
    if pcc_gc_store_alone(ptr_add(load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET), i * C_POINTER_SIZE), item) == 0:
        return 0
    return 1


@c_abi_export("pcc_list_pop_alone")
def pcc_list_pop_alone(lst, i: int):
    """``lst.pop(i)`` while the process has one thread: the reference that the
    list had. NULL when the ordinary way has to decide, and then nothing has
    happened."""
    if _is_list_alone(lst) == 0:
        return null()
    length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
    if i < 0:
        i = i + length
    if i < 0 or i >= length:
        return null()
    items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
    item = load_ptr(items, i * C_POINTER_SIZE)
    if ptr_is_null(item) != 0:
        return null()
    if i < length - 1:
        memmove(ptr_add(items, i * C_POINTER_SIZE), ptr_add(items, (i + 1) * C_POINTER_SIZE), (length - i - 1) * C_POINTER_SIZE)
    store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length - 1)
    return item


# How many places pcc_list_same_run looks at in one transaction.
_SAME_RUN_PLACES = 4096


@c_abi_export("pcc_list_same_run")
def pcc_list_same_run(a, b, first: int) -> int:
    """The first place from ``first`` where two lists do not have the same
    object or two that are plainly equal, or the length of the shorter list.

    A comparison goes on from there with owners of the two items, because an
    ``__eq__`` may have to decide. Nothing here runs code of the program, so
    the locks of the two lists keep the items.
    """
    position: int = first
    going: int = 1
    while going == 1:
        _list_lock_pair(a, b)
        length: int = load_i64(a, PYLISTOBJECT_LENGTH_OFFSET)
        other: int = load_i64(b, PYLISTOBJECT_LENGTH_OFFSET)
        if other < length:
            length = other
        last: int = position + _SAME_RUN_PLACES
        if last >= length:
            last = length
            going = 0
        items_a = load_ptr(a, PYLISTOBJECT_ITEMS_OFFSET)
        items_b = load_ptr(b, PYLISTOBJECT_ITEMS_OFFSET)
        alike: int = 1
        while position < last and alike == 1:
            left = load_ptr(items_a, position * C_POINTER_SIZE)
            right = load_ptr(items_b, position * C_POINTER_SIZE)
            if ptr_eq(left, right) == 0:
                alike = 0
                if ptr_is_null(left) == 0 and ptr_is_null(right) == 0:
                    alike = pcc_plain_key_eq_locked(left, right, 0)
            if alike == 1:
                position = position + 1
        if alike != 1:
            going = 0
        _list_unlock_pair(a, b)
    return position


def _append_existing_capacity_gc0(list_slot, item_slot) -> int:
    """One nonparking transaction for an existing private append position."""
    locked = load_ptr(list_slot, 0)
    _list_lock(locked)
    # Admit once under the lock that also protects length and the new slot.
    if _append_mode_admitted_locked() == 0:
        _list_unlock(locked)
        return 0
    # Nonmoving GC0 and the graph lock protect these existing roots and the
    # items buffer. A failed attempt exposes no raw pointer to the caller.
    lst = load_ptr(list_slot, 0)
    if not _list_is_sane(lst, -101):
        _list_unlock(locked)
        return -2
    if (load_i32(lst, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_DEALLOCATING) != 0:
        _list_unlock(locked)
        return 0
    length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
    capacity: int = load_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET)
    if length >= capacity:
        full_items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
        _list_unlock(locked)
        return _append_grow_gc0(list_slot, item_slot, full_items, capacity)
    items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
    result: int = pcc_gc_init_admitted_ptr_locked(ptr_add(items, length * C_POINTER_SIZE), item_slot)
    if result != 0:
        store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length + 1)
    _list_unlock(locked)
    return result


def _append_grow_gc0(list_slot, item_slot, old_items, old_capacity: int) -> int:
    """Double a full GC0 list's owner array and take the append with it.

    The general route was four more graph transactions. The new
    array is allocated outside the lock; the commit rechecks that the list
    still owns the same array and capacity, copies the owners as raw words
    (as _grow_if_needed does on GC0), publishes the array and retains the
    item into the first free position. Any change in between, or a failed
    retain, leaves the general path, which finds the room or grows again.
    """
    if ptr_is_null(old_items) != 0 or old_capacity <= 0 or old_capacity > 67108864:
        return 0
    new_capacity: int = old_capacity * 2
    new_items = malloc(new_capacity * C_POINTER_SIZE)
    if ptr_is_null(new_items) != 0:
        return 0
    locked = load_ptr(list_slot, 0)
    _list_lock(locked)
    if _append_mode_admitted_locked() == 0:
        _list_unlock(locked)
        free(new_items)
        return 0
    lst = load_ptr(list_slot, 0)
    if not _list_is_sane(lst, -101):
        _list_unlock(locked)
        free(new_items)
        return -2
    length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
    if ((load_i32(lst, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_DEALLOCATING) != 0
            or ptr_eq(load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET), old_items) == 0
            or load_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET) != old_capacity
            or length < 0 or length > old_capacity):
        _list_unlock(locked)
        free(new_items)
        return 0
    memmove(new_items, old_items, length * C_POINTER_SIZE)
    memset(ptr_add(new_items, length * C_POINTER_SIZE), 0, (new_capacity - length) * C_POINTER_SIZE)
    old_inline: int = ptr_eq(old_items, ptr_add(lst, PYLISTOBJECT_SIZE))
    store_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET, new_items)
    store_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET, new_capacity)
    if old_inline != 0:
        memset(old_items, 0, 4 * C_POINTER_SIZE)
    result: int = pcc_gc_init_admitted_ptr_locked(ptr_add(new_items, length * C_POINTER_SIZE), item_slot)
    if result != 0:
        store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length + 1)
    _list_unlock(locked)
    if old_inline == 0:
        free(old_items)
    return result


@c_abi_export("pcc_list_body_py_list_append_from_slots")
def _native_body_py_list_append_from_slots(list_slot, item_slot, borrowed_mask: int) -> None:
    """Borrow stable source slots without adding another root.

    Both source addresses stay valid for the call. They are traced owning or
    unchanged borrowed roots; a compiler-proven permanent item may use a plain
    stack slot. Bit 0/1 records a borrowed list/item, never an exact-type claim.
    The item is loaded under the graph lock immediately before the existing
    retaining commit; the one collector moves neither across growth.
    """
    appended: int = _append_existing_capacity_gc0(list_slot, item_slot)
    if appended > 0:
        return
    if appended != 0:
        if not _ptr_is_list(load_ptr(list_slot, 0)):
            py_typed_method_run(
                load_ptr(list_slot, 0), cstr("append"), 1, load_ptr(item_slot, 0), null()
            )
        return
    item_kind: int = 1
    if (borrowed_mask & 2) != 0:
        item_kind = 2
    result: int = _append_rooted_slots(
        list_slot, item_slot, null(), null(), item_kind
    )
    if result == -1:
        py_raise_owned(py_exc_new(19, cstr("list append: out of memory")))


@c_abi_export("pcc_list_body_py_list_append")
def _native_body_py_list_append(_native_inputs) -> None:
    lst = load_ptr(_native_inputs, 0 * 8)
    item = load_ptr(_native_inputs, 1 * 8)
    if ptr_is_null(lst) != 0:
        return
    # GC0's container-lock transaction, the one compiled appends take. (The
    # single-thread path that stood here never ran: the runtime is always
    # threaded.) The caller's references keep both objects alive and GC0
    # moves nothing, so plain cells can stand in for the operand slots. A
    # 0 leaves the general path below.
    if ptr_is_null(item) == 0:
        cells = stack_alloc(16)
        store_ptr(cells, 0, lst)
        store_ptr(cells, 8, item)
        appended: int = _append_existing_capacity_gc0(cells, ptr_add(cells, 8))
        if appended > 0:
            return
        if appended != 0:
            if not _ptr_is_list(lst):
                py_typed_method_run(lst, cstr("append"), 1, item, null())
            return
    if _append_rooted(lst, item) == -1:
        py_raise_owned(py_exc_new(19, cstr("list append: out of memory")))


@c_abi_export("pcc_list_body_py_list_append_fresh_native_instance")
def _native_body_py_list_append_fresh_native_instance(_native_inputs) -> None:
    lst = load_ptr(_native_inputs, 0 * 8)
    item = load_ptr(_native_inputs, 1 * 8)
    py_list_append(lst, item)


@c_abi_export("pcc_list_body_py_list_get")
def _native_body_py_list_get(_native_inputs, i: int):
    lst = load_ptr(_native_inputs, 0 * 8)
    if not _list_type_ok(lst, -103):
        return null()
    taken = stack_alloc(8)
    fast = _list_get_gc0(lst, i, 0, taken)
    if load_i64(taken, 0) != 0:
        return fast
    return _list_get_owned_rooted(lst, i, 0)


@c_abi_export("pcc_list_body_py_list_loop_item")
def _native_body_py_list_loop_item(_native_inputs, i: int):
    """One step of a loop over what py_list_loop_source gave: an item of an
    exact list, or the next item of an iterator; NULL ends the loop."""
    lst = load_ptr(_native_inputs, 0 * 8)
    if not _ptr_is_list(lst):
        return py_typed_loop_next(lst)
    taken = stack_alloc(8)
    fast = _list_get_gc0(lst, i, 0, taken)
    if load_i64(taken, 0) != 0:
        return fast
    return _list_get_owned_rooted(lst, i, 0)


@c_abi_export("pcc_list_body_py_list_getitem")
def _native_body_py_list_getitem(_native_inputs, i: int):
    lst = load_ptr(_native_inputs, 0 * 8)
    if not _list_type_ok(lst, -103):
        return py_obj_subscript_i64(lst, i)
    taken = stack_alloc(8)
    fast = _list_get_gc0(lst, i, 1, taken)
    if load_i64(taken, 0) != 0:
        return fast
    return _list_get_owned_rooted(lst, i, 1)


def _list_get_gc0(lst, i: int, raising: int, taken):
    """GC0's container-lock read: the owner under the writers' lock.

    Shared list fields can be replaced while a reader acquires its owner,
    so the item is loaded and retained (one atomic add) under the list's
    lock, as appends store it. ``taken`` says whether this answered (a value,
    or an index error); otherwise the general rooted path runs. (The
    single-thread reads that stood in both callers never ran: the runtime
    is always threaded.)
    """
    store_i64(taken, 0, 0)
    if _container_fast_admitted() == 0:
        return null()
    _list_lock(lst)
    if (load_i32(lst, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_DEALLOCATING) != 0:
        _list_unlock(lst)
        return null()
    index: int = _normalize_index(i, load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET), 0)
    if index < 0:
        _list_unlock(lst)
        store_i64(taken, 0, 1)
        if raising != 0:
            py_raise_owned(py_exc_new(5, cstr("list index out of range")))
        return null()
    cell = stack_alloc(8)
    store_ptr(cell, 0, null())
    source = ptr_add(load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET), index * C_POINTER_SIZE)
    if pcc_gc_try_init_ptr_locked(cell, source) == 0:
        _list_unlock(lst)
        return null()
    _list_unlock(lst)
    store_i64(taken, 0, 1)
    return load_ptr(cell, 0)


def _list_get_owned_rooted(lst, i: int, raising: int):
    list_slot = stack_alloc(8)
    store_ptr(list_slot, 0, lst)
    result_slot = stack_alloc(8)
    store_ptr(result_slot, 0, null())
    result_handle = null()
    retain_plan = stack_alloc(56)
    locked = load_ptr(list_slot, 0)
    _list_lock(locked)
    lst = load_ptr(list_slot, 0)
    if not _list_shape_ok(lst, -103):
        _list_unlock(locked)
        if ptr_is_null(result_handle) == 0:
            pcc_gc_native_root_unbind(result_handle)
        return null()
    length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
    idx: int = _normalize_index(i, length, 0)
    if idx < 0:
        _list_unlock(locked)
        if ptr_is_null(result_handle) == 0:
            pcc_gc_native_root_unbind(result_handle)
        if raising != 0:
            py_raise_owned(py_exc_new(5, cstr("list index out of range")))
        return null()
    items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
    v = pcc_gc_load_ptr(lst, ptr_add(items, idx * 8))
    v = pcc_gc_retain_plan_prepare_locked(retain_plan, v)
    store_ptr(result_slot, 0, v)
    _list_unlock(locked)
    pcc_gc_retain_plan_finish(retain_plan)
    if ptr_is_null(result_handle) != 0:
        # Nothing moves: return the retained owner directly.
        return v
    return _list_get_finish(result_slot, result_handle)


def _list_get_finish(result_slot, result_handle):
    pcc_gc_native_root_unbind(result_handle)
    # No callback/park/refcount change after removing the last result root.
    return pcc_gc_take_slot(result_slot)


@c_abi_export("pcc_list_body_py_list_get_i64")
def _native_body_py_list_get_i64(_native_inputs, i: int) -> int:
    lst = load_ptr(_native_inputs, 0 * 8)
    if ptr_is_null(lst) != 0:
        return 0
    # The owning field and its boxed integer can be retired by replacement;
    # growth can also retire the items buffer. Keep conversion inside the
    # writer's transaction.
    list_slot = stack_alloc(8)
    store_ptr(list_slot, 0, lst)
    locked = load_ptr(list_slot, 0)
    _list_lock(locked)
    lst = load_ptr(list_slot, 0)
    length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
    idx: int = _normalize_index(i, length, 0)
    if idx < 0:
        _list_unlock(locked)
        return 0
    items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
    v = pcc_gc_load_ptr(lst, ptr_add(items, idx * 8))
    result: int = _int_to_i64_or_zero(v)
    _list_unlock(locked)
    return result


@c_abi_export("pcc_list_body_py_list_get_i64_nonnegative")
def _native_body_py_list_get_i64_nonnegative(_native_inputs, i: int) -> int:
    lst = load_ptr(_native_inputs, 0 * 8)
    if ptr_is_null(lst) != 0:
        return 0
    list_slot = stack_alloc(8)
    store_ptr(list_slot, 0, lst)
    locked = load_ptr(list_slot, 0)
    _list_lock(locked)
    lst = load_ptr(list_slot, 0)
    length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
    if i < 0 or i >= length:
        _list_unlock(locked)
        return 0
    items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
    v = pcc_gc_load_ptr(lst, ptr_add(items, i * 8))
    result: int = _int_to_i64_or_zero(v)
    _list_unlock(locked)
    return result


def _list_set_item_transaction(lst, i: int, item) -> int:
    if not _list_type_ok(lst, -104):
        return -1
    # The root-copy reader retains the selected owning field under the
    # graph lock. Its writer must use the same transaction so replacement
    # cannot retire that owner between the reader's load and retain.
    list_slot = stack_alloc(8)
    item_slot = stack_alloc(8)
    store_ptr(list_slot, 0, lst)
    store_ptr(item_slot, 0, item)
    backend: int = pcc_gc_backend()
    store_plan = stack_alloc(128)
    pcc_gc_store_ptr_plan_init(
        store_plan, load_ptr(list_slot, 0), backend
    )
    locked = load_ptr(list_slot, 0)
    _list_lock(locked)
    lst = load_ptr(list_slot, 0)
    item = load_ptr(item_slot, 0)
    length: int = -1
    if _list_shape_ok(lst, -104):
        length = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
    idx: int = _normalize_index(i, length, 0)
    if length < 0 or idx < 0:
        _list_unlock(locked)
        pcc_gc_store_ptr_plan_finish(store_plan)
        return -1
    items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
    committed: int = pcc_gc_store_ptr_plan_commit_locked(
        store_plan, lst, ptr_add(items, idx * 8), item
    )
    _list_unlock(locked)
    pcc_gc_store_ptr_plan_finish(store_plan)
    if committed == 0:
        return -1
    return 0


@c_abi_export("pcc_list_body_py_list_set")
def _native_body_py_list_set(_native_inputs, i: int) -> None:
    lst = load_ptr(_native_inputs, 0 * 8)
    item = load_ptr(_native_inputs, 1 * 8)
    _list_set_item_transaction(lst, i, item)


@c_abi_export("pcc_list_body_py_list_get_for_frame")
def _native_body_py_list_get_for_frame(_native_inputs, i: int):
    lst = load_ptr(_native_inputs, 0 * 8)
    if not _list_is_sane(lst, -103):
        return null()
    index: int = _normalize_index(i, load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET), 0)
    if index < 0:
        return null()
    items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
    return pcc_gc_try_take_ptr(lst, ptr_add(items, index * 8))


@c_abi_export("pcc_list_body_py_list_set_from_owned_root")
def _native_body_py_list_set_from_owned_root(_native_inputs, i: int, source_slot, owned_flag) -> None:
    lst = load_ptr(_native_inputs, 0 * 8)
    if ptr_is_null(source_slot) or ptr_is_null(owned_flag):
        return
    item = load_ptr(source_slot, 0)
    if (load_i8(owned_flag, 0) & 1) != 0 and _list_is_sane(lst, -104):
        index: int = _normalize_index(i, load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET), 0)
        if index >= 0:
            items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
            if pcc_gc_try_store_ptr_take(lst, ptr_add(items, index * 8), item) != 0:
                store_i8(owned_flag, 0, 0)
                return
    py_list_set(lst, i, item)
    return


@c_abi_export("pcc_list_body_py_list_setitem")
def _native_body_py_list_setitem(_native_inputs, i: int) -> int:
    lst = load_ptr(_native_inputs, 0 * 8)
    item = load_ptr(_native_inputs, 1 * 8)
    if not _ptr_is_list(lst):
        return py_typed_index_store(lst, i, item)
    if _list_set_item_transaction(lst, i, item) != 0:
        py_raise_owned(py_exc_new(5, cstr("list assignment index out of range")))  # PY_EXC_INDEXERROR
        return -1
    return 0


@c_abi_export("pcc_list_body_py_list_len")
def _native_body_py_list_len(_native_inputs) -> int:
    lst = load_ptr(_native_inputs, 0 * 8)
    if ptr_is_null(lst) != 0:
        return 0
    # A list that cannot move while this thread runs: its length is one
    # word.
    return load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)


_LIST_CONCAT_LEFT = 0
_LIST_CONCAT_RIGHT = 1
_LIST_CONCAT_RESULT = 2
_LIST_CONCAT_ITEM = 3
_LIST_CONCAT_ERROR = 4
_LIST_CONCAT_SLOT_COUNT = 5


def _list_concat_gc0(a, b):
    """a + b as one transaction over both lists (GC0).

    The new list is private: its room is allocated before locking and
    rechecked under the locks, and lists that grew meanwhile are copied
    again at their new lengths.
    """
    want: int = 4
    out = null()
    done: int = 0
    while done == 0:
        out = py_list_new(want)
        if ptr_is_null(out):
            if py_err_occurred() == 0:
                py_raise_owned(py_exc_new(19, cstr("list concat: out of memory")))
            return null()
        _list_lock_pair(a, b)
        if not _list_shape_ok(a, -106) or not _list_shape_ok(b, -106):
            _list_unlock_pair(a, b)
            py_decref(out)
            return null()
        left: int = load_i64(a, PYLISTOBJECT_LENGTH_OFFSET)
        right: int = load_i64(b, PYLISTOBJECT_LENGTH_OFFSET)
        if left + right <= load_i64(out, PYLISTOBJECT_CAPACITY_OFFSET):
            out_items = load_ptr(out, PYLISTOBJECT_ITEMS_OFFSET)
            pcc_gc_share_run(load_ptr(a, PYLISTOBJECT_ITEMS_OFFSET), left, 1, out_items)
            pcc_gc_share_run(load_ptr(b, PYLISTOBJECT_ITEMS_OFFSET), right, 1, ptr_add(out_items, left * C_POINTER_SIZE))
            store_i64(out, PYLISTOBJECT_LENGTH_OFFSET, left + right)
            done = 1
        want = left + right
        _list_unlock_pair(a, b)
        if done == 0:
            py_decref(out)
    return out


@c_abi_export("pcc_list_body_py_list_concat")
def _native_body_py_list_concat(_native_inputs):
    a = load_ptr(_native_inputs, 0 * 8)
    b = load_ptr(_native_inputs, 1 * 8)
    if not _list_type_ok(a, -106) or not _list_type_ok(b, -106):
        return null()
    return _list_concat_gc0(a, b)


def _list_snapshot_gc0(src, repeat_count: int, code: int):
    """A new list holding ``src``'s items ``repeat_count`` times (GC0).

    One transaction on the source copies a consistent snapshot. The new list
    stays private until returned and needs no lock; its room is allocated
    before locking (an allocation can collect) and rechecked under the lock,
    so a source that grew meanwhile is copied again at its new length. A
    result longer than a list can hold raises MemoryError, as CPython does.
    """
    want: int = 0
    out = null()
    done: int = 0
    while done == 0:
        room: int = want
        if room <= 0:
            room = 4
        out = py_list_new(room)
        if ptr_is_null(out):
            return null()
        locked = src
        _list_lock(locked)
        if not _list_shape_ok(src, code):
            _list_unlock(locked)
            py_decref(out)
            return null()
        length: int = load_i64(src, PYLISTOBJECT_LENGTH_OFFSET)
        total: int = 0
        if length > 0 and repeat_count > 0:
            if repeat_count > 134217728 // length:
                total = -1
            else:
                total = length * repeat_count
        if total >= 0 and total <= load_i64(out, PYLISTOBJECT_CAPACITY_OFFSET):
            if total > 0:
                pcc_gc_share_run(
                    load_ptr(src, PYLISTOBJECT_ITEMS_OFFSET), length, repeat_count, load_ptr(out, PYLISTOBJECT_ITEMS_OFFSET))
            store_i64(out, PYLISTOBJECT_LENGTH_OFFSET, total)
            done = 1
        want = total
        _list_unlock(locked)
        if done == 0:
            py_decref(out)
            if want < 0:
                py_raise_owned(py_exc_new(19, cstr("list repeat: out of memory")))  # PY_EXC_MEMORYERROR
                return null()
    return out


@c_abi_export("pcc_list_body_py_list_copy")
def _native_body_py_list_copy(_native_inputs):
    src = load_ptr(_native_inputs, 0 * 8)
    if not _list_type_ok(src, -106):
        if ptr_is_null(src) != 0:
            return null()
        return py_typed_method_call(src, cstr("copy"), 0, null(), null())
    return _list_snapshot_gc0(src, 1, -106)


@c_abi_export("pcc_list_body_py_list_repeat")
def _native_body_py_list_repeat(_native_inputs, count: int):
    src = load_ptr(_native_inputs, 0 * 8)
    if not _list_type_ok(src, -107):
        if ptr_is_null(src) != 0:
            return null()
        times = py_int_from_i64(count)
        repeated = py_obj_mul(src, times)
        py_decref(times)
        return repeated
    real_count: int = count
    if real_count < 0:
        real_count = 0
    return _list_snapshot_gc0(src, real_count, -107)


def _list_eq_at_callback(
    list_slot,
    query_slot,
    candidate_slot,
    index: int,
    keep_equal: int = 0,
) -> int:
    # With keep_equal, an equal candidate stays retained in candidate_slot
    # for the caller; every other outcome releases it here.
    retain_plan = stack_alloc(56)
    locked = load_ptr(list_slot, 0)
    _list_lock(locked)
    lst = load_ptr(list_slot, 0)
    length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
    if index < 0 or index >= length:
        _list_unlock(locked)
        return 2
    items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
    candidate = pcc_gc_load_ptr(lst, ptr_add(items, index * 8))
    candidate = pcc_gc_retain_plan_prepare_locked(retain_plan, candidate)
    store_ptr(candidate_slot, 0, candidate)
    _list_unlock(locked)
    pcc_gc_retain_plan_finish(retain_plan)

    query = load_ptr(query_slot, 0)
    equal: int = py_obj_eq(load_ptr(candidate_slot, 0), query)
    had_error: int = py_err_occurred()

    if keep_equal == 0 or equal == 0 or had_error != 0:
        pcc_py_gc_minor_graph_lock()
        candidate = pcc_gc_load_ptr(null(), candidate_slot)
        store_ptr(candidate_slot, 0, null())
        pcc_py_gc_minor_graph_unlock()
        py_decref(candidate)
    if had_error != 0:
        return -1
    if equal != 0:
        return 1
    return 0


def _list_scan_simple_locked(
    list_slot, query_slot,
    start: int, stop: int, index_slot,
) -> int:
    """Compare from ``start`` while no callback can decide, in one transaction.

    Returns 1 with the first equal element's index in index_slot, 2 with the
    index of the first element whose comparison may run a callback (the
    caller compares it through the per-element protocol), 0 when no element
    before ``stop`` (the end when negative) is equal, or -1 when the list
    fails its sanity check.
    """
    locked = load_ptr(list_slot, 0)
    _list_lock(locked)
    lst = load_ptr(list_slot, 0)
    if not _list_shape_ok(lst, -108):
        _list_unlock(locked)
        return -1
    query = load_ptr(query_slot, 0)
    query_kind: int = 0
    if is_tagged_int(query) != 0:
        query_kind = 1
    elif ptr_is_null(query) == 0 and _type_of(query) == PY_TYPE_STR:
        query_kind = 2
    length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
    if stop >= 0 and stop < length:
        length = stop
    items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
    result: int = 0
    index: int = start
    while result == 0 and index < length:
        item = pcc_gc_load_ptr(lst, ptr_add(items, index * 8))
        # Tagged integers have one representation per value. A boxed item
        # (including a bool or float) can still compare equal to the query.
        verdict: int = 0
        if query_kind == 1 and is_tagged_int(item) != 0:
            verdict = ptr_eq(item, query)
        else:
            verdict = _list_simple_eq(item, query, query_kind)
        if verdict != 0:
            result = 1 if verdict > 0 else 2
        else:
            index = index + 1
    _list_unlock(locked)
    store_i64(index_slot, 0, index)
    return result


def _list_equality_scan(
    lst, item, start: int, stop: int, mode: int, pending: int = -1,
) -> int:
    list_slot = stack_alloc(8)
    query_slot = stack_alloc(8)
    candidate_slot = stack_alloc(8)
    store_ptr(list_slot, 0, lst)
    store_ptr(query_slot, 0, item)
    store_ptr(candidate_slot, 0, null())
    candidate_handle = pcc_gc_native_root_bind_range(candidate_slot, 1)
    if ptr_is_null(candidate_handle) != 0:
        return -1 if mode == 1 else 0
    index_slot = stack_alloc(8)
    index: int = start
    total: int = 0
    while stop < 0 or index < stop:
        # Elements no callback can compare are scanned in one transaction;
        # the first that needs one is retained and compared after unlocking.
        # Membership may already have scanned the prefix before it
        # entered the frame. Retain the next item under a fresh lock.
        simple: int = 2
        if pending >= 0:
            index = pending
            pending = -1
        else:
            simple = _list_scan_simple_locked(
                list_slot, query_slot,
                index, stop, index_slot,
            )
            if simple > 0:
                index = load_i64(index_slot, 0)
        compared: int = 2
        if simple == 1:
            compared = 1
        elif simple == 2:
            compared = _list_eq_at_callback(
                list_slot,
                query_slot,
                candidate_slot,
                index,
            )
        if compared < 0:
            pcc_gc_native_root_unbind(candidate_handle)
            return -1 if mode == 1 else 0
        if compared == 2:
            break
        if compared == 1:
            if mode == 0:
                pcc_gc_native_root_unbind(candidate_handle)
                return 1
            if mode == 1:
                pcc_gc_native_root_unbind(candidate_handle)
                return index
            total = total + 1
        index = index + 1
    pcc_gc_native_root_unbind(candidate_handle)
    if mode == 1:
        return -1
    return total


@c_abi_export("pcc_list_contains_plain")
def pcc_list_contains_plain(inputs) -> int:
    """Scan under the list lock while caller ownership suffices.

    The entry keeps two borrowed inputs and a scalar resume index. Return
    2 for ordinary framed dispatch, starting at the first undecided item.
    No element has been retained and no Python code has run at that point.
    """
    if not _ptr_is_list(load_ptr(inputs, 0)):
        return 2
    return _list_scan_simple_locked(inputs, ptr_add(inputs, 8), 0, -1, ptr_add(inputs, 2 * 8))


@c_abi_export("pcc_list_body_py_list_contains")
def _native_body_py_list_contains(_native_inputs) -> int:
    lst = load_ptr(_native_inputs, 0 * 8)
    item = load_ptr(_native_inputs, 1 * 8)
    if not _list_type_ok(lst, -108):
        return py_obj_contains(lst, item)
    return _list_equality_scan(lst, item, 0, -1, 0, load_i64(_native_inputs, 2 * 8))


@c_abi_export("py_raise_zero_slice_step")
def py_raise_zero_slice_step() -> None:
    """ValueError for a zero slice step, as CPython's PySlice_Unpack raises."""
    if py_err_occurred() == 0:
        py_raise_owned(py_exc_new(2, cstr("slice step cannot be zero")))


# What pcc_slice_numbers writes: whether a bound is None, the bounds, the step.
# The most items of a list, as _list_shape_ok allows them.
_LIST_MOST_ITEMS = 134217728
_SLICE_NO_LOW = 0
_SLICE_NO_HIGH = 1
_SLICE_LOW = 2
_SLICE_HIGH = 3
_SLICE_STEP = 4
_SLICE_NUMBERS = 5


@c_abi_export("pcc_slice_numbers")
def pcc_slice_numbers(lo, hi, step, numbers) -> int:
    """Convert the parts of a slice, in CPython's order; -1 with an exception.

    __index__ may run code that changes the sequence, so nothing about it is
    read before: pcc_slice_places adjusts the numbers to its length later.
    """
    step_v: int = 1
    if _is_none_or_null(step) == 0:
        step_v = py_method_bound_i64(step, 0)
        if py_err_occurred() != 0:
            return -1
        if step_v == 0:
            py_raise_zero_slice_step()
            return -1
    store_i64(numbers, _SLICE_STEP * 8, step_v)
    bound: int = 0
    if _is_none_or_null(lo) == 0:
        bound = py_method_bound_i64(lo, 0)
        if py_err_occurred() != 0:
            return -1
    store_i64(numbers, _SLICE_NO_LOW * 8, _is_none_or_null(lo))
    store_i64(numbers, _SLICE_LOW * 8, bound)
    bound = 0
    if _is_none_or_null(hi) == 0:
        bound = py_method_bound_i64(hi, 0)
        if py_err_occurred() != 0:
            return -1
    store_i64(numbers, _SLICE_NO_HIGH * 8, _is_none_or_null(hi))
    store_i64(numbers, _SLICE_HIGH * 8, bound)
    return 0


def _slice_bound(bound: int, length: int, before: int, behind: int) -> int:
    """A bound within ``length`` items: a negative one counts from the end,
    and one outside is the place ``before`` the first or ``behind`` the last."""
    if bound < 0:
        bound = bound + length
        if bound < 0:
            return before
    if bound > behind:
        return behind
    return bound


def _slice_count(lo: int, hi: int, step: int) -> int:
    """How many places a slice has: from ``lo`` in steps up to ``hi``, or down
    to it, where a place before the first one ends it as well."""
    if step > 0:
        if lo >= hi:
            return 0
        return 1 + (hi - lo - 1) // step
    if hi < -1:
        hi = -1
    if lo <= hi:
        return 0
    # -step is no int for the least step.
    apart: int = lo - hi - 1
    down: int = -(step + 1)
    if down >= apart:
        return 1
    return 1 + apart // (down + 1)


@c_abi_export("pcc_slice_places")
def pcc_slice_places(numbers, length: int, first) -> int:
    """How many of ``length`` items a slice has; ``first`` gets the place of
    the first one and the step."""
    step: int = load_i64(numbers, _SLICE_STEP * 8)
    before: int = 0
    behind: int = length
    if step < 0:
        before = -1
        behind = length - 1
    lo: int = before if step > 0 else behind
    hi: int = behind if step > 0 else before
    if load_i64(numbers, _SLICE_NO_LOW * 8) == 0:
        lo = _slice_bound(load_i64(numbers, _SLICE_LOW * 8), length, before, behind)
    if load_i64(numbers, _SLICE_NO_HIGH * 8) == 0:
        hi = _slice_bound(load_i64(numbers, _SLICE_HIGH * 8), length, before, behind)
    store_i64(first, 0, lo)
    store_i64(first, 8, step)
    return _slice_count(lo, hi, step)


def _list_slice_gc0(lst, lo, hi, step):
    """lst[lo:hi:step] as one transaction on the source.

    The bounds are converted first and adjusted under the lock to the length
    the copy sees, as CPython adjusts them to the size after conversion. The
    new list is private: its room is allocated before locking and rechecked
    under the lock.
    """
    numbers = stack_alloc(_SLICE_NUMBERS * 8)
    first = stack_alloc(16)
    if pcc_slice_numbers(lo, hi, step, numbers) != 0:
        return null()
    # The room to allocate, by the length at this moment. The list may change
    # before the copy, which checks the room again.
    want: int = pcc_slice_places(numbers, atomic_load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, "relaxed"), first)
    step_v: int = load_i64(first, 8)
    out = null()
    done: int = 0
    while done == 0:
        if want < 4:
            want = 4
        out = py_list_new(want)
        if ptr_is_null(out):
            return null()
        locked = lst
        _list_lock(locked)
        if not _list_shape_ok(lst, -110):
            _list_unlock(locked)
            py_decref(out)
            return null()
        count: int = pcc_slice_places(numbers, load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET), first)
        if count <= load_i64(out, PYLISTOBJECT_CAPACITY_OFFSET):
            items = ptr_add(load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET), load_i64(first, 0) * C_POINTER_SIZE)
            out_items = load_ptr(out, PYLISTOBJECT_ITEMS_OFFSET)
            if step_v == 1:
                pcc_gc_share_run(items, count, 1, out_items)
            else:
                pcc_gc_share_steps(items, step_v, count, out_items, 1)
            store_i64(out, PYLISTOBJECT_LENGTH_OFFSET, count)
            done = 1
        want = count
        _list_unlock(locked)
        if done == 0:
            py_decref(out)
    return out


@c_abi_export("pcc_list_body_py_list_slice")
def _native_body_py_list_slice(_native_inputs):
    lst = load_ptr(_native_inputs, 0 * 8)
    lo = load_ptr(_native_inputs, 1 * 8)
    hi = load_ptr(_native_inputs, 2 * 8)
    step = load_ptr(_native_inputs, 3 * 8)
    if not _list_type_ok(lst, -110):
        return py_obj_slice(lst, lo, hi, step)
    return _list_slice_gc0(lst, lo, hi, step)


def _slice_owners_out(items, length: int, lo: int, count: int, step: int, fresh: int, gone) -> int:
    """Move the owners of a slice to ``gone``, and those behind it to where
    they are with ``fresh`` items in its place. The new length of the list.

    An extended slice, whose step is positive here, closes its gaps one after
    the other: what is behind one of its places up to the next one moves down
    by the number of places before it and itself. The caller has the list's
    lock, and there is room for the result. pcc/proof/slice_owners.py.
    """
    if step == 1:
        memmove(gone, ptr_add(items, lo * C_POINTER_SIZE), count * C_POINTER_SIZE)
        if fresh != count:
            memmove(
                ptr_add(items, (lo + fresh) * C_POINTER_SIZE), ptr_add(items, (lo + count) * C_POINTER_SIZE),
                (length - lo - count) * C_POINTER_SIZE)
        return length - count + fresh
    index: int = 0
    while index < count:
        place: int = lo + index * step
        store_ptr(gone, index * C_POINTER_SIZE, load_ptr(items, place * C_POINTER_SIZE))
        behind: int = step - 1
        if index == count - 1:
            behind = length - place - 1
        memmove(ptr_add(items, (place - index) * C_POINTER_SIZE), ptr_add(items, (place + 1) * C_POINTER_SIZE), behind * C_POINTER_SIZE)
        index = index + 1
    return length - count


def _slice_owners_swap(items, lo: int, count: int, step: int, fresh_items, gone) -> None:
    """Give each place of an extended slice another item, with an owner of its
    own, and move the owner that it had to ``gone``."""
    first = ptr_add(items, lo * C_POINTER_SIZE)
    index: int = 0
    while index < count:
        store_ptr(gone, index * C_POINTER_SIZE, load_ptr(first, index * step * C_POINTER_SIZE))
        index = index + 1
    pcc_gc_share_steps(fresh_items, 1, count, first, step)


def _release_run_backwards(words, count: int) -> None:
    """Release the owners in private memory, the last one first, as
    py_dealloc_list does."""
    while count > 0:
        left: int = pcc_gc_release_nonterminal_tail(words, count)
        if left == count:
            count = count - 1
            py_decref(load_ptr(words, count * C_POINTER_SIZE))
        else:
            count = left


@c_abi_export("pcc_list_replace_slice")
def pcc_list_replace_slice(lst, numbers, source, sizes) -> int:
    """lst[lo:hi:step] = source, or ``del lst[lo:hi:step]`` when it is NULL.

    ``numbers`` are those of pcc_slice_numbers, and ``source`` is another list
    or a tuple. One transaction on both adjusts the bounds, moves the owners
    and gives the new items theirs. A list that loses all its many items gives
    the array away with them. The transaction starts again when it needs an
    array: that is made without the locks, as an allocation can collect.
    What the slice had is released after unlocking, in CPython's order, and
    any code may run then.

    0, -1 after an allocation failure or for a list that is not sane, or -2
    when an extended slice gets another number of items; ``sizes`` then has
    that number and the size of the slice.
    """
    few = stack_alloc(8 * C_POINTER_SIZE)
    first = stack_alloc(16)
    gone = few
    room: int = 8
    empty = null()
    taken = null()
    step: int = load_i64(numbers, _SLICE_STEP * 8)
    gives: int = 0
    tag: int = PY_TYPE_LIST
    other = lst
    if ptr_is_null(source) == 0:
        gives = 1
        tag = _type_of(source)
        if tag == PY_TYPE_LIST:
            other = source
    count: int = 0
    wanted: int = 0
    # 1: again, 2: the list needs room, 3: the owners that go need room, 4: an
    # empty array is needed.
    status: int = 1
    while status == 1:
        _list_lock_pair(lst, other)
        if not _list_shape_ok(lst, -111) or not _list_shape_ok(other, -111):
            status = -1
        else:
            length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
            items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
            fresh: int = 0
            if gives != 0:
                fresh = _list_extend_source_length(source, tag)
            count = pcc_slice_places(numbers, length, first)
            wanted = length - count + fresh
            if step != 1 and gives != 0 and fresh != count:
                store_i64(sizes, 0, fresh)
                store_i64(sizes, 8, count)
                status = -2
            elif wanted > load_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET):
                status = 2
            elif wanted == 0 and count > 8 and step == 1:
                status = 4
                if ptr_is_null(empty) == 0:
                    # Items inside the list are never so many.
                    taken = items
                    store_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET, empty)
                    store_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET, 4)
                    store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, 0)
                    empty = null()
                    status = 0
            elif count > room:
                status = 3
            else:
                lo: int = load_i64(first, 0)
                if step != 1 and gives != 0:
                    _slice_owners_swap(items, lo, count, step, _list_extend_source_items(source, tag), gone)
                elif step < 0:
                    # The same places, from the other end.
                    store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, _slice_owners_out(items, length, lo + (count - 1) * step, count, -step, 0, gone))
                else:
                    store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, _slice_owners_out(items, length, lo, count, step, fresh, gone))
                    if fresh > 0:
                        pcc_gc_share_run(_list_extend_source_items(source, tag), fresh, 1, ptr_add(items, lo * C_POINTER_SIZE))
                if wanted < length:
                    # The free places of a list hold nothing.
                    memset(ptr_add(items, wanted * C_POINTER_SIZE), 0, (length - wanted) * C_POINTER_SIZE)
                status = 0
        _list_unlock_pair(lst, other)
        if status == 2:
            status = 1
            if wanted > _LIST_MOST_ITEMS or ptr_is_null(_grow_if_needed(lst, wanted)) != 0:
                status = -1
        elif status == 3:
            if room > 8:
                free(gone)
            gone = malloc(count * C_POINTER_SIZE)
            room = count
            status = 1
            if ptr_is_null(gone) != 0:
                status = -1
        elif status == 4:
            empty = malloc(4 * C_POINTER_SIZE)
            status = -1
            if ptr_is_null(empty) == 0:
                memset(empty, 0, 4 * C_POINTER_SIZE)
                status = 1
    if ptr_is_null(taken) == 0:
        _release_run_backwards(taken, count)
        free(taken)
    elif status == 0 and step == 1:
        _release_run_backwards(gone, count)
    elif status == 0:
        index: int = 0
        while index < count:
            py_decref(load_ptr(gone, index * C_POINTER_SIZE))
            index = index + 1
    if room > 8:
        free(gone)
    if ptr_is_null(empty) == 0:
        free(empty)
    return status


@c_abi_export("pcc_list_body_py_list_del_slice")
def _native_body_py_list_del_slice(_native_inputs) -> int:
    lst = load_ptr(_native_inputs, 0 * 8)
    lo = load_ptr(_native_inputs, 1 * 8)
    hi = load_ptr(_native_inputs, 2 * 8)
    step = load_ptr(_native_inputs, 3 * 8)
    if not _list_type_ok(lst, -112):
        return py_obj_del_slice(lst, lo, hi, step)
    numbers = stack_alloc(_SLICE_NUMBERS * 8)
    if pcc_slice_numbers(lo, hi, step, numbers) != 0:
        return -1
    status: int = pcc_list_replace_slice(lst, numbers, null(), null())
    if status != 0 and py_err_occurred() == 0:
        py_raise_owned(py_exc_new(19, cstr("list slice deletion: out of memory")))  # PY_EXC_MEMORYERROR
    return status


# Iterator-extension frame: independent destination/source owners, iterator,
# current item, and an exception preserved while disposal can run user code.
_LIST_EXTEND_DESTINATION = 0
_LIST_EXTEND_SOURCE = 1
_LIST_EXTEND_ITERATOR = 2
_LIST_EXTEND_ITEM = 3
_LIST_EXTEND_ERROR = 4
_LIST_EXTEND_SLOT_COUNT = 5
_LIST_EXTEND_SLOT_BYTES = 8

define_global_i32("pcc_list_extend_borrowed_map", -2)
define_global_i32("pcc_list_extend_owned_map", 5)
pcc_gc_native_frame_bind_map = extern("pcc_gc_native_frame_bind_map", (c_ptr, c_ptr), c_void)
pcc_gc_native_frame_unbind_map = extern("pcc_gc_native_frame_unbind_map", (c_ptr,), c_void)
pcc_gc_frame_roots_disabled_fast = extern("pcc_gc_frame_roots_disabled_fast", (), c_int64)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_root_copy_borrowed = extern(
    "pcc_gc_root_copy_borrowed", (c_ptr, c_ptr), c_int64,
)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)


def _list_extend_drop(slots, index: int) -> None:
    pcc_gc_store_root(ptr_add(slots, index * _LIST_EXTEND_SLOT_BYTES), null())


def _list_extend_bind_range(frame_map: c_ptr, slots: c_ptr) -> c_ptr:
    # Same admissions as the void map adapter: a bypassing list entry has
    # no native descriptor. Keep the bind's actual ticket when admitted;
    # neither a user iterator nor its finalizer may select how this ends.
    if (pcc_gc_frame_roots_disabled_fast() != 0):
        return null()
    count: int = load_i32(frame_map, 0)
    if count == 0:
        return null()
    return pcc_gc_native_root_bind_range(slots, count)


def _list_take(lst, item_slot) -> int:
    """Move the reference in the slot behind the items of ``lst``: 1, or 0 with
    nothing done where append() has to decide. pcc/proof/moved_owners.py."""
    if load_i32(lst, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_LIST:
        return 0
    taken: int = 0
    _list_lock(lst)
    length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
    if length < load_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET) and (load_i32(lst, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_DEALLOCATING) == 0:
        store_ptr(load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET), length * C_POINTER_SIZE, load_ptr(item_slot, 0))
        store_ptr(item_slot, 0, null())
        store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length + 1)
        taken = 1
    _list_unlock(lst)
    return taken


@c_abi_export("pcc_list_append_new")
def pcc_list_append_new(lst, item) -> None:
    """``lst.append(item)`` of a new reference, which is the list's from now on."""
    given = stack_alloc(8)
    store_ptr(given, 0, item)
    if _list_take(lst, given) == 0:
        py_list_append(lst, item)
        py_decref(item)


def _list_extend_iterable(destination, source, asks: int) -> None:
    borrowed = stack_alloc(2 * _LIST_EXTEND_SLOT_BYTES)
    store_ptr(borrowed, 0, destination)
    store_ptr(borrowed, _LIST_EXTEND_SLOT_BYTES, source)
    borrowed_range = _list_extend_bind_range(global_addr("pcc_list_extend_borrowed_map"), borrowed)
    slots = stack_alloc(_LIST_EXTEND_SLOT_COUNT * _LIST_EXTEND_SLOT_BYTES)
    memset(slots, 0, _LIST_EXTEND_SLOT_COUNT * _LIST_EXTEND_SLOT_BYTES)
    owned_range = _list_extend_bind_range(global_addr("pcc_list_extend_owned_map"), slots)
    destination_slot = ptr_add(slots, _LIST_EXTEND_DESTINATION * _LIST_EXTEND_SLOT_BYTES)
    source_slot = ptr_add(slots, _LIST_EXTEND_SOURCE * _LIST_EXTEND_SLOT_BYTES)
    iterator_slot = ptr_add(slots, _LIST_EXTEND_ITERATOR * _LIST_EXTEND_SLOT_BYTES)
    item_slot = ptr_add(slots, _LIST_EXTEND_ITEM * _LIST_EXTEND_SLOT_BYTES)
    error_slot = ptr_add(slots, _LIST_EXTEND_ERROR * _LIST_EXTEND_SLOT_BYTES)
    ok: int = 1
    index: int = 0
    while index < 2 and ok != 0:
        if pcc_gc_root_copy_borrowed(
            ptr_add(slots, index * _LIST_EXTEND_SLOT_BYTES),
            ptr_add(borrowed, index * _LIST_EXTEND_SLOT_BYTES),
        ) < 0:
            if py_err_occurred() == 0:
                py_raise_owned(py_exc_new(7, cstr("cannot retain list extension input")))
            ok = 0
        index = index + 1
    # The exception table publishes immortal canonical classes. Initialize
    # StopIteration before calling user iteration, while no error is pending.
    stop_class = null()
    if ok != 0:
        stop_class = py_exc_builtin_class(8)
        if ptr_is_null(stop_class) != 0 or py_err_occurred() != 0:
            ok = 0
    if ok != 0:
        store_ptr(iterator_slot, 0, py_obj_iter(load_ptr(source_slot, 0)))
        if ptr_is_null(load_ptr(iterator_slot, 0)) != 0:
            if py_err_occurred() == 0:
                py_raise_owned(py_exc_new(3, cstr("object is not iterable")))
            ok = 0
    if ok != 0 and asks != 0 and py_iterable_ask_length(source_slot) != 0:
        ok = 0
    while ok != 0:
        # Each actual NEW value reaches its pre-registered owner before any
        # call, error inspection, or iterator disposal.
        store_ptr(item_slot, 0, py_obj_iter_next(load_ptr(iterator_slot, 0)))
        if ptr_is_null(load_ptr(item_slot, 0)) != 0:
            if py_err_occurred() != 0:
                py_tls_exc_swap_slot(error_slot)
                if py_exc_matches(load_ptr(error_slot, 0), stop_class) != 0:
                    _list_extend_drop(slots, _LIST_EXTEND_ERROR)
                else:
                    ok = 0
            break
        if _list_take(load_ptr(destination_slot, 0), item_slot) == 0:
            py_list_append(load_ptr(destination_slot, 0), load_ptr(item_slot, 0))
            if py_err_occurred() != 0:
                ok = 0
            if ok != 0:
                _list_extend_drop(slots, _LIST_EXTEND_ITEM)
    if ptr_is_null(load_ptr(error_slot, 0)) != 0:
        py_tls_exc_swap_slot(error_slot)
    store_ptr(borrowed, 0, null())
    store_ptr(borrowed, _LIST_EXTEND_SLOT_BYTES, null())
    index = _LIST_EXTEND_ITEM
    while index >= 0:
        _list_extend_drop(slots, index)
        index = index - 1
    # Disposal errors cannot replace the iterator/append exception. Transfer
    # it back to TLS before leaving the now-empty owning and borrowed frames.
    py_clear_exception()
    py_tls_exc_swap_slot(error_slot)
    pcc_gc_native_root_unbind(owned_range)
    pcc_gc_native_root_unbind(borrowed_range)


def _list_extend_source_length(source, tag: int) -> int:
    if tag == PY_TYPE_TUPLE:
        return load_i64(source, PYTUPLEOBJECT_LEN_OFFSET)
    return load_i64(source, PYLISTOBJECT_LENGTH_OFFSET)


def _list_extend_source_items(source, tag: int):
    if tag == PY_TYPE_TUPLE:
        return ptr_add(source, PYTUPLEOBJECT_ITEMS_OFFSET)
    return load_ptr(source, PYLISTOBJECT_ITEMS_OFFSET)


def _list_extend_locked(list_slot, source_slot, tag: int) -> int:
    """Append the items of a list or tuple in one transaction, as CPython does.

    The room is made before the locks are taken, because an allocation can
    collect, and checked again under them: when another thread changed one of
    the two lists meanwhile, this starts again. A list that extends itself
    appends the items it has. Returns 0, -1 after an allocation failure, or -2
    when a list fails its sanity check (reported under PCC_DEBUG_RUNTIME).
    """
    status: int = 1
    while status == 1:
        a = load_ptr(list_slot, 0)
        b = load_ptr(source_slot, 0)
        planned: int = _list_extend_source_length(b, tag)
        if planned <= 0:
            return 0
        if ptr_is_null(_grow_if_needed(a, load_i64(a, PYLISTOBJECT_LENGTH_OFFSET) + planned)) != 0:
            return -1
        # A tuple's items never change once it is shared.
        source_locked = a
        if tag != PY_TYPE_TUPLE:
            source_locked = b
        _list_lock_pair(a, source_locked)
        if not _list_shape_ok(a, -113) or (tag != PY_TYPE_TUPLE and not _list_shape_ok(b, -117)):
            status = -2
        else:
            count: int = _list_extend_source_length(b, tag)
            length: int = load_i64(a, PYLISTOBJECT_LENGTH_OFFSET)
            if length + count <= load_i64(a, PYLISTOBJECT_CAPACITY_OFFSET):
                pcc_gc_share_run(
                    _list_extend_source_items(b, tag), count, 1,
                    ptr_add(load_ptr(a, PYLISTOBJECT_ITEMS_OFFSET), length * C_POINTER_SIZE))
                store_i64(a, PYLISTOBJECT_LENGTH_OFFSET, length + count)
                status = 0
        _list_unlock_pair(a, source_locked)
    return status


def _list_extend_numbers(list_slot, numbers, data) -> int:
    """Append the small ints of a range, given by its start, step and length,
    or as many bytes at ``data`` in one transaction. They are words without an
    owner. Returns what _list_extend_locked does."""
    start: int = load_i64(numbers, 0)
    step: int = load_i64(numbers, 8)
    count: int = load_i64(numbers, 16)
    status: int = 1
    while status == 1:
        a = load_ptr(list_slot, 0)
        if count > _LIST_MOST_ITEMS or ptr_is_null(_grow_if_needed(a, load_i64(a, PYLISTOBJECT_LENGTH_OFFSET) + count)) != 0:
            return -1
        _list_lock(a)
        if not _list_shape_ok(a, -113):
            status = -2
        else:
            length: int = load_i64(a, PYLISTOBJECT_LENGTH_OFFSET)
            if length + count <= load_i64(a, PYLISTOBJECT_CAPACITY_OFFSET):
                items = load_ptr(a, PYLISTOBJECT_ITEMS_OFFSET)
                index: int = 0
                if ptr_is_null(data) == 0:
                    while index < count:
                        store_ptr(items, (length + index) * C_POINTER_SIZE, tag_int(load_i8(data, index) & 255))
                        index = index + 1
                else:
                    while index < count:
                        store_ptr(items, (length + index) * C_POINTER_SIZE, tag_int(start + index * step))
                        index = index + 1
                store_i64(a, PYLISTOBJECT_LENGTH_OFFSET, length + count)
                status = 0
        _list_unlock(a)
    return status


@c_abi_export("pcc_list_body_py_list_extend")
def _native_body_py_list_extend(_native_inputs) -> None:
    a = load_ptr(_native_inputs, 0 * 8)
    b = load_ptr(_native_inputs, 1 * 8)
    if not _list_type_ok(a, -113):
        py_typed_method_run(a, cstr("extend"), 1, b, null())
        return
    if ptr_is_null(b):
        return

    list_slot = stack_alloc(8)
    source_slot = stack_alloc(8)
    store_ptr(list_slot, 0, a)
    store_ptr(source_slot, 0, b)
    a = load_ptr(list_slot, 0)
    b = load_ptr(source_slot, 0)
    btag: int = _type_of(b)
    kept = null()
    if btag != PY_TYPE_LIST and btag != PY_TYPE_TUPLE:
        kept = py_inherited_operand(b, cstr("__iter__"), 0)
    if ptr_is_null(kept) == 0 and ptr_eq(kept, b) == 0:
        # An instance of a builtin's subclass gives the items that it keeps.
        # A __len__ of the program is still asked for the length.
        if (load_i64(_native_inputs, 2 * 8) == 0
                or ptr_eq(py_inherited_operand(b, cstr("__len__"), 0), kept) != 0):
            b = kept
            store_ptr(source_slot, 0, b)
            btag = _type_of(b)
    if btag == PY_TYPE_LIST and not _list_type_ok(b, -117):
        return
    if btag == PY_TYPE_TUPLE:
        tuple_length: int = load_i64(b, PYTUPLEOBJECT_LEN_OFFSET)
        if tuple_length < 0 or tuple_length > 134217728:
            _debug_bad_container(b, -118)
            return
    if btag == PY_TYPE_LIST or btag == PY_TYPE_TUPLE:
        status: int = _list_extend_locked(
            list_slot, source_slot, btag
        )
        if status == -1:
            py_raise_owned(py_exc_new(19, cstr("list extend: out of memory")))  # PY_EXC_MEMORYERROR
        return
    a = load_ptr(list_slot, 0)
    b = load_ptr(source_slot, 0)
    numbers = stack_alloc(3 * 8)
    data = null()
    if btag == PY_TYPE_BYTES:
        store_i64(numbers, 16, load_i64(b, PYBYTESOBJECT_BYTE_LEN_OFFSET))
        data = ptr_add(b, PYBYTESOBJECT_DATA_OFFSET)
    if ptr_is_null(data) == 0 or py_range_small_numbers(b, numbers) != 0:
        if _list_extend_numbers(list_slot, numbers, data) == -1:
            py_raise_owned(py_exc_new(19, cstr("list extend: out of memory")))
        return
    # CPython copies the items of a set, a dict or a dict view in one step,
    # so another thread's change cannot fall between two of them.
    listed = null()
    if btag == PY_TYPE_SET:
        listed = py_set_items(b)
    elif btag == PY_TYPE_DICT:
        listed = py_dict_keys(b)
    else:
        listed = py_dict_view_list(b)
    if ptr_is_null(listed) == 0:
        store_ptr(source_slot, 0, listed)
        if _list_extend_locked(list_slot, source_slot, PY_TYPE_LIST) == -1:
            py_raise_owned(py_exc_new(19, cstr("list extend: out of memory")))
        py_decref(listed)
        return
    if py_err_occurred() != 0:
        return
    _list_extend_iterable(a, b, load_i64(_native_inputs, 2 * 8))


@c_abi_export("pcc_list_body_py_list_insert")
def _native_body_py_list_insert(_native_inputs, i: int) -> None:
    lst = load_ptr(_native_inputs, 0 * 8)
    item = load_ptr(_native_inputs, 1 * 8)
    if not _list_type_ok(lst, -119):
        py_typed_index_insert(lst, i, item)
        return
    list_slot = stack_alloc(8)
    item_slot = stack_alloc(8)
    store_ptr(list_slot, 0, lst)
    store_ptr(item_slot, 0, item)
    store_plan = stack_alloc(128)
    inserted: int = 0
    while inserted == 0:
        # Growth allocates outside the transaction. Another mutator may
        # insert or delete meanwhile, so the length, the index and the room
        # are read again under the graph lock before the tail shifts.
        lst = load_ptr(list_slot, 0)
        grown = _grow_if_needed(lst, load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET) + 1)
        if ptr_is_null(grown) != 0:
            py_raise_owned(py_exc_new(19, cstr("list insert: out of memory")))  # PY_EXC_MEMORYERROR
            return
        store_ptr(list_slot, 0, grown)
        pcc_gc_store_ptr_plan_init(
            store_plan, load_ptr(list_slot, 0), pcc_gc_backend()
        )
        locked = load_ptr(list_slot, 0)
        _list_lock(locked)
        lst = load_ptr(list_slot, 0)
        if not _list_shape_ok(lst, -119):
            _list_unlock(locked)
            pcc_gc_store_ptr_plan_finish(store_plan)
            return
        length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
        if length < load_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET):
            idx: int = _normalize_index(i, length, 1)
            item = load_ptr(item_slot, 0)
            items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
            if idx < length:
                # Shift tail [idx, length) right by one.
                memmove(
                    ptr_add(items, (idx + 1) * 8),
                    ptr_add(items, idx * 8),
                    (length - idx) * 8,
                )
            store_ptr(items, idx * 8, null())
            committed: int = pcc_gc_store_ptr_plan_commit_locked(
                store_plan, lst, ptr_add(items, idx * 8), item
            )
            if committed != 0:
                store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length + 1)
            elif idx < length:
                # Nothing was stored: close the gap again.
                memmove(
                    ptr_add(items, idx * 8),
                    ptr_add(items, (idx + 1) * 8),
                    (length - idx) * 8,
                )
            inserted = 1
        _list_unlock(locked)
    pcc_gc_store_ptr_plan_finish(store_plan)


@c_abi_export("pcc_list_body_py_list_pop")
def _native_body_py_list_pop(_native_inputs, i: int):
    lst = load_ptr(_native_inputs, 0 * 8)
    if not _list_type_ok(lst, -120):
        if ptr_is_null(lst) != 0:
            return null()
        index = py_int_from_i64(i)
        popped = py_typed_method_call(lst, cstr("pop"), 1, index, null())
        py_decref(index)
        return popped
    list_slot = stack_alloc(8)
    store_ptr(list_slot, 0, lst)
    result_slot = stack_alloc(8)
    store_ptr(result_slot, 0, null())
    result_handle = pcc_gc_native_root_bind_range(result_slot, 1)
    if ptr_is_null(result_handle) != 0:
        return null()
    locked = load_ptr(list_slot, 0)
    _list_lock(locked)
    lst = load_ptr(list_slot, 0)
    if not _list_shape_ok(lst, -120):
        _list_unlock(locked)
        pcc_gc_native_root_unbind(result_handle)
        return null()
    length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
    idx: int = _normalize_index(i, length, 0)
    if idx < 0:
        _list_unlock(locked)
        pcc_gc_native_root_unbind(result_handle)
        message = cstr("pop index out of range")
        if length == 0:
            message = cstr("pop from empty list")
        py_raise_owned(py_exc_new(5, message))  # PY_EXC_INDEXERROR
        return null()
    items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
    v = pcc_gc_load_ptr(lst, ptr_add(items, idx * 8))
    store_ptr(result_slot, 0, v)
    if idx < length - 1:
        memmove(ptr_add(items, idx * 8), ptr_add(items, (idx + 1) * 8), (length - idx - 1) * 8)
    store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length - 1)
    _list_unlock(locked)
    pcc_gc_native_root_unbind(result_handle)
    return load_ptr(result_slot, 0)


def _list_simple_eq(item, query, query_kind: int) -> int:
    """item == query when no callback can decide it: 1 or 0, else -1.

    query_kind is 1 for a tagged int and 2 for an exact str. Identity is
    equality, as in list.remove's rich comparison.
    """
    if ptr_eq(item, query) != 0:
        return 1
    if query_kind == 1:
        if is_tagged_int(item) != 0:
            return 0
        return -1
    if query_kind == 2:
        if is_tagged_int(item) != 0:
            return 0
        if ptr_is_null(item) == 0 and _type_of(item) == PY_TYPE_STR:
            if py_str_eq(item, query) != 0:
                return 1
            return 0
    return -1


def _list_remove_simple_locked(list_slot, query_slot, removed_slot) -> int:
    """Delete the first element equal to the query in one transaction.

    Returns 1 after the deletion (the list's reference moves into the
    registered removed_slot), 0 when no element is equal, or 2 + index of
    the first element whose comparison may run a callback; the caller then
    compares from that index through the per-element protocol. Returns -1
    when the list fails its sanity check.
    """
    locked = load_ptr(list_slot, 0)
    _list_lock(locked)
    lst = load_ptr(list_slot, 0)
    if not _list_shape_ok(lst, -121):
        _list_unlock(locked)
        return -1
    query = load_ptr(query_slot, 0)
    query_kind: int = 0
    if is_tagged_int(query) != 0:
        query_kind = 1
    elif ptr_is_null(query) == 0 and _type_of(query) == PY_TYPE_STR:
        query_kind = 2
    length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
    items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
    result: int = 0
    index: int = 0
    while result == 0 and index < length:
        item = pcc_gc_load_ptr(lst, ptr_add(items, index * 8))
        verdict: int = _list_simple_eq(item, query, query_kind)
        if verdict < 0:
            result = 2 + index
        elif verdict > 0:
            store_ptr(removed_slot, 0, item)
            store_ptr(items, index * 8, null())
            if index < length - 1:
                memmove(
                    ptr_add(items, index * 8),
                    ptr_add(items, (index + 1) * 8),
                    (length - index - 1) * 8,
                )
            store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length - 1)
            result = 1
        else:
            index = index + 1
    _list_unlock(locked)
    return result


@c_abi_export("pcc_list_body_py_list_remove")
def _native_body_py_list_remove(_native_inputs) -> None:
    lst = load_ptr(_native_inputs, 0 * 8)
    item = load_ptr(_native_inputs, 1 * 8)
    if not _list_type_ok(lst, -121):
        py_typed_method_run(lst, cstr("remove"), 1, item, null())
        return
    list_slot = stack_alloc(8)
    query_slot = stack_alloc(8)
    candidate_slot = stack_alloc(8)
    store_ptr(list_slot, 0, lst)
    store_ptr(query_slot, 0, item)
    store_ptr(candidate_slot, 0, null())
    candidate_handle = pcc_gc_native_root_bind_range(candidate_slot, 1)
    if ptr_is_null(candidate_handle) != 0:
        return
    # Comparisons that run no callback scan and delete in one transaction,
    # so a concurrent shift cannot move the element past the scan.
    simple: int = _list_remove_simple_locked(
        list_slot, query_slot, candidate_slot
    )
    if simple < 0:
        pcc_gc_native_root_unbind(candidate_handle)
        return
    if simple == 1:
        pcc_gc_native_root_unbind(candidate_handle)
        removed = load_ptr(candidate_slot, 0)
        if ptr_is_null(removed) == 0:
            py_decref(removed)
        return
    index: int = 0
    if simple == 0:
        index = -1
    else:
        index = simple - 2
    while index >= 0:
        compared: int = _list_eq_at_callback(
            list_slot,
            query_slot,
            candidate_slot,
            index,
            1,
        )
        if compared < 0:
            pcc_gc_native_root_unbind(candidate_handle)
            return
        if compared == 2:
            break
        if compared == 0:
            index = index + 1
            continue
        # The comparison is true: delete the slice [index:index+1] as
        # CPython's listremove does (list_ass_slice), whatever element is at
        # index now. A callback that inserted before it or shortened the list
        # changes what is deleted, never whether remove returns: rescanning
        # instead compared again forever while the callback kept inserting.
        locked = load_ptr(list_slot, 0)
        _list_lock(locked)
        lst = load_ptr(list_slot, 0)
        length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
        candidate = pcc_gc_load_ptr(null(), candidate_slot)
        removed = null()
        if index < length:
            items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
            removed = pcc_gc_load_ptr(lst, ptr_add(items, index * 8))
            store_ptr(items, index * 8, null())
            if index < length - 1:
                memmove(
                    ptr_add(items, index * 8),
                    ptr_add(items, (index + 1) * 8),
                    (length - index - 1) * 8,
                )
            store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length - 1)
        # The root keeps the list's former reference to the removed element
        # (none when the list shrank below index) until the teardown below.
        store_ptr(candidate_slot, 0, removed)
        _list_unlock(locked)
        # Drop the comparison's reference.
        py_decref(candidate)
        pcc_gc_native_root_unbind(candidate_handle)
        if ptr_is_null(removed) == 0:
            py_decref(removed)
        return
    pcc_gc_native_root_unbind(candidate_handle)
    # Not found: raise ValueError (private exception-table tag 2; 12 is
    # ArithmeticError) with CPython's message.
    py_raise_owned(py_exc_new(2, cstr("list.remove(x): x not in list")))


@c_abi_export("pcc_list_body_py_list_clear")
def _native_body_py_list_clear(_native_inputs) -> None:
    lst = load_ptr(_native_inputs, 0 * 8)
    if not _list_type_ok(lst, -122):
        py_typed_method_run(lst, cstr("clear"), 0, null(), null())
        return

    # The slice of all items.
    numbers = stack_alloc(_SLICE_NUMBERS * 8)
    memset(numbers, 0, _SLICE_NUMBERS * 8)
    store_i64(numbers, _SLICE_NO_LOW * 8, 1)
    store_i64(numbers, _SLICE_NO_HIGH * 8, 1)
    store_i64(numbers, _SLICE_STEP * 8, 1)
    if pcc_list_replace_slice(lst, numbers, null(), null()) != 0 and py_err_occurred() == 0:
        py_raise_owned(py_exc_new(19, cstr("list clear: out of memory")))  # PY_EXC_MEMORYERROR


@c_abi_export("py_obj_clear")
def py_obj_clear(obj) -> None:
    tag: int = _type_of(obj)
    if tag == PY_TYPE_LIST:  # PY_TYPE_LIST
        py_list_clear(obj)
        return
    if tag == PY_TYPE_DICT:  # PY_TYPE_DICT
        py_dict_clear(obj)
        return
    if tag == PY_TYPE_SET and py_set_is_frozen(obj) == 0:
        # A frozenset has no clear(): the method lookup below raises.
        py_set_clear(obj)
        return
    if tag == PY_TYPE_BYTEARRAY:
        py_bytearray_clear(obj)
        return
    # Anything else -- a user class with clear(), threading.Event -- takes the
    # ordinary method call, which raises AttributeError when there is none.
    # This helper used to return silently, so ``x.clear()`` on an untyped
    # set, Event or user object did nothing.
    out_self = stack_alloc(8)
    method = py_obj_load_method(obj, cstr("clear"), out_self)
    if ptr_is_null(method) != 0:
        return
    args = py_tuple_new(0)
    result = py_obj_call_method(method, load_ptr(out_self, 0), args)
    py_decref(args)
    py_decref(method)
    if ptr_is_null(result) == 0:
        py_decref(result)


@c_abi_export("pcc_list_body_py_list_index")
def _native_body_py_list_index(_native_inputs) -> int:
    lst = load_ptr(_native_inputs, 0 * 8)
    item = load_ptr(_native_inputs, 1 * 8)
    if not _list_type_ok(lst, -123):
        return py_typed_method_i64(lst, cstr("index"), 1, item, null())
    return _list_equality_scan(lst, item, 0, -1, 1)


@c_abi_export("pcc_list_body_py_list_index_range")
def _native_body_py_list_index_range(_native_inputs, start: int, end: int) -> int:
    lst = load_ptr(_native_inputs, 0 * 8)
    item = load_ptr(_native_inputs, 1 * 8)
    if not _list_type_ok(lst, -126):
        return py_typed_index_range(lst, item, start, end)
    length: int = py_list_len(lst)
    if start < 0:
        start = start + length
        if start < 0:
            start = 0
    elif start > length:
        start = length
    if end < 0:
        end = end + length
        if end < 0:
            end = 0
    elif end > length:
        end = length
    if length > 0:
        found: int = _list_equality_scan(lst, item, start, end, 1)
        if found >= 0:
            return found
        if py_err_occurred() != 0:
            return -1
    py_raise_owned(py_exc_new(2, cstr("list.index(x): x not in list")))
    return -1


@c_abi_export("pcc_list_body_py_list_count")
def _native_body_py_list_count(_native_inputs) -> int:
    lst = load_ptr(_native_inputs, 0 * 8)
    item = load_ptr(_native_inputs, 1 * 8)
    if not _list_type_ok(lst, -124):
        return py_typed_method_i64(lst, cstr("count"), 1, item, null())
    return _list_equality_scan(lst, item, 0, -1, 2)


@c_abi_export("pcc_list_body_py_list_reverse")
def _native_body_py_list_reverse(_native_inputs) -> None:
    lst = load_ptr(_native_inputs, 0 * 8)
    if not _list_type_ok(lst, -125):
        py_typed_method_run(lst, cstr("reverse"), 0, null(), null())
        return
    list_slot = stack_alloc(8)
    store_ptr(list_slot, 0, lst)
    # Reversal permutes the owners already in the array: no count changes,
    # and one graph transaction, so a concurrent pop or insert sees the
    # whole reversal or none of it. Loads take the read barrier and every
    # rewritten slot notes the write barrier.
    locked = load_ptr(list_slot, 0)
    _list_lock(locked)
    lst = load_ptr(list_slot, 0)
    if not _list_shape_ok(lst, -125):
        _list_unlock(locked)
        return
    items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
    i: int = 0
    j: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET) - 1
    while i < j:
        left_slot = ptr_add(items, i * 8)
        right_slot = ptr_add(items, j * 8)
        left = pcc_gc_load_ptr(lst, left_slot)
        right = pcc_gc_load_ptr(lst, right_slot)
        store_ptr(left_slot, 0, right)
        store_ptr(right_slot, 0, left)
        i = i + 1
        j = j - 1
    _list_unlock(locked)
