"""The primitives behind `external` declarations, as terms.

Names are those of the OCaml compiler where it has the same operation, so its
own library sources can use them. `%pcc_...` names are for the library of this
frontend.
"""
from pcc.ir.functional import Call, Field, Force, Global, If, Int, Let, Make, Primitive, Raise, Text

from .types import Operation


def primitive(name, *arguments):
    return Primitive(name, arguments)


def failure(name, message=None):
    """Raise an exception of the library."""
    return Raise(Make(0, (Global("exception " + name), *(() if message is None else (Text(message),)))))


OUT_OF_BOUNDS = b"index out of bounds"
UNIT_VALUE = Int(0)


def direct(name, arity):
    return Operation(arity, lambda build, arguments, types, node: primitive(name, *arguments))


def term(arity):
    """An operation whose arguments may be used several times: they arrive as variables."""
    def add(function):
        return Operation(arity, lambda build, arguments, types, node: build.named(arguments, function))
    return add


def unit(name, arity):
    """An operation for its effect. The primitive gives zero, which is `()`."""
    return direct(name, arity)


def divide(name):
    return term(2)(lambda a, b: If(primitive("equal", b, Int(0)), failure("Division_by_zero"), primitive(name, a, b)))


def checked(length, access):
    """An indexed access of the first argument at the second."""
    def emit(value, index, *rest):
        return If(primitive("below", index, primitive(length, value)), access(value, index, *rest),
                  failure("Invalid_argument", OUT_OF_BOUNDS))
    return emit


def compare(name):
    return Operation(2, lambda build, arguments, types, node: build.comparison(name, arguments, types[0]))


def new_array(count, value):
    return If(primitive("less", count, Int(0)), failure("Invalid_argument", b"Array.make"),
              primitive("new_array", count, value))


OPERATIONS = {
    "%identity": Operation(1, lambda build, arguments, types, node: arguments[0]),
    "%ignore": Operation(1, lambda build, arguments, types, node: Let("_", arguments[0], UNIT_VALUE)),
    "%addint": direct("add", 2), "%subint": direct("subtract", 2), "%mulint": direct("multiply", 2),
    "%divint": divide("quotient"), "%modint": divide("remainder"),
    "%negint": Operation(1, lambda build, arguments, types, node: primitive("subtract", Int(0), arguments[0])),
    "%succint": Operation(1, lambda build, arguments, types, node: primitive("add", arguments[0], Int(1))),
    "%predint": Operation(1, lambda build, arguments, types, node: primitive("subtract", arguments[0], Int(1))),
    "%andint": direct("bit_and", 2), "%orint": direct("bit_or", 2), "%xorint": direct("bit_xor", 2),
    "%lslint": direct("shift_left", 2), "%lsrint": direct("shift_right_logical", 2),
    "%asrint": direct("shift_right", 2),
    "%boolnot": Operation(1, lambda build, arguments, types, node: primitive("equal", arguments[0], Int(0))),
    "%sequand": Operation(2, lambda build, arguments, types, node: If(*arguments, Int(0)), ordered=False),
    "%sequor": Operation(2, lambda build, arguments, types, node: If(arguments[0], Int(1), arguments[1]),
                         ordered=False),
    "%apply": Operation(2, lambda build, arguments, types, node: Call(arguments[0], (arguments[1],))),
    "%revapply": Operation(2, lambda build, arguments, types, node: Call(arguments[1], (arguments[0],))),
    "%eq": direct("identical", 2),
    "%noteq": Operation(2, lambda build, arguments, types, node: primitive(
        "equal", primitive("identical", *arguments), Int(0))),
    "%equal": compare("equal"), "%notequal": compare("not_equal"), "%lessthan": compare("less"),
    "%lessequal": compare("less_equal"), "%greaterthan": compare("greater"),
    "%greaterequal": compare("greater_equal"), "%compare": compare("compare"),
    "%makemutable": Operation(1, lambda build, arguments, types, node: Make(0, tuple(arguments))),
    "%field0": Operation(1, lambda build, arguments, types, node: Field(arguments[0], 0)),
    "%field1": Operation(1, lambda build, arguments, types, node: Field(arguments[0], 1)),
    "%setfield0": Operation(2, lambda build, arguments, types, node: primitive(
        "assign_field", arguments[0], Int(0), arguments[1])),
    "%incr": term(1)(lambda r: primitive("assign_field", r, Int(0), primitive("add", Field(r, 0), Int(1)))),
    "%decr": term(1)(lambda r: primitive("assign_field", r, Int(0), primitive("subtract", Field(r, 0), Int(1)))),
    "%lazy_force": Operation(1, lambda build, arguments, types, node: Force(arguments[0])),
    "%raise": Operation(1, lambda build, arguments, types, node: Raise(arguments[0])),
    "%array_length": direct("length", 1),
    "%array_unsafe_get": direct("field_at", 2), "%array_unsafe_set": unit("assign_field", 3),
    "%array_safe_get": term(2)(checked("length", lambda a, i: primitive("field_at", a, i))),
    "%array_safe_set": term(3)(checked("length", lambda a, i, v: primitive("assign_field", a, i, v))),
    "caml_make_vect": term(2)(new_array), "caml_array_make": term(2)(new_array),
    "%string_length": direct("length", 1), "%bytes_length": direct("length", 1),
    "caml_string_compare": direct("text_order", 2),
    "%string_unsafe_get": direct("text_byte", 2), "%bytes_unsafe_get": direct("text_byte", 2),
    "%bytes_unsafe_set": unit("set_text_byte", 3),
    "%string_safe_get": term(2)(checked("length", lambda s, i: primitive("text_byte", s, i))),
    "%bytes_safe_get": term(2)(checked("length", lambda s, i: primitive("text_byte", s, i))),
    "%bytes_safe_set": term(3)(checked("length", lambda s, i, c: primitive("set_text_byte", s, i, c))),
    "%pcc_new_bytes": direct("new_text", 1),
    "%pcc_fill": unit("fill_text", 4),
    "%pcc_capacity": direct("buffer_capacity", 2),
    "%pcc_concat": direct("concat_text", 2),
    "%pcc_find": direct("find_text", 3),
    "%pcc_fill_fields": unit("fill_fields", 4),
    "%pcc_copy_fields": unit("copy_fields", 5),
    "%pcc_blit": Operation(5, lambda build, arguments, types, node: primitive(
        "copy_text", arguments[2], arguments[3], arguments[0], arguments[1], arguments[4])),
    "%pcc_write": unit("write", 1), "%pcc_write_error": unit("write_error", 1),
    "%pcc_exit": Operation(1, lambda build, arguments, types, node: primitive("exit", arguments[0])),
    "%pcc_is_int": direct("is_integer", 1), "%pcc_is_text": direct("is_text", 1),
    "%pcc_is_float": direct("is_float", 1), "%pcc_is_array": direct("is_array", 1),
    "%pcc_is_function": direct("is_function", 1), "%pcc_tag": direct("tag", 1),
    "%pcc_size": direct("field_count", 1), "%pcc_field": direct("field_at", 2),
    "%opaque": Operation(1, lambda build, arguments, types, node: arguments[0]),
    "%addfloat": direct("float_add", 2), "%subfloat": direct("float_subtract", 2),
    "%mulfloat": direct("float_multiply", 2), "%divfloat": direct("float_divide", 2),
    "%floatofint": direct("float_of_integer", 1), "%intoffloat": direct("integer_of_float", 1),
    **{"caml_" + name + "_float": direct("float_" + name, 1) for name in (
        "sqrt", "exp", "log", "log10", "sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh", "tanh",
        "expm1", "log1p", "floor", "ceil")},
    "caml_atan2_float": direct("float_atan2", 2),
    "caml_power_float": direct("float_pow", 2),
    "%pcc_format": Operation(2, lambda build, arguments, types, node: Call(arguments[0], (arguments[1],))),
    "%pcc_float_equal": direct("float_equal", 2), "%pcc_float_less": direct("float_less", 2),
}
