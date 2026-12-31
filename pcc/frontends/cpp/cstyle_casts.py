"""C-style casts that produce or consume pointers, N4659 [expr.cast].

Such a cast means the first valid sequence of const_cast, static_cast and
reinterpret_cast. A cast between a class and its base is a static_cast, which
adjusts the pointer; the others keep the representation.
The cast neither reads storage nor proves that a later access is valid.

The address of a static object or function keeps its static_address mark: the
result is no constant expression, but [basic.start.static]/3 lets it initialize
static storage without code.

[expr.cast]/4 ignores base access, and [expr.reinterpret.cast]/8 makes the
conversions between object and function pointers conditionally supported.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.c_abi_layout import pointer_scalar_layout
from pcc.frontends.cpp.constants import POINTER, not_constant, operands_fact, pointer
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ReferenceType, contains_function, is_enum_type, pointer_type, unqualified


def pointer_type_id(parser, dtype):
    """The abstract declarator of a cast: `*`, `(*)(parameters)` or `(*)[bound]`."""
    tokens, index = parser.cursor.tokens, parser.cursor.position
    while tokens[index].value in ("*", "const"):
        index += 1
    if tokens[index].value != "(" or tokens[index + 1].value != "*":
        return parser._abstract_pointer_type(dtype)
    declaration = parser._type_declarator().parse_abstract()
    return parser._alias_declarator_type(declaration, dtype)


def _adjusted_fact(parser, expression, target, coord):
    """[conv.ptr]/3, [expr.static.cast]/11: a null pointer stays null; the address of a base is not modeled."""
    fact = parser._constant_fact(expression)
    if fact.status == POINTER and fact.value is None:
        return pointer(target, None, coord)
    return operands_fact(target, (fact,), "a pointer to a base or derived class has no constant model", coord)


def _cast_fact(expression, source, target, coord):
    """A static_cast of an object pointer to void* keeps a constant address ([expr.const]/2)."""
    if pointer_type(source) and unqualified(target.pointee) == "void" and not contains_function(source):
        return operands_fact(target, (expression.constant_fact,), "this address has no constant model", coord)
    return not_constant(target, "a pointer cast is not a C++17 core constant expression", coord)


def convert_reference(parser, dtype, expression, coord):
    """`(T &)x` ([expr.cast]/4). Access to a base class is not checked."""
    from pcc.frontends.cpp.conversion_functions import referent
    from pcc.frontends.cpp.inheritance import derived_to_base
    from pcc.frontends.cpp.reinterpret_casts import converted_object
    from pcc.frontends.cpp.types import PointerType, const_qualified
    expression = referent(parser, expression, dtype, coord, direct=True)
    from pcc.frontends.cpp.references import binds_temporary
    names_object = expression.xvalue_object is not None and (dtype.rvalue or binds_temporary(dtype.referent))
    source = expression.xvalue_object if names_object else expression
    before, after = unqualified(source.dtype), unqualified(dtype.referent)
    related = before == after or derived_to_base(before, after) or derived_to_base(after, before)
    direct = source.lvalue and not source.bit_field
    if not direct or not related and (dtype.rvalue or const_qualified(dtype.referent)):
        from pcc.frontends.cpp.static_casts import temporary_reference
        result = temporary_reference(parser, dtype, expression, coord)
        if result is not None:
            return result  # The static_cast comes before the reinterpret_cast.
        if not direct:
            raise CppDiagnostic("cpp.invalid-reference-binding", "this reference cannot refer to the expression", coord)
    address = parser._unary_expression("&", source, coord)
    return converted_object(source, convert(parser, PointerType(dtype.referent), address, coord), dtype, coord)


def convert(parser, target, expression, coord, *, reinterpret=False):
    """The cast to or from a pointer, or None when neither type is one."""
    from pcc.frontends.cpp.conditional_expressions import _typed_pointer
    from pcc.frontends.cpp.function_pointers import linkage_conversion, names_function, select
    from pcc.frontends.cpp.parser import Expression
    expression = select(parser, expression, target, coord)
    function = names_function(parser, expression, target, coord)
    expression = parser._decay_array(expression)
    address = expression.static_address
    source = unqualified(expression.dtype)
    if pointer_type(target):
        if isinstance(target.pointee, ReferenceType):
            raise CppDiagnostic("cpp.invalid-reference-type", "a pointer cannot point to a reference", coord)
        parser._require_value(expression)
        if function and linkage_conversion(source, target):
            # A static_cast to the function's own type is still its address constant.
            node = expression.node
            return Expression(node if isinstance(node, c_ast.UnaryOp) else c_ast.UnaryOp("&", node, coord), target,
                              static_address=address,
                              constant_fact=not_constant(target, "a function address", coord))
        if source == target or source == "nullptr" or expression.null_pointer:
            from pcc.frontends.cpp.function_arguments import NullAddress
            return Expression(parser._convert(expression, target, coord), target,
                              static_address=address if source == target else NullAddress,
                              constant_fact=operands_fact(target, (expression.constant_fact,),
                                                          "this address has no constant model", coord))
        if not pointer_type(source) and not parser.types.integral(source) and not is_enum_type(source):
            raise CppDiagnostic("cpp.invalid-conversion",
                                "only a pointer, integer or enumeration converts to a pointer", coord)
        from pcc.frontends.cpp.inheritance import related_pointer
        adjusted = None if reinterpret else related_pointer(parser, expression, target, coord)
        if adjusted is not None:
            return Expression(adjusted, target, static_address=address if isinstance(adjusted, c_ast.Cast) else None,
                              constant_fact=_adjusted_fact(parser, expression, target, coord))
        node = _typed_pointer(parser, expression.node, target, coord)
        if isinstance(node, c_ast.Cast):
            return Expression(node, target, static_address=address, constant_fact=_cast_fact(
                expression, source, target, coord))
    elif pointer_type(source) or source == "nullptr":
        if not parser.types.integral(target):
            if target == "void":
                return None
            raise CppDiagnostic("cpp.invalid-conversion", "a pointer converts only to a pointer or integer", coord)
        if target == "bool":
            return Expression(parser._convert(expression, target, coord, force=True), target,
                              constant_fact=not_constant(target, "a pointer conversion", coord))
        parser._require_value(expression)
        if parser.types.width(target) < pointer_scalar_layout().size * 8:
            raise CppDiagnostic("cpp.invalid-conversion", "the integer type cannot hold a pointer value", coord)
        typename = c_ast.Typename(None, [], parser._scalar_type(None, target, coord), coord)
        node = c_ast.Cast(typename, parser._nullptr_rvalue(expression).node, coord)
    else:
        return None
    return Expression(node, target, constant_fact=not_constant(
        target, "a pointer cast is not a C++17 core constant expression", coord))
