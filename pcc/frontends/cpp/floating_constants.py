"""Floating-point constant facts, N4659 [expr.const], [conv.double], [conv.fpint], [expr]/4.

A fact holds the exact value of an object in the target's format, computed with
integers and rounded to nearest, ties to even, as the target's operations do. It
has its own status, FLOATING, so a consumer of integral facts never takes one
for an integral proof. `long double` has the format of `double` or the 80 bits
of x87, and no fact on a target with another one.

[expr]/4 makes a result that is not in the range of its type undefined, and
implementations differ in whether an infinity or a NaN is then a constant. Such
results stay unmodeled.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.c_abi_layout import long_double_width
from pcc.frontends.c.codegen.c_float_constants import ConstFloatValue
from pcc.frontends.cpp.types import unqualified

FLOATING = "FLOATING"
_SUFFIXES = {"__fp16": "f", "float": "f", "double": "", "long double": "L"}


def width(dtype, types):
    """The width of a floating type whose values this module represents, or None."""
    dtype = unqualified(dtype)
    if dtype not in _SUFFIXES or not types.value_lowering_supported(dtype):
        return None
    if dtype == "long double":
        return long_double_width(types.target_triple)
    return {"__fp16": 16, "float": 32, "double": 64}[dtype]


def finite(value):
    return "inf" not in str(value) and "nan" not in str(value)


def literal(text, dtype, types):
    """The value of a floating literal, or None where it has no finite one."""
    bits = width(dtype, types)
    if bits is None:
        return None
    value = ConstFloatValue.parse(text.rstrip("fFlL"), bits)
    return value if finite(value) else None


def from_integer(value, dtype, types):
    return ConstFloatValue.convert(value, width(dtype, types))


def converted(value, dtype, types):
    """[conv.double]: the nearest value of `dtype`, or None outside its range."""
    result = ConstFloatValue.convert(value, width(dtype, types))
    return result if finite(result) else None


def binary(operator, lhs, rhs):
    """The finite result of `+`, `-`, `*` or `/`, or None."""
    result = lhs.binary(operator, rhs)
    return result if finite(result) else None


def node(value, dtype, coord):
    """The C constant that has exactly this value."""
    spelling = str(value)
    negative = spelling.startswith("-")
    constant = c_ast.Constant("float", spelling.lstrip("-") + _SUFFIXES[unqualified(dtype)], coord)
    if negative:
        constant = c_ast.UnaryOp("-", constant, coord)
    if unqualified(dtype) == "__fp16":
        # C has no suffix for it; every value is one of float too.
        half = c_ast.TypeDecl(None, [], c_ast.IdentifierType(["_Float16"], coord), coord)
        constant = c_ast.Cast(c_ast.Typename(None, [], half, coord), constant, coord)
    return constant
