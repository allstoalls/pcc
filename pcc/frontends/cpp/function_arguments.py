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
object_arguments.py has the parameters that take an object. One of the type
`R (C::*)(...)` takes `&C::f` or a null value.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.constants import POINTER, unmodeled
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.function_pointers import overloaded, pointer_to_function, same_function
from pcc.frontends.cpp.templates import (
    FunctionArgument, TemplateParameter, TypeParameter, ValueParameter, dependent, value_dependent,
)
from pcc.frontends.cpp.types import (
    MemberPointerType, PointerType, ReferenceType, function_type, is_enum_type, unqualified,
)

# The types of the parameters that take an address.
ADDRESS_TYPES = (PointerType, MemberPointerType, ReferenceType)


class NullAddress:
    """The static_address of a null pointer value: a constant, but no object or function."""

    kind, c_name = "null", None


def pointer_parameter(parameter):
    return isinstance(parameter, ValueParameter) and isinstance(parameter.dtype, ADDRESS_TYPES)


def dependent_parameter(parameter):
    """A value parameter whose type is an expression of earlier parameters, such as `enable_if_t<..., int>`."""
    return isinstance(parameter, ValueParameter) and dependent(parameter.dtype) and not isinstance(
        parameter.dtype, (TypeParameter, *ADDRESS_TYPES))


def lane_parameter(parameter):
    """A template template parameter, or a value parameter whose type only retained_templates.py binds."""
    return isinstance(parameter, TemplateParameter) or isinstance(parameter, ValueParameter) and (
        is_enum_type(parameter.dtype) or isinstance(parameter.dtype, ADDRESS_TYPES)
        or dependent(parameter.dtype) and not isinstance(parameter.dtype, TypeParameter))


def declarator_ahead(parser):
    """Whether `*... name(`, `*... (*`, `(C::*` or `C::*` follows the specifiers of a parameter."""
    from pcc.frontends.cpp.member_pointers import ahead
    tokens, index = parser.cursor.tokens, parser.cursor.position
    while tokens[index].value in ("*", "const"):
        index += 1
    if ahead(parser, index):
        return True
    if tokens[index].value == "(":
        return tokens[index + 1].value == "*" or ahead(parser, index + 1)
    return tokens[index].kind == "ID" and tokens[index + 1].value == "("


def parse_declarator(parser, dtype, coord):
    """(name, adjusted type) of a parameter with a function declarator."""
    patterns = getattr(parser, "function_template_type_patterns", False)
    members = parser.dependent_member_types
    parser.function_template_type_patterns = parser.value_parameter_declarator = parser.dependent_member_types = True
    try:
        name, dtype = parser._parameter_declarator(dtype)
    finally:
        parser.function_template_type_patterns, parser.value_parameter_declarator = patterns, False
        parser.dependent_member_types = members
    if function_type(dtype):
        dtype = PointerType(dtype)
    if name is None:  # [temp.param]/1: the name is optional.
        from pcc.frontends.cpp.parser import CppToken
        name = CppToken("ID", "", coord)
    if not isinstance(unqualified(dtype), ADDRESS_TYPES):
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
    reference = isinstance(target, ReferenceType)
    if not reference and expression.null_pointer and unqualified(expression.dtype) == "nullptr":
        return FunctionArgument(target, None)
    if target == "nullptr":
        raise _mismatch(coord)
    wanted = target.referent if reference else target.pointee
    if not function_type(wanted):
        from pcc.frontends.cpp.object_arguments import convert as convert_object
        return convert_object(expression, target, coord)
    if argument is not None:
        held = argument.dtype.referent if isinstance(argument.dtype, ReferenceType) else argument.dtype.pointee
        if not function_type(held) or not same_function(held, wanted) or argument.name is None and reference:
            raise _mismatch(coord)
        return FunctionArgument(target, argument.name, argument.symbol)
    if reference and not function_type(expression.dtype) and not overloaded(expression):
        raise _mismatch(coord)
    if overloaded(expression):
        selected = next((candidate for candidate in expression.symbol.overloads
                         if not candidate.template_parameters and _has_type(candidate, wanted)), None)
        if selected is None and any(candidate.template_parameters for candidate in expression.symbol.overloads):
            raise CppDiagnostic("cpp.unsupported.non-type-template-parameters",
                                "deducing a function template argument from its parameter is not implemented", coord)
    else:
        selected = _named(expression, coord)
        if not _has_type(selected, wanted) or not same_function(
                unqualified(expression.dtype) if function_type(expression.dtype)
                else unqualified(expression.dtype).pointee, wanted):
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
    if overloaded(expression):
        raise CppDiagnostic("cpp.unsupported.non-type-template-parameters",
                            "selecting an overloaded member function as a template argument is not implemented", coord)
    fact = expression.constant_fact
    if fact is not None and fact.status == POINTER:
        selected, named = fact.value, True
    else:
        selected = getattr(expression, "member_function", None) if argument is None else argument.symbol
        named = selected is not None or argument is not None
    source = unqualified(expression.dtype)
    if source != target and not (  # [conv.fctptr]
            isinstance(source, MemberPointerType) and function_type(source.function) and source.function.nothrow
            and source.owner == target.owner and source.const == target.const
            and source.function.formed(nothrow=False) == target.function):
        raise _mismatch(coord)
    if not named:
        raise CppDiagnostic("cpp.nonconstant-template-argument",
                            "this template argument requires the address of a member function or nullptr", coord)
    return FunctionArgument(target, None if selected is None else selected.c_name, selected)


def converted_argument(expression, dtype, types, coord):
    """The template argument for a parameter whose type is nondependent or has a placeholder."""
    from pcc.frontends.cpp.placeholder_parameters import deduced_type, placeholder
    from pcc.frontends.cpp.templates import convert_integral_argument
    if placeholder(dtype) is not None:
        dtype = deduced_type(dtype, expression, coord)
    if isinstance(unqualified(dtype), ADDRESS_TYPES) or unqualified(dtype) == "nullptr":
        return convert(expression, dtype, coord)
    return convert_integral_argument(expression, dtype, types, coord)


def _has_type(function, dtype):
    return (not function.variadic and function.dtype == dtype.result and function.parameters == dtype.parameters
            and (not dtype.nothrow or function.nonthrowing))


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
    from pcc.frontends.cpp.object_arguments import names_object, value as object_value
    from pcc.frontends.cpp.parser import Expression
    if isinstance(argument.dtype, MemberPointerType):
        from pcc.frontends.cpp.member_pointers import constant
        result = constant(parser, argument.symbol, argument.dtype, coord)
        result.function_argument = argument
        return result
    if names_object(argument):
        return object_value(parser, argument, coord)
    if isinstance(argument.dtype, ReferenceType):
        from pcc.frontends.cpp.function_pointers import designate
        result = designate(parser, argument.symbol, coord)
        result.function_argument, result.decltype_entity = argument, argument.dtype
        return result
    if argument.dtype == "nullptr":
        result = parser._literal("int", "0", "nullptr", coord)
        result.function_argument = argument
        return result
    if argument.name is None:
        typename = c_ast.Typename(None, [], parser._scalar_type(None, argument.dtype, coord), coord)
        node = c_ast.Cast(typename, c_ast.Constant("int", "0", coord), coord)
    else:
        node = c_ast.UnaryOp("&", c_ast.ID(argument.name, coord), coord)
        parser.lowered.addressed[argument.name] = argument.symbol
    result = Expression(node, argument.dtype, static_address=argument.symbol or NullAddress,
                        constant_fact=unmodeled(argument.dtype, "a function address", coord))
    result.function_argument = argument
    return result


def internal(arguments):
    """A specialization for a function without external linkage has none either."""
    return any(isinstance(argument, FunctionArgument) and argument.symbol is not None and (
        argument.symbol.internal_linkage
        or getattr(getattr(argument.symbol, "class_owner", None), "internal_linkage", False)) for argument in arguments)
