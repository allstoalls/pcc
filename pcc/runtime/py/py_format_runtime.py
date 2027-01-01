"""pcc-Python owner for object, numeric, and percent formatting ABIs.

This module builds text with pcc-owned buffers and the freestanding stdio
numeric formatter; it does not call back into ``snprintf``.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PY_FLAG_EXC_UNICODE_PAYLOAD,
    PY_FLAG_EXC_OS_PAYLOAD,
    PY_FLAG_EXC_ARGS_TUPLE,
    PYBYTESOBJECT_BYTE_LEN_OFFSET,
    PYBYTESOBJECT_DATA_OFFSET,
    PYCLASSOBJECT_NAME_OFFSET,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    PY_TYPE_BOOL,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_LIST,
    PY_TYPE_CLASS,
    PY_TYPE_COMPLEX,
    PY_TYPE_DICT,
    PY_TYPE_EXC,
    PY_TYPE_FLOAT,
    PY_TYPE_INSTANCE,
    PY_TYPE_INT,
    PY_TYPE_MEMORYVIEW,
    PY_TYPE_NONE,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
    PY_TYPE_USER_CLASS_START,
)

from pcc.extern import c_abi_export, c_abi_typed_export, c_double, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_load_i64,
    atomic_store_i64,
    call_i64_i64_ptr,
    cstr,
    define_global_ptr_null,
    define_global_i32,
    global_addr,
    memset,
    f64_bits,
    f64_signbit,
    free,
    global_load_ptr,
    int_to_ptr,
    is_tagged_int,
    load_f64,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    memcpy,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    realloc,
    stack_alloc,
    store_f64,
    store_i8,
    store_i32,
    store_i64,
    store_ptr,
    strlen,
    untag_int,
)


define_global_ptr_null("py_format_cpy_object_hook")

py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_raise_not_a_str = extern("py_raise_not_a_str", (c_ptr, c_ptr, c_ptr), c_ptr)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_runtime_error_if_unset = extern(
    "py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr
)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_memoryview_is_contiguous = extern("py_memoryview_is_contiguous", (c_ptr,), c_int64)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_exc_get_message = extern("py_exc_get_message", (c_ptr,), c_ptr)
py_exc_get_args = extern("py_exc_get_args", (c_ptr,), c_ptr)
py_exc_member_value = extern("py_exc_member_value", (c_ptr, c_ptr, c_int64), c_ptr)
py_exc_state = extern("py_exc_state", (c_ptr,), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
py_obj_special_state = extern("py_obj_special_state", (c_ptr, c_ptr), c_int64)
py_class_metaclass = extern("py_class_metaclass", (c_ptr,), c_ptr)
pcc_capi_is_type_object_value = extern("pcc_capi_is_type_object_value", (c_ptr,), c_int64)
py_instance_bind_method = extern("py_instance_bind_method", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_str = extern("py_obj_str", (c_ptr,), c_ptr)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_ascii = extern("py_obj_ascii", (c_ptr,), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_float_to_f64 = extern("py_float_to_f64", (c_ptr,), c_double)
pcc_capi_is_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,), c_int64)
PyMapping_Check = extern("PyMapping_Check", (c_ptr,), c_int32)
PyObject_CheckBuffer = extern("PyObject_CheckBuffer", (c_ptr,), c_int32)
PyBytes_FromObject = extern("PyBytes_FromObject", (c_ptr,), c_ptr)
PyNumber_Check = extern("PyNumber_Check", (c_ptr,), c_int32)
PyNumber_Index = extern("PyNumber_Index", (c_ptr,), c_ptr)
PyNumber_Long = extern("PyNumber_Long", (c_ptr,), c_ptr)
PyNumber_Float = extern("PyNumber_Float", (c_ptr,), c_ptr)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_user_special_dispatch = extern(
    "py_user_special_dispatch",
    (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64, c_ptr, c_ptr), c_ptr,
)
py_float_from_f64 = extern("py_float_from_f64", (c_double,), c_ptr)
py_bigint_to_double = extern("py_bigint_to_double", (c_ptr,), c_double)
py_int_value_i64 = extern("py_int_value_i64", (c_ptr,), c_int64)
py_int_to_i64 = extern("py_int_to_i64", (c_ptr, c_ptr), c_int64)
py_bigint_to_cstr = extern("py_bigint_to_cstr", (c_ptr,), c_ptr)
py_bigint_to_base_cstr = extern("py_bigint_to_base_cstr", (c_ptr, c_int32, c_int32), c_ptr)
py_chr_from_i64 = extern("py_chr_from_i64", (c_int64,), c_ptr)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_bytes_len = extern("py_bytes_len", (c_ptr,), c_int64)
py_exc_new_with_value = extern("py_exc_new_with_value", (c_int64, c_ptr), c_ptr)
py_int_from_f64_exact = extern("py_int_from_f64_exact", (c_double,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_payload = extern("py_str_payload", (c_ptr,), c_ptr)
py_number_payload = extern("py_number_payload", (c_ptr,), c_ptr)
py_obj_special_present = extern("py_obj_special_present", (c_ptr, c_ptr), c_int64)
py_obj_getitem = extern("py_obj_getitem", (c_ptr, c_ptr), c_ptr)
py_str_exact_copy = extern("py_str_exact_copy", (c_ptr,), c_ptr)
py_str_check = extern("py_str_check", (c_ptr,), c_int64)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_isprintable = extern("py_str_isprintable", (c_ptr,), c_int64)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_str_concat = extern("py_str_concat", (c_ptr, c_ptr), c_ptr)
py_str_decimal_text = extern("py_str_decimal_text", (c_ptr,), c_ptr)
py_bytes_data_ptr = extern("py_bytes_data_ptr", (c_ptr,), c_ptr)
py_bytes_len = extern("py_bytes_len", (c_ptr,), c_int64)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_bytearray_from_obj = extern("py_bytearray_from_obj", (c_ptr,), c_ptr)
py_bytearray_payload = extern("py_bytearray_payload", (c_ptr,), c_ptr)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_func_call = extern("py_func_call", (c_ptr, c_ptr), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_stdio_format_float_raw = extern(
    "pcc_stdio_format_float_raw",
    (c_ptr, c_double, c_int64, c_int64, c_int64, c_int64, c_int64),
    c_int64,
)
pcc_stdio_float_raw_capacity = extern(
    "pcc_stdio_float_raw_capacity", (c_int64,), c_int64
)
pcc_stdio_float_exact_digits = extern(
    "pcc_stdio_float_exact_digits", (c_int64, c_ptr, c_ptr), c_int64
)
pcc_stdio_float_round_digits = extern(
    "pcc_stdio_float_round_digits", (c_ptr, c_int64, c_ptr, c_int64), c_int64
)
pcc_numeric_shortest_f64 = extern(
    "pcc_numeric_shortest_f64", (c_int64, c_ptr), c_int64
)
strtod_c = extern("strtod", (c_ptr, c_ptr), c_double)
pow_c = extern("pow", (c_double, c_double), c_double)
hypot_c = extern("hypot", (c_double, c_double), c_double)


def _type_of(obj) -> int:
    if is_tagged_int(obj) != 0:
        return PY_TYPE_INT
    if ptr_is_null(obj) != 0:
        return -1
    return load_i32(obj, 8)


def _format_require_result(result, helper_name, message):
    if ptr_is_null(result) != 0:
        py_runtime_error_if_unset(helper_name, message)
    return result


def _buffer_new(capacity: int):
    if capacity < 64:
        capacity = 64
    state = malloc(24)
    if ptr_is_null(state) != 0:
        return null()
    data = malloc(capacity + 1)
    if ptr_is_null(data) != 0:
        free(state)
        return null()
    store_ptr(state, 0, data)
    store_i64(state, 8, 0)
    store_i64(state, 16, capacity)
    store_i8(data, 0, 0)
    return state


# A buffer in a caller's frame keeps its first bytes behind its three words. No
# malloc of the three words ends there, so the address tells the two apart.
_BUFFER_INLINE = 24


def _buffer_begin(state, size: int) -> None:
    """Make an empty buffer of the ``size`` bytes at ``state``, which the
    caller has on its stack and ends with _buffer_end."""
    data = ptr_add(state, _BUFFER_INLINE)
    store_ptr(state, 0, data)
    store_i64(state, 8, 0)
    store_i64(state, 16, size - _BUFFER_INLINE - 1)
    store_i8(data, 0, 0)


def _buffer_end(state) -> None:
    data = load_ptr(state, 0)
    if ptr_eq(data, ptr_add(state, _BUFFER_INLINE)) == 0:
        free(data)


def _buffer_free(state) -> None:
    if ptr_is_null(state) != 0:
        return
    data = load_ptr(state, 0)
    if ptr_is_null(data) == 0:
        free(data)
    free(state)


def _buffer_reserve(state, extra: int) -> int:
    if ptr_is_null(state) != 0 or extra < 0:
        return -1
    length: int = load_i64(state, 8)
    capacity: int = load_i64(state, 16)
    need: int = length + extra
    if need <= capacity:
        return 0
    next_capacity: int = capacity
    if next_capacity < 64:
        next_capacity = 64
    while next_capacity < need:
        if next_capacity > 4611686018427387903:
            return -1
        next_capacity = next_capacity * 2
    held = load_ptr(state, 0)
    if ptr_eq(held, ptr_add(state, _BUFFER_INLINE)) != 0:
        data = malloc(next_capacity + 1)
        if ptr_is_null(data) == 0:
            memcpy(data, held, length + 1)
    else:
        data = realloc(held, next_capacity + 1)
    if ptr_is_null(data) != 0:
        return -1
    store_ptr(state, 0, data)
    store_i64(state, 16, next_capacity)
    return 0


def _buffer_append(state, source, count: int) -> int:
    if count <= 0:
        return 0
    if ptr_is_null(source) != 0 or _buffer_reserve(state, count) != 0:
        return -1
    data = load_ptr(state, 0)
    length: int = load_i64(state, 8)
    if count > 8:
        memcpy(ptr_add(data, length), source, count)
    else:
        i: int = 0
        while i < count:
            store_i8(data, length + i, load_i8(source, i))
            i = i + 1
    length = length + count
    store_i64(state, 8, length)
    store_i8(data, length, 0)
    return 0


def _buffer_char(state, value: int) -> int:
    if _buffer_reserve(state, 1) != 0:
        return -1
    data = load_ptr(state, 0)
    length: int = load_i64(state, 8)
    store_i8(data, length, value)
    store_i64(state, 8, length + 1)
    store_i8(data, length + 1, 0)
    return 0


def _buffer_repeat(state, value: int, count: int) -> int:
    if count <= 0:
        return 0
    if _buffer_reserve(state, count) != 0:
        return -1
    data = load_ptr(state, 0)
    length: int = load_i64(state, 8)
    i: int = 0
    while i < count:
        store_i8(data, length + i, value)
        i = i + 1
    store_i64(state, 8, length + count)
    store_i8(data, length + count, 0)
    return 0


def _buffer_string(state):
    if ptr_is_null(state) != 0:
        return null()
    return py_str_new(load_ptr(state, 0), load_i64(state, 8))


def _buffer_bytes(state):
    if ptr_is_null(state) != 0:
        return null()
    return py_bytes_new(load_ptr(state, 0), load_i64(state, 8))


def _append_pystr(state, value) -> int:
    if ptr_is_null(value) != 0 or _type_of(value) != PY_TYPE_STR:
        return -1
    return _buffer_append(state, py_str_utf8(value), py_str_byte_len(value))


def _complex_real(value) -> float:
    if ptr_is_null(value) != 0:
        return 0.0
    if is_tagged_int(value) != 0:
        return float(untag_int(value))
    tag: int = load_i32(value, 8)
    if tag == PY_TYPE_COMPLEX or tag == PY_TYPE_FLOAT:
        return load_f64(value, 16)
    if tag == PY_TYPE_INT:
        return py_bigint_to_double(value)
    if tag == PY_TYPE_BOOL:
        if ptr_eq(value, global_load_ptr("py_True")) != 0:
            return 1.0
    return 0.0


def _complex_imag(value) -> float:
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return 0.0
    if load_i32(value, 8) == PY_TYPE_COMPLEX:
        return load_f64(value, 24)
    return 0.0


@c_abi_export("py_format_try_cpy_object_into_fd")
def py_format_try_cpy_object_into_fd(fd: int, obj, tag: int) -> int:
    hook = global_load_ptr("py_format_cpy_object_hook")
    if ptr_is_null(hook) != 0 or ptr_is_null(obj) != 0:
        return 0
    if tag >= PY_TYPE_NONE and tag <= 1023:
        return 0
    return call_i64_i64_ptr(hook, fd, obj)


def _float_text_has_underscore(text) -> int:
    index: int = 0
    ch: int = load_i8(text, 0)
    while ch != 0:
        if ch == 95:
            return 1
        index = index + 1
        ch = load_i8(text, index)
    return 0


def _float_is_digit(ch: int) -> int:
    if ch >= 48 and ch <= 57:
        return 1
    return 0


def _float_text_without_underscores(text):
    """A malloc'd copy without PEP 515 underscores, or NULL when one is not
    between two digits (or the copy cannot be allocated)."""
    length: int = 0
    while load_i8(text, length) != 0:
        length = length + 1
    copy = malloc(length + 1)
    if ptr_is_null(copy) != 0:
        py_raise_owned(py_exc_new(7, cstr("float text conversion allocation failed")))
        return null()
    count: int = 0
    index: int = 0
    valid: int = 1
    while index < length and valid != 0:
        ch: int = load_i8(text, index)
        if ch == 95:
            if (index == 0 or _float_is_digit(load_i8(text, index - 1)) == 0
                    or _float_is_digit(load_i8(text, index + 1)) == 0):
                valid = 0
        else:
            store_i8(copy, count, ch)
            count = count + 1
        index = index + 1
    if valid == 0:
        free(copy)
        return null()
    store_i8(copy, count, 0)
    return copy


def _raise_float_text(value) -> None:
    """ValueError ``could not convert string to float: <repr>``."""
    shown = py_obj_repr(value)
    if ptr_is_null(shown) != 0:
        return
    prefix = py_str_new(cstr("could not convert string to float: "), 35)
    message = py_str_concat(prefix, shown)
    py_decref(prefix)
    py_decref(shown)
    if ptr_is_null(message) != 0:
        return
    py_raise_owned(py_exc_new(2, py_str_utf8(message)))
    py_decref(message)


def _float_from_text(value, source) -> float:
    """Parse the str ``source``; ``value`` is the object an error names."""
    text = py_str_utf8(source)
    size: int = py_str_byte_len(source)
    at: int = 0
    while at < size and (load_i8(text, at) & 128) == 0:
        at = at + 1
    if at < size:
        plain = py_str_decimal_text(source)
        if ptr_is_null(plain) != 0:
            return 0.0
        number: float = _float_from_text(value, plain)
        py_decref(plain)
        return number
    limit = ptr_add(text, size)
    while (
        load_i8(text, 0) == 32
        or load_i8(text, 0) == 9
        or load_i8(text, 0) == 10
        or load_i8(text, 0) == 13
        or load_i8(text, 0) == 11
        or load_i8(text, 0) == 12
    ):
        text = ptr_add(text, 1)
    # PEP 515: one underscore between two digits. Parse a copy
    # without them; any other underscore is a ValueError.
    scratch = null()
    if _float_text_has_underscore(text) != 0:
        scratch = _float_text_without_underscores(text)
        if ptr_is_null(scratch) != 0:
            if py_err_occurred() == 0:
                _raise_float_text(value)
            return 0.0
        text = scratch
    # C's strtod also reads hexadecimal, which float() does not.
    digits: int = 0
    if load_i8(text, 0) == 43 or load_i8(text, 0) == 45:
        digits = 1
    if load_i8(text, digits) == 48 and (load_i8(text, digits + 1) | 32) == 120:
        if ptr_is_null(scratch) == 0:
            free(scratch)
        _raise_float_text(value)
        return 0.0
    end_slot = stack_alloc(8)
    store_ptr(end_slot, 0, null())
    parsed: float = strtod_c(text, end_slot)
    end = load_ptr(end_slot, 0)
    if ptr_eq(end, text) != 0:
        if ptr_is_null(scratch) == 0:
            free(scratch)
        _raise_float_text(value)
        return 0.0
    while (
        load_i8(end, 0) == 32
        or load_i8(end, 0) == 9
        or load_i8(end, 0) == 10
        or load_i8(end, 0) == 13
        or load_i8(end, 0) == 11
        or load_i8(end, 0) == 12
    ):
        end = ptr_add(end, 1)
    # A NUL inside the text is no digit.
    trailing: int = load_i8(end, 0)
    if ptr_is_null(scratch) == 0:
        free(scratch)
    elif trailing == 0 and ptr_eq(end, limit) == 0:
        trailing = 1
    if trailing != 0:
        _raise_float_text(value)
        return 0.0
    return parsed


@c_abi_export("py_float_text_value")
def py_float_text_value(value, handled) -> float:
    """float() of text: a str, a bytes-like object or an instance of a str or
    bytes subclass. Clears ``*handled`` for any other object."""
    store_i64(handled, 0, 1)
    text = py_str_payload(value)
    if ptr_is_null(text) == 0:
        return _float_from_text(value, text)
    tag: int = _type_of(value)
    data = py_bytes_payload(value)
    if tag == PY_TYPE_BYTES:
        data = value
    copy = null()
    if ptr_is_null(data) == 0:
        copy = py_str_new(py_bytes_data_ptr(data), py_bytes_len(data))
    elif tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_MEMORYVIEW:
        exact = null()
        if tag == PY_TYPE_BYTEARRAY or py_memoryview_is_contiguous(value) != 0:
            exact = py_bytes_from_obj(value)
        if ptr_is_null(exact) != 0:
            # A released view or one with gaps gives no buffer: CPython then
            # reports the type only.
            py_clear_exception()
            store_i64(handled, 0, 0)
            return 0.0
        copy = py_str_new(py_bytes_data_ptr(exact), py_bytes_len(exact))
        py_decref(exact)
    else:
        store_i64(handled, 0, 0)
        return 0.0
    if ptr_is_null(copy) != 0:
        return 0.0
    parsed: float = _float_from_text(value, copy)
    py_decref(copy)
    return parsed


@c_abi_export("py_float_value_of")
def py_float_value_of(value) -> float:
    if ptr_is_null(value) == 0 and is_tagged_int(value) == 0:
        if load_i32(value, 8) == PY_TYPE_STR:
            return _float_from_text(value, value)
    tag: int = _type_of(value)
    if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL:
        # float(10**400) raises OverflowError, as PyLong_AsDouble does.
        return _int_to_double(value)
    if tag == PY_TYPE_FLOAT:
        return py_float_to_f64(value)
    if pcc_capi_is_cext_type_tag(tag) != 0:
        number = PyNumber_Float(value)
        if ptr_is_null(number) != 0:
            return 0.0
        converted: float = py_float_to_f64(number)
        py_decref(number)
        return converted
    scalar = stack_alloc(8)
    handled = stack_alloc(8)
    store_i64(scalar, 0, 0)
    store_i64(handled, 0, 0)
    py_user_special_dispatch(
        value, cstr("__float__"), null(), null(), 0, 8, scalar, handled,
    )
    if py_err_occurred() != 0:
        return 0.0
    if load_i64(handled, 0) == 0:
        parsed: float = py_float_text_value(value, handled)
        if load_i64(handled, 0) != 0:
            return parsed
        py_raise_type_named_error(
            cstr("float() argument must be a string or a real number, not '"), value, cstr("'"),
        )
        return 0.0
    return load_f64(scalar, 0)


@c_abi_export("py_raise_value_error_float")
def py_raise_value_error_float(prefix, value: float):
    """Raise ValueError ``<prefix><repr(value)>`` and return NULL.

    math.sqrt's domain error reads ``expected a nonnegative input, got -2.5``.
    """
    boxed = py_float_from_f64(value)
    if ptr_is_null(boxed) != 0:
        return null()
    shown = py_float_repr_shortest(boxed)
    py_decref(boxed)
    if ptr_is_null(shown) != 0:
        return null()
    prefix_length: int = strlen(prefix)
    length: int = py_str_byte_len(shown)
    message = malloc(prefix_length + length + 1)
    if ptr_is_null(message) != 0:
        py_decref(shown)
        py_raise_owned(py_exc_new(2, prefix))
        return null()
    index: int = 0
    while index < prefix_length:
        store_i8(message, index, load_i8(prefix, index))
        index = index + 1
    text = py_str_utf8(shown)
    index = 0
    while index < length:
        store_i8(message, prefix_length + index, load_i8(text, index))
        index = index + 1
    store_i8(message, prefix_length + length, 0)
    py_decref(shown)
    py_raise_owned(py_exc_new(2, message))
    free(message)
    return null()


@c_abi_export("pcc_float_round_fixed_f64")
def pcc_float_round_fixed_f64(value: float, ndigits: int) -> float:
    """CPython's float.__round__ for an integer ``ndigits`` (floatobject.c).

    NaN and the infinities round to themselves. Above NDIGITS_MAX (323) the
    value is returned and below NDIGITS_MIN (-308) a zero of its sign.
    Otherwise double_round: _Py_dg_dtoa mode 3 rounds the exact binary value
    half to even at 10**-ndigits and the digits are read back correctly
    rounded. A finite value rounding past the double range comes back
    infinite; the caller raises "rounded value too large to represent".
    """
    if value != value:
        return value
    if value != 0.0 and value == value * 2.0:
        return value
    if ndigits > 323:
        return value
    if ndigits < -308:
        return 0.0 * value
    negative: int = f64_signbit(value)
    absolute: float = value
    if negative != 0:
        absolute = 0.0 - value
    digits = stack_alloc(800)
    meta = stack_alloc(8)
    count: int = _float_dtoa(absolute, 3, ndigits, digits, meta)
    # double_round's "%s0%se%d": the sign, a leading 0, the digits and the
    # exponent decpt - count.
    text = stack_alloc(840)
    position: int = 0
    if negative != 0:
        store_i8(text, position, 45)
        position = position + 1
    store_i8(text, position, 48)
    position = position + 1
    index: int = 0
    while index < count:
        store_i8(text, position, load_i8(digits, index))
        position = position + 1
        index = index + 1
    store_i8(text, position, 101)
    position = position + 1
    exponent: int = load_i64(meta, 0) - count
    if exponent < 0:
        store_i8(text, position, 45)
        position = position + 1
        exponent = 0 - exponent
    scale: int = 1
    while scale * 10 <= exponent:
        scale = scale * 10
    while scale > 0:
        store_i8(text, position, 48 + (exponent // scale) % 10)
        position = position + 1
        scale = scale // 10
    store_i8(text, position, 0)
    return strtod_c(text, null())


@c_abi_export("py_complex_sub")
def py_complex_sub(left, right):
    return py_complex_new(
        _complex_real(left) - _complex_real(right),
        _complex_imag(left) - _complex_imag(right),
    )


@c_abi_export("py_complex_mul")
def py_complex_mul(left, right):
    ar: float = _complex_real(left)
    ai: float = _complex_imag(left)
    br: float = _complex_real(right)
    bi: float = _complex_imag(right)
    return py_complex_new(ar * br - ai * bi, ar * bi + ai * br)


@c_abi_export("py_complex_div")
def py_complex_div(left, right):
    ar: float = _complex_real(left)
    ai: float = _complex_imag(left)
    br: float = _complex_real(right)
    bi: float = _complex_imag(right)
    denominator: float = br * br + bi * bi
    if denominator == 0.0:
        error = py_exc_new(9, cstr("division by zero"))
        py_raise(error)
        if ptr_is_null(error) == 0:
            py_decref(error)
        return null()
    return py_complex_new(
        (ar * br + ai * bi) / denominator,
        (ai * br - ar * bi) / denominator,
    )


@c_abi_export("py_complex_neg")
def py_complex_neg(value):
    # Negation flips each part's sign bit: -0j is (-0-0j). 0.0 - x would
    # turn a zero part into +0.0.
    real: float = _complex_real(value)
    imag: float = _complex_imag(value)
    return py_complex_new(-real, -imag)


@c_abi_export("py_complex_conjugate")
def py_complex_conjugate(value):
    # (0j).conjugate() is -0j: the imaginary sign bit flips.
    imag: float = _complex_imag(value)
    return py_complex_new(_complex_real(value), -imag)


@c_abi_export("py_complex_abs")
def py_complex_abs(value):
    """abs(z) as CPython's complex_abs: hypot of the parts, with C99's
    infinity even beside a NaN, and OverflowError when finite parts give
    an infinite magnitude (NEW, or NULL with the error set)."""
    real: float = _complex_real(value)
    imag: float = _complex_imag(value)
    result: float = hypot_c(real, imag)
    finite: int = 1
    if real != real or imag != imag:
        finite = 0
    elif real - real != 0.0 or imag - imag != 0.0:
        finite = 0
    if finite != 0 and result - result != 0.0:
        py_raise_owned(py_exc_new(15, cstr("absolute value too large")))
        return null()
    return py_float_from_f64(result)


py_complex_new = extern("py_complex_new", (c_double, c_double), c_ptr)


# complex() construction, as CPython's complex_new_impl. Each operand is
# read into an f64 pair of this scratch layout.
_COMPLEX_REAL_RE = 0
_COMPLEX_REAL_IM = 8
_COMPLEX_IMAG_RE = 16
_COMPLEX_IMAG_IM = 24
_COMPLEX_PARTS_BYTES = 32
# _complex_part: a real number, a complex (whose imaginary part takes part in
# the combination), or no number at all.
_COMPLEX_PART_REAL = 1
_COMPLEX_PART_COMPLEX = 2


def _complex_space(ch: int) -> int:
    if ch == 32 or (ch >= 9 and ch <= 13):
        return 1
    return 0


def _complex_skip_space(text):
    while _complex_space(load_i8(text, 0)) != 0:
        text = ptr_add(text, 1)
    return text


def _complex_text_float(text, end_slot) -> float:
    """One float token at ``text``, its end stored in ``end_slot`` (``text``
    itself when there is none). CPython's float parser takes neither a
    hexadecimal float nor a ``nan(...)`` payload, which strtod accepts."""
    store_ptr(end_slot, 0, text)
    at: int = 0
    first: int = load_i8(text, 0)
    if first == 43 or first == 45:
        at = 1
    lead: int = load_i8(text, at)
    if lead == 48 and (load_i8(text, at + 1) == 120 or load_i8(text, at + 1) == 88):
        return 0.0
    value: float = strtod_c(text, end_slot)
    if (lead == 110 or lead == 78) and ptr_eq(load_ptr(end_slot, 0), text) == 0:
        store_ptr(end_slot, 0, ptr_add(text, at + 3))
    return value


def _complex_parse_text(text, parts) -> int:
    """complex_from_string_inner: 1 with the parts stored, 0 when malformed.

    Forms: <float>, <float>j, <float><signed-float>j, <float><sign>j,
    <sign>j and j, optionally parenthesised and surrounded by whitespace.
    """
    end_slot = stack_alloc(C_POINTER_SIZE)
    at = _complex_skip_space(text)
    bracket: int = 0
    if load_i8(at, 0) == 40:
        bracket = 1
        at = _complex_skip_space(ptr_add(at, 1))
    real: float = 0.0
    imag: float = 0.0
    number: float = _complex_text_float(at, end_slot)
    end = load_ptr(end_slot, 0)
    ch: int = 0
    if ptr_eq(end, at) == 0:
        at = end
        ch = load_i8(at, 0)
        if ch == 43 or ch == 45:
            real = number
            number = _complex_text_float(at, end_slot)
            end = load_ptr(end_slot, 0)
            if ptr_eq(end, at) == 0:
                imag = number
                at = end
            else:
                imag = 1.0 if ch == 43 else -1.0
                at = ptr_add(at, 1)
            ch = load_i8(at, 0)
            if ch != 106 and ch != 74:
                return 0
            at = ptr_add(at, 1)
        elif ch == 106 or ch == 74:
            imag = number
            at = ptr_add(at, 1)
        else:
            real = number
    else:
        ch = load_i8(at, 0)
        imag = 1.0
        if ch == 43 or ch == 45:
            if ch == 45:
                imag = -1.0
            at = ptr_add(at, 1)
        ch = load_i8(at, 0)
        if ch != 106 and ch != 74:
            return 0
        at = ptr_add(at, 1)
    at = _complex_skip_space(at)
    if bracket != 0:
        if load_i8(at, 0) != 41:
            return 0
        at = _complex_skip_space(ptr_add(at, 1))
    if load_i8(at, 0) != 0:
        return 0
    store_f64(parts, _COMPLEX_REAL_RE, real)
    store_f64(parts, _COMPLEX_IMAG_RE, imag)
    return 1


def _complex_append_type_name(message, at: int, value) -> int:
    name = py_obj_type_name(value)
    if ptr_is_null(name) == 0:
        text = py_str_utf8(name)
        count: int = py_str_byte_len(name)
        if count > 100:
            count = 100
        index: int = 0
        while index < count:
            store_i8(message, at, load_i8(text, index))
            at = at + 1
            index = index + 1
        py_decref(name)
    return at


def _complex_type_error(prefix, value) -> None:
    """TypeError: ``prefix`` followed by ``value``'s type name."""
    message = stack_alloc(200)
    at: int = 0
    while load_i8(prefix, at) != 0:
        store_i8(message, at, load_i8(prefix, at))
        at = at + 1
    at = _complex_append_type_name(message, at, value)
    store_i8(message, at, 0)
    py_raise_owned(py_exc_new(3, message))


def _complex_text_error(value, malformed: int) -> None:
    """complex(str)'s ValueError: "complex() arg is a malformed string", or
    for a misplaced PEP 515 underscore "could not convert string to complex:
    <repr>"."""
    if malformed != 0:
        py_raise_owned(py_exc_new(2, cstr("complex() arg is a malformed string")))
        return
    shown = py_obj_repr(value)
    if ptr_is_null(shown) != 0:
        return
    prefix = cstr("could not convert string to complex: ")
    prefix_length: int = strlen(prefix)
    length: int = py_str_byte_len(shown)
    message = malloc(prefix_length + length + 1)
    if ptr_is_null(message) != 0:
        py_decref(shown)
        py_raise_owned(py_exc_new(19, cstr("cannot allocate complex() error message")))
        return
    index: int = 0
    while index < prefix_length:
        store_i8(message, index, load_i8(prefix, index))
        index = index + 1
    text = py_str_utf8(shown)
    index = 0
    while index < length:
        store_i8(message, prefix_length + index, load_i8(text, index))
        index = index + 1
    store_i8(message, prefix_length + length, 0)
    py_decref(shown)
    py_raise_owned(py_exc_new(2, message))
    free(message)


def _complex_from_text(value, source):
    """complex() of the str ``source``: a NEW complex, or NULL with ValueError
    raised; ``value`` is the object an error names."""
    text = py_str_utf8(source)
    if strlen(text) != py_str_byte_len(source):
        _complex_text_error(value, 1)
        return null()
    scratch = null()
    if _float_text_has_underscore(text) != 0:
        scratch = _float_text_without_underscores(text)
        if ptr_is_null(scratch) != 0:
            if py_err_occurred() == 0:
                _complex_text_error(value, 0)
            return null()
        text = scratch
    parts = stack_alloc(_COMPLEX_PARTS_BYTES)
    parsed: int = _complex_parse_text(text, parts)
    if ptr_is_null(scratch) == 0:
        free(scratch)
    if parsed == 0:
        _complex_text_error(value, 1)
        return null()
    return py_complex_new(load_f64(parts, _COMPLEX_REAL_RE), load_f64(parts, _COMPLEX_IMAG_RE))


pcc_capi_builtin_value = extern("pcc_capi_builtin_value", (c_ptr,), c_ptr)


@c_abi_export("py_complex_special")
def py_complex_special(value):
    """``value.__complex__()``: a NEW complex, or NULL -- with the exception
    set on failure, without one when the type defines no __complex__."""
    scalar = stack_alloc(8)
    handled = stack_alloc(8)
    store_i64(scalar, 0, 0)
    store_i64(handled, 0, 0)
    result = py_user_special_dispatch(
        value, cstr("__complex__"), null(), null(), 0, 0, scalar, handled,
    )
    if py_err_occurred() != 0:
        if ptr_is_null(result) == 0:
            py_decref(result)
        return null()
    if load_i64(handled, 0) == 0:
        return null()
    if ptr_is_null(result) != 0:
        py_runtime_error_if_unset(
            cstr("__complex__"), cstr("__complex__ returned NULL without an exception"),
        )
        return null()
    if is_tagged_int(result) == 0 and load_i32(result, 8) == PY_TYPE_COMPLEX:
        return result
    # CPython: "Bad.__complex__() must return a complex, not int". The
    # result's type name is copied out before the result is released.
    message = stack_alloc(260)
    at: int = 0
    result_name = py_obj_type_name(result)
    py_decref(result)
    at = _complex_append_type_name(message, at, value)
    suffix = cstr(".__complex__() must return a complex, not ")
    index: int = 0
    while load_i8(suffix, index) != 0:
        store_i8(message, at, load_i8(suffix, index))
        at = at + 1
        index = index + 1
    if ptr_is_null(result_name) == 0:
        text = py_str_utf8(result_name)
        count: int = py_str_byte_len(result_name)
        if count > 100:
            count = 100
        index = 0
        while index < count:
            store_i8(message, at, load_i8(text, index))
            at = at + 1
            index = index + 1
        py_decref(result_name)
    store_i8(message, at, 0)
    py_raise_owned(py_exc_new(3, message))
    return null()


def _complex_part(value, parts, offset: int, special: int) -> int:
    """Read one complex() operand into the f64 pair at ``offset``.

    _COMPLEX_PART_REAL or _COMPLEX_PART_COMPLEX, 0 when ``value`` is no
    number (nothing raised), -1 with the exception set. ``special`` admits
    __complex__, which CPython consults for the first operand only; a str
    is never a number here.
    """
    store_f64(parts, offset, 0.0)
    store_f64(parts, offset + 8, 0.0)
    tag: int = _type_of(value)
    if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL:
        number: float = _int_to_double(value)
        if py_err_occurred() != 0:
            return -1
        store_f64(parts, offset, number)
        return _COMPLEX_PART_REAL
    if tag == PY_TYPE_FLOAT:
        store_f64(parts, offset, load_f64(value, 16))
        return _COMPLEX_PART_REAL
    if tag == PY_TYPE_COMPLEX:
        store_f64(parts, offset, load_f64(value, 16))
        store_f64(parts, offset + 8, load_f64(value, 24))
        return _COMPLEX_PART_COMPLEX
    if ptr_is_null(py_str_payload(value)) == 0:
        return 0
    if special != 0:
        converted = py_complex_special(value)
        if ptr_is_null(converted) == 0:
            store_f64(parts, offset, load_f64(converted, 16))
            store_f64(parts, offset + 8, load_f64(converted, 24))
            py_decref(converted)
            return _COMPLEX_PART_COMPLEX
        if py_err_occurred() != 0:
            return -1
    # An instance of a C type below float or complex.
    held = pcc_capi_builtin_value(value)
    if ptr_eq(held, value) == 0:
        kind: int = _complex_part(held, parts, offset, 0)
        if is_tagged_int(held) == 0:
            py_decref(held)
        return kind
    if is_tagged_int(held) == 0:
        py_decref(held)
    scalar = stack_alloc(8)
    handled = stack_alloc(8)
    store_i64(scalar, 0, 0)
    store_i64(handled, 0, 0)
    # Conversion 8: __float__, falling back to __index__, into an f64.
    py_user_special_dispatch(value, cstr("__float__"), null(), null(), 0, 8, scalar, handled)
    if py_err_occurred() != 0:
        return -1
    if load_i64(handled, 0) == 0:
        return 0
    store_f64(parts, offset, load_f64(scalar, 0))
    return _COMPLEX_PART_REAL


@c_abi_export("py_complex_from_object")
def py_complex_from_object(value):
    """complex(x): a NEW complex, or NULL with the exception set. A NULL
    ``value`` is the omitted argument."""
    if ptr_is_null(value) != 0:
        return py_complex_new(0.0, 0.0)
    tag: int = _type_of(value)
    if tag == PY_TYPE_COMPLEX:
        py_incref(value)
        return value
    text = py_str_payload(value)
    if ptr_is_null(text) == 0:
        return _complex_from_text(value, text)
    parts = stack_alloc(_COMPLEX_PARTS_BYTES)
    status: int = _complex_part(value, parts, _COMPLEX_REAL_RE, 1)
    if status < 0:
        return null()
    if status == 0:
        _complex_type_error(cstr("complex() argument must be a string or a number, not "), value)
        return null()
    return py_complex_new(load_f64(parts, _COMPLEX_REAL_RE), load_f64(parts, _COMPLEX_REAL_IM))


@c_abi_export("py_complex_from_parts")
def py_complex_from_parts(real, imag):
    """complex(real, imag) = real + imag*1j, where either part may itself be
    complex. A NULL ``real`` is the omitted 0; a NULL ``imag`` is the
    one-argument form."""
    if ptr_is_null(imag) != 0:
        return py_complex_from_object(real)
    parts = stack_alloc(_COMPLEX_PARTS_BYTES)
    store_f64(parts, _COMPLEX_REAL_RE, 0.0)
    store_f64(parts, _COMPLEX_REAL_IM, 0.0)
    real_kind: int = _COMPLEX_PART_REAL
    if ptr_is_null(real) == 0:
        real_kind = _complex_part(real, parts, _COMPLEX_REAL_RE, 1)
    if real_kind < 0:
        return null()
    if real_kind == 0:
        _complex_type_error(cstr("complex() argument 'real' must be a real number, not "), real)
        return null()
    imag_kind: int = _complex_part(imag, parts, _COMPLEX_IMAG_RE, 0)
    if imag_kind < 0:
        return null()
    if imag_kind == 0:
        _complex_type_error(cstr("complex() argument 'imag' must be a real number, not "), imag)
        return null()
    # Only a complex part contributes its imaginary component, so a real
    # -0.0 imaginary operand keeps its sign.
    result_real: float = load_f64(parts, _COMPLEX_REAL_RE)
    result_imag: float = load_f64(parts, _COMPLEX_IMAG_RE)
    if imag_kind == _COMPLEX_PART_COMPLEX:
        result_real = result_real - load_f64(parts, _COMPLEX_IMAG_IM)
    if real_kind == _COMPLEX_PART_COMPLEX:
        result_imag = result_imag + load_f64(parts, _COMPLEX_REAL_IM)
    return py_complex_new(result_real, result_imag)


def _pow10_i64(exponent: int) -> int:
    """A bounded power of ten used only for at most 17 repr digits."""
    result: int = 1
    while exponent > 0:
        result = result * 10
        exponent = exponent - 1
    return result


def _write_exact_digits(output, position: int, digits: int, count: int) -> int:
    """Write exactly ``count`` decimal digits, including leading zeroes."""
    end: int = position + count
    cursor: int = end
    while cursor > position:
        cursor = cursor - 1
        store_i8(output, cursor, 48 + (digits % 10))
        digits = digits // 10
    return end


def _write_exact_exponent(output, position: int, exponent: int) -> int:
    store_i8(output, position, 101)
    position = position + 1
    if exponent < 0:
        store_i8(output, position, 45)
        exponent = 0 - exponent
    else:
        store_i8(output, position, 43)
    position = position + 1
    if exponent >= 100:
        return _write_exact_digits(output, position, exponent, 3)
    return _write_exact_digits(output, position, exponent, 2)


def _write_exact_scientific(
    output,
    negative: int,
    digits: int,
    significant: int,
    exponent: int,
) -> int:
    position: int = 0
    if negative != 0:
        store_i8(output, position, 45)
        position = position + 1
    divisor: int = _pow10_i64(significant - 1)
    store_i8(output, position, 48 + (digits // divisor))
    position = position + 1
    if significant > 1:
        store_i8(output, position, 46)
        position = position + 1
        position = _write_exact_digits(
            output,
            position,
            digits % divisor,
            significant - 1,
        )
    position = _write_exact_exponent(output, position, exponent)
    store_i8(output, position, 0)
    return position


def _write_exact_float_text(
    output,
    negative: int,
    digits: int,
    significant: int,
    exponent: int,
) -> int:
    if exponent < -4 or exponent >= 16:
        return _write_exact_scientific(
            output,
            negative,
            digits,
            significant,
            exponent,
        )

    position: int = 0
    if negative != 0:
        store_i8(output, position, 45)
        position = position + 1
    integer_count: int = exponent + 1
    if integer_count <= 0:
        store_i8(output, position, 48)
        store_i8(output, position + 1, 46)
        position = position + 2
        zeroes: int = 0 - integer_count
        while zeroes > 0:
            store_i8(output, position, 48)
            position = position + 1
            zeroes = zeroes - 1
        position = _write_exact_digits(
            output,
            position,
            digits,
            significant,
        )
    elif significant <= integer_count:
        position = _write_exact_digits(
            output,
            position,
            digits,
            significant,
        )
        zeroes = integer_count - significant
        while zeroes > 0:
            store_i8(output, position, 48)
            position = position + 1
            zeroes = zeroes - 1
        store_i8(output, position, 46)
        store_i8(output, position + 1, 48)
        position = position + 2
    else:
        fractional_count: int = significant - integer_count
        divisor = _pow10_i64(fractional_count)
        position = _write_exact_digits(
            output,
            position,
            digits // divisor,
            integer_count,
        )
        store_i8(output, position, 46)
        position = position + 1
        position = _write_exact_digits(
            output,
            position,
            digits % divisor,
            fractional_count,
        )
    store_i8(output, position, 0)
    return position


def _float_shortest_digits(absolute: float, meta) -> int:
    """Shortest round-tripping digits of a finite, positive double.

    Returns them as an integer of ``meta[0]`` significant digits and stores
    the decimal exponent of the first digit at ``meta[8]``.  The digits come
    from unrounded scaling (``pcc_numeric_shortest_f64``): shortest, nearest
    among equally short ones and even on a tie, as CPython's repr.  The old
    search rounded the exact expansion to k = 1..17 digits and asked strtod
    at each k; at a power of two the nearest k-digit decimal can miss while
    its other k-digit neighbour reads back, so it printed 17 digits for 46
    powers of two that CPython prints with 16.
    """
    exponent_box = stack_alloc(8)
    digits: int = pcc_numeric_shortest_f64(f64_bits(absolute), exponent_box)
    significant: int = 0
    exponent: int = 0
    if digits > 0:
        rest: int = digits
        while rest > 0:
            rest = rest // 10
            significant = significant + 1
        exponent = load_i64(exponent_box, 0) + significant - 1
    else:
        # uscale declined, which Cox's proof rules out for these inputs:
        # 17 correctly rounded digits always read back.
        exact = stack_alloc(800)
        point_box = stack_alloc(8)
        total: int = pcc_stdio_float_exact_digits(
            f64_bits(absolute), exact, point_box
        )
        count: int = pcc_stdio_float_round_digits(exact, total, point_box, 17)
        significant = 17
        digits = 0
        index: int = 0
        while index < 17:
            digit: int = 0
            if index < count:
                digit = load_i8(exact, index)
            digits = digits * 10 + digit
            index = index + 1
        exponent = load_i64(point_box, 0) - 1
    store_i64(meta, 0, significant)
    store_i64(meta, 8, exponent)
    return digits


@c_abi_export("py_float_repr_shortest")
def py_float_repr_shortest(value_obj):
    value: float = py_float_to_f64(value_obj)
    if value != value:
        return py_str_new(cstr("nan"), 3)
    if value != 0.0 and value == value * 2.0:
        if value < 0.0:
            return py_str_new(cstr("-inf"), 4)
        return py_str_new(cstr("inf"), 3)
    if value == 0.0:
        if f64_signbit(value) != 0:
            return py_str_new(cstr("-0.0"), 4)
        return py_str_new(cstr("0.0"), 3)

    negative: int = 0
    absolute: float = value
    if value < 0.0:
        negative = 1
        absolute = 0.0 - value
    meta = stack_alloc(16)
    digits: int = _float_shortest_digits(absolute, meta)
    output = stack_alloc(800)
    length: int = _write_exact_float_text(
        output,
        negative,
        digits,
        load_i64(meta, 0),
        load_i64(meta, 8),
    )
    return py_str_new(output, length)


def _append_complex_component(state, value: float) -> int:
    boxed = py_float_from_f64(value)
    if ptr_is_null(boxed) != 0:
        return _buffer_char(state, 48)
    rendered = py_float_repr_shortest(boxed)
    py_decref(boxed)
    if ptr_is_null(rendered) != 0:
        return _buffer_char(state, 48)
    text = py_str_utf8(rendered)
    length: int = py_str_byte_len(rendered)
    if length >= 2:
        if load_i8(text, length - 2) == 46 and load_i8(text, length - 1) == 48:
            length = length - 2
    rc: int = _buffer_append(state, text, length)
    py_decref(rendered)
    return rc


@c_abi_export("py_complex_repr")
def py_complex_repr(value):
    if ptr_is_null(value) != 0 or _type_of(value) != PY_TYPE_COMPLEX:
        return null()
    real: float = load_f64(value, 16)
    imag: float = load_f64(value, 24)
    state = _buffer_new(64)
    if ptr_is_null(state) != 0:
        return null()
    if real == 0.0 and f64_signbit(real) == 0:
        _append_complex_component(state, imag)
        _buffer_char(state, 106)
    else:
        _buffer_char(state, 40)
        _append_complex_component(state, real)
        if imag < 0.0 or (imag == 0.0 and f64_signbit(imag) != 0):
            _buffer_char(state, 45)
            imag = 0.0 - imag
        else:
            _buffer_char(state, 43)
        _append_complex_component(state, imag)
        _buffer_char(state, 106)
        _buffer_char(state, 41)
    result = _buffer_string(state)
    _buffer_free(state)
    return result


@c_abi_export("py_exc_repr")
def py_exc_repr(value):
    """repr() of builtin exception object ``value``: BaseException's, then
    ImportError's name and path members when they are set."""
    return py_exc_repr_members(value, _exc_base_repr(value))


@c_abi_export("py_exc_plain_repr")
def py_exc_plain_repr(value):
    """BaseException.__repr__ of builtin exception object ``value``."""
    return _exc_base_repr(value)


@c_abi_export("py_exc_repr_members")
def py_exc_repr_members(value, base):
    """ImportError.__repr__ from BaseException's repr ``base`` (consumed) of
    exception ``value``, a builtin exception object or a user exception
    instance: its name and path members inside the parentheses when they
    are set; else ``base`` itself."""
    if ptr_is_null(base) != 0:
        return base
    name = py_exc_member_value(value, cstr("name"), 20)  # ImportError
    path = py_exc_member_value(value, cstr("path"), 20)
    if ptr_is_null(name) != 0 and ptr_is_null(path) != 0:
        return base
    result = null()
    state = _buffer_new(64)
    if ptr_is_null(state) == 0:
        # Drop the closing parenthesis; a comma only after an argument.
        _buffer_append(state, py_str_utf8(base), py_str_byte_len(base) - 1)
        args = py_exc_get_args(py_exc_state(value))
        separate: int = 0
        if ptr_is_null(args) == 0:
            separate = 1 if py_tuple_len(args) != 0 else 0
            py_decref(args)
        failed: int = 0
        if ptr_is_null(name) == 0:
            failed = _append_member_repr(state, cstr("name="), name, separate)
            separate = 1
        if ptr_is_null(path) == 0 and failed == 0:
            failed = _append_member_repr(state, cstr("path="), path, separate)
        if failed == 0:
            _buffer_char(state, 41)
            result = _buffer_string(state)
        _buffer_free(state)
    py_decref(base)
    if ptr_is_null(name) == 0:
        py_decref(name)
    if ptr_is_null(path) == 0:
        py_decref(path)
    return result


def _append_member_repr(state, label, member, separate: int) -> int:
    """Append ``, label repr(member)`` (no comma unless ``separate``); -1
    when the repr fails."""
    rendered = py_obj_repr(member)
    if ptr_is_null(rendered) != 0:
        return -1
    if separate != 0:
        _buffer_append(state, cstr(", "), 2)
    _buffer_append(state, label, strlen(label))
    _append_pystr(state, rendered)
    py_decref(rendered)
    return 0


def _exc_base_repr(value):
    value = value
    if ptr_is_null(value) != 0 or _type_of(value) != PY_TYPE_EXC:
        return null()
    if (load_i32(value, 12) & PY_FLAG_EXC_UNICODE_PAYLOAD) != 0:
        return py_unicode_error_format(value, 1)
    if (load_i32(value, 12) & PY_FLAG_EXC_OS_PAYLOAD) != 0:
        return py_os_error_format(value, 1)
    cls = pcc_gc_load_ptr(value, ptr_add(value, 16))
    name = cstr("Exception")
    if ptr_is_null(cls) == 0:
        candidate = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
        if ptr_is_null(candidate) == 0:
            name = candidate
    state = _buffer_new(64)
    if ptr_is_null(state) != 0:
        return null()
    _buffer_append(state, name, strlen(name))
    if (load_i32(value, 12) & PY_FLAG_EXC_ARGS_TUPLE) != 0:
        # Two or more arguments: the args tuple's repr is the parenthesized
        # argument list, ValueError(1, 'a').
        args = py_exc_get_args(value)
        rendered = null()
        if ptr_is_null(args) == 0:
            rendered = py_obj_repr(args)
            py_decref(args)
        if ptr_is_null(rendered) != 0:
            _buffer_free(state)
            return null()
        _append_pystr(state, rendered)
        py_decref(rendered)
        result = _buffer_string(state)
        _buffer_free(state)
        return result
    _buffer_char(state, 40)
    # Buffer helpers may park; get the borrowed argument only after them and
    # consume it once in py_obj_repr, without keeping it across conversion.
    message = py_exc_get_message(value)
    if ptr_is_null(message) == 0:
        rendered = py_obj_repr(message)
        if ptr_is_null(rendered) != 0:
            _buffer_free(state)
            return null()
        _append_pystr(state, rendered)
        py_decref(rendered)
    _buffer_char(state, 41)
    result = _buffer_string(state)
    _buffer_free(state)
    return result


def _parse_digits(text, position: int) -> int:
    value: int = 0
    while load_i8(text, position) >= 48 and load_i8(text, position) <= 57:
        value = value * 10 + load_i8(text, position) - 48
        position = position + 1
    return value


def _skip_digits(text, position: int) -> int:
    while load_i8(text, position) >= 48 and load_i8(text, position) <= 57:
        position = position + 1
    return position


# --- format() mini-language (CPython Python/formatter_unicode.c) -----------
#
# A parsed spec is CPython's InternalFormatSpec in i64 slots.  The fill
# character is a byte range of the spec text (-1: a space).
_SPEC_FILL = 0
_SPEC_FILL_LEN = 8
_SPEC_ALIGN = 16
_SPEC_SIGN = 24
_SPEC_NO_NEG_0 = 32
_SPEC_ALT = 40
_SPEC_WIDTH = 48
_SPEC_GROUPING = 56
_SPEC_PRECISION = 64
_SPEC_FRAC_GROUPING = 72
_SPEC_TYPE = 80
_SPEC_BYTES = 88

# The pieces of a formatted number (CPython's NumberFieldWidths inputs):
# [sign][prefix][digits][.][fraction][tail], e.g. "-0x" "ff", or "1" "." "5"
# "e+10".  Pointer slots hold byte ranges; lengths are bytes (all ASCII except
# a %c tail, whose character count is kept separately).
_NUM_NEGATIVE = 0
_NUM_PREFIX = 8
_NUM_PREFIX_LEN = 16
_NUM_DIGITS = 24
_NUM_DIGITS_LEN = 32
_NUM_UPPER = 40
_NUM_DECIMAL = 48
_NUM_FRAC = 56
_NUM_FRAC_LEN = 64
_NUM_TAIL = 72
_NUM_TAIL_LEN = 80
_NUM_TAIL_CHARS = 88
_NUM_GROUP = 96
_NUM_SEPARATOR = 104
_NUM_FRAC_SEPARATOR = 112
_NUM_BYTES = 120


def _utf8_width(lead: int) -> int:
    byte: int = lead & 255
    if byte >= 240:
        return 4
    if byte >= 224:
        return 3
    if byte >= 192:
        return 2
    return 1


def _utf8_decode(text, position: int, width: int) -> int:
    first: int = load_i8(text, position) & 255
    if width == 1:
        return first
    second: int = load_i8(text, position + 1) & 63
    if width == 2:
        return ((first & 31) << 6) | second
    third: int = load_i8(text, position + 2) & 63
    if width == 3:
        return ((first & 15) << 12) | (second << 6) | third
    fourth: int = load_i8(text, position + 3) & 63
    return ((first & 7) << 18) | (second << 12) | (third << 6) | fourth


def _utf8_char_count(text, length: int) -> int:
    count: int = 0
    index: int = 0
    while index < length:
        if (load_i8(text, index) & 192) != 128:
            count = count + 1
        index = index + 1
    return count


def _utf8_prefix_bytes(text, length: int, chars: int) -> int:
    # Byte length of the first ``chars`` characters of ``text``.
    seen: int = 0
    index: int = 0
    while index < length:
        if (load_i8(text, index) & 192) != 128:
            if seen == chars:
                return index
            seen = seen + 1
        index = index + 1
    return length


def _buffer_cstr(state, text) -> int:
    return _buffer_append(state, text, strlen(text))


def _buffer_fill(state, fill, fill_len: int, count: int) -> int:
    if count <= 0:
        return 0
    if fill_len == 1:
        return _buffer_repeat(state, load_i8(fill, 0), count)
    index: int = 0
    while index < count:
        if _buffer_append(state, fill, fill_len) != 0:
            return -1
        index = index + 1
    return 0


def _buffer_code_label(state, code: int) -> None:
    # CPython names a presentation type as 'c', or '\xNN' outside ASCII.
    _buffer_char(state, 39)
    if code > 32 and code < 128:
        _buffer_char(state, code)
    else:
        _buffer_char(state, 92)
        _buffer_char(state, 120)
        hex_digits = stack_alloc(8)
        count: int = 0
        value: int = code
        while value != 0 or count == 0:
            digit: int = value & 15
            if digit < 10:
                store_i8(hex_digits, count, 48 + digit)
            else:
                store_i8(hex_digits, count, 87 + digit)
            value = value >> 4
            count = count + 1
        while count > 0:
            count = count - 1
            _buffer_char(state, load_i8(hex_digits, count))
    _buffer_char(state, 39)


def _raise_buffer_error(state, kind: int):
    # Raise ``kind`` with the buffer's (NUL-terminated) text; frees it.
    if ptr_is_null(state) == 0:
        py_raise_owned(py_exc_new(kind, load_ptr(state, 0)))
        _buffer_free(state)
    return null()


def _raise_format_error(message):
    py_raise_owned(py_exc_new(2, message))
    return null()


def _raise_unknown_code(code: int, type_name):
    # "Unknown format code 'q' for object of type 'int'"
    state = _buffer_new(96)
    _buffer_cstr(state, cstr("Unknown format code "))
    _buffer_code_label(state, code)
    _buffer_cstr(state, cstr(" for object of type '"))
    _buffer_cstr(state, type_name)
    _buffer_char(state, 39)
    return _raise_buffer_error(state, 2)


def _is_align_byte(byte: int) -> int:
    if byte == 60 or byte == 62 or byte == 61 or byte == 94:
        return 1
    return 0


def _is_digit_byte(byte: int) -> int:
    if byte >= 48 and byte <= 57:
        return 1
    return 0


def _spec_fail(message) -> int:
    py_raise_owned(py_exc_new(2, message))
    return -1


def _parse_format_spec(spec, length: int, parsed, default_type: int, default_align: int, type_name) -> int:
    # CPython parse_internal_render_format_spec: 0, or -1 with ValueError set.
    store_i64(parsed, _SPEC_FILL, -1)
    store_i64(parsed, _SPEC_FILL_LEN, 1)
    store_i64(parsed, _SPEC_ALIGN, default_align)
    store_i64(parsed, _SPEC_SIGN, 0)
    store_i64(parsed, _SPEC_NO_NEG_0, 0)
    store_i64(parsed, _SPEC_ALT, 0)
    store_i64(parsed, _SPEC_WIDTH, -1)
    store_i64(parsed, _SPEC_GROUPING, 0)
    store_i64(parsed, _SPEC_PRECISION, -1)
    store_i64(parsed, _SPEC_FRAC_GROUPING, 0)
    store_i64(parsed, _SPEC_TYPE, default_type)
    position: int = 0
    fill_given: int = 0
    align_given: int = 0
    if length > 0:
        first_width: int = _utf8_width(load_i8(spec, 0))
        if first_width < length and _is_align_byte(load_i8(spec, first_width)) != 0:
            store_i64(parsed, _SPEC_FILL, 0)
            store_i64(parsed, _SPEC_FILL_LEN, first_width)
            store_i64(parsed, _SPEC_ALIGN, load_i8(spec, first_width))
            fill_given = 1
            align_given = 1
            position = first_width + 1
        elif _is_align_byte(load_i8(spec, 0)) != 0:
            store_i64(parsed, _SPEC_ALIGN, load_i8(spec, 0))
            align_given = 1
            position = 1
    if position < length:
        sign: int = load_i8(spec, position)
        if sign == 43 or sign == 45 or sign == 32:
            store_i64(parsed, _SPEC_SIGN, sign)
            position = position + 1
    if position < length and load_i8(spec, position) == 122:
        store_i64(parsed, _SPEC_NO_NEG_0, 1)
        position = position + 1
    if position < length and load_i8(spec, position) == 35:
        store_i64(parsed, _SPEC_ALT, 1)
        position = position + 1
    if fill_given == 0 and position < length and load_i8(spec, position) == 48:
        # Sign-aware zero padding: '0' becomes the fill, and '=' the
        # alignment unless one was given (numbers default to '>').
        store_i64(parsed, _SPEC_FILL, position)
        store_i64(parsed, _SPEC_FILL_LEN, 1)
        if align_given == 0 and default_align == 62:
            store_i64(parsed, _SPEC_ALIGN, 61)
        position = position + 1
    width_start: int = position
    width: int = 0
    while position < length and _is_digit_byte(load_i8(spec, position)) != 0:
        if width > 100000000000:
            return _spec_fail(cstr("Too many decimal digits in format string"))
        width = width * 10 + load_i8(spec, position) - 48
        position = position + 1
    if position > width_start:
        store_i64(parsed, _SPEC_WIDTH, width)
    grouping: int = 0
    if position < length and load_i8(spec, position) == 44:
        grouping = 44
        position = position + 1
    if position < length and load_i8(spec, position) == 95:
        if grouping != 0:
            return _spec_fail(cstr("Cannot specify both ',' and '_'."))
        grouping = 95
        position = position + 1
    if position < length and load_i8(spec, position) == 44 and grouping == 95:
        return _spec_fail(cstr("Cannot specify both ',' and '_'."))
    store_i64(parsed, _SPEC_GROUPING, grouping)
    if position < length and load_i8(spec, position) == 46:
        position = position + 1
        precision_start: int = position
        precision: int = 0
        while position < length and _is_digit_byte(load_i8(spec, position)) != 0:
            if precision > 100000000000:
                return _spec_fail(cstr("Too many decimal digits in format string"))
            precision = precision * 10 + load_i8(spec, position) - 48
            position = position + 1
        if position > precision_start:
            store_i64(parsed, _SPEC_PRECISION, precision)
        frac: int = 0
        if position < length and load_i8(spec, position) == 44:
            frac = 44
            position = position + 1
        if position < length and load_i8(spec, position) == 95:
            if frac != 0:
                return _spec_fail(cstr("Cannot specify both ',' and '_'."))
            frac = 95
            position = position + 1
        if position < length and load_i8(spec, position) == 44 and frac == 95:
            return _spec_fail(cstr("Cannot specify both ',' and '_'."))
        if position == precision_start:
            return _spec_fail(cstr("Format specifier missing precision"))
        store_i64(parsed, _SPEC_FRAC_GROUPING, frac)
    if position < length:
        code_width: int = _utf8_width(load_i8(spec, position))
        if position + code_width < length:
            state = _buffer_new(length + 64)
            _buffer_cstr(state, cstr("Invalid format specifier '"))
            _buffer_append(state, spec, length)
            _buffer_cstr(state, cstr("' for object of type '"))
            _buffer_cstr(state, type_name)
            _buffer_char(state, 39)
            _raise_buffer_error(state, 2)
            return -1
        store_i64(parsed, _SPEC_TYPE, _utf8_decode(spec, position, code_width))
    if grouping != 0:
        code: int = load_i64(parsed, _SPEC_TYPE)
        allowed: int = 0
        if (
            code == 0
            or code == 100
            or code == 101
            or code == 102
            or code == 103
            or code == 69
            or code == 70
            or code == 71
            or code == 37
        ):
            allowed = 1
        elif grouping == 95 and (code == 98 or code == 111 or code == 120 or code == 88):
            # Underscores group bin/oct/hex digits by four (PEP 515).
            allowed = 1
        if allowed == 0:
            state = _buffer_new(64)
            _buffer_cstr(state, cstr("Cannot specify '"))
            _buffer_char(state, grouping)
            _buffer_cstr(state, cstr("' with "))
            _buffer_code_label(state, code)
            _buffer_char(state, 46)
            _raise_buffer_error(state, 2)
            return -1
    return 0


# The conventions of LC_NUMERIC for the type "n", which _locale gives after a
# setlocale(). NULL stands for the C locale's. Each text has its length and up
# to 16 bytes; the group sizes are those of localeconv(). A block is never
# freed, because another thread can be reading it.
define_global_ptr_null("pcc_format_numeric_locale")
_LOCALE_DECIMAL = 0
_LOCALE_SEPARATOR = 24
_LOCALE_GROUPS = 48
_LOCALE_BYTES = 64


def _locale_text(block, offset: int, text) -> None:
    length: int = py_str_byte_len(text)
    if length > 16:
        length = 16
    store_i64(block, offset, length)
    memcpy(ptr_add(block, offset + 8), py_str_utf8(text), length)


@c_abi_export("py_format_set_numeric_locale")
def py_format_set_numeric_locale(decimal, separator, groups) -> int:
    """Take the decimal point, the thousands separator and the group sizes,
    as bytes, of the present locale. Returns -1 when there is no memory."""
    block = malloc(_LOCALE_BYTES)
    if ptr_is_null(block) != 0:
        return -1
    memset(block, 0, _LOCALE_BYTES)
    _locale_text(block, _LOCALE_DECIMAL, decimal)
    _locale_text(block, _LOCALE_SEPARATOR, separator)
    count: int = load_i64(groups, PYBYTESOBJECT_BYTE_LEN_OFFSET)
    if count > 15:
        count = 15
    memcpy(ptr_add(block, _LOCALE_GROUPS), ptr_add(groups, PYBYTESOBJECT_DATA_OFFSET), count)
    atomic_store_i64(global_addr("pcc_format_numeric_locale"), 0, ptr_to_int(block), "release")
    return 0


def _numeric_locale():
    return int_to_ptr(atomic_load_i64(global_addr("pcc_format_numeric_locale"), 0, "acquire"))


def _utf8_count(text, length: int) -> int:
    count: int = 0
    index: int = 0
    while index < length:
        if (load_i8(text, index) & 192) != 128:
            count = count + 1
        index = index + 1
    return count


def _group_digits(digits, count: int, min_width: int, group: int, separator: int, upper: int, locale, meta):
    # CPython _PyUnicode_InsertThousandsGrouping, written right to left.  With
    # sign-aware zero padding ``min_width`` asks for leading zeros, which are
    # grouped too ("0,001,234").  Returns a malloc'd buffer; the text is at
    # meta[0] for meta[8] bytes, which are meta[16] characters.
    if min_width < 0:
        min_width = 0
    separator_size: int = 1
    separator_chars: int = 1
    group_index: int = 0
    if ptr_is_null(locale) == 0:
        separator_size = load_i64(locale, _LOCALE_SEPARATOR)
        separator_chars = _utf8_count(ptr_add(locale, _LOCALE_SEPARATOR + 8), separator_size)
    extra: int = 0
    capacity: int = (1 + separator_size) * (count + min_width) + 8
    out = malloc(capacity)
    if ptr_is_null(out) != 0:
        return out
    write: int = capacity
    remaining: int = count
    source: int = count
    use_separator: int = 0
    finished: int = 0
    while finished == 0:
        if ptr_is_null(locale) == 0:
            # A size stands for one group, the last one for all others, and
            # CHAR_MAX (127) ends the grouping.
            step: int = load_i8(locale, _LOCALE_GROUPS + group_index)
            if step == 127:
                group = 0
            elif step != 0:
                group = step
                group_index = group_index + 1
        size: int = remaining
        if min_width > size:
            size = min_width
        if size < 1:
            size = 1
        if group > 0 and size > group:
            size = group
        zeros: int = size - remaining
        if zeros < 0:
            zeros = 0
        chars: int = remaining
        if chars > size:
            chars = size
        if use_separator != 0 and ptr_is_null(locale) == 0:
            write = write - separator_size
            memcpy(ptr_add(out, write), ptr_add(locale, _LOCALE_SEPARATOR + 8), separator_size)
            extra = extra + separator_size - separator_chars
        elif use_separator != 0:
            write = write - 1
            store_i8(out, write, separator)
        index: int = 0
        while index < chars:
            write = write - 1
            source = source - 1
            byte: int = load_i8(digits, source)
            if upper != 0 and byte >= 97 and byte <= 102:
                byte = byte - 32
            store_i8(out, write, byte)
            index = index + 1
        index = 0
        while index < zeros:
            write = write - 1
            store_i8(out, write, 48)
            index = index + 1
        use_separator = 1
        remaining = remaining - chars
        min_width = min_width - size
        if group <= 0:
            finished = 1
        elif remaining <= 0 and min_width <= 0:
            finished = 1
        else:
            min_width = min_width - separator_chars
    store_i64(meta, 0, write)
    store_i64(meta, 8, capacity - write)
    store_i64(meta, 16, capacity - write - extra)
    return out


def _layout_number(parsed, spec, parts):
    # CPython calc_number_widths + fill_number:
    # [lpad][sign][prefix][spad][grouped digits][.][fraction][tail][rpad]
    sign_option: int = load_i64(parsed, _SPEC_SIGN)
    sign_char: int = 0
    if load_i64(parts, _NUM_NEGATIVE) != 0:
        sign_char = 45
    elif sign_option == 43:
        sign_char = 43
    elif sign_option == 32:
        sign_char = 32
    sign_count: int = 0
    if sign_char != 0:
        sign_count = 1
    prefix_len: int = load_i64(parts, _NUM_PREFIX_LEN)
    decimal: int = load_i64(parts, _NUM_DECIMAL)
    locale = null()
    if load_i64(parsed, _SPEC_TYPE) == 110:
        locale = _numeric_locale()
        if decimal != 0 and ptr_is_null(locale) == 0:
            decimal = _utf8_count(ptr_add(locale, _LOCALE_DECIMAL + 8), load_i64(locale, _LOCALE_DECIMAL))
    frac_len: int = load_i64(parts, _NUM_FRAC_LEN)
    frac_separator: int = load_i64(parts, _NUM_FRAC_SEPARATOR)
    frac_chars: int = frac_len
    if frac_separator != 0 and frac_len > 0:
        frac_chars = frac_len + (frac_len - 1) // 3
    tail_chars: int = load_i64(parts, _NUM_TAIL_CHARS)
    other: int = sign_count + prefix_len + decimal + frac_chars + tail_chars
    width: int = load_i64(parsed, _SPEC_WIDTH)
    align: int = load_i64(parsed, _SPEC_ALIGN)
    fill_offset: int = load_i64(parsed, _SPEC_FILL)
    fill_len: int = load_i64(parsed, _SPEC_FILL_LEN)
    fill = cstr(" ")
    if fill_offset >= 0:
        fill = ptr_add(spec, fill_offset)
    min_width: int = 0
    if fill_len == 1 and load_i8(fill, 0) == 48 and align == 61:
        min_width = width - other
    digit_len: int = load_i64(parts, _NUM_DIGITS_LEN)
    grouped_meta = stack_alloc(24)
    store_i64(grouped_meta, 0, 0)
    store_i64(grouped_meta, 8, 0)
    store_i64(grouped_meta, 16, 0)
    grouped = null()
    if digit_len > 0:
        # Only %c and inf/nan have no digits; CPython pads those with the
        # fill instead of inserting zeros.
        grouped = _group_digits(
            load_ptr(parts, _NUM_DIGITS),
            digit_len,
            min_width,
            load_i64(parts, _NUM_GROUP),
            load_i64(parts, _NUM_SEPARATOR),
            load_i64(parts, _NUM_UPPER),
            locale,
            grouped_meta,
        )
        if ptr_is_null(grouped) != 0:
            py_raise_owned(py_exc_new(19, cstr("out of memory")))
            return null()
    grouped_len: int = load_i64(grouped_meta, 8)
    padding: int = width - (other + load_i64(grouped_meta, 16))
    left: int = 0
    middle: int = 0
    right: int = 0
    if padding > 0:
        if align == 60:
            right = padding
        elif align == 94:
            left = padding // 2
            right = padding - left
        elif align == 61:
            middle = padding
        else:
            left = padding
    state = _buffer_new(other + grouped_len + load_i64(parts, _NUM_TAIL_LEN) + (left + middle + right) * fill_len + 8)
    if ptr_is_null(state) != 0:
        if ptr_is_null(grouped) == 0:
            free(grouped)
        return null()
    _buffer_fill(state, fill, fill_len, left)
    if sign_char != 0:
        _buffer_char(state, sign_char)
    if prefix_len > 0:
        _buffer_append(state, load_ptr(parts, _NUM_PREFIX), prefix_len)
    _buffer_fill(state, fill, fill_len, middle)
    if grouped_len > 0:
        _buffer_append(state, ptr_add(grouped, load_i64(grouped_meta, 0)), grouped_len)
    if decimal != 0 and ptr_is_null(locale) == 0:
        _buffer_append(state, ptr_add(locale, _LOCALE_DECIMAL + 8), load_i64(locale, _LOCALE_DECIMAL))
    elif decimal != 0:
        _buffer_char(state, 46)
    if frac_len > 0:
        frac = load_ptr(parts, _NUM_FRAC)
        index: int = 0
        while index < frac_len:
            # 3.14+: fraction digits group left to right ("567,8").
            if frac_separator != 0 and index > 0 and index % 3 == 0:
                _buffer_char(state, frac_separator)
            _buffer_char(state, load_i8(frac, index))
            index = index + 1
    tail_len: int = load_i64(parts, _NUM_TAIL_LEN)
    if tail_len > 0:
        _buffer_append(state, load_ptr(parts, _NUM_TAIL), tail_len)
    _buffer_fill(state, fill, fill_len, right)
    if ptr_is_null(grouped) == 0:
        free(grouped)
    result = _buffer_string(state)
    _buffer_free(state)
    return result


def _clear_number_parts(parts) -> None:
    offset: int = 0
    while offset < _NUM_BYTES:
        store_i64(parts, offset, 0)
        offset = offset + 8


def _int_digit_text(value, base: int, meta):
    # |value| in ``base`` (lowercase) for a tagged, bool or heap int.  Returns
    # a malloc'd NUL-terminated buffer; meta[0] = negative, meta[8] = offset
    # of the first digit, meta[16] = digit count.
    small: int = 0
    use_big: int = 0
    if is_tagged_int(value) != 0:
        small = untag_int(value)
    elif _type_of(value) == PY_TYPE_BOOL:
        if ptr_eq(value, global_load_ptr("py_True")) != 0:
            small = 1
    else:
        overflow = stack_alloc(8)
        store_i64(overflow, 0, 0)
        small = py_int_to_i64(value, overflow)
        min_i64: int = -9223372036854775807
        min_i64 = min_i64 - 1
        if load_i32(overflow, 0) != 0 or small == min_i64:
            use_big = 1
    negative: int = 0
    if use_big != 0:
        text = null()
        if base == 10:
            text = py_bigint_to_cstr(value)
        else:
            text = py_bigint_to_base_cstr(value, base, 120)
        if ptr_is_null(text) != 0:
            return text
        if load_i8(text, 0) == 45:
            negative = 1
        start: int = negative
        if base != 10:
            start = start + 2
        store_i64(meta, 0, negative)
        store_i64(meta, 8, start)
        store_i64(meta, 16, strlen(text) - start)
        return text
    buffer = malloc(72)
    if ptr_is_null(buffer) != 0:
        return buffer
    magnitude: int = small
    if small < 0:
        negative = 1
        magnitude = 0 - small
    write: int = 71
    store_i8(buffer, write, 0)
    done: int = 0
    while done == 0:
        write = write - 1
        digit: int = magnitude % base
        if digit < 10:
            store_i8(buffer, write, 48 + digit)
        else:
            store_i8(buffer, write, 87 + digit)
        magnitude = magnitude // base
        if magnitude == 0:
            done = 1
    store_i64(meta, 0, negative)
    store_i64(meta, 8, write)
    store_i64(meta, 16, 71 - write)
    return buffer


def _int_to_double(value) -> float:
    # PyNumber_Float for an int or bool: OverflowError when out of range.
    if is_tagged_int(value) != 0:
        return float(untag_int(value))
    if _type_of(value) == PY_TYPE_BOOL:
        if ptr_eq(value, global_load_ptr("py_True")) != 0:
            return 1.0
        return 0.0
    converted: float = py_bigint_to_double(value)
    if converted != 0.0 and converted == converted * 2.0:
        py_raise_owned(py_exc_new(15, cstr("int too large to convert to float")))
        return 0.0
    return converted


def _is_float_code(code: int) -> int:
    if code == 101 or code == 69 or code == 102 or code == 70 or code == 103 or code == 71 or code == 37:
        return 1
    return 0


def _format_int_value(value, spec, length: int, type_name):
    # int.__format__ / bool.__format__ with a non-empty spec.
    parsed = stack_alloc(_SPEC_BYTES)
    if _parse_format_spec(spec, length, parsed, 100, 62, type_name) != 0:
        return null()
    code: int = load_i64(parsed, _SPEC_TYPE)
    if _is_float_code(code) != 0:
        converted: float = _int_to_double(value)
        if py_err_occurred() != 0:
            return null()
        return _format_float_parsed(converted, parsed, spec)
    base: int = 0
    if code == 100 or code == 110:
        base = 10
    elif code == 120 or code == 88:
        base = 16
    elif code == 111:
        base = 8
    elif code == 98:
        base = 2
    elif code != 99:
        return _raise_unknown_code(code, type_name)
    if load_i64(parsed, _SPEC_PRECISION) != -1:
        return _raise_format_error(cstr("Precision not allowed in integer format specifier"))
    if load_i64(parsed, _SPEC_NO_NEG_0) != 0:
        return _raise_format_error(
            cstr("Negative zero coercion (z) not allowed in integer format specifier")
        )
    parts = stack_alloc(_NUM_BYTES)
    _clear_number_parts(parts)
    if code == 99:
        if load_i64(parsed, _SPEC_SIGN) != 0:
            return _raise_format_error(cstr("Sign not allowed with integer format specifier 'c'"))
        if load_i64(parsed, _SPEC_ALT) != 0:
            return _raise_format_error(
                cstr("Alternate form (#) not allowed with integer format specifier 'c'")
            )
        point: int = 0
        if is_tagged_int(value) != 0:
            point = untag_int(value)
        elif _type_of(value) == PY_TYPE_BOOL:
            if ptr_eq(value, global_load_ptr("py_True")) != 0:
                point = 1
        else:
            overflow = stack_alloc(8)
            store_i64(overflow, 0, 0)
            point = py_int_to_i64(value, overflow)
            if load_i32(overflow, 0) != 0:
                py_raise_owned(py_exc_new(15, cstr("Python int too large to convert to C long")))
                return null()
        if point < 0 or point > 1114111:
            py_raise_owned(py_exc_new(15, cstr("%c arg not in range(0x110000)")))
            return null()
        character = py_chr_from_i64(point)
        if ptr_is_null(character) != 0:
            return null()
        store_ptr(parts, _NUM_TAIL, py_str_utf8(character))
        store_i64(parts, _NUM_TAIL_LEN, py_str_byte_len(character))
        store_i64(parts, _NUM_TAIL_CHARS, 1)
        result = _layout_number(parsed, spec, parts)
        py_decref(character)
        return result
    meta = stack_alloc(24)
    text = _int_digit_text(value, base, meta)
    if ptr_is_null(text) != 0:
        if py_err_occurred() == 0:  # else the digit limit refused it
            py_raise_owned(py_exc_new(19, cstr("out of memory")))
        return null()
    store_i64(parts, _NUM_NEGATIVE, load_i64(meta, 0))
    store_ptr(parts, _NUM_DIGITS, ptr_add(text, load_i64(meta, 8)))
    store_i64(parts, _NUM_DIGITS_LEN, load_i64(meta, 16))
    if code == 88:
        store_i64(parts, _NUM_UPPER, 1)
    if load_i64(parsed, _SPEC_ALT) != 0 and base != 10:
        prefix = cstr("0b")
        if code == 120:
            prefix = cstr("0x")
        elif code == 88:
            prefix = cstr("0X")
        elif code == 111:
            prefix = cstr("0o")
        store_ptr(parts, _NUM_PREFIX, prefix)
        store_i64(parts, _NUM_PREFIX_LEN, 2)
    grouping: int = load_i64(parsed, _SPEC_GROUPING)
    if grouping != 0:
        store_i64(parts, _NUM_SEPARATOR, grouping)
        if base == 10:
            store_i64(parts, _NUM_GROUP, 3)
        else:
            store_i64(parts, _NUM_GROUP, 4)
    result = _layout_number(parsed, spec, parts)
    free(text)
    return result


def _float_dtoa(absolute: float, mode: int, ndigits: int, digits, meta) -> int:
    # CPython's _Py_dg_dtoa for a finite, non-negative double: ASCII digits
    # with no trailing zeros into ``digits`` (800 bytes), the decimal point
    # position at meta[0]; returns the digit count.  Mode 0 is the shortest
    # round-tripping string, mode 2 ``ndigits`` significant digits (at least
    # one) and mode 3 ``ndigits`` digits past the decimal point.
    if absolute == 0.0:
        store_i8(digits, 0, 48)
        store_i64(meta, 0, 1)
        return 1
    count: int = 0
    if mode == 0:
        shortest = stack_alloc(16)
        value: int = _float_shortest_digits(absolute, shortest)
        significant: int = load_i64(shortest, 0)
        store_i64(meta, 0, load_i64(shortest, 8) + 1)
        position: int = significant
        while position > 0:
            position = position - 1
            store_i8(digits, position, 48 + value % 10)
            value = value // 10
        count = significant
    else:
        total: int = pcc_stdio_float_exact_digits(f64_bits(absolute), digits, meta)
        requested: int = ndigits
        if mode == 3:
            requested = load_i64(meta, 0) + ndigits
        elif requested < 1:
            requested = 1
        count = pcc_stdio_float_round_digits(digits, total, meta, requested)
        if count == 0:
            # Rounded away entirely: dtoa reports no digits with the point
            # just past the requested position.
            store_i64(meta, 0, 0 - ndigits)
        index: int = 0
        while index < count:
            store_i8(digits, index, 48 + load_i8(digits, index))
            index = index + 1
    while count > 0 and load_i8(digits, count - 1) == 48:
        count = count - 1
    return count


def _format_float_short(
    state,
    value: float,
    code: int,
    mode: int,
    precision: int,
    always_sign: int,
    add_dot_0: int,
    alt: int,
    no_neg_0: int,
    upper: int,
) -> int:
    # CPython pystrtod.c format_float_short: append the text of ``value``.
    # ``code`` is 'e', 'f', 'g' or 'r'; ``precision`` is already adjusted the
    # way PyOS_double_to_string does it ('e' + 1, 'g' at least 1).
    negative: int = f64_signbit(value)
    if value != value:
        if always_sign != 0:
            _buffer_char(state, 43)
        if upper != 0:
            return _buffer_cstr(state, cstr("NAN"))
        return _buffer_cstr(state, cstr("nan"))
    absolute: float = value
    if negative != 0:
        absolute = 0.0 - value
    if absolute != 0.0 and absolute == absolute * 2.0:
        if negative != 0:
            _buffer_char(state, 45)
        elif always_sign != 0:
            _buffer_char(state, 43)
        if upper != 0:
            return _buffer_cstr(state, cstr("INF"))
        return _buffer_cstr(state, cstr("inf"))
    digits = stack_alloc(800)
    meta = stack_alloc(8)
    count: int = _float_dtoa(absolute, mode, precision, digits, meta)
    decpt: int = load_i64(meta, 0)
    if no_neg_0 != 0 and negative != 0:
        if count == 0 or (count == 1 and load_i8(digits, 0) == 48):
            negative = 0
    vdigits_end: int = count
    use_exp: int = 0
    if code == 101:
        use_exp = 1
        vdigits_end = precision
    elif code == 102:
        vdigits_end = decpt + precision
    elif code == 103:
        limit: int = precision
        if add_dot_0 != 0:
            limit = precision - 1
        if decpt <= -4 or decpt > limit:
            use_exp = 1
        if alt != 0:
            vdigits_end = precision
    elif decpt <= -4 or decpt > 16:
        use_exp = 1
    exponent: int = 0
    if use_exp != 0:
        exponent = decpt - 1
        decpt = 1
    vdigits_start: int = 0
    if decpt <= 0:
        vdigits_start = decpt - 1
    if use_exp == 0 and add_dot_0 != 0:
        if vdigits_end <= decpt:
            vdigits_end = decpt + 1
    elif vdigits_end < decpt:
        vdigits_end = decpt
    if negative != 0:
        _buffer_char(state, 45)
    elif always_sign != 0:
        _buffer_char(state, 43)
    if decpt <= 0:
        _buffer_repeat(state, 48, decpt - vdigits_start)
        _buffer_char(state, 46)
        _buffer_repeat(state, 48, 0 - decpt)
    else:
        _buffer_repeat(state, 48, 0 - vdigits_start)
    if decpt > 0 and decpt <= count:
        _buffer_append(state, digits, decpt)
        _buffer_char(state, 46)
        _buffer_append(state, ptr_add(digits, decpt), count - decpt)
    else:
        _buffer_append(state, digits, count)
    if count < decpt:
        _buffer_repeat(state, 48, decpt - count)
        _buffer_char(state, 46)
        _buffer_repeat(state, 48, vdigits_end - decpt)
    else:
        _buffer_repeat(state, 48, vdigits_end - count)
    # A trailing decimal point goes unless '#'.
    length: int = load_i64(state, 8)
    data = load_ptr(state, 0)
    if alt == 0 and length > 0 and load_i8(data, length - 1) == 46:
        store_i64(state, 8, length - 1)
        store_i8(data, length - 1, 0)
    if use_exp != 0:
        if upper != 0:
            _buffer_char(state, 69)
        else:
            _buffer_char(state, 101)
        if exponent < 0:
            _buffer_char(state, 45)
            exponent = 0 - exponent
        else:
            _buffer_char(state, 43)
        if exponent >= 100:
            _buffer_char(state, 48 + exponent // 100)
            exponent = exponent % 100
            _buffer_char(state, 48 + exponent // 10)
        else:
            _buffer_char(state, 48 + exponent // 10)
        _buffer_char(state, 48 + exponent % 10)
    return 0


def _float_text(state, value: float, code: int, precision: int, always_sign: int, add_dot_0: int, alt: int, no_neg_0: int) -> int:
    # PyOS_double_to_string: ``code`` is e/E/f/F/g/G/r.
    upper: int = 0
    if code == 69 or code == 70 or code == 71:
        upper = 1
        code = code + 32
    mode: int = 2
    if code == 101:
        precision = precision + 1
    elif code == 102:
        mode = 3
    elif code == 103:
        if precision == 0:
            precision = 1
    else:
        mode = 0
        precision = 0
    return _format_float_short(
        state, value, code, mode, precision, always_sign, add_dot_0, alt, no_neg_0, upper
    )


PyMem_Malloc = extern("PyMem_Malloc", (c_int64,), c_ptr)
PyErr_NoMemory = extern("PyErr_NoMemory", (), c_ptr)
PyErr_BadInternalCall = extern("PyErr_BadInternalCall", (), c_void)


@c_abi_typed_export("PyOS_double_to_string", "ptr", ("f64", "i8", "i32", "i32", "ptr"))
def PyOS_double_to_string(value: float, code: int, precision: int, flags: int, kind) -> c_ptr:
    """Return an independent PyMem buffer using the Python float formatter."""
    if code == 114:
        if precision != 0:
            PyErr_BadInternalCall()
            return null()
    elif code != 101 and code != 69 and code != 102 and code != 70 and code != 103 and code != 71:
        PyErr_BadInternalCall()
        return null()
    if not ptr_is_null(kind):
        category: int = 0
        if value != value:
            category = 2
        elif value != 0.0 and value == value * 2.0:
            category = 1
        store_i32(kind, 0, category)
    state = stack_alloc(384)
    _buffer_begin(state, 384)
    # A finite double needs at most 309 digits before its decimal point.
    # Reserve the full result before writing any of the individual pieces.
    if precision > 0 and _buffer_reserve(state, precision + 320) != 0:
        _buffer_end(state)
        return PyErr_NoMemory()
    status: int = _float_text(state, value, code, precision, flags & 1, flags & 2, flags & 4, flags & 8)
    if status != 0:
        _buffer_end(state)
        return PyErr_NoMemory()
    size: int = load_i64(state, 8) + 1
    result = PyMem_Malloc(size)
    if ptr_is_null(result):
        _buffer_end(state)
        return PyErr_NoMemory()
    memcpy(result, load_ptr(state, 0), size)
    _buffer_end(state)
    return result


def _format_float_parsed(value: float, parsed, spec):
    # CPython format_float_internal on an already-parsed spec.
    code: int = load_i64(parsed, _SPEC_TYPE)
    precision: int = load_i64(parsed, _SPEC_PRECISION)
    add_dot_0: int = 0
    default_precision: int = 6
    if code == 0:
        add_dot_0 = 1
        code = 114
        default_precision = 0
    if code == 110:
        code = 103
    add_pct: int = 0
    if code == 37:
        code = 102
        value = value * 100.0
        add_pct = 1
    if precision < 0:
        precision = default_precision
    elif code == 114:
        code = 103
    text = _buffer_new(precision + 64)
    if ptr_is_null(text) != 0:
        return null()
    _float_text(
        text,
        value,
        code,
        precision,
        0,
        add_dot_0,
        load_i64(parsed, _SPEC_ALT),
        load_i64(parsed, _SPEC_NO_NEG_0),
    )
    if add_pct != 0:
        _buffer_char(text, 37)
    # Split "[-]digits[.fraction]tail" (parse_number).
    data = load_ptr(text, 0)
    length: int = load_i64(text, 8)
    parts = stack_alloc(_NUM_BYTES)
    _clear_number_parts(parts)
    position: int = 0
    if length > 0 and load_i8(data, 0) == 45:
        store_i64(parts, _NUM_NEGATIVE, 1)
        position = 1
    digits_start: int = position
    while position < length and _is_digit_byte(load_i8(data, position)) != 0:
        position = position + 1
    store_ptr(parts, _NUM_DIGITS, ptr_add(data, digits_start))
    store_i64(parts, _NUM_DIGITS_LEN, position - digits_start)
    if position < length and load_i8(data, position) == 46:
        store_i64(parts, _NUM_DECIMAL, 1)
        position = position + 1
    frac_start: int = position
    while position < length and _is_digit_byte(load_i8(data, position)) != 0:
        position = position + 1
    store_ptr(parts, _NUM_FRAC, ptr_add(data, frac_start))
    store_i64(parts, _NUM_FRAC_LEN, position - frac_start)
    store_ptr(parts, _NUM_TAIL, ptr_add(data, position))
    store_i64(parts, _NUM_TAIL_LEN, length - position)
    store_i64(parts, _NUM_TAIL_CHARS, length - position)
    grouping: int = load_i64(parsed, _SPEC_GROUPING)
    if grouping != 0 and load_i64(parsed, _SPEC_TYPE) != 110:
        store_i64(parts, _NUM_GROUP, 3)
        store_i64(parts, _NUM_SEPARATOR, grouping)
    store_i64(parts, _NUM_FRAC_SEPARATOR, load_i64(parsed, _SPEC_FRAC_GROUPING))
    result = _layout_number(parsed, spec, parts)
    _buffer_free(text)
    return result


def _format_float_value(value, spec, length: int, type_name):
    parsed = stack_alloc(_SPEC_BYTES)
    if _parse_format_spec(spec, length, parsed, 0, 62, type_name) != 0:
        return null()
    code: int = load_i64(parsed, _SPEC_TYPE)
    if code != 0 and code != 110 and _is_float_code(code) == 0:
        return _raise_unknown_code(code, type_name)
    return _format_float_parsed(py_float_to_f64(value), parsed, spec)


def _format_complex_value(value, spec, length: int, type_name):
    # complex.__format__ (format_complex_internal): both parts in the asked
    # form, the imaginary one always signed, then padded as one text.
    parsed = stack_alloc(_SPEC_BYTES)
    if _parse_format_spec(spec, length, parsed, 0, 62, type_name) != 0:
        return null()
    code: int = load_i64(parsed, _SPEC_TYPE)
    if code != 0 and code != 110 and (code == 37 or _is_float_code(code) == 0):
        return _raise_unknown_code(code, type_name)
    fill_offset: int = load_i64(parsed, _SPEC_FILL)
    fill_len: int = load_i64(parsed, _SPEC_FILL_LEN)
    fill = cstr(" ")
    if fill_offset >= 0:
        fill = ptr_add(spec, fill_offset)
    if fill_len == 1 and load_i8(fill, 0) == 48:
        return _raise_format_error(cstr("Zero padding is not allowed in complex format specifier"))
    align: int = load_i64(parsed, _SPEC_ALIGN)
    if align == 61:
        return _raise_format_error(cstr("'=' alignment flag is not allowed in complex format specifier"))
    width: int = load_i64(parsed, _SPEC_WIDTH)
    real: float = load_f64(value, 16)
    parentheses: int = 0
    imag_only: int = 0
    if code == 0:
        # Without a type the text is str()'s: no real part when it is +0,
        # else parentheses.  'r' keeps a whole number free of ".0".
        store_i64(parsed, _SPEC_TYPE, 114)
        if real == 0.0 and f64_signbit(real) == 0:
            imag_only = 1
        else:
            parentheses = 1
    store_i64(parsed, _SPEC_WIDTH, -1)
    first = null()
    if imag_only == 0:
        first = _format_float_parsed(real, parsed, spec)
        if ptr_is_null(first) != 0:
            return null()
        store_i64(parsed, _SPEC_SIGN, 43)
    second = _format_float_parsed(load_f64(value, 24), parsed, spec)
    if ptr_is_null(second) != 0:
        if ptr_is_null(first) == 0:
            py_decref(first)
        return null()
    size: int = py_str_byte_len(second) + 1 + 2 * parentheses
    if ptr_is_null(first) == 0:
        size = size + py_str_byte_len(first)
    total: int = size
    if width > size:
        total = width
    left: int = 0
    if align == 62:
        left = total - size
    elif align == 94:
        left = (total - size) // 2
    state = _buffer_new(size + (total - size) * fill_len + 8)
    result = null()
    if ptr_is_null(state) == 0:
        _buffer_fill(state, fill, fill_len, left)
        if parentheses != 0:
            _buffer_char(state, 40)
        if ptr_is_null(first) == 0:
            _append_pystr(state, first)
        _append_pystr(state, second)
        _buffer_char(state, 106)
        if parentheses != 0:
            _buffer_char(state, 41)
        _buffer_fill(state, fill, fill_len, total - size - left)
        result = _buffer_string(state)
        _buffer_free(state)
    if ptr_is_null(first) == 0:
        py_decref(first)
    py_decref(second)
    return result


def _format_str_value(value, spec, length: int, type_name):
    # str.__format__ (format_string_internal).
    parsed = stack_alloc(_SPEC_BYTES)
    if _parse_format_spec(spec, length, parsed, 115, 60, type_name) != 0:
        return null()
    code: int = load_i64(parsed, _SPEC_TYPE)
    if code != 115:
        return _raise_unknown_code(code, type_name)
    sign: int = load_i64(parsed, _SPEC_SIGN)
    if sign == 32:
        return _raise_format_error(cstr("Space not allowed in string format specifier"))
    if sign != 0:
        return _raise_format_error(cstr("Sign not allowed in string format specifier"))
    if load_i64(parsed, _SPEC_NO_NEG_0) != 0:
        return _raise_format_error(
            cstr("Negative zero coercion (z) not allowed in string format specifier")
        )
    if load_i64(parsed, _SPEC_ALT) != 0:
        return _raise_format_error(cstr("Alternate form (#) not allowed in string format specifier"))
    align: int = load_i64(parsed, _SPEC_ALIGN)
    if align == 61:
        return _raise_format_error(cstr("'=' alignment not allowed in string format specifier"))
    text = py_str_utf8(value)
    byte_len: int = py_str_byte_len(value)
    chars: int = _utf8_char_count(text, byte_len)
    precision: int = load_i64(parsed, _SPEC_PRECISION)
    if precision >= 0 and chars > precision:
        byte_len = _utf8_prefix_bytes(text, byte_len, precision)
        chars = precision
    width: int = load_i64(parsed, _SPEC_WIDTH)
    total: int = chars
    if width > chars:
        total = width
    left: int = 0
    if align == 62:
        left = total - chars
    elif align == 94:
        left = (total - chars) // 2
    right: int = total - chars - left
    fill_offset: int = load_i64(parsed, _SPEC_FILL)
    fill_len: int = load_i64(parsed, _SPEC_FILL_LEN)
    fill = cstr(" ")
    if fill_offset >= 0:
        fill = ptr_add(spec, fill_offset)
    state = _buffer_new(byte_len + (left + right) * fill_len + 8)
    if ptr_is_null(state) != 0:
        return null()
    _buffer_fill(state, fill, fill_len, left)
    _buffer_append(state, text, byte_len)
    _buffer_fill(state, fill, fill_len, right)
    result = _buffer_string(state)
    _buffer_free(state)
    return result


# Custom __format__ keeps every callback owner in one registered frame.
_FORMAT_METHOD = 0
_FORMAT_ARGS = 1
_FORMAT_SPEC = 2
_FORMAT_RESULT = 3
_FORMAT_ERROR = 4
_FORMAT_VALUE = 5
_FORMAT_SLOT_COUNT = 6

define_global_i32("pcc_format_callback_borrowed_map", -2)
define_global_i32("pcc_format_callback_owned_map", _FORMAT_SLOT_COUNT)
pcc_gc_root_copy_borrowed = extern("pcc_gc_root_copy_borrowed", (c_ptr, c_ptr), c_int64)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)


def _format_callback_drop(slots: c_ptr, index: int) -> None:
    pcc_gc_store_root(ptr_add(slots, index * C_POINTER_SIZE), null())


def _format_method(value):
    """``type(value).__format__`` bound to ``value``, or NULL. The one a class
    defines formats its instances; the class itself asks its metaclass, and
    the type object of a C extension has object's."""
    tag: int = _type_of(value)
    if (tag == PY_TYPE_NONE and ptr_eq(value, global_load_ptr("py_None")) == 0
            and pcc_capi_is_type_object_value(value) != 0):
        return null()
    if tag != PY_TYPE_CLASS:
        return py_obj_getattr(value, cstr("__format__"))
    if py_obj_special_state(value, cstr("__format__")) != 1:
        return null()
    metaclass = py_class_metaclass(value)
    if ptr_is_null(metaclass) != 0:
        return null()
    function = py_obj_getattr(metaclass, cstr("__format__"))
    py_decref(metaclass)
    if ptr_is_null(function) != 0:
        return null()
    bound = py_instance_bind_method(function, value, cstr("__format__"))
    py_decref(function)
    return bound


def _format_callback_body(slots: c_ptr, borrowed: c_ptr) -> int:
    # Inputs are borrowed; copy their actual registered slots before lookup.
    # The method does not exist until its empty owning frame is registered.
    if pcc_gc_root_copy_borrowed(ptr_add(slots, _FORMAT_VALUE * C_POINTER_SIZE), borrowed) < 0:
        py_runtime_error_if_unset(cstr("format callback"), cstr("format value owner copy failed"))
        return -1
    spec_slot = ptr_add(slots, _FORMAT_SPEC * C_POINTER_SIZE)
    if ptr_is_null(load_ptr(borrowed, C_POINTER_SIZE)) == 0:
        if pcc_gc_root_copy_borrowed(spec_slot, ptr_add(borrowed, C_POINTER_SIZE)) < 0:
            py_runtime_error_if_unset(cstr("format callback"), cstr("format spec owner copy failed"))
            return -1
    store_ptr(slots, _FORMAT_METHOD * C_POINTER_SIZE,
              _format_method(load_ptr(slots, _FORMAT_VALUE * C_POINTER_SIZE)))
    if ptr_is_null(load_ptr(slots, _FORMAT_METHOD * C_POINTER_SIZE)) != 0:
        # Preserve the existing missing-method fallback semantics.
        if py_err_occurred() != 0:
            py_clear_exception()
        store_ptr(slots, _FORMAT_RESULT * C_POINTER_SIZE, _format_value(
            load_ptr(slots, _FORMAT_VALUE * C_POINTER_SIZE), load_ptr(spec_slot, 0),
        ))
        return 0
    if ptr_is_null(load_ptr(spec_slot, 0)) != 0:
        store_ptr(spec_slot, 0, py_str_new(cstr(""), 0))
        if ptr_is_null(load_ptr(spec_slot, 0)) != 0:
            _format_require_result(null(), cstr("py_str_new"), cstr("format callback could not allocate an empty format spec"))
            return -1
    store_ptr(slots, _FORMAT_ARGS * C_POINTER_SIZE, py_tuple_new(1))
    if ptr_is_null(load_ptr(slots, _FORMAT_ARGS * C_POINTER_SIZE)) != 0:
        _format_require_result(null(), cstr("py_tuple_new"), cstr("format callback argument tuple allocation failed"))
        return -1
    py_tuple_set_item(load_ptr(slots, _FORMAT_ARGS * C_POINTER_SIZE), 0, load_ptr(spec_slot, 0))
    if py_err_occurred() != 0:
        return -1
    store_ptr(slots, _FORMAT_RESULT * C_POINTER_SIZE, py_obj_call(
        load_ptr(slots, _FORMAT_METHOD * C_POINTER_SIZE),
        load_ptr(slots, _FORMAT_ARGS * C_POINTER_SIZE), global_load_ptr("py_None"),
    ))
    if ptr_is_null(load_ptr(slots, _FORMAT_RESULT * C_POINTER_SIZE)) != 0:
        _format_require_result(null(), cstr("__format__"), cstr("format callback returned NULL without setting an exception"))
        return -1
    if py_str_check(load_ptr(slots, _FORMAT_RESULT * C_POINTER_SIZE)) == 0:
        py_raise_not_a_str(load_ptr(slots, _FORMAT_VALUE * C_POINTER_SIZE), cstr("__format__"), load_ptr(slots, _FORMAT_RESULT * C_POINTER_SIZE))
        return -1
    return 0


def _call_object_format(value, spec):
    # Register incoming addresses before any callback or owner-copy operation.
    borrowed = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, value)
    store_ptr(borrowed, C_POINTER_SIZE, spec)
    pcc_gc_frame_enter(global_addr("pcc_format_callback_borrowed_map"), borrowed)
    slots = stack_alloc(_FORMAT_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _FORMAT_SLOT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_format_callback_owned_map"), slots)
    status: int = _format_callback_body(slots, borrowed)
    # Preserve the original exception while decrefs can invoke arbitrary code.
    py_tls_exc_swap_slot(ptr_add(slots, _FORMAT_ERROR * C_POINTER_SIZE))
    store_ptr(borrowed, 0, null())
    store_ptr(borrowed, C_POINTER_SIZE, null())
    _format_callback_drop(slots, _FORMAT_ARGS)
    _format_callback_drop(slots, _FORMAT_SPEC)
    _format_callback_drop(slots, _FORMAT_METHOD)
    _format_callback_drop(slots, _FORMAT_VALUE)
    if status != 0:
        _format_callback_drop(slots, _FORMAT_RESULT)
    py_clear_exception()
    py_tls_exc_swap_slot(ptr_add(slots, _FORMAT_ERROR * C_POINTER_SIZE))
    result_slot = ptr_add(slots, _FORMAT_RESULT * C_POINTER_SIZE)
    # The result owner remains registered through all disposal above.
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(result_slot)


@c_abi_export("py_builtin_format")
def py_builtin_format(value, spec):
    """``format(value, format_spec)``: the spec is a str or str subclass."""
    if ptr_is_null(value) != 0 or ptr_is_null(spec) != 0:
        return null()
    if _type_of(spec) != PY_TYPE_STR and ptr_is_null(py_str_payload(spec)) != 0:
        state = _buffer_new(96)
        _buffer_cstr(state, cstr("format() argument 2 must be str, not "))
        if ptr_eq(spec, global_load_ptr("py_None")) != 0:
            # Argument Clinic names None itself, not its type.
            _buffer_cstr(state, cstr("None"))
        else:
            name = py_obj_type_name(spec)
            if ptr_is_null(name) == 0:
                _append_pystr(state, name)
                py_decref(name)
        return _raise_buffer_error(state, 3)
    return py_obj_format(value, spec)


@c_abi_export("py_obj_format")
def py_obj_format(value, spec):
    if ptr_is_null(value) != 0:
        return null()
    tag: int = _type_of(value)
    if (tag != PY_TYPE_INT and tag != PY_TYPE_BOOL and tag != PY_TYPE_FLOAT and tag != PY_TYPE_STR
            and tag != PY_TYPE_COMPLEX):
        return _call_object_format(value, spec)
    return _format_value(value, spec)


@c_abi_export("py_obj_format_for")
def py_obj_format_for(value, spec, subject):
    """py_obj_format of the exact ``value`` that ``subject``, an instance of
    a subtype, stands for: errors name the subtype."""
    name = py_obj_type_name(subject)
    if ptr_is_null(name) != 0:
        return null()
    result = _format_scalar(value, spec, py_str_utf8(name))
    py_decref(name)
    return result


def _scalar_type_name(tag: int):
    if tag == PY_TYPE_INT:
        return cstr("int")
    if tag == PY_TYPE_BOOL:
        return cstr("bool")
    if tag == PY_TYPE_FLOAT:
        return cstr("float")
    if tag == PY_TYPE_COMPLEX:
        return cstr("complex")
    return cstr("str")


def _format_value(value, spec):
    tag: int = _type_of(value)
    if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL or tag == PY_TYPE_FLOAT or tag == PY_TYPE_COMPLEX or tag == PY_TYPE_STR:
        return _format_scalar(value, spec, _scalar_type_name(tag))
    return py_obj_format_for(value, spec, value)


def _format_scalar(value, spec, type_name):
    # Ordinary scalar formatting and the existing object fallback.
    tag: int = _type_of(value)
    text = cstr("")
    length: int = 0
    none_obj = global_load_ptr("py_None")
    if ptr_is_null(spec) == 0 and ptr_eq(spec, none_obj) == 0 and _type_of(spec) == PY_TYPE_STR:
        text = py_str_utf8(spec)
        length = py_str_byte_len(spec)
    if length == 0:
        return py_obj_str(value)
    if tag == PY_TYPE_INT:
        return _format_int_value(value, text, length, type_name)
    if tag == PY_TYPE_BOOL:
        return _format_int_value(value, text, length, type_name)
    if tag == PY_TYPE_FLOAT:
        return _format_float_value(value, text, length, type_name)
    if tag == PY_TYPE_COMPLEX:
        return _format_complex_value(value, text, length, type_name)
    if tag == PY_TYPE_STR:
        return _format_str_value(value, text, length, type_name)
    payload = py_str_payload(value)
    if ptr_is_null(payload) == 0:
        exact = py_str_exact_copy(value)
        if ptr_is_null(exact) != 0:
            return null()
        result = _format_str_value(exact, text, length, type_name)
        py_decref(exact)
        return result
    # object.__format__ rejects any non-empty spec.
    state = _buffer_new(96)
    _buffer_cstr(state, cstr("unsupported format string passed to "))
    name = py_obj_type_name(value)
    if ptr_is_null(name) == 0:
        _append_pystr(state, name)
        py_decref(name)
    _buffer_cstr(state, cstr(".__format__"))
    return _raise_buffer_error(state, 3)


# --- printf-style % formatting (CPython 3.15 unicodeobject.c / bytesobject.c)

_PCT_LJUST = 1
_PCT_SIGN = 2
_PCT_BLANK = 4
_PCT_ALT = 8
_PCT_ZERO = 16

# Percent-format conversions share an explicit layout in every nested frame.
# Both incoming values are borrowed from live caller owners; a returned NEW
# value is always stored into one of the registered owning slots first.
_PERCENT_INPUT = 0
_PERCENT_OTHER = 1
_PERCENT_ARGUMENT = 2
_PERCENT_TEMP = 3
_PERCENT_METHOD = 4
_PERCENT_CALL_ARGS = 5
_PERCENT_RESULT = 6
_PERCENT_ERROR = 7
_PERCENT_SLOT_COUNT = 8

define_global_i32("pcc_percent_borrowed_map", -2)
define_global_i32("pcc_percent_owned_map", _PERCENT_SLOT_COUNT)
pcc_gc_root_copy = extern("pcc_gc_root_copy", (c_ptr, c_ptr), c_int64)
py_dict_get_default_slots = extern(
    "py_dict_get_default_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64
)
py_bytes_from_obj = extern("py_bytes_from_obj", (c_ptr,), c_ptr)


def _percent_frame_copy_inputs(slots: c_ptr, borrowed: c_ptr) -> int:
    index: int = 0
    while index < 2:
        offset: int = index * C_POINTER_SIZE
        if pcc_gc_root_copy_borrowed(ptr_add(slots, offset), ptr_add(borrowed, offset)) < 0:
            py_runtime_error_if_unset(cstr("percent format"), cstr("input owner copy failed"))
            return -1
        index = index + 1
    return 0


def _percent_copy(slots: c_ptr, index: int, source: c_ptr) -> int:
    if pcc_gc_root_copy(ptr_add(slots, index * C_POINTER_SIZE), source) < 0:
        py_runtime_error_if_unset(cstr("percent format"), cstr("argument owner copy failed"))
        return -1
    return 0


def _percent_drop(slots: c_ptr, index: int) -> None:
    # A conversion error survives finalizers from any temporary retirement.
    py_tls_exc_swap_slot(ptr_add(slots, _PERCENT_ERROR * C_POINTER_SIZE))
    _format_callback_drop(slots, index)
    py_clear_exception()
    py_tls_exc_swap_slot(ptr_add(slots, _PERCENT_ERROR * C_POINTER_SIZE))


def _percent_frame_finish(slots: c_ptr, borrowed: c_ptr, keep: int):
    py_tls_exc_swap_slot(ptr_add(slots, _PERCENT_ERROR * C_POINTER_SIZE))
    store_ptr(borrowed, 0, null())
    store_ptr(borrowed, C_POINTER_SIZE, null())
    index: int = _PERCENT_SLOT_COUNT - 1
    while index >= 0:
        if index != _PERCENT_ERROR and index != keep:
            _format_callback_drop(slots, index)
        index = index - 1
    py_clear_exception()
    py_tls_exc_swap_slot(ptr_add(slots, _PERCENT_ERROR * C_POINTER_SIZE))
    if keep < 0:
        pcc_gc_frame_leave(slots)
        pcc_gc_frame_leave(borrowed)
        return null()
    result_slot = ptr_add(slots, keep * C_POINTER_SIZE)
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(result_slot)


def _percent_next_argument_slots(slots: c_ptr, cursor: c_ptr) -> int:
    arguments = load_ptr(slots, _PERCENT_INPUT * C_POINTER_SIZE)
    if load_i64(cursor, _ARG_TUPLE) != 0:
        index: int = load_i64(cursor, _ARG_INDEX)
        count: int = py_tuple_len(arguments)
        if index >= count:
            _percent_not_enough(count)
            return -1
        # The input tuple is owned and immutable. Its traced owning field is
        # copied under the root-copy transaction before any conversion parks.
        if _percent_copy(slots, _PERCENT_ARGUMENT,
                ptr_add(arguments, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)) != 0:
            return -1
        store_i64(cursor, _ARG_INDEX, index + 1)
        store_i64(cursor, _ARG_LABEL, 1)
        store_i64(cursor, _ARG_NUMBER, index + 1)
    else:
        if load_i64(cursor, _ARG_SINGLE_USED) != 0:
            _percent_not_enough(1)
            return -1
        if _percent_copy(slots, _PERCENT_ARGUMENT,
                ptr_add(slots, _PERCENT_INPUT * C_POINTER_SIZE)) != 0:
            return -1
        store_i64(cursor, _ARG_SINGLE_USED, 1)
        store_i64(cursor, _ARG_LABEL, 0)
    store_i64(cursor, _ARG_OWNED, 1)
    return 0


def _percent_release_argument_slots(slots: c_ptr, cursor: c_ptr) -> None:
    _percent_drop(slots, _PERCENT_ARGUMENT)
    store_i64(cursor, _ARG_OWNED, 0)


def _percent_takes_keys(arguments, bytes_mode: int) -> int:
    """What ``format % arguments`` reads ``%(key)s`` from: 1 a dict, 2 another
    object with items (PyMapping_Check, but no tuple and no text), else 0."""
    if ptr_is_null(arguments) != 0 or is_tagged_int(arguments) != 0:
        return 0
    tag: int = _type_of(arguments)
    if tag == PY_TYPE_DICT:
        return 1
    if tag == PY_TYPE_LIST:
        return 2
    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        return 2 if bytes_mode == 0 else 0
    if tag == PY_TYPE_TUPLE or tag == PY_TYPE_STR or ptr_is_null(py_str_payload(arguments)) == 0:
        return 0
    if bytes_mode != 0 and (ptr_is_null(py_bytes_payload(arguments)) == 0 or ptr_is_null(py_bytearray_payload(arguments)) == 0):
        return 0
    if pcc_capi_is_cext_type_tag(tag) != 0:
        return 2 if PyMapping_Check(arguments) != 0 else 0
    return 2 if py_obj_special_present(arguments, cstr("__getitem__")) != 0 else 0


def _percent_mapping_argument_slots(slots: c_ptr, data: c_ptr, key_start: int,
                                    key_length: int, bytes_key: int, kind: int) -> int:
    key_slot = ptr_add(slots, _PERCENT_TEMP * C_POINTER_SIZE)
    if bytes_key != 0:
        store_ptr(key_slot, 0, py_bytes_new(ptr_add(data, key_start), key_length))
    else:
        store_ptr(key_slot, 0, py_str_new(ptr_add(data, key_start), key_length))
    if ptr_is_null(load_ptr(key_slot, 0)) != 0:
        return -1
    if kind != 1:
        store_ptr(slots, _PERCENT_ARGUMENT * C_POINTER_SIZE, py_obj_getitem(
            load_ptr(slots, _PERCENT_INPUT * C_POINTER_SIZE), load_ptr(key_slot, 0)))
        _percent_drop(slots, _PERCENT_TEMP)
        return -1 if ptr_is_null(load_ptr(slots, _PERCENT_ARGUMENT * C_POINTER_SIZE)) != 0 else 0
    # An empty registered owner supplies the old silent-NULL miss default.
    # The actual dict probe publishes its protected value directly to ARGUMENT.
    status: int = py_dict_get_default_slots(
        ptr_add(slots, _PERCENT_INPUT * C_POINTER_SIZE), key_slot,
        ptr_add(slots, _PERCENT_METHOD * C_POINTER_SIZE),
        ptr_add(slots, _PERCENT_ARGUMENT * C_POINTER_SIZE),
    )
    if status == 0 and ptr_is_null(load_ptr(slots, _PERCENT_ARGUMENT * C_POINTER_SIZE)) != 0:
        py_raise_owned(py_exc_new_with_value(4, load_ptr(key_slot, 0)))
        status = -1
    _percent_drop(slots, _PERCENT_TEMP)
    return status


# Argument cursor slots.  The label names the argument in error messages:
# 0 = the single non-tuple argument, 1 = tuple position, 2 = mapping key.
_ARG_INDEX = 0
_ARG_TUPLE = 8
_ARG_OWNED = 16
_ARG_LABEL = 24
_ARG_NUMBER = 32
_ARG_KEY = 40
_ARG_KEY_LEN = 48
_ARG_SINGLE_USED = 56
_ARG_BYTES = 64


def _buffer_decimal(state, value: int) -> None:
    if value < 0:
        _buffer_char(state, 45)
        value = 0 - value
    digits = stack_alloc(24)
    count: int = 0
    done: int = 0
    while done == 0:
        store_i8(digits, count, 48 + value % 10)
        value = value // 10
        count = count + 1
        if value == 0:
            done = 1
    while count > 0:
        count = count - 1
        _buffer_char(state, load_i8(digits, count))


def _is_heap_instance(value) -> int:
    """Whether ``value`` is an instance of a class statement's class."""
    if is_tagged_int(value) != 0:
        return 0
    tag: int = _type_of(value)
    if pcc_capi_is_cext_type_tag(tag) != 0:
        return 0
    return 1 if tag == PY_TYPE_INSTANCE or tag >= PY_TYPE_USER_CLASS_START else 0


def _append_type_name(state, value) -> None:
    borrowed = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, value)
    store_ptr(borrowed, C_POINTER_SIZE, null())
    pcc_gc_frame_enter(global_addr("pcc_percent_borrowed_map"), borrowed)
    slots = stack_alloc(_PERCENT_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _PERCENT_SLOT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_percent_owned_map"), slots)
    status: int = _percent_frame_copy_inputs(slots, borrowed)
    if status == 0:
        _append_type_name_body(state, load_ptr(slots, _PERCENT_INPUT * C_POINTER_SIZE), slots)
    _percent_frame_finish(slots, borrowed, -1)


def _slot_holds_str(slots: c_ptr, index: int) -> int:
    held = load_ptr(slots, index * C_POINTER_SIZE)
    if ptr_is_null(held) != 0 or _type_of(held) != PY_TYPE_STR:
        return 0
    return 1


def _append_type_name_body(state, value, slots: c_ptr) -> None:
    # The type's qualified name after its module, which is left out for
    # builtins and __main__; the name of a C type holds its module.
    if _is_heap_instance(value) != 0:
        # Every call can move the objects: each pointer is read from its
        # slot right before its use.
        store_ptr(slots, _PERCENT_METHOD * C_POINTER_SIZE, py_type_builtin(value))
        if ptr_is_null(load_ptr(slots, _PERCENT_METHOD * C_POINTER_SIZE)) == 0:
            store_ptr(slots, _PERCENT_TEMP * C_POINTER_SIZE,
                      py_obj_getattr(load_ptr(slots, _PERCENT_METHOD * C_POINTER_SIZE), cstr("__module__")))
            if py_err_occurred() != 0:
                py_clear_exception()
            store_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE,
                      py_obj_getattr(load_ptr(slots, _PERCENT_METHOD * C_POINTER_SIZE), cstr("__qualname__")))
        if py_err_occurred() != 0:
            py_clear_exception()
        if _slot_holds_str(slots, _PERCENT_RESULT) != 0:
            if _slot_holds_str(slots, _PERCENT_TEMP) != 0:
                text = py_str_utf8(load_ptr(slots, _PERCENT_TEMP * C_POINTER_SIZE))
                if strcmp(text, cstr("builtins")) != 0 and strcmp(text, cstr("__main__")) != 0:
                    _append_pystr(state, load_ptr(slots, _PERCENT_TEMP * C_POINTER_SIZE))
                    _buffer_char(state, 46)
            _append_pystr(state, load_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE))
            return
        pcc_gc_store_root(ptr_add(slots, _PERCENT_RESULT * C_POINTER_SIZE), null())
        value = load_ptr(slots, _PERCENT_INPUT * C_POINTER_SIZE)
    store_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE, py_obj_type_name(value))
    name = load_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE)
    if ptr_is_null(name) == 0:
        _append_pystr(state, name)


def _percent_not_enough(count: int) -> None:
    state = _buffer_new(64)
    _buffer_cstr(state, cstr("not enough arguments for format string (got "))
    _buffer_decimal(state, count)
    _buffer_char(state, 41)
    _raise_buffer_error(state, 3)


def _percent_error_at(message, position: int) -> int:
    # ValueError "<message> at position N" (N = the '%' offset).
    state = _buffer_new(96)
    _buffer_cstr(state, message)
    _buffer_cstr(state, cstr(" at position "))
    _buffer_decimal(state, position)
    _raise_buffer_error(state, 2)
    return -1


def _percent_place(data, at: int, bytes_mode: int) -> int:
    """The position that an error names: str formatting counts characters."""
    return at if bytes_mode != 0 else _utf8_char_count(data, at)


def _percent_digits(data, position: int, limit: int) -> int:
    """The number at ``position``, or -1 when it is more than ``limit``."""
    value: int = 0
    while load_i8(data, position) >= 48 and load_i8(data, position) <= 57:
        digit: int = load_i8(data, position) - 48
        if value > (limit - digit) // 10:
            return -1
        value = value * 10 + digit
        position = position + 1
    return value


def _percent_unexpected(data, percent: int, at: int, bytes_mode: int) -> int:
    """ValueError for the character at ``at``, which is no conversion."""
    code: int = load_i8(data, at) & 255
    message = _buffer_new(128)
    if (code >= 65 and code <= 90) or (code >= 97 and code <= 122):
        _buffer_cstr(message, cstr("unsupported format %"))
        _buffer_char(message, code)
        _buffer_cstr(message, cstr(" at position "))
        _buffer_decimal(message, _percent_place(data, percent, bytes_mode))
        _raise_buffer_error(message, 2)
        return -1
    _buffer_cstr(message, cstr("stray % at position "))
    _buffer_decimal(message, _percent_place(data, percent, bytes_mode))
    _buffer_cstr(message, cstr(" or unexpected format character "))
    width: int = 1
    if bytes_mode == 0 and code >= 192:
        width = 2 if code < 224 else (3 if code < 240 else 4)
    shown: int = 1 if code >= 32 and code < 127 else 0
    if width > 1:
        character = py_str_new(ptr_add(data, at), width)
        if ptr_is_null(character) == 0:
            shown = py_str_isprintable(character)
            py_decref(character)
        code = _utf8_decode(data, at, width)
    if shown != 0:
        quote: int = 34 if code == 39 else 39
        _buffer_char(message, quote)
        _buffer_append(message, ptr_add(data, at), width)
        _buffer_char(message, quote)
        if width > 1:
            _buffer_cstr(message, cstr(" ("))
    if bytes_mode != 0 and shown == 0:
        _buffer_cstr(message, cstr("with code 0x"))
        _buffer_hex(message, code, 2, 97)
    elif shown == 0 or width > 1:
        _buffer_cstr(message, cstr("U+"))
        _buffer_hex(message, code, 4, 65)
        if shown != 0:
            _buffer_char(message, 41)
    _buffer_cstr(message, cstr(" at position "))
    _buffer_decimal(message, _percent_place(data, at, bytes_mode))
    _raise_buffer_error(message, 2)
    return -1


def _buffer_hex(state, value: int, digits: int, first_letter: int) -> None:
    """``value`` in base 16, with zeros up to ``digits``."""
    text = stack_alloc(72)
    start: int = _small_int_digits(text, value, 16, first_letter)
    _buffer_repeat(state, 48, digits - (71 - start))
    _buffer_append(state, ptr_add(text, start), 71 - start)


def _percent_arg_error(kind: int, data, cursor, message) -> int:
    # Raise ``kind`` with "format argument N: <message>"; frees ``message``.
    state = _buffer_new(96 + load_i64(message, 8))
    _buffer_cstr(state, cstr("format argument"))
    label: int = load_i64(cursor, _ARG_LABEL)
    if label == 1:
        _buffer_char(state, 32)
        _buffer_decimal(state, load_i64(cursor, _ARG_NUMBER))
    elif label == 2:
        _buffer_cstr(state, cstr(" '"))
        _buffer_append(
            state,
            ptr_add(data, load_i64(cursor, _ARG_KEY)),
            load_i64(cursor, _ARG_KEY_LEN),
        )
        _buffer_char(state, 39)
    _buffer_cstr(state, cstr(": "))
    _buffer_append(state, load_ptr(message, 0), load_i64(message, 8))
    _buffer_free(message)
    _raise_buffer_error(state, kind)
    return -1


def _percent_type_error(data, cursor, conversion: int, requirement, value) -> int:
    # "format argument 2: %x requires an integer, not float"
    message = _buffer_new(96)
    _buffer_char(message, 37)
    _buffer_char(message, conversion)
    _buffer_cstr(message, cstr(" requires "))
    _buffer_cstr(message, requirement)
    _buffer_cstr(message, cstr(", not "))
    _append_type_name(message, value)
    return _percent_arg_error(3, data, cursor, message)


_PERCENT_AS_INDEX = 0
_PERCENT_AS_INT = 1
_PERCENT_AS_FLOAT = 2


def _percent_converted(slots: c_ptr, kind: int) -> int:
    """Convert the input through its class's number methods into the TEMP slot.

    1 when converted. 0 when the object is no such number, or its conversion
    raised TypeError: the caller then names what the format requires. -1 when
    the conversion raised anything else."""
    argument = load_ptr(slots, _PERCENT_INPUT * C_POINTER_SIZE)
    if PyNumber_Check(argument) == 0:
        return 0
    if kind == _PERCENT_AS_INDEX:
        store_ptr(slots, _PERCENT_TEMP * C_POINTER_SIZE, PyNumber_Index(argument))
    elif kind == _PERCENT_AS_INT:
        store_ptr(slots, _PERCENT_TEMP * C_POINTER_SIZE, PyNumber_Long(argument))
    else:
        store_ptr(slots, _PERCENT_TEMP * C_POINTER_SIZE, PyNumber_Float(argument))
    if ptr_is_null(load_ptr(slots, _PERCENT_TEMP * C_POINTER_SIZE)) == 0:
        return 1
    if py_exc_matches(py_current_exception(), py_exc_builtin_class(3)) == 0:  # TypeError
        return -1
    py_clear_exception()
    return 0


def _percent_converted_value(slots: c_ptr) -> c_ptr:
    value = load_ptr(slots, _PERCENT_TEMP * C_POINTER_SIZE)
    number = py_number_payload(value)
    if ptr_is_null(number) == 0:
        return number
    return value


def _percent_star(arguments, cursor: c_ptr, data, spec, slot: int) -> int:
    borrowed = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, arguments)
    store_ptr(borrowed, C_POINTER_SIZE, null())
    pcc_gc_frame_enter(global_addr("pcc_percent_borrowed_map"), borrowed)
    slots = stack_alloc(_PERCENT_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _PERCENT_SLOT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_percent_owned_map"), slots)
    status: int = _percent_frame_copy_inputs(slots, borrowed)
    if status == 0:
        status = _percent_star_body(load_ptr(slots, _PERCENT_INPUT * C_POINTER_SIZE), cursor, data, spec, slot, slots)
    _percent_frame_finish(slots, borrowed, -1)
    return status


def _percent_star_body(arguments, cursor: c_ptr, data, spec, slot: int, slots: c_ptr) -> int:
    # A '*' width (slot 8) or precision (slot 16) from the next argument. The
    # one argument that is no tuple is for the conversion, so none is left.
    if load_i64(cursor, _ARG_TUPLE) == 0:
        _percent_not_enough(1)
        return -1
    if _percent_next_argument_slots(slots, cursor) != 0:
        return -1
    argument = load_ptr(slots, _PERCENT_ARGUMENT * C_POINTER_SIZE)
    number = py_number_payload(argument)
    if ptr_is_null(number) == 0 and _type_of(number) != PY_TYPE_FLOAT:
        argument = number
    tag: int = _type_of(argument)
    if tag != PY_TYPE_INT and tag != PY_TYPE_BOOL:
        message = _buffer_new(64)
        _buffer_cstr(message, cstr("* requires int, not "))
        _append_type_name(message, argument)
        _percent_release_argument_slots(slots, cursor)
        return _percent_arg_error(3, data, cursor, message)
    value: int = 0
    too_big: int = 0
    if tag == PY_TYPE_BOOL:
        if ptr_eq(argument, global_load_ptr("py_True")) != 0:
            value = 1
    else:
        overflow = stack_alloc(8)
        store_i64(overflow, 0, 0)
        value = py_int_to_i64(argument, overflow)
        if load_i32(overflow, 0) != 0:
            too_big = 1
        elif slot == 8 and value == -9223372036854775808:
            # Negating it, as a left-justified width does, has no result.
            too_big = 1
        elif slot == 16 and (value > 2147483647 or value < -2147483648):
            too_big = 1
    _percent_release_argument_slots(slots, cursor)
    if too_big != 0:
        message = _buffer_new(32)
        if slot == 8:
            _buffer_cstr(message, cstr("too big for width"))
        else:
            _buffer_cstr(message, cstr("too big for precision"))
        return _percent_arg_error(15, data, cursor, message)
    store_i64(spec, slot, value)
    return 0


def _percent_output_number(output, text, length: int, flags: int, width: int, conversion: int) -> int:
    # unicode_format_arg_output for a numeric conversion: the sign (and a
    # '#' base prefix) precede zero padding but follow space padding.
    fill: int = 32
    if (flags & _PCT_ZERO) != 0:
        fill = 48
    position: int = 0
    sign_char: int = 0
    has_sign: int = 1
    first: int = 0
    if length > 0:
        first = load_i8(text, 0)
    if first == 45 or first == 43:
        sign_char = first
        length = length - 1
        position = 1
    elif (flags & _PCT_SIGN) != 0:
        sign_char = 43
    elif (flags & _PCT_BLANK) != 0:
        sign_char = 32
    else:
        has_sign = 0
    if width < length:
        width = length
    if has_sign != 0:
        if fill != 32:
            _buffer_char(output, sign_char)
        if width > length:
            width = width - 1
    prefixed: int = 0
    if (flags & _PCT_ALT) != 0 and (conversion == 120 or conversion == 88 or conversion == 111):
        prefixed = 1
        if fill != 32:
            _buffer_append(output, ptr_add(text, position), 2)
            position = position + 2
        width = width - 2
        if width < 0:
            width = 0
        length = length - 2
    if width > length and (flags & _PCT_LJUST) == 0:
        _buffer_repeat(output, fill, width - length)
        width = length
    if fill == 32:
        if has_sign != 0:
            _buffer_char(output, sign_char)
        if prefixed != 0:
            _buffer_append(output, ptr_add(text, position), 2)
            position = position + 2
    _buffer_append(output, ptr_add(text, position), length)
    if width > length:
        _buffer_repeat(output, 32, width - length)
    return 0


def _percent_output_text(output, text, byte_len: int, flags: int, width: int, precision: int, count_chars: int) -> int:
    # %s / %r / %a / %c: precision truncates, width pads with spaces; both
    # count characters in str formatting and bytes in bytes formatting.
    length: int = byte_len
    if count_chars != 0:
        length = _utf8_char_count(text, byte_len)
    if precision >= 0 and length > precision:
        if count_chars != 0:
            byte_len = _utf8_prefix_bytes(text, byte_len, precision)
        else:
            byte_len = precision
        length = precision
    padding: int = 0
    if width > length:
        padding = width - length
    if (flags & _PCT_LJUST) == 0:
        _buffer_repeat(output, 32, padding)
    _buffer_append(output, text, byte_len)
    if (flags & _PCT_LJUST) != 0:
        _buffer_repeat(output, 32, padding)
    return 0


def _percent_integer(output, argument, data, cursor, conversion: int, flags: int, width: int, precision: int) -> int:
    borrowed = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, argument)
    store_ptr(borrowed, C_POINTER_SIZE, null())
    pcc_gc_frame_enter(global_addr("pcc_percent_borrowed_map"), borrowed)
    slots = stack_alloc(_PERCENT_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _PERCENT_SLOT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_percent_owned_map"), slots)
    status: int = _percent_frame_copy_inputs(slots, borrowed)
    if status == 0:
        status = _percent_integer_body(output, load_ptr(slots, _PERCENT_INPUT * C_POINTER_SIZE), data, cursor, conversion, flags, width, precision, slots)
    _percent_frame_finish(slots, borrowed, -1)
    return status


def _percent_integer_body(output, argument, data, cursor, conversion: int, flags: int, width: int, precision: int, slots: c_ptr) -> int:
    # mainformatlong + _PyUnicode_FormatLong.
    hexish: int = 0
    if conversion == 120 or conversion == 88 or conversion == 111:
        hexish = 1
    number = py_number_payload(argument)
    if ptr_is_null(number) == 0 and (hexish == 0 or _type_of(number) != PY_TYPE_FLOAT):
        # An int (or for %d a float) subclass instance formats as its
        # value, which the leased argument keeps alive. %x of a float
        # subclass keeps it for the TypeError naming its type.
        argument = number
    tag: int = _type_of(argument)
    value = argument
    owned: int = 0
    if tag == PY_TYPE_FLOAT and hexish == 0:
        store_ptr(slots, _PERCENT_TEMP * C_POINTER_SIZE,
                  py_int_from_f64_exact(py_float_to_f64(argument)))
        value = load_ptr(slots, _PERCENT_TEMP * C_POINTER_SIZE)
        if ptr_is_null(value) != 0:
            return -1
        owned = 1
    elif tag != PY_TYPE_INT and tag != PY_TYPE_BOOL:
        converted: int = 0
        if hexish != 0:
            converted = _percent_converted(slots, _PERCENT_AS_INDEX)
        else:
            converted = _percent_converted(slots, _PERCENT_AS_INT)
        if converted < 0:
            return -1
        if converted == 0:
            argument = load_ptr(slots, _PERCENT_INPUT * C_POINTER_SIZE)
            if hexish != 0:
                return _percent_type_error(data, cursor, conversion, cstr("an integer"), argument)
            return _percent_type_error(data, cursor, conversion, cstr("a real number"), argument)
        value = _percent_converted_value(slots)
        owned = 1
    base: int = 10
    if conversion == 120 or conversion == 88:
        base = 16
    elif conversion == 111:
        base = 8
    meta = stack_alloc(24)
    digits_text = _int_digit_text(value, base, meta)
    if owned != 0:
        _percent_drop(slots, _PERCENT_TEMP)
    if ptr_is_null(digits_text) != 0:
        if py_err_occurred() == 0:  # else the digit limit refused it
            py_raise_owned(py_exc_new(19, cstr("out of memory")))
        return -1
    count: int = load_i64(meta, 16)
    body = _buffer_new(count + precision + 8)
    if load_i64(meta, 0) != 0:
        _buffer_char(body, 45)
    if (flags & _PCT_ALT) != 0 and base != 10:
        _buffer_char(body, 48)
        if conversion == 111:
            _buffer_char(body, 111)
        else:
            _buffer_char(body, conversion)
    if precision > count:
        _buffer_repeat(body, 48, precision - count)
    source = ptr_add(digits_text, load_i64(meta, 8))
    index: int = 0
    while index < count:
        byte: int = load_i8(source, index)
        if conversion == 88 and byte >= 97 and byte <= 102:
            byte = byte - 32
        _buffer_char(body, byte)
        index = index + 1
    free(digits_text)
    _percent_output_number(output, load_ptr(body, 0), load_i64(body, 8), flags, width, conversion)
    _buffer_free(body)
    return 0


def _percent_float_of_object(argument, data, cursor, conversion: int, target) -> int:
    borrowed = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, argument)
    store_ptr(borrowed, C_POINTER_SIZE, null())
    pcc_gc_frame_enter(global_addr("pcc_percent_borrowed_map"), borrowed)
    slots = stack_alloc(_PERCENT_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _PERCENT_SLOT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_percent_owned_map"), slots)
    status: int = _percent_frame_copy_inputs(slots, borrowed)
    if status == 0:
        converted: int = _percent_converted(slots, _PERCENT_AS_FLOAT)
        if converted > 0:
            store_f64(target, 0, py_float_to_f64(_percent_converted_value(slots)))
        elif converted < 0:
            status = -1
        else:
            status = _percent_type_error(
                data, cursor, conversion, cstr("a real number"),
                load_ptr(slots, _PERCENT_INPUT * C_POINTER_SIZE),
            )
    _percent_frame_finish(slots, borrowed, -1)
    return status


def _percent_float(output, argument, data, cursor, conversion: int, flags: int, width: int, precision: int) -> int:
    # formatfloat: PyOS_double_to_string(x, conversion, precision, alt).
    number = py_number_payload(argument)
    if ptr_is_null(number) == 0:
        argument = number
    tag: int = _type_of(argument)
    value: float = 0.0
    if tag == PY_TYPE_FLOAT:
        value = py_float_to_f64(argument)
    elif tag == PY_TYPE_INT or tag == PY_TYPE_BOOL:
        value = _int_to_double(argument)
        if py_err_occurred() != 0:
            return -1
    else:
        converted = stack_alloc(8)
        if _percent_float_of_object(argument, data, cursor, conversion, converted) != 0:
            return -1
        value = load_f64(converted, 0)
    if precision < 0:
        precision = 6
    body = _buffer_new(precision + 64)
    alt: int = 0
    if (flags & _PCT_ALT) != 0:
        alt = 1
    _float_text(body, value, conversion, precision, 0, 0, alt, 0)
    _percent_output_number(output, load_ptr(body, 0), load_i64(body, 8), flags, width, conversion)
    _buffer_free(body)
    return 0


def _percent_char(output, argument, data, cursor, flags: int, width: int, bytes_mode: int) -> int:
    borrowed = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, argument)
    store_ptr(borrowed, C_POINTER_SIZE, null())
    pcc_gc_frame_enter(global_addr("pcc_percent_borrowed_map"), borrowed)
    slots = stack_alloc(_PERCENT_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _PERCENT_SLOT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_percent_owned_map"), slots)
    status: int = _percent_frame_copy_inputs(slots, borrowed)
    if status == 0:
        status = _percent_char_body(output, load_ptr(slots, _PERCENT_INPUT * C_POINTER_SIZE), data, cursor, flags, width, bytes_mode, slots)
    _percent_frame_finish(slots, borrowed, -1)
    return status


def _percent_char_body(output, argument, data, cursor, flags: int, width: int, bytes_mode: int, slots: c_ptr) -> int:
    number = py_number_payload(argument)
    if ptr_is_null(number) == 0 and _type_of(number) != PY_TYPE_FLOAT:
        # An int subclass instance is the code point it holds.
        argument = number
    elif bytes_mode == 0 and ptr_is_null(py_str_payload(argument)) == 0:
        # As is a str subclass instance the text it holds.
        argument = py_str_payload(argument)
    elif bytes_mode != 0 and ptr_is_null(py_bytes_payload(argument)) == 0:
        argument = py_bytes_payload(argument)
    tag: int = _type_of(argument)
    if bytes_mode != 0:
        if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
            store_ptr(slots, _PERCENT_TEMP * C_POINTER_SIZE, py_bytes_from_obj(argument))
            copied = load_ptr(slots, _PERCENT_TEMP * C_POINTER_SIZE)
            if ptr_is_null(copied) != 0:
                return -1
            payload = _bytes_payload(copied)
            payload_length: int = _bytes_payload_length(copied)
            if payload_length != 1:
                message = _buffer_new(96)
                _buffer_cstr(
                    message,
                    cstr("%c requires an integer in range(256) or a single byte, not a bytes object of length "),
                )
                _buffer_decimal(message, payload_length)
                return _percent_arg_error(3, data, cursor, message)
            return _percent_output_text(output, payload, 1, flags, width, -1, 0)
        if tag != PY_TYPE_INT and tag != PY_TYPE_BOOL:
            byte_converted: int = _percent_converted(slots, _PERCENT_AS_INDEX)
            if byte_converted < 0:
                return -1
            if byte_converted == 0:
                return _percent_type_error(
                    data, cursor, 99, cstr("an integer in range(256) or a single byte"),
                    load_ptr(slots, _PERCENT_INPUT * C_POINTER_SIZE),
                )
            argument = _percent_converted_value(slots)
        overflow = stack_alloc(8)
        store_i64(overflow, 0, 0)
        byte_value: int = py_int_to_i64(argument, overflow)
        if load_i32(overflow, 0) != 0 or byte_value < 0 or byte_value > 255:
            message = _buffer_new(48)
            _buffer_cstr(message, cstr("%c argument not in range(256)"))
            return _percent_arg_error(15, data, cursor, message)
        one = stack_alloc(1)
        store_i8(one, 0, byte_value)
        return _percent_output_text(output, one, 1, flags, width, -1, 0)
    if tag == PY_TYPE_STR:
        text = py_str_utf8(argument)
        byte_len: int = py_str_byte_len(argument)
        chars: int = _utf8_char_count(text, byte_len)
        if chars != 1:
            message = _buffer_new(96)
            _buffer_cstr(
                message,
                cstr("%c requires an integer or a unicode character, not a string of length "),
            )
            _buffer_decimal(message, chars)
            return _percent_arg_error(3, data, cursor, message)
        return _percent_output_text(output, text, byte_len, flags, width, -1, 1)
    if tag != PY_TYPE_INT and tag != PY_TYPE_BOOL:
        converted: int = _percent_converted(slots, _PERCENT_AS_INDEX)
        if converted < 0:
            return -1
        if converted == 0:
            return _percent_type_error(
                data, cursor, 99, cstr("an integer or a unicode character"),
                load_ptr(slots, _PERCENT_INPUT * C_POINTER_SIZE),
            )
        argument = _percent_converted_value(slots)
    overflow2 = stack_alloc(8)
    store_i64(overflow2, 0, 0)
    point: int = py_int_to_i64(argument, overflow2)
    if load_i32(overflow2, 0) != 0 or point < 0 or point > 1114111:
        message = _buffer_new(48)
        _buffer_cstr(message, cstr("%c argument not in range(0x110000)"))
        return _percent_arg_error(15, data, cursor, message)
    store_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE, py_chr_from_i64(point))
    character = load_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE)
    if ptr_is_null(character) != 0:
        return -1
    rc: int = _percent_output_text(
        output, py_str_utf8(character), py_str_byte_len(character), flags, width, -1, 1
    )
    _percent_drop(slots, _PERCENT_RESULT)
    return rc


def _percent_text(output, argument, data, cursor, conversion: int, flags: int, width: int,
                  precision: int, bytes_mode: int, final_slot: c_ptr) -> int:
    borrowed = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, argument)
    store_ptr(borrowed, C_POINTER_SIZE, null())
    pcc_gc_frame_enter(global_addr("pcc_percent_borrowed_map"), borrowed)
    slots = stack_alloc(_PERCENT_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _PERCENT_SLOT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_percent_owned_map"), slots)
    status: int = _percent_frame_copy_inputs(slots, borrowed)
    if status == 0:
        status = _percent_text_body(output, load_ptr(slots, _PERCENT_INPUT * C_POINTER_SIZE), data, cursor,
                                    conversion, flags, width, precision, bytes_mode, slots, final_slot)
    _percent_frame_finish(slots, borrowed, -1)
    return status


def _percent_text_body(output, argument, data, cursor, conversion: int, flags: int, width: int,
                       precision: int, bytes_mode: int, slots: c_ptr, final_slot: c_ptr) -> int:
    if bytes_mode != 0 and (conversion == 115 or conversion == 98):
        argument_tag: int = _type_of(argument)
        if argument_tag == PY_TYPE_BYTES or argument_tag == PY_TYPE_BYTEARRAY or argument_tag == PY_TYPE_MEMORYVIEW:
            # Materialize through the rooted buffer constructor. A view owner
            # alone cannot keep an interior base-object address from moving.
            store_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE, py_bytes_from_obj(argument))
            copied = load_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE)
            if ptr_is_null(copied) != 0:
                return -1
            return _percent_output_text(
                output, _bytes_payload(copied), _bytes_payload_length(copied), flags, width, precision, 0
            )
        # Only an object with __bytes__ converts; bytes(5) would be five NULs.
        converted = null()
        tag: int = _type_of(argument)
        cext_argument: int = pcc_capi_is_cext_type_tag(tag)
        if cext_argument == 0 and (tag == PY_TYPE_INSTANCE or tag >= PY_TYPE_USER_CLASS_START):
            # The class's own __bytes__. Whatever its lookup raises is raised
            # here, so only an absent method reaches the TypeError below.
            handled = stack_alloc(8)
            store_i64(handled, 0, 0)
            store_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE, py_user_special_dispatch(
                argument, cstr("__bytes__"), null(), null(), 0, 0, null(), handled))
            converted = load_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE)
            if ptr_is_null(converted) != 0 and load_i64(handled, 0) != 0:
                return -1
        elif cext_argument != 0:
            store_ptr(slots, _PERCENT_METHOD * C_POINTER_SIZE,
                      py_obj_getattr(argument, cstr("__bytes__")))
            method = load_ptr(slots, _PERCENT_METHOD * C_POINTER_SIZE)
            if ptr_is_null(method) == 0:
                store_ptr(slots, _PERCENT_CALL_ARGS * C_POINTER_SIZE, py_tuple_new(0))
                if ptr_is_null(load_ptr(slots, _PERCENT_CALL_ARGS * C_POINTER_SIZE)) != 0:
                    return -1
                store_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE, py_obj_call(
                    load_ptr(slots, _PERCENT_METHOD * C_POINTER_SIZE),
                    load_ptr(slots, _PERCENT_CALL_ARGS * C_POINTER_SIZE), global_load_ptr("py_None"),
                ))
                _percent_drop(slots, _PERCENT_CALL_ARGS)
                _percent_drop(slots, _PERCENT_METHOD)
                converted = load_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE)
                if ptr_is_null(converted) != 0:
                    return -1
            elif py_err_occurred() != 0:
                py_clear_exception()
            if ptr_is_null(converted) != 0:
                # A C type without __bytes__ gives the bytes of its buffer.
                if PyObject_CheckBuffer(argument) != 0:
                    store_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE, PyBytes_FromObject(argument))
                    converted = load_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE)
                    if ptr_is_null(converted) != 0:
                        return -1
        converted_tag: int = -1
        if ptr_is_null(converted) == 0:
            converted_tag = _type_of(converted)
        if converted_tag != PY_TYPE_BYTES and converted_tag != PY_TYPE_BYTEARRAY and converted_tag != PY_TYPE_MEMORYVIEW:
            if ptr_is_null(converted) == 0:
                _percent_drop(slots, _PERCENT_RESULT)
            message = _buffer_new(96)
            _buffer_cstr(
                message,
                cstr("%b requires a bytes-like object, or an object that implements __bytes__, not "),
            )
            _append_type_name(message, argument)
            return _percent_arg_error(3, data, cursor, message)
        # Preserve the existing accepted bytes-like custom-result set, but
        # never traverse an unleased memoryview base before taking its copy.
        store_ptr(slots, _PERCENT_TEMP * C_POINTER_SIZE, py_bytes_from_obj(converted))
        copied_result = load_ptr(slots, _PERCENT_TEMP * C_POINTER_SIZE)
        if ptr_is_null(copied_result) != 0:
            return -1
        rc: int = _percent_output_text(
            output,
            _bytes_payload(copied_result),
            _bytes_payload_length(copied_result),
            flags,
            width,
            precision,
            0,
        )
        _percent_drop(slots, _PERCENT_RESULT)
        return rc
    if conversion == 115 and _type_of(argument) == PY_TYPE_STR:
        if _percent_copy(slots, _PERCENT_RESULT,
                ptr_add(slots, _PERCENT_INPUT * C_POINTER_SIZE)) != 0:
            return -1
    else:
        if conversion == 115:
            store_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE, py_obj_str(argument))
        elif conversion == 114 and bytes_mode == 0:
            store_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE, py_obj_repr(argument))
        else:
            store_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE, py_obj_ascii(argument))
    rendered = load_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE)
    if ptr_is_null(rendered) != 0 or (
            _type_of(rendered) != PY_TYPE_STR and ptr_is_null(py_str_payload(rendered)) != 0):
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(3, cstr("format argument cannot be converted to string")))
        return -1
    # A text callback can return a str subclass. Keep its owner distinct
    # from the exact backing string used for counting and copying bytes.
    text = rendered
    if _type_of(rendered) != PY_TYPE_STR:
        store_ptr(slots, _PERCENT_TEMP * C_POINTER_SIZE, py_str_exact_copy(rendered))
        text = load_ptr(slots, _PERCENT_TEMP * C_POINTER_SIZE)
        if ptr_is_null(text) != 0:
            return -1
    size: int = py_str_byte_len(text)
    # CPython can publish the last nonempty, unmodified conversion itself
    # when the writer is empty. Give the outer frame an independent owner
    # before retiring this callback's references or checking excess args.
    if (ptr_is_null(final_slot) == 0 and size > 0
            and (flags & (_PCT_SIGN | _PCT_BLANK)) == 0):
        chars: int = size
        if width > 0 or precision >= 0:
            chars = _utf8_char_count(py_str_utf8(text), size)
        if width <= chars and (precision < 0 or precision >= chars):
            if pcc_gc_root_copy(final_slot, ptr_add(slots, _PERCENT_RESULT * C_POINTER_SIZE)) < 0:
                py_runtime_error_if_unset(cstr("percent format"), cstr("result owner copy failed"))
                return -1
            return 0
    rc2: int = _percent_output_text(
        output,
        py_str_utf8(text),
        size,
        flags,
        width,
        precision,
        1 - bytes_mode,
    )
    _percent_drop(slots, _PERCENT_RESULT)
    return rc2


def _bytes_payload(value):
    tag: int = _type_of(value)
    if tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_MEMORYVIEW:
        return py_bytes_data_ptr(value)
    if tag == PY_TYPE_BYTES:
        return ptr_add(value, 24)
    held = py_bytes_payload(value)
    if ptr_is_null(held) == 0:
        return ptr_add(held, 24)
    return null()


def _bytes_payload_length(value) -> int:
    tag: int = _type_of(value)
    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        return load_i64(value, 16)
    if tag == PY_TYPE_MEMORYVIEW:
        return py_bytes_len(value)
    held = py_bytes_payload(value)
    if ptr_is_null(held) == 0:
        return load_i64(held, 16)
    return -1





py_bytes_payload = extern("py_bytes_payload", (c_ptr,), c_ptr)
py_tuple_payload = extern("py_tuple_payload", (c_ptr,), c_ptr)


def _format_percent(data: c_ptr, length: int, arguments, bytes_mode: int):
    # An instance of a tuple subclass gives its items, as a tuple does. The
    # caller's reference to the instance keeps its payload alive.
    items = py_tuple_payload(arguments)
    if ptr_is_null(items) == 0:
        arguments = items
    borrowed = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, arguments)
    store_ptr(borrowed, C_POINTER_SIZE, null())
    pcc_gc_frame_enter(global_addr("pcc_percent_borrowed_map"), borrowed)
    slots = stack_alloc(_PERCENT_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _PERCENT_SLOT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_percent_owned_map"), slots)
    status: int = _percent_frame_copy_inputs(slots, borrowed)
    if status == 0:
        status = _format_percent_body(data, length, load_ptr(slots, _PERCENT_INPUT * C_POINTER_SIZE), bytes_mode, slots)
    keep: int = -1
    if status == 0:
        keep = _PERCENT_RESULT
    return _percent_frame_finish(slots, borrowed, keep)


def _format_percent_body(data: c_ptr, length: int, arguments, bytes_mode: int, slots: c_ptr):
    output = _buffer_new(length + 64)
    if ptr_is_null(output) != 0:
        py_raise_owned(py_exc_new(19, cstr("out of memory")))
        return -1
    cursor = stack_alloc(_ARG_BYTES)
    offset: int = 0
    while offset < _ARG_BYTES:
        store_i64(cursor, offset, 0)
        offset = offset + 8
    spec = stack_alloc(24)
    arguments_tag: int = _type_of(arguments)
    is_mapping: int = _percent_takes_keys(arguments, bytes_mode)
    if arguments_tag == PY_TYPE_TUPLE:
        store_i64(cursor, _ARG_TUPLE, 1)
    used_key: int = 0
    failed: int = 0
    position: int = 0
    while position < length and failed == 0:
        byte: int = load_i8(data, position)
        if byte != 37:
            run: int = position
            while run < length and load_i8(data, run) != 37:
                run = run + 1
            _buffer_append(output, ptr_add(data, position), run - position)
            position = run
            continue
        percent: int = position
        position = position + 1
        if position < length and load_i8(data, position) == 37:
            _buffer_char(output, 37)
            position = position + 1
            continue
        argument = null()
        keyed: int = 0
        if position < length and load_i8(data, position) == 40:
            if is_mapping == 0:
                message = _buffer_new(64)
                _buffer_cstr(message, cstr("format requires a mapping, not "))
                _append_type_name(message, arguments)
                _raise_buffer_error(message, 3)
                failed = 1
                break
            depth: int = 1
            key_start: int = position + 1
            scan: int = key_start
            while scan < length and depth > 0:
                key_byte: int = load_i8(data, scan)
                if key_byte == 40:
                    depth = depth + 1
                elif key_byte == 41:
                    depth = depth - 1
                scan = scan + 1
            if depth > 0:
                _percent_error_at(cstr("stray % or incomplete format key"), _percent_place(data, percent, bytes_mode))
                failed = 1
                break
            if _percent_mapping_argument_slots(
                    slots, data, key_start, scan - 1 - key_start, bytes_mode, is_mapping) != 0:
                failed = 1
                break
            argument = load_ptr(slots, _PERCENT_ARGUMENT * C_POINTER_SIZE)
            store_i64(cursor, _ARG_OWNED, 1)
            store_i64(cursor, _ARG_LABEL, 2)
            store_i64(cursor, _ARG_KEY, key_start)
            store_i64(cursor, _ARG_KEY_LEN, scan - 1 - key_start)
            keyed = 1
            used_key = 1
            position = scan
        flags: int = 0
        scanning: int = 1
        while scanning != 0 and position < length:
            flag_byte: int = load_i8(data, position)
            if flag_byte == 45:
                flags = flags | _PCT_LJUST
            elif flag_byte == 43:
                flags = flags | _PCT_SIGN
            elif flag_byte == 32:
                flags = flags | _PCT_BLANK
            elif flag_byte == 35:
                flags = flags | _PCT_ALT
            elif flag_byte == 48:
                flags = flags | _PCT_ZERO
            else:
                scanning = 0
            if scanning != 0:
                position = position + 1
        store_i64(spec, 8, -1)
        store_i64(spec, 16, -1)
        if position < length and load_i8(data, position) == 42:
            if keyed != 0:
                _percent_release_argument_slots(slots, cursor)
                _percent_error_at(cstr("* cannot be used with a parenthesised mapping key"), _percent_place(data, percent, bytes_mode))
                failed = 1
                break
            if _percent_star(arguments, cursor, data, spec, 8) != 0:
                failed = 1
                break
            if load_i64(spec, 8) < 0:
                flags = flags | _PCT_LJUST
                store_i64(spec, 8, 0 - load_i64(spec, 8))
            position = position + 1
        elif position < length and _is_digit_byte(load_i8(data, position)) != 0:
            store_i64(spec, 8, _percent_digits(data, position, 9223372036854775807))
            position = _skip_digits(data, position)
            if load_i64(spec, 8) < 0:
                _percent_release_argument_slots(slots, cursor)
                _percent_error_at(cstr("width too big"), _percent_place(data, percent, bytes_mode))
                failed = 1
                break
        if position < length and load_i8(data, position) == 46:
            position = position + 1
            if position < length and load_i8(data, position) == 42:
                if keyed != 0:
                    _percent_release_argument_slots(slots, cursor)
                    _percent_error_at(cstr("* cannot be used with a parenthesised mapping key"), _percent_place(data, percent, bytes_mode))
                    failed = 1
                    break
                if _percent_star(arguments, cursor, data, spec, 16) != 0:
                    failed = 1
                    break
                if load_i64(spec, 16) < 0:
                    store_i64(spec, 16, 0)
                position = position + 1
            else:
                store_i64(spec, 16, _percent_digits(data, position, 2147483647))
                position = _skip_digits(data, position)
                if load_i64(spec, 16) < 0:
                    _percent_release_argument_slots(slots, cursor)
                    _percent_error_at(cstr("precision too big"), _percent_place(data, percent, bytes_mode))
                    failed = 1
                    break
        if position < length:
            modifier: int = load_i8(data, position)
            if modifier == 104 or modifier == 108 or modifier == 76:
                position = position + 1
        if position >= length:
            _percent_release_argument_slots(slots, cursor)
            _percent_error_at(cstr("stray %"), _percent_place(data, percent, bytes_mode))
            failed = 1
            break
        conversion: int = load_i8(data, position)
        position = position + 1
        if keyed == 0:
            if is_mapping != 0 and used_key != 0:
                _percent_error_at(cstr("format requires a parenthesised mapping key"), _percent_place(data, percent, bytes_mode))
                failed = 1
                break
            if _percent_next_argument_slots(slots, cursor) != 0:
                failed = 1
                break
            argument = load_ptr(slots, _PERCENT_ARGUMENT * C_POINTER_SIZE)
        width: int = load_i64(spec, 8)
        precision: int = load_i64(spec, 16)
        rc: int = 0
        if (
            conversion == 115
            or conversion == 114
            or conversion == 97
            or (bytes_mode != 0 and conversion == 98)
        ):
            final_slot = null()
            if bytes_mode == 0 and position == length and load_i64(output, 8) == 0:
                final_slot = ptr_add(slots, _PERCENT_RESULT * C_POINTER_SIZE)
            rc = _percent_text(output, argument, data, cursor, conversion, flags, width,
                               precision, bytes_mode, final_slot)
        elif (
            conversion == 100
            or conversion == 105
            or conversion == 117
            or conversion == 120
            or conversion == 88
            or conversion == 111
        ):
            rc = _percent_integer(output, argument, data, cursor, conversion, flags, width, precision)
        elif (
            conversion == 101
            or conversion == 69
            or conversion == 102
            or conversion == 70
            or conversion == 103
            or conversion == 71
        ):
            rc = _percent_float(output, argument, data, cursor, conversion, flags, width, precision)
        elif conversion == 99:
            rc = _percent_char(output, argument, data, cursor, flags, width, bytes_mode)
        else:
            rc = _percent_unexpected(data, percent, position - 1, bytes_mode)
        _percent_release_argument_slots(slots, cursor)
        if rc != 0:
            failed = 1
    if failed == 0 and is_mapping == 0:
        required: int = 0
        given: int = 0
        if load_i64(cursor, _ARG_TUPLE) != 0:
            required = load_i64(cursor, _ARG_INDEX)
            given = py_tuple_len(arguments)
        elif load_i64(cursor, _ARG_SINGLE_USED) == 0:
            given = 1
        if required < given:
            message = _buffer_new(96)
            _buffer_cstr(message, cstr("not all arguments converted during "))
            if bytes_mode != 0:
                _buffer_cstr(message, cstr("bytes formatting (required "))
            else:
                _buffer_cstr(message, cstr("string formatting (required "))
            _buffer_decimal(message, required)
            _buffer_cstr(message, cstr(", got "))
            _buffer_decimal(message, given)
            _buffer_char(message, 41)
            _raise_buffer_error(message, 3)
            failed = 1
    if failed == 0:
        if bytes_mode != 0:
            store_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE, _buffer_bytes(output))
        elif ptr_is_null(load_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE)) != 0:
            store_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE, _buffer_string(output))
    _buffer_free(output)
    return -1 if failed != 0 else 0


def _percent_format_entry(format_obj, arguments, bytes_mode: int):
    borrowed = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, format_obj)
    store_ptr(borrowed, C_POINTER_SIZE, arguments)
    pcc_gc_frame_enter(global_addr("pcc_percent_borrowed_map"), borrowed)
    slots = stack_alloc(_PERCENT_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _PERCENT_SLOT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_percent_owned_map"), slots)
    status: int = _percent_frame_copy_inputs(slots, borrowed)
    keep: int = -1
    if status == 0:
        keep = _percent_format_entry_body(load_ptr(slots, _PERCENT_INPUT * C_POINTER_SIZE), load_ptr(slots, _PERCENT_OTHER * C_POINTER_SIZE), bytes_mode, slots)
    return _percent_frame_finish(slots, borrowed, keep)


def _percent_format_entry_body(format_obj, arguments, bytes_mode: int,
                               slots: c_ptr) -> int:
    format_tag: int = _type_of(format_obj)
    if bytes_mode == 0:
        if ptr_is_null(format_obj) != 0 or format_tag != PY_TYPE_STR:
            py_raise_owned(py_exc_new(3, cstr("left operand of % must be str")))
            return -1
        store_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE, _format_percent(
            py_str_utf8(format_obj), py_str_byte_len(format_obj), arguments, 0,
        ))
    else:
        if format_tag != PY_TYPE_BYTES and format_tag != PY_TYPE_BYTEARRAY:
            py_raise_owned(py_exc_new(3, cstr("left operand of % must be bytes or bytearray")))
            return -1
        if format_tag == PY_TYPE_BYTEARRAY:
            store_ptr(slots, _PERCENT_ARGUMENT * C_POINTER_SIZE, py_bytes_from_obj(format_obj))
            format_obj = load_ptr(slots, _PERCENT_ARGUMENT * C_POINTER_SIZE)
            if ptr_is_null(format_obj) != 0:
                return -1
        store_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE, _format_percent(
            ptr_add(format_obj, 24), load_i64(format_obj, 16), arguments, 1,
        ))
    if bytes_mode != 0 and format_tag == PY_TYPE_BYTEARRAY:
        if ptr_is_null(load_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE)) == 0:
            store_ptr(slots, _PERCENT_TEMP * C_POINTER_SIZE,
                      py_bytearray_from_obj(load_ptr(slots, _PERCENT_RESULT * C_POINTER_SIZE)))
            return _PERCENT_TEMP
    return _PERCENT_RESULT


def _small_int_digits(text, value: int, base: int, first_letter: int) -> int:
    """Write ``value`` at the end of the 72 bytes at ``text``, and answer
    where it begins. ``first_letter`` is the character of the digit 10."""
    magnitude: int = value
    if value < 0:
        magnitude = 0 - value
    write: int = 71
    store_i8(text, write, 0)
    while True:
        write = write - 1
        rest: int = magnitude // base
        digit: int = magnitude - rest * base
        store_i8(text, write, 48 + digit if digit < 10 else first_letter + digit - 10)
        magnitude = rest
        if magnitude == 0:
            break
    if value < 0:
        write = write - 1
        store_i8(text, write, 45)
    return write


def _percent_plain_value(output, argument, conversion: int, flags: int, width: int, precision: int) -> int:
    """Append one conversion of an exact str, a small int, a bool, None or an
    exact float, which runs no code of the program. 0 with nothing appended
    for any other value or conversion."""
    small: int = is_tagged_int(argument)
    tag: int = _type_of(argument)
    if conversion == 115 or conversion == 114:
        if tag == PY_TYPE_STR and conversion == 115:
            size: int = py_str_byte_len(argument)
            if width < 0 and precision < 0:
                _buffer_append(output, py_str_utf8(argument), size)
            else:
                _percent_output_text(output, py_str_utf8(argument), size, flags, width, precision, 1)
            return 1
        if small != 0:
            digits = stack_alloc(72)
            start: int = _small_int_digits(digits, untag_int(argument), 10, 97)
            _percent_output_text(output, ptr_add(digits, start), 71 - start, flags, width, precision, 0)
            return 1
        name = null()
        if ptr_eq(argument, global_load_ptr("py_None")) != 0:
            name = cstr("None")
        elif tag == PY_TYPE_BOOL:
            name = cstr("True") if ptr_eq(argument, global_load_ptr("py_True")) != 0 else cstr("False")
        if ptr_is_null(name) != 0:
            return 0
        _percent_output_text(output, name, strlen(name), flags, width, precision, 0)
        return 1
    if conversion == 100 or conversion == 105 or conversion == 117 or conversion == 120 or conversion == 88:
        if precision >= 0 or (flags & _PCT_ALT) != 0:
            return 0
        value: int = 0
        if small != 0:
            value = untag_int(argument)
        elif tag == PY_TYPE_BOOL:
            value = 1 if ptr_eq(argument, global_load_ptr("py_True")) != 0 else 0
        else:
            return 0
        digits = stack_alloc(72)
        start = _small_int_digits(digits, value, 16 if conversion == 120 or conversion == 88 else 10, 65 if conversion == 88 else 97)
        if width < 0 and flags == 0:
            _buffer_append(output, ptr_add(digits, start), 71 - start)
        else:
            _percent_output_number(output, ptr_add(digits, start), 71 - start, flags, width, conversion)
        return 1
    if tag != PY_TYPE_FLOAT or small != 0:
        return 0
    if (conversion == 101 or conversion == 69 or conversion == 102 or conversion == 70 or conversion == 103 or conversion == 71):
        body = stack_alloc(256)
        _buffer_begin(body, 256)
        _float_text(body, py_float_to_f64(argument), conversion, 6 if precision < 0 else precision, 0, 0,
                    1 if (flags & _PCT_ALT) != 0 else 0, 0)
        _percent_output_number(output, load_ptr(body, 0), load_i64(body, 8), flags, width, conversion)
        _buffer_end(body)
        return 1
    return 0


def _percent_plain(data, length: int, arguments):
    """``data % arguments`` where every conversion is one of
    _percent_plain_value. It runs no code of the program and raises nothing,
    so it needs no owner of what the caller holds. NULL, with no exception,
    when the general formatter must answer."""
    is_tuple: int = 0
    count: int = 1
    if is_tagged_int(arguments) == 0:
        tag: int = _type_of(arguments)
        if tag == PY_TYPE_TUPLE:
            is_tuple = 1
            count = py_tuple_len(arguments)
        elif (tag != PY_TYPE_STR and tag != PY_TYPE_FLOAT and tag != PY_TYPE_BOOL
                and ptr_eq(arguments, global_load_ptr("py_None")) == 0):
            return null()
    output = stack_alloc(256)
    _buffer_begin(output, 256)
    result = null()
    used: int = 0
    position: int = 0
    plain: int = 1
    while position < length:
        run: int = position
        while run < length and load_i8(data, run) != 37:
            run = run + 1
        _buffer_append(output, ptr_add(data, position), run - position)
        if run == length:
            break
        position = run + 1
        code: int = load_i8(data, position)  # A str ends with a NUL.
        if code == 37:
            _buffer_char(output, 37)
            position = position + 1
            continue
        flags: int = 0
        while code == 45 or code == 48 or code == 43 or code == 32 or code == 35:
            if code == 45:
                flags = flags | _PCT_LJUST
            elif code == 48:
                flags = flags | _PCT_ZERO
            elif code == 43:
                flags = flags | _PCT_SIGN
            elif code == 32:
                flags = flags | _PCT_BLANK
            else:
                flags = flags | _PCT_ALT
            position = position + 1
            code = load_i8(data, position)
        width: int = -1
        while code >= 48 and code <= 57 and width < 1000:
            width = (0 if width < 0 else width * 10) + code - 48
            position = position + 1
            code = load_i8(data, position)
        precision: int = -1
        if code == 46:
            precision = 0
            position = position + 1
            code = load_i8(data, position)
            while code >= 48 and code <= 57 and precision < 100:
                precision = precision * 10 + code - 48
                position = position + 1
                code = load_i8(data, position)
        if code == 104 or code == 108 or code == 76:
            position = position + 1
            code = load_i8(data, position)
        if position >= length or used == count:
            plain = 0
            break
        argument = arguments
        if is_tuple != 0:
            argument = load_ptr(arguments, PYTUPLEOBJECT_ITEMS_OFFSET + used * C_POINTER_SIZE)
        used = used + 1
        position = position + 1
        if (code == 115 and position == length and used == count and load_i64(output, 8) == 0
                and (flags & (_PCT_SIGN | _PCT_BLANK)) == 0 and is_tagged_int(argument) == 0
                and _type_of(argument) == PY_TYPE_STR):
            # The one conversion that makes the whole text: its str itself.
            chars: int = py_str_byte_len(argument)
            if chars > 0 and (width > 0 or precision >= 0):
                chars = _utf8_char_count(py_str_utf8(argument), chars)
            if chars > 0 and width <= chars and (precision < 0 or precision >= chars):
                py_incref(argument)
                result = argument
                break
        if _percent_plain_value(output, argument, code, flags, width, precision) == 0:
            plain = 0
            break
    if plain != 0 and used == count and ptr_is_null(result) != 0:
        result = _buffer_string(output)
    _buffer_end(output)
    return result


@c_abi_export("py_str_mod")
def py_str_mod(format_obj, arguments):
    """``format % arguments`` (NEW) for an exact str; a format without a ``%``
    is its own result."""
    if (ptr_is_null(format_obj) != 0 or ptr_is_null(arguments) != 0 or is_tagged_int(format_obj) != 0
            or _type_of(format_obj) != PY_TYPE_STR):
        return _percent_format_entry(format_obj, arguments, 0)
    data = py_str_utf8(format_obj)
    length: int = py_str_byte_len(format_obj)
    result = _percent_plain(data, length, arguments)
    if ptr_is_null(result) != 0:
        result = _percent_format_entry(format_obj, arguments, 0)
    position: int = 0
    while position < length and load_i8(data, position) != 37:
        position = position + 1
    if position == length and ptr_is_null(result) == 0:
        py_decref(result)
        py_incref(format_obj)
        return format_obj
    return result


@c_abi_export("py_bytes_mod")
def py_bytes_mod(format_obj, arguments):
    return _percent_format_entry(format_obj, arguments, 1)


py_bytes_len = extern("py_bytes_len", (c_ptr,), c_int64)
py_bytes_data_ptr = extern("py_bytes_data_ptr", (c_ptr,), c_ptr)
py_unicode_error_get_field = extern("py_unicode_error_get_field", (c_ptr, c_int64), c_ptr)
py_str_len = extern("py_str_len", (c_ptr,), c_int64)
py_str_ord_at_i64 = extern("py_str_ord_at_i64", (c_ptr, c_int64), c_int64)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
define_global_i32("pcc_unicode_format_borrowed_map", -1)
define_global_i32("pcc_unicode_format_owned_map", 8)


def _unicode_format_append(state, slots, index: int, repr_mode: int) -> int:
    source_slot = ptr_add(slots, index * 8)
    value = load_ptr(source_slot, 0)
    if repr_mode != 0:
        rendered = py_obj_repr(value)
    else:
        rendered = py_obj_str(value)
    store_ptr(slots, 40, rendered)
    if ptr_is_null(rendered):
        return -1
    slot = ptr_add(slots, 40)
    rc: int = _append_pystr(state, load_ptr(slot, 0))
    pcc_gc_store_root(slot, null())
    return rc


def _unicode_format_field(state, slots, index: int) -> int:
    if ptr_is_null(load_ptr(slots, index * 8)):
        _buffer_cstr(state, cstr("<NULL>"))
        return 0
    return _unicode_format_append(state, slots, index, 0)


def _unicode_format_decimal(state, number: int) -> None:
    if number == -9223372036854775807 - 1:
        _buffer_cstr(state, cstr("-9223372036854775808"))
    else:
        _buffer_decimal(state, number)


def _unicode_format_repr(state, slots, type_tag: int) -> int:
    if type_tag == 60:
        _buffer_cstr(state, cstr("UnicodeTranslateError"))
    else:
        _buffer_cstr(state, cstr("UnicodeDecodeError") if type_tag == 58 else cstr("UnicodeEncodeError"))
    _buffer_char(state, 40)
    args_slot = ptr_add(slots, 56)
    count: int = py_tuple_len(pcc_gc_load_ptr(null(), args_slot))
    i: int = 0
    while i < count:
        if i != 0:
            _buffer_cstr(state, cstr(", "))
        store_ptr(slots, 0, py_tuple_get(load_ptr(args_slot, 0), i))
        if ptr_is_null(load_ptr(slots, 0)) or _unicode_format_append(state, slots, 0, 1) != 0:
            return -1
        pcc_gc_store_root(slots, null())
        i = i + 1
    _buffer_char(state, 41)
    return 0


def _unicode_format_body(state, slots, repr_mode: int, type_tag: int) -> int:
    if repr_mode != 0:
        return _unicode_format_repr(state, slots, type_tag)
    source = pcc_gc_load_ptr(null(), ptr_add(slots, 8))
    if ptr_is_null(source):
        return 0  # The object is not set.
    if type_tag == 58:
        if _type_of(source) != PY_TYPE_BYTES:
            py_raise_owned(py_exc_new(3, cstr("UnicodeError 'object' attribute must be a bytes")))
            return -1
    elif _type_of(source) != PY_TYPE_STR:
        py_raise_owned(py_exc_new(3, cstr("UnicodeError 'object' attribute must be a string")))
        return -1
    start: int = py_int_value_i64(pcc_gc_load_ptr(null(), ptr_add(slots, 16)))
    end: int = py_int_value_i64(pcc_gc_load_ptr(null(), ptr_add(slots, 24)))
    source_slot = ptr_add(slots, 8)
    length: int = 0
    if type_tag == 58:
        length = py_bytes_len(load_ptr(source_slot, 0))
    else:
        length = py_str_len(load_ptr(source_slot, 0))
    code: int = -1
    if start >= 0 and start < length and end == start + 1:
        if type_tag == 58:
            code = load_i8(py_bytes_data_ptr(load_ptr(source_slot, 0)), start) & 255
        else:
            code = py_str_ord_at_i64(load_ptr(source_slot, 0), start)
    if type_tag != 60:
        _buffer_char(state, 39)
        if _unicode_format_field(state, slots, 0) != 0:
            return -1
    if code >= 0:
        width: int = 2
        if type_tag == 58:
            _buffer_cstr(state, cstr("' codec can't decode byte 0x"))
        elif type_tag == 60:
            _buffer_cstr(state, cstr("can't translate character '\\"))
        else:
            _buffer_cstr(state, cstr("' codec can't encode character '\\"))
        if type_tag == 58:
            width = 2
        elif code <= 255:
            _buffer_char(state, 120)
        elif code <= 65535:
            _buffer_char(state, 117)
            width = 4
        else:
            _buffer_char(state, 85)
            width = 8
        shift: int = (width - 1) * 4
        while shift >= 0:
            digit: int = (code >> shift) & 15
            _buffer_char(state, 48 + digit if digit < 10 else 87 + digit)
            shift = shift - 4
        _buffer_cstr(state, cstr(" in position ") if type_tag == 58 else cstr("' in position "))
        _unicode_format_decimal(state, start)
    else:
        if type_tag == 58:
            _buffer_cstr(state, cstr("' codec can't decode bytes in position "))
        elif type_tag == 60:
            _buffer_cstr(state, cstr("can't translate characters in position "))
        else:
            _buffer_cstr(state, cstr("' codec can't encode characters in position "))
        _unicode_format_decimal(state, start)
        _buffer_char(state, 45)
        # CPython formats this descriptor through Py_ssize_t, including the
        # wrap at its minimum. Spell it explicitly instead of signed overflow.
        if end == -9223372036854775807 - 1:
            _buffer_cstr(state, cstr("9223372036854775807"))
        else:
            _unicode_format_decimal(state, end - 1)
    _buffer_cstr(state, cstr(": "))
    return _unicode_format_field(state, slots, 4)


@c_abi_export("py_unicode_error_format")
def py_unicode_error_format(value, repr_mode: int):
    borrowed = stack_alloc(8)
    store_ptr(borrowed, 0, value)
    pcc_gc_frame_enter(global_addr("pcc_unicode_format_borrowed_map"), borrowed)
    slots = stack_alloc(64)
    memset(slots, 0, 64)
    pcc_gc_frame_enter(global_addr("pcc_unicode_format_owned_map"), slots)
    store_ptr(slots, 48, py_unicode_error_get_field(pcc_gc_load_ptr(null(), borrowed), 6))
    type_tag: int = py_int_value_i64(pcc_gc_load_ptr(null(), ptr_add(slots, 48)))
    pcc_gc_store_root(ptr_add(slots, 48), null())
    if repr_mode != 0:
        store_ptr(slots, 56, py_unicode_error_get_field(pcc_gc_load_ptr(null(), borrowed), 0))
    else:
        present: int = py_os_error_fields_present(pcc_gc_load_ptr(null(), borrowed))
        i: int = 0
        while i < 5:
            if (present >> (i + 1)) & 1 != 0:
                store_ptr(slots, i * 8, py_unicode_error_get_field(pcc_gc_load_ptr(null(), borrowed), i + 1))
            i = i + 1
    state = _buffer_new(128)
    if ptr_is_null(state) == 0:
        if _unicode_format_body(state, slots, repr_mode, type_tag) == 0:
            store_ptr(slots, 48, _buffer_string(state))
        _buffer_free(state)
    i = 0
    while i < 8:
        if i != 6:
            pcc_gc_store_root(ptr_add(slots, i * 8), null())
        i = i + 1
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(ptr_add(slots, 48))


py_os_error_get_field = extern("py_os_error_get_field", (c_ptr, c_int64), c_ptr)
py_os_error_fields_present = extern("py_os_error_fields_present", (c_ptr,), c_int64)


def _os_error_format_body(state, slots, repr_mode: int, present: int) -> int:
    args_slot = ptr_add(slots, 56)
    count: int = py_tuple_len(pcc_gc_load_ptr(null(), args_slot))
    if repr_mode != 0:
        if _unicode_format_append(state, slots, 4, 0) != 0:
            return -1
        _buffer_char(state, 40)
        i: int = 0
        while i < count:
            if i != 0:
                _buffer_cstr(state, cstr(", "))
            store_ptr(slots, 0, py_tuple_get(load_ptr(args_slot, 0), i))
            if ptr_is_null(load_ptr(slots, 0)) or _unicode_format_append(state, slots, 0, 1) != 0:
                return -1
            pcc_gc_store_root(slots, null())
            i = i + 1
        _buffer_char(state, 41)
        return 0
    has_name: int = present & 8
    structured: int = has_name
    if (present & 6) == 6:
        structured = 1
    # winerror, which only Windows sets, has priority over errno.
    windows: int = present & 64
    if windows != 0 and has_name == 0 and (present & 4) == 0:
        windows = 0
    if structured != 0 or windows != 0:
        _buffer_cstr(state, cstr("[WinError ") if windows != 0 else cstr("[Errno "))
        if _unicode_format_append(state, slots, 5 if windows != 0 else 0, 0) != 0:
            return -1
        _buffer_cstr(state, cstr("] "))
        if _unicode_format_append(state, slots, 1, 0) != 0:
            return -1
        if has_name != 0:
            _buffer_cstr(state, cstr(": "))
            if _unicode_format_append(state, slots, 2, 1) != 0:
                return -1
            if (present & 16) != 0:
                _buffer_cstr(state, cstr(" -> "))
                if _unicode_format_append(state, slots, 3, 1) != 0:
                    return -1
        return 0
    if count == 0:
        return 0
    if count > 1:
        return _unicode_format_append(state, slots, 7, 1)
    store_ptr(slots, 32, py_tuple_get(load_ptr(args_slot, 0), 0))
    return _unicode_format_append(state, slots, 4, 0)


@c_abi_export("py_os_error_format")
def py_os_error_format(value, repr_mode: int):
    borrowed = stack_alloc(8)
    store_ptr(borrowed, 0, value)
    pcc_gc_frame_enter(global_addr("pcc_unicode_format_borrowed_map"), borrowed)
    slots = stack_alloc(64)
    memset(slots, 0, 64)
    pcc_gc_frame_enter(global_addr("pcc_unicode_format_owned_map"), slots)
    present: int = py_os_error_fields_present(pcc_gc_load_ptr(null(), borrowed))
    store_ptr(slots, 56, py_os_error_get_field(pcc_gc_load_ptr(null(), borrowed), 0))
    if repr_mode != 0:
        pcc_py_gc_minor_graph_lock()
        error = pcc_gc_load_ptr(null(), borrowed)
        cls = pcc_gc_load_ptr(error, ptr_add(error, 16))
        name = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
        pcc_py_gc_minor_graph_unlock()
        # The class remains rooted through the exception; its C-string name
        # is separately allocated and stable even if the class itself moves.
        store_ptr(slots, 32, py_str_new(name, strlen(name)))
    else:
        i: int = 0
        while i < 4:
            store_ptr(slots, i * 8, py_os_error_get_field(pcc_gc_load_ptr(null(), borrowed), i + 1))
            i = i + 1
        store_ptr(slots, 40, py_os_error_get_field(pcc_gc_load_ptr(null(), borrowed), 6))
    state = _buffer_new(128)
    if ptr_is_null(state) == 0:
        if _os_error_format_body(state, slots, repr_mode, present) == 0:
            store_ptr(slots, 48, _buffer_string(state))
        _buffer_free(state)
    i = 0
    while i < 8:
        if i != 6:
            pcc_gc_store_root(ptr_add(slots, i * 8), null())
        i = i + 1
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(ptr_add(slots, 48))


# ---- str.format and str.format_map -----------------------------------------
# CPython Objects/stringlib/unicode_format.h (build_string, MarkupIterator,
# parse_field, field_name_split, FieldNameIterator, output_markup) over the
# template's UTF-8 bytes. Every syntax character ({ } [ ] . ! :) is ASCII and
# never a byte of a multi-byte character, so byte positions delimit the same
# substrings as CPython's code point positions. Field names and keys are
# looked up with getattr and subscription, so __missing__, __getitem__ and
# __getattr__ answer as they do for CPython.
py_obj_subscript = extern("py_obj_subscript", (c_ptr, c_ptr), c_ptr)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)

# The walk's scratch frame: borrowed references the caller keeps alive and
# the auto-numbering state that nested format specs share (AutoNumber).
_FIELDS_ARGS = 0
_FIELDS_MAPPING = 8
_FIELDS_NUMBERING = 16
_FIELDS_NEXT = 24
_FIELDS_BYTES = 32

_NUMBERING_UNSET = 0
_NUMBERING_AUTO = 1
_NUMBERING_MANUAL = 2

# build_string's recursion budget: a format spec may hold replacement fields
# whose own specs may not.
_FIELDS_DEPTH = 2


def _fields_integer(data, start: int, end: int) -> int:
    """get_integer: the value of the ASCII digits ``data[start:end]``; -1 if
    the text is empty or not all digits, -2 with CPython's ValueError when
    it exceeds Py_ssize_t."""
    if start >= end:
        return -1
    value: int = 0
    position: int = start
    while position < end:
        digit: int = (load_i8(data, position) & 255) - 48
        if digit < 0 or digit > 9:
            return -1
        if value > (9223372036854775807 - digit) // 10:
            _raise_format_error(cstr("Too many decimal digits in format string"))
            return -2
        value = value * 10 + digit
        position = position + 1
    return value


def _fields_first(frame, data, start: int, split: int):
    """The object the first part ``data[start:split]`` of a field name
    names (field_name_split and get_field_object's first lookup), NEW."""
    index: int = _fields_integer(data, start, split)
    if index == -2:
        return null()
    empty: int = 1 if split == start else 0
    if empty != 0 or index != -1:
        numbering: int = load_i64(frame, _FIELDS_NUMBERING)
        if numbering == _NUMBERING_UNSET:
            numbering = _NUMBERING_AUTO if empty != 0 else _NUMBERING_MANUAL
            store_i64(frame, _FIELDS_NUMBERING, numbering)
        if numbering == _NUMBERING_MANUAL and empty != 0:
            return _raise_format_error(
                cstr("cannot switch from manual field specification to automatic field numbering"))
        if numbering == _NUMBERING_AUTO and empty == 0:
            return _raise_format_error(
                cstr("cannot switch from automatic field numbering to manual field specification"))
        if empty != 0:
            index = load_i64(frame, _FIELDS_NEXT)
            store_i64(frame, _FIELDS_NEXT, index + 1)
    if index == -1:
        key = py_str_new(ptr_add(data, start), split - start)
        if ptr_is_null(key) != 0:
            return null()
        value = py_obj_subscript(load_ptr(frame, _FIELDS_MAPPING), key)
        py_decref(key)
        return value
    args = load_ptr(frame, _FIELDS_ARGS)
    if ptr_is_null(args) != 0:
        # format_map has no positional arguments.
        return _raise_format_error(cstr("Format string contains positional fields"))
    return py_format_item(args, index, 0)


@c_abi_export("py_format_item")
def py_format_item(items, index: int, before: int):
    """What field number ``index`` formats, NEW: an item of the tuple
    ``items``, whose first one has the number ``before``."""
    if index - before >= py_tuple_len(items):
        message = _buffer_new(96)
        _buffer_cstr(message, cstr("Replacement index "))
        _buffer_decimal(message, index)
        _buffer_cstr(message, cstr(" out of range for positional args tuple"))
        return _raise_buffer_error(message, 5)  # IndexError
    return py_tuple_get(items, index - before)


def _fields_object(frame, data, start: int, end: int):
    """get_field_object: the object field name ``data[start:end]`` names, NEW."""
    split: int = start
    while split < end:
        lead: int = load_i8(data, split) & 255
        if lead == 91 or lead == 46:  # '[' '.'
            break
        split = split + 1
    value = _fields_first(frame, data, start, split)
    if ptr_is_null(value) != 0:
        return null()
    # FieldNameIterator: ".name" is an attribute, "[key]" an item whose key
    # is an int when it is all digits and a str otherwise.
    position: int = split
    while position < end:
        lead = load_i8(data, position) & 255
        position = position + 1
        name_start: int = position
        name_end: int = position
        item: int = -1
        if lead == 46:
            while position < end:
                byte: int = load_i8(data, position) & 255
                if byte == 46 or byte == 91:
                    break
                position = position + 1
            name_end = position
        elif lead == 91:
            closed: int = 0
            while position < end and closed == 0:
                if (load_i8(data, position) & 255) == 93:
                    closed = 1
                position = position + 1
            if closed == 0:
                py_decref(value)
                return _raise_format_error(cstr("Missing ']' in format string"))
            name_end = position - 1
            item = _fields_integer(data, name_start, name_end)
            if item == -2:
                py_decref(value)
                return null()
        else:
            py_decref(value)
            return _raise_format_error(cstr("Only '.' or '[' may follow ']' in format field specifier"))
        if name_start == name_end:
            py_decref(value)
            return _raise_format_error(cstr("Empty attribute in format string"))
        key = null()
        if item >= 0:
            key = py_int_from_i64(item)
        else:
            key = py_str_new(ptr_add(data, name_start), name_end - name_start)
        if ptr_is_null(key) != 0:
            py_decref(value)
            return null()
        following = null()
        if lead == 46:
            # py_obj_getattr takes a C string: the str's NUL-terminated UTF-8.
            following = py_obj_getattr(value, py_str_utf8(key))
        else:
            following = py_obj_subscript(value, key)
        py_decref(key)
        py_decref(value)
        if ptr_is_null(following) != 0:
            return null()
        value = following
    return value


def _fields_convert(value, conversion: int):
    """do_conversion for ``!r``, ``!s`` and ``!a``; consumes ``value``, NEW."""
    result = null()
    if conversion == 114:
        result = py_obj_repr(value)
    elif conversion == 115:
        result = py_obj_str(value)
    elif conversion == 97:
        result = py_obj_ascii(value)
    else:
        message = _buffer_new(64)
        _buffer_cstr(message, cstr("Unknown conversion specifier "))
        if conversion > 32 and conversion < 127:
            _buffer_char(message, conversion)
        else:
            _buffer_cstr(message, cstr("\\x"))
            digits = stack_alloc(8)
            count: int = 0
            rest: int = conversion
            while count == 0 or rest != 0:
                nibble: int = rest & 15
                store_i8(digits, count, 48 + nibble if nibble < 10 else 87 + nibble)
                rest = rest >> 4
                count = count + 1
            while count > 0:
                count = count - 1
                _buffer_char(message, load_i8(digits, count))
        _raise_buffer_error(message, 2)
    py_decref(value)
    return result


def _fields_markup(frame, data, position: int, end: int, depth: int, output) -> int:
    """parse_field and output_markup for the replacement field that starts
    after a '{' at ``position``: the position after its closing '}', or -1
    with the exception set."""
    name_start: int = position
    byte: int = 0
    stop: int = 0
    while position < end and stop == 0:
        byte = load_i8(data, position) & 255
        position = position + 1
        if byte == 123:
            _raise_format_error(cstr("unexpected '{' in field name"))
            return -1
        if byte == 91:
            while position < end and (load_i8(data, position) & 255) != 93:
                position = position + 1
        elif byte == 125 or byte == 58 or byte == 33:  # '}' ':' '!'
            stop = 1
    name_end: int = position - 1
    conversion: int = 0
    spec_start: int = position
    spec_end: int = position
    expand: int = 0
    if byte == 33 or byte == 58:
        spec_follows: int = 1
        if byte == 33:
            if position >= end:
                _raise_format_error(cstr("end of string while looking for conversion specifier"))
                return -1
            width: int = _utf8_width(load_i8(data, position))
            conversion = _utf8_decode(data, position, width)
            position = position + width
            if position < end:
                byte = load_i8(data, position) & 255
                position = position + 1
                if byte == 125:
                    spec_follows = 0
                    spec_start = position
                    spec_end = position
                elif byte != 58:
                    _raise_format_error(cstr("expected ':' after conversion specifier"))
                    return -1
        if spec_follows != 0:
            spec_start = position
            braces: int = 1
            while position < end and braces != 0:
                byte = load_i8(data, position) & 255
                position = position + 1
                if byte == 123:
                    expand = 1
                    braces = braces + 1
                elif byte == 125:
                    braces = braces - 1
            if braces != 0:
                _raise_format_error(cstr("unmatched '{' in format spec"))
                return -1
            spec_end = position - 1
    elif byte != 125:
        _raise_format_error(cstr("expected '}' before end of string"))
        return -1
    value = _fields_object(frame, data, name_start, name_end)
    if ptr_is_null(value) != 0:
        return -1
    if conversion != 0:
        value = _fields_convert(value, conversion)
        if ptr_is_null(value) != 0:
            return -1
    spec = null()
    if expand != 0:
        spec = _fields_build(frame, data, spec_start, spec_end, depth - 1)
    else:
        spec = py_str_new(ptr_add(data, spec_start), spec_end - spec_start)
    if ptr_is_null(spec) != 0:
        py_decref(value)
        return -1
    text = py_obj_format(value, spec)
    py_decref(spec)
    py_decref(value)
    if ptr_is_null(text) != 0:
        return -1
    status: int = -1
    payload = py_str_payload(text)
    if ptr_is_null(payload) == 0:
        status = _buffer_append(output, py_str_utf8(payload), py_str_byte_len(payload))
    py_decref(text)
    if status != 0:
        py_runtime_error_if_unset(cstr("str.format"), cstr("could not grow the result buffer"))
        return -1
    return position


def _fields_render(frame, data, start: int, end: int, depth: int, output) -> int:
    """MarkupIterator over ``data[start:end]``: literal text with doubled
    braces undoubled, and each replacement field formatted into ``output``.
    0, or -1 with the exception set."""
    position: int = start
    while position < end:
        literal: int = position
        byte: int = 0
        markup: int = 0
        while position < end and markup == 0:
            byte = load_i8(data, position) & 255
            position = position + 1
            if byte == 123 or byte == 125:
                markup = 1
        length: int = position - literal
        if markup != 0 and byte == 125:
            if position >= end or (load_i8(data, position) & 255) != 125:
                _raise_format_error(cstr("Single '}' encountered in format string"))
                return -1
        if markup != 0 and byte == 123 and position >= end:
            _raise_format_error(cstr("Single '{' encountered in format string"))
            return -1
        if markup != 0:
            if (load_i8(data, position) & 255) == byte:
                # A doubled brace is literal text; the first is kept.
                position = position + 1
                markup = 0
            else:
                length = length - 1
        if _buffer_append(output, ptr_add(data, literal), length) != 0:
            py_runtime_error_if_unset(cstr("str.format"), cstr("could not grow the result buffer"))
            return -1
        if markup != 0:
            position = _fields_markup(frame, data, position, end, depth, output)
            if position < 0:
                return -1
    return 0


def _fields_build(frame, data, start: int, end: int, depth: int):
    """build_string: ``data[start:end]`` with its fields replaced, NEW str."""
    if depth <= 0:
        return _raise_format_error(cstr("Max string recursion exceeded"))
    output = _buffer_new(end - start + 16)
    if ptr_is_null(output) != 0:
        py_runtime_error_if_unset(cstr("str.format"), cstr("could not allocate the result buffer"))
        return null()
    result = null()
    if _fields_render(frame, data, start, end, depth, output) == 0:
        result = _buffer_string(output)
    _buffer_free(output)
    return result


def _fields_format(template, args, mapping):
    frame = stack_alloc(_FIELDS_BYTES)
    store_ptr(frame, _FIELDS_ARGS, args)
    store_ptr(frame, _FIELDS_MAPPING, mapping)
    store_i64(frame, _FIELDS_NUMBERING, _NUMBERING_UNSET)
    store_i64(frame, _FIELDS_NEXT, 0)
    return _fields_build(frame, py_str_utf8(template), 0, py_str_byte_len(template), _FIELDS_DEPTH)


@c_abi_export("py_str_format_call")
def py_str_format_call(template, args, kwargs):
    """``template.format(*args, **kwargs)`` on exact str ``template``, NEW."""
    return _fields_format(template, args, kwargs)


@c_abi_export("py_str_format_map_call")
def py_str_format_map_call(template, args, kwargs):
    """``template.format_map(*args, **kwargs)``: exactly one positional
    mapping and no keywords, as CPython's METH_O method checks, NEW."""
    if py_dict_len(kwargs) != 0:
        py_raise_owned(py_exc_new(3, cstr("str.format_map() takes no keyword arguments")))
        return null()
    count: int = py_tuple_len(args)
    if count != 1:
        message = _buffer_new(80)
        _buffer_cstr(message, cstr("str.format_map() takes exactly one argument ("))
        _buffer_decimal(message, count)
        _buffer_cstr(message, cstr(" given)"))
        return _raise_buffer_error(message, 3)
    mapping = py_tuple_get(args, 0)
    if ptr_is_null(mapping) != 0:
        return null()
    result = _fields_format(template, null(), mapping)
    py_decref(mapping)
    return result
