"""Function templates whose bodies are checked when they are instantiated.

N4659 [temp.inst], [temp.res], [temp.dep.candidate], [temp.param]/9. The
typed Pattern lane of templates.py binds a template body once, at its
definition. This lane keeps the body's tokens and binds them for each
specialization, with the template parameters declared as the concrete types
and constants. It owns the forms that the Pattern lane has no rules for:
`inline`, `static` and `constexpr` definitions, default template arguments,
pointer parameters and reference parameters other than `T &`, and bodies with
dependent casts, names such as `T::member`, `T{}`, compiler builtins, jumps, or
calls such as `f<T>(x)` of a template of this lane. Its signatures may also name
`typename T::type`, class template-ids of the parameters and classes by value.

Deferred binding must not change what a name means ([temp.nondep]/1). Ordinary
lookup in namespaces therefore sees only the declarations that precede the
definition (Scope.definition_horizon). Argument-dependent lookup also sees
those at the instantiation, which is all that [temp.dep.candidate] adds.

A body that no call instantiates is not checked. [temp.res]/8 requires no
diagnostic for it.

A declaration with such a signature belongs here as well. When this unit has no
definition for a specialization that it names, another unit must provide it.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.alias_templates import names_alias
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.function_names import NAMES as FUNCTION_NAMES
from pcc.frontends.cpp.function_pointers import pointer_to_function
from pcc.frontends.cpp.sema import Scope, Symbol, declaration_serial
from pcc.frontends.cpp.template_defaults import has_default
from pcc.frontends.cpp.templates import (
    VALUE_ARGUMENTS, FunctionArgument, TypeParameter, dependent, parameter_members, substitute,
)
from pcc.frontends.cpp.types import (
    ReferenceType, contains_array, contains_function, function_type, is_enum_type, pointer_type, unqualified,
)

# [res.on.exception.handling]/2: these C library functions do not throw.
_NONTHROWING_LIBRARY = frozenset(("memcpy", "memmove", "memset", "memcmp", "strlen"))


def attribute_end(tokens, index):
    """The token after the attribute that starts at `index`."""
    index, depth = index + 1, 0
    while tokens[index].kind != "EOF":
        depth += {"(": 1, ")": -1}.get(tokens[index].value, 0)
        index += 1
        if not depth:
            break
    return index


def _calls_retained_template(parser, tokens, index, names):
    """Whether the `<` at `index` starts `f<...>(`, and `f` is of this lane.

    The arguments must be dependent, or `f` must take a function.
    """
    name = tokens[index - 1]
    if name.kind != "ID" or tokens[index - 2].value in (".", "->", ":", "::"):
        return False
    symbol = parser.scope.lookup(name.value)
    if symbol is None or symbol.kind != "function" or not any(
            candidate.bind_signature_type for candidate in symbol.overloads):
        return False
    dependent, index = any(not isinstance(parameter, TypeParameter) and pointer_to_function(parameter.dtype)
                           for candidate in symbol.overloads for parameter in candidate.template_parameters), index + 1
    while tokens[index].value != ">":
        token = tokens[index]
        if token.kind == "EOF" or token.value in ("(", ")", "{", "}", ";"):
            return False
        dependent = dependent or token.value in names
        index += 1
    return dependent and tokens[index + 1].value == "("


def _names_static_variable(parser, tokens, index):
    """Whether the `<` at `index` follows a variable template that keeps its tokens."""
    if tokens[index - 1].kind != "ID" or tokens[index - 2].value in (".", "->"):
        return False
    symbol = parser.scope.lookup(tokens[index - 1].value)
    return symbol is not None and getattr(symbol, "retained_variable", None) is not None


def _body_needs_instantiation(parser, tokens, index, names):
    """Whether the body at `index` uses a form that only this lane binds."""
    depth = 0
    while tokens[index].kind != "EOF":
        value, following = tokens[index].value, tokens[index + 1].value
        depth += {"{": 1, "}": -1}.get(value, 0)
        if not depth:
            return False
        if value in ("typename", "goto", "static_cast", "reinterpret_cast", "const_cast"):
            return True
        if value.startswith("__builtin_") or value in FUNCTION_NAMES or value in names and following == "{":
            return True
        if value == "<" and (_calls_retained_template(parser, tokens, index, names)
                             or _names_static_variable(parser, tokens, index)):
            return True
        if value in names and following in (":", "::") and tokens[index + 2].value in (":", "::"):
            return True
        if value in names and tokens[index - 1].value in ("(", "const") and following in (")", "*"):
            # `(T)x` and `(T *)x`, not the operand of `sizeof(T)`.
            opening = index - 1 - (tokens[index - 1].value == "const")
            index += 1
            while tokens[index].value in ("*", "const"):
                index += 1
            if (tokens[opening].value == "(" and tokens[index].value == ")"
                    and tokens[opening - 1].value not in ("sizeof", "alignof")):
                return True
            continue
        index += 1
    return False


_SIGNATURES = frozenset(("reference", "pointer", "*", "typename", "class value", "operator"))


def _names_class(parser, index):
    """Whether the parameter that starts at `index` names a class."""
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.parser import _KEYWORDS
    tokens = parser.cursor.tokens
    while tokens[index].value == "const":
        index += 1
    token = tokens[index]
    if token.value in _KEYWORDS or token.kind != "ID" and token.value not in (":", "::"):
        return False
    with parser.cursor.tentative():
        parser.cursor.position = index
        symbol = parser._type_symbol()
    return symbol is not None and symbol.kind == "type" and is_class_type(symbol.dtype)


def _signature_ahead(parser, names):
    """Where the declarator of this function template ends, and what it contains."""
    from pcc.frontends.cpp.operators import name_end
    tokens, index = parser.cursor.tokens, parser.cursor.position
    specifiers, depth, opening = set(), 0, None
    while True:
        value = tokens[index].value
        if value == "__attribute__" and not depth:
            index = attribute_end(tokens, index)
            continue
        if tokens[index].kind == "EOF" or not depth and value in (";", "{"):
            break
        if value == "(":
            if not depth and opening is None:
                opening = index
            depth += 1
        elif value == ")":
            depth -= 1
        elif value == "operator" and opening is None and not depth:
            index = name_end(tokens, index)
            if tokens[index].value != "(":
                return index, None  # an allocation or conversion function
            specifiers.add(value)
            opening, depth = index, 1
        elif opening is None:
            specifiers.add(value)
        elif value == "&" and (tokens[index - 1].value not in names or tokens[index - 2].value == "const"):
            specifiers.add("reference")
        elif value == "*":
            specifiers.add("pointer")
        if value == "typename" or tokens[index + 1].value == "<" and names_alias(parser, tokens[index]):
            specifiers.add("typename")
        if depth == 1 and value in ("(", ",") and _names_class(parser, index + 1):
            specifiers.add("class value")
        index += 1
    if (opening is None or "[" in specifiers or "operator" not in specifiers and (
            tokens[opening - 1].kind != "ID" or tokens[opening - 2].value in (":", "::"))):
        return index, None
    return index, specifiers


def enumeration_parameter(parameter):
    """A value parameter that only this lane binds: an enumeration or a function."""
    return not isinstance(parameter, TypeParameter) and (
        is_enum_type(parameter.dtype) or pointer_to_function(parameter.dtype))


def _type_names(parameters):
    return {parameter.name for parameter in parameters if isinstance(parameter, TypeParameter) and parameter.name}


def definition_ahead(parser, parameters):
    """Whether this function template definition belongs to this lane."""
    names = _type_names(parameters)
    index, specifiers = _signature_ahead(parser, names)
    if specifiers is None or parser.cursor.tokens[index].value != "{":
        return False
    return (bool(specifiers & (_SIGNATURES | {"inline", "static", "constexpr"}))
            or any(map(has_default, parameters)) or any(map(enumeration_parameter, parameters))
            or _body_needs_instantiation(parser, parser.cursor.tokens, index, names))


def declaration_ahead(parser, parameters):
    """Whether this is a declaration that only this lane can define."""
    index, specifiers = _signature_ahead(parser, _type_names(parameters))
    return (specifiers is not None and parser.cursor.tokens[index].value == ";"
            and (bool(specifiers & _SIGNATURES) or any(map(enumeration_parameter, parameters)))
            and "constexpr" not in specifiers)


def require_parameter_lane(parser, parameters, member_definition, coord):
    """Only this lane binds a parameter of enumeration or function pointer type."""
    if member_definition is None and any(map(enumeration_parameter, parameters)) and not (
            definition_ahead(parser, parameters) or declaration_ahead(parser, parameters)):
        raise CppDiagnostic("cpp.unsupported.enum-templates",
                            "an enum or function template parameter is not implemented in this declaration", coord)


def concrete_callbacks(types):
    """Whether the function types in these types name no template parameter."""
    for dtype in types:
        dtype = unqualified(dtype)
        while pointer_type(dtype) or isinstance(dtype, ReferenceType):
            dtype = unqualified(dtype.referent if isinstance(dtype, ReferenceType) else dtype.pointee)
        if contains_array(dtype) and contains_function(dtype):
            return False
        if function_type(dtype) and any(dependent(operand) or contains_function(operand)
                                        for operand in (dtype.result,) + dtype.parameters):
            return False
    return True


def declare(parser, symbol):
    """Give the canonical declaration the signature rules of this lane."""
    from pcc.frontends.cpp.template_defaults import bind
    symbol.bind_signature_type = lambda dtype, bindings: bind_type(parser, dtype, bindings)
    symbol.bind_default = lambda parameter, bindings: bind(parser, parameter, bindings, parameter.coord)


def external_declaration(parser, instance, coord):
    """A specialization that this unit names but does not define."""
    origin = instance.template_origin
    if instance.internal_linkage or origin.explicit_inline:
        raise CppDiagnostic("cpp.template-definition",
                            "no other unit can define '" + instance.name + "', and this one has no definition", coord)
    if origin.nonthrowing or origin.noreturn:
        raise CppDiagnostic("cpp.unsupported.exceptions",
                            "a declared contract of an undefined template is not implemented", coord)
    from pcc.frontends.cpp.empty_values import split_parameters
    parameters = [parser._decl("__pcc_cpp_unnamed_" + str(index), dtype, coord)
                  for index, dtype in enumerate(instance.parameters)]
    parameters, _ = split_parameters(parser, parameters, [None] * len(parameters), instance.parameters)
    declaration = parser._decl(instance.c_name, instance.dtype, coord)
    declaration.type = c_ast.FuncDecl(c_ast.ParamList(parameters, coord), declaration.type, coord)
    return declaration


def retain(parser, symbol, parameter_symbols, declaration_scope):
    """Keep the definition; `symbol` is its canonical declaration."""
    from pcc.frontends.cpp.inline_constructors import collect_body
    if symbol.retained_body is not None:
        raise CppDiagnostic("cpp.redefinition", "redefinition of '" + symbol.name + "'", symbol.coord)
    symbol.parameter_symbols = parameter_symbols
    declare(parser, symbol)
    symbol.definition_serial = declaration_serial()
    symbol.definition_scope = declaration_scope
    symbol.retained_body = collect_body(parser)


def bind_type(parser, dtype, bindings):
    """Substitute a signature type, naming the class specializations it needs."""
    from pcc.frontends.cpp.class_templates import specialization
    return substitute(dtype, bindings,
                      lambda symbol, arguments, coord: specialization(parser, symbol, arguments, coord))


def _retained_default(function, parameter, bindings):
    if any(binding is None for binding in bindings[:parameter.index]):
        return None
    return function.bind_default(parameter, bindings[:parameter.index])


def default_argument(function, parameter, bindings):
    """[temp.arg.explicit]/3: an argument that nothing else supplied."""
    if not isinstance(parameter, TypeParameter):
        default = parameter.default_value
        if default is None and parameter.retained_default is not None:
            return _retained_default(function, parameter, bindings)
        if isinstance(default, FunctionArgument) and dependent(default.dtype):
            dtype = function.bind_signature_type(default.dtype, bindings)
            return None if dependent(dtype) else FunctionArgument(dtype, default.name, default.symbol)
        return default
    default = parameter.default_type
    if default is None and parameter.retained_default is not None:
        return _retained_default(function, parameter, bindings)
    if default is None or any(bindings[member.owner.index] is None for member in parameter_members(default)):
        return None
    return function.bind_signature_type(default, bindings)


def _internal_type(dtype):
    """A type that no other unit can name, or whose name is not unique here."""
    dtype = unqualified(dtype)
    while pointer_type(dtype) or isinstance(dtype, ReferenceType):
        dtype = unqualified(dtype.referent if isinstance(dtype, ReferenceType) else dtype.pointee)
    return bool(getattr(dtype, "internal_linkage", False)) or any(
        _internal_type(argument) for argument in getattr(dtype, "template_arguments", ())
        if not isinstance(argument, VALUE_ARGUMENTS))


def require_specialization(parser, selected, coord):
    """Check the concrete signature before the specialization is requested."""
    for dtype in selected.template_arguments:
        if not isinstance(dtype, VALUE_ARGUMENTS) and _internal_type(dtype):
            raise CppDiagnostic("cpp.unsupported.class-linkage",
                                "template arguments with internal or no linkage are not implemented", coord)
    for dtype in (selected.dtype,) + selected.parameters:
        if contains_array(dtype):
            raise CppDiagnostic("cpp.unsupported.array-templates",
                                "array types in template specializations are not implemented", coord)
        from pcc.frontends.cpp.function_pointers import require_object
        require_object(parser, dtype, coord)
        parser._check_extended_value_type(dtype, parser._peek())
        referent = dtype.referent if isinstance(dtype, ReferenceType) else None
        if isinstance(referent, ReferenceType):
            raise CppDiagnostic("cpp.unsupported.references", "reference collapsing is not implemented", coord)
    if not selected.internal_linkage:
        from pcc.backend.definition_linkage import supports_external_odr_function_definitions
        if not supports_external_odr_function_definitions(parser.types.target_triple):
            raise CppDiagnostic("cpp.unsupported.external-odr",
                                "function template instantiations require owned external-ODR definitions", coord)


def _proven_nonthrowing(parser, body):
    """Every call is to a library function, a defaulted constructor with a
    closed body, or a noexcept specialization.

    Each requested noexcept specialization is proven here or fails the unit.
    """
    pending = [body]
    while pending:
        node = pending.pop()
        if isinstance(node, c_ast.FuncCall):
            name = node.name.name if isinstance(node.name, c_ast.ID) else None
            if name not in _NONTHROWING_LIBRARY and name not in parser.nonthrowing_definitions:
                return False
        pending.extend(child for _name, child in node.children())
    return True


def skip_statement(parser):
    """Pass over the tokens of one statement without analyzing it."""
    from pcc.frontends.cpp.jumps import label_ahead
    labeled = label_ahead(parser)
    token = parser.cursor.take()
    if labeled or token.value in ("case", "default", "try", "__asm__", "asm"):
        raise CppDiagnostic("cpp.unsupported.if-constexpr",
                            "this statement cannot be discarded yet", token.coord)
    if token.value in ("if", "for", "while", "switch"):
        parser._accept("constexpr")
        parser._expect("(")
        _skip_nested(parser, ")")
        skip_statement(parser)
        if token.value == "if" and parser._accept("else"):
            skip_statement(parser)
    elif token.value == "do":
        skip_statement(parser)
        parser._expect("while")
        parser._expect("(")
        _skip_nested(parser, ")")
        parser._expect(";")
    elif token.value == "{":
        _skip_nested(parser, "}")
    else:
        while token.value != ";":
            if token.value in _CLOSING:
                _skip_nested(parser, _CLOSING[token.value])
            elif token.kind == "EOF" or token.value in _CLOSING.values():
                raise CppDiagnostic("cpp.unsupported.syntax", "expected ';' in a discarded statement", token.coord)
            token = parser.cursor.take()


_CLOSING = {"(": ")", "[": "]", "{": "}"}


def _skip_nested(parser, closing):
    while True:
        token = parser.cursor.take()
        if token.value == closing:
            return
        if token.value in _CLOSING:
            _skip_nested(parser, _CLOSING[token.value])
        elif token.kind == "EOF" or token.value in _CLOSING.values():
            raise CppDiagnostic("cpp.unsupported.syntax",
                                "unbalanced brackets in a discarded statement", token.coord)


def require_typename(parser, name):
    """[temp.res]/3: a type that is a member of a template parameter needs `typename`."""
    first = parser.scope.lookup(name.parts[0])
    if first is not None and parser.retained_parameters.names.get(name.parts[0]) is first:
        raise CppDiagnostic("cpp.typename-required",
                            f"missing 'typename' before the dependent type '{'::'.join(name.parts)}'", name.coord)


def instantiate_body(parser, instance, request_coord):
    from pcc.frontends.cpp.lifetimes import AutomaticLifetimes
    from pcc.frontends.cpp.parser import CppToken, TokenCursor
    from pcc.frontends.cpp.retained_class_templates import parameter_scope
    origin = instance.template_origin
    scope = parameter_scope(origin.definition_scope, origin.template_parameters, instance.template_arguments)
    body_scope = Scope(scope)
    body_scope.forbidden_redeclarations = frozenset(scope.names)
    parameters, declarations = [], []
    root = origin.definition_scope.global_scope()
    saved = {name: getattr(parser, name) for name in (
        "cursor", "scope", "lifetimes", "language_linkage", "loop_depth", "parsing_template",
        "instantiating_template", "template_function", "default_argument_binding",
        "retained_parameters")}
    horizon = root.definition_horizon
    parser.cursor = TokenCursor(origin.retained_body + (CppToken("EOF", "", origin.coord),))
    parser.scope, parser.lifetimes, parser.language_linkage = scope, AutomaticLifetimes(), None
    parser.loop_depth, parser.parsing_template, parser.instantiating_template = 0, False, False
    parser.template_function = parser.default_argument_binding = None
    parser.retained_parameters = scope
    root.definition_horizon = origin.definition_serial
    try:
        for index, source in enumerate(origin.parameter_symbols):
            # A top-level const is not in the signature, but the body sees it.
            dtype = (instance.parameters[index] if source is None
                     else bind_type(parser, source.dtype, instance.template_arguments))
            if dtype == "void":
                raise CppDiagnostic("cpp.invalid-parameter", "template substitution formed a void parameter",
                                    origin.coord)
            if source is None:
                parameters.append(None)
                declarations.append(parser._decl("__pcc_cpp_unnamed_" + str(index), dtype, origin.coord))
                continue
            symbol = body_scope.declare(Symbol(source.name, "value", source.coord, dtype=dtype,
                                               c_name=parser._local_projection_name(source.name)))
            parameters.append(symbol)
            declarations.append(parser._decl(symbol.c_name, dtype, source.coord))
        from pcc.frontends.cpp.empty_values import split_parameters
        declarations, instance.parameter_objects = split_parameters(parser, declarations, parameters,
                                                                    instance.parameters)
        declaration = parser._decl(instance.c_name, instance.dtype, origin.coord)
        declaration.type = c_ast.FuncDecl(c_ast.ParamList(declarations, origin.coord),
                                          declaration.type, origin.coord)
        instance.explicit_inline = True
        instance.constexpr_function = origin.constexpr_function
        if instance.internal_linkage:
            declaration.storage = ["static"]
        else:
            instance.definition_linkage = declaration.definition_linkage = "external_odr"
        function = parser._bind_function_body(instance, instance.dtype, body_scope, parameters,
                                              declaration, None, None, origin.coord)
        if origin.nonthrowing and not _proven_nonthrowing(parser, function.body):
            raise CppDiagnostic("cpp.unsupported.exceptions",
                                "a noexcept definition requires a body that is proven not to throw", origin.coord)
    except CppDiagnostic as error:
        raise CppDiagnostic(error.code, error.message + " (while instantiating " + instance.c_name
                            + " requested at " + str(request_coord) + ")", error.coord)
    finally:
        root.definition_horizon = horizon
        for name, value in saved.items():
            setattr(parser, name, value)
    return function
