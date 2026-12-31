"""The text of a type, a template argument and the declaration of a function in `__PRETTY_FUNCTION__`.

The spelling is Clang's: `int (*)(char)`, `std::vector<int>`, `T ns::f(const T *) [T = int]`. A type is spelled
without its typedefs, without inline namespaces and without the trailing arguments that are the defaults of a
template. The types in the declaration of a function template keep the names of its parameters. A type that depends
on them in another way, and a member of a class template, are spelled as in the specialization.
"""
import re

from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import (
    ArrayType, FunctionType, MemberPointerType, PlaceholderType, PointerType, ReferenceType, VectorType, array_type,
    const_qualified, function_type, is_enum_type, restrict_qualified, unqualified, volatile_qualified,
)

# The names that the standard library has for these specializations with default arguments.
_NAMED = {"basic_string": "string", "basic_string_view": "string_view"}
# The transparent function objects are written with their `void`.
_WRITTEN = frozenset("plus minus multiplies divides modulus negate equal_to not_equal_to greater less greater_equal "
                     "less_equal logical_and logical_or logical_not bit_and bit_or bit_xor bit_not".split())
_PREFIXES = {"char": "", "wchar_t": "w", "char16_t": "u16", "char32_t": "u32"}
_CHARACTERS = {"char": "", "wchar_t": "L", "char16_t": "u", "char32_t": "U", "signed char": "(signed char)",
               "unsigned char": "(unsigned char)"}
_SUFFIXES = {"int": "", "unsigned int": "U", "long": "L", "unsigned long": "UL", "long long": "LL",
             "unsigned long long": "ULL", "__int128": "", "unsigned __int128": ""}
_ESCAPES = {"\\": "\\\\", "'": "\\'", "\a": "\\a", "\b": "\\b", "\f": "\\f", "\n": "\\n", "\r": "\\r", "\t": "\\t",
            "\v": "\\v"}
_ELEMENT = re.compile("__pcc_pack_(.*)_[0-9]+")


class _Dependent(Exception):
    """A type of a template declaration that has no spelling here."""


def _qualifiers(dtype):
    return " ".join([word for word, present in (
        ("const", const_qualified), ("volatile", volatile_qualified), ("__restrict", restrict_qualified))
        if present(dtype)])


def _joined(first, second):
    return first + " " + second if first and second and second[0] != "[" else first + second


def _parameters(parser, parameters, variadic=False):
    return "(" + ", ".join([type_text(parser, item) for item in parameters] + ["..."] * bool(variadic)) + ")"


def _form(function):
    """What follows the parameters of a function type."""
    nothrow, qualifiers, reference = function.form
    return "".join([" " + word for word in (*qualifiers, reference, "noexcept" * bool(nothrow)) if word])


def type_text(parser, dtype, declarator=""):
    """The declaration of `declarator` with this type, or the type alone."""
    from pcc.frontends.cpp.parameter_packs import PackExpansion
    from pcc.frontends.cpp.templates import TypeParameter
    if isinstance(dtype, PackExpansion):
        return type_text(parser, dtype.pattern) + "..."
    if isinstance(dtype, ArrayType):
        if dtype.bound is not None and not isinstance(dtype.bound, int):
            bound = getattr(getattr(dtype.bound, "parameter", None), "name", None)
            if not bound:
                raise _Dependent
        else:
            bound = "" if dtype.bound is None else str(dtype.bound)
        return type_text(parser, dtype.element, declarator + "[" + bound + "]")
    plain, qualifiers = unqualified(dtype), _qualifiers(dtype)
    if isinstance(plain, FunctionType):
        return type_text(parser, plain.result, declarator + _parameters(parser, plain.parameters) + _form(plain))
    if isinstance(plain, MemberPointerType):
        pointer = type_text(parser, plain.owner) + "::*" + _joined(qualifiers, declarator)
        if not function_type(plain.function):
            return type_text(parser, plain.function, pointer)
        function = unqualified(plain.member)
        return type_text(parser, function.result, "(" + pointer + ")" + _parameters(parser, function.parameters)
                         + _form(function))
    if isinstance(plain, (PointerType, ReferenceType)):
        target = plain.pointee if isinstance(plain, PointerType) else plain.referent
        sign = "*" if isinstance(plain, PointerType) else "&&" if plain.rvalue else "&"
        pointer = sign + _joined(qualifiers, declarator)
        return type_text(parser, target, "(" + pointer + ")" if array_type(target) or function_type(target) else pointer)
    if isinstance(plain, PlaceholderType):
        name = "decltype(auto)" if plain.exact else "auto"
    elif isinstance(plain, TypeParameter):
        name = _parameter_name(plain)
    elif plain == "nullptr":
        name = "std::nullptr_t"
    elif isinstance(plain, VectorType):
        name = "__attribute__((__vector_size__(%d * sizeof(%s)))) %s" % (plain.count, plain.element, plain.element)
    elif isinstance(plain, str):
        name = plain
    elif is_class_type(plain) or is_enum_type(plain):
        name = _entity(parser, plain)
    elif getattr(plain, "cpp_template_id_pattern", False):
        name = plain.name + "<" + ", ".join(_class_arguments(parser, plain.symbol.dtype, plain.arguments)) + ">"
    elif getattr(plain, "cpp_template_name", False):
        name = _scope(parser, plain.symbol) + plain.symbol.name
    else:
        raise _Dependent
    return _joined(_joined(qualifiers, name), declarator)


def _parameter_name(parameter):
    element = _ELEMENT.fullmatch(parameter.name or "")
    name = element[1] if element else parameter.name or "(unnamed)"
    return "auto" if name.startswith("__pcc_auto_") else name


def _namespaces(scope):
    names = []
    while scope is not None and scope.parent is not None:
        if scope.kind == "namespace" and (scope.anonymous or not scope.inline):
            names.append("(anonymous namespace)::" if scope.anonymous else scope.name + "::")
        scope = scope.parent
    return "".join(reversed(names))


def _function_around(scope):
    while scope is not None and scope.kind != "namespace":
        if scope.function_symbol is not None:
            return scope.function_symbol
        if getattr(scope, "class_type", None) is not None:
            return None
        scope = scope.parent
    return None


def _outer(entity):
    """The class that has this member, or None, and the scope with the declaration."""
    scope = getattr(entity, "declaration_scope", None) or getattr(entity, "owner", None)
    return (getattr(entity, "enclosing_class", None) or getattr(entity, "class_owner", None)
            or getattr(scope, "class_type", None)), scope


def _scope(parser, entity, functions=False):
    """What stands before the name of a class, an enumeration or a template, or of a member of the class `entity`."""
    outer, scope = _outer(entity)
    if outer is not None:
        return _scope(parser, outer, functions) + _name(parser, outer) + "::"
    function = _function_around(scope)
    if function is not None:
        return _function_name(parser, function) + _parameters(parser, function.parameters) + "::" if functions else ""
    return _namespaces(None if scope is None else scope.namespace())


def _place(coord):
    return " at " + ":".join([str(part) for part in (coord.file, coord.line, coord.column) if part]) + ")"


def _name(parser, dtype):
    if getattr(dtype, "closure", None) is not None:
        return "(anonymous class)"
    if dtype.name.startswith("<unnamed"):
        return "(anonymous " + _kind(dtype) + ")"
    origin = getattr(dtype, "template_origin", None)
    if origin is None:
        return dtype.name
    return origin.name + "<" + ", ".join(_class_arguments(parser, origin.dtype, dtype.template_arguments)) + ">"


def _kind(dtype):
    return "enum" if is_enum_type(dtype) else "union" if dtype.is_union else "struct"


def _entity(parser, dtype):
    if getattr(dtype, "closure", None) is not None:
        return "(lambda" + _place(dtype.coord)
    scope = _scope(parser, dtype)
    if dtype.name.startswith("<unnamed"):
        return scope + "(unnamed " + _kind(dtype) + _place(dtype.coord)
    origin = getattr(dtype, "template_origin", None)
    if scope == "std::" and origin is not None and origin.name in _NAMED:
        arguments = _written(parser, origin.dtype, dtype.template_arguments)
        if len(arguments) == 1 and arguments[0] in _PREFIXES:
            return scope + _PREFIXES[arguments[0]] + _NAMED[origin.name]
    return scope + _name(parser, dtype)


def _written(parser, pattern, arguments):
    """The arguments before the trailing ones that are the defaults."""
    from pcc.frontends.cpp.class_templates import omitted_default
    arguments = tuple(arguments)
    if pattern.variadic:
        return arguments
    while len(arguments) > (pattern.name in _WRITTEN):
        parameter = pattern.parameters[len(arguments) - 1]
        if (parameter.default_type is None and parameter.default_value is None and parameter.retained_default is None
                or omitted_default(parser, pattern, len(arguments) - 1, arguments[:-1]) != arguments[-1]):
            break
        arguments = arguments[:-1]
    return arguments


def _class_arguments(parser, pattern, arguments):
    texts = []
    for index, argument in enumerate(_written(parser, pattern, arguments)):
        parameter = pattern.parameters[index] if index < len(pattern.parameters) else None
        typed = isinstance(getattr(parameter, "dtype", pattern.pack_type), PlaceholderType)
        texts.append(argument_text(parser, argument, typed))
    return texts


def argument_text(parser, argument, typed):
    """A template argument. `typed` ones show the type of their value."""
    from pcc.frontends.cpp.templates import FunctionArgument, IntegralArgument, ValueParameter
    if isinstance(argument, FunctionArgument):
        if argument.name is None:
            return "nullptr"
        symbol = argument.symbol
        address = "" if isinstance(argument.dtype, ReferenceType) else "&"
        return address + (argument.name if symbol is None else _scope(parser, symbol) + symbol.name)
    if isinstance(argument, ValueParameter):
        return _parameter_name(argument)
    if not isinstance(argument, IntegralArgument):
        return type_text(parser, argument)
    dtype, value = unqualified(argument.dtype), argument.value
    if is_enum_type(dtype):
        for enumerator in dtype.enumerators:
            if enumerator.enum_value == value:
                return (_entity(parser, dtype) + "::" if dtype.scoped else _scope(parser, dtype)) + enumerator.name
        return ("(" + type_text(parser, dtype) + ")") * typed + str(value)
    if dtype == "bool":
        return "true" if value else "false"
    if dtype in _CHARACTERS:
        prefix = _CHARACTERS[dtype]
        return (prefix if typed or prefix[:1] != "(" else "") + "'" + _character(value % (1 << argument.width)) + "'"
    if dtype in _SUFFIXES:
        return str(value) + _SUFFIXES[dtype] * typed
    return ("(" + type_text(parser, dtype) + ")") * typed + str(value)


def _character(value):
    if value < 128 and (chr(value) in _ESCAPES or 32 <= value < 127):
        return _ESCAPES.get(chr(value), chr(value))
    return ("\\x%02x" if value < 256 else "\\u%04x" if value < 65536 else "\\U%08x") % value


def _function_name(parser, function):
    owner = getattr(function, "class_owner", None)
    if getattr(function, "constructor", False) or getattr(function, "destructor", False):
        name = "~" * bool(getattr(function, "destructor", False)) + owner.name
        origin = getattr(owner, "template_origin", None)
        name = name if origin is None else name.replace(owner.name, origin.name)
    elif function.conversion_type is not None:
        name = "operator " + type_text(parser, function.conversion_type)
    else:
        name = function.name
    return _scope(parser, function, True) + name


def _placeholder_of(origin, parameter):
    """The name of the function parameter whose type has the placeholder that `parameter` stands for."""
    from pcc.frontends.cpp.templates import _innermost
    for dtype, symbol in zip(origin.parameters, origin.parameter_symbols):
        if symbol is not None and _innermost(getattr(dtype, "pattern", dtype)) is parameter:
            return _ELEMENT.sub(r"\1", symbol.name or "") + ":"
    return ""


def _bindings(parser, function):
    """The parameters of the templates around the function and of itself with their arguments."""
    from pcc.frontends.cpp.parameter_packs import encoded
    texts, owners, owner = [], [], getattr(function, "class_owner", None)
    while owner is not None:
        owners.insert(0, owner)
        owner, scope = _outer(owner)
    around = _function_around(scope) if owners else None
    if around is not None:
        texts += _bindings(parser, around)
    for owner in owners:
        origin = getattr(owner, "template_origin", None)
        if origin is None or owner.layout_pattern is not origin.dtype and not owner.layout_arguments:
            continue  # An explicit specialization has no parameters.
        pattern, count = origin.dtype, len(origin.dtype.parameters)
        texts += [_parameter_name(parameter) + " = " + argument_text(parser, argument, True)
                  for parameter, argument in zip(pattern.parameters, owner.template_arguments)]
        if pattern.variadic:
            texts.append(pattern.pack_name + " = " + _pack(parser, owner.template_arguments[count:]))
    if function.template_origin is not None and not function.explicitly_specialized:
        origin, _, packs = encoded(function.template_origin, function.template_arguments)
        arguments, counts, index = function.template_arguments, {at: size for at, size, _ in packs}, 0
        for parameter in origin.template_parameters:
            name, size = _parameter_name(parameter), counts.get(index, 1)
            name = _placeholder_of(origin, parameter) * (name == "auto") + name
            text = (_pack(parser, arguments[index:index + size]) if index in counts
                    else argument_text(parser, arguments[index], True))
            texts.append(name + " = " + text)
            index += size
    return texts


def _pack(parser, arguments):
    return "<" + ", ".join([argument_text(parser, argument, False) for argument in arguments]) + ">"


def function_text(parser, function):
    """The declaration of the function around `__PRETTY_FUNCTION__`."""
    from pcc.frontends.cpp.parameter_packs import encoded
    bindings, name = ", ".join(_bindings(parser, function)), _function_name(parser, function)
    declared = [function]
    if function.template_origin is not None and not function.explicitly_specialized:
        declared.insert(0, encoded(function.template_origin, function.template_arguments)[0])
    for source in declared:
        try:
            text = _declaration(parser, source, function, name)
        except _Dependent:
            continue
        return ("virtual " * bool(getattr(function, "method_virtual", False))
                + "static " * bool(getattr(function, "method_static", False)) + text
                + (" [" + bindings + "]") * bool(bindings))
    raise CppDiagnostic("cpp.unsupported.function-names", "the type of this function has no spelling", function.coord)


def _declaration(parser, source, function, name):
    text = name + _parameters(parser, source.parameters, function.variadic)
    for word, present in (("const", getattr(function, "method_const", False)),
                          ("volatile", getattr(function, "method_volatile", False)),
                          (function.method_ref_qualifier, function.method_ref_qualifier)):
        text += " " + word if present else ""
    if getattr(function, "constructor", False) or getattr(function, "destructor", False):
        return text
    if function.deduced_result is not None:
        return "auto " + text
    return type_text(parser, source.dtype, text)
