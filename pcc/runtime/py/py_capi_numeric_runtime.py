"""pcc-Python scalar-number owners for the no-libpython C-API surface."""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import PY_TYPE_BOOL, PY_TYPE_FLOAT, PY_TYPE_INT

from pcc.extern import (
    c_abi_typed_export,
    c_double,
    c_int32,
    c_int64,
    c_ptr,
    c_void,
    extern,
)
from pcc.unsafe import cstr, is_tagged_int, load_i32, ptr_is_null
from pcc.unsafe import (
    cstr,
    f64_bits,
    float_to_i64,
    global_load_ptr,
    int_to_ptr,
    is_tagged_int,
    load_f64,
    load_i32,
    load_i64,
    load_i8,
    null,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_i32,
    store_i64,
    target_sys_platform,
    unsigned_greater_i64,
    untag_int,
    wrapping_mul_i64,
)


py_bool_from_bit = extern("py_bool_from_bit", (c_int32,), c_ptr)
py_float_from_f64 = extern("py_float_from_f64", (c_double,), c_ptr)
py_float_to_f64 = extern("py_float_to_f64", (c_ptr,), c_double)
pcc_capi_is_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,), c_int64)
PyNumber_Float = extern("PyNumber_Float", (c_ptr,), c_ptr)
pcc_capi_number_has_float = extern("pcc_capi_number_has_float", (c_ptr,), c_int64)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
pcc_capi_class_to_type = extern("pcc_capi_class_to_type", (c_ptr,), c_ptr)
py_int_to_i64 = extern("py_int_to_i64", (c_ptr, c_ptr), c_int64)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_bigint_alloc = extern("py_bigint_alloc", (c_int64,), c_ptr)
py_bigint_to_pyobject = extern("py_bigint_to_pyobject", (c_ptr,), c_ptr)
# An int or float subclass instance holds its exact int or float in a
# payload slot; py_number_payload borrows it (the value itself for an exact
# int, bool or float; NULL for anything else).
py_number_payload = extern("py_number_payload", (c_ptr,), c_ptr)
PyNumber_Index = extern("PyNumber_Index", (c_ptr,), c_ptr)
py_float_value_of = extern("py_float_value_of", (c_ptr,), c_double)
py_int_from_f64_exact = extern("py_int_from_f64_exact", (c_double,), c_ptr)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_user_special_dispatch = extern(
    "py_user_special_dispatch",
    (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64, c_ptr, c_ptr), c_ptr,
)


def _raise_scalar(kind: int, message) -> None:
    py_raise_owned(py_exc_new(kind, message))


def _bool_scalar(obj) -> int:
    if ptr_eq(obj, global_load_ptr("py_True")):
        return 1
    if ptr_eq(obj, global_load_ptr("py_False")):
        return 0
    return -1


pcc_capi_builtin_kind = extern("pcc_capi_builtin_kind", (c_ptr,), c_int64)
pcc_capi_cext_type_for_object = extern("pcc_capi_cext_type_for_object", (c_ptr,), c_ptr)


def _number_view(obj, int_only: int):
    """``obj``, or the exact int (or, unless ``int_only``, float) an int or
    float subclass instance holds, as CPython reads a subclass's own digits.
    Anything else comes back unchanged for the caller's own error."""
    if ptr_is_null(obj) or is_tagged_int(obj):
        return obj
    type_tag: int = load_i32(obj, 8)
    if type_tag == PY_TYPE_INT or type_tag == PY_TYPE_BOOL or type_tag == PY_TYPE_FLOAT:
        return obj
    payload = py_number_payload(obj)
    if ptr_is_null(payload):
        return obj
    if is_tagged_int(payload) or load_i32(payload, 8) == PY_TYPE_INT:
        return payload
    if int_only == 0:
        return payload
    return obj


def _is_int_view(obj) -> int:
    """Whether a value from _number_view is an exact int or a bool."""
    if is_tagged_int(obj):
        return 1
    type_tag: int = load_i32(obj, 8)
    return type_tag == PY_TYPE_INT or type_tag == PY_TYPE_BOOL


def _int_view_i64(view, overflow) -> int:
    """The value of an int view; ``overflow`` gets -1 or 1 when it does not fit."""
    store_i32(overflow, 0, 0)
    bool_value: int = _bool_scalar(view)
    if bool_value >= 0:
        return bool_value
    value: int = py_int_to_i64(view, overflow)
    if load_i32(overflow, 0) != 0:
        # Only a heap integer can overflow. Its sign is at offset 16.
        direction: int = 1
        if load_i32(view, 16) < 0:
            direction = -1
        store_i32(overflow, 0, direction)
        return -1
    return value


def _long_is_narrow() -> int:
    """1 where a C long has 32 bits: Windows."""
    if load_i8(target_sys_platform(), 0) == 119:
        return 1
    return 0


def _beyond_long(value: int) -> int:
    """-1 or 1 when a C long cannot hold ``value``, else 0."""
    if _long_is_narrow() != 0:
        if value < -2147483648:
            return -1
        if value > 2147483647:
            return 1
    return 0


def _index_i64(obj, overflow) -> int:
    """An int's value, or that of ``obj.__index__()``. -1 with the error set on failure."""
    store_i32(overflow, 0, 0)
    if is_tagged_int(obj):
        return untag_int(obj)
    if ptr_is_null(obj):
        _raise_scalar(3, cstr("expected int"))
        return -1
    view = _number_view(obj, 1)
    if _is_int_view(view) != 0:
        return _int_view_i64(view, overflow)
    number = PyNumber_Index(obj)
    if ptr_is_null(number):
        return -1
    value: int = _int_view_i64(_number_view(number, 1), overflow)
    py_decref(number)
    return value


def _signed_i64(obj, too_large) -> int:
    overflow = stack_alloc(4)
    value: int = _index_i64(obj, overflow)
    if load_i32(overflow, 0) != 0:
        _raise_scalar(15, too_large)
        return -1
    return value


def _unsigned_object(value: int):
    if not unsigned_greater_i64(value, 9223372036854775807):
        return pcc_capi_class_to_type(py_int_from_i64(value))
    result = py_bigint_alloc(2)
    if ptr_is_null(result):
        return result
    low: int = value & 4294967295
    high: int = (value >> 32) & 4294967295
    store_i32(result, 16, 1)
    store_i32(result, 20, 2)
    store_i32(result, 24, low)
    store_i32(result, 28, high)
    return py_bigint_to_pyobject(result)


def _unsigned_i64_into(obj, output, mask: int, negative, too_large) -> int:
    if ptr_is_null(output):
        return 0
    obj = _number_view(obj, 1)
    if ptr_is_null(obj):
        _raise_scalar(3, cstr("an integer is required"))
        return 0
    if is_tagged_int(obj):
        value: int = untag_int(obj)
        if mask == 0 and value < 0:
            _raise_scalar(15, negative)
            return 0
        store_i64(output, 0, value)
        return 1
    type_tag: int = load_i32(obj, 8)
    if type_tag == PY_TYPE_BOOL:
        store_i64(output, 0, _bool_scalar(obj))
        return 1
    if type_tag != PY_TYPE_INT:
        _raise_scalar(3, cstr("an integer is required"))
        return 0
    if mask == 0 and load_i32(obj, 16) < 0:
        _raise_scalar(15, negative)
        return 0
    ndigits: int = load_i32(obj, 20)
    if ndigits > 2 and mask == 0:
        _raise_scalar(15, too_large)
        return 0
    low: int = 0
    high: int = 0
    if ndigits > 0:
        low = load_i32(obj, 24)
        if low < 0:
            low = low + 4294967296
    if ndigits > 1:
        high = load_i32(obj, 28)
        if high < 0:
            high = high + 4294967296
    raw: int = wrapping_mul_i64(high, 4294967296) + low
    if load_i32(obj, 16) < 0:
        raw = 0 - raw
    store_i64(output, 0, raw)
    return 1


def _unsigned_i64(obj, mask: int, negative, too_large) -> int:
    output = stack_alloc(8)
    store_i64(output, 0, 0)
    if _unsigned_i64_into(obj, output, mask, negative, too_large) == 0:
        return -1
    return load_i64(output, 0)


@c_abi_typed_export("PyBool_FromLong", "ptr", ("long",))
def PyBool_FromLong(value: int):
    result = py_bool_from_bit(value != 0)
    py_incref(result)
    return result


@c_abi_typed_export("PyBool_Check", "i32", ("ptr",))
def PyBool_Check(obj) -> int:
    if ptr_is_null(obj) or is_tagged_int(obj):
        return 0
    if load_i32(obj, 8) == PY_TYPE_BOOL:
        return 1
    return 0


@c_abi_typed_export("PyFloat_FromDouble", "ptr", ("f64",))
def PyFloat_FromDouble(value: float):
    return py_float_from_f64(value)


@c_abi_typed_export("PyFloat_AsDouble", "f64", ("ptr",))
def PyFloat_AsDouble(obj) -> float:
    view = _number_view(obj, 0)
    if ptr_is_null(view):
        _raise_scalar(3, cstr("bad argument type for built-in operation"))
        return -1.0
    value: float = 0.0
    if _is_int_view(view) != 0:
        value = py_float_value_of(view)
        if py_err_occurred() != 0:
            return -1.0
        return value
    type_tag: int = load_i32(view, 8)
    if type_tag == PY_TYPE_FLOAT:
        return py_float_to_f64(view)
    if pcc_capi_is_cext_type_tag(type_tag) != 0:
        if pcc_capi_builtin_kind(pcc_capi_cext_type_for_object(obj)) == PY_TYPE_FLOAT:
            return load_f64(obj, 24)  # ob_fval
        if pcc_capi_number_has_float(obj) == 0:
            py_raise_type_named_error(cstr("must be real number, not "), obj, cstr(""))
            return -1.0
        number = PyNumber_Float(obj)
        if ptr_is_null(number):
            return -1.0
        value = py_float_to_f64(number)
        py_decref(number)
        return value
    # __float__, then __index__.
    scalar = stack_alloc(8)
    handled = stack_alloc(8)
    store_i64(scalar, 0, 0)
    store_i64(handled, 0, 0)
    py_user_special_dispatch(obj, cstr("__float__"), null(), null(), 0, 8, scalar, handled)
    if py_err_occurred() != 0:
        return -1.0
    if load_i64(handled, 0) == 0:
        py_raise_type_named_error(cstr("must be real number, not "), obj, cstr(""))
        return -1.0
    return load_f64(scalar, 0)


@c_abi_typed_export("PyFloat_Check", "i32", ("ptr",))
def PyFloat_Check(obj) -> int:
    if ptr_is_null(obj) or is_tagged_int(obj):
        return 0
    if load_i32(obj, 8) == PY_TYPE_FLOAT:
        return 1
    if pcc_capi_is_cext_type_tag(load_i32(obj, 8)) != 0:
        return pcc_capi_builtin_kind(pcc_capi_cext_type_for_object(obj)) == PY_TYPE_FLOAT
    # A float subclass instance holds an exact float.
    payload = _number_view(obj, 0)
    if not ptr_eq(payload, obj) and not is_tagged_int(payload):
        if load_i32(payload, 8) == PY_TYPE_FLOAT:
            return 1
    return 0


@c_abi_typed_export("PyFloat_CheckExact", "i32", ("ptr",))
def PyFloat_CheckExact(obj) -> int:
    if ptr_is_null(obj) or is_tagged_int(obj):
        return 0
    if load_i32(obj, 8) == PY_TYPE_FLOAT:
        return 1
    return 0


@c_abi_typed_export("PyLong_FromLong", "ptr", ("long",))
def PyLong_FromLong(value: int):
    return pcc_capi_class_to_type(py_int_from_i64(value))


@c_abi_typed_export("PyLong_FromLongLong", "ptr", ("i64",))
def PyLong_FromLongLong(value: int):
    return pcc_capi_class_to_type(py_int_from_i64(value))


@c_abi_typed_export("PyLong_FromInt32", "ptr", ("i32",))
def PyLong_FromInt32(value: int):
    return pcc_capi_class_to_type(py_int_from_i64(value))


@c_abi_typed_export("PyLong_FromInt64", "ptr", ("i64",))
def PyLong_FromInt64(value: int):
    return pcc_capi_class_to_type(py_int_from_i64(value))


@c_abi_typed_export("PyLong_FromSsize_t", "ptr", ("i64",))
def PyLong_FromSsize_t(value: int):
    return pcc_capi_class_to_type(py_int_from_i64(value))


@c_abi_typed_export("PyLong_FromDouble", "ptr", ("f64",))
def PyLong_FromDouble(value: float):
    return pcc_capi_class_to_type(py_int_from_f64_exact(value))


@c_abi_typed_export("PyLong_AsLong", "long", ("ptr",))
def PyLong_AsLong(obj) -> int:
    value: int = _signed_i64(obj, cstr("Python int too large to convert to C long"))
    if _beyond_long(value) != 0:
        _raise_scalar(15, cstr("Python int too large to convert to C long"))
        return -1
    return value


@c_abi_typed_export("PyLong_AsInt", "i32", ("ptr",))
def PyLong_AsInt(obj) -> int:
    value: int = _signed_i64(obj, cstr("Python int too large to convert to C int"))
    if value < -2147483648 or value > 2147483647:
        _raise_scalar(15, cstr("Python int too large to convert to C int"))
        return -1
    return value


@c_abi_typed_export("PyLong_AsInt32", "i32", ("ptr", "ptr"))
def PyLong_AsInt32(obj, output) -> int:
    if ptr_is_null(output):
        _raise_scalar(3, cstr("NULL int32 output pointer"))
        return -1
    value: int = PyLong_AsInt(obj)
    if value == -1 and py_err_occurred() != 0:
        return -1
    store_i32(output, 0, value)
    return 0


@c_abi_typed_export("PyLong_AsInt64", "i32", ("ptr", "ptr"))
def PyLong_AsInt64(obj, output) -> int:
    if ptr_is_null(output):
        _raise_scalar(3, cstr("NULL int64 output pointer"))
        return -1
    value: int = _signed_i64(obj, cstr("integer conversion overflow"))
    if value == -1 and py_err_occurred() != 0:
        return -1
    store_i64(output, 0, value)
    return 0


@c_abi_typed_export("PyLong_AsLongAndOverflow", "long", ("ptr", "ptr"))
def PyLong_AsLongAndOverflow(obj, overflow) -> int:
    direction = stack_alloc(4)
    value: int = _index_i64(obj, direction)
    side: int = load_i32(direction, 0)
    if side == 0:
        side = _beyond_long(value)
        if side != 0:
            value = -1
    if not ptr_is_null(overflow):
        store_i32(overflow, 0, side)
    return value


@c_abi_typed_export("PyLong_AsLongLong", "i64", ("ptr",))
def PyLong_AsLongLong(obj) -> int:
    return _signed_i64(obj, cstr("int too big to convert"))


@c_abi_typed_export("PyLong_AsLongLongAndOverflow", "i64", ("ptr", "ptr"))
def PyLong_AsLongLongAndOverflow(obj, overflow) -> int:
    direction = stack_alloc(4)
    value: int = _index_i64(obj, direction)
    if not ptr_is_null(overflow):
        store_i32(overflow, 0, load_i32(direction, 0))
    return value


@c_abi_typed_export("PyLong_AsDouble", "f64", ("ptr",))
def PyLong_AsDouble(obj) -> float:
    view = _number_view(obj, 1)
    if ptr_is_null(view) or _is_int_view(view) == 0:
        _raise_scalar(3, cstr("an integer is required"))
        return -1.0
    value: float = py_float_value_of(view)
    if py_err_occurred() != 0:
        return -1.0
    return value


@c_abi_typed_export("PyLong_AsSsize_t", "i64", ("ptr",))
def PyLong_AsSsize_t(obj) -> int:
    if is_tagged_int(obj):
        return untag_int(obj)
    view = _number_view(obj, 1)
    if ptr_is_null(view) or _is_int_view(view) == 0:
        _raise_scalar(3, cstr("an integer is required"))
        return -1
    return _signed_i64(view, cstr("Python int too large to convert to C ssize_t"))


@c_abi_typed_export("PyLong_Check", "i32", ("ptr",))
def PyLong_Check(obj) -> int:
    if ptr_is_null(obj):
        return 0
    if is_tagged_int(obj):
        return 1
    type_tag: int = load_i32(obj, 8)
    if type_tag == PY_TYPE_INT or type_tag == PY_TYPE_BOOL:
        return 1
    # An int subclass instance holds an exact int.
    if not ptr_eq(_number_view(obj, 1), obj):
        return 1
    return 0


@c_abi_typed_export("PyLong_CheckExact", "i32", ("ptr",))
def PyLong_CheckExact(obj) -> int:
    if ptr_is_null(obj):
        return 0
    if is_tagged_int(obj):
        return 1
    if load_i32(obj, 8) == PY_TYPE_INT:
        return 1
    return 0


@c_abi_typed_export("PyLong_IsZero", "i32", ("ptr",))
def PyLong_IsZero(obj) -> int:
    if PyLong_Check(obj) == 0:
        _raise_scalar(3, cstr("expected int"))
        return -1
    obj = _number_view(obj, 1)
    bool_value: int = _bool_scalar(obj)
    if bool_value >= 0:
        if bool_value == 0:
            return 1
        return 0
    if is_tagged_int(obj):
        if untag_int(obj) == 0:
            return 1
        return 0
    if load_i32(obj, 16) == 0 or load_i32(obj, 20) == 0:
        return 1
    return 0


@c_abi_typed_export("PyLong_FromUnsignedLong", "ptr", ("long",))
def PyLong_FromUnsignedLong(value: int):
    if _long_is_narrow() != 0:
        return _unsigned_object(value & 0xFFFFFFFF)
    return _unsigned_object(value)


@c_abi_typed_export("PyLong_FromUnsignedLongLong", "ptr", ("u64",))
def PyLong_FromUnsignedLongLong(value: int):
    return _unsigned_object(value)


@c_abi_typed_export("PyLong_FromUInt32", "ptr", ("u32",))
def PyLong_FromUInt32(value: int):
    return _unsigned_object(value & 4294967295)


@c_abi_typed_export("PyLong_FromUInt64", "ptr", ("u64",))
def PyLong_FromUInt64(value: int):
    return _unsigned_object(value)


@c_abi_typed_export("pcc_py_long_from_void_ptr", "ptr", ("ptr",))
def pcc_py_long_from_void_ptr(value):
    return _unsigned_object(ptr_to_int(value))


@c_abi_typed_export("PyLong_FromSize_t", "ptr", ("u64",))
def PyLong_FromSize_t(value: int):
    return _unsigned_object(value)


@c_abi_typed_export("PyLong_AsUInt32", "i32", ("ptr", "ptr"))
def PyLong_AsUInt32(obj, output) -> int:
    if ptr_is_null(output):
        _raise_scalar(3, cstr("NULL uint32 output pointer"))
        return -1
    value: int = _unsigned_i64(
        obj, 0, cstr("can't convert negative int to unsigned"), cstr("integer conversion overflow"),
    )
    if value == -1 and py_err_occurred() != 0:
        return -1
    if unsigned_greater_i64(value, 4294967295):
        _raise_scalar(15, cstr("integer conversion overflow"))
        return -1
    store_i32(output, 0, value)
    return 0


@c_abi_typed_export("PyLong_AsUInt64", "i32", ("ptr", "ptr"))
def PyLong_AsUInt64(obj, output) -> int:
    if ptr_is_null(output):
        _raise_scalar(3, cstr("NULL uint64 output pointer"))
        return -1
    value: int = _unsigned_i64(
        obj, 0, cstr("can't convert negative int to unsigned"), cstr("integer conversion overflow"),
    )
    if value == -1 and py_err_occurred() != 0:
        return -1
    store_i64(output, 0, value)
    return 0


@c_abi_typed_export("PyLong_AsUnsignedLong", "long", ("ptr",))
def PyLong_AsUnsignedLong(obj) -> int:
    value: int = _unsigned_i64(
        obj, 0, cstr("can't convert negative value to unsigned int"),
        cstr("Python int too large to convert to C unsigned long"),
    )
    if _long_is_narrow() != 0 and (value < 0 or value > 0xFFFFFFFF):
        if value != -1 or py_err_occurred() == 0:
            _raise_scalar(15, cstr("Python int too large to convert to C unsigned long"))
        return -1
    return value


@c_abi_typed_export("PyLong_AsUnsignedLongLong", "u64", ("ptr",))
def PyLong_AsUnsignedLongLong(obj) -> int:
    return _unsigned_i64(
        obj, 0, cstr("can't convert negative int to unsigned"), cstr("int too big to convert"),
    )


@c_abi_typed_export("PyLong_AsUnsignedLongLongMask", "u64", ("ptr",))
def PyLong_AsUnsignedLongLongMask(obj) -> int:
    if ptr_is_null(obj) or _is_int_view(_number_view(obj, 1)) != 0:
        return _unsigned_i64(obj, 1, null(), null())
    number = PyNumber_Index(obj)
    if ptr_is_null(number):
        return -1
    value: int = _unsigned_i64(number, 1, null(), null())
    py_decref(number)
    return value


@c_abi_typed_export("PyLong_AsUnsignedLongMask", "long", ("ptr",))
def PyLong_AsUnsignedLongMask(obj) -> int:
    value: int = PyLong_AsUnsignedLongLongMask(obj)
    if _long_is_narrow() != 0 and (value != -1 or py_err_occurred() == 0):
        return value & 0xFFFFFFFF
    return value


@c_abi_typed_export("pcc_py_long_as_void_ptr", "ptr", ("ptr",))
def pcc_py_long_as_void_ptr(obj):
    # A negative int gives the bits of its signed value.
    overflow = stack_alloc(4)
    view = _number_view(obj, 1)
    value: int = 0
    if not ptr_is_null(view) and _is_int_view(view) != 0:
        value = _int_view_i64(view, overflow)
        if load_i32(overflow, 0) == 0:
            return int_to_ptr(value)
    value = _unsigned_i64(
        obj, 0, cstr("Python int too large to convert to C long"),
        cstr("Python int too large to convert to C unsigned long"),
    )
    if value == -1 and py_err_occurred() != 0:
        return null()
    return int_to_ptr(value)


@c_abi_typed_export("PyLong_FromVoidPtr", "ptr", ("ptr",))
def PyLong_FromVoidPtr(value):
    return pcc_py_long_from_void_ptr(value)


@c_abi_typed_export("PyLong_AsVoidPtr", "ptr", ("ptr",))
def PyLong_AsVoidPtr(obj):
    return pcc_py_long_as_void_ptr(obj)


@c_abi_typed_export("PyLong_AsSize_t", "u64", ("ptr",))
def PyLong_AsSize_t(obj) -> int:
    return _unsigned_i64(
        obj, 0, cstr("can't convert negative value to size_t"),
        cstr("Python int too large to convert to C size_t"),
    )
