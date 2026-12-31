"""Non-type template parameters with a placeholder type: `template <auto N>` ([temp.param]/4.6, [temp.arg.nontype]/1).

The type is deduced from each argument, as `auto x = argument;` would deduce it. The parameter has the type AUTO,
which counts as dependent, and `auto *`, `const auto &` are built from it like from any other type. An
argument has its own type, so that `S<1>` and `S<1L>` are two specializations, and the name of the parameter in
a specialization has the type of the argument.

Explicit gaps: arguments of floating-point and of class type, which only C++20 admits, and constrained placeholders.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import (
    ConstType, PlaceholderType, PointerType, ReferenceType, array_type, function_type, qualify_const, unqualified,
)


class ParameterPlaceholder(PlaceholderType):
    cpp_dependent_type = True


AUTO, DECLTYPE_AUTO = ParameterPlaceholder(False), ParameterPlaceholder(True)


def ahead(parser):
    """Whether the type of the parameter here starts with `[const] auto` or `decltype(auto)`."""
    tokens, index = parser.cursor.tokens, parser.cursor.position
    if [token.value for token in tokens[index:index + 4]] == ["decltype", "(", "auto", ")"]:
        return True
    while tokens[index].value == "const":
        index += 1
    return tokens[index].value == "auto"


def take(parser):
    """The specifiers for which ahead() looks."""
    from pcc.frontends.cpp import deduced_results
    dtype = deduced_results.take(parser)
    if unqualified(dtype).exact:
        return DECLTYPE_AUTO
    return qualify_const(AUTO) if isinstance(dtype, ConstType) else AUTO


def placeholder(dtype):
    """The placeholder in the type of a parameter, or None."""
    from pcc.frontends.cpp.deduced_results import _placeholder
    dtype = None if dtype is None else _placeholder(dtype)
    return dtype if isinstance(dtype, ParameterPlaceholder) else None


def deduced_type(dtype, expression, coord):
    """The type of a parameter declared with `dtype` for this argument."""
    if placeholder(dtype).exact:
        from pcc.frontends.cpp.type_queries import type_of
        return unqualified(type_of(expression, coord))
    source = expression.dtype
    if getattr(source, "cpp_overload_set", False) or getattr(source, "cpp_braced_list", False):
        raise _mismatch(coord)
    if not isinstance(dtype, ReferenceType):
        if array_type(source):
            source = PointerType(unqualified(source).element)
        elif function_type(source):
            source = PointerType(source)
        source = unqualified(source)
    return _formed(unqualified(dtype), source, coord)


def argument_type(dtype, argument, coord):
    """The type of a parameter declared with `dtype` whose argument has the type `argument` already."""
    return _formed(unqualified(dtype), argument.referent if isinstance(argument, ReferenceType)
                   and isinstance(dtype, ReferenceType) else argument, coord)


def _formed(dtype, source, coord):
    """`dtype` with the type for the placeholder that makes it `source`."""
    if isinstance(dtype, PlaceholderType):
        return source
    if isinstance(dtype, ReferenceType):
        return type(dtype)(_formed(dtype.referent, source, coord))
    if isinstance(dtype, ConstType):
        return qualify_const(_formed(dtype.base, source.base if isinstance(source, ConstType) else source, coord))
    if not isinstance(unqualified(source), PointerType):
        raise _mismatch(coord)
    return PointerType(_formed(dtype.pointee, unqualified(source).pointee, coord))


def _mismatch(coord):
    return CppDiagnostic("cpp.invalid-template-argument",
                         "no type can be deduced from this argument for its template parameter", coord)
