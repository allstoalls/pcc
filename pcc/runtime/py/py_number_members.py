"""int, bool, float and complex attributes and methods as members of their type objects.

py_class installs one native function per operation below in the namespace of
each type object that defines it (py_number_member_owned); bool reaches int's through its base, as
in CPython. The data attributes (real, imag, numerator, denominator) are
properties whose getter is that function, and the methods carry their
CPython 3.15 signature for the native binder, so getattr, ``type(x).name``,
bound methods and format fields (``"{0.real}"``) reach one implementation:

- Numeric Types -- int, float, complex:
  https://docs.python.org/3/library/stdtypes.html#numeric-types-int-float-complex
- Additional Methods on Integer Types:
  https://docs.python.org/3/library/stdtypes.html#additional-methods-on-integer-types
- Additional Methods on Float:
  https://docs.python.org/3/library/stdtypes.html#additional-methods-on-float

Operations 12-59 are the special methods of ``vars(int)`` and
``vars(float)`` (Basic customization, Emulating numeric types:
https://docs.python.org/3/reference/datamodel.html#emulating-numeric-types).
A subclass of int or float reaches them through its MRO, so its instances
add, compare, hash and print as their value does. Each computes on exact
values with the generic operation and answers NotImplemented for an operand
the type does not accept, as int's and float's slots do.

Operations 60-61 are int.from_bytes and float.fromhex, classmethods in
CPython: the class the descriptor binds is their receiver, and a subclass
gets ``cls(value)`` as int_from_bytes_impl and float_fromhex build it.
Operation 62 is complex.__complex__, 63 the from_number of float and complex
and 64 int.__sizeof__.

The installing entry has already checked that the receiver belongs to the
owning type (an int, a tagged int, a bool or an int subclass instance for
int; a float or a float subclass instance for float; a complex for complex;
an instance of a C type below float or complex) and passes its exact value. The function binder words argument errors as CPython's method
descriptors do ("int.bit_length() takes no arguments (1 given)"; py_func
_member_signature_error).
"""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_double, c_ptr, c_int32, c_int64, c_void
from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PYCOMPLEXOBJECT_IMAG_OFFSET,
    PYCOMPLEXOBJECT_REAL_OFFSET,
    PYFLOATOBJECT_VALUE_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PY_TYPE_BOOL,
    PY_TYPE_COMPLEX,
    PY_TYPE_FLOAT,
    PY_TYPE_INT,
)
from pcc.unsafe import (
    cstr,
    global_load_ptr,
    is_tagged_int,
    load_f64,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    store_i8,
)

py_member_signature_new = extern("py_member_signature_new", (c_int64,), c_ptr)
py_member_formal = extern("py_member_formal", (c_ptr, c_int64, c_ptr, c_int64, c_ptr), c_int64)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_int_new_heap = extern("py_int_new_heap", (c_int64,), c_ptr)
py_int_to_i64 = extern("py_int_to_i64", (c_ptr, c_ptr), c_int64)
py_bigint_from_any = extern("py_bigint_from_any", (c_ptr,), c_ptr)
py_bigint_to_pyobject = extern("py_bigint_to_pyobject", (c_ptr,), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
py_int_bit_length = extern("py_int_bit_length", (c_ptr,), c_int64)
py_int_bit_count = extern("py_int_bit_count", (c_ptr,), c_int64)
py_int_to_bytes_args = extern("py_int_to_bytes_args", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_float_from_f64 = extern("py_float_from_f64", (c_double,), c_ptr)
py_float_is_integer = extern("py_float_is_integer", (c_ptr,), c_int64)
py_float_as_integer_ratio = extern("py_float_as_integer_ratio", (c_ptr,), c_ptr)
py_bool_from_bit = extern("py_bool_from_bit", (c_int32,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
pcc_capi_builtin_value = extern("pcc_capi_builtin_value", (c_ptr,), c_ptr)
py_complex_new = extern("py_complex_new", (c_double, c_double), c_ptr)
py_complex_real = extern("py_complex_real", (c_ptr,), c_ptr)
py_complex_imag = extern("py_complex_imag", (c_ptr,), c_ptr)
py_complex_conjugate = extern("py_complex_conjugate", (c_ptr,), c_ptr)
py_obj_add = extern("py_obj_add", (c_ptr, c_ptr), c_ptr)
py_obj_sub = extern("py_obj_sub", (c_ptr, c_ptr), c_ptr)
py_obj_mul = extern("py_obj_mul", (c_ptr, c_ptr), c_ptr)
py_obj_truediv = extern("py_obj_truediv", (c_ptr, c_ptr), c_ptr)
py_obj_floordiv = extern("py_obj_floordiv", (c_ptr, c_ptr), c_ptr)
py_obj_mod = extern("py_obj_mod", (c_ptr, c_ptr), c_ptr)
py_obj_divmod = extern("py_obj_divmod", (c_ptr, c_ptr), c_ptr)
py_obj_pow = extern("py_obj_pow", (c_ptr, c_ptr), c_ptr)
py_obj_ternary_pow = extern("py_obj_ternary_pow", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_and = extern("py_obj_and", (c_ptr, c_ptr), c_ptr)
py_obj_or = extern("py_obj_or", (c_ptr, c_ptr), c_ptr)
py_obj_xor = extern("py_obj_xor", (c_ptr, c_ptr), c_ptr)
py_obj_lshift = extern("py_obj_lshift", (c_ptr, c_ptr), c_ptr)
py_obj_rshift = extern("py_obj_rshift", (c_ptr, c_ptr), c_ptr)
py_obj_eq = extern("py_obj_eq", (c_ptr, c_ptr), c_int64)
py_obj_lt = extern("py_obj_lt", (c_ptr, c_ptr), c_int64)
py_obj_le = extern("py_obj_le", (c_ptr, c_ptr), c_int64)
py_obj_gt = extern("py_obj_gt", (c_ptr, c_ptr), c_int64)
py_obj_ge = extern("py_obj_ge", (c_ptr, c_ptr), c_int64)
py_obj_neg = extern("py_obj_neg", (c_ptr,), c_ptr)
py_obj_pos = extern("py_obj_pos", (c_ptr,), c_ptr)
py_obj_invert = extern("py_obj_invert", (c_ptr,), c_ptr)
py_obj_abs = extern("py_obj_abs", (c_ptr,), c_ptr)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_obj_hash = extern("py_obj_hash", (c_ptr,), c_int64)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_str = extern("py_obj_str", (c_ptr,), c_ptr)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_str_payload = extern("py_str_payload", (c_ptr,), c_ptr)
py_obj_format_for = extern("py_obj_format_for", (c_ptr, c_ptr, c_ptr), c_ptr)
py_builtin_round = extern("py_builtin_round", (c_ptr, c_ptr), c_ptr)
py_float_to_f64 = extern("py_float_to_f64", (c_ptr,), c_double)
py_int_from_bytes_signed = extern("py_int_from_bytes_signed", (c_ptr, c_ptr, c_int64), c_ptr)
py_float_fromhex = extern("py_float_fromhex", (c_ptr,), c_ptr)
py_real_number = extern("py_real_number", (c_ptr,), c_ptr)
py_complex_from_object = extern("py_complex_from_object", (c_ptr,), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_sizeof = extern("py_obj_sizeof", (c_ptr,), c_int64)
py_int_from_f64_exact = extern("py_int_from_f64_exact", (c_double,), c_ptr)
floor_c = extern("floor", (c_double,), c_double)
ceil_c = extern("ceil", (c_double,), c_double)

# Operations. 1-4 are data attributes, the rest methods.
_NUMBER_MEMBER_REAL = 1
_NUMBER_MEMBER_IMAG = 2
_NUMBER_MEMBER_NUMERATOR = 3
_NUMBER_MEMBER_DENOMINATOR = 4
_NUMBER_MEMBER_CONJUGATE = 5
_NUMBER_MEMBER_BIT_LENGTH = 6
_NUMBER_MEMBER_BIT_COUNT = 7
_NUMBER_MEMBER_TO_BYTES = 8
_NUMBER_MEMBER_AS_INTEGER_RATIO = 9
_NUMBER_MEMBER_IS_INTEGER = 10
_NUMBER_MEMBER_HEX = 11
# Special methods, in the order of _SPECIAL_NAMES. 12-19 are the forward
# arithmetic operators and 20-27 their reflections (both: int and float);
# 28-32 the bitwise operators and 33-37 their reflections (int only);
# 38-43 the rich comparisons; 44-55 the unary and conversion methods;
# 56-57 __invert__ and __index__ (int only); 58 __round__, 59 __format__.
_NUMBER_SPECIAL_FIRST = 12
_NUMBER_REFLECTED_FIRST = 20
_NUMBER_BITWISE_FIRST = 28
_NUMBER_BITWISE_REFLECTED_FIRST = 33
_NUMBER_COMPARE_FIRST = 38
_NUMBER_NEG = 44
_NUMBER_POS = 45
_NUMBER_ABS = 46
_NUMBER_BOOL = 47
_NUMBER_INT = 48
_NUMBER_FLOAT = 49
_NUMBER_TRUNC = 50
_NUMBER_FLOOR = 51
_NUMBER_CEIL = 52
_NUMBER_HASH = 53
_NUMBER_REPR = 54
_NUMBER_GETNEWARGS = 55
_NUMBER_INVERT = 56
_NUMBER_INDEX = 57
_NUMBER_ROUND = 58
_NUMBER_FORMAT = 59
_NUMBER_POW = 19
_NUMBER_RPOW = 27
# Class methods: int.from_bytes and float.fromhex.
_NUMBER_FROM_BYTES = 60
_NUMBER_FROMHEX = 61
_NUMBER_COMPLEX = 62  # complex.__complex__
_NUMBER_FROM_NUMBER = 63
_NUMBER_SIZEOF = 64  # int.__sizeof__
# Arithmetic codes shared by a forward operator and its reflection.
_ARITH_DIVMOD = 6
_ARITH_POW = 7

# Native binder formal kinds (py_func signature v1).
_SIG_POSITIONAL = 0
_SIG_POSITIONAL_ONLY = 1
_SIG_KEYWORD_ONLY = 2


def _special_name(operation: int):
    """The name of special method ``operation`` (12-59): an entry of one
    static NUL-separated table."""
    table = cstr("__add__\x00__sub__\x00__mul__\x00__truediv__\x00__floordiv__\x00__mod__\x00__divmod__\x00__pow__\x00"
                 "__radd__\x00__rsub__\x00__rmul__\x00__rtruediv__\x00__rfloordiv__\x00__rmod__\x00__rdivmod__\x00__rpow__\x00"
                 "__and__\x00__or__\x00__xor__\x00__lshift__\x00__rshift__\x00"
                 "__rand__\x00__ror__\x00__rxor__\x00__rlshift__\x00__rrshift__\x00"
                 "__eq__\x00__ne__\x00__lt__\x00__le__\x00__gt__\x00__ge__\x00"
                 "__neg__\x00__pos__\x00__abs__\x00__bool__\x00__int__\x00__float__\x00__trunc__\x00"
                 "__floor__\x00__ceil__\x00__hash__\x00__repr__\x00__getnewargs__\x00"
                 "__invert__\x00__index__\x00__round__\x00__format__\x00")
    skip: int = operation - _NUMBER_SPECIAL_FIRST
    at: int = 0
    while skip > 0:
        if load_i8(table, at) == 0:
            skip = skip - 1
        at = at + 1
    return ptr_add(table, at)


@c_abi_export("py_number_member_name")
def py_number_member_name(operation: int):
    """The attribute name of number member ``operation`` (a static C string)."""
    if operation == _NUMBER_FROM_BYTES:
        return cstr("from_bytes")
    if operation == _NUMBER_FROMHEX:
        return cstr("fromhex")
    if operation == _NUMBER_COMPLEX:
        return cstr("__complex__")
    if operation == _NUMBER_FROM_NUMBER:
        return cstr("from_number")
    if operation == _NUMBER_SIZEOF:
        return cstr("__sizeof__")
    if operation >= _NUMBER_SPECIAL_FIRST:
        return _special_name(operation)
    if operation == _NUMBER_MEMBER_REAL:
        return cstr("real")
    if operation == _NUMBER_MEMBER_IMAG:
        return cstr("imag")
    if operation == _NUMBER_MEMBER_NUMERATOR:
        return cstr("numerator")
    if operation == _NUMBER_MEMBER_DENOMINATOR:
        return cstr("denominator")
    if operation == _NUMBER_MEMBER_CONJUGATE:
        return cstr("conjugate")
    if operation == _NUMBER_MEMBER_BIT_LENGTH:
        return cstr("bit_length")
    if operation == _NUMBER_MEMBER_BIT_COUNT:
        return cstr("bit_count")
    if operation == _NUMBER_MEMBER_TO_BYTES:
        return cstr("to_bytes")
    if operation == _NUMBER_MEMBER_AS_INTEGER_RATIO:
        return cstr("as_integer_ratio")
    if operation == _NUMBER_MEMBER_IS_INTEGER:
        return cstr("is_integer")
    return cstr("hex")


@c_abi_export("py_number_member_is_data")
def py_number_member_is_data(operation: int) -> int:
    """Whether member ``operation`` is a data attribute (a property getter)."""
    return 1 if operation <= _NUMBER_MEMBER_DENOMINATOR else 0


@c_abi_export("py_number_member_is_slot")
def py_number_member_is_slot(operation: int) -> int:
    """Whether member ``operation`` is a slot wrapper in CPython (int.__add__)
    rather than a method descriptor (__trunc__, __floor__, __ceil__,
    __round__, __format__, __getnewargs__) or a classmethod."""
    if operation < _NUMBER_SPECIAL_FIRST or operation >= _NUMBER_ROUND:
        return 0
    if operation == _NUMBER_GETNEWARGS:
        return 0
    if operation >= _NUMBER_TRUNC and operation <= _NUMBER_CEIL:
        return 0
    return 1


@c_abi_export("py_number_member_is_class")
def py_number_member_is_class(operation: int) -> int:
    """Whether member ``operation`` is a classmethod (from_bytes, fromhex, from_number)."""
    if operation == _NUMBER_FROM_NUMBER:
        return 1
    return 1 if operation == _NUMBER_FROM_BYTES or operation == _NUMBER_FROMHEX else 0


@c_abi_export("py_number_member_owned")
def py_number_member_owned(operation: int, tag: int) -> int:
    """Whether the type of ``tag`` (PY_TYPE_INT, PY_TYPE_FLOAT or
    PY_TYPE_COMPLEX) defines member ``operation``: float has no numerator,
    denominator, bit_length, bit_count, to_bytes or from_bytes, and int no
    hex or fromhex; complex has the arithmetic without // and %."""
    if operation == _NUMBER_COMPLEX:
        return 1 if tag == PY_TYPE_COMPLEX else 0
    if operation == _NUMBER_FROM_NUMBER:
        return 1 if tag == PY_TYPE_FLOAT or tag == PY_TYPE_COMPLEX else 0
    if operation == _NUMBER_SIZEOF:
        return 1 if tag == PY_TYPE_INT else 0
    if tag == PY_TYPE_COMPLEX:
        return _complex_owned(operation)
    if operation == _NUMBER_FROM_BYTES:
        return 0 if tag == PY_TYPE_FLOAT else 1
    if operation == _NUMBER_FROMHEX:
        return 1 if tag == PY_TYPE_FLOAT else 0
    if tag == PY_TYPE_FLOAT:
        if operation == _NUMBER_MEMBER_NUMERATOR or operation == _NUMBER_MEMBER_DENOMINATOR:
            return 0
        if operation >= _NUMBER_MEMBER_BIT_LENGTH and operation <= _NUMBER_MEMBER_TO_BYTES:
            return 0
        if operation >= _NUMBER_BITWISE_FIRST and operation < _NUMBER_COMPARE_FIRST:
            return 0
        if operation == _NUMBER_INVERT or operation == _NUMBER_INDEX:
            return 0
        return 1
    return 0 if operation == _NUMBER_MEMBER_HEX else 1


def _complex_owned(operation: int) -> int:
    if operation < _NUMBER_SPECIAL_FIRST:
        if operation == _NUMBER_MEMBER_REAL or operation == _NUMBER_MEMBER_IMAG or operation == _NUMBER_MEMBER_CONJUGATE:
            return 1
        return 0
    if operation < _NUMBER_BITWISE_FIRST:
        code: int = operation - _NUMBER_SPECIAL_FIRST
        if operation >= _NUMBER_REFLECTED_FIRST:
            code = operation - _NUMBER_REFLECTED_FIRST
        return 1 if code <= 3 or code == _ARITH_POW else 0
    if operation >= _NUMBER_COMPARE_FIRST and operation <= _NUMBER_BOOL:
        return 1
    if operation >= _NUMBER_HASH and operation <= _NUMBER_GETNEWARGS:
        return 1
    return 1 if operation == _NUMBER_FORMAT else 0


def _formal_count(operation: int) -> int:
    if py_number_member_is_data(operation) != 0:
        return 1
    if operation == _NUMBER_MEMBER_TO_BYTES or operation == _NUMBER_FROM_BYTES:
        return 4
    if operation == _NUMBER_FROMHEX or operation == _NUMBER_FROM_NUMBER:
        return 2
    if operation == _NUMBER_POW or operation == _NUMBER_RPOW:
        return 3
    if operation >= _NUMBER_SPECIAL_FIRST and operation < _NUMBER_NEG:
        return 2
    if operation == _NUMBER_ROUND or operation == _NUMBER_FORMAT:
        return 2
    return 1


@c_abi_export("py_number_member_signature")
def py_number_member_signature(operation: int):
    """CPython's signature of number member ``operation`` for the native binder, NEW."""
    signature = py_member_signature_new(_formal_count(operation))
    if ptr_is_null(signature) != 0:
        return null()
    receiver = cstr("cls") if py_number_member_is_class(operation) != 0 else cstr("self")
    status: int = py_member_formal(signature, 0, receiver, _SIG_POSITIONAL_ONLY, null())
    none = global_load_ptr("py_None")
    if operation >= _NUMBER_SPECIAL_FIRST and operation < _NUMBER_NEG:
        # (self, value, /), and (self, value, mod=None, /) for pow.
        status = status | py_member_formal(signature, 1, cstr("value"), _SIG_POSITIONAL_ONLY, null())
        if operation == _NUMBER_POW or operation == _NUMBER_RPOW:
            status = status | py_member_formal(signature, 2, cstr("mod"), _SIG_POSITIONAL_ONLY, none)
    elif operation == _NUMBER_ROUND:
        status = status | py_member_formal(signature, 1, cstr("ndigits"), _SIG_POSITIONAL_ONLY, none)
    elif operation == _NUMBER_FORMAT:
        status = status | py_member_formal(signature, 1, cstr("format_spec"), _SIG_POSITIONAL_ONLY, null())
    elif operation == _NUMBER_FROMHEX:
        status = status | py_member_formal(signature, 1, cstr("string"), _SIG_POSITIONAL_ONLY, null())
    elif operation == _NUMBER_FROM_NUMBER:
        status = status | py_member_formal(signature, 1, cstr("number"), _SIG_POSITIONAL_ONLY, null())
    elif operation == _NUMBER_FROM_BYTES:
        # int.from_bytes(bytes, byteorder='big', *, signed=False)
        status = status | py_member_formal(signature, 1, cstr("bytes"), _SIG_POSITIONAL, null())
        big = py_str_new(cstr("big"), 3)
        if ptr_is_null(big) != 0:
            py_decref(signature)
            return null()
        status = status | py_member_formal(signature, 2, cstr("byteorder"), _SIG_POSITIONAL, big)
        py_decref(big)
        status = status | py_member_formal(signature, 3, cstr("signed"), _SIG_KEYWORD_ONLY,
                                         global_load_ptr("py_False"))
    if operation == _NUMBER_MEMBER_TO_BYTES:
        # int.to_bytes(length=1, byteorder='big', *, signed=False)
        status = status | _int_formal(signature, 1, cstr("length"), _SIG_POSITIONAL, 1)
        order = py_str_new(cstr("big"), 3)
        if ptr_is_null(order) != 0:
            py_decref(signature)
            return null()
        status = status | py_member_formal(signature, 2, cstr("byteorder"), _SIG_POSITIONAL, order)
        py_decref(order)
        status = status | py_member_formal(signature, 3, cstr("signed"), _SIG_KEYWORD_ONLY,
                                         global_load_ptr("py_False"))
    if status != 0:
        py_decref(signature)
        return null()
    return signature


def _int_formal(signature, index: int, name, kind: int, value: int) -> int:
    default = py_int_from_i64(value)
    if ptr_is_null(default) != 0:
        return -1
    status: int = py_member_formal(signature, index, name, kind, default)
    py_decref(default)
    return status


def _append(buffer, at: int, text) -> int:
    index: int = 0
    while load_i8(text, index) != 0:
        store_i8(buffer, at + index, load_i8(text, index))
        index = index + 1
    return at + index


def _append_decimal(buffer, at: int, value: int) -> int:
    """``value`` in decimal with its sign; returns the new end."""
    if value < 0:
        store_i8(buffer, at, 45)  # '-'
        at = at + 1
        value = 0 - value
    digits = stack_alloc(24)
    store_i8(digits, 0, 48 + value % 10)
    count: int = 1
    value = value // 10
    while value != 0:
        store_i8(digits, count, 48 + value % 10)
        count = count + 1
        value = value // 10
    while count > 0:
        count = count - 1
        store_i8(buffer, at, load_i8(digits, count))
        at = at + 1
    return at


def _exact_int(receiver):
    """``int(receiver)`` for an int, tagged int or bool receiver, NEW."""
    if is_tagged_int(receiver) == 0 and load_i32(receiver, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_BOOL:
        return py_int_from_i64(1 if ptr_eq(receiver, global_load_ptr("py_True")) != 0 else 0)
    py_incref(receiver)
    return receiver


def _argument(args, index: int):
    """Bound argument ``index``, NEW. ``args`` points at the words of a
    member's arguments, receiver first: the items of the argument tuple, or
    the slots of a vector call. The caller keeps them until the call returns."""
    value = load_ptr(args, index * C_POINTER_SIZE)
    if ptr_is_null(value) == 0:
        py_incref(value)
    return value


def _number_result(value, owner: int, args, copy: int):
    """NEW public number, distinct from a subclass's private payload.

    The bound receiver in args is the object whose method was called. Only
    an exact receiver can be its own result. __getnewargs__ always copies.
    """
    if copy == 0 and ptr_eq(value, load_ptr(args, 0)) != 0:
        if owner == PY_TYPE_INT:
            return _exact_int(value)
        py_incref(value)
        return value
    if owner == PY_TYPE_COMPLEX:
        return py_complex_new(load_f64(value, PYCOMPLEXOBJECT_REAL_OFFSET), load_f64(value, PYCOMPLEXOBJECT_IMAG_OFFSET))
    if owner == PY_TYPE_FLOAT:
        return py_float_from_f64(py_float_to_f64(value))
    overflow = stack_alloc(4)
    integer: int = py_int_to_i64(value, overflow)
    if load_i32(overflow, 0) != 0:
        return py_bigint_to_pyobject(py_bigint_from_any(value))
    # CPython 3.15 shares these small integers. Other values need a fresh
    # identity even if the value fits in a tagged machine word.
    if integer >= -5 and integer <= 1024:
        return py_int_from_i64(integer)
    return py_int_new_heap(integer)


def _new_bool(bit: int):
    """True or False for ``bit``, NEW (py_bool_from_bit lends the singleton)."""
    result = py_bool_from_bit(1 if bit != 0 else 0)
    py_incref(result)
    return result


def _pair(first, second):
    """The tuple (first, second), consuming both references, NEW."""
    if ptr_is_null(first) != 0 or ptr_is_null(second) != 0:
        if ptr_is_null(first) == 0:
            py_decref(first)
        if ptr_is_null(second) == 0:
            py_decref(second)
        return null()
    result = py_tuple_new(2)
    if ptr_is_null(result) == 0:
        py_tuple_set_item(result, 0, first)
        py_tuple_set_item(result, 1, second)
    py_decref(second)
    py_decref(first)
    return result


def _int_member(operation: int, receiver, args):
    if operation == _NUMBER_MEMBER_IMAG:
        return py_int_from_i64(0)
    if operation == _NUMBER_MEMBER_DENOMINATOR:
        return py_int_from_i64(1)
    if operation == _NUMBER_MEMBER_TO_BYTES:
        value = _exact_int(receiver)
        if ptr_is_null(value) != 0:
            return null()
        length = _argument(args, 1)
        order = _argument(args, 2)
        signed_value = _argument(args, 3)
        result = py_int_to_bytes_args(value, length, order, signed_value)
        py_decref(signed_value)
        py_decref(order)
        py_decref(length)
        py_decref(value)
        return result
    if operation == _NUMBER_MEMBER_IS_INTEGER:
        return _new_bool(1)
    if operation == _NUMBER_MEMBER_BIT_LENGTH or operation == _NUMBER_MEMBER_BIT_COUNT:
        value = _exact_int(receiver)
        if ptr_is_null(value) != 0:
            return null()
        count: int = 0
        if operation == _NUMBER_MEMBER_BIT_LENGTH:
            count = py_int_bit_length(value)
        else:
            count = py_int_bit_count(value)
        py_decref(value)
        return py_int_from_i64(count)
    value = _number_result(receiver, PY_TYPE_INT, args, 0)
    if operation == _NUMBER_MEMBER_AS_INTEGER_RATIO:
        return _pair(value, py_int_from_i64(1))
    # real, numerator and conjugate: the value as an exact int.
    return value


def _float_hex(bits: int):
    """float.hex() of the IEEE-754 binary64 BITS, NEW.

    CPython's float_hex: "[-]0x" + the leading digit (1 normal, 0 subnormal)
    + "." + the 52-bit fraction in 13 hex digits + "p" + the signed binary
    exponent (-1022 for subnormals); zeros are "0x0.0p+0", infinities and
    NaN their repr ("inf", "-inf", "nan").
    """
    exponent_bits: int = (bits >> 52) & 0x7ff
    fraction: int = bits & 0xfffffffffffff
    if exponent_bits == 0x7ff:
        if fraction != 0:
            return py_str_new(cstr("nan"), 3)
        if bits < 0:
            return py_str_new(cstr("-inf"), 4)
        return py_str_new(cstr("inf"), 3)
    text = stack_alloc(40)
    at: int = 0
    if bits < 0:
        store_i8(text, at, 45)  # '-'
        at = at + 1
    if exponent_bits == 0 and fraction == 0:
        at = _append(text, at, cstr("0x0.0p+0"))
        return py_str_new(text, at)
    lead: int = 1
    exponent: int = exponent_bits - 1023
    if exponent_bits == 0:
        lead = 0
        exponent = -1022
    at = _append(text, at, cstr("0x"))
    store_i8(text, at, 48 + lead)
    store_i8(text, at + 1, 46)  # '.'
    at = at + 2
    digits = cstr("0123456789abcdef")
    shift: int = 48
    while shift >= 0:
        store_i8(text, at, load_i8(digits, (fraction >> shift) & 15))
        at = at + 1
        shift = shift - 4
    store_i8(text, at, 112)  # 'p'
    at = at + 1
    if exponent >= 0:
        store_i8(text, at, 43)  # '+'
        at = at + 1
    at = _append_decimal(text, at, exponent)
    return py_str_new(text, at)


def _float_member(operation: int, receiver, args):
    if operation == _NUMBER_MEMBER_IMAG:
        return py_float_from_f64(0.0)
    if operation == _NUMBER_MEMBER_IS_INTEGER:
        return _new_bool(py_float_is_integer(receiver))
    if operation == _NUMBER_MEMBER_AS_INTEGER_RATIO:
        return py_float_as_integer_ratio(receiver)
    if operation == _NUMBER_MEMBER_HEX:
        return _float_hex(load_i64(receiver, PYFLOATOBJECT_VALUE_OFFSET))
    # real and conjugate
    return _number_result(receiver, PY_TYPE_FLOAT, args, 0)


def _complex_member(operation: int, receiver):
    if operation == _NUMBER_MEMBER_REAL:
        return py_complex_real(receiver)
    if operation == _NUMBER_MEMBER_IMAG:
        return py_complex_imag(receiver)
    return py_complex_conjugate(receiver)


def _operand(value, owner: int):
    """The exact value (NEW) of an operand the type ``owner`` accepts, or
    NULL: int's slots take ints (bool and int subclasses included), float's
    also floats and complex's complex numbers too. NULL makes the method
    answer NotImplemented."""
    exact = pcc_capi_builtin_value(value)
    if ptr_is_null(exact) != 0 or is_tagged_int(exact) != 0:
        return exact
    tag: int = load_i32(exact, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL:
        return exact
    if tag == PY_TYPE_FLOAT and owner != PY_TYPE_INT:
        return exact
    if tag == PY_TYPE_COMPLEX and owner == PY_TYPE_COMPLEX:
        return exact
    py_decref(exact)
    return null()


def _not_implemented():
    result = global_load_ptr("py_NotImplemented")
    py_incref(result)
    return result


def _arithmetic(code: int, left, right):
    """The generic binary operation ``code`` on two exact values, NEW."""
    if code == 0:
        return py_obj_add(left, right)
    if code == 1:
        return py_obj_sub(left, right)
    if code == 2:
        return py_obj_mul(left, right)
    if code == 3:
        return py_obj_truediv(left, right)
    if code == 4:
        return py_obj_floordiv(left, right)
    if code == 5:
        return py_obj_mod(left, right)
    if code == _ARITH_DIVMOD:
        return py_obj_divmod(left, right)
    if code == _ARITH_POW:
        return py_obj_pow(left, right)
    if code == 8:
        return py_obj_and(left, right)
    if code == 9:
        return py_obj_or(left, right)
    if code == 10:
        return py_obj_xor(left, right)
    if code == 11:
        return py_obj_lshift(left, right)
    return py_obj_rshift(left, right)


def _binary(operation: int, owner: int, value, args):
    """A forward or reflected arithmetic or bitwise operator."""
    other_arg = _argument(args, 1)
    if ptr_is_null(other_arg) != 0:
        return null()
    other = _operand(other_arg, owner)
    if ptr_is_null(other) != 0:
        py_decref(other_arg)
        return _not_implemented()
    code: int = 0
    reflected: int = 0
    if operation >= _NUMBER_BITWISE_REFLECTED_FIRST:
        code = 8 + operation - _NUMBER_BITWISE_REFLECTED_FIRST
        reflected = 1
    elif operation >= _NUMBER_BITWISE_FIRST:
        code = 8 + operation - _NUMBER_BITWISE_FIRST
    elif operation >= _NUMBER_REFLECTED_FIRST:
        code = operation - _NUMBER_REFLECTED_FIRST
        reflected = 1
    else:
        code = operation - _NUMBER_SPECIAL_FIRST
    left = value
    right = other
    if reflected != 0:
        left = other
        right = value
    result = null()
    modulus = null()
    if code == _ARITH_POW:
        modulus = _argument(args, 2)
    if ptr_is_null(modulus) == 0 and ptr_eq(modulus, global_load_ptr("py_None")) == 0:
        exact_modulus = _operand(modulus, owner)
        if ptr_is_null(exact_modulus) != 0:
            result = _not_implemented()
        else:
            result = py_obj_ternary_pow(left, right, exact_modulus)
            py_decref(exact_modulus)
    else:
        result = _arithmetic(code, left, right)
    if ptr_is_null(modulus) == 0:
        py_decref(modulus)
    py_decref(other)
    py_decref(other_arg)
    return result


def _compare(operation: int, owner: int, value, args):
    """A rich comparison: a bool, or NotImplemented for another type."""
    other_arg = _argument(args, 1)
    if ptr_is_null(other_arg) != 0:
        return null()
    other = _operand(other_arg, owner)
    if ptr_is_null(other) != 0:
        py_decref(other_arg)
        return _not_implemented()
    which: int = operation - _NUMBER_COMPARE_FIRST
    if owner == PY_TYPE_COMPLEX and which > 1:
        # Complex numbers have no order.
        py_decref(other)
        py_decref(other_arg)
        return _not_implemented()
    bit: int = 0
    if which == 0 or which == 1:
        bit = py_obj_eq(value, other)
        if which == 1:
            bit = 1 if bit == 0 else 0
    elif which == 2:
        bit = py_obj_lt(value, other)
    elif which == 3:
        bit = py_obj_le(value, other)
    elif which == 4:
        bit = py_obj_gt(value, other)
    else:
        bit = py_obj_ge(value, other)
    py_decref(other)
    py_decref(other_arg)
    if py_err_occurred() != 0:
        return null()
    return _new_bool(bit)


def _single(value):
    """The tuple (value,), NEW; consumes ``value``."""
    if ptr_is_null(value) != 0:
        return null()
    result = py_tuple_new(1)
    if ptr_is_null(result) == 0:
        py_tuple_set_item(result, 0, value)
    py_decref(value)
    return result


def _to_float(value, owner: int, args):
    """float(value) of an int or float receiver, NEW."""
    if owner == PY_TYPE_FLOAT:
        return _number_result(value, owner, args, 0)
    number: float = py_float_to_f64(value)
    if py_err_occurred() != 0:
        return null()
    return py_float_from_f64(number)


def _unary(operation: int, owner: int, value, args):
    """A unary or conversion special method, or __round__/__format__."""
    if operation == _NUMBER_NEG:
        return py_obj_neg(value)
    if operation == _NUMBER_POS or operation == _NUMBER_COMPLEX:
        return _number_result(value, owner, args, 0)
    if operation == _NUMBER_ABS:
        return py_obj_abs(value)
    if operation == _NUMBER_BOOL:
        bit: int = py_obj_truthy(value)
        if py_err_occurred() != 0:
            return null()
        return _new_bool(bit)
    if operation == _NUMBER_FLOAT:
        return _to_float(value, owner, args)
    if operation == _NUMBER_HASH:
        hashed: int = py_obj_hash(value)
        if py_err_occurred() != 0:
            return null()
        return py_int_from_i64(hashed)
    if operation == _NUMBER_REPR:
        if owner == PY_TYPE_INT:
            # int.__repr__(True) is '1': int's repr of the exact value.
            exact = _exact_int(value)
            if ptr_is_null(exact) != 0:
                return null()
            text = py_obj_repr(exact)
            py_decref(exact)
            return text
        return py_obj_repr(value)
    if operation == _NUMBER_INVERT:
        return py_obj_invert(value)
    if operation == _NUMBER_SIZEOF:
        return py_int_from_i64(py_obj_sizeof(value))
    if operation == _NUMBER_ROUND or operation == _NUMBER_FORMAT:
        argument = _argument(args, 1)
        if ptr_is_null(argument) != 0:
            return null()
        result = null()
        if operation == _NUMBER_ROUND:
            result = py_builtin_round(value, argument)
        else:
            spec = py_str_payload(argument)
            if ptr_is_null(spec) == 0 and py_str_byte_len(spec) == 0:
                # An empty spec is str(self), so a subclass's __str__ answers.
                receiver = _argument(args, 0)
                if ptr_is_null(receiver) == 0:
                    result = py_obj_str(receiver)
                    py_decref(receiver)
            else:
                receiver = _argument(args, 0)
                if ptr_is_null(receiver) == 0:
                    result = py_obj_format_for(value, argument, receiver)
                    py_decref(receiver)
        py_decref(argument)
        return result
    if operation == _NUMBER_GETNEWARGS:
        if owner == PY_TYPE_COMPLEX:
            return _pair(py_complex_real(value), py_complex_imag(value))
        return _single(_number_result(value, owner, args, 1))
    if owner == PY_TYPE_INT:
        # __int__, __trunc__, __floor__, __ceil__ and __index__
        return _number_result(value, owner, args, 0)
    number: float = py_float_to_f64(value)
    if operation == _NUMBER_FLOOR:
        number = floor_c(number)
    elif operation == _NUMBER_CEIL:
        number = ceil_c(number)
    # __int__ and __trunc__ truncate toward zero.
    return py_int_from_f64_exact(number)


@c_abi_export("py_number_member_call")
def py_number_member_call(operation: int, owner: int, receiver, args):
    """Member ``operation`` of the type ``owner`` (PY_TYPE_INT, PY_TYPE_FLOAT
    or PY_TYPE_COMPLEX) on the exact value of a receiver of that type; ``args``
    points at the words of its bound arguments, receiver first. NEW, or NULL with the
    exception set."""
    if operation >= _NUMBER_COMPARE_FIRST and operation < _NUMBER_NEG:
        return _compare(operation, owner, receiver, args)
    if operation >= _NUMBER_SPECIAL_FIRST and operation < _NUMBER_COMPARE_FIRST:
        return _binary(operation, owner, receiver, args)
    if operation >= _NUMBER_NEG:
        return _unary(operation, owner, receiver, args)
    if owner == PY_TYPE_COMPLEX:
        return _complex_member(operation, receiver)
    if owner == PY_TYPE_FLOAT:
        return _float_member(operation, receiver, args)
    return _int_member(operation, receiver, args)


def _from_number(owner: int, number):
    """The float or complex that ``number`` stands for, NEW. Text is none."""
    if is_tagged_int(number) == 0 and load_i32(number, PYOBJECTHEADER_TYPE_TAG_OFFSET) == owner:
        py_incref(number)
        return number
    if owner == PY_TYPE_COMPLEX and ptr_is_null(py_str_payload(number)) != 0:
        return py_complex_from_object(number)
    return py_real_number(number)


@c_abi_export("py_number_class_member_call")
def py_number_class_member_call(operation: int, owner: int, cls, args):
    """int.from_bytes, float.fromhex or the from_number of float and complex
    (``owner`` is the type's tag) for the class ``cls`` the classmethod
    bound; ``args`` points at the words of its bound arguments, cls first. The exact type
    gets the value; a subclass gets cls(value), as CPython builds it. NEW,
    or NULL with the exception set."""
    exact = global_load_ptr("pcc_type_cls_int")
    value = null()
    if operation == _NUMBER_FROM_BYTES:
        data = _argument(args, 1)
        order = _argument(args, 2)
        signed_value = _argument(args, 3)
        if ptr_is_null(data) == 0 and ptr_is_null(order) == 0 and ptr_is_null(signed_value) == 0:
            truth: int = py_obj_truthy(signed_value)
            if py_err_occurred() == 0:
                value = py_int_from_bytes_signed(data, order, truth)
        if ptr_is_null(signed_value) == 0:
            py_decref(signed_value)
        if ptr_is_null(order) == 0:
            py_decref(order)
        if ptr_is_null(data) == 0:
            py_decref(data)
    elif operation == _NUMBER_FROM_NUMBER:
        exact = global_load_ptr("pcc_type_cls_float")
        if owner == PY_TYPE_COMPLEX:
            exact = global_load_ptr("pcc_type_cls_complex")
        number = _argument(args, 1)
        if ptr_is_null(number) == 0:
            value = _from_number(owner, number)
            py_decref(number)
    else:
        exact = global_load_ptr("pcc_type_cls_float")
        text = _argument(args, 1)
        if ptr_is_null(text) == 0:
            value = py_float_fromhex(text)
            py_decref(text)
    if ptr_is_null(value) != 0:
        return null()
    if ptr_eq(cls, exact) != 0:
        return value
    call_args = py_tuple_new(1)
    if ptr_is_null(call_args) != 0:
        py_decref(value)
        return null()
    py_tuple_set_item(call_args, 0, value)
    py_decref(value)
    result = py_obj_call(cls, call_args, null())
    py_decref(call_args)
    return result
