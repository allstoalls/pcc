"""Bit-fields ([class.bit]).

`Symbol.bit_width` is the width of a member that is one, and `Expression.bit_field`
that of an lvalue which names one. The C structure has the same bit-field, except
that a bool is one bit of an unsigned byte, because the C frontend gives _Bool a
representation of its own. Unnamed bit-fields are no members. The class
definition keeps them, with the number of members before each.

A bit-field has no address, so a reference to a const type binds to a temporary
object with its value.

The layout follows the Itanium C++ ABI on every target, as the C frontend's does.
"""
import copy
from dataclasses import dataclass

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.constants import KNOWN, converted_fact, not_constant
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import is_enum_type, unqualified


class Unnamed:
    """An unnamed bit-field, which follows the first `before` members."""

    kind, bit_width = "unnamed", 0

    def __init__(self, dtype, width, before, coord):
        self.dtype, self.width, self.before, self.coord = dtype, width, before, coord


@dataclass
class Storage:
    """One bit-field in the layout of a class."""

    unit: int  # The size of the declared type, in bytes.
    width: int
    alignment: int
    crosses: bool = False  # Whether it can cross a unit, as under `#pragma pack`.


def in_order(definition):
    """The members of a class and its unnamed bit-fields."""
    result, unnamed = [], list(definition.unnamed_bit_fields)
    for index, member in enumerate([*definition.members, None]):
        while unnamed and unnamed[0].before == index:
            result.append(unnamed.pop(0))
        if member is not None:
            result.append(member)
    return result


def declare_unnamed(parser, definition, dtype):
    colon = parser._expect(":")
    count = width(parser, dtype, colon, False)
    if definition.dtype.is_union:
        raise CppDiagnostic("cpp.unsupported.classes", "an unnamed bit-field in a union is not implemented", colon.coord)
    definition.unnamed_bit_fields.append(Unnamed(dtype, count, len(definition.members), colon.coord))


def underlying(dtype):
    dtype = unqualified(dtype)
    return unqualified(dtype.underlying) if is_enum_type(dtype) else dtype


def unit(dtype, types, coord):
    """The storage of the declared type, whose size is the unit that the bit-field cannot cross."""
    from pcc.frontends.cpp.size_queries import object_layout
    return object_layout(underlying(dtype), types, coord)


def storage(member, types, pack_limit=0):
    """The place that a member with a width or an unnamed bit-field needs.

    AAPCS64 counts the type of an unnamed bit-field for the alignment of the class. The other targets do not.
    """
    from pcc.backend.self_backend_target_match import is_aarch64_linux_triple
    layout = unit(member.dtype, types, member.coord)
    count = member.width if member.kind == "unnamed" else member.bit_width
    alignment = layout.alignment
    if member.kind == "unnamed" and not is_aarch64_linux_triple(types.target_triple):
        alignment = 1
    if pack_limit and count:
        return Storage(layout.size, count, min(alignment, pack_limit), True)
    return Storage(layout.size, count, alignment)


def width(parser, dtype, colon, named):
    """The width after the `:` of a declaration, checked against the declared type. A `=` starts an initializer."""
    from pcc.frontends.cpp.static_asserts import constant_expression
    from pcc.frontends.cpp.lowered_unit import constant_argument
    expression = constant_argument(parser, lambda: constant_expression(parser, assignment=False), colon.coord)
    fact = parser._constant_fact(expression)
    if fact.status != KNOWN or not parser.types.integral_operand(expression.dtype):
        raise CppDiagnostic("cpp.invalid-bit-field", "the width of a bit-field must be an integral constant", colon.coord)
    kind = unqualified(dtype)
    if is_enum_type(kind) and not kind.complete:
        raise CppDiagnostic("cpp.incomplete-enum", "a bit-field requires a complete enum type", colon.coord)
    if not is_enum_type(kind) and not parser.types.integral(kind):
        raise CppDiagnostic("cpp.invalid-bit-field", "a bit-field requires an integral or enumeration type", colon.coord)
    count = fact.value
    if count < 0 or count == 0 and named:
        raise CppDiagnostic("cpp.invalid-bit-field", "only an unnamed bit-field can have the width zero", colon.coord)
    size = unit(kind, parser.types, colon.coord).size
    if (count > size * 8 or size > 8 or underlying(kind) == "bool" and (count != 1 or not named or kind != "bool")):
        raise CppDiagnostic("cpp.unsupported.classes", "a bit-field of this type and width is not implemented",
                            colon.coord)
    return count


def c_field(project_type, name, dtype, count, coord):
    """The C declaration of one bit-field."""
    dtype = underlying(dtype)
    declared = project_type(name, "unsigned char" if dtype == "bool" else dtype, coord)
    return c_ast.Decl(name, [], [], [], declared, None, c_ast.Constant("int", str(count), coord), coord)


def laid_out(fields):
    """The natural record of `fields`, with bit-fields: the first bit and the end of each, and the end of all."""
    position, starts, ends = 0, [], []
    for field in fields:
        start, position = placed(field, position)
        starts.append(start)
        ends.append(position)
    return starts, ends, position


def placed(field, position):
    """The first bit of a field that follows the bit `position`, and its end."""
    count = field.width if isinstance(field, Storage) else field.size * 8
    step = field.unit * 8 if isinstance(field, Storage) else field.alignment * 8
    if isinstance(field, Storage) and field.crosses:
        return position, position + count
    if not isinstance(field, Storage) or not count or position // step != (position + count - 1) // step:
        position = -(-position // step) * step
    return position, position + count


def promoted(parser, expression, coord):
    """[conv.prom]/5: an int that can represent all values of the bit-field, else an unsigned int that can."""
    count, dtype = expression.bit_field, unqualified(expression.dtype)
    if not count or is_enum_type(dtype) or dtype == "bool":
        return expression
    if count > 32:
        return expression
    target = "int" if count < 32 or not parser.types.unsigned(dtype) else "unsigned int"
    if target == dtype:
        return expression
    if parser.template_function is not None:
        raise CppDiagnostic("cpp.unsupported.classes", "the promotion of a bit-field in this template is not implemented",
                            coord)
    fact = converted_fact(parser._constant_fact(expression), target, parser.types, coord)
    from pcc.frontends.cpp.parser import Expression
    return Expression(parser._convert(expression, target, coord, force=True), target, constant_fact=fact)


def referred_value(expression, destination):
    """[dcl.init.ref]/5: a reference to a const type binds to a temporary object with the value of a bit-field."""
    if not expression.bit_field or not expression.lvalue or destination.rvalue and (
            unqualified(destination.referent) == unqualified(expression.dtype)):
        return expression
    value = copy.copy(expression)
    value.lvalue, value.dtype, value.symbol = False, unqualified(expression.dtype), None
    return value


def update(parser, lhs, make, coord):
    """A compound assignment or an increment. C evaluates the object once and converts as C++ does."""
    from pcc.frontends.cpp.parser import Expression
    if parser.template_function is not None:
        raise CppDiagnostic("cpp.unsupported.classes", "the update of a bit-field in this template is not implemented",
                            coord)
    dtype = unqualified(lhs.dtype)
    result = Expression(make(lhs.node), dtype, assignment_result=True, constant_fact=not_constant(
        dtype, "modification of a runtime object", coord))
    result.bit_field = lhs.bit_field
    return result
