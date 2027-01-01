"""pcc-Python owners for the no-libpython C-API number surface.

Every operator delegates to the entry point of the Python operator (py_obj_add,
py_obj_inplace_op, ...), which knows builtin values, classes and the number
slots of C types.  The conversions follow CPython's PyNumber_Long, _Float and
_Index.

Owned surface (stable C ABI names):

  PyNumber_Check, PyNumber_Long, PyNumber_Float, PyNumber_Index,
  PyNumber_Absolute, PyNumber_Negative, PyNumber_Positive, PyNumber_Invert,
  PyNumber_Add, PyNumber_Subtract, PyNumber_Multiply, PyNumber_Remainder,
  PyNumber_Divmod, PyNumber_Power, PyNumber_FloorDivide, PyNumber_TrueDivide,
  PyNumber_Lshift, PyNumber_Rshift, PyNumber_And, PyNumber_Xor, PyNumber_Or,
  PyNumber_AsSsize_t, PyNumber_MatrixMultiply, PyNumber_InPlaceAdd,
  PyNumber_InPlaceSubtract, PyNumber_InPlaceMultiply, PyNumber_InPlaceTrueDivide,
  PyNumber_InPlaceFloorDivide, PyNumber_InPlaceRemainder, PyNumber_InPlacePower,
  PyNumber_InPlaceLshift, PyNumber_InPlaceRshift, PyNumber_InPlaceAnd,
  PyNumber_InPlaceXor, PyNumber_InPlaceOr, PyNumber_InPlaceMatrixMultiply

Public object type tags come from the generated ``py_abi_constants`` module.
Private exception codes remain owned by the number C-API contract:
  PY_EXC_TYPEERROR = 3, PY_EXC_VALUEERROR = 2
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import PY_TYPE_BOOL, PY_TYPE_COMPLEX, PY_TYPE_FLOAT, PY_TYPE_INT

from pcc.extern import c_abi_typed_export, c_double, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr,
    global_load_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    null,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
)

pcc_extension_call_ptr1 = extern("pcc_extension_call_ptr1", (c_ptr, c_ptr), c_ptr)

py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_float_from_f64 = extern("py_float_from_f64", (c_double,), c_ptr)
py_float_value_of = extern("py_float_value_of", (c_ptr,), c_double)
py_float_text_value = extern("py_float_text_value", (c_ptr, c_ptr), c_double)
py_int_from_text_value = extern("py_int_from_text_value", (c_ptr, c_int64), c_ptr)
py_number_payload = extern("py_number_payload", (c_ptr,), c_ptr)
py_obj_as_int_object = extern("py_obj_as_int_object", (c_ptr, c_int64), c_ptr)
py_obj_index = extern("py_obj_index", (c_ptr,), c_ptr)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_is_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,), c_int64)
PyLong_Check = extern("PyLong_Check", (c_ptr,), c_int32)
py_raise_conversion_result_error = extern(
    "py_raise_conversion_result_error", (c_ptr, c_ptr, c_ptr), c_ptr
)
py_obj_has_index = extern("py_obj_has_index", (c_ptr,), c_int64)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_runtime_error_if_unset = extern(
    "py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr
)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_int_cmp = extern("py_int_cmp", (c_ptr, c_ptr), c_int64)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
pcc_capi_raise_class_joined = extern("pcc_capi_raise_class_joined", (c_ptr, c_ptr, c_ptr, c_ptr), c_void)
PyLong_AsSsize_t = extern("PyLong_AsSsize_t", (c_ptr,), c_int64)
pcc_capi_type = extern("pcc_capi_type", (c_ptr,), c_ptr)


def _py_none() -> c_ptr:
    return global_load_ptr("py_None")


def _py_true() -> c_ptr:
    return global_load_ptr("py_True")


def _is_intlike(obj) -> int:
    if ptr_is_null(obj):
        return 0
    if is_tagged_int(obj):
        return 1
    tag: int = load_i32(obj, 8)
    if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL:  # PY_TYPE_INT / BOOL
        return 1
    return 0


def _call_int_conversion_slot(obj, slot, error_message) -> c_ptr:
    if ptr_is_null(slot):
        return null()
    result = pcc_extension_call_ptr1(slot, obj)
    if ptr_is_null(result):
        py_runtime_error_if_unset(
            cstr("pcc_capi_call_int_conversion_slot"),
            cstr(
                "integer conversion slot returned NULL without setting an exception"
            ),
        )
        return null()
    if _is_intlike(result) == 0:
        py_raise_conversion_result_error(obj, error_message, result)
        py_decref(result)
        return null()
    return result


def _is_floatlike(obj) -> int:
    if ptr_is_null(obj) or is_tagged_int(obj):
        return 0
    if load_i32(obj, 8) == PY_TYPE_FLOAT:  # PY_TYPE_FLOAT
        return 1
    return 0


def _is_numberlike(obj) -> int:
    if _is_intlike(obj) != 0:
        return 1
    if _is_floatlike(obj) != 0:
        return 1
    return 0


def _number_methods(obj) -> c_ptr:
    if ptr_is_null(obj) or is_tagged_int(obj):
        return null()
    type_obj = pcc_capi_type(obj)
    if ptr_is_null(type_obj):
        return null()
    return load_ptr(type_obj, 104)  # tp_as_number


def _is_extension_instance(obj) -> int:
    return not is_tagged_int(obj) and pcc_capi_is_cext_type_tag(load_i32(obj, 8)) != 0


@c_abi_typed_export("PyNumber_Check", "i32", ("ptr",))
def PyNumber_Check(obj) -> int:
    if _is_numberlike(obj) != 0:
        return 1
    if ptr_is_null(obj):
        return 0
    if load_i32(obj, 8) == PY_TYPE_COMPLEX:
        return 1
    methods = _number_methods(obj)
    if ptr_is_null(methods):
        return 0
    if (
        not ptr_is_null(load_ptr(methods, 128))  # nb_int
        or not ptr_is_null(load_ptr(methods, 264))  # nb_index
        or not ptr_is_null(load_ptr(methods, 144))  # nb_float
    ):
        return 1
    return 0


@c_abi_typed_export("PyIndex_Check", "i32", ("ptr",))
def PyIndex_Check(obj) -> int:
    if _is_intlike(obj) != 0:
        return 1
    if ptr_is_null(obj):
        return 0
    if _is_extension_instance(obj) == 0:
        return 1 if py_obj_has_index(obj) != 0 else 0
    methods = _number_methods(obj)
    if ptr_is_null(methods) or ptr_is_null(load_ptr(methods, 264)):  # nb_index
        return 0
    return 1


@c_abi_typed_export("PyNumber_Index", "ptr", ("ptr",))
def PyNumber_Index(obj) -> c_ptr:
    if ptr_is_null(obj):
        _type_error(cstr("expected integer index"))
        return null()
    if not is_tagged_int(obj) and load_i32(obj, 8) == PY_TYPE_BOOL:  # PY_TYPE_BOOL
        if obj == _py_true():
            return py_int_from_i64(1)
        return py_int_from_i64(0)
    if _is_intlike(obj) == 0:
        methods = _number_methods(obj)
        if not ptr_is_null(methods) and not ptr_is_null(load_ptr(methods, 264)):
            return _call_int_conversion_slot(
                obj,
                load_ptr(methods, 264),
                cstr(".__index__() must return an int, not "),
            )
        if _is_extension_instance(obj) == 0:
            # The digits of an int subclass, or a class's own __index__.
            if not ptr_is_null(py_number_payload(obj)) and PyLong_Check(obj) != 0:
                py_incref(obj)
                return obj
            return py_obj_index(obj)
        return py_raise_type_named_error(
            cstr("'"), obj, cstr("' object cannot be interpreted as an integer"),
        )
    py_incref(obj)
    return obj


@c_abi_typed_export("PyNumber_Long", "ptr", ("ptr",))
def PyNumber_Long(obj) -> c_ptr:
    if ptr_is_null(obj):
        _type_error(cstr("bad argument type for built-in operation"))
        return null()
    if _is_extension_instance(obj) == 0:
        return py_obj_as_int_object(obj, 10)
    methods = _number_methods(obj)
    if not ptr_is_null(methods):
        if not ptr_is_null(load_ptr(methods, 128)):
            return _call_int_conversion_slot(
                obj,
                load_ptr(methods, 128),
                cstr(".__int__() must return an int, not "),
            )
        if not ptr_is_null(load_ptr(methods, 264)):
            return _call_int_conversion_slot(
                obj,
                load_ptr(methods, 264),
                cstr(".__index__() must return an int, not "),
            )
    parsed = py_int_from_text_value(obj, 10)
    if not ptr_is_null(parsed) or py_err_occurred() != 0:
        return parsed
    return py_raise_type_named_error(
        cstr("int() argument must be a string, a bytes-like object or a real number, not '"),
        obj, cstr("'"),
    )


@c_abi_typed_export("PyNumber_Float", "ptr", ("ptr",))
def PyNumber_Float(obj) -> c_ptr:
    if ptr_is_null(obj):
        _type_error(cstr("bad argument type for built-in operation"))
        return null()
    if _is_floatlike(obj) != 0:
        py_incref(obj)
        return obj
    if _is_extension_instance(obj) == 0:
        # An int or float subclass converts by the number it holds.
        payload = py_number_payload(obj)
        if ptr_is_null(payload):
            payload = obj
        value: float = py_float_value_of(payload)
        if py_err_occurred() != 0:
            return null()
        return py_float_from_f64(value)
    methods = _number_methods(obj)
    if not ptr_is_null(methods):
        slot = load_ptr(methods, 144)  # nb_float
        if not ptr_is_null(slot):
            result = pcc_extension_call_ptr1(slot, obj)
            if ptr_is_null(result):
                py_runtime_error_if_unset(
                    cstr("nb_float"), cstr("nb_float returned NULL without setting an exception")
                )
                return null()
            if _is_floatlike(result) != 0:
                return result
            py_raise_conversion_result_error(obj, cstr(".__float__() must return a float, not "), result)
            py_decref(result)
            return null()
        if not ptr_is_null(load_ptr(methods, 264)):  # nb_index
            index = PyNumber_Index(obj)
            if ptr_is_null(index):
                return null()
            number: float = py_float_value_of(index)
            py_decref(index)
            if py_err_occurred() != 0:
                return null()
            return py_float_from_f64(number)
    handled = stack_alloc(8)
    parsed: float = py_float_text_value(obj, handled)
    if py_err_occurred() != 0:
        return null()
    if load_i64(handled, 0) != 0:
        return py_float_from_f64(parsed)
    return py_raise_type_named_error(
        cstr("float() argument must be a string or a real number, not '"), obj, cstr("'"),
    )


@c_abi_typed_export("pcc_capi_number_has_float", "i64", ("ptr",))
def pcc_capi_number_has_float(obj) -> int:
    """Whether an extension object's type has nb_float or nb_index."""
    methods = _number_methods(obj)
    if ptr_is_null(methods):
        return 0
    return not ptr_is_null(load_ptr(methods, 144)) or not ptr_is_null(load_ptr(methods, 264))


# Every operator takes the path the Python statement takes, so C types,
# classes, builtin values and their subclasses answer alike.  The in-place
# codes are py_protocol_runtime._inplace_dunder's.
py_obj_abs = extern("py_obj_abs", (c_ptr,), c_ptr)
py_obj_neg = extern("py_obj_neg", (c_ptr,), c_ptr)
py_obj_pos = extern("py_obj_pos", (c_ptr,), c_ptr)
py_obj_invert = extern("py_obj_invert", (c_ptr,), c_ptr)
py_obj_add = extern("py_obj_add", (c_ptr, c_ptr), c_ptr)
py_obj_sub = extern("py_obj_sub", (c_ptr, c_ptr), c_ptr)
py_obj_mul = extern("py_obj_mul", (c_ptr, c_ptr), c_ptr)
py_obj_mod = extern("py_obj_mod", (c_ptr, c_ptr), c_ptr)
py_obj_floordiv = extern("py_obj_floordiv", (c_ptr, c_ptr), c_ptr)
py_obj_truediv = extern("py_obj_truediv", (c_ptr, c_ptr), c_ptr)
py_obj_lshift = extern("py_obj_lshift", (c_ptr, c_ptr), c_ptr)
py_obj_rshift = extern("py_obj_rshift", (c_ptr, c_ptr), c_ptr)
py_obj_and = extern("py_obj_and", (c_ptr, c_ptr), c_ptr)
py_obj_xor = extern("py_obj_xor", (c_ptr, c_ptr), c_ptr)
py_obj_or = extern("py_obj_or", (c_ptr, c_ptr), c_ptr)
py_obj_divmod = extern("py_obj_divmod", (c_ptr, c_ptr), c_ptr)
py_obj_ternary_pow = extern("py_obj_ternary_pow", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_inplace_op = extern("py_obj_inplace_op", (c_ptr, c_ptr, c_int64), c_ptr)
py_user_matmul_dispatch = extern("py_user_matmul_dispatch", (c_ptr, c_ptr), c_ptr)


def _missing_operand() -> c_ptr:
    if py_err_occurred() == 0:
        py_raise_owned(py_exc_new(64, cstr("null argument to internal routine")))  # SystemError
    return null()


@c_abi_typed_export("PyNumber_Absolute", "ptr", ("ptr",))
def PyNumber_Absolute(obj) -> c_ptr:
    if ptr_is_null(obj):
        return _missing_operand()
    return py_obj_abs(obj)


@c_abi_typed_export("PyNumber_Negative", "ptr", ("ptr",))
def PyNumber_Negative(obj) -> c_ptr:
    if ptr_is_null(obj):
        return _missing_operand()
    return py_obj_neg(obj)


@c_abi_typed_export("PyNumber_Positive", "ptr", ("ptr",))
def PyNumber_Positive(obj) -> c_ptr:
    if ptr_is_null(obj):
        return _missing_operand()
    return py_obj_pos(obj)


@c_abi_typed_export("PyNumber_Invert", "ptr", ("ptr",))
def PyNumber_Invert(obj) -> c_ptr:
    if ptr_is_null(obj):
        return _missing_operand()
    return py_obj_invert(obj)


@c_abi_typed_export("PyNumber_Add", "ptr", ("ptr", "ptr"))
def PyNumber_Add(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_add(left, right)


@c_abi_typed_export("PyNumber_Subtract", "ptr", ("ptr", "ptr"))
def PyNumber_Subtract(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_sub(left, right)


@c_abi_typed_export("PyNumber_Multiply", "ptr", ("ptr", "ptr"))
def PyNumber_Multiply(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_mul(left, right)


@c_abi_typed_export("PyNumber_Remainder", "ptr", ("ptr", "ptr"))
def PyNumber_Remainder(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_mod(left, right)


@c_abi_typed_export("PyNumber_FloorDivide", "ptr", ("ptr", "ptr"))
def PyNumber_FloorDivide(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_floordiv(left, right)


@c_abi_typed_export("PyNumber_TrueDivide", "ptr", ("ptr", "ptr"))
def PyNumber_TrueDivide(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_truediv(left, right)


@c_abi_typed_export("PyNumber_Lshift", "ptr", ("ptr", "ptr"))
def PyNumber_Lshift(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_lshift(left, right)


@c_abi_typed_export("PyNumber_Rshift", "ptr", ("ptr", "ptr"))
def PyNumber_Rshift(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_rshift(left, right)


@c_abi_typed_export("PyNumber_And", "ptr", ("ptr", "ptr"))
def PyNumber_And(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_and(left, right)


@c_abi_typed_export("PyNumber_Xor", "ptr", ("ptr", "ptr"))
def PyNumber_Xor(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_xor(left, right)


@c_abi_typed_export("PyNumber_Or", "ptr", ("ptr", "ptr"))
def PyNumber_Or(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_or(left, right)


@c_abi_typed_export("PyNumber_Divmod", "ptr", ("ptr", "ptr"))
def PyNumber_Divmod(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_divmod(left, right)


@c_abi_typed_export("PyNumber_MatrixMultiply", "ptr", ("ptr", "ptr"))
def PyNumber_MatrixMultiply(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_user_matmul_dispatch(left, right)


@c_abi_typed_export("PyNumber_Power", "ptr", ("ptr", "ptr", "ptr"))
def PyNumber_Power(left, right, mod) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right) or ptr_is_null(mod):
        return _missing_operand()
    return py_obj_ternary_pow(left, right, mod)


@c_abi_typed_export("PyNumber_InPlaceAdd", "ptr", ("ptr", "ptr"))
def PyNumber_InPlaceAdd(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_inplace_op(left, right, 0)


@c_abi_typed_export("PyNumber_InPlaceSubtract", "ptr", ("ptr", "ptr"))
def PyNumber_InPlaceSubtract(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_inplace_op(left, right, 1)


@c_abi_typed_export("PyNumber_InPlaceMultiply", "ptr", ("ptr", "ptr"))
def PyNumber_InPlaceMultiply(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_inplace_op(left, right, 2)


@c_abi_typed_export("PyNumber_InPlaceTrueDivide", "ptr", ("ptr", "ptr"))
def PyNumber_InPlaceTrueDivide(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_inplace_op(left, right, 3)


@c_abi_typed_export("PyNumber_InPlaceFloorDivide", "ptr", ("ptr", "ptr"))
def PyNumber_InPlaceFloorDivide(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_inplace_op(left, right, 4)


@c_abi_typed_export("PyNumber_InPlaceRemainder", "ptr", ("ptr", "ptr"))
def PyNumber_InPlaceRemainder(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_inplace_op(left, right, 5)


@c_abi_typed_export("PyNumber_InPlaceOr", "ptr", ("ptr", "ptr"))
def PyNumber_InPlaceOr(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_inplace_op(left, right, 6)


@c_abi_typed_export("PyNumber_InPlaceAnd", "ptr", ("ptr", "ptr"))
def PyNumber_InPlaceAnd(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_inplace_op(left, right, 7)


@c_abi_typed_export("PyNumber_InPlaceXor", "ptr", ("ptr", "ptr"))
def PyNumber_InPlaceXor(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_inplace_op(left, right, 8)


@c_abi_typed_export("PyNumber_InPlaceLshift", "ptr", ("ptr", "ptr"))
def PyNumber_InPlaceLshift(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_inplace_op(left, right, 9)


@c_abi_typed_export("PyNumber_InPlaceRshift", "ptr", ("ptr", "ptr"))
def PyNumber_InPlaceRshift(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_inplace_op(left, right, 10)


@c_abi_typed_export("PyNumber_InPlaceMatrixMultiply", "ptr", ("ptr", "ptr"))
def PyNumber_InPlaceMatrixMultiply(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        return _missing_operand()
    return py_obj_inplace_op(left, right, 12)


@c_abi_typed_export("PyNumber_InPlacePower", "ptr", ("ptr", "ptr", "ptr"))
def PyNumber_InPlacePower(left, right, mod) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right) or ptr_is_null(mod):
        return _missing_operand()
    if not ptr_eq(mod, _py_none()):
        return py_obj_ternary_pow(left, right, mod)
    return py_obj_inplace_op(left, right, 11)


@c_abi_typed_export("PyNumber_AsSsize_t", "i64", ("ptr", "ptr"))
def PyNumber_AsSsize_t(obj, exc) -> int:
    """``obj`` by the index protocol as a Py_ssize_t.  A value out of range
    raises ``exc``, or is clipped when ``exc`` is NULL."""
    index = PyNumber_Index(obj)
    if ptr_is_null(index):
        return -1
    value: int = PyLong_AsSsize_t(index)
    if py_err_occurred() == 0:
        py_decref(index)
        return value
    if py_exc_matches(py_current_exception(), py_exc_builtin_class(15)) == 0:  # OverflowError
        py_decref(index)
        return -1
    py_clear_exception()
    if ptr_is_null(exc):
        zero = py_int_from_i64(0)
        value = 9223372036854775807
        if py_int_cmp(index, zero) < 0:
            value = -9223372036854775807 - 1
        py_decref(index)
        return value
    py_decref(index)
    name = py_obj_type_name(obj)
    if not ptr_is_null(name):
        pcc_capi_raise_class_joined(
            exc, cstr("cannot fit '"), py_str_utf8(name), cstr("' into an index-sized integer"))
        py_decref(name)
    return -1


# --- helpers -------------------------------------------------------


def _type_error(message) -> None:
    py_raise_owned(py_exc_new(3, message))  # PY_EXC_TYPEERROR
