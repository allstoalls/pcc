"""pcc-Python helpers for ``*args``, ``**kwargs``, and ``zip(*rows)``."""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    DICTENTRY_KEY_OFFSET,
    DICTENTRY_SIZE,
    DICTENTRY_VALUE_OFFSET,
    PYDICTOBJECT_ENTRIES_OFFSET,
    PYDICTOBJECT_ENTRIES_USED_OFFSET,
    PYDICTOBJECT_ITEM_COUNT_OFFSET,
    PYLISTOBJECT_ITEMS_OFFSET,
    PYLISTOBJECT_LENGTH_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    PYTUPLEOBJECT_LEN_OFFSET,
    PY_TYPE_DICT,
    PY_TYPE_FUNC,
    PY_TYPE_INSTANCE,
    PY_TYPE_INT,
    PY_TYPE_LIST,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
    PY_TYPE_USER_CLASS_START,
)

from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr,
    define_global_i32,
    global_addr,
    global_load_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    logical_shift_right_i64,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    store_i64,
    store_ptr,
    strlen,
)


py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_dict_update = extern("py_dict_update", (c_ptr, c_ptr), c_void)
py_dict_keys = extern("py_dict_keys", (c_ptr,), c_ptr)
py_dict_contains = extern("py_dict_contains", (c_ptr, c_ptr), c_int64)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
py_obj_iter_next = extern("py_obj_iter_next", (c_ptr,), c_ptr)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_concat = extern("py_str_concat", (c_ptr, c_ptr), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_eq = extern("py_str_eq", (c_ptr, c_ptr), c_int64)
py_str_check = extern("py_str_check", (c_ptr,), c_int64)
py_obj_str = extern("py_obj_str", (c_ptr,), c_ptr)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_bound_method_function = extern("py_bound_method_function", (c_ptr,), c_ptr)
pcc_gc_scheduler_root_register_handle = extern("pcc_gc_scheduler_root_register_handle", (c_ptr,), c_ptr)
pcc_gc_scheduler_root_unregister_handle = extern("pcc_gc_scheduler_root_unregister_handle", (c_ptr,), c_void)
pcc_gc_root_move = extern("pcc_gc_root_move", (c_ptr, c_ptr), c_int64)
pcc_gc_resolve_root_slot_unlocked = extern("pcc_gc_resolve_root_slot_unlocked", (c_ptr, c_int64), c_ptr)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_obj_len = extern("py_obj_len", (c_ptr,), c_int64)
py_obj_getitem = extern("py_obj_getitem", (c_ptr, c_ptr), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_inherited_operand = extern("py_inherited_operand", (c_ptr, c_ptr, c_int64), c_ptr)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_runtime_error_if_unset = extern(
    "py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr
)


def _require_result(result, helper_name, message):
    if ptr_is_null(result):
        py_runtime_error_if_unset(helper_name, message)
    return result


def _is_none(o) -> bool:
    return ptr_is_null(o) or ptr_eq(o, global_load_ptr("py_None"))


def _type_of(o) -> int:
    if ptr_is_null(o):
        return -1
    if is_tagged_int(o):
        return PY_TYPE_INT
    return load_i32(o, 8)


def _sequence_len(o) -> int:
    tag: int = _type_of(o)
    if tag == PY_TYPE_TUPLE:
        return py_tuple_len(o)
    if tag == PY_TYPE_LIST:
        return py_list_len(o)
    return -1


def _sequence_get(o, index: int):
    if _type_of(o) == PY_TYPE_TUPLE:
        return py_tuple_get(o, index)
    if _type_of(o) == PY_TYPE_LIST:
        return py_list_get(o, index)
    return null()


@c_abi_export("py_call_merge_posargs")
def py_call_merge_posargs(base_tuple, star_args):
    if _is_none(base_tuple):
        base_tuple = py_tuple_new(0)
        if ptr_is_null(base_tuple):
            return _require_result(
                null(),
                cstr("py_tuple_new"),
                cstr("call splat could not allocate the base argument tuple"),
            )
    elif _type_of(base_tuple) != PY_TYPE_TUPLE:
        py_raise_owned(py_exc_new(3, cstr("call args base must be tuple")))
        return null()
    else:
        py_incref(base_tuple)

    base_len: int = py_tuple_len(base_tuple)
    if _is_none(star_args):
        return base_tuple
    star_len: int = _sequence_len(star_args)
    if star_len < 0:
        py_decref(base_tuple)
        py_raise_owned(py_exc_new(3, cstr("*args must be tuple or list")))
        return null()

    out = py_tuple_new(base_len + star_len)
    if ptr_is_null(out):
        _require_result(
            null(),
            cstr("py_tuple_new"),
            cstr("call splat could not allocate the merged argument tuple"),
        )
        py_decref(base_tuple)
        return null()
    i: int = 0
    while i < base_len:
        item = py_tuple_get(base_tuple, i)
        if ptr_is_null(item):
            _require_result(
                null(),
                cstr("py_tuple_get"),
                cstr("call splat could not read a base positional argument"),
            )
            py_decref(out)
            py_decref(base_tuple)
            return null()
        py_tuple_set_item(out, i, item)
        py_decref(item)
        i = i + 1
    i = 0
    while i < star_len:
        item = _sequence_get(star_args, i)
        if ptr_is_null(item):
            _require_result(
                null(),
                cstr("pcc_sequence_get_for_splat"),
                cstr("call splat could not read a starred positional argument"),
            )
            py_decref(out)
            py_decref(base_tuple)
            return null()
        py_tuple_set_item(out, base_len + i, item)
        py_decref(item)
        i = i + 1
    py_decref(base_tuple)
    return out


@c_abi_export("py_zip_star")
def py_zip_star(rows):
    if _is_none(rows):
        return _require_result(
            py_list_new(0),
            cstr("py_list_new"),
            cstr("zip splat could not allocate its result list"),
        )
    nrows: int = _sequence_len(rows)
    if nrows < 0:
        py_raise_owned(py_exc_new(3, cstr("zip(*x): x must be a tuple or list")))
        return null()
    if nrows == 0:
        return _require_result(
            py_list_new(0),
            cstr("py_list_new"),
            cstr("zip splat could not allocate its empty result list"),
        )

    min_len: int = -1
    row_index: int = 0
    while row_index < nrows:
        row = _sequence_get(rows, row_index)
        if ptr_is_null(row):
            return _require_result(
                null(),
                cstr("pcc_sequence_get_for_splat"),
                cstr("zip splat could not read an input row"),
            )
        row_len: int = py_obj_len(row)
        if row_len < 0:
            _require_result(
                null(),
                cstr("py_obj_len"),
                cstr("zip splat row length failed without setting an exception"),
            )
            py_decref(row)
            return null()
        py_decref(row)
        if min_len < 0 or row_len < min_len:
            min_len = row_len
        row_index = row_index + 1
    if min_len < 0:
        min_len = 0

    out = py_list_new(0)
    if ptr_is_null(out):
        return _require_result(
            null(),
            cstr("py_list_new"),
            cstr("zip splat could not allocate its result list"),
        )
    column: int = 0
    while column < min_len:
        column_obj = py_int_from_i64(column)
        if ptr_is_null(column_obj):
            _require_result(
                null(),
                cstr("py_int_from_i64"),
                cstr("zip splat could not allocate a column index"),
            )
            py_decref(out)
            return null()
        tuple_obj = py_tuple_new(nrows)
        if ptr_is_null(tuple_obj):
            _require_result(
                null(),
                cstr("py_tuple_new"),
                cstr("zip splat could not allocate a result row"),
            )
            py_decref(column_obj)
            py_decref(out)
            return null()
        row_index = 0
        while row_index < nrows:
            row = _sequence_get(rows, row_index)
            if ptr_is_null(row):
                _require_result(
                    null(),
                    cstr("pcc_sequence_get_for_splat"),
                    cstr("zip splat could not reload an input row"),
                )
                py_decref(tuple_obj)
                py_decref(column_obj)
                py_decref(out)
                return null()
            element = py_obj_getitem(row, column_obj)
            if ptr_is_null(element):
                _require_result(
                    null(),
                    cstr("py_obj_getitem"),
                    cstr("zip splat element lookup failed without setting an exception"),
                )
                py_decref(row)
                py_decref(tuple_obj)
                py_decref(column_obj)
                py_decref(out)
                return null()
            py_decref(row)
            py_tuple_set_item(tuple_obj, row_index, element)
            py_decref(element)
            row_index = row_index + 1
        py_decref(column_obj)
        py_list_append(out, tuple_obj)
        py_decref(tuple_obj)
        column = column + 1
    return out


def _dict_clone(source):
    out = py_dict_new()
    if ptr_is_null(out):
        return _require_result(
            null(),
            cstr("py_dict_new"),
            cstr("call splat could not allocate the merged keyword dictionary"),
        )
    if not _is_none(source):
        if _type_of(source) != PY_TYPE_DICT:
            py_decref(out)
            py_raise_owned(py_exc_new(3, cstr("kwargs base must be dict")))
            return null()
        py_dict_update(out, source)
        if py_err_occurred() != 0:
            py_decref(out)
            return null()
    return out


@c_abi_export("py_call_merge_kwargs")
def py_call_merge_kwargs(base_kwargs, star_kwargs):
    out = _dict_clone(base_kwargs)
    if ptr_is_null(out):
        return _require_result(
            null(),
            cstr("pcc_dict_clone"),
            cstr("call splat could not clone its keyword dictionary"),
        )
    if _is_none(star_kwargs):
        return out
    if _type_of(star_kwargs) != PY_TYPE_DICT:
        py_decref(out)
        py_raise_owned(py_exc_new(3, cstr("**kwargs must be dict")))
        return null()
    py_dict_update(out, star_kwargs)
    return out


def _cat_owned(acc, piece):
    if ptr_is_null(acc) or ptr_is_null(piece):
        if not ptr_is_null(acc):
            py_decref(acc)
        if not ptr_is_null(piece):
            py_decref(piece)
        return null()
    out = py_str_concat(acc, piece)
    py_decref(acc)
    py_decref(piece)
    return out


def _raise_type_error_text(text) -> None:
    if not ptr_is_null(text):
        py_raise_owned(py_exc_new(3, py_str_utf8(text)))  # 3 == PY_EXC_TYPEERROR
        py_decref(text)


def _call_lit(text):
    return py_str_new(text, strlen(text))


def _call_optional_attr(callable_obj, name):
    value = py_obj_getattr(callable_obj, name)
    if ptr_is_null(value) and py_err_occurred() != 0:
        if py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) != 0:
            py_clear_exception()
    return value


def _call_diagnostic_open(slots, handles) -> int:
    memset(slots, 0, 56)
    memset(handles, 0, 56)
    count: int = 0
    while count < 7:
        handle = pcc_gc_scheduler_root_register_handle(ptr_add(slots, count * 8))
        if ptr_is_null(handle):
            return count
        store_ptr(handles, count * 8, handle)
        count = count + 1
    return count


def _call_diagnostic_adopt(slots, index: int) -> int:
    slot = ptr_add(slots, index * 8)
    if ptr_is_null(load_ptr(slot, 0)):
        _require_result(null(), cstr("call diagnostic"), cstr("diagnostic value allocation failed"))
        return -1
    return 0


def _call_diagnostic_drop(slots, index: int) -> None:
    slot = ptr_add(slots, index * 8)
    pcc_gc_store_root(slot, null())


def _call_diagnostic_append(slots) -> int:
    # acc3 + piece4 -> temporary5; every source keeps its own owner.
    store_ptr(slots, 40, py_str_concat(load_ptr(slots, 24), load_ptr(slots, 32)))
    if _call_diagnostic_adopt(slots, 5) != 0:
        return -1
    _call_diagnostic_drop(slots, 3)
    _call_diagnostic_drop(slots, 4)
    if pcc_gc_root_move(ptr_add(slots, 24), ptr_add(slots, 40)) != 0:
        _require_result(null(), cstr("call diagnostic"), cstr("diagnostic result publication failed"))
        return -1
    return 0


def _call_diagnostic_append_literal(slots, text) -> int:
    store_ptr(slots, 32, _call_lit(text))
    if _call_diagnostic_adopt(slots, 4) != 0:
        return -1
    return _call_diagnostic_append(slots)


def _call_diagnostic_prefix(slots, callable_obj) -> int:
    # The incoming callable stays owned by its caller. The optional
    # original and every allocating metadata/text result publish immediately.
    store_ptr(slots, 0, py_bound_method_function(callable_obj))
    if not ptr_is_null(load_ptr(slots, 0)):
        if _call_diagnostic_adopt(slots, 0) != 0:
            return -1
        callable_obj = load_ptr(slots, 0)
    store_ptr(slots, 8, _call_optional_attr(callable_obj, cstr("__qualname__")))
    if ptr_is_null(load_ptr(slots, 8)):
        if py_err_occurred() != 0:
            return -1
        store_ptr(slots, 24, py_obj_repr(callable_obj))
        if _call_diagnostic_adopt(slots, 3) != 0:
            return -1
        return _call_diagnostic_append_literal(slots, cstr(" "))
    if _call_diagnostic_adopt(slots, 1) != 0:
        return -1
    store_ptr(slots, 16, _call_optional_attr(callable_obj, cstr("__module__")))
    if ptr_is_null(load_ptr(slots, 16)):
        if py_err_occurred() != 0:
            return -1
    elif _call_diagnostic_adopt(slots, 2) != 0:
        return -1
    include_module: int = 0
    if not _is_none(load_ptr(slots, 16)):
        store_ptr(slots, 32, _call_lit(cstr("builtins")))
        if _call_diagnostic_adopt(slots, 4) != 0:
            return -1
        include_module = 1
        if _type_of(load_ptr(slots, 16)) == PY_TYPE_STR:
            if py_str_eq(load_ptr(slots, 16), load_ptr(slots, 32)) != 0:
                include_module = 0
        _call_diagnostic_drop(slots, 4)
    if include_module != 0:
        store_ptr(slots, 24, py_obj_str(load_ptr(slots, 16)))
        if _call_diagnostic_adopt(slots, 3) != 0:
            return -1
        if _call_diagnostic_append_literal(slots, cstr(".")) != 0:
            return -1
        store_ptr(slots, 32, py_obj_str(load_ptr(slots, 8)))
        if _call_diagnostic_adopt(slots, 4) != 0:
            return -1
        if _call_diagnostic_append(slots) != 0:
            return -1
    else:
        store_ptr(slots, 24, py_obj_str(load_ptr(slots, 8)))
        if _call_diagnostic_adopt(slots, 3) != 0:
            return -1
    return _call_diagnostic_append_literal(slots, cstr("() "))


def _call_diagnostic_close(slots, handles, count: int) -> None:
    if count == 7:
        py_tls_exc_swap_slot(ptr_add(slots, 48))
        index: int = 5
        while index >= 0:
            _call_diagnostic_drop(slots, index)
            index = index - 1
        py_clear_exception()
        py_tls_exc_swap_slot(ptr_add(slots, 48))
    index = 0
    while index < count:
        pcc_gc_scheduler_root_unregister_handle(load_ptr(handles, index * 8))
        index = index + 1


def _raise_duplicate_keyword(callable_obj, key) -> None:
    """Build and raise the entire duplicate error inside its rooted frame.

    The defining callable supplies its identity, never the importing caller.
    Objects without a qualname use their repr, like CPython's function display.
    """
    slots = stack_alloc(56)
    handles = stack_alloc(56)
    count: int = _call_diagnostic_open(slots, handles)
    status: int = -1
    if count == 7:
        if ptr_is_null(callable_obj):
            store_ptr(slots, 24, _call_lit(cstr("")))
            status = _call_diagnostic_adopt(slots, 3)
        else:
            status = _call_diagnostic_prefix(slots, callable_obj)
        if status == 0:
            status = _call_diagnostic_append_literal(slots, cstr("got multiple values for keyword argument '"))
        if status == 0:
            store_ptr(slots, 32, py_obj_str(key))
            status = _call_diagnostic_adopt(slots, 4)
        if status == 0:
            status = _call_diagnostic_append(slots)
        if status == 0:
            status = _call_diagnostic_append_literal(slots, cstr("'"))
        if status == 0:
            py_raise_owned(py_exc_new(3, py_str_utf8(load_ptr(slots, 24))))
    else:
        _require_result(null(), cstr("call diagnostic"), cstr("diagnostic root registration failed"))
    _call_diagnostic_close(slots, handles, count)


def _check_keyword_unique(out, key, callable_obj) -> int:
    """Check before fetching a mapping value; non-string keys bind later."""
    if py_dict_contains(out, key) != 0:
        _raise_duplicate_keyword(callable_obj, key)
        return -1
    if py_err_occurred() != 0:
        return -1
    return 0


@c_abi_export("py_call_validate_kwargs")
def py_call_validate_kwargs(kwargs) -> int:
    """Validate once operands finish, before any callable's binding errors."""
    if _is_none(kwargs):
        return 0
    if _type_of(kwargs) != PY_TYPE_DICT:
        py_raise_owned(py_exc_new(3, cstr("call keyword arguments must be a dict")))
        return -1
    # The caller keeps the dictionary address leased. Inspect its owning key
    # slots only while the graph transaction prevents moves and table changes;
    # no allocating key snapshot, raw child lifetime, or user callback escapes.
    valid: int = 1
    pcc_py_gc_minor_graph_lock()
    entries = load_ptr(kwargs, PYDICTOBJECT_ENTRIES_OFFSET)
    count: int = load_i64(kwargs, PYDICTOBJECT_ENTRIES_USED_OFFSET)
    index: int = 0
    while index < count and valid != 0:
        key = pcc_gc_resolve_root_slot_unlocked(ptr_add(entries, index * DICTENTRY_SIZE + DICTENTRY_KEY_OFFSET), 0)
        if not ptr_is_null(key):
            # The key itself must reach **kwargs. Inspect the immutable
            # payload of a str subclass without coercion or user callbacks.
            if _type_of(key) != PY_TYPE_STR and py_str_check(key) == 0:
                valid = 0
        index = index + 1
    pcc_py_gc_minor_graph_unlock()
    if valid == 0:
        py_raise_owned(py_exc_new(3, cstr("keywords must be strings")))
        return -1
    return 0


@c_abi_export("py_call_merge_kwargs_unique")
def py_call_merge_kwargs_unique(base_kwargs, star_kwargs):
    """Compatibility merge without callable-qualified error context."""
    return py_call_merge_kwargs_for_call(base_kwargs, star_kwargs, null())


@c_abi_export("py_call_merge_kwargs_for_call")
def py_call_merge_kwargs_for_call(base_kwargs, star_kwargs, callable_obj):
    """``f(**a, **b)``: merge ``b`` into ``a`` with the identity of ``f``.

    A key already present is a TypeError, as in CPython (``py_call_merge_kwargs``
    updates silently). Non-string keys survive merging until call binding so
    later operands still execute. A non-mapping operand stops evaluation with
    CPython 3.15's unqualified diagnostic. NEW reference, NULL on failure.
    """
    # A dict subclass that iterates as dict does gives the items that it
    # keeps, whatever its keys and __getitem__ do.
    tag: int = _type_of(star_kwargs)
    if tag == PY_TYPE_INSTANCE or tag >= PY_TYPE_USER_CLASS_START:
        kept = py_inherited_operand(star_kwargs, cstr("__iter__"), 0)
        if ptr_is_null(kept) == 0 and _type_of(kept) == PY_TYPE_DICT:
            star_kwargs = kept
    # The first exact dict has no preceding keywords to collide with.
    # Copy its entries and cached hashes as one snapshot. Keep non-string
    # keys until binding, after the remaining operands have been evaluated.
    if _type_of(star_kwargs) == PY_TYPE_DICT:
        # A rooted caller may already have an empty accumulator, including
        # after an earlier **{} that contributed no arguments.
        if _is_none(base_kwargs) or (_type_of(base_kwargs) == PY_TYPE_DICT and py_dict_len(base_kwargs) == 0):
            return _dict_clone(star_kwargs)
    out = _dict_clone(base_kwargs)
    if ptr_is_null(out):
        return null()
    if _is_none(star_kwargs):
        text = _call_lit(cstr("Value after ** must be a mapping, not NoneType"))
        _raise_type_error_text(text)
        py_decref(out)
        return null()
    keys = null()
    if _type_of(star_kwargs) == PY_TYPE_DICT:
        keys = py_dict_keys(star_kwargs)
    else:
        keys_method = py_obj_getattr(star_kwargs, cstr("keys"))
        if ptr_is_null(keys_method):
            if py_err_occurred() != 0:
                if py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) == 0:
                    py_decref(out)
                    return null()
            py_clear_exception()
            text = _call_lit(cstr("Value after ** must be a mapping, not "))
            text = _cat_owned(text, py_obj_type_name(star_kwargs))
            _raise_type_error_text(text)
            py_decref(out)
            return null()
        no_args = py_tuple_new(0)
        if ptr_is_null(no_args):
            py_decref(keys_method)
            py_decref(out)
            return null()
        keys = py_obj_call(keys_method, no_args, null())
        py_decref(no_args)
        py_decref(keys_method)
    if ptr_is_null(keys):
        py_decref(out)
        return null()
    it = py_obj_iter(keys)
    py_decref(keys)
    if ptr_is_null(it):
        py_decref(out)
        return null()
    while True:
        key = py_obj_iter_next(it)
        if ptr_is_null(key):
            py_decref(it)
            if py_err_occurred() != 0:
                if py_exc_matches(py_current_exception(), py_exc_builtin_class(8)) == 0:
                    py_decref(out)
                    return null()
                py_clear_exception()
            return out
        if _check_keyword_unique(out, key, callable_obj) != 0:
            py_decref(key)
            py_decref(it)
            py_decref(out)
            return null()
        value = py_obj_getitem(star_kwargs, key)
        if ptr_is_null(value):
            py_decref(key)
            py_decref(it)
            py_decref(out)
            return null()
        py_dict_set(out, key, value)
        py_decref(key)
        py_decref(value)
        if py_err_occurred() != 0:
            py_decref(it)
            py_decref(out)
            return null()


@c_abi_export("py_obj_call_splat")
def py_obj_call_splat(callable_obj, base_args, star_args, base_kwargs, star_kwargs):
    args = py_call_merge_posargs(base_args, star_args)
    if ptr_is_null(args):
        return _require_result(
            null(),
            cstr("py_call_merge_posargs"),
            cstr("call splat could not merge positional arguments"),
        )
    kwargs = py_call_merge_kwargs(base_kwargs, star_kwargs)
    if ptr_is_null(kwargs):
        _require_result(
            null(),
            cstr("py_call_merge_kwargs"),
            cstr("call splat could not merge keyword arguments"),
        )
        py_decref(args)
        return null()
    out = py_obj_call(callable_obj, args, kwargs)
    if ptr_is_null(out):
        _require_result(
            null(),
            cstr("py_obj_call"),
            cstr("call splat callee returned NULL without setting an exception"),
        )
    py_decref(args)
    py_decref(kwargs)
    return out


# Syntax-level iterable diagnostics use capability, never exception-text
# rewriting. Inputs remain address-leased by the slot-producing caller.
from pcc.runtime.py.py_abi_constants import PY_TYPE_BYTEARRAY, PY_TYPE_BYTES, PY_TYPE_FILE, PY_TYPE_GEN, PY_TYPE_ITER, PY_TYPE_MEMORYVIEW, PY_TYPE_SET

py_obj_special_present = extern("py_obj_special_present", (c_ptr, c_ptr), c_int64)
_call_star_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,), c_int64)


@c_abi_export("py_call_require_star_iterable")
def py_call_require_star_iterable(value) -> int:
    """Check a * operand's capability while its caller's counted lease lives.

    Presence includes None and descriptors: their ordinary iterator dispatch
    owns any eventual error. Opaque extension iteration remains in its C-API
    owner. Only a proven absent protocol gets Python's syntax-level error.
    """
    tag: int = _type_of(value)
    if (tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE or tag == PY_TYPE_STR
            or tag == PY_TYPE_DICT or tag == PY_TYPE_SET or tag == PY_TYPE_BYTES
            or tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_MEMORYVIEW
            or tag == PY_TYPE_ITER or tag == PY_TYPE_GEN or tag == PY_TYPE_FILE):
        return 0
    if _call_star_cext_type_tag(tag) != 0:
        return 0
    if py_obj_special_present(value, cstr("__iter__")) != 0:
        return 0
    if py_obj_special_present(value, cstr("__getitem__")) != 0:
        return 0
    slots = stack_alloc(56)
    handles = stack_alloc(56)
    count: int = _call_diagnostic_open(slots, handles)
    status: int = -1
    if count == 7:
        store_ptr(slots, 24, _call_lit(cstr("Value after * must be an iterable, not ")))
        status = _call_diagnostic_adopt(slots, 3)
        if status == 0:
            store_ptr(slots, 32, py_obj_type_name(value))
            status = _call_diagnostic_adopt(slots, 4)
        if status == 0:
            status = _call_diagnostic_append(slots)
        if status == 0:
            py_raise_owned(py_exc_new(3, py_str_utf8(load_ptr(slots, 24))))
    else:
        _require_result(null(), cstr("call star diagnostic"), cstr("star diagnostic root registration failed"))
    _call_diagnostic_close(slots, handles, count)
    return -1


# A call with * and ** operands. The caller has evaluated them and keeps each
# in a slot of its own. pcc/proof/unpacked_call.py.
pcc_gc_counts_alone = extern("pcc_gc_counts_alone", (), c_int64)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_publish_owned_root = extern("pcc_gc_publish_owned_root", (c_ptr,), c_int64)
py_func_try_vector_call_keywords = extern(
    "py_func_try_vector_call_keywords", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_ptr
)
py_list_extend = extern("py_list_extend", (c_ptr, c_ptr), c_void)
py_obj_call_keywords_borrowed_roots = extern(
    "py_obj_call_keywords_borrowed_roots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr), c_int64
)
py_obj_call_loaded_method_owned_roots = extern(
    "py_obj_call_loaded_method_owned_roots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr), c_int64
)
py_obj_call_method_kwargs = extern("py_obj_call_method_kwargs", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_call_slots = extern("py_obj_call_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_obj_call_value_roots = extern("py_obj_call_value_roots", (c_ptr, c_ptr, c_int64, c_ptr), c_int64)
py_obj_call_vector_borrowed_roots = extern(
    "py_obj_call_vector_borrowed_roots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr, c_int64), c_int64
)
py_tuple_from_list = extern("py_tuple_from_list", (c_ptr,), c_ptr)
py_tuple_loop_source = extern("py_tuple_loop_source", (c_ptr,), c_ptr)

# The entries that take the slots of a call's values take this many.
_UNPACKED_VALUES = 8
# The values and names of a call that only a list or a dict holds, and the
# exception while they are released.
_UNPACKED_HELD = 16
_UNPACKED_HELD_WORDS = 17
define_global_i32("pcc_unpacked_held_map", 17)
# The tuple, the dict, what is being made of them, and the exception.
_UNPACKED_ARGS = 0
_UNPACKED_KEYWORDS = 1
_UNPACKED_PART = 2
_UNPACKED_ERROR = 3
_UNPACKED_BUILT_WORDS = 4
define_global_i32("pcc_unpacked_built_map", 4)
define_global_i32("pcc_unpacked_class_map", 2)


def _unpacked_items(value, sized: int):
    """The exact tuple or list (borrowed) whose items ``*value`` passes, or
    NULL when an iterator has to give them. An instance keeps it as long as it
    lives. Where the call has more positional operands the length of the value
    is asked too (``sized``), and a class can have a method for that."""
    tag: int = _type_of(value)
    if tag == PY_TYPE_TUPLE or tag == PY_TYPE_LIST:
        return value
    if tag != PY_TYPE_INSTANCE and tag < PY_TYPE_USER_CLASS_START:
        return null()
    kept = py_inherited_operand(value, cstr("__iter__"), 0)
    tag = _type_of(kept)
    if tag != PY_TYPE_TUPLE and tag != PY_TYPE_LIST:
        return null()
    if sized != 0 and ptr_eq(py_inherited_operand(value, cstr("__len__"), 0), kept) == 0:
        return null()
    return kept


def _unpacked_mapping(value):
    """The exact dict (borrowed) whose items ``**value`` passes, or NULL.

    Its keys are exact strings, so a lookup in it runs nothing, and no other
    thread can change it. py_call_merge_kwargs_for_call takes the others."""
    if pcc_gc_counts_alone() == 0:
        return null()
    tag: int = _type_of(value)
    if tag == PY_TYPE_INSTANCE or tag >= PY_TYPE_USER_CLASS_START:
        value = py_inherited_operand(value, cstr("__iter__"), 0)
        tag = _type_of(value)
    if tag != PY_TYPE_DICT:
        return null()
    entries = load_ptr(value, PYDICTOBJECT_ENTRIES_OFFSET)
    used: int = load_i64(value, PYDICTOBJECT_ENTRIES_USED_OFFSET)
    index: int = 0
    while index < used:
        key = load_ptr(entries, index * DICTENTRY_SIZE + DICTENTRY_KEY_OFFSET)
        if ptr_is_null(key) == 0 and _type_of(key) != PY_TYPE_STR:
            return null()
        index = index + 1
    return value


@c_abi_export("py_call_hold_star")
def py_call_hold_star(slot) -> int:
    """Replace the operand of ``*x`` in its root by the tuple of its items, for
    the evaluation of what comes after it can change it: 0, or -1 with an
    exception. The length of an operand that is no tuple is asked first, as
    list.extend does."""
    value = load_ptr(slot, 0)
    if _type_of(value) == PY_TYPE_TUPLE:
        return 0
    if py_call_require_star_iterable(value) != 0:
        return -1
    roots = stack_alloc(2 * C_POINTER_SIZE)
    memset(roots, 0, 2 * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_unpacked_class_map"), roots)
    store_ptr(roots, 0, py_list_new(0))
    status: int = -1
    if ptr_is_null(load_ptr(roots, 0)) == 0:
        py_list_extend(load_ptr(roots, 0), value)
        if py_err_occurred() == 0:
            made = py_tuple_from_list(load_ptr(roots, 0))
            if ptr_is_null(made) == 0:
                pcc_gc_store_root(slot, made)
                py_decref(made)
                status = 0
    _unpacked_release(roots, 1, ptr_add(roots, C_POINTER_SIZE), status)
    pcc_gc_frame_leave(roots)
    return status


def _unpacked_publish(result_slot, result) -> int:
    store_ptr(result_slot, 0, result)
    if ptr_is_null(result) != 0 or pcc_gc_publish_owned_root(result_slot) != 0:
        return -1
    return 0


@c_abi_export("py_obj_call_unpacked_roots")
def py_obj_call_unpacked_roots(callable_slot, receiver_slot, sources, shape: int, result_slot) -> int:
    """A call with ``*`` and ``**`` operands: 0 with its result in
    ``result_slot``, or -1 with an exception.

    ``sources`` points at the slots of ``shape & 255`` positional operands and
    of ``(shape >> 8) & 255`` keyword operands. Then it has a name for each of
    the latter, or NULL for a mapping ``**m``. Bit ``i`` of ``shape >> 16``
    says that positional operand ``i`` is ``*x``. The caller keeps every
    operand until the call has returned. ``receiver_slot`` is that of
    py_obj_call_keywords_borrowed_roots.

    Python iterates ``*x`` where it stands, and after the keywords have been
    merged when it is the only positional operand. So the caller gives
    operands that only stand here when nothing it evaluated after them could
    change them, and otherwise the tuple or dict that it made of them.
    """
    if ptr_is_null(load_ptr(result_slot, 0)) == 0:
        return _unpacked_with_class(callable_slot, sources, shape, result_slot)
    count: int = shape & 255
    named: int = (shape >> 8) & 255
    stars: int = shape >> 16
    args = null()
    keywords = null()
    whole: int = 1 if py_err_occurred() == 0 else 0
    if count == 1 and stars == 1:
        args = _unpacked_items(load_ptr(load_ptr(sources, 0), 0), 0)
        if _type_of(args) != PY_TYPE_TUPLE:
            whole = 0
    elif count != 0:
        whole = 0
    if named == 1 and ptr_is_null(load_ptr(sources, (count + 1) * C_POINTER_SIZE)) != 0:
        keywords = _unpacked_mapping(load_ptr(load_ptr(sources, count * C_POINTER_SIZE), 0))
        if ptr_is_null(keywords) != 0:
            whole = 0
        elif load_i64(keywords, PYDICTOBJECT_ITEM_COUNT_OFFSET) == 0:
            keywords = null()
            named = 0
    elif named != 0:
        whole = 0
    if whole != 0:
        receiver = null()
        if ptr_is_null(receiver_slot) == 0:
            receiver = load_ptr(receiver_slot, 0)
        if _type_of(load_ptr(callable_slot, 0)) == PY_TYPE_FUNC:
            handled = stack_alloc(8)
            # It takes an owner of each value that it finds in the dict before
            # it enters the function, and a new dict for ``**names``.
            result = py_func_try_vector_call_keywords(
                load_ptr(callable_slot, 0), receiver, args, keywords, handled)
            if load_i64(handled, 0) != 0:
                return _unpacked_publish(result_slot, result)
        if (named == 0 and count != 0 and ptr_is_null(receiver) != 0
                and load_i64(args, PYTUPLEOBJECT_LEN_OFFSET) > _UNPACKED_VALUES):
            args_slot = stack_alloc(C_POINTER_SIZE)
            store_ptr(args_slot, 0, args)
            return py_obj_call_slots(callable_slot, args_slot, null(), result_slot)
    if (count == 1 and stars == 0 and ptr_is_null(keywords) == 0 and py_err_occurred() == 0
            and _unpacked_makes_dict(callable_slot) != 0):
        base = load_ptr(load_ptr(sources, 0), 0)
        if _type_of(base) == PY_TYPE_DICT and ptr_is_null(_unpacked_mapping(base)) == 0:
            # ``dict(base, **m)``: every key is an exact string, so nothing runs.
            joined = _dict_clone(base)
            if ptr_is_null(joined) == 0:
                py_dict_update(joined, keywords)
            return _unpacked_publish(result_slot, joined)
    if py_err_occurred() == 0 and (count != 0 or named == 0 or _unpacked_makes_dict(callable_slot) == 0):
        status: int = _unpacked_flat(callable_slot, receiver_slot, sources, count, named, stars, result_slot)
        if status <= 0:
            return status
    return _unpacked_built(callable_slot, receiver_slot, sources, count, named, stars, result_slot)


def _unpacked_makes_dict(callable_slot) -> int:
    """``dict(**m)``: the dict of the keywords is the result itself."""
    cls = load_ptr(callable_slot, 0)
    return 1 if ptr_is_null(cls) == 0 and ptr_eq(cls, global_load_ptr("pcc_type_cls_dict")) != 0 else 0


def _unpacked_with_class(callable_slot, sources, shape: int, result_slot) -> int:
    """The call of a classmethod whose class py_load_method_roots put into the
    root of the result."""
    held = stack_alloc(2 * C_POINTER_SIZE)
    memset(held, 0, 2 * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_unpacked_class_map"), held)
    store_ptr(held, 0, load_ptr(result_slot, 0))
    store_ptr(result_slot, 0, null())
    status: int = py_obj_call_unpacked_roots(callable_slot, held, sources, shape, result_slot)
    _unpacked_release(held, 1, ptr_add(held, C_POINTER_SIZE), status)
    pcc_gc_frame_leave(held)
    return status


def _unpacked_release(held, count: int, error, status: int) -> None:
    """Give back the first ``count`` owners of a frame, whose word ``error``
    keeps the exception of a call that failed meanwhile."""
    if status != 0:
        py_tls_exc_swap_slot(error)
    while count > 0:
        count = count - 1
        pcc_gc_store_root(ptr_add(held, count * C_POINTER_SIZE), null())
    if status != 0:
        py_clear_exception()
        py_tls_exc_swap_slot(error)


def _unpacked_is_named(names, count: int, name) -> int:
    """Whether one of ``count`` names is ``name``."""
    index: int = 0
    while index < count:
        other = load_ptr(names, index * C_POINTER_SIZE)
        if ptr_eq(other, name) != 0 or py_str_eq(other, name) != 0:
            return 1
        index = index + 1
    return 0


def _unpacked_flat(callable_slot, receiver_slot, sources, count: int, named: int, stars: int, result_slot) -> int:
    """The call with each value in a slot, which needs neither a tuple nor a
    dict. 1 with nothing done when the call has too many values, an operand is
    of another kind or a name comes twice: that is an error, and it is raised
    where the dict is made.

    The items of a tuple are slots themselves. A list and a dict can change
    while the call runs, so their values, and the names, get owners here.
    Nothing runs before the last of them has one.
    """
    words = stack_alloc(2 * _UNPACKED_VALUES * C_POINTER_SIZE)
    names = stack_alloc(_UNPACKED_VALUES * C_POINTER_SIZE)
    held = stack_alloc(_UNPACKED_HELD_WORDS * C_POINTER_SIZE)
    owners: int = 0
    given: int = 0
    index: int = 0
    while index < count:
        slot = load_ptr(sources, index * C_POINTER_SIZE)
        first = null()
        size: int = 1
        if (logical_shift_right_i64(stars, index) & 1) != 0:
            items = _unpacked_items(load_ptr(slot, 0), count - 1)
            if _type_of(items) == PY_TYPE_TUPLE:
                size = load_i64(items, PYTUPLEOBJECT_LEN_OFFSET)
                first = ptr_add(items, PYTUPLEOBJECT_ITEMS_OFFSET)
            elif ptr_is_null(items) == 0 and pcc_gc_counts_alone() != 0:
                size = load_i64(items, PYLISTOBJECT_LENGTH_OFFSET)
                if given + size <= _UNPACKED_VALUES:
                    first = ptr_add(held, owners * C_POINTER_SIZE)
                    items = load_ptr(items, PYLISTOBJECT_ITEMS_OFFSET)
                    taken: int = 0
                    while taken < size:
                        store_ptr(first, taken * C_POINTER_SIZE, load_ptr(items, taken * C_POINTER_SIZE))
                        taken = taken + 1
                    owners = owners + size
            else:
                return 1
        if given + size > _UNPACKED_VALUES:
            return 1
        if ptr_is_null(first) != 0:
            store_ptr(words, given * C_POINTER_SIZE, slot)
            given = given + 1
        else:
            place: int = 0
            while place < size:
                store_ptr(words, given * C_POINTER_SIZE, ptr_add(first, place * C_POINTER_SIZE))
                given = given + 1
                place = place + 1
        index = index + 1
    keywords: int = 0
    index = 0
    while index < named:
        slot = load_ptr(sources, (count + index) * C_POINTER_SIZE)
        name = load_ptr(sources, (count + named + index) * C_POINTER_SIZE)
        if ptr_is_null(name) == 0:
            if given + keywords == _UNPACKED_VALUES or _unpacked_is_named(names, keywords, name) != 0:
                return 1
            store_ptr(words, (given + keywords) * C_POINTER_SIZE, slot)
            store_ptr(names, keywords * C_POINTER_SIZE, name)
            keywords = keywords + 1
        else:
            mapping = _unpacked_mapping(load_ptr(slot, 0))
            if ptr_is_null(mapping) != 0:
                return 1
            if given + keywords + load_i64(mapping, PYDICTOBJECT_ITEM_COUNT_OFFSET) > _UNPACKED_VALUES:
                return 1
            entry = load_ptr(mapping, PYDICTOBJECT_ENTRIES_OFFSET)
            left: int = load_i64(mapping, PYDICTOBJECT_ENTRIES_USED_OFFSET)
            # The names of one dict differ.
            others: int = keywords
            while left > 0:
                name = load_ptr(entry, DICTENTRY_KEY_OFFSET)
                if ptr_is_null(name) == 0:
                    if _unpacked_is_named(names, others, name) != 0:
                        return 1
                    first = ptr_add(held, owners * C_POINTER_SIZE)
                    store_ptr(first, 0, load_ptr(entry, DICTENTRY_VALUE_OFFSET))
                    store_ptr(first, C_POINTER_SIZE, name)
                    owners = owners + 2
                    store_ptr(words, (given + keywords) * C_POINTER_SIZE, first)
                    store_ptr(names, keywords * C_POINTER_SIZE, name)
                    keywords = keywords + 1
                entry = ptr_add(entry, DICTENTRY_SIZE)
                left = left - 1
        index = index + 1
    index = 0
    while index < keywords:
        store_ptr(words, (given + keywords + index) * C_POINTER_SIZE, load_ptr(names, index * C_POINTER_SIZE))
        index = index + 1
    if owners == 0:
        return _unpacked_vector(callable_slot, receiver_slot, words, given, keywords, result_slot)
    index = 0
    while index < owners:
        value = load_ptr(held, index * C_POINTER_SIZE)
        if is_tagged_int(value) == 0:
            py_incref(value)
        index = index + 1
    while index < _UNPACKED_HELD_WORDS:
        store_ptr(held, index * C_POINTER_SIZE, null())
        index = index + 1
    pcc_gc_frame_enter(global_addr("pcc_unpacked_held_map"), held)
    status: int = _unpacked_vector(callable_slot, receiver_slot, words, given, keywords, result_slot)
    _unpacked_release(held, owners, ptr_add(held, _UNPACKED_HELD * C_POINTER_SIZE), status)
    pcc_gc_frame_leave(held)
    return status


def _unpacked_vector(callable_slot, receiver_slot, words, given: int, keywords: int, result_slot) -> int:
    """The call whose values stand in slots that ``words`` points at."""
    if keywords > 0:
        return py_obj_call_keywords_borrowed_roots(
            callable_slot, receiver_slot, words, given + 256 * keywords, result_slot)
    if given > 0:
        return py_obj_call_vector_borrowed_roots(callable_slot, receiver_slot, words, given, result_slot, 0)
    if ptr_is_null(receiver_slot) == 0 and ptr_is_null(load_ptr(receiver_slot, 0)) == 0:
        return py_obj_call_loaded_method_owned_roots(callable_slot, receiver_slot, null(), 0, result_slot)
    return py_obj_call_value_roots(callable_slot, null(), 0, result_slot)


def _unpacked_built(callable_slot, receiver_slot, sources, count: int, named: int, stars: int, result_slot) -> int:
    """The call with a tuple of its positional values and a dict of its
    keywords. Each operand is iterated or merged in the order of Python, and
    then the callable binds them."""
    roots = stack_alloc(_UNPACKED_BUILT_WORDS * C_POINTER_SIZE)
    memset(roots, 0, _UNPACKED_BUILT_WORDS * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_unpacked_built_map"), roots)
    args = ptr_add(roots, _UNPACKED_ARGS * C_POINTER_SIZE)
    keywords = ptr_add(roots, _UNPACKED_KEYWORDS * C_POINTER_SIZE)
    sole: int = 1 if count == 1 and stars == 1 else 0
    makes: int = 1 if count == 0 and named != 0 and _unpacked_makes_dict(callable_slot) != 0 else 0
    status: int = 0
    if sole == 0 and makes == 0:
        status = _unpacked_build_args(roots, sources, count, stars)
    if status == 0:
        status = _unpacked_build_keywords(roots, load_ptr(callable_slot, 0), sources, count, named)
    if status == 0 and sole != 0:
        value = load_ptr(load_ptr(sources, 0), 0)
        kept = _unpacked_items(value, 0)
        if ptr_is_null(kept) != 0:
            kept = value
        status = -1
        if py_call_require_star_iterable(value) == 0:
            store_ptr(args, 0, py_tuple_loop_source(kept))
            if ptr_is_null(load_ptr(args, 0)) == 0:
                status = 0
    if status == 0 and makes != 0:
        status = py_call_validate_kwargs(load_ptr(keywords, 0))
        if status == 0:
            pcc_gc_store_root(result_slot, load_ptr(keywords, 0))
    elif status == 0:
        receiver = null()
        if ptr_is_null(receiver_slot) == 0:
            receiver = load_ptr(receiver_slot, 0)
        if ptr_is_null(receiver) != 0:
            if ptr_is_null(load_ptr(keywords, 0)) != 0:
                keywords = null()
            status = py_obj_call_slots(callable_slot, args, keywords, result_slot)
        else:
            status = _unpacked_publish(result_slot, py_obj_call_method_kwargs(
                load_ptr(callable_slot, 0), receiver, load_ptr(args, 0), load_ptr(keywords, 0)))
    if status != 0 and py_err_occurred() == 0:
        _require_result(null(), cstr("call"), cstr("call failed without an exception"))
    _unpacked_release(roots, _UNPACKED_ERROR, ptr_add(roots, _UNPACKED_ERROR * C_POINTER_SIZE), status)
    pcc_gc_frame_leave(roots)
    return status


def _unpacked_build_args(roots, sources, count: int, stars: int) -> int:
    args = ptr_add(roots, _UNPACKED_ARGS * C_POINTER_SIZE)
    if count == 0:
        store_ptr(args, 0, py_tuple_new(0))
        return 0 if ptr_is_null(load_ptr(args, 0)) == 0 else -1
    part = ptr_add(roots, _UNPACKED_PART * C_POINTER_SIZE)
    store_ptr(part, 0, py_list_new(0))
    if ptr_is_null(load_ptr(part, 0)) != 0:
        return -1
    index: int = 0
    while index < count:
        value = load_ptr(load_ptr(sources, index * C_POINTER_SIZE), 0)
        if (logical_shift_right_i64(stars, index) & 1) == 0:
            py_list_append(load_ptr(part, 0), value)
        elif py_call_require_star_iterable(value) == 0:
            py_list_extend(load_ptr(part, 0), value)
        if py_err_occurred() != 0:
            return -1
        index = index + 1
    store_ptr(args, 0, py_tuple_from_list(load_ptr(part, 0)))
    pcc_gc_store_root(part, null())
    return 0 if ptr_is_null(load_ptr(args, 0)) == 0 else -1


def _unpacked_build_keywords(roots, callable_obj, sources, count: int, named: int) -> int:
    """Merge the keyword operands one after the other into a new dict. Names
    that follow one another are one operand, for they differ."""
    keywords = ptr_add(roots, _UNPACKED_KEYWORDS * C_POINTER_SIZE)
    part = ptr_add(roots, _UNPACKED_PART * C_POINTER_SIZE)
    index: int = 0
    while index < named:
        name = load_ptr(sources, (count + named + index) * C_POINTER_SIZE)
        source = load_ptr(load_ptr(sources, (count + index) * C_POINTER_SIZE), 0)
        index = index + 1
        if ptr_is_null(name) == 0:
            if ptr_is_null(load_ptr(part, 0)) != 0:
                store_ptr(part, 0, py_dict_new())
                if ptr_is_null(load_ptr(part, 0)) != 0:
                    return -1
            py_dict_set(load_ptr(part, 0), name, source)
            if py_err_occurred() != 0:
                return -1
            if index < named and ptr_is_null(load_ptr(sources, (count + named + index) * C_POINTER_SIZE)) == 0:
                continue
            source = load_ptr(part, 0)
        merged = py_call_merge_kwargs_for_call(load_ptr(keywords, 0), source, callable_obj)
        if ptr_is_null(merged) != 0:
            return -1
        pcc_gc_store_root(part, null())
        pcc_gc_store_root(keywords, merged)
        py_decref(merged)
    return 0
