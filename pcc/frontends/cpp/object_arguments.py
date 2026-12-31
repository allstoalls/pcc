"""Objects as template arguments: `template <const T &object>`, `template <T *pointer>`.

N4659 [temp.param]/4, [temp.arg.nontype]/2. The argument is a converted constant
expression that designates one complete object with static storage duration. The
name of a reference parameter is an lvalue for that object ([temp.param]/6), the
name of a pointer parameter is a prvalue.

Explicit gap: a subobject, which only C++20 admits.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.templates import FunctionArgument
from pcc.frontends.cpp.types import (
    PointerType, ReferenceType, array_type, pointer_qualification_conversion, unqualified,
)


def static_object(symbol):
    """Whether this declares an object that has one address in the whole program."""
    return getattr(symbol, "kind", None) == "value" and not getattr(symbol, "thread_local", False) and any(
        [getattr(symbol, name, False) for name in ("namespace_object", "static_data_member", "constexpr_variable",
                                                   "constexpr_member")])


def require_operand(parser, expression):
    """A template argument is a value, or it names the object of a reference parameter."""
    named = is_class_type(expression.dtype) and expression.lvalue and static_object(expression.symbol)
    parser._require_value(expression, allow_class=named, object_address=named)


def _designated(expression, coord):
    """The object that this lvalue names, not a part of it."""
    expression = getattr(expression, "converted_object", None) or expression
    symbol, node, by_value = expression.symbol, expression.node, expression.by_value
    while symbol is not None and symbol.constant_referent is not None:
        symbol, node = symbol.constant_referent.symbol, symbol.constant_referent.node
        by_value = getattr(symbol, "value_only_constant", False)
    if static_object(symbol) and not isinstance(symbol.dtype, ReferenceType) and (
            by_value or isinstance(node, c_ast.ID)):
        return symbol
    if static_object(symbol) or isinstance(node, (c_ast.ArrayRef, c_ast.StructRef)):
        raise CppDiagnostic("cpp.unsupported.non-type-template-parameters",
                            "this template argument is implemented only for the name of an object", coord)
    raise CppDiagnostic("cpp.nonconstant-template-argument",
                        "this template argument requires an object with static storage duration", coord)


def _addressed(expression, coord):
    """The object whose address this pointer value is ([conv.array] included)."""
    if array_type(expression.dtype) and expression.lvalue:
        return _designated(expression, coord)
    if static_object(expression.static_address) and isinstance(expression.node, c_ast.UnaryOp):
        return _designated(_named(expression.static_address, expression.node.expr), coord)
    raise CppDiagnostic("cpp.nonconstant-template-argument",
                        "this template argument requires the address of an object with static storage duration", coord)


def _named(symbol, node):
    from pcc.frontends.cpp.parser import Expression
    return Expression(node, symbol.dtype, True, symbol)


def convert(expression, target, coord):
    """[temp.arg.nontype]/2: the argument for a parameter of the pointer or reference type `target`."""
    argument = getattr(expression, "function_argument", None)
    if isinstance(target, ReferenceType):
        expression = getattr(expression, "converted_object", None) or expression
        source = expression.dtype
        if not expression.lvalue or target.rvalue:
            raise _mismatch(coord)
        converts = _referred(source, target.referent)
        symbol = argument.symbol if argument is not None and isinstance(argument.dtype, ReferenceType) else None
        symbol = symbol or _designated(expression, coord)
    else:
        source = unqualified(expression.dtype)
        if argument is not None and argument.name is None:
            return FunctionArgument(target, None)
        symbol = _addressed(expression, coord) if argument is None else argument.symbol
        if array_type(source):
            source = PointerType(source.element)
        converts = unqualified(source) == target or pointer_qualification_conversion(source, target)
    if not converts:
        raise _mismatch(coord)
    return FunctionArgument(target, symbol.c_name, symbol)


def _referred(source, referent):
    from pcc.frontends.cpp.references import directly_compatible
    return directly_compatible(source, ReferenceType(referent), True)


def _mismatch(coord):
    return CppDiagnostic("cpp.invalid-template-argument",
                         "the object does not have the type of its template parameter", coord)


def value(parser, argument, coord):
    """The name of a parameter that stands for an object."""
    from pcc.frontends.cpp.parser import Expression
    symbol = argument.symbol
    if getattr(symbol, "value_only_constant", False):
        from pcc.frontends.cpp.static_data_members import constant_value
        result = constant_value(parser, symbol, coord)
    elif getattr(symbol, "static_data_member", False) or getattr(symbol, "inline_object", None) is not None:
        from pcc.frontends.cpp.static_data_members import object_expression
        result = object_expression(parser, symbol, coord)
    else:
        fact = parser._symbol_constant_fact(symbol, coord)
        result = Expression(c_ast.ID(symbol.c_name, coord), symbol.dtype, True, symbol, constant_fact=fact,
                            discarded_known=True, discarded_fact=fact)
    if isinstance(argument.dtype, ReferenceType):
        result.dtype, result.decltype_entity = argument.dtype.referent, argument.dtype
        result.function_argument = argument
        return result
    return _pointer(parser, result, argument, coord)


def _pointer(parser, named, argument, coord):
    from pcc.frontends.cpp.constants import unmodeled
    from pcc.frontends.cpp.parser import Expression
    if array_type(argument.symbol.dtype) and not array_type(argument.dtype.pointee):
        named = parser._decay_array(named)
        node = named.node
    else:
        node = c_ast.UnaryOp("&", named.node, coord)
    if named.dtype != argument.dtype:
        typename = c_ast.Typename(None, [], parser._scalar_type(None, argument.dtype, coord), coord)
        node = c_ast.Cast(typename, node, coord)
    result = Expression(node, argument.dtype, static_address=argument.symbol,
                        constant_fact=unmodeled(argument.dtype, "an object address", coord))
    result.function_argument = argument
    return result


def names_object(argument):
    """Whether this template argument is an object, not a function or a member."""
    return argument.symbol is not None and argument.symbol.kind == "value"


def encoding(symbol, substitutions):
    """The <encoding> of the object, which shares the table of the symbol around it (Itanium 5.1.5.4)."""
    from pcc.frontends.cpp.types import encode_scoped_name
    owner = getattr(symbol, "class_owner", None)
    if owner is not None:
        from pcc.frontends.cpp.members import mangle_data_member
        return mangle_data_member(owner, symbol.name, substitutions)
    name = "L" * bool(symbol.internal_linkage and not symbol.owner.internal_linkage) + str(len(symbol.name)) + symbol.name
    return "_Z" + encode_scoped_name(symbol.owner.namespace_path(), name, substitutions)
