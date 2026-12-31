"""Pointers to non-static data members.

N4659 [dcl.mptr], [expr.unary.op]/3-4, [conv.mem], [expr.mptr.oper]. Such a
pointer is a `ptrdiff_t`: the offset of the member in an object of its class
(Itanium C++ ABI 2.3). The null value is -1, since 0 is the offset of a first
member.

`object.*pointer` is an lvalue of the member's type with the qualifiers of the
object added. `&C::m` has a type that names the class which declares the member.

Zero-initialized storage has to hold -1. Data members and array elements of such
a type, whose storage other code fills with zeros, keep a diagnostic.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.constants import MEMBER_POINTER, not_constant
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import (
    MemberPointerType, PointerType, ReferenceType, array_type, function_type, member_pointer_type, qualify_const, qualify_volatile,
    unqualified, volatile_qualified,
)


def data_pointer(dtype):
    """Whether this is the type of a pointer to a data member."""
    return member_pointer_type(dtype) and not function_type(unqualified(dtype).function)


def require_storage(dtype, coord):
    """No aggregate storage of this type is filled with the null value."""
    while array_type(dtype):
        dtype = dtype.element
    if data_pointer(dtype):
        raise CppDiagnostic("cpp.unsupported.member-pointers",
                            "a pointer to a data member as a member or an array element is not implemented", coord)


def member_type(dtype, coord):
    """The checked type T of `T C::*` ([dcl.mptr]/3)."""
    if isinstance(dtype, ReferenceType) or unqualified(dtype) == "void":
        raise CppDiagnostic("cpp.invalid-member-pointer", "no data member has this type", coord)
    return dtype


def c_type(name, qualifiers, coord):
    return c_ast.TypeDecl(name, qualifiers, c_ast.IdentifierType(["long"], coord), coord)


def _number(value, coord):
    node = c_ast.Constant("int", str(abs(value)), coord)
    return node if value >= 0 else c_ast.UnaryOp("-", node, coord)


def null(coord):
    """The C value of a null pointer, which also zero-initialization stores."""
    return _number(-1, coord)


def constant(parser, member, dtype, coord):
    """The value `&C::m` of the data member, or null when it is None."""
    from pcc.frontends.cpp.member_offsets import offset_in_class
    offset = -1 if member is None else offset_in_class(
        unqualified(dtype).owner, member, parser.types, coord)
    result = _value(parser, _number(offset, coord), dtype, coord)
    result.member_pointer_constant, result.member_function = result.node, member
    return result


def constant_member(node, dtype, coord):
    """The value of a constant with this C value (constant_fields)."""
    result = _value(None, node, dtype, coord)
    result.member_pointer_constant = node
    return result


def _value(parser, node, dtype, coord):
    from pcc.frontends.cpp.parser import Expression
    typename = c_ast.Typename(None, [], c_type(None, [], coord), coord)
    return Expression(c_ast.Cast(typename, node, coord), unqualified(dtype),
                      constant_fact=not_constant(unqualified(dtype), MEMBER_POINTER, coord))


def address(parser, member, declaring, coord):
    """`&C::m` of an accessible non-static data member that `declaring` declares."""
    if isinstance(member.dtype, ReferenceType):
        raise CppDiagnostic("cpp.invalid-member-pointer", "no pointer to a member of reference type exists", coord)
    if member.bit_width:
        raise CppDiagnostic("cpp.invalid-member-pointer", "a bit-field has no address", coord)
    return constant(parser, member, MemberPointerType(unqualified(declaring), member.dtype), coord)


def _qualified(source, target):
    """Whether the member type `source` converts to `target` ([conv.qual]/3)."""
    return source == target or qualify_const(source) == target


def convertible(source, target):
    """Whether the first type of member pointer converts to the second ([conv.mem]/2, [conv.qual])."""
    from pcc.frontends.cpp.inheritance import derived_to_base
    if function_type(source.function):
        from pcc.frontends.cpp.function_pointers import same_function
        return (function_type(target.function) and same_function(source.function, target.function)
                and source.const == target.const
                and (source.owner == target.owner or derived_to_base(target.owner, source.owner)))
    return (data_pointer(source) and data_pointer(target) and _qualified(source.function, target.function)
            and (source.owner == target.owner or derived_to_base(target.owner, source.owner)))


def _null(expression):
    return expression.null_pointer or unqualified(expression.dtype) == "nullptr"


def base_distance(parser, derived, base, coord):
    """The offset that a member pointer of `base` gains when it becomes one of `derived` ([conv.mem]/2)."""
    from pcc.frontends.cpp.base_graph import route
    from pcc.frontends.cpp.inheritance import require_accessible_base
    from pcc.frontends.cpp.virtual_tables import static_offset
    path = route(derived, base, coord)
    if any([step.virtual for step in path]):
        raise CppDiagnostic("cpp.invalid-conversion", "a member pointer of a virtual base class does not convert", coord)
    require_accessible_base(parser.scope, derived, base, coord)
    return static_offset(derived, path)


def convert(parser, expression, dtype, coord):
    """The implicit conversion to a pointer to a data member, as a C value."""
    dtype, source = unqualified(dtype), unqualified(expression.dtype)
    if _null(expression):
        return constant(parser, None, dtype, coord).node
    if not convertible(source, dtype):
        raise CppDiagnostic("cpp.invalid-conversion", "this value does not convert to the member pointer type", coord)
    distance = 0 if source.owner == dtype.owner else base_distance(parser, dtype.owner, source.owner, coord)
    return moved(parser, expression, dtype, distance, coord).node


def moved(parser, expression, dtype, distance, coord):
    """The pointer `expression` with `distance` added to its offset, as one of type `dtype`."""
    from pcc.frontends.cpp.member_pointers import unsupported
    from pcc.frontends.cpp.parser import Expression
    parser._require_value(expression)
    source, node = unqualified(expression.dtype), expression.node
    if distance and getattr(expression, "member_pointer_constant", None) is not None:
        member = getattr(expression, "member_function", None)
        if member is None:
            unsupported(coord, "converting this constant member pointer is not implemented")
        from pcc.frontends.cpp.member_offsets import offset_in_class
        result = _value(parser, _number(offset_in_class(source.owner, member, parser.types, coord) + distance, coord),
                        dtype, coord)
        result.member_pointer_constant = result.node
        return result
    if distance:
        name = parser._fresh_projection_name("__pcc_cpp_member_")
        node = c_ast.StmtExpr(c_ast.Compound([
            parser._decl(name, source, coord, node),
            c_ast.TernaryOp(c_ast.BinaryOp("==", c_ast.ID(name, coord), _number(-1, coord), coord),
                            c_ast.ID(name, coord),
                            c_ast.BinaryOp("+", c_ast.ID(name, coord), _number(distance, coord), coord), coord),
        ], coord), coord)
    result = Expression(node, dtype, constant_fact=not_constant(dtype, MEMBER_POINTER, coord))
    if not distance:
        result.member_pointer_constant = getattr(expression, "member_pointer_constant", None)
        result.member_function = getattr(expression, "member_function", None)
    return result


def tested(parser, expression, coord):
    """[conv.bool]: whether the pointer is not null."""
    return _truth(c_ast.BinaryOp("!=", expression.node, _number(-1, coord), coord), coord)


def _truth(node, coord):
    from pcc.frontends.cpp.parser import Expression
    return Expression(node, "bool", constant_fact=not_constant("bool", MEMBER_POINTER, coord))


def binary(parser, operator, left, right, coord):
    """[expr.eq]/4: `==` and `!=` after the conversion to the composite pointer type."""
    types = [unqualified(side.dtype) for side in (left, right) if not _null(side)]
    target = None
    if all([member_pointer_type(dtype) for dtype in types]):
        target = next((dtype for dtype in types if all([
            other == dtype or convertible(other, dtype) for other in types])), None)
    if operator not in ("==", "!=") or target is None:
        raise CppDiagnostic("cpp.invalid-operands", "this operator does not accept these member pointers", coord)
    left, right = (convert(parser, side, target, coord) for side in (left, right))
    return _truth(c_ast.BinaryOp(operator, left, right, coord), coord)


def constant_fields(parser, expression, dtype, coord):
    """The initializer of a static object that holds this value."""
    node = convert(parser, expression, dtype, coord)
    if not _null(expression) and getattr(expression, "member_pointer_constant", None) is None:
        raise CppDiagnostic("cpp.unsupported.dynamic-initialization",
                            "a static member pointer requires `&C::m` or a null constant", coord)
    return node


def select(parser, left, pointer, coord):
    """The member that `pointer` designates in the class lvalue `left`."""
    from pcc.frontends.cpp.parser import Expression
    dtype = unqualified(pointer.dtype).function
    if isinstance(left.dtype, type(qualify_const("int"))):
        dtype = qualify_const(dtype)
    if volatile_qualified(left.dtype):
        dtype = qualify_volatile(dtype)
    parser._require_value(pointer)
    target = PointerType(dtype)
    base = c_ast.Cast(_pointer_to("char", coord), parser._unary_expression("&", left, coord).node, coord)

    def member(object_, offset):
        typename = c_ast.Typename(None, [], parser._scalar_type(None, target, coord), coord)
        return c_ast.Cast(typename, c_ast.BinaryOp("+", object_, offset, coord), coord)

    if getattr(pointer, "member_pointer_constant", None) is not None:
        node = member(base, pointer.node)
    else:  # [expr.mptr.oper]/4: the object is evaluated before the pointer.
        name = parser._fresh_projection_name("__pcc_cpp_member_")
        held = c_ast.Decl(name, [], [], [], c_ast.PtrDecl(
            [], c_ast.TypeDecl(name, [], c_ast.IdentifierType(["char"], coord), coord), coord), base, None, coord)
        node = c_ast.StmtExpr(c_ast.Compound([held, member(c_ast.ID(name, coord), pointer.node)], coord), coord)
    place = Expression(node, target, constant_fact=not_constant(target, MEMBER_POINTER, coord))
    return parser._unary_expression("*", place, coord)


def _pointer_to(word, coord):
    return c_ast.Typename(None, [], c_ast.PtrDecl(
        [], c_ast.TypeDecl(None, [], c_ast.IdentifierType([word], coord), coord), coord), coord)
