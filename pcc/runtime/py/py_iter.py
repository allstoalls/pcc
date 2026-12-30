"""pcc-Python runtime ported from the removed C file py_iter.c.

Minimal native iterator wrapper for list / tuple / str / dict keys plus
dispatch to native generator objects.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    PY_TYPE_CEXT_TAG_BASE,
    C_POINTER_SIZE,
    PYBYTESOBJECT_BYTE_LEN_OFFSET,
    PYBYTESOBJECT_DATA_OFFSET,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    PYINSTANCEOBJECT_CLS_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PY_FLAG_ITER_DICT,
    PY_FLAG_ITER_SET,
    PY_TYPE_BOOL,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_CLASS,
    PY_TYPE_DICT,
    PY_TYPE_FILE,
    PY_TYPE_FUNC,
    PY_TYPE_GEN,
    PY_TYPE_INSTANCE,
    PY_TYPE_INT,
    PY_TYPE_ITER,
    PY_TYPE_LIST,
    PY_TYPE_MEMORYVIEW,
    PY_TYPE_SET,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
    PY_TYPE_USER_CLASS_START,
    PYINSTANCEOBJECT_FIELDS_OFFSET,
)

from pcc import i64
from pcc.extern import extern, c_abi_export, c_ptr, c_int32, c_int64, c_void
from pcc.unsafe import (
    atomic_cas_i64,
    atomic_load_i64,
    atomic_rmw_i32,
    cstr,
    define_global_i32,
    define_global_null_ptr_array,
    global_addr,
    global_load_ptr,
    int_to_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_i8,
    load_ptr,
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
    strlen,
)

py_tuple_iter_next = extern("py_tuple_iter_next", (c_ptr, c_int64), c_ptr)
pcc_list_item_alone = extern("pcc_list_item_alone", (c_ptr, c_int64), c_ptr)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_root_copy_borrowed = extern("pcc_gc_root_copy_borrowed", (c_ptr, c_ptr), c_int64)
pcc_gc_root_copy = extern("pcc_gc_root_copy", (c_ptr, c_ptr), c_int64)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_store_root_take = extern("pcc_gc_store_root_take", (c_ptr, c_ptr), c_void)
pcc_gc_store_field_ptr = extern("pcc_gc_store_field_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_class_instance_field_load = extern("pcc_class_instance_field_load", (c_ptr, c_int64, c_ptr), c_int64)
pcc_gc_counts_alone = extern("pcc_gc_counts_alone", (), c_int64)
pcc_container_lock = extern("pcc_container_lock", (c_ptr,), c_void)
pcc_container_unlock = extern("pcc_container_unlock", (c_ptr,), c_void)
pcc_py_gc_minor_graph_lock_for = extern("pcc_py_gc_minor_graph_lock_for", (c_int64,), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)

py_incref        = extern("py_incref",        (c_ptr,),                 c_void)
py_decref        = extern("py_decref",        (c_ptr,),                 c_void)
py_list_len      = extern("py_list_len",      (c_ptr,),                 c_int64)
py_list_get      = extern("py_list_get",      (c_ptr, c_int64),         c_ptr)
py_list_new      = extern("py_list_new",      (c_int64,),               c_ptr)
py_list_append   = extern("py_list_append",   (c_ptr, c_ptr),           c_void)
py_tuple_len     = extern("py_tuple_len",     (c_ptr,),                 c_int64)
py_unpack_into_roots = extern("py_unpack_into_roots", (c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_unpack_store_roots = extern("py_unpack_store_roots", (c_ptr, c_ptr, c_int64, c_int64), c_void)
py_tuple_get     = extern("py_tuple_get",     (c_ptr, c_int64),         c_ptr)
py_str_len       = extern("py_str_len",       (c_ptr,),                 c_int64)
py_str_byte_len  = extern("py_str_byte_len",  (c_ptr,),                 c_int64)
py_str_char_at_byte = extern("py_str_char_at_byte", (c_ptr, c_int64), c_ptr)
py_str_codepoint_byte_len = extern("py_str_codepoint_byte_len", (c_ptr, c_int64), c_int64)
py_bytes_len     = extern("py_bytes_len",     (c_ptr,),                 c_int64)
py_bytes_data_ptr = extern("py_bytes_data_ptr", (c_ptr,), c_ptr)
py_memoryview_check_iterable = extern("py_memoryview_check_iterable", (c_ptr,), c_int64)
py_memoryview_item = extern("py_memoryview_item", (c_ptr, c_int64), c_ptr)
py_memoryview_len = extern("py_memoryview_len", (c_ptr,), c_int64)
py_int_from_i64  = extern("py_int_from_i64",  (c_int64,),               c_ptr)
py_dict_keys     = extern("py_dict_keys",     (c_ptr,),                 c_ptr)
py_set_items     = extern("py_set_items",     (c_ptr,),                 c_ptr)
py_gen_next      = extern("py_gen_next",      (c_ptr,),                 c_ptr)
py_gen_iter_next = extern("py_gen_iter_next", (c_ptr,),                 c_ptr)
py_gen_step      = extern("py_gen_step",      (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_file_readline = extern("py_file_readline", (c_ptr, c_int64),         c_ptr)
py_tuple_new     = extern("py_tuple_new",     (c_int64,),               c_ptr)
pcc_tuple_of_two = extern("pcc_tuple_of_two", (c_ptr, c_ptr),           c_ptr)
py_tuple_set_item= extern("py_tuple_set_item",(c_ptr, c_int64, c_ptr),  c_void)
py_tuple_get     = extern("py_tuple_get",     (c_ptr, c_int64),         c_ptr)
py_obj_call      = extern("py_obj_call",      (c_ptr, c_ptr, c_ptr),    c_ptr)
py_builtin_type_call_one = extern("py_builtin_type_call_one", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_call_vector_borrowed_roots = extern(
    "py_obj_call_vector_borrowed_roots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr, c_int64), c_int64)
py_obj_eq        = extern("py_obj_eq",        (c_ptr, c_ptr),           c_int64)
py_exc_new       = extern("py_exc_new",       (c_int64, c_ptr),         c_ptr)
py_err_occurred  = extern("py_err_occurred",  (),                       c_int64)
py_clear_exception = extern("py_clear_exception", (),                    c_void)
py_current_exception = extern("py_current_exception", (),                c_ptr)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,),         c_ptr)
py_exc_matches   = extern("py_exc_matches",   (c_ptr, c_ptr),           c_int64)
py_raise_owned   = extern("py_raise_owned",   (c_ptr,),                 c_void)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_obj_getitem = extern("py_obj_getitem", (c_ptr, c_ptr), c_ptr)
py_user_special_dispatch = extern(
    "py_user_special_dispatch",
    (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64, c_ptr, c_ptr),
    c_ptr,
)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_gc_track      = extern("py_gc_track",      (c_ptr,),                 c_void)
pcc_gc_alloc     = extern("pcc_gc_alloc",     (c_int64, c_int32, c_int32), c_ptr)
pcc_gc_free_object_memory = extern(
    "pcc_gc_free_object_memory", (c_ptr,), c_void
)
pcc_gc_load_ptr  = extern("pcc_gc_load_ptr",  (c_ptr, c_ptr),           c_ptr)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
py_user_iter_dispatch = extern("py_user_iter_dispatch", (c_ptr,),       c_ptr)
py_user_next_dispatch = extern("py_user_next_dispatch", (c_ptr,),       c_ptr)
pcc_capi_special_bound = extern("pcc_capi_special_bound", (c_ptr, c_ptr), c_ptr)
PySequence_Check = extern("PySequence_Check", (c_ptr,), c_int32)
pcc_capi_is_cext_type_tag = extern(
    "pcc_capi_is_cext_type_tag", (c_int64,), c_int64
)
pcc_capi_cext_object_iter = extern(
    "pcc_capi_cext_object_iter", (c_ptr,), c_ptr
)
pcc_capi_cext_object_is_iterator = extern(
    "pcc_capi_cext_object_is_iterator", (c_ptr,), c_int64
)
pcc_capi_cext_object_next = extern(
    "pcc_capi_cext_object_next", (c_ptr,), c_ptr
)
py_runtime_error_if_unset = extern(
    "py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr
)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_obj_add = extern("py_obj_add", (c_ptr, c_ptr), c_ptr)
py_builtin_len = extern("py_builtin_len", (c_ptr,), c_int64)
py_iter_class_add_members = extern("py_iter_class_add_members", (c_ptr, c_int64), c_int64)
py_iter_class_add_hint = extern("py_iter_class_add_hint", (c_ptr,), c_int64)
py_coroutine_send = extern("py_coroutine_send", (c_ptr, c_ptr, c_ptr), c_ptr)
py_coroutine_wrapper_add_members = extern("py_coroutine_wrapper_add_members", (c_ptr,), c_int64)
py_range_class_new = extern("py_range_class_new", (), c_ptr)
py_obj_hash = extern("py_obj_hash", (c_ptr,), c_int64)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_index = extern("py_obj_index", (c_ptr,), c_ptr)
py_obj_sub = extern("py_obj_sub", (c_ptr, c_ptr), c_ptr)
py_obj_mul = extern("py_obj_mul", (c_ptr, c_ptr), c_ptr)
py_obj_floordiv = extern("py_obj_floordiv", (c_ptr, c_ptr), c_ptr)
py_obj_mod = extern("py_obj_mod", (c_ptr, c_ptr), c_ptr)
py_obj_neg = extern("py_obj_neg", (c_ptr,), c_ptr)
py_int_cmp = extern("py_int_cmp", (c_ptr, c_ptr), c_int64)
py_int_to_i64 = extern("py_int_to_i64", (c_ptr, c_ptr), c_int64)
py_str_concat = extern("py_str_concat", (c_ptr, c_ptr), c_ptr)
py_obj_is_slice = extern("py_obj_is_slice", (c_ptr,), c_int64)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_obj_special_present = extern("py_obj_special_present", (c_ptr, c_ptr), c_int64)
py_obj_special_state = extern("py_obj_special_state", (c_ptr, c_ptr), c_int64)
py_obj_index_i64 = extern("py_obj_index_i64", (c_ptr,), c_int64)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_dict_entries_used = extern("py_dict_entries_used", (c_ptr,), c_int64)
py_dict_entry_step = extern("py_dict_entry_step", (c_ptr, c_int64, c_int64, c_ptr, c_ptr), c_int64)
py_dict_view_iter = extern("py_dict_view_iter", (c_ptr, c_int64), c_ptr)
py_dict_view_kind = extern("py_dict_view_kind", (c_ptr,), c_int64)
py_set_len = extern("py_set_len", (c_ptr,), c_int64)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
py_instance_setattr = extern("py_instance_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_instance_get_field = extern("py_instance_get_field", (c_ptr, c_int32), c_ptr)
py_instance_assign_field = extern("py_instance_assign_field", (c_ptr, c_int32, c_ptr), c_int64)
py_class_new_builtin = extern(
    "py_class_new_builtin", (c_ptr, c_ptr, c_int64, c_ptr, c_int64), c_ptr
)


def _require_result(result, helper_name, message):
    if ptr_is_null(result):
        py_runtime_error_if_unset(helper_name, message)
    return result


def _type_of(obj) -> int:
    if is_tagged_int(obj):
        return PY_TYPE_INT
    return load_i32(obj, 8)


def _iter_new(seq):
    if ptr_is_null(seq):
        return null()
    it = pcc_gc_alloc(32, PY_TYPE_ITER, 0)
    if ptr_is_null(it):
        return null()
    py_incref(seq)
    store_ptr(it, 16, seq)
    store_i64(it, 24, 0)
    py_gc_track(it)
    return it


def _iter_new_watching(seq, source):
    """An iterator over the snapshot ``seq`` of the set ``source`` that
    raises, as CPython's does, when ``source`` changes size while it is
    iterated: {seq 16, index 24, source 32, length 40}. PY_FLAG_ITER_SET
    also names its type; the GC visits the source slot of an iterator
    carrying that flag or PY_FLAG_ITER_DICT."""
    if ptr_is_null(seq):
        return null()
    it = pcc_gc_alloc(48, PY_TYPE_ITER, 0)
    if ptr_is_null(it):
        return null()
    py_incref(seq)
    store_ptr(it, 16, seq)
    store_i64(it, 24, 0)
    py_incref(source)
    store_ptr(it, 32, source)
    store_i64(it, 40, py_set_len(source))
    atomic_rmw_i32("or", it, 12, PY_FLAG_ITER_SET, "relaxed")
    py_gc_track(it)
    return it


@c_abi_export("py_dict_entries_iter")
def py_dict_entries_iter(d, mode: int):
    """iter() of a dict's values (``mode`` 0), items (1) or keys (4), or
    reversed() of the values or items (2, 3): an iterator over the dict's own
    entries, which it reads at each step as CPython's does.

    PY_FLAG_ITER_DICT marks it: {dict 16, entry index 24, dict 32, length
    40, items left 48, mode 56}. A reverse iterator's index is one more than
    the entry it looks at next, so no index is negative."""
    if ptr_is_null(d):
        return null()
    it = pcc_gc_alloc(64, PY_TYPE_ITER, 0)
    if ptr_is_null(it):
        return null()
    length: int = py_dict_len(d)
    py_incref(d)
    store_ptr(it, 16, d)
    store_i64(it, 24, 0)
    if (mode & 2) != 0:
        store_i64(it, 24, py_dict_entries_used(d))
    store_ptr(it, 32, null())
    store_i64(it, 40, length)
    store_i64(it, 48, length)
    store_i64(it, 56, mode)
    atomic_rmw_i32("or", it, 12, PY_FLAG_ITER_DICT, "relaxed")
    py_gc_track(it)
    return it


@c_abi_export("py_iter_copy")
def py_iter_copy(o, held):
    """A NEW iterator that stands where the PY_TYPE_ITER object ``o`` does,
    over ``held`` in place of what ``o`` walks."""
    flags: int = load_i32(o, 12) & (PY_FLAG_ITER_DICT | PY_FLAG_ITER_SET)
    size: int = 32
    if (flags & PY_FLAG_ITER_SET) != 0:
        size = 48
    if (flags & PY_FLAG_ITER_DICT) != 0:
        size = 64
    it = pcc_gc_alloc(size, PY_TYPE_ITER, 0)
    if ptr_is_null(it):
        return null()
    if ptr_is_null(held) == 0:
        py_incref(held)
    store_ptr(it, 16, held)
    store_i64(it, 24, load_i64(o, 24))
    if flags != 0:
        source = pcc_gc_load_ptr(o, ptr_add(o, 32))
        if ptr_is_null(source) == 0:
            py_incref(source)
        store_ptr(it, 32, source)
        store_i64(it, 40, load_i64(o, 40))
        atomic_rmw_i32("or", it, 12, flags, "relaxed")
    if size == 64:
        store_i64(it, 48, load_i64(o, 48))
        store_i64(it, 56, load_i64(o, 56))
    py_gc_track(it)
    return it


def _dict_entries_next(it_obj, quiet: i64):
    d = pcc_gc_load_ptr(it_obj, ptr_add(it_obj, 16))
    if ptr_is_null(d) != 0:
        _iter_exhausted(quiet)
        return null()
    expected: int = load_i64(it_obj, 40)
    if expected < 0 or py_dict_len(d) != expected:
        # Every later step fails too, as CPython's iterator remembers.
        store_i64(it_obj, 40, -1)
        _raise_changed_size(PY_FLAG_ITER_DICT)
        return null()
    mode: int = load_i64(it_obj, 56)
    position: int = load_i64(it_obj, 24)
    step: int = 1
    if (mode & 2) != 0:
        position = position - 1
        step = -1
    pair = stack_alloc(16)
    store_ptr(pair, 0, null())
    store_ptr(pair, 8, null())
    value_slot = ptr_add(pair, 8)
    if mode == 4:
        position = py_dict_entry_step(d, position, step, pair, null())
    elif (mode & 1) != 0:
        position = py_dict_entry_step(d, position, step, pair, value_slot)
    else:
        position = py_dict_entry_step(d, position, step, null(), value_slot)
    key = load_ptr(pair, 0)
    value = load_ptr(pair, 8)
    left: int = load_i64(it_obj, 48)
    if position < 0 or left == 0:
        # An exhausted iterator lets go of its dict.
        if ptr_is_null(key) == 0:
            py_decref(key)
        if ptr_is_null(value) == 0:
            py_decref(value)
        pcc_gc_store_ptr(it_obj, ptr_add(it_obj, 16), null())
        if position < 0 or (mode & 2) != 0:
            _iter_exhausted(quiet)
        else:
            py_raise_owned(py_exc_new(7, cstr("dictionary keys changed during iteration")))
        return null()
    store_i64(it_obj, 48, left - 1)
    if step > 0:
        store_i64(it_obj, 24, position + 1)
    else:
        store_i64(it_obj, 24, position)
    if mode == 4:
        return key
    if (mode & 1) == 0:
        return value
    item = py_tuple_new(2)
    if ptr_is_null(item) == 0:
        py_tuple_set_item(item, 0, key)
        py_tuple_set_item(item, 1, value)
    py_decref(key)
    py_decref(value)
    return item


def _watched_step_failed(it_obj) -> int:
    """1 with RuntimeError set when the iterated set changed size since the
    iterator was made; an exhausted iterator lets it go, as CPython's drops
    its set."""
    source = pcc_gc_load_ptr(it_obj, ptr_add(it_obj, 32))
    if ptr_is_null(source) != 0:
        return 0
    expected: int = load_i64(it_obj, 40)
    if expected >= 0 and py_set_len(source) == expected:
        seq = pcc_gc_load_ptr(it_obj, ptr_add(it_obj, 16))
        if ptr_is_null(seq) == 0 and load_i64(it_obj, 24) >= py_list_len(seq):
            pcc_gc_store_ptr(it_obj, ptr_add(it_obj, 32), null())
        return 0
    # Every later step fails too, as CPython's iterator remembers.
    store_i64(it_obj, 40, -1)
    _raise_changed_size(PY_FLAG_ITER_SET)
    return 1


def _raise_changed_size(flags: int) -> None:
    if (flags & PY_FLAG_ITER_SET) != 0:
        py_raise_owned(py_exc_new(7, cstr("Set changed size during iteration")))
    else:
        py_raise_owned(py_exc_new(7, cstr("dictionary changed size during iteration")))


@c_abi_export("py_dict_watch_check")
def py_dict_watch_check(d, expected: int) -> int:
    """0 while the dict a compiled for loop walks still holds ``expected``
    items; otherwise -1 with CPython's RuntimeError."""
    if ptr_is_null(d) != 0 or py_dict_len(d) == expected:
        return 0
    _raise_changed_size(PY_FLAG_ITER_DICT)
    return -1


@c_abi_export("py_iter_callable_new")
def py_iter_callable_new(callable, sentinel):
    # iter(callable, sentinel): reuse PY_TYPE_ITER. The single ``seq`` slot
    # holds a 2-tuple (callable, sentinel); ``index`` is a negative state
    # discriminator that never collides with a sequence iterator's index.
    if ptr_is_null(callable) or ptr_is_null(sentinel):
        return _require_result(
            null(),
            cstr("py_iter_callable_new"),
            cstr("iter(callable, sentinel) received NULL operand"),
        )
    pair = py_tuple_new(2)
    if ptr_is_null(pair):
        return _require_result(
            null(),
            cstr("py_tuple_new"),
            cstr("iter(callable, sentinel) could not allocate its state tuple"),
        )
    py_tuple_set_item(pair, 0, callable)
    py_tuple_set_item(pair, 1, sentinel)
    it = pcc_gc_alloc(32, PY_TYPE_ITER, 0)
    if ptr_is_null(it):
        _require_result(
            null(),
            cstr("py_iter_callable_new"),
            cstr("iter(callable, sentinel) could not allocate iterator state"),
        )
        py_decref(pair)
        return null()
    store_ptr(it, 16, pair)  # owned reference; dealloc decrefs it
    store_i64(it, 24, -1)    # PY_ITER_CALLABLE_ACTIVE
    py_gc_track(it)
    return it


@c_abi_export("py_dealloc_iter")
def py_dealloc_iter(o) -> None:
    seq = pcc_gc_load_ptr(o, ptr_add(o, 16))
    if not ptr_is_null(seq):
        py_decref(seq)
    if (load_i32(o, 12) & (PY_FLAG_ITER_DICT | PY_FLAG_ITER_SET)) != 0:
        source = pcc_gc_load_ptr(o, ptr_add(o, 32))
        if not ptr_is_null(source):
            py_decref(source)
    pcc_gc_free_object_memory(o)


@c_abi_export("py_obj_raise_not_iterable")
def py_obj_raise_not_iterable(o) -> None:
    """Raise iter(o)'s TypeError: "'int' object is not iterable"."""
    _raise_typed_object_error(o, cstr("' object is not iterable"))


@c_abi_export("py_obj_raise_not_awaitable")
def py_obj_raise_not_awaitable(o) -> None:
    """Raise the TypeError of ``await o``: "'int' object can't be awaited"."""
    _raise_typed_object_error(o, cstr("' object can't be awaited"))


@c_abi_export("py_obj_raise_not_exception")
def py_obj_raise_not_exception(o) -> None:
    """Raise the TypeError of ``throw(o)`` for something that is no exception."""
    _raise_type_name_error(
        cstr("exceptions must be classes or instances deriving from BaseException, not "), o, cstr(""))


def _raise_typed_object_error(o, suffix) -> None:
    """TypeError "'<type(o).__name__>" + suffix."""
    _raise_type_name_error(cstr("'"), o, suffix)


def _raise_type_name_error(prefix, o, suffix) -> None:
    """TypeError prefix + type(o).__name__ + suffix."""
    message = stack_alloc(240)
    length: int = 0
    while load_i8(prefix, length) != 0:
        store_i8(message, length, load_i8(prefix, length))
        length = length + 1
    name = py_obj_type_name(o)
    if ptr_is_null(name) == 0:
        text = py_str_utf8(name)
        count: int = py_str_byte_len(name)
        if count > 100:
            count = 100
        index: int = 0
        while index < count:
            store_i8(message, length, load_i8(text, index))
            length = length + 1
            index = index + 1
        py_decref(name)
    offset: int = 0
    while load_i8(suffix, offset) != 0:
        store_i8(message, length, load_i8(suffix, offset))
        length = length + 1
        offset = offset + 1
    store_i8(message, length, 0)
    py_raise_owned(py_exc_new(3, message))


@c_abi_export("py_obj_iter")
def py_obj_iter(o):
    return _obj_iter_body(o, 0)


@c_abi_export("py_obj_private_for_begin")
def py_obj_private_for_begin(o, cursor):
    """A compiler-private, nonsuspending for loop owns one list, tuple, bytes or iterator.

    Cursor is a raw activation-local i64, never a Python-visible object.
    Nonnegative values are exact list, tuple or bytes indices; -1 means a
    regular iterator.
    Public iter(o) and generator frames never enter this ABI.
    """
    store_i64(cursor, 0, -1)
    if (ptr_is_null(o) == 0 and is_tagged_int(o) == 0
            and load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0
            and _type_of(o) == PY_TYPE_LIST):
        py_incref(o)
        store_i64(cursor, 0, 0)
        return o
    if ptr_is_null(o) == 0 and (_type_of(o) == PY_TYPE_BYTES or _type_of(o) == PY_TYPE_TUPLE):
        py_incref(o)
        store_i64(cursor, 0, 0)
        return o
    return py_obj_iter(o)


@c_abi_export("py_obj_private_for_next")
def py_obj_private_for_next(owner_slot, cursor):
    """Next owned object, using the same live list length and error order."""
    index: int = load_i64(cursor, 0)
    if index >= 0:
        listed = pcc_list_item_alone(load_ptr(owner_slot, 0), index)
        if ptr_is_null(listed) == 0:
            store_i64(cursor, 0, index + 1)
            return listed
    current = pcc_gc_load_ptr(null(), owner_slot)
    if index < 0:
        return py_obj_iter_next(current)
    if ptr_is_null(current) != 0:
        return _require_result(null(), cstr("for private cursor"), cstr("lost iterable owner"))
    if _type_of(current) == PY_TYPE_BYTES:
        # Immutable: the length and the byte are read in place, and an item
        # is a tagged int. Nothing here can move or retire the owner.
        if index >= load_i64(current, PYBYTESOBJECT_BYTE_LEN_OFFSET):
            _iter_exhausted(1)
            return null()
        store_i64(cursor, 0, index + 1)
        return tag_int(load_i8(current, PYBYTESOBJECT_DATA_OFFSET + index) & 255)
    if _type_of(current) == PY_TYPE_TUPLE:
        if index >= py_tuple_len(current):
            _iter_exhausted(1)
            return null()
        store_i64(cursor, 0, index + 1)
        return _require_result(py_tuple_get(current, index), cstr("py_tuple_get"), cstr("tuple item missing in a loop"))
    if (_type_of(current) != PY_TYPE_LIST
            or load_i32(global_addr("pcc_gc_list_container_mode"), 0) == 0):
        # A C extension may retype a value, or a runtime configuration may
        # disable the raw lane. Materialize the original sequence iterator
        # at the SAME index, not a fresh call to its dynamic __iter__.
        iterator = _iter_new(current)
        if ptr_is_null(iterator) != 0:
            return _require_result(null(), cstr("py_iter_new"), cstr("sequence iterator allocation failed"))
        store_i64(iterator, 24, index)
        pcc_gc_store_root_take(owner_slot, iterator)
        store_i64(cursor, 0, -1)
        return py_obj_iter_next(pcc_gc_load_ptr(null(), owner_slot))
    length: int = py_list_len(current)
    if index >= length:
        _iter_exhausted(1)
        return null()
    # The private activation root, not a cached raw pointer, still owns the
    # sequence across the list helper's lock/poll boundary.
    current = pcc_gc_load_ptr(null(), owner_slot)
    item = py_list_get(current, index)
    if ptr_is_null(item) != 0:
        # Another thread made the list shorter since its length was read.
        _iter_exhausted(1)
        return null()
    store_i64(cursor, 0, index + 1)
    return item


@c_abi_export("py_obj_private_for_unpack")
def py_obj_private_for_unpack(owner_slot, cursor, roots, count: int, owned: int) -> int:
    """One step of a private loop whose item goes to ``count`` local names.

    ``roots`` and ``owned`` are those of py_unpack_into_roots. 2: the items
    are in the roots, and no tuple was made or kept for them. 1: nothing
    changed; the caller takes this step with py_obj_private_for_next and
    unpacks its item. 0: the loop ended or failed, as when that function
    answers NULL.

    A zip() gives its items here without its tuple. A list gives them from
    an item that is an exact tuple or list of this length.
    """
    index: int = load_i64(cursor, 0)
    current = load_ptr(owner_slot, 0)
    if index < 0:
        if py_iter_adapter_kind(current) == _ADAPTER_ZIP:
            return _zip_unpack(current, roots, count, owned)
        return 1
    if (ptr_is_null(current) != 0 or _type_of(current) != PY_TYPE_LIST
            or load_i32(global_addr("pcc_gc_list_container_mode"), 0) == 0):
        return 1
    if index >= py_list_len(current):
        return 1
    item = py_list_get(current, index)
    if ptr_is_null(item) != 0:
        return 1
    stored: int = py_unpack_into_roots(item, roots, count, owned)
    if stored != 0:
        store_i64(cursor, 0, index + 1)
    py_decref(item)
    return 1 + stored


@c_abi_export("py_obj_unpack_iter")
def py_obj_unpack_iter(o):
    """iter(o) for ``a, b = o``: a type with neither __iter__ nor the
    sequence protocol raises CPython's "cannot unpack non-iterable int
    object"; an error raised by an __iter__ itself passes through."""
    return _obj_iter_body(o, 1)


@c_abi_export("py_unpack_any_into_roots")
def py_unpack_any_into_roots(source, roots, count: int) -> int:
    """Unpack any source into ``count`` empty roots: 0, or -1 with the
    exception set.

    ``roots`` has the addresses of the roots. An item goes to its root as the
    iterator gives it. After an error the first roots hold the items that came
    before it, and the caller releases what its roots hold.
    """
    if py_unpack_into_roots(source, roots, count, 0) != 0:
        return 0
    it = py_obj_unpack_iter(source)
    if ptr_is_null(it) != 0:
        return -1
    index: int = 0
    while index < count:
        item = py_obj_iter_next(it)
        if ptr_is_null(item) != 0:
            break
        store_ptr(load_ptr(roots, index * C_POINTER_SIZE), 0, item)
        index = index + 1
    extra = null()
    if index == count:
        extra = py_obj_iter_next(it)
    failed: int = 0
    if ptr_is_null(extra) != 0:
        failed = _unpack_iteration_failed()
    py_decref(it)
    if failed != 0:
        return -1
    if index < count:
        _raise_unpacked_count(cstr("not enough values to unpack (expected "), count, index)
        return -1
    if ptr_is_null(extra) != 0:
        return 0
    py_decref(extra)
    # CPython says how many there are where the source knows it.
    length: int = _length_of_container(source)
    if length <= count:
        length = -1
    _raise_unpacked_count(cstr("too many values to unpack (expected "), count, length)
    return -1


@c_abi_export("py_unpack_names")
def py_unpack_names(source, roots, count: int, owned: int) -> int:
    """Unpack any source into the roots of ``count`` names: 0, or -1 with the
    exception set and no root changed.

    ``roots``, ``owned`` and the most names are those of py_unpack_into_roots.
    A source that it does not take gives its items to ``taken`` first.
    """
    if py_unpack_into_roots(source, roots, count, owned) != 0:
        return 0
    taken = stack_alloc(_UNPACK_WORDS * C_POINTER_SIZE)
    memset(taken, 0, _UNPACK_WORDS * C_POINTER_SIZE)
    words = stack_alloc(_UNPACK_WORDS * C_POINTER_SIZE)
    index: int = 0
    while index < count:
        store_ptr(words, index * C_POINTER_SIZE, ptr_add(taken, index * C_POINTER_SIZE))
        index = index + 1
    if py_unpack_any_into_roots(source, words, count) != 0:
        while index > 0:
            index = index - 1
            py_decref(load_ptr(taken, index * C_POINTER_SIZE))
        return -1
    py_unpack_store_roots(taken, roots, count, owned)
    return 0


def _length_of_container(source) -> int:
    tag: int = _type_of(source)
    if tag == PY_TYPE_LIST:
        return py_list_len(source)
    if tag == PY_TYPE_TUPLE:
        return py_tuple_len(source)
    if tag == PY_TYPE_DICT:
        return py_dict_len(source)
    return -1


def _raise_unpacked_count(text, expected: int, got: int) -> None:
    """ValueError ``text``, then "N, got M)", or "N)" for a negative ``got``."""
    message = stack_alloc(96)
    length: int = _append_text(message, 0, text)
    length = _append_decimal(message, length, expected)
    if got >= 0:
        length = _append_text(message, length, cstr(", got "))
        length = _append_decimal(message, length, got)
    length = _append_text(message, length, cstr(")"))
    store_i8(message, length, 0)
    py_raise_owned(py_exc_new(2, message))


@c_abi_export("py_obj_unpack_ex")
def py_obj_unpack_ex(o, before: int, after: int):
    """CPython's starred unpacking (UNPACK_EX) of ``o``.

    Returns one list of ``before + 1 + after`` items (NEW): the leading
    items, a list of the middle ones, then the trailing items; or NULL with
    the exception set. A non-iterable operand raises "cannot unpack
    non-iterable int object", too few items ValueError "not enough values to
    unpack (expected at least 2, got 1)".
    """
    it = py_obj_unpack_iter(o)
    if ptr_is_null(it) != 0:
        return null()
    items = py_list_new(0)
    if ptr_is_null(items) != 0:
        py_decref(it)
        return null()
    done: int = 0
    while done == 0:
        item = py_obj_iter_next(it)
        if ptr_is_null(item) != 0:
            done = 1
        else:
            py_list_append(items, item)
            py_decref(item)
            if py_err_occurred() != 0:
                done = 2
    py_decref(it)
    if done == 2 or _unpack_iteration_failed() != 0:
        py_decref(items)
        return null()
    count: int = py_list_len(items)
    if count < before + after:
        _raise_unpacked_count(cstr("not enough values to unpack (expected at least "), before + after, count)
        py_decref(items)
        return null()
    out = py_list_new(0)
    middle = py_list_new(0)
    if ptr_is_null(out) != 0 or ptr_is_null(middle) != 0:
        if ptr_is_null(out) == 0:
            py_decref(out)
        if ptr_is_null(middle) == 0:
            py_decref(middle)
        py_decref(items)
        return null()
    index: int = 0
    while index < count:
        item = py_list_get(items, index)
        if index >= before and index < count - after:
            py_list_append(middle, item)
        else:
            if index == count - after:
                py_list_append(out, middle)
            py_list_append(out, item)
        py_decref(item)
        index = index + 1
    if after == 0:
        py_list_append(out, middle)
    py_decref(middle)
    py_decref(items)
    if py_err_occurred() != 0:
        py_decref(out)
        return null()
    return out


def _unpack_iteration_failed() -> int:
    """1 when iteration ended on an exception other than StopIteration."""
    current = py_current_exception()
    if ptr_is_null(current) != 0:
        return 0
    if py_exc_matches(current, py_exc_builtin_class(8)) != 0:  # StopIteration
        py_clear_exception()
        return 0
    return 1


def _append_text(message, length: int, text) -> int:
    offset: int = 0
    while load_i8(text, offset) != 0:
        store_i8(message, length + offset, load_i8(text, offset))
        offset = offset + 1
    return length + offset


def _append_decimal(message, length: int, value: int) -> int:
    digits = stack_alloc(24)
    count: int = 0
    rest: int = value
    if rest == 0:
        store_i8(digits, 0, 48)
        count = 1
    while rest > 0:
        store_i8(digits, count, 48 + rest % 10)
        rest = rest // 10
        count = count + 1
    index: int = 0
    while index < count:
        store_i8(message, length + index, load_i8(digits, count - 1 - index))
        index = index + 1
    return length + count


def _obj_iter_body(o, unpacking: int):
    if ptr_is_null(o):
        return _require_result(
            null(),
            cstr("py_obj_iter"),
            cstr("py_obj_iter received NULL object"),
        )
    tag: int = _type_of(o)
    if (
        tag == PY_TYPE_ITER
        or tag == PY_TYPE_GEN
        or tag == PY_TYPE_FILE
    ):
        py_incref(o)
        return o
    if (
        tag == PY_TYPE_LIST
        or tag == PY_TYPE_TUPLE
        or tag == PY_TYPE_STR
        or tag == PY_TYPE_BYTES
        or tag == PY_TYPE_BYTEARRAY
        or tag == PY_TYPE_MEMORYVIEW
    ):                                      # list / tuple / str / bytes-like
        if tag == PY_TYPE_MEMORYVIEW and py_memoryview_check_iterable(o) != 0:
            return null()
        return _require_result(
            _iter_new(o),
            cstr("py_iter_new"),
            cstr("sequence iterator allocation failed without setting an exception"),
        )
    if tag == PY_TYPE_DICT:                          # dict -> keys iterator
        return _require_result(
            py_dict_entries_iter(o, 4),
            cstr("py_dict_entries_iter"),
            cstr("dictionary iterator allocation failed without setting an exception"),
        )
    if tag == PY_TYPE_SET:                          # set -> snapshot item list
        items = py_set_items(o)
        if ptr_is_null(items):
            return _require_result(
                null(),
                cstr("py_set_items"),
                cstr("set iterator snapshot failed without setting an exception"),
            )
        # type() names it set_iterator, not list_iterator.
        it = _iter_new_watching(items, o)
        if ptr_is_null(it):
            _require_result(
                null(),
                cstr("py_iter_new"),
                cstr("set iterator allocation failed without setting an exception"),
            )
        py_decref(items)
        return it
    if pcc_capi_is_cext_type_tag(tag) != 0:
        it = pcc_capi_cext_object_iter(o)
        if ptr_is_null(it) == 0 or py_err_occurred() != 0:
            return it
    view: int = py_dict_view_kind(o)
    if view >= 0:
        return py_dict_view_iter(o, view)
    kind: int = _lazy_kind(o)
    if kind == _RANGE_CLASS:
        return py_range_iter(o)
    if kind >= 0:
        # map, filter, zip, enumerate and reversed are their own iterators.
        py_incref(o)
        return o
    handled = stack_alloc(8)
    store_i64(handled, 0, 0)
    dunder = py_user_special_dispatch(o, cstr("__iter__"), null(), null(), 0, 0, null(), handled)
    if not ptr_is_null(dunder):
        if py_obj_is_iterator(dunder) != 0:
            return dunder
        py_obj_raise_bad_iterator(o, cstr(".__iter__() must return an iterator, not "), dunder)
        py_decref(dunder)
        return null()
    if py_err_occurred() != 0:
        if py_obj_special_state(o, cstr("__iter__")) == 2:
            # __iter__ = None says that the type is not iterable.
            py_clear_exception()
            py_obj_raise_not_iterable(o)
        return null()
    if load_i64(handled, 0) == 0 and _iter_type_has_getitem(o) != 0:
        # CPython's sequence protocol: a type with __getitem__ and no
        # __iter__ iterates o[0], o[1], ... until IndexError/StopIteration.
        return _require_result(
            _iter_new(o),
            cstr("py_obj_iter"),
            cstr("sequence iterator allocation failed without an exception"),
        )
    if unpacking != 0:
        _raise_cannot_unpack(o)
    else:
        py_obj_raise_not_iterable(o)
    return null()


@c_abi_export("py_obj_is_iterator")
def py_obj_is_iterator(value) -> int:
    """PyIter_Check: whether the type of ``value`` has a next step."""
    if is_tagged_int(value) != 0:
        return 0
    tag: int = _type_of(value)
    if tag == PY_TYPE_ITER or tag == PY_TYPE_GEN or tag == PY_TYPE_FILE:
        return 1
    if py_obj_special_state(value, cstr("__next__")) != 0 or py_iter_adapter_kind(value) >= 0:
        return 1
    return pcc_capi_cext_object_is_iterator(value)


@c_abi_export("py_obj_raise_bad_iterator")
def py_obj_raise_bad_iterator(o, text, result) -> None:
    """TypeError "<type(o).__name__><text><type(result).__name__>" for a special
    method of ``o`` that returned ``result``, which is no iterator. A NULL
    result adds no name."""
    message = py_obj_type_name(o)
    if ptr_is_null(message) == 0:
        message = _joined(message, py_str_new(text, strlen(text)))
    if ptr_is_null(message) == 0 and ptr_is_null(result) == 0:
        message = _joined(message, py_obj_type_name(result))
    if ptr_is_null(message) == 0:
        py_raise_owned(py_exc_new(3, py_str_utf8(message)))
        py_decref(message)


def _joined(head, tail):
    """head + tail, both released; NULL when one of them is."""
    if ptr_is_null(tail) != 0:
        py_decref(head)
        return null()
    whole = py_str_concat(head, tail)
    py_decref(head)
    py_decref(tail)
    return whole


def _raise_cannot_unpack(o) -> None:
    """TypeError "cannot unpack non-iterable <type(o).__name__> object"."""
    prefix = cstr("cannot unpack non-iterable ")
    message = stack_alloc(160)
    length: int = 0
    while load_i8(prefix, length) != 0:
        store_i8(message, length, load_i8(prefix, length))
        length = length + 1
    name = py_obj_type_name(o)
    if ptr_is_null(name) == 0:
        text = py_str_utf8(name)
        count: int = py_str_byte_len(name)
        if count > 100:
            count = 100
        index: int = 0
        while index < count:
            store_i8(message, length, load_i8(text, index))
            length = length + 1
            index = index + 1
        py_decref(name)
    suffix = cstr(" object")
    offset: int = 0
    while load_i8(suffix, offset) != 0:
        store_i8(message, length, load_i8(suffix, offset))
        length = length + 1
        offset = offset + 1
    store_i8(message, length, 0)
    py_raise_owned(py_exc_new(3, message))


def _iter_type_has_getitem(o) -> int:
    """1 when type(o) is a user class whose MRO defines __getitem__."""
    if ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return 0
    tag: int = load_i32(o, 8)
    if tag != PY_TYPE_INSTANCE and tag < PY_TYPE_USER_CLASS_START:
        return 0
    if pcc_capi_is_cext_type_tag(tag) != 0:
        return 0
    cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return 0
    # The type-level lookup also sees a __getitem__ held in the class
    # namespace (type("T", (), {...})), not only its method table.
    return py_obj_special_present(o, cstr("__getitem__"))


@c_abi_export("py_obj_next")
def py_obj_next(it_obj):
    return _obj_next_body(it_obj, 0)


@c_abi_export("py_obj_iter_next")
def py_obj_iter_next(it_obj):
    """Iteration consumer entry: NULL without an exception also means done.

    The end of a native sequence or of a generator needs no StopIteration
    object. User next and tuple-wrapper paths retain their exception result;
    consumers still match and consume StopIteration from those paths.
    Explicit next(it) keeps py_obj_next and its observable exception/value.
    """
    return _obj_next_body(it_obj, 1)


@c_abi_export("py_obj_next_step")
def py_obj_next_step(it_obj, quiet_exhaustion: i64, waits):
    """py_obj_next, or py_obj_iter_next with ``quiet_exhaustion``, for a
    function that can wait while a generator waits; see py_gen_step."""
    if not ptr_is_null(it_obj) and is_tagged_int(it_obj) == 0 and load_i32(it_obj, 8) == PY_TYPE_GEN:
        return py_gen_step(it_obj, null(), null(), waits)
    store_i64(waits, 0, 0)
    return _obj_next_body(it_obj, quiet_exhaustion)


@c_abi_export("pcc_iter_exhausted_impl")
def _iter_exhausted(quiet: i64) -> None:
    if quiet != 0:
        # The old path selected StopIteration after retiring its temporaries.
        # Clear a cleanup callback's pending error just as consuming that
        # selecting exception would, rather than exposing a different error.
        py_clear_exception()
    else:
        py_raise_owned(py_exc_new(8, null()))


# The position of a list or bytearray iterator that has ended: past every
# length, so that growing the sequence does not bring the iterator back.
_ITER_ENDED = 4611686018427387904


def _instance_next(it_obj, quiet_exhaustion: i64):
    """next(it_obj) by its class: a lazy builtin iterator or its __next__."""
    adapter: int = py_iter_adapter_kind(it_obj)
    if adapter >= 0:
        return _adapter_next(it_obj, adapter, quiet_exhaustion)
    item = py_user_next_dispatch(it_obj)
    if ptr_is_null(item) == 0 or py_err_occurred() != 0:
        return item
    _raise_typed_object_error(it_obj, cstr("' object is not an iterator"))
    return null()


@c_abi_export("pcc_iter_next_impl")
def _obj_next_body(it_obj, quiet_exhaustion: i64):
    if not ptr_is_null(it_obj):
        if is_tagged_int(it_obj) == 0:
            tag: int = load_i32(it_obj, 8)
            if tag == PY_TYPE_ITER and load_i64(it_obj, 24) >= 0 and (load_i32(it_obj, 12) & (PY_FLAG_ITER_DICT | PY_FLAG_ITER_SET)) == 0:
                # A list iterator owns its list, of which an item comes with
                # a reference of its own.
                found = pcc_list_item_alone(load_ptr(it_obj, 16), load_i64(it_obj, 24))
                if ptr_is_null(found) == 0:
                    store_i64(it_obj, 24, load_i64(it_obj, 24) + 1)
                    return found
            if tag == PY_TYPE_GEN:      # PY_TYPE_GEN
                if quiet_exhaustion != 0:
                    return py_gen_iter_next(it_obj)
                return _require_result(
                    py_gen_next(it_obj),
                    cstr("py_gen_next"),
                    cstr(
                        "generator next returned NULL without StopIteration or an exception"
                    ),
                )
            if tag == PY_TYPE_INSTANCE or (tag >= PY_TYPE_USER_CLASS_START and tag < PY_TYPE_CEXT_TAG_BASE):
                return _instance_next(it_obj, quiet_exhaustion)
            if tag == PY_TYPE_FILE:
                line = py_file_readline(it_obj, -1)
                if ptr_is_null(line):
                    return _require_result(
                        null(),
                        cstr("py_file_readline"),
                        cstr(
                            "file iterator readline returned NULL without an exception"
                        ),
                    )
                line_tag: int = _type_of(line)
                line_length: int = -1
                if line_tag == PY_TYPE_STR:
                    line_length = py_str_len(line)
                elif line_tag == PY_TYPE_BYTES:
                    line_length = py_bytes_len(line)
                if line_length == 0:
                    py_decref(line)
                    _iter_exhausted(quiet_exhaustion)
                    return null()
                if line_length < 0:
                    py_decref(line)
                    return _require_result(
                        null(),
                        cstr("py_file_readline"),
                        cstr("file iterator readline returned a non-line object"),
                    )
                return line
            if pcc_capi_is_cext_type_tag(tag) != 0:
                item = pcc_capi_cext_object_next(it_obj)
                if ptr_is_null(item) == 0 or py_err_occurred() != 0:
                    return item
    if ptr_is_null(it_obj) or _type_of(it_obj) != PY_TYPE_ITER:
        return _instance_next(it_obj, quiet_exhaustion)

    if load_i64(it_obj, 24) <= _TUPLE_ITER_START:
        return _tuple_iter_transaction(it_obj, 0)
    watched: int = load_i32(it_obj, 12) & (PY_FLAG_ITER_DICT | PY_FLAG_ITER_SET)
    if watched != 0:
        if watched == PY_FLAG_ITER_DICT:
            return _dict_entries_next(it_obj, quiet_exhaustion)
        if _watched_step_failed(it_obj) != 0:
            return null()
    it_slot = stack_alloc(8)
    store_ptr(it_slot, 0, it_obj)
    it_obj = load_ptr(it_slot, 0)
    index: int = load_i64(it_obj, 24)
    if index < 0:
        # Callable-iterator: iter(callable, sentinel).
        if index == -2:                       # PY_ITER_CALLABLE_DONE
            _iter_exhausted(quiet_exhaustion)
            return null()
        pair = pcc_gc_load_ptr(it_obj, ptr_add(it_obj, 16))
        callable = py_tuple_get(pair, 0)
        if ptr_is_null(callable):
            return _require_result(
                null(),
                cstr("py_tuple_get"),
                cstr("callable iterator lost its callable"),
            )
        callable_slot = stack_alloc(8)
        store_ptr(callable_slot, 0, callable)
        it_obj = load_ptr(it_slot, 0)
        pair = pcc_gc_load_ptr(it_obj, ptr_add(it_obj, 16))
        sentinel = py_tuple_get(pair, 1)
        if ptr_is_null(sentinel):
            _require_result(
                null(),
                cstr("py_tuple_get"),
                cstr("callable iterator lost its sentinel"),
            )
            py_decref(load_ptr(callable_slot, 0))
            return null()
        sentinel_slot = stack_alloc(8)
        store_ptr(sentinel_slot, 0, sentinel)
        args = py_tuple_new(0)
        if ptr_is_null(args):
            _require_result(
                null(),
                cstr("py_tuple_new"),
                cstr("callable iterator could not allocate its argument tuple"),
            )
            py_decref(load_ptr(callable_slot, 0))
            py_decref(load_ptr(sentinel_slot, 0))
            return null()
        args_slot = stack_alloc(8)
        store_ptr(args_slot, 0, args)
        none_obj = global_load_ptr("py_None")
        result = py_obj_call(
            load_ptr(callable_slot, 0),
            load_ptr(args_slot, 0),
            none_obj,
        )
        result_slot = stack_alloc(8)
        store_ptr(result_slot, 0, result)
        if ptr_is_null(result):
            _require_result(
                null(),
                cstr("py_obj_call"),
                cstr("callable iterator returned NULL without setting an exception"),
            )
        py_decref(load_ptr(args_slot, 0))
        py_decref(load_ptr(callable_slot, 0))
        if ptr_is_null(result):
            py_decref(load_ptr(sentinel_slot, 0))
            return null()
        is_stop: int = py_obj_eq(
            load_ptr(result_slot, 0),
            load_ptr(sentinel_slot, 0),
        )
        had_error: int = py_err_occurred()
        py_decref(load_ptr(sentinel_slot, 0))
        if had_error != 0:
            py_decref(load_ptr(result_slot, 0))
            return null()
        if is_stop != 0:
            py_decref(load_ptr(result_slot, 0))
            it_obj = load_ptr(it_slot, 0)
            store_i64(it_obj, 24, -2)          # PY_ITER_CALLABLE_DONE
            _iter_exhausted(quiet_exhaustion)
            return null()
        return load_ptr(result_slot, 0)

    seq = pcc_gc_load_ptr(it_obj, ptr_add(it_obj, 16))
    if ptr_is_null(seq) != 0:
        # An exhausted sequence-protocol iterator stays exhausted.
        _iter_exhausted(quiet_exhaustion)  # StopIteration
        return null()
    tag: int = _type_of(seq)
    n: int = 0
    step: int = 1
    item = null()
    if tag == PY_TYPE_LIST:
        if index < py_list_len(seq):
            item = py_list_get(seq, index)
        if ptr_is_null(item) != 0:
            # Another thread may have made the list shorter since its length
            # was read. An ended iterator stays ended when the list grows.
            store_i64(it_obj, 24, _ITER_ENDED)
            _iter_exhausted(quiet_exhaustion)
            return null()
    elif tag == PY_TYPE_TUPLE:
        n = py_tuple_len(seq)
        if index >= n:
            _iter_exhausted(quiet_exhaustion)
            return null()
        it_obj = load_ptr(it_slot, 0)
        seq = pcc_gc_load_ptr(it_obj, ptr_add(it_obj, 16))
        item = py_tuple_get(seq, index)
    elif tag == PY_TYPE_STR:
        # A str iterator's index is the byte offset of its next character.
        # Fetching by codepoint index rescanned a non-ASCII string from its
        # first byte for every item, which made iteration quadratic.
        n = py_str_byte_len(seq)
        if index >= n:
            _iter_exhausted(quiet_exhaustion)
            return null()
        it_obj = load_ptr(it_slot, 0)
        seq = pcc_gc_load_ptr(it_obj, ptr_add(it_obj, 16))
        step = py_str_codepoint_byte_len(seq, index)
        item = py_str_char_at_byte(seq, index)
    elif tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        # An item is its byte, 0..255: a tagged int read in place, with no
        # boxed index or generic subscript. The length is read on every
        # step, so a bytearray that shrinks or grows while iterated ends or
        # continues as CPython's iterator does.
        n = py_bytes_len(seq)
        if index >= n:
            store_i64(it_obj, 24, _ITER_ENDED)
            _iter_exhausted(quiet_exhaustion)
            return null()
        item = tag_int(load_i8(py_bytes_data_ptr(seq), index) & 255)
    elif tag == PY_TYPE_MEMORYVIEW:
        n = py_memoryview_len(seq)
        if py_err_occurred() != 0:
            return null()  # Released while it was iterated.
        if index >= n:
            _iter_exhausted(quiet_exhaustion)
            return null()
        item = py_memoryview_item(seq, index)
    else:
        # CPython's sequence iterator: seq[index], ending at IndexError or
        # StopIteration, after which the iterator drops its sequence.
        idx = py_int_from_i64(index)
        if ptr_is_null(idx):
            return _require_result(
                null(),
                cstr("py_int_from_i64"),
                cstr("sequence iterator could not allocate its index"),
            )
        it_obj = load_ptr(it_slot, 0)
        seq = pcc_gc_load_ptr(it_obj, ptr_add(it_obj, 16))
        item = py_obj_getitem(seq, idx)
        py_decref(idx)
        if ptr_is_null(item) and py_err_occurred() != 0:
            current = py_current_exception()
            if (py_exc_matches(current, py_exc_builtin_class(5)) != 0  # IndexError
                    or py_exc_matches(current, py_exc_builtin_class(8)) != 0):  # StopIteration
                py_clear_exception()
                it_obj = load_ptr(it_slot, 0)
                pcc_gc_store_ptr(it_obj, ptr_add(it_obj, 16), null())
                _iter_exhausted(quiet_exhaustion)  # StopIteration
                return null()
            return null()
    if ptr_is_null(item):
        return _require_result(
            null(),
            cstr("py_obj_next"),
            cstr("iterator element lookup returned NULL without setting an exception"),
        )
    item_slot = stack_alloc(8)
    store_ptr(item_slot, 0, item)
    it_obj = load_ptr(it_slot, 0)
    store_i64(it_obj, 24, index + step)
    return load_ptr(item_slot, 0)


@c_abi_export("py_enumerate_list")
def py_enumerate_list(iterable, start: int):
    it = py_obj_iter(iterable)
    if ptr_is_null(it) != 0:
        return null()
    it_slot = stack_alloc(8)
    item_slot = stack_alloc(8)
    index_slot = stack_alloc(8)
    store_ptr(it_slot, 0, it)
    store_ptr(item_slot, 0, null())
    store_ptr(index_slot, 0, null())
    out = py_list_new(4)
    if ptr_is_null(out) != 0:
        _require_result(
            null(),
            cstr("py_list_new"),
            cstr("enumerate could not allocate its result list"),
        )
        py_decref(load_ptr(it_slot, 0))
        return null()

    index: int = start
    done: int = 0
    while done == 0:
        item = py_obj_next(it)
        if ptr_is_null(item) != 0:
            if py_err_occurred() != 0:
                current = py_current_exception()
                stop = py_exc_builtin_class(8)  # PY_EXC_STOPITERATION
                if py_exc_matches(current, stop) != 0:
                    py_clear_exception()
                else:
                    py_decref(load_ptr(it_slot, 0))
                    py_decref(out)
                    return null()
            done = 1
        else:
            store_ptr(item_slot, 0, item)
            pair = py_tuple_new(2)
            if ptr_is_null(pair) != 0:
                _require_result(
                    null(),
                    cstr("py_tuple_new"),
                    cstr("enumerate could not allocate an output pair"),
                )
                py_decref(load_ptr(item_slot, 0))
                py_decref(load_ptr(it_slot, 0))
                py_decref(out)
                return null()
            index_obj = py_int_from_i64(index)
            if ptr_is_null(index_obj) != 0:
                _require_result(
                    null(),
                    cstr("py_int_from_i64"),
                    cstr("enumerate could not allocate an index object"),
                )
                py_decref(load_ptr(item_slot, 0))
                py_decref(pair)
                py_decref(load_ptr(it_slot, 0))
                py_decref(out)
                return null()
            store_ptr(index_slot, 0, index_obj)
            index_obj = load_ptr(index_slot, 0)
            py_tuple_set_item(pair, 0, index_obj)
            py_decref(load_ptr(index_slot, 0))
            py_tuple_set_item(pair, 1, item)
            py_decref(load_ptr(item_slot, 0))
            py_list_append(out, pair)
            if py_err_occurred() != 0:
                py_decref(pair)
                py_decref(load_ptr(it_slot, 0))
                py_decref(out)
                return null()
            py_decref(pair)
            index = index + 1

    py_decref(load_ptr(it_slot, 0))
    return out


# Tuple-subclass iterators retain the wrapper, not only its private payload.
# Encode index i as -3-i so ordinary and callable iterators keep their layouts.
_TUPLE_ITER_START = -3
_TUPLE_ITER_OLD_ERROR = 0
_TUPLE_ITER_INPUT = 1
_TUPLE_ITER_WRAPPER = 2
_TUPLE_ITER_RESULT = 3
_TUPLE_ITER_ERROR = 4
_TUPLE_ITER_COUNT = 5

define_global_i32("pcc_tuple_iter_borrowed_map", -1)
define_global_i32("pcc_tuple_iter_owned_map", 5)


def _tuple_iter_drop(slots, index: int) -> None:
    pcc_gc_store_root(ptr_add(slots, index * C_POINTER_SIZE), null())


def _tuple_iter_body(slots, borrowed, create: int) -> int:
    input_slot = ptr_add(slots, _TUPLE_ITER_INPUT * C_POINTER_SIZE)
    if pcc_gc_root_copy_borrowed(input_slot, borrowed) < 0:
        py_runtime_error_if_unset(cstr("tuple iterator"), cstr("input owner copy failed"))
        return -1
    result_slot = ptr_add(slots, _TUPLE_ITER_RESULT * C_POINTER_SIZE)
    if create != 0:
        store_ptr(result_slot, 0, pcc_gc_alloc(32, PY_TYPE_ITER, 0))
        if ptr_is_null(load_ptr(result_slot, 0)) == 0:
            store_ptr(load_ptr(result_slot, 0), 16, null())
            store_i64(load_ptr(result_slot, 0), 24, _TUPLE_ITER_START)
        if ptr_is_null(load_ptr(result_slot, 0)) != 0:
            py_runtime_error_if_unset(cstr("tuple iterator"), cstr("iterator allocation failed"))
            return -1
        iterator = load_ptr(result_slot, 0)
        pcc_gc_store_ptr(iterator, ptr_add(iterator, 16), load_ptr(input_slot, 0))
        py_gc_track(load_ptr(result_slot, 0))
        if py_err_occurred() != 0:
            return -1
        return 0
    iterator = load_ptr(input_slot, 0)
    wrapper_slot = ptr_add(slots, _TUPLE_ITER_WRAPPER * C_POINTER_SIZE)
    if pcc_gc_root_copy(wrapper_slot, ptr_add(iterator, 16)) < 0:
        py_runtime_error_if_unset(cstr("tuple iterator"), cstr("wrapper owner copy failed"))
        return -1
    if ptr_is_null(load_ptr(wrapper_slot, 0)) != 0:
        py_raise_owned(py_exc_new(8, null()))
        return -1
    index: int = _TUPLE_ITER_START - load_i64(load_ptr(input_slot, 0), 24)
    store_ptr(result_slot, 0, py_tuple_iter_next(load_ptr(wrapper_slot, 0), index))
    if ptr_is_null(load_ptr(result_slot, 0)) != 0:
        py_runtime_error_if_unset(cstr("tuple iterator"), cstr("tuple next returned NULL without an exception"))
        return -1
    if py_err_occurred() != 0:
        return -1
    store_i64(load_ptr(input_slot, 0), 24, _TUPLE_ITER_START - index - 1)
    return 0


def _tuple_iter_transaction(value, create: int):
    # Raw entry requires a caller-owned root, as for the protocol adapter.
    # Every NEW item is published before any cleanup call.
    borrowed = stack_alloc(C_POINTER_SIZE)
    store_ptr(borrowed, 0, value)
    pcc_gc_frame_enter(global_addr("pcc_tuple_iter_borrowed_map"), borrowed)
    slots = stack_alloc(_TUPLE_ITER_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _TUPLE_ITER_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_tuple_iter_owned_map"), slots)
    py_tls_exc_swap_slot(ptr_add(slots, _TUPLE_ITER_OLD_ERROR * C_POINTER_SIZE))
    status: int = _tuple_iter_body(slots, borrowed, create)
    error_slot = ptr_add(slots, _TUPLE_ITER_ERROR * C_POINTER_SIZE)
    py_tls_exc_swap_slot(error_slot)
    store_ptr(borrowed, 0, null())
    if status != 0 and create == 0 and ptr_is_null(load_ptr(error_slot, 0)) == 0:
        stop_class = py_exc_builtin_class(8)
        stopped: int = py_exc_matches(load_ptr(error_slot, 0), stop_class)
        if stopped != 0:
            # The wrapper scratch owner keeps finalizers outside the heap
            # store. Repeated next sees NULL and raises StopIteration.
            iterator = load_ptr(slots, _TUPLE_ITER_INPUT * C_POINTER_SIZE)
            pcc_gc_store_ptr(iterator, ptr_add(iterator, 16), null())
    _tuple_iter_drop(slots, _TUPLE_ITER_WRAPPER)
    _tuple_iter_drop(slots, _TUPLE_ITER_INPUT)
    if status != 0:
        _tuple_iter_drop(slots, _TUPLE_ITER_RESULT)
    py_clear_exception()
    if ptr_is_null(load_ptr(error_slot, 0)) == 0:
        pcc_gc_store_root(ptr_add(slots, _TUPLE_ITER_OLD_ERROR * C_POINTER_SIZE), null())
        py_clear_exception()
        py_tls_exc_swap_slot(error_slot)
    else:
        py_tls_exc_swap_slot(ptr_add(slots, _TUPLE_ITER_OLD_ERROR * C_POINTER_SIZE))
    result_slot = ptr_add(slots, _TUPLE_ITER_RESULT * C_POINTER_SIZE)
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(result_slot)


@c_abi_export("py_tuple_iter_new")
def py_tuple_iter_new(wrapper):
    return _tuple_iter_transaction(wrapper, 1)


# ---- map, filter, zip, enumerate and reversed --------------------------------
#
# Each is a lazy iterator, an instance of an immortal builtin class (one per
# kind, made once) whose state lives in four declared fields, read and
# written by index:
#   map          the iterators (a tuple), the function, the strict flag
#   filter       the iterator, the function
#   zip          the iterators (a tuple), -, the strict flag
#   enumerate    the iterator, the next count
#   reversed, list_reverseiterator, dict_reversekeyiterator
#                the sequence (None once exhausted), the next index, and for
#                a dict the dict and its size at the start
#   range_iterator, longrange_iterator
#                -, the next value, the step, how many are left
#   coroutine_wrapper
#                the coroutine whose __await__() made it
#
_STATE_SOURCE = 0
_STATE_FN = 1
_STATE_AT = 1
_STATE_STRICT = 2
_STATE_DICT = 2
_STATE_STEP = 2
_STATE_SIZE = 3
_STATE_LEFT = 3
_STATE_FIELDS = 4
_SMALL_INT_MOST = 2305843009213693951

# Slot _RANGE_CLASS holds the class range, which is not an iterator.

_ADAPTER_MAP = 0
_ADAPTER_FILTER = 1
_ADAPTER_ZIP = 2
# As many items as py_unpack_into_roots takes (_UNPACK_ROOTS there).
_UNPACK_WORDS = 8
_ADAPTER_ENUMERATE = 3
_ADAPTER_REVERSED = 4
_ADAPTER_LIST_REVERSE = 5
_ADAPTER_DICT_REVERSE = 6
_ADAPTER_RANGE_ITER = 7
_RANGE_CLASS = 8
_ADAPTER_LONGRANGE_ITER = 9
_ADAPTER_COROUTINE = 10
_ADAPTER_KINDS = 11

define_global_null_ptr_array("pcc_iter_adapter_classes", 16)


def _adapter_name(kind: int):
    if kind == _ADAPTER_MAP:
        return cstr("map")
    if kind == _ADAPTER_FILTER:
        return cstr("filter")
    if kind == _ADAPTER_ZIP:
        return cstr("zip")
    if kind == _ADAPTER_ENUMERATE:
        return cstr("enumerate")
    if kind == _ADAPTER_REVERSED:
        return cstr("reversed")
    if kind == _ADAPTER_LIST_REVERSE:
        return cstr("list_reverseiterator")
    if kind == _ADAPTER_DICT_REVERSE:
        return cstr("dict_reversekeyiterator")
    if kind == _ADAPTER_RANGE_ITER:
        return cstr("range_iterator")
    if kind == _ADAPTER_LONGRANGE_ITER:
        return cstr("longrange_iterator")
    if kind == _ADAPTER_COROUTINE:
        return cstr("coroutine_wrapper")
    return cstr("range")


def _adapter_class(kind: int):
    """The class of one lazy builtin iterator kind, borrowed: immortal and
    made once."""
    classes = global_addr("pcc_iter_adapter_classes")
    address: int = atomic_load_i64(classes, kind * 8, "acquire")
    if address != 0:
        return int_to_ptr(address)
    made = null()
    if kind == _RANGE_CLASS:
        # range's members live in its namespace (py_class).
        made = py_range_class_new()
    else:
        fields = stack_alloc(_STATE_FIELDS * C_POINTER_SIZE)
        store_ptr(fields, 0, cstr("__pcc_source__"))
        store_ptr(fields, C_POINTER_SIZE, cstr("__pcc_at__"))
        store_ptr(fields, 2 * C_POINTER_SIZE, cstr("__pcc_step__"))
        store_ptr(fields, 3 * C_POINTER_SIZE, cstr("__pcc_left__"))
        made = py_class_new_builtin(_adapter_name(kind), null(), 0, fields, _STATE_FIELDS)
        if ptr_is_null(made) == 0 and py_iter_class_add_members(made, 1) != 0:
            return null()
        if kind == _ADAPTER_COROUTINE and ptr_is_null(made) == 0:
            if py_coroutine_wrapper_add_members(made) != 0:
                return null()
        elif (kind >= _ADAPTER_REVERSED and ptr_is_null(made) == 0
                and py_iter_class_add_hint(made) != 0):
            return null()
    if ptr_is_null(made) != 0:
        return null()
    # The first class published is every caller's; a builtin class is
    # immortal, so a losing one needs no release.
    address = atomic_cas_i64(classes, kind * 8, 0, ptr_to_int(made), "acq_rel", "acquire")
    if address == 0:
        address = ptr_to_int(made)
    return int_to_ptr(address)


@c_abi_export("py_iter_adapter_type")
def py_iter_adapter_type(kind: int):
    """The class of lazy iterator kind ``kind``, a NEW reference: kinds 0 to
    4 are the values of the names map, filter, zip, enumerate and reversed,
    5 and 6 the list and dict reverse iterators."""
    if kind < 0 or kind >= _ADAPTER_KINDS:
        return null()
    cls = _adapter_class(kind)
    if ptr_is_null(cls) == 0:
        py_incref(cls)
    return cls


@c_abi_export("py_iter_adapter_class_kind")
def py_iter_adapter_class_kind(cls) -> int:
    """Which lazy iterator class ``cls`` is, or -1. A class never made has
    no instances, so comparing with the classes made so far suffices."""
    if ptr_is_null(cls) != 0 or is_tagged_int(cls) != 0:
        return -1
    if (load_i32(cls, 12) & 1) == 0:  # PY_FLAG_IMMORTAL
        # _adapter_class makes them all as builtin types, which are immortal.
        return -1
    # An entry is written once, before anybody has an instance of its class,
    # and nothing is read through it here.
    classes = global_addr("pcc_iter_adapter_classes")
    address: int = ptr_to_int(cls)
    if load_i64(classes, _ADAPTER_MAP * 8) == address:
        return _ADAPTER_MAP
    if load_i64(classes, _ADAPTER_RANGE_ITER * 8) == address:
        return _ADAPTER_RANGE_ITER
    kind: int = _ADAPTER_MAP + 1
    while kind < _ADAPTER_KINDS:
        if load_i64(classes, kind * 8) == address:
            return kind
        kind = kind + 1
    return -1


def _lazy_kind(o) -> int:
    """Which lazy builtin iterator ``o`` is, _RANGE_CLASS for a range, or -1."""
    if ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return -1
    tag: int = load_i32(o, 8)
    if tag != PY_TYPE_INSTANCE and tag < PY_TYPE_USER_CLASS_START:
        return -1
    if pcc_capi_is_cext_type_tag(tag) != 0:
        return -1
    return py_iter_adapter_class_kind(
        pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    )


@c_abi_export("py_iter_adapter_kind")
def py_iter_adapter_kind(o) -> int:
    """Which lazy builtin iterator ``o`` is, or -1 for any other object
    (a range included: it is iterable, not an iterator)."""
    kind: int = _lazy_kind(o)
    if kind == _RANGE_CLASS:
        return -1
    return kind


def _adapter_step(it):
    """The next item of iterator ``it``: a NEW reference, or NULL either when
    it is exhausted (no error) or when it failed (an error set)."""
    item = py_obj_iter_next(it)
    if ptr_is_null(item) == 0:
        return item
    if py_err_occurred() != 0:
        if py_exc_matches(py_current_exception(), py_exc_builtin_class(8)) != 0:
            py_clear_exception()
    return null()


def _adapter_strict_error(owner, its, exhausted: int) -> None:
    """CPython's strict map()/zip() check once argument ``exhausted``
    (0-based) has run out: ValueError naming the first argument of another
    length, or nothing when every argument ends together."""
    index: int = exhausted
    longer: int = 0
    if exhausted == 0:
        count: int = py_tuple_len(its)
        index = 1
        while longer == 0 and index < count:
            it = py_tuple_get(its, index)
            item = _adapter_step(it)
            py_decref(it)
            if ptr_is_null(item) == 0:
                py_decref(item)
                longer = 1
            elif py_err_occurred() != 0:
                return
            else:
                index = index + 1
        if longer == 0:
            return
    message = stack_alloc(96)
    length: int = _append_text(message, 0, owner)
    length = _append_text(message, length, cstr(" argument "))
    length = _append_decimal(message, length, index + 1)
    if longer != 0:
        length = _append_text(message, length, cstr(" is longer than argument"))
    else:
        length = _append_text(message, length, cstr(" is shorter than argument"))
    if index == 1:
        length = _append_text(message, length, cstr(" "))
    else:
        length = _append_text(message, length, cstr("s 1-"))
    length = _append_decimal(message, length, index)
    store_i8(message, length, 0)
    py_raise_owned(py_exc_new(2, message))


def _adapter_end(o, owner, its, exhausted: int, quiet: i64) -> None:
    """Argument ``exhausted`` of a map or zip ran out: its strict check,
    then the end of the iteration."""
    strict = py_instance_get_field(o, _STATE_STRICT)
    if ptr_is_null(strict) != 0:
        return
    is_strict: int = ptr_eq(strict, global_load_ptr("py_True"))
    py_decref(strict)
    if is_strict != 0:
        _adapter_strict_error(owner, its, exhausted)
        if py_err_occurred() != 0:
            return
    _iter_exhausted(quiet)


def _adapter_items(o, owner, its, quiet: i64):
    """One item from each iterator of ``its``, as a NEW tuple; NULL when
    one ran out (the end, after the strict check) or failed."""
    count: int = py_tuple_len(its)
    if count == 2:
        # The tuple of iterators never changes.
        first = _adapter_step(load_ptr(its, PYTUPLEOBJECT_ITEMS_OFFSET))
        if ptr_is_null(first) != 0:
            if py_err_occurred() == 0:
                _adapter_end(o, owner, its, 0, quiet)
            return null()
        second = _adapter_step(load_ptr(its, PYTUPLEOBJECT_ITEMS_OFFSET + C_POINTER_SIZE))
        if ptr_is_null(second) != 0:
            py_decref(first)
            if py_err_occurred() == 0:
                _adapter_end(o, owner, its, 1, quiet)
            return null()
        return pcc_tuple_of_two(first, second)
    items = py_tuple_new(count)
    if ptr_is_null(items) != 0:
        return null()
    index: int = 0
    while index < count:
        it = py_tuple_get(its, index)
        item = _adapter_step(it)
        py_decref(it)
        if ptr_is_null(item) != 0:
            py_decref(items)
            if py_err_occurred() == 0:
                _adapter_end(o, owner, its, index, quiet)
            return null()
        py_tuple_set_item(items, index, item)
        py_decref(item)
        index = index + 1
    return items


def _call_with(fn, item):
    """``fn(item)``, a NEW reference, or NULL with an error set.

    A function takes the item from a root of this frame, and int, str, float
    and bool convert it; only another callable needs an argument tuple.
    """
    tag: int = -1
    if is_tagged_int(fn) == 0:
        tag = load_i32(fn, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_CLASS:
        handled = stack_alloc(8)
        converted = py_builtin_type_call_one(fn, item, handled)
        if load_i64(handled, 0) != 0:
            return converted
    if tag == PY_TYPE_FUNC:
        roots = stack_alloc(4 * C_POINTER_SIZE)
        store_ptr(roots, 0, fn)
        store_ptr(roots, C_POINTER_SIZE, item)
        store_ptr(roots, 2 * C_POINTER_SIZE, null())
        store_ptr(roots, 3 * C_POINTER_SIZE, ptr_add(roots, C_POINTER_SIZE))
        result_slot = ptr_add(roots, 2 * C_POINTER_SIZE)
        if py_obj_call_vector_borrowed_roots(
                roots, null(), ptr_add(roots, 3 * C_POINTER_SIZE), 1, result_slot, 0) != 0:
            return null()
        return pcc_gc_take_slot(result_slot)
    args = py_tuple_new(1)
    if ptr_is_null(args) != 0:
        return null()
    py_tuple_set_item(args, 0, item)
    result = py_obj_call(fn, args, global_load_ptr("py_None"))
    py_decref(args)
    return result


def _map_next(o, quiet: i64):
    its = py_instance_get_field(o, _STATE_SOURCE)
    if ptr_is_null(its) != 0:
        return null()
    owner = cstr("map()")
    single: int = 1 if py_tuple_len(its) == 1 else 0
    if single != 0:
        it = py_tuple_get(its, 0)
        args = _adapter_step(it)
        py_decref(it)
        if ptr_is_null(args) != 0 and py_err_occurred() == 0:
            _adapter_end(o, owner, its, 0, quiet)
    else:
        args = _adapter_items(o, owner, its, quiet)
    py_decref(its)
    if ptr_is_null(args) != 0:
        return null()
    fn = py_instance_get_field(o, _STATE_FN)
    if ptr_is_null(fn) != 0:
        py_decref(args)
        return null()
    if single != 0:
        result = _call_with(fn, args)
    else:
        result = py_obj_call(fn, args, global_load_ptr("py_None"))
    py_decref(fn)
    py_decref(args)
    return result


def _state_word(o, field: int):
    """Only inspect the bits of a state field, never dereference a heap
    address from this observation. The tagged-immediate fast path follows
    the same word-load rule as the ordinary instance field reader."""
    return int_to_ptr(atomic_load_i64(o, PYINSTANCEOBJECT_FIELDS_OFFSET + field * C_POINTER_SIZE, "relaxed"))


def _state_snapshot(o, field: int):
    """NEW owner of a state object, retained within its field transaction."""
    out = stack_alloc(C_POINTER_SIZE)
    if pcc_class_instance_field_load(o, PYINSTANCEOBJECT_FIELDS_OFFSET + field * C_POINTER_SIZE, out) != 0:
        return null()
    return load_ptr(out, 0)


def _state_set_int(o, field: int, value: int) -> None:
    # A stale observed immediate may have been replaced before this store.
    # The field transaction releases the actual displaced owner and shares
    # the stripe with GC, including for a newly tracked iterator.
    pcc_gc_store_field_ptr(o, ptr_add(o, PYINSTANCEOBJECT_FIELDS_OFFSET + field * C_POINTER_SIZE), tag_int(value))


def _zip_next(o, quiet: i64):
    its = _state_snapshot(o, _STATE_SOURCE)
    if ptr_is_null(its) != 0:
        return null()
    if py_tuple_len(its) == 0:
        py_decref(its)
        _iter_exhausted(quiet)
        return null()
    result = _adapter_items(o, cstr("zip()"), its, quiet)
    py_decref(its)
    return result


def _zip_unpack(o, roots, count: int, owned: int) -> int:
    """py_obj_private_for_unpack for a zip: _zip_next with the items going
    from the iterators to the roots."""
    if count > _UNPACK_WORDS or load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        return 1
    # The owned snapshot keeps its tuple and the tuple's elements alive
    # through the iterator calls, even if the receiver's field is rebound.
    its = _state_snapshot(o, _STATE_SOURCE)
    if ptr_is_null(its) != 0 or is_tagged_int(its) != 0:
        py_decref(its)
        return 1
    if py_tuple_len(its) != count:
        py_decref(its)
        return 1
    taken = stack_alloc(_UNPACK_WORDS * C_POINTER_SIZE)
    index: int = 0
    while index < count:
        item = _adapter_step(pcc_gc_load_ptr(its, ptr_add(its, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)))
        if ptr_is_null(item) != 0:
            ended: int = index
            while index > 0:
                index = index - 1
                py_decref(load_ptr(taken, index * C_POINTER_SIZE))
            if py_err_occurred() == 0:
                _adapter_end(o, cstr("zip()"), its, ended, 1)
            py_decref(its)
            return 0
        store_ptr(taken, index * C_POINTER_SIZE, item)
        index = index + 1
    py_unpack_store_roots(taken, roots, count, owned)
    py_decref(its)
    return 2


def _filter_next(o, quiet: i64):
    it = py_instance_get_field(o, _STATE_SOURCE)
    if ptr_is_null(it) != 0:
        return null()
    fn = py_instance_get_field(o, _STATE_FN)
    if ptr_is_null(fn) != 0:
        py_decref(it)
        return null()
    none = global_load_ptr("py_None")
    result = null()
    searching: int = 1
    while searching != 0:
        item = _adapter_step(it)
        if ptr_is_null(item) != 0:
            if py_err_occurred() == 0:
                _iter_exhausted(quiet)
            searching = 0
        else:
            truth: int = 0
            if ptr_eq(fn, none) != 0:
                truth = py_obj_truthy(item)
            else:
                verdict = _call_with(fn, item)
                if ptr_is_null(verdict) == 0:
                    truth = py_obj_truthy(verdict)
                    py_decref(verdict)
            if py_err_occurred() != 0:
                py_decref(item)
                searching = 0
            elif truth != 0:
                result = item
                searching = 0
            else:
                py_decref(item)
    py_decref(fn)
    py_decref(it)
    return result


def _enumerate_next(o, quiet: i64):
    it = _state_snapshot(o, _STATE_SOURCE)
    if ptr_is_null(it) != 0:
        return null()
    item = _adapter_step(it)
    py_decref(it)
    if ptr_is_null(item) != 0:
        if py_err_occurred() == 0:
            _iter_exhausted(quiet)
        return null()
    number = _state_word(o, _STATE_AT)
    if is_tagged_int(number) != 0 and untag_int(number) < _SMALL_INT_MOST:
        _state_set_int(o, _STATE_AT, untag_int(number) + 1)
        return pcc_tuple_of_two(number, item)
    at = py_instance_get_field(o, _STATE_AT)
    if ptr_is_null(at) != 0:
        py_decref(item)
        return null()
    pair = py_tuple_new(2)
    if ptr_is_null(pair) == 0:
        py_tuple_set_item(pair, 0, at)
        py_tuple_set_item(pair, 1, item)
    py_decref(item)
    following = null()
    if ptr_is_null(pair) == 0:
        following = py_obj_add(at, tag_int(1))
    py_decref(at)
    if ptr_is_null(following) != 0:
        if ptr_is_null(pair) == 0:
            py_decref(pair)
        return null()
    status: int = py_instance_assign_field(o, _STATE_AT, following)
    py_decref(following)
    if status != 0:
        py_decref(pair)
        return null()
    return pair


def _reverse_index(index: int):
    """A full sequence index, with allocation failure distinct from exhaustion."""
    number = py_int_from_i64(index)
    if ptr_is_null(number) != 0 and py_err_occurred() == 0:
        py_raise_owned(py_exc_new(19, null()))  # MemoryError
    return number


def _reversed_next(o, kind: int, quiet: i64):
    seq = py_instance_get_field(o, _STATE_SOURCE)
    if ptr_is_null(seq) != 0:
        return null()
    none = global_load_ptr("py_None")
    if ptr_eq(seq, none) != 0:
        py_decref(seq)
        _iter_exhausted(quiet)
        return null()
    if kind == _ADAPTER_DICT_REVERSE and _dict_reverse_changed(o) != 0:
        py_decref(seq)
        return null()
    if kind == _ADAPTER_LIST_REVERSE:
        word = _state_word(o, _STATE_AT)
        if is_tagged_int(word) != 0:
            place: int = untag_int(word)
            if place >= 0:
                found = pcc_list_item_alone(seq, place)
                if ptr_is_null(found) != 0:
                    found = py_list_get(seq, place)
                if ptr_is_null(found) == 0:
                    _state_set_int(o, _STATE_AT, place - 1)
                    py_decref(seq)
                    return found
    at = py_instance_get_field(o, _STATE_AT)
    if ptr_is_null(at) != 0:
        py_decref(seq)
        return null()
    index: int = py_obj_index_i64(at)
    py_decref(at)
    item = null()
    if kind == _ADAPTER_LIST_REVERSE or kind == _ADAPTER_DICT_REVERSE:
        # The list's length is read on every step: a list that shrinks ends
        # the iteration, as CPython's listreviter does.
        if index >= 0 and index < py_list_len(seq):
            item = py_list_get(seq, index)
    elif index >= 0:
        position = _reverse_index(index)
        if ptr_is_null(position) == 0:
            item = py_obj_getitem(seq, position)
            py_decref(position)
            if ptr_is_null(item) != 0 and py_err_occurred() != 0:
                current = py_current_exception()
                if (py_exc_matches(current, py_exc_builtin_class(5)) != 0  # IndexError
                        or py_exc_matches(current, py_exc_builtin_class(8)) != 0):
                    py_clear_exception()
    py_decref(seq)
    if ptr_is_null(item) == 0:
        following = _reverse_index(index - 1)
        if ptr_is_null(following) != 0:
            py_decref(item)
            return null()
        status: int = py_instance_assign_field(o, _STATE_AT, following)
        py_decref(following)
        if status != 0:
            py_decref(item)
            return null()
        return item
    if py_err_occurred() != 0:
        return null()
    # An exhausted reverse iterator lets go of its sequence.
    py_instance_assign_field(o, _STATE_SOURCE, none)
    if kind == _ADAPTER_DICT_REVERSE:
        py_instance_assign_field(o, _STATE_DICT, none)
    _iter_exhausted(quiet)
    return null()


def _dict_reverse_changed(o) -> int:
    """1 with CPython's RuntimeError set once reversed(d)'s dict changed
    size; every later step fails too."""
    d = py_instance_get_field(o, _STATE_DICT)
    if ptr_is_null(d) != 0:
        return 1
    size = py_instance_get_field(o, _STATE_SIZE)
    if ptr_is_null(size) != 0:
        py_decref(d)
        return 1
    expected: int = py_obj_index_i64(size)
    py_decref(size)
    actual: int = py_dict_len(d)
    py_decref(d)
    if expected >= 0 and actual == expected:
        return 0
    if expected >= 0:
        sticky = py_int_from_i64(-1)
        if ptr_is_null(sticky) == 0:
            py_instance_assign_field(o, _STATE_SIZE, sticky)
            py_decref(sticky)
    _raise_changed_size(PY_FLAG_ITER_DICT)
    return 1


def _adapter_next(o, kind: int, quiet: i64):
    """next(o) for a lazy builtin iterator: a NEW item, or NULL at the end
    (StopIteration unless ``quiet``) or with an error."""
    if kind == _ADAPTER_MAP:
        return _map_next(o, quiet)
    if kind == _ADAPTER_FILTER:
        return _filter_next(o, quiet)
    if kind == _ADAPTER_ZIP:
        return _zip_next(o, quiet)
    if kind == _ADAPTER_ENUMERATE:
        return _enumerate_next(o, quiet)
    if kind == _ADAPTER_RANGE_ITER or kind == _ADAPTER_LONGRANGE_ITER:
        return _range_next(o, quiet)
    if kind == _ADAPTER_COROUTINE:
        # Its StopIteration carries what the coroutine returned.
        coroutine = py_instance_get_field(o, _STATE_SOURCE)
        if ptr_is_null(coroutine) != 0:
            return null()
        item = py_coroutine_send(coroutine, global_load_ptr("py_None"), null())
        py_decref(coroutine)
        return item
    return _reversed_next(o, kind, quiet)


def _adapter_new(kind: int):
    cls = _adapter_class(kind)
    if ptr_is_null(cls) != 0:
        return null()
    return py_instance_new(cls)


def _state_give(o, field: int, value) -> None:
    """Move the caller's reference to a tracked iterator's state field.

    The new object may already be observed by the collector. Publish the
    retained field owner under the ordinary field transaction, then release
    the caller's owner after unlocking; the new field owns exactly one.
    """
    pcc_gc_store_field_ptr(o, ptr_add(o, PYINSTANCEOBJECT_FIELDS_OFFSET + field * C_POINTER_SIZE), value)
    py_decref(value)


@c_abi_export("py_iter_coroutine_wrapper")
def py_iter_coroutine_wrapper(coroutine):
    """What ``coroutine.__await__()`` returns: a NEW reference, or NULL."""
    wrapper = _adapter_new(_ADAPTER_COROUTINE)
    if ptr_is_null(wrapper) != 0 or _adapter_store(wrapper, _STATE_SOURCE, coroutine) != 0:
        return null()
    return wrapper


def _adapter_store(o, field: int, value) -> int:
    """Store one state field; on failure release ``o`` and return -1."""
    if py_instance_assign_field(o, field, value) != 0:
        py_runtime_error_if_unset(cstr("lazy iterator"), cstr("state store failed"))
        py_decref(o)
        return -1
    return 0


def _adapter_iterators(args, first: int):
    """iter(a) for each argument from ``first`` on: a NEW tuple, or NULL
    with the error iter() raised."""
    count: int = py_tuple_len(args) - first
    its = py_tuple_new(count)
    if ptr_is_null(its) != 0:
        return null()
    index: int = 0
    while index < count:
        source = py_tuple_get(args, first + index)
        it = py_obj_iter(source)
        py_decref(source)
        if ptr_is_null(it) != 0:
            py_decref(its)
            return null()
        py_tuple_set_item(its, index, it)
        py_decref(it)
        index = index + 1
    return its


def _keyword_count(kwargs) -> int:
    if ptr_is_null(kwargs) != 0 or ptr_eq(kwargs, global_load_ptr("py_None")) != 0:
        return 0
    return py_dict_len(kwargs)


def _text_is(text_obj, text) -> int:
    """Whether the str ``text_obj`` spells the cstr ``text``."""
    if ptr_is_null(text_obj) != 0 or _type_of(text_obj) != PY_TYPE_STR:
        return 0
    data = py_str_utf8(text_obj)
    count: int = py_str_byte_len(text_obj)
    index: int = 0
    while index < count:
        if load_i8(data, index) != load_i8(text, index):
            return 0
        index = index + 1
    return 1 if load_i8(text, count) == 0 else 0


def _raise_keyword_text(head, key, tail) -> None:
    """TypeError head + key + tail, the key's text cut at 100 bytes."""
    message = stack_alloc(200)
    length: int = _append_text(message, 0, head)
    data = py_str_utf8(key)
    count: int = py_str_byte_len(key)
    if count > 100:
        count = 100
    index: int = 0
    while index < count:
        store_i8(message, length, load_i8(data, index))
        length = length + 1
        index = index + 1
    length = _append_text(message, length, tail)
    store_i8(message, length, 0)
    py_raise_owned(py_exc_new(3, message))


def _strict_keyword(kwargs, owner) -> int:
    """The keyword-only strict flag of map() and zip(): 1 or 0, or -1 with
    the TypeError CPython's argument parser raises for any other keyword."""
    count: int = _keyword_count(kwargs)
    if count == 0:
        return 0
    if count > 1:
        message = stack_alloc(96)
        length: int = _append_text(message, 0, owner)
        length = _append_text(message, length, cstr(" takes at most 1 keyword argument ("))
        length = _append_decimal(message, length, count)
        length = _append_text(message, length, cstr(" given)"))
        store_i8(message, length, 0)
        py_raise_owned(py_exc_new(3, message))
        return -1
    keys = py_dict_keys(kwargs)
    if ptr_is_null(keys) != 0:
        return -1
    key = py_list_get(keys, 0)
    py_decref(keys)
    if ptr_is_null(key) != 0:
        return -1
    if _text_is(key, cstr("strict")) == 0:
        head = stack_alloc(48)
        length2: int = _append_text(head, 0, owner)
        length2 = _append_text(head, length2, cstr(" got an unexpected keyword argument '"))
        store_i8(head, length2, 0)
        _raise_keyword_text(head, key, cstr("'"))
        py_decref(key)
        return -1
    value = py_dict_get(kwargs, key)
    py_decref(key)
    if ptr_is_null(value) != 0:
        return -1
    truth: int = py_obj_truthy(value)
    py_decref(value)
    if py_err_occurred() != 0:
        return -1
    return 1 if truth != 0 else 0


def _map_or_zip_call(kind: int, args, kwargs):
    owner = cstr("map()")
    first: int = 1
    if kind == _ADAPTER_ZIP:
        owner = cstr("zip()")
        first = 0
    strict: int = _strict_keyword(kwargs, owner)
    if strict < 0:
        return null()
    if kind == _ADAPTER_MAP and py_tuple_len(args) < 2:
        py_raise_owned(py_exc_new(3, cstr("map() must have at least two arguments.")))
        return null()
    its = _adapter_iterators(args, first)
    fn = null()
    if kind == _ADAPTER_MAP:
        fn = py_tuple_get(args, 0)
    return _map_or_zip_new(kind, fn, its, strict)


def _map_or_zip_new(kind: int, fn, its, strict: int):
    """The iterator over the tuple ``its`` of iterators; takes the references
    to ``fn`` (NULL for zip) and ``its``. NULL with the error for its NULL."""
    made = null()
    if ptr_is_null(its) == 0:
        made = _adapter_new(kind)
    if ptr_is_null(made) != 0:
        if ptr_is_null(fn) == 0:
            py_decref(fn)
        if ptr_is_null(its) == 0:
            py_decref(its)
        return null()
    flag = global_load_ptr("py_False")
    if strict != 0:
        flag = global_load_ptr("py_True")
    py_incref(flag)
    _state_give(made, _STATE_SOURCE, its)
    _state_give(made, _STATE_STRICT, flag)
    if kind == _ADAPTER_MAP:
        _state_give(made, _STATE_FN, fn)
    return made


@c_abi_export("py_zip_of_two")
def py_zip_of_two(a, b):
    """zip(a, b)."""
    first = py_obj_iter(a)
    if ptr_is_null(first) != 0:
        return null()
    second = py_obj_iter(b)
    if ptr_is_null(second) != 0:
        py_decref(first)
        return null()
    return _map_or_zip_new(_ADAPTER_ZIP, null(), pcc_tuple_of_two(first, second), 0)


@c_abi_export("py_map_of")
def py_map_of(fn, iterable):
    """map(fn, iterable)."""
    it = py_obj_iter(iterable)
    if ptr_is_null(it) != 0:
        return null()
    its = py_tuple_new(1)
    if ptr_is_null(its) != 0:
        py_decref(it)
        return null()
    py_tuple_set_item(its, 0, it)
    py_decref(it)
    py_incref(fn)
    return _map_or_zip_new(_ADAPTER_MAP, fn, its, 0)


def _filter_call(args, kwargs):
    if _keyword_count(kwargs) != 0:
        py_raise_owned(py_exc_new(3, cstr("filter() takes no keyword arguments")))
        return null()
    count: int = py_tuple_len(args)
    if count != 2:
        message = stack_alloc(64)
        length: int = _append_text(message, 0, cstr("filter expected 2 arguments, got "))
        length = _append_decimal(message, length, count)
        store_i8(message, length, 0)
        py_raise_owned(py_exc_new(3, message))
        return null()
    fn = py_tuple_get(args, 0)
    source = py_tuple_get(args, 1)
    made = py_filter_of(fn, source)
    py_decref(source)
    py_decref(fn)
    return made


@c_abi_export("py_filter_of")
def py_filter_of(fn, iterable):
    """filter(fn, iterable)."""
    it = py_obj_iter(iterable)
    if ptr_is_null(it) != 0:
        return null()
    made = _adapter_new(_ADAPTER_FILTER)
    if ptr_is_null(made) != 0:
        py_decref(it)
        return null()
    py_incref(fn)
    _state_give(made, _STATE_SOURCE, it)
    _state_give(made, _STATE_FN, fn)
    return made


def _enumerate_keyword_check(keys, index: int, name) -> int:
    key = py_list_get(keys, index)
    if ptr_is_null(key) != 0:
        return -1
    if _text_is(key, name) != 0:
        py_decref(key)
        return 0
    _raise_keyword_text(cstr("'"), key, cstr("' is an invalid keyword argument for enumerate()"))
    py_decref(key)
    return -1


def _enumerate_call(args, kwargs):
    """CPython's enum_vectorcall: enumerate(iterable, start=0), its
    keyword checks in the same order and with the same messages."""
    positional: int = py_tuple_len(args)
    keywords: int = _keyword_count(kwargs)
    total: int = positional + keywords
    iterable = null()
    start = null()
    keys = null()
    if keywords != 0:
        keys = py_dict_keys(kwargs)
        if ptr_is_null(keys) != 0:
            return null()
    failed: int = 0
    if total == 2:
        if keywords == 0:
            iterable = py_tuple_get(args, 0)
            start = py_tuple_get(args, 1)
        elif keywords == 1:
            if _enumerate_keyword_check(keys, 0, cstr("start")) != 0:
                failed = 1
            else:
                iterable = py_tuple_get(args, 0)
                key = py_list_get(keys, 0)
                start = py_dict_get(kwargs, key)
                py_decref(key)
        else:
            first_key = py_list_get(keys, 0)
            start_first: int = _text_is(first_key, cstr("start"))
            if start_first != 0:
                if _enumerate_keyword_check(keys, 1, cstr("iterable")) != 0:
                    failed = 1
                else:
                    start = py_dict_get(kwargs, first_key)
                    second_key = py_list_get(keys, 1)
                    iterable = py_dict_get(kwargs, second_key)
                    py_decref(second_key)
            elif (_enumerate_keyword_check(keys, 0, cstr("iterable")) != 0
                    or _enumerate_keyword_check(keys, 1, cstr("start")) != 0):
                failed = 1
            else:
                iterable = py_dict_get(kwargs, first_key)
                second_key2 = py_list_get(keys, 1)
                start = py_dict_get(kwargs, second_key2)
                py_decref(second_key2)
            py_decref(first_key)
    elif total == 1:
        if keywords == 1:
            if _enumerate_keyword_check(keys, 0, cstr("iterable")) != 0:
                failed = 1
            else:
                key1 = py_list_get(keys, 0)
                iterable = py_dict_get(kwargs, key1)
                py_decref(key1)
        else:
            iterable = py_tuple_get(args, 0)
    elif positional == 0:
        py_raise_owned(py_exc_new(3, cstr("enumerate() missing required argument 'iterable'")))
        failed = 1
    else:
        message = stack_alloc(80)
        length: int = _append_text(message, 0, cstr("enumerate() takes at most 2 arguments ("))
        length = _append_decimal(message, length, total)
        length = _append_text(message, length, cstr(" given)"))
        store_i8(message, length, 0)
        py_raise_owned(py_exc_new(3, message))
        failed = 1
    if ptr_is_null(keys) == 0:
        py_decref(keys)
    if failed != 0 or ptr_is_null(iterable) != 0:
        if ptr_is_null(iterable) == 0:
            py_decref(iterable)
        if ptr_is_null(start) == 0:
            py_decref(start)
        return null()
    count = null()
    if ptr_is_null(start) != 0:
        count = tag_int(0)
    else:
        start_tag: int = _type_of(start)
        if is_tagged_int(start) != 0 or start_tag == PY_TYPE_INT:
            count = start
            py_incref(count)
        else:
            # start is any object with __index__; the count is its int.
            number: int = py_obj_index_i64(start)
            if py_err_occurred() == 0:
                count = py_int_from_i64(number)
        py_decref(start)
    if ptr_is_null(count) != 0:
        py_decref(iterable)
        return null()
    made = _enumerate_new(iterable, count)
    py_decref(iterable)
    return made


def _enumerate_new(iterable, count):
    """enumerate(iterable, count); takes the reference to the int ``count``."""
    it = py_obj_iter(iterable)
    made = null()
    if ptr_is_null(it) == 0:
        made = _adapter_new(_ADAPTER_ENUMERATE)
        if ptr_is_null(made) != 0:
            py_decref(it)
    if ptr_is_null(made) != 0:
        py_decref(count)
        return null()
    _state_give(made, _STATE_SOURCE, it)
    _state_give(made, _STATE_AT, count)
    return made


@c_abi_export("py_enumerate_of")
def py_enumerate_of(iterable):
    """enumerate(iterable)."""
    return _enumerate_new(iterable, tag_int(0))


@c_abi_export("py_obj_reversed")
def _reversed_of(seq):
    """reversed(seq): its __reversed__ result, or a reverse iterator over a
    list, a dict's keys or any sequence; NEW, or NULL with an error."""
    kind: int = _ADAPTER_REVERSED
    source = seq
    py_incref(source)
    tag: int = _type_of(seq)
    if tag == PY_TYPE_LIST:
        kind = _ADAPTER_LIST_REVERSE
    elif tag == PY_TYPE_DICT:
        kind = _ADAPTER_DICT_REVERSE
        py_decref(source)
        source = py_dict_keys(seq)
        if ptr_is_null(source) != 0:
            return null()
    elif (tag != PY_TYPE_TUPLE and tag != PY_TYPE_STR and tag != PY_TYPE_BYTES
            and tag != PY_TYPE_BYTEARRAY and tag != PY_TYPE_MEMORYVIEW):
        user: int = 0
        # A class answers through its metaclass (enum classes).
        if ((tag == PY_TYPE_INSTANCE or tag == PY_TYPE_CLASS or tag >= PY_TYPE_USER_CLASS_START)
                and pcc_capi_is_cext_type_tag(tag) == 0):
            user = 1
        # CPython: a __reversed__ member answers (None: not reversible);
        # without one, any type with __getitem__ is a sequence.
        state: int = 0
        if pcc_capi_is_cext_type_tag(tag) != 0:
            # A C type: its own __reversed__, else its sq_item.
            method = pcc_capi_special_bound(seq, cstr("__reversed__"))
            if ptr_is_null(method) == 0 and ptr_eq(method, global_load_ptr("py_None")) == 0:
                py_decref(source)
                call_args = py_tuple_new(0)
                answer = null()
                if ptr_is_null(call_args) == 0:
                    answer = py_obj_call(method, call_args, null())
                    py_decref(call_args)
                py_decref(method)
                return answer
            if ptr_is_null(method) == 0:
                py_decref(method)
                state = 2
            elif py_err_occurred() != 0:
                py_decref(source)
                return null()
            elif PySequence_Check(seq) == 0:
                state = 2
        elif user != 0:
            state = py_obj_special_state(seq, cstr("__reversed__"))
        if state == 1:
            py_decref(source)
            handled = stack_alloc(8)
            store_i64(handled, 0, 0)
            return py_user_special_dispatch(
                seq, cstr("__reversed__"), null(), null(), 0, 0, null(), handled,
            )
        if (state == 0 and pcc_capi_is_cext_type_tag(tag) == 0
                and (user == 0 or py_obj_special_present(seq, cstr("__getitem__")) == 0)):
            state = 2
        if state == 2:
            # __reversed__ = None, or neither __reversed__ nor a sequence.
            py_decref(source)
            _raise_typed_object_error(seq, cstr("' object is not reversible"))
            return null()
    count: int = 0
    if kind == _ADAPTER_REVERSED:
        count = py_builtin_len(source)
    else:
        count = py_list_len(source)
    if py_err_occurred() != 0:
        py_decref(source)
        return null()
    made = _adapter_new(kind)
    if ptr_is_null(made) != 0:
        py_decref(source)
        return null()
    _state_give(made, _STATE_SOURCE, source)
    # A sequence length may fit Py_ssize_t while its last index needs a
    # heap integer. Use the same representation as _reversed_next.
    at = _reverse_index(count - 1)
    if ptr_is_null(at) != 0:
        py_decref(made)
        return null()
    _state_give(made, _STATE_AT, at)
    if kind == _ADAPTER_DICT_REVERSE:
        # The dict and its size at the start: each step checks it.
        if _adapter_store(made, _STATE_DICT, seq) != 0:
            return null()
        size = py_int_from_i64(py_dict_len(seq))
        if ptr_is_null(size) != 0:
            py_decref(made)
            return null()
        size_status: int = _adapter_store(made, _STATE_SIZE, size)
        py_decref(size)
        if size_status != 0:
            return null()
    return made


def _reversed_call(args, kwargs):
    if _keyword_count(kwargs) != 0:
        py_raise_owned(py_exc_new(3, cstr("reversed() takes no keyword arguments")))
        return null()
    count: int = py_tuple_len(args)
    if count != 1:
        message = stack_alloc(64)
        length: int = _append_text(message, 0, cstr("reversed expected 1 argument, got "))
        length = _append_decimal(message, length, count)
        store_i8(message, length, 0)
        py_raise_owned(py_exc_new(3, message))
        return null()
    seq = py_tuple_get(args, 0)
    result = _reversed_of(seq)
    py_decref(seq)
    return result


@c_abi_export("py_iter_adapter_call")
def py_iter_adapter_call(kind: int, args, kwargs):
    """Calling the class of lazy iterator kind ``kind`` (map(f, xs) and the
    rest) with a positional tuple and a keyword dict or None: the new
    iterator, or NULL with CPython's error."""
    if ptr_is_null(args) != 0:
        return _require_result(null(), cstr("py_iter_adapter_call"), cstr("no argument tuple"))
    if kind == _ADAPTER_MAP or kind == _ADAPTER_ZIP:
        return _map_or_zip_call(kind, args, kwargs)
    if kind == _ADAPTER_FILTER:
        return _filter_call(args, kwargs)
    if kind == _ADAPTER_ENUMERATE:
        return _enumerate_call(args, kwargs)
    if kind == _ADAPTER_REVERSED:
        return _reversed_call(args, kwargs)
    if kind == _RANGE_CLASS:
        return _range_call(args, kwargs)
    message = stack_alloc(64)
    length: int = _append_text(message, 0, cstr("cannot create '"))
    length = _append_text(message, length, _adapter_name(kind))
    length = _append_text(message, length, cstr("' instances"))
    store_i8(message, length, 0)
    py_raise_owned(py_exc_new(3, message))
    return null()


# ---- range and range_iterator ------------------------------------------------
#
# range is a builtin class whose instances hold start, stop and step as
# read-only attributes, the Python ints range() was given (through
# __index__), and their length in __pcc_len__, as CPython's rangeobject
# keeps them. Its special methods and count/index live in the class
# namespace (py_range_class_new in py_class), so every generic dispatcher
# (len, in, [], repr, ==, hash, bool, iter, reversed) reaches them as it
# reaches a user class's. All arithmetic is on Python ints, so bounds of
# any size work; small ints take an i64 fast path.
# range_iterator is lazy iterator kind _ADAPTER_RANGE_ITER: __pcc_at__ the
# next value, __pcc_step__ and __pcc_left__ the items still to come.
# longrange_iterator is the same, for the ranges that CPython counts with
# Python ints because a C long does not hold them.


def _int_add(a, b):
    """a + b for two ints: a NEW int, or NULL."""
    if is_tagged_int(a) != 0 and is_tagged_int(b) != 0:
        return py_int_from_i64(untag_int(a) + untag_int(b))
    return py_obj_add(a, b)


def _int_sub(a, b):
    """a - b for two ints: a NEW int, or NULL."""
    if is_tagged_int(a) != 0 and is_tagged_int(b) != 0:
        return py_int_from_i64(untag_int(a) - untag_int(b))
    return py_obj_sub(a, b)


def _int_mul(a, b):
    """a * b for two ints: a NEW int, or NULL."""
    if is_tagged_int(a) != 0 and is_tagged_int(b) != 0:
        x: int = untag_int(a)
        y: int = untag_int(b)
        if x > -2147483648 and x < 2147483648 and y > -2147483648 and y < 2147483648:
            return py_int_from_i64(x * y)
    return py_obj_mul(a, b)


def _int_sign(a) -> int:
    """-1, 0 or 1: the sign of the int ``a``."""
    return py_int_cmp(a, tag_int(0))


def _range_length(start, stop, step):
    """CPython's compute_range_length for the ints start, stop and step
    (not 0): a NEW int, or NULL."""
    if is_tagged_int(start) != 0 and is_tagged_int(stop) != 0 and is_tagged_int(step) != 0:
        # Tagged ints hold 62 bits, so no difference here overflows.
        first: int = untag_int(start)
        last: int = untag_int(stop)
        stride: int = untag_int(step)
        if stride > 0 and first < last:
            return py_int_from_i64((last - first - 1) // stride + 1)
        if stride < 0 and first > last:
            return py_int_from_i64((first - last - 1) // (0 - stride) + 1)
        return tag_int(0)
    negative: int = 1 if _int_sign(step) < 0 else 0
    lo = start
    hi = stop
    if negative != 0:
        lo = stop
        hi = start
    if py_int_cmp(lo, hi) >= 0:
        return tag_int(0)
    width = step
    if negative != 0:
        width = py_obj_neg(step)
        if ptr_is_null(width) != 0:
            return null()
    else:
        py_incref(width)
    result = null()
    span = _int_sub(hi, lo)
    if ptr_is_null(span) == 0:
        before = _int_sub(span, tag_int(1))
        if ptr_is_null(before) == 0:
            quotient = py_obj_floordiv(before, width)
            if ptr_is_null(quotient) == 0:
                result = _int_add(quotient, tag_int(1))
                py_decref(quotient)
            py_decref(before)
        py_decref(span)
    py_decref(width)
    return result


@c_abi_export("py_range_is")
def py_range_is(o) -> int:
    """1 when ``o`` is a range."""
    if ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return 0
    tag: int = load_i32(o, 8)
    if tag != PY_TYPE_INSTANCE and tag < PY_TYPE_USER_CLASS_START:
        return 0
    if pcc_capi_is_cext_type_tag(tag) != 0:
        return 0
    cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    return 1 if py_iter_adapter_class_kind(cls) == _RANGE_CLASS else 0


def _range_make(start, stop, step):
    """A NEW range of the ints ``start``, ``stop`` and ``step`` (borrowed;
    step is not 0), or NULL."""
    length = _range_length(start, stop, step)
    if ptr_is_null(length) != 0:
        return null()
    made = _adapter_new(_RANGE_CLASS)
    if (ptr_is_null(made) == 0 and is_tagged_int(start) != 0 and is_tagged_int(stop) != 0
            and is_tagged_int(step) != 0 and is_tagged_int(length) != 0):
        # Small ints own no count; the tracked fields still use the scan's stripe.
        _state_set_int(made, _RANGE_FIELD_START, untag_int(start))
        _state_set_int(made, _RANGE_FIELD_STOP, untag_int(stop))
        _state_set_int(made, _RANGE_FIELD_STEP, untag_int(step))
        _state_set_int(made, _RANGE_FIELD_LEN, untag_int(length))
        return made
    if ptr_is_null(made) == 0 and _adapter_store(made, _RANGE_FIELD_START, start) != 0:
        made = null()
    if ptr_is_null(made) == 0 and _adapter_store(made, _RANGE_FIELD_STOP, stop) != 0:
        made = null()
    if ptr_is_null(made) == 0 and _adapter_store(made, _RANGE_FIELD_STEP, step) != 0:
        made = null()
    if ptr_is_null(made) == 0 and _adapter_store(made, _RANGE_FIELD_LEN, length) != 0:
        made = null()
    py_decref(length)
    return made


@c_abi_export("py_range_to")
def py_range_to(stop):
    """range(stop)."""
    return py_range_stepping(tag_int(0), stop, tag_int(1))


@c_abi_export("py_range_between")
def py_range_between(start, stop):
    """range(start, stop)."""
    return py_range_stepping(start, stop, tag_int(1))


@c_abi_export("py_range_stepping")
def py_range_stepping(start, stop, step):
    """range(start, stop, step) of any objects (borrowed), as range_new: each
    goes through __index__ in turn. A NEW range, or NULL with an error."""
    result = null()
    first = py_obj_index(start)
    if ptr_is_null(first) != 0:
        return null()
    second = py_obj_index(stop)
    if ptr_is_null(second) == 0:
        third = py_obj_index(step)
        if ptr_is_null(third) == 0:
            if _int_sign(third) == 0:
                py_raise_owned(py_exc_new(2, cstr("range() arg 3 must not be zero")))
            else:
                result = _range_make(first, second, third)
            py_decref(third)
        py_decref(second)
    py_decref(first)
    return result


def _tuple_word(items, index: int):
    """The item of a tuple, borrowed."""
    return pcc_gc_load_ptr(items, ptr_add(items, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE))


def _range_call(args, kwargs):
    """range(*args, **kwargs) through the class: CPython's range_new."""
    if _keyword_count(kwargs) != 0:
        py_raise_owned(py_exc_new(3, cstr("range() takes no keyword arguments")))
        return null()
    count: int = py_tuple_len(args)
    if count < 1 or count > 3:
        message = stack_alloc(64)
        length: int = 0
        if count < 1:
            length = _append_text(message, 0, cstr("range expected at least 1 argument, got "))
        else:
            length = _append_text(message, 0, cstr("range expected at most 3 arguments, got "))
        length = _append_decimal(message, length, count)
        store_i8(message, length, 0)
        py_raise_owned(py_exc_new(3, message))
        return null()
    # The arguments never change, and the caller keeps them.
    first = _tuple_word(args, 0)
    if count == 1:
        return py_range_to(first)
    if count == 2:
        return py_range_between(first, _tuple_word(args, 1))
    return py_range_stepping(first, _tuple_word(args, 1), _tuple_word(args, 2))


@c_abi_export("py_range_bound_i64")
def py_range_bound_i64(value) -> int:
    """A range() bound a native loop counts with: __index__ as range_new
    applies it, then the 64-bit value, or OverflowError when the int does
    not fit the loop's 64-bit counter. The caller checks
    py_err_occurred."""
    index = py_obj_index(value)
    if ptr_is_null(index) != 0:
        return 0
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    result: int = py_int_to_i64(index, overflow)
    py_decref(index)
    if load_i32(overflow, 0) != 0:
        py_raise_owned(py_exc_new(15, cstr("Python int too large to convert to C int64")))
        return 0
    return result


@c_abi_export("py_range_check_step")
def py_range_check_step(step: int) -> int:
    """``step`` for a native range loop, or 0 with range()'s ValueError
    when it is 0. The caller checks py_err_occurred."""
    if step == 0:
        py_raise_owned(py_exc_new(2, cstr("range() arg 3 must not be zero")))
    return step


# A range's ints, loaded together: NEW references at these slots.
_RANGE_FIELD_START = 0
_RANGE_FIELD_STOP = 1
_RANGE_FIELD_STEP = 2
_RANGE_FIELD_LEN = 3
_RANGE_FIELDS = 4


def _range_fields(r, fields) -> int:
    """Load r's start, stop, step and length into ``fields``: 0, or -1
    with an error and nothing held."""
    start = py_instance_get_field(r, _RANGE_FIELD_START)
    store_ptr(fields, _RANGE_FIELD_START * C_POINTER_SIZE, start)
    stop = py_instance_get_field(r, _RANGE_FIELD_STOP)
    store_ptr(fields, _RANGE_FIELD_STOP * C_POINTER_SIZE, stop)
    step = py_instance_get_field(r, _RANGE_FIELD_STEP)
    store_ptr(fields, _RANGE_FIELD_STEP * C_POINTER_SIZE, step)
    length = py_instance_get_field(r, _RANGE_FIELD_LEN)
    store_ptr(fields, _RANGE_FIELD_LEN * C_POINTER_SIZE, length)
    if (ptr_is_null(start) == 0 and ptr_is_null(stop) == 0
            and ptr_is_null(step) == 0 and ptr_is_null(length) == 0):
        return 0
    _range_fields_release(fields)
    return -1


def _range_fields_release(fields) -> None:
    index: int = 0
    while index < _RANGE_FIELDS:
        held = load_ptr(fields, index * C_POINTER_SIZE)
        if ptr_is_null(held) == 0:
            py_decref(held)
        index = index + 1


def _range_field(fields, index: int):
    return load_ptr(fields, index * C_POINTER_SIZE)


@c_abi_export("py_range_small_numbers")
def py_range_small_numbers(o, numbers) -> int:
    """1 with the start, the step and the length in ``numbers`` when ``o`` is a
    range of nothing but small ints, else 0."""
    if _lazy_kind(o) != _RANGE_CLASS:
        return 0
    # The numbers of a range never change, and small ones own nothing.
    start = _state_word(o, _RANGE_FIELD_START)
    stop = _state_word(o, _RANGE_FIELD_STOP)
    step = _state_word(o, _RANGE_FIELD_STEP)
    length = _state_word(o, _RANGE_FIELD_LEN)
    if (is_tagged_int(start) == 0 or is_tagged_int(stop) == 0 or is_tagged_int(step) == 0
            or is_tagged_int(length) == 0):
        return 0
    store_i64(numbers, 0, untag_int(start))
    store_i64(numbers, 8, untag_int(step))
    store_i64(numbers, 16, untag_int(length))
    return 1


@c_abi_export("py_range_len")
def py_range_len(r) -> int:
    """len(r): the length, or -1 with CPython's OverflowError when it does
    not fit a Py_ssize_t."""
    length = py_instance_get_field(r, _RANGE_FIELD_LEN)
    if ptr_is_null(length) != 0:
        return -1
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    value: int = py_int_to_i64(length, overflow)
    py_decref(length)
    if load_i32(overflow, 0) != 0:
        py_raise_owned(py_exc_new(15, cstr("Python int too large to convert to C ssize_t")))
        return -1
    return value


@c_abi_export("py_range_bool")
def py_range_bool(r) -> int:
    """bool(r): 1 or 0, -1 with an error; no length is too large."""
    length = py_instance_get_field(r, _RANGE_FIELD_LEN)
    if ptr_is_null(length) != 0:
        return -1
    result: int = 1 if _int_sign(length) != 0 else 0
    py_decref(length)
    return result


def _range_iterator_kind(fields, backward: int) -> int:
    """_ADAPTER_LONGRANGE_ITER for a range that CPython's iterator, or with
    ``backward`` its reverse, does not count in C longs."""
    start = _range_field(fields, _RANGE_FIELD_START)
    stop = _range_field(fields, _RANGE_FIELD_STOP)
    step = _range_field(fields, _RANGE_FIELD_STEP)
    if is_tagged_int(start) != 0 and is_tagged_int(stop) != 0 and is_tagged_int(step) != 0:
        return _ADAPTER_RANGE_ITER
    overflow = stack_alloc(8)
    numbers = stack_alloc(4 * 8)
    index: int = 0
    while index < 4:
        store_i64(numbers, index * 8, py_int_to_i64(_range_field(fields, index), overflow))
        if load_i32(overflow, 0) != 0:
            return _ADAPTER_LONGRANGE_ITER
        index = index + 1
    first: int = load_i64(numbers, _RANGE_FIELD_START * 8)
    last: int = load_i64(numbers, _RANGE_FIELD_STOP * 8)
    stride: int = load_i64(numbers, _RANGE_FIELD_STEP * 8)
    most: int = 9223372036854775807
    least: int = -most - 1
    beyond: int = 0  # Whether the step after the last item leaves a C long.
    if backward != 0:
        if stride == least:
            beyond = 1
        elif stride > 0:
            beyond = 1 if first < least + stride else 0
        else:
            beyond = 1 if first > most + stride else 0
    elif load_i64(numbers, _RANGE_FIELD_LEN * 8) != 0:
        if stride > 0:
            beyond = 1 if last > most - (stride - 1) else 0
        else:
            beyond = 1 if last < least + (-1 - stride) else 0
    return _ADAPTER_LONGRANGE_ITER if beyond != 0 else _ADAPTER_RANGE_ITER


def _range_iterator(kind: int, start, step, count):
    """A NEW iterator of ``kind`` from the ints start, step and count (borrowed)."""
    made = _adapter_new(kind)
    if ptr_is_null(made) != 0:
        return null()
    if _adapter_store(made, _STATE_AT, start) != 0:
        return null()
    if _adapter_store(made, _STATE_STEP, step) != 0:
        return null()
    if _adapter_store(made, _STATE_LEFT, count) != 0:
        return null()
    return made


@c_abi_export("py_range_iter")
def py_range_iter(r):
    """iter(r): a NEW range_iterator."""
    fields = stack_alloc(_RANGE_FIELDS * C_POINTER_SIZE)
    if _range_fields(r, fields) != 0:
        return null()
    made = _range_iterator(
        _range_iterator_kind(fields, 0),
        _range_field(fields, _RANGE_FIELD_START),
        _range_field(fields, _RANGE_FIELD_STEP),
        _range_field(fields, _RANGE_FIELD_LEN),
    )
    _range_fields_release(fields)
    return made


@c_abi_export("py_range_reversed")
def py_range_reversed(r):
    """reversed(r): a NEW range_iterator from the last item down, as
    CPython's range_reverse."""
    fields = stack_alloc(_RANGE_FIELDS * C_POINTER_SIZE)
    if _range_fields(r, fields) != 0:
        return null()
    start = _range_field(fields, _RANGE_FIELD_START)
    step = _range_field(fields, _RANGE_FIELD_STEP)
    length = _range_field(fields, _RANGE_FIELD_LEN)
    made = null()
    before = _int_sub(length, tag_int(1))
    if ptr_is_null(before) == 0:
        offset = _int_mul(before, step)
        if ptr_is_null(offset) == 0:
            last = _int_add(start, offset)
            if ptr_is_null(last) == 0:
                backward = py_obj_neg(step)
                if ptr_is_null(backward) == 0:
                    made = _range_iterator(_range_iterator_kind(fields, 1), last, backward, length)
                    py_decref(backward)
                py_decref(last)
            py_decref(offset)
        py_decref(before)
    _range_fields_release(fields)
    return made


def _range_next(o, quiet: i64):
    # The three small-int observations and both stores form one field
    # transaction. The ordinary instance field lock policy is fixed before
    # this object is allocated. With the sole-thread counts guard true no
    # other carrier or concurrent marker can run. Otherwise use the same
    # stripe (or graph lease) as the ordinary field store and scan.
    lock_mode: int = 0
    if pcc_gc_counts_alone() == 0:
        if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
            lock_mode = 1
            pcc_container_lock(o)
        else:
            lock_mode = 2
            pcc_py_gc_minor_graph_lock_for(3)
    start = load_ptr(o, PYINSTANCEOBJECT_FIELDS_OFFSET + _STATE_AT * C_POINTER_SIZE)
    stride = load_ptr(o, PYINSTANCEOBJECT_FIELDS_OFFSET + _STATE_STEP * C_POINTER_SIZE)
    count = load_ptr(o, PYINSTANCEOBJECT_FIELDS_OFFSET + _STATE_LEFT * C_POINTER_SIZE)
    result = null()
    if is_tagged_int(start) != 0 and is_tagged_int(stride) != 0 and is_tagged_int(count) != 0:
        # No heap reference is read through or displaced. All three observed
        # words are immediate under the lease, and both successors are
        # checked before either write. No callback or allocation runs here.
        remains: int = untag_int(count)
        reached: int = untag_int(start) + untag_int(stride)
        if remains > 0 and reached <= 4611686018427387903 and reached >= -4611686018427387904:
            store_ptr(o, PYINSTANCEOBJECT_FIELDS_OFFSET + _STATE_AT * C_POINTER_SIZE, tag_int(reached))
            store_ptr(o, PYINSTANCEOBJECT_FIELDS_OFFSET + _STATE_LEFT * C_POINTER_SIZE, tag_int(remains - 1))
            result = start
    if lock_mode == 1:
        pcc_container_unlock(o)
    elif lock_mode == 2:
        pcc_py_gc_minor_graph_unlock()
    if ptr_is_null(result) == 0:
        return result
    # Declining the immediate transaction changes nothing. The existing
    # counted path runs only once the stripe or graph lease is released.
    left = py_instance_get_field(o, _STATE_LEFT)
    if ptr_is_null(left) != 0:
        return null()
    if _int_sign(left) <= 0:
        py_decref(left)
        _iter_exhausted(quiet)
        return null()
    at = py_instance_get_field(o, _STATE_AT)
    step = null()
    if ptr_is_null(at) == 0:
        step = py_instance_get_field(o, _STATE_STEP)
    status: int = -1
    if ptr_is_null(step) == 0:
        following = _int_add(at, step)
        remaining = _int_sub(left, tag_int(1))
        if ptr_is_null(following) == 0 and ptr_is_null(remaining) == 0:
            status = py_instance_assign_field(o, _STATE_AT, following)
            if status == 0:
                status = py_instance_assign_field(o, _STATE_LEFT, remaining)
        if ptr_is_null(following) == 0:
            py_decref(following)
        if ptr_is_null(remaining) == 0:
            py_decref(remaining)
        py_decref(step)
    py_decref(left)
    if status != 0:
        if ptr_is_null(at) == 0:
            py_decref(at)
        return null()
    return at


@c_abi_export("py_range_iter_next")
def py_range_iter_next(iterator):
    """py_obj_iter_next for the iterator that a loop made of a range itself."""
    return _range_next(iterator, 1)


def _range_int_operand(x) -> int:
    """1 when ``x`` is an int or bool: membership is arithmetic."""
    if is_tagged_int(x) != 0:
        return 1
    tag: int = _type_of(x)
    return 1 if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL else 0


def _range_absent(position) -> int:
    """1 for _range_position's "not in the range" answer."""
    if is_tagged_int(position) == 0:
        return 0
    return 1 if untag_int(position) == -1 else 0


def _range_position(r, x):
    """The index of the int ``x`` in ``r`` as CPython's range_contains_long
    and range_index find it: a NEW int, tag_int(-1) when ``x`` is not in
    ``r``, or NULL with an error."""
    numbers = stack_alloc(3 * 8)
    if is_tagged_int(x) != 0 and py_range_small_numbers(r, numbers) != 0:
        beyond: int = untag_int(x) - load_i64(numbers, 0)
        stride: int = load_i64(numbers, 8)
        if stride < 0:
            beyond = -beyond
            stride = -stride
        if beyond >= 0 and beyond % stride == 0 and beyond // stride < load_i64(numbers, 16):
            return tag_int(beyond // stride)
        return tag_int(-1)
    value = py_obj_index(x)
    if ptr_is_null(value) != 0:
        return null()
    fields = stack_alloc(_RANGE_FIELDS * C_POINTER_SIZE)
    if _range_fields(r, fields) != 0:
        py_decref(value)
        return null()
    start = _range_field(fields, _RANGE_FIELD_START)
    stop = _range_field(fields, _RANGE_FIELD_STOP)
    step = _range_field(fields, _RANGE_FIELD_STEP)
    inside: int = 0
    if _int_sign(step) > 0:
        if py_int_cmp(start, value) <= 0 and py_int_cmp(value, stop) < 0:
            inside = 1
    elif py_int_cmp(value, start) <= 0 and py_int_cmp(stop, value) < 0:
        inside = 1
    result = tag_int(-1)
    if inside != 0:
        offset = _int_sub(value, start)
        if ptr_is_null(offset) != 0:
            result = null()
        else:
            rest = py_obj_mod(offset, step)
            if ptr_is_null(rest) != 0:
                result = null()
            else:
                if _int_sign(rest) == 0:
                    result = py_obj_floordiv(offset, step)
                py_decref(rest)
            py_decref(offset)
    _range_fields_release(fields)
    py_decref(value)
    return result


def _range_scan(r, x, counting: int) -> int:
    """Compare ``x`` with each item: the first index (counting 0) or the
    number of equal items (counting 1); -1 when none or on error."""
    it = py_range_iter(r)
    if ptr_is_null(it) != 0:
        return -1
    index: int = 0
    found: int = 0
    while True:
        item = _range_next(it, 1)
        if ptr_is_null(item) != 0:
            break
        equal: int = py_obj_eq(item, x)
        py_decref(item)
        if py_err_occurred() != 0:
            py_decref(it)
            return -1
        if equal != 0:
            if counting == 0:
                py_decref(it)
                return index
            found = found + 1
        index = index + 1
    py_decref(it)
    if py_err_occurred() != 0:
        return -1
    if counting != 0:
        return found
    return -1


@c_abi_export("py_range_contains")
def py_range_contains(r, x) -> int:
    """x in r: 1 or 0, -1 with an error."""
    if _range_int_operand(x) != 0:
        position = _range_position(r, x)
        if ptr_is_null(position) != 0:
            return -1
        found: int = 0 if _range_absent(position) != 0 else 1
        py_decref(position)
        return found
    index: int = _range_scan(r, x, 0)
    if py_err_occurred() != 0:
        return -1
    return 1 if index >= 0 else 0


@c_abi_export("py_range_count")
def py_range_count(r, x):
    """r.count(x): a NEW int."""
    if _range_int_operand(x) != 0:
        position = _range_position(r, x)
        if ptr_is_null(position) != 0:
            return null()
        found: int = 0 if _range_absent(position) != 0 else 1
        py_decref(position)
        return py_int_from_i64(found)
    count: int = _range_scan(r, x, 1)
    if py_err_occurred() != 0:
        return null()
    return py_int_from_i64(count)


@c_abi_export("py_range_index")
def py_range_index(r, x):
    """r.index(x): a NEW int, or CPython 3.15's ValueError."""
    if _range_int_operand(x) != 0:
        position = _range_position(r, x)
        if ptr_is_null(position) != 0:
            return null()
        if _range_absent(position) == 0:
            return position
        py_raise_owned(py_exc_new(2, cstr("range.index(x): x not in range")))
        return null()
    index: int = _range_scan(r, x, 0)
    if py_err_occurred() != 0:
        return null()
    if index >= 0:
        return py_int_from_i64(index)
    py_raise_owned(py_exc_new(2, cstr("sequence.index(x): x not in sequence")))
    return null()


def _range_index_operand(x) -> int:
    """1 when ``x`` can index: an int, a bool or an object with __index__."""
    if _range_int_operand(x) != 0:
        return 1
    return 1 if py_obj_special_present(x, cstr("__index__")) != 0 else 0


def _range_item(fields, index):
    """CPython's compute_range_item: start + i * step for the int index
    ``i`` (negative counts from the end), a NEW int or NULL with
    IndexError."""
    length = _range_field(fields, _RANGE_FIELD_LEN)
    position = index
    if _int_sign(index) < 0:
        position = _int_add(index, length)
        if ptr_is_null(position) != 0:
            return null()
    else:
        py_incref(position)
    if _int_sign(position) < 0 or py_int_cmp(position, length) >= 0:
        py_decref(position)
        py_raise_owned(py_exc_new(5, cstr("range object index out of range")))
        return null()
    result = null()
    offset = _int_mul(position, _range_field(fields, _RANGE_FIELD_STEP))
    if ptr_is_null(offset) == 0:
        result = _int_add(_range_field(fields, _RANGE_FIELD_START), offset)
        py_decref(offset)
    py_decref(position)
    return result


def _slice_long_index(value):
    """A slice bound through __index__ (evaluate_slice_index): a NEW int,
    or NULL with CPython's TypeError."""
    if _range_index_operand(value) == 0:
        py_raise_owned(py_exc_new(3, cstr("slice indices must be integers or None or have an __index__ method")))
        return null()
    return py_obj_index(value)


def _slice_long_bound(sl, name, length, lower, upper, use_upper: int):
    """A slice's start or stop for a sequence of the int ``length``, as
    _PySlice_GetLongIndices normalizes it; None gives ``upper`` when
    ``use_upper`` is 1, else ``lower``. A NEW int, or NULL."""
    value = py_obj_getattr(sl, name)
    if ptr_is_null(value) != 0:
        return null()
    if ptr_eq(value, global_load_ptr("py_None")) != 0:
        py_decref(value)
        bound = lower
        if use_upper != 0:
            bound = upper
        py_incref(bound)
        return bound
    index = _slice_long_index(value)
    py_decref(value)
    if ptr_is_null(index) != 0:
        return null()
    if _int_sign(index) < 0:
        moved = _int_add(index, length)
        py_decref(index)
        if ptr_is_null(moved) != 0:
            return null()
        if py_int_cmp(moved, lower) < 0:
            py_decref(moved)
            py_incref(lower)
            return lower
        return moved
    if py_int_cmp(index, upper) > 0:
        py_decref(index)
        py_incref(upper)
        return upper
    return index


def _slice_long_indices(sl, length, out) -> int:
    """CPython's _PySlice_GetLongIndices: the slice's start, stop and step
    for a sequence of the int ``length``, NEW ints at out[0..2]; 0, or -1
    with an error and nothing held."""
    step_obj = py_obj_getattr(sl, cstr("step"))
    if ptr_is_null(step_obj) != 0:
        return -1
    step = tag_int(1)
    if ptr_eq(step_obj, global_load_ptr("py_None")) == 0:
        step = _slice_long_index(step_obj)
    py_decref(step_obj)
    if ptr_is_null(step) != 0:
        return -1
    sign: int = _int_sign(step)
    if sign == 0:
        py_decref(step)
        py_raise_owned(py_exc_new(2, cstr("slice step cannot be zero")))
        return -1
    negative: int = 1 if sign < 0 else 0
    lower = tag_int(0)
    upper = length
    if negative != 0:
        lower = tag_int(-1)
        upper = _int_sub(length, tag_int(1))
        if ptr_is_null(upper) != 0:
            py_decref(step)
            return -1
    else:
        py_incref(upper)
    start = _slice_long_bound(sl, cstr("start"), length, lower, upper, negative)
    stop = null()
    if ptr_is_null(start) == 0:
        stop = _slice_long_bound(sl, cstr("stop"), length, lower, upper, 1 - negative)
    py_decref(upper)
    if ptr_is_null(stop) != 0:
        if ptr_is_null(start) == 0:
            py_decref(start)
        py_decref(step)
        return -1
    store_ptr(out, 0, start)
    store_ptr(out, C_POINTER_SIZE, stop)
    store_ptr(out, 2 * C_POINTER_SIZE, step)
    return 0


def _range_slice(fields, sl):
    """r[sl]: CPython's compute_slice, a NEW range or NULL."""
    bounds = stack_alloc(3 * C_POINTER_SIZE)
    if _slice_long_indices(sl, _range_field(fields, _RANGE_FIELD_LEN), bounds) != 0:
        return null()
    first = load_ptr(bounds, 0)
    last = load_ptr(bounds, C_POINTER_SIZE)
    stride = load_ptr(bounds, 2 * C_POINTER_SIZE)
    start = _range_field(fields, _RANGE_FIELD_START)
    step = _range_field(fields, _RANGE_FIELD_STEP)
    made = null()
    substep = _int_mul(step, stride)
    if ptr_is_null(substep) == 0:
        offset = _int_mul(first, step)
        if ptr_is_null(offset) == 0:
            substart = _int_add(start, offset)
            if ptr_is_null(substart) == 0:
                end_offset = _int_mul(last, step)
                if ptr_is_null(end_offset) == 0:
                    substop = _int_add(start, end_offset)
                    if ptr_is_null(substop) == 0:
                        made = _range_make(substart, substop, substep)
                        py_decref(substop)
                    py_decref(end_offset)
                py_decref(substart)
            py_decref(offset)
        py_decref(substep)
    py_decref(first)
    py_decref(last)
    py_decref(stride)
    return made


@c_abi_export("py_range_getitem")
def py_range_getitem(r, key):
    """r[key]: a NEW int for an index, a NEW range for a slice."""
    numbers = stack_alloc(3 * 8)
    if is_tagged_int(key) != 0 and py_range_small_numbers(r, numbers) != 0:
        place: int = untag_int(key)
        items: int = load_i64(numbers, 16)
        if place < 0:
            place = place + items
        if place >= 0 and place < items:
            # No item is beyond the stop, a small int.
            return tag_int(load_i64(numbers, 0) + place * load_i64(numbers, 8))
    indexing: int = _range_index_operand(key)
    if indexing == 0 and py_obj_is_slice(key) == 0:
        message = stack_alloc(160)
        length: int = _append_text(message, 0, cstr("range indices must be integers or slices, not "))
        name = py_obj_type_name(key)
        if ptr_is_null(name) != 0:
            return null()
        length = _append_text(message, length, py_str_utf8(name))
        py_decref(name)
        store_i8(message, length, 0)
        py_raise_owned(py_exc_new(3, message))
        return null()
    fields = stack_alloc(_RANGE_FIELDS * C_POINTER_SIZE)
    if _range_fields(r, fields) != 0:
        return null()
    result = null()
    if indexing != 0:
        index = py_obj_index(key)
        if ptr_is_null(index) == 0:
            result = _range_item(fields, index)
            py_decref(index)
    else:
        result = _range_slice(fields, key)
    _range_fields_release(fields)
    return result


def _str_join(left, right):
    """left + right for two strs, releasing both: a NEW str or NULL."""
    if ptr_is_null(left) != 0 or ptr_is_null(right) != 0:
        if ptr_is_null(left) == 0:
            py_decref(left)
        if ptr_is_null(right) == 0:
            py_decref(right)
        return null()
    joined = py_str_concat(left, right)
    py_decref(left)
    py_decref(right)
    return joined


@c_abi_export("py_range_repr")
def py_range_repr(r):
    """repr(r): range(start, stop) or range(start, stop, step)."""
    fields = stack_alloc(_RANGE_FIELDS * C_POINTER_SIZE)
    if _range_fields(r, fields) != 0:
        return null()
    text = py_str_new(cstr("range("), 6)
    text = _str_join(text, py_obj_repr(_range_field(fields, _RANGE_FIELD_START)))
    text = _str_join(text, py_str_new(cstr(", "), 2))
    text = _str_join(text, py_obj_repr(_range_field(fields, _RANGE_FIELD_STOP)))
    step = _range_field(fields, _RANGE_FIELD_STEP)
    if is_tagged_int(step) == 0 or untag_int(step) != 1:
        text = _str_join(text, py_str_new(cstr(", "), 2))
        text = _str_join(text, py_obj_repr(step))
    text = _str_join(text, py_str_new(cstr(")"), 1))
    _range_fields_release(fields)
    return text


@c_abi_export("py_range_equal")
def py_range_equal(a, b) -> int:
    """CPython's range_equals for two ranges: 1 or 0, -1 with an error."""
    if ptr_eq(a, b) != 0:
        return 1
    left = stack_alloc(_RANGE_FIELDS * C_POINTER_SIZE)
    if _range_fields(a, left) != 0:
        return -1
    right = stack_alloc(_RANGE_FIELDS * C_POINTER_SIZE)
    if _range_fields(b, right) != 0:
        _range_fields_release(left)
        return -1
    length = _range_field(left, _RANGE_FIELD_LEN)
    result: int = 0
    if py_int_cmp(length, _range_field(right, _RANGE_FIELD_LEN)) != 0:
        result = 0
    elif _int_sign(length) == 0:
        result = 1
    elif py_int_cmp(_range_field(left, _RANGE_FIELD_START), _range_field(right, _RANGE_FIELD_START)) != 0:
        result = 0
    elif py_int_cmp(length, tag_int(1)) == 0:
        result = 1
    else:
        result = 1 if py_int_cmp(_range_field(left, _RANGE_FIELD_STEP), _range_field(right, _RANGE_FIELD_STEP)) == 0 else 0
    _range_fields_release(left)
    _range_fields_release(right)
    return result


@c_abi_export("py_range_hash")
def py_range_hash(r) -> int:
    """hash(r): CPython's range_hash, the hash of (len, start, step) with
    start and step None where the length leaves them out."""
    fields = stack_alloc(_RANGE_FIELDS * C_POINTER_SIZE)
    if _range_fields(r, fields) != 0:
        return -1
    key = py_tuple_new(3)
    result: int = -1
    if ptr_is_null(key) == 0:
        length = _range_field(fields, _RANGE_FIELD_LEN)
        none = global_load_ptr("py_None")
        first = none
        stride = none
        if _int_sign(length) != 0:
            first = _range_field(fields, _RANGE_FIELD_START)
            if py_int_cmp(length, tag_int(1)) != 0:
                stride = _range_field(fields, _RANGE_FIELD_STEP)
        py_tuple_set_item(key, 0, length)
        py_tuple_set_item(key, 1, first)
        py_tuple_set_item(key, 2, stride)
        result = py_obj_hash(key)
        py_decref(key)
    _range_fields_release(fields)
    return result
