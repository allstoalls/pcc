"""Functions as template arguments: `template<typename T, int (*f)(T)>`.

N4659 [temp.param]/4,8, [temp.arg.nontype]/2. A non-type template parameter of
function pointer type, or of function type, which is adjusted to a pointer,
takes the address of one function or a null pointer. Its name is a prvalue
of that pointer type. A call through it names its function directly.

The converted constant expression admits only the function-to-pointer
conversion, the selection of an overload and the conversion of nullptr. The
tokens of the template are kept (retained_templates.py), so its parameter type
can depend on earlier parameters. Class and function templates and static variable
templates have such parameters; those of aliases and members do not.
A parameter of object pointer type takes only a null pointer. One of the type
`R (C::*)(...)` takes `&C::f` or a null value.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.function_pointers import overloaded, pointer_to_function, same_function
from pcc.frontends.cpp.templates import (
    FunctionArgument, TemplateParameter, TypeParameter, ValueParameter, dependent, value_dependent,
)
from pcc.frontends.cpp.types import MemberPointerType, PointerType, function_type, is_enum_type, unqualified


class NullAddress:
    """The static_address of a null pointer value: a constant, but no object or function."""

    kind, c_name = "null", None


def pointer_parameter(parameter):
    return isinstance(parameter, ValueParameter) and isinstance(parameter.dtype, (PointerType, MemberPointerType))


def dependent_parameter(parameter):
    """A value parameter whose type is an expression of earlier parameters, such as `enable_if_t<..., int>`."""
    return isinstance(parameter, ValueParameter) and dependent(parameter.dtype) and not isinstance(
        parameter.dtype, (TypeParameter, PointerType, MemberPointerType))


def lane_parameter(parameter):
    """A template template parameter, or a value parameter whose type only retained_templates.py binds."""
    return isinstance(parameter, TemplateParameter) or isinstance(parameter, ValueParameter) and (
        is_enum_type(parameter.dtype) or isinstance(parameter.dtype, (PointerType, MemberPointerType))
        or dependent(parameter.dtype) and not isinstance(parameter.dtype, TypeParameter))


def declarator_ahead(parser):
    """Whether `*... name(`, `*... (*` or `(C::*` follows the specifiers of a parameter."""
    from pcc.frontends.cpp.member_pointers import ahead
    tokens, index = parser.cursor.tokens, parser.cursor.position
    while tokens[index].value in ("*", "const"):
        index += 1
    if tokens[index].value == "(":
        return tokens[index + 1].value == "*" or ahead(parser, index + 1)
    return tokens[index].kind == "ID" and tokens[index + 1].value == "("


def parse_declarator(parser, dtype, coord):
    """(name, adjusted type) of a parameter with a function declarator."""
    patterns = getattr(parser, "function_template_type_patterns", False)
    parser.function_template_type_patterns = parser.value_parameter_declarator = True
    try:
        name, dtype = parser._parameter_declarator(dtype)
    finally:
        parser.function_template_type_patterns, parser.value_parameter_declarator = patterns, False
    if function_type(dtype):
        dtype = PointerType(dtype)
    if name is None or not pointer_to_function(dtype) and not isinstance(unqualified(dtype), MemberPointerType):
        raise CppDiagnostic("cpp.unsupported.non-type-template-parameters",
                            "this non-type template parameter is not implemented", coord)
    return name, dtype


def parse_default(parser, parameter, coord):
    """The default argument of a parameter whose type can be dependent."""
    following = parser.cursor.tokens[parser.cursor.position + 1]
    if parser._peek().value == "nullptr" and following.value in (",", ">"):
        parser.cursor.take()
        return FunctionArgument(parameter.dtype, None)
    expression = parser._expression(template_argument=True)
    if dependent(parameter.dtype) or value_dependent(expression):
        raise CppDiagnostic("cpp.unsupported.template-default-arguments",
                            "dependent non-type template defaults are not implemented", coord)
    return convert(expression, parameter.dtype, coord)


def convert(expression, dtype, coord):
    """[temp.arg.nontype]/2: the converted constant expression of type `dtype`."""
    target = unqualified(dtype)
    argument = getattr(expression, "function_argument", None)
    if isinstance(target, MemberPointerType):
        return _member(expression, argument, target, coord)
    if argument is not None:
        if not same_function(argument.dtype.pointee, target.pointee):
            raise _mismatch(coord)
        return FunctionArgument(target, argument.name, argument.symbol)
    if expression.null_pointer and unqualified(expression.dtype) == "nullptr":
        return FunctionArgument(target, None)
    if not pointer_to_function(target):
        raise CppDiagnostic("cpp.unsupported.non-type-template-parameters",
                            "a pointer to an object as a template argument is implemented only for nullptr", coord)
    if overloaded(expression):
        selected = next((candidate for candidate in expression.symbol.overloads
                         if not candidate.template_parameters and _has_type(candidate, target.pointee)), None)
        if selected is None and any(candidate.template_parameters for candidate in expression.symbol.overloads):
            raise CppDiagnostic("cpp.unsupported.non-type-template-parameters",
                                "deducing a function template argument from its parameter is not implemented", coord)
    else:
        selected = _named(expression, coord)
        if not _has_type(selected, target.pointee) or not same_function(
                unqualified(expression.dtype) if function_type(expression.dtype)
                else unqualified(expression.dtype).pointee, target.pointee):
            selected = None
    if selected is None:
        raise _mismatch(coord)
    if getattr(selected, "class_owner", None) is not None and not getattr(selected, "method_static", False):
        raise CppDiagnostic("cpp.unsupported.non-type-template-parameters",
                            "a member function as a template argument is not implemented", coord)
    from pcc.frontends.cpp.deleted_functions import require_usable
    require_usable(selected, coord)
    return FunctionArgument(target, selected.c_name, selected)


def _member(expression, argument, target, coord):
    """`&C::f`, another parameter with this value, or a null value."""
    if expression.null_pointer and unqualified(expression.dtype) == "nullptr":
        return FunctionArgument(target, None)
    selected = getattr(expression, "member_function", None) if argument is None else argument.symbol
    if unqualified(expression.dtype) != target:
        raise _mismatch(coord)
    if selected is None and argument is None:
        raise CppDiagnostic("cpp.nonconstant-template-argument",
                            "this template argument requires the address of a member function or nullptr", coord)
    return FunctionArgument(target, None if selected is None else selected.c_name, selected)


def converted_argument(expression, dtype, types, coord):
    """The template argument of the nondependent type `dtype`."""
    from pcc.frontends.cpp.templates import convert_integral_argument
    if isinstance(unqualified(dtype), (PointerType, MemberPointerType)):
        return convert(expression, dtype, coord)
    return convert_integral_argument(expression, dtype, types, coord)


def _has_type(function, dtype):
    return (not function.variadic and function.dtype == dtype.result and function.parameters == dtype.parameters)


def _named(expression, coord):
    """The function that `f`, `&f` or one cast of them names.

    A cast that is not the identity is no constant expression ([expr.const]/2),
    so the caller also compares the type of the function itself.
    """
    selected, node = expression.static_address, expression.node
    if selected is None and getattr(expression.symbol, "kind", None) == "value" or (
            selected is not None and selected.kind != "function"):
        raise CppDiagnostic("cpp.nonconstant-template-argument",
                            "this template argument requires the name of a function or nullptr", coord)
    if isinstance(node, c_ast.Cast):
        node = node.expr
    if isinstance(node, c_ast.UnaryOp) and node.op == "&":
        node = node.expr
    if selected is None or not isinstance(node, c_ast.ID):
        raise CppDiagnostic("cpp.unsupported.non-type-template-parameters",
                            "this template argument is implemented only for the name of a function or nullptr", coord)
    return selected


def _mismatch(coord):
    return CppDiagnostic("cpp.invalid-template-argument",
                         "the function does not have the type of its template parameter", coord)


def value(parser, argument, coord):
    """The name of the parameter in a specialization, a prvalue ([temp.param]/6)."""
    from pcc.frontends.cpp.constants import not_constant
    from pcc.frontends.cpp.parser import Expression
    if isinstance(argument.dtype, MemberPointerType):
        from pcc.frontends.cpp.member_pointers import constant
        result = constant(parser, argument.symbol, argument.dtype, coord)
        result.function_argument = argument
        return result
    if argument.name is None:
        typename = c_ast.Typename(None, [], parser._scalar_type(None, argument.dtype, coord), coord)
        node = c_ast.Cast(typename, c_ast.Constant("int", "0", coord), coord)
    else:
        node = c_ast.UnaryOp("&", c_ast.ID(argument.name, coord), coord)
    result = Expression(node, argument.dtype, static_address=argument.symbol or NullAddress,
                        constant_fact=not_constant(argument.dtype, "a function address", coord))
    result.function_argument = argument
    return result


def internal(arguments):
    """A specialization for a function without external linkage has none either."""
    return any(isinstance(argument, FunctionArgument) and argument.symbol is not None and (
        argument.symbol.internal_linkage
        or getattr(getattr(argument.symbol, "class_owner", None), "internal_linkage", False)) for argument in arguments)
