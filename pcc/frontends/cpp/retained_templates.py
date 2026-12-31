"""Function templates whose bodies are checked when they are instantiated.

N4659 [temp.inst], [temp.res], [temp.dep.candidate], [temp.param]/9. The
typed Pattern lane of templates.py binds a template body once, at its
definition. This lane keeps the body's tokens and binds them for each
specialization, with the template parameters declared as the concrete types
and constants. It owns the forms that the Pattern lane has no rules for:
`inline`, `static` and `constexpr` definitions, default template arguments,
pointer parameters, unnamed parameters and reference parameters other than `T &`, and bodies with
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

A template of the Pattern lane keeps its tokens too. A call with a class, an
enumeration, a function or an array, or with a pointer to one, moves it here
(`bind_tokens`). From then on every specialization of a kept template that is
still to be bound comes from the tokens, because a Pattern cannot call one of
this lane.
"""
from pcc.frontends.cpp.alias_templates import names_alias
from pcc.frontends.cpp.closures import introducer_ahead
from pcc.frontends.cpp.declarators import groups_function
from pcc.frontends.cpp.deduced_results import bind_template
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.elaborated_types import CLASS_KEYS
from pcc.frontends.cpp.function_arguments import lane_parameter
from pcc.frontends.cpp.function_names import NAMES as FUNCTION_NAMES
from pcc.frontends.cpp.function_pointers import pointer_to_function
from pcc.frontends.cpp.range_loops import ahead as range_ahead
from pcc.frontends.cpp.sema import Scope, Symbol, retained_serial
from pcc.frontends.cpp.template_defaults import has_default
from pcc.frontends.cpp.templates import (
    VALUE_ARGUMENTS, FunctionArgument, TypeParameter, dependent, parameter_members, substitute,
)
from pcc.frontends.cpp.types import (
    TYPE_WORDS, ReferenceType, array_type, contains_array, contains_function, is_enum_type, function_type, pointer_type,
    unqualified,
)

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


def _deduces_retained_template(parser, tokens, index):
    """Whether `f(` at `index` calls an overloaded template of this lane that takes a reference.

    A Pattern has no rule that deduces the arguments of such a call when it is replayed.
    """
    if tokens[index].kind != "ID" or tokens[index + 1].value != "(" or tokens[index - 1].value in (
            ".", "->", ":", "::"):
        return False
    symbol = parser.scope.lookup(tokens[index].value)
    if symbol is None or symbol.kind != "function" or not any(
            candidate.bind_signature_type for candidate in symbol.overloads):
        return False
    if any(candidate.pack_template is not None for candidate in symbol.overloads):
        return True
    referents = [dtype.referent for candidate in symbol.overloads for dtype in candidate.parameters
                 if isinstance(dtype, ReferenceType)]
    return bool(referents) and (len(symbol.overloads) > 1
                                or not all(isinstance(dtype, TypeParameter) for dtype in referents))


def _names_dependent_alias(parser, tokens, index, names):
    """Whether the `<` at `index` follows an alias template, with a parameter among its arguments."""
    if tokens[index - 2].value in (".", "->", ":", "::") or not names_alias(parser, tokens[index - 1]):
        return False
    depth = 0
    while tokens[index].kind != "EOF" and tokens[index].value not in (";", "{", "}"):
        depth += {"<": 1, ">": -1, ">>": -2}.get(tokens[index].value, 0)
        if depth <= 0:
            return False
        if tokens[index].value in names:
            return True
        index += 1
    return False


def _names_class_template(parser, index):
    """Whether the `<` at `index` follows the name of a class template."""
    from pcc.frontends.cpp.template_defaults import named_symbol
    symbol = named_symbol(parser, index - 1)
    return symbol is not None and symbol.kind == "class-template"


def deduces_class(parser, tokens, index):
    """Whether the name at `index` is that of a class template whose arguments an initializer gives."""
    from pcc.frontends.cpp.template_defaults import named_symbol
    if (tokens[index].kind != "ID" or tokens[index - 1].value in (".", "->")
            or tokens[index + 1].kind != "ID" and tokens[index + 1].value not in ("(", "{")):
        return False
    symbol = named_symbol(parser, index)
    return symbol is not None and symbol.kind == "class-template"


def names_retained_variable(parser, index):
    """Whether the `<` at `index` follows a variable template that keeps its tokens."""
    from pcc.frontends.cpp.template_defaults import named_symbol
    symbol = named_symbol(parser, index - 1)
    return symbol is not None and getattr(symbol, "retained_variable", None) is not None


def _names_static_member(parser, tokens, index):
    """Whether the name at `index` is that of a static data member, which a replayed Pattern only reads as a constant."""
    if tokens[index].kind != "ID" or tokens[index - 1].value in (".", "->"):
        return False
    from pcc.frontends.cpp.template_defaults import named_symbol
    qualified = tokens[index - 1].value in (":", "::")
    if not qualified and parser.scope.lookup(tokens[index].value) is None:
        return False
    try:
        symbol = named_symbol(parser, index)
    except CppDiagnostic:  # A dependent qualifier names nothing yet.
        return False
    return (getattr(symbol, "static_data_member", False) and symbol.constant_fact is None
            and symbol.kind == "value")


def _qualifies_with_alias(tokens, index):
    """Whether the body qualifies a name with the alias that it declares at `index`."""
    from pcc.frontends.cpp.pack_expansion import alias_declaration
    alias, _dtype = alias_declaration(tokens, index)
    depth = 0
    while alias is not None and depth >= 0 and tokens[index].kind != "EOF":
        depth += {"{": 1, "}": -1}.get(tokens[index].value, 0)
        if tokens[index].value == alias and tokens[index + 1].value in (":", "::") and (
                tokens[index + 1].value == "::" or tokens[index + 2].value == ":"):
            return True
        index += 1
    return False


def _body_needs_instantiation(parser, tokens, index, names):
    """Whether the body at `index` uses a form that only this lane binds."""
    from pcc.frontends.cpp.condition_declarations import ahead as condition_declaration_ahead
    depth = 0
    while tokens[index].kind != "EOF":
        value, following = tokens[index].value, tokens[index + 1].value
        depth += {"{": 1, "}": -1}.get(value, 0)
        if not depth:
            return False
        if (value in CLASS_KEYS or value in ("typename", "goto", "static_cast", "reinterpret_cast", "const_cast", "alignas", "template",
                      "auto", "try", "throw", "noexcept", "volatile", "static_assert", "<=>", "static", "thread_local",
                      "asm", "__asm__", "__asm", "nullptr")
                or value == "constexpr" and tokens[index - 1].value != "if"):
            return True
        if condition_declaration_ahead(tokens, index) or deduces_class(parser, tokens, index):
            return True
        if value in ("using", "typedef") and _qualifies_with_alias(tokens, index) or _names_static_member(
                parser, tokens, index):
            return True
        if (value == "for" and following == "(" and range_ahead(tokens, index + 2) is not None
                or value == "[" and introducer_ahead(tokens, index)):
            return True
        if value.startswith("__builtin_") or value in FUNCTION_NAMES or value in names and (
                following == "{" or tokens[index + 1].kind == "ID" and tokens[index + 2].value == "{"):
            return True
        if value == "," and tokens[index + 1].kind == "ID" and tokens[index + 2].value == "{":  # `T x = a, y{b};`
            return True
        if value in ("&", "&&") and tokens[index + 1].kind == "ID" and tokens[index + 2].value == "=":  # `T &x = a;`
            return True
        if following == "(" and _deduces_retained_template(parser, tokens, index):
            return True
        if value == "<" and (_calls_retained_template(parser, tokens, index, names)
                             or names_retained_variable(parser, index)
                             or _names_class_template(parser, index)
                             or _names_dependent_alias(parser, tokens, index, names)):
            return True
        if value in names and (following in (":", "::") and tokens[index + 2].value in (":", "::")
                               or following == "*" or tokens[index - 1].value == "const" and following != ")"):
            return True
        if value == "[" and tokens[index - 1].kind == "ID" and _names_type(parser, tokens[index - 2], names):
            return True  # An array of block scope.
        if value == "[" and _names_class_object(parser, tokens, index - 1):
            return True  # An `operator[]`.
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


def _names_type(parser, token, names):
    """Whether this token ends the type of a declaration: `int`, `T` or the name of a type."""
    if token.value in names or token.value in TYPE_WORDS:
        return True
    symbol = parser.scope.lookup(token.value) if token.kind == "ID" else None
    return symbol is not None and symbol.kind == "type"


def _names_class_object(parser, tokens, index):
    """Whether the token is the name of a declared object or data member of class type."""
    from pcc.frontends.cpp.classes import is_class_type
    if tokens[index].kind != "ID" or tokens[index - 1].value in (".", "->", ":", "::"):
        return False
    symbol = parser.scope.lookup(tokens[index].value)
    dtype = getattr(symbol, "dtype", None)
    if symbol is None or symbol.kind == "type" or dtype is None:
        return False
    return is_class_type(dtype.referent if isinstance(dtype, ReferenceType) else dtype)


_SIGNATURES = frozenset(("reference", "pointer", "*", "typename", "class value", "operator", "const value",
                         "default argument", "redeclaration", "array argument", "noexcept", "callback", "ellipsis",
                         "enumeration"))


def _names_class(parser, index):
    """Whether the parameter that starts at `index` names a class."""
    from pcc.frontends.cpp.classes import is_class_type
    symbol = _named_type(parser, index)
    return symbol is not None and (symbol.kind == "class-template"
                                   or symbol.kind == "type" and is_class_type(symbol.dtype))


def _names_enumeration(parser, index):
    """Whether the type that starts at `index` is an enumeration."""
    symbol = _named_type(parser, index)
    return symbol is not None and symbol.kind == "type" and is_enum_type(symbol.dtype)


def _names_callback(parser, index):
    """Whether the type that starts at `index` is an alias of a function or a pointer to one."""
    symbol = _named_type(parser, index)
    return symbol is not None and symbol.kind == "type" and contains_function(symbol.dtype)


def _named_type(parser, index):
    """The type or class template that the declaration at `index` starts with, unless it is a template parameter."""
    from pcc.frontends.cpp.parser import _KEYWORDS
    tokens = parser.cursor.tokens
    while tokens[index].value in ("const", "enum", *CLASS_KEYS):
        index += 1
    token = tokens[index]
    if token.value in _KEYWORDS or token.kind != "ID" and token.value not in (":", "::"):
        return None
    if token.kind == "ID":
        first = parser.scope.lookup(token.value)
        if first is not None and first.kind in ("template-type", "template-value"):
            return None
    scope = parser.scope
    deferred = getattr(scope, "deferred_member_access", None)
    scope.deferred_member_access = []  # Only the declaration itself tells which class or function names the member.
    try:
        with parser.cursor.tentative():
            parser.cursor.position = index
            return parser._type_symbol()
    finally:
        scope.deferred_member_access = deferred


def _type_end(tokens, index):
    """The token after the class name at `index` and its template arguments."""
    depth = 0
    while tokens[index].value in CLASS_KEYS:
        index += 1
    while depth or tokens[index].kind == "ID" or tokens[index].value in ("::", ":", "<"):
        depth += {"<": 1, ">": -1, "(": 1, ")": -1, ">>": -2}.get(tokens[index].value, 0)
        if tokens[index].kind == "ID" and tokens[index + 1].kind == "ID" and tokens[index].value != "const" and not depth:
            return tokens[index + 1]
        index += 1
    return tokens[index]


def class_result_ahead(parser, index):
    """Whether the declaration at `index` starts with the name of a class and that of a function."""
    tokens = parser.cursor.tokens
    while tokens[index].value in ("static", "inline", "constexpr", "const", *CLASS_KEYS):
        index += 1
    if not _names_class(parser, index):
        return False
    while tokens[index].kind == "ID" and tokens[index + 1].value == ":" and tokens[index + 2].value == ":":
        index += 3
    return tokens[index].kind == "ID" and tokens[index + 1].kind == "ID" and tokens[index + 2].value == "("


def _signature_ahead(parser, parameters):
    """Where the declarator of this function template ends, and what it contains. None if it names a member."""
    index, specifiers, opening = declarator_ahead(parser, parameters)
    named_member = specifiers is not None and "operator" not in specifiers and (
        parser.cursor.tokens[opening - 2].value in (":", "::"))
    return index, None if named_member else specifiers


def declarator_ahead(parser, parameters):
    """The same for any function template, with the place of the `(` before its parameters."""
    from pcc.frontends.cpp.operators import name_end
    from pcc.frontends.cpp.retained_types import ahead as retained_type_ahead, arguments_end
    from pcc.frontends.cpp.template_defaults import named_symbol, names_template
    names = _type_names(parameters)
    tokens, index = parser.cursor.tokens, parser.cursor.position
    specifiers, depth, opening, closed, grouped, named_at = set(), 0, None, False, False, None
    if class_result_ahead(parser, index):
        specifiers.update(("class value", "class result"))
    result = index
    while tokens[result].value in ("static", "inline", "constexpr"):
        result += 1
    if _names_callback(parser, result):
        specifiers.add("callback")
    if tokens[result].value in names:
        specifiers.add("parameter result")
    if _names_enumeration(parser, result):
        specifiers.add("enumeration")
    list_end = index  # Parentheses in the template arguments of the result type are not the declarator's.
    while True:
        value = tokens[index].value
        if value == "__attribute__" and not depth:
            index = attribute_end(tokens, index)
            continue
        if tokens[index].kind == "EOF" or not depth and value in (";", "{"):
            break
        if value == "decltype":
            specifiers.add("typename")
            if opening is None:  # Its parentheses are not the declarator's.
                index = attribute_end(tokens, index)
                continue
        if value == "<" and opening is None and index >= list_end and names_template(parser, index - 1):
            list_end = arguments_end(parser, index, parameters)
            named = named_symbol(parser, index - 1)
            if tokens[list_end].kind == "ID" and named is not None and named.kind == "class-template":
                specifiers.update(("class value", "class result"))
        if value == "[" and (index < list_end or depth and not closed
                             and "[" not in (tokens[index - 1].value, tokens[index + 1].value)):  # no attribute
            specifiers.add("array argument")
        elif index < list_end:
            specifiers.add(value)
        elif value == "(":
            if not depth and opening is None:
                named_at, index = _parenthesized_name(tokens, index)
                if groups_function(tokens, index):  # `(*name(A))(B)`: the group is not the clause.
                    specifiers.add("callback")
                    while tokens[index + 1].value != "(" or tokens[index].kind != "ID":
                        index += 1
                    grouped, index = True, index + 1
                opening = index
            depth += 1
        elif value == ")":
            if depth == 1 and not closed and _unnamed(tokens, index, names):
                specifiers.add("unnamed parameter")
            depth -= 1
            closed = closed or not depth
            if grouped and not depth:
                while tokens[index + 1].value not in ("{", ";", ":") and tokens[index + 1].kind != "EOF":
                    index += 1
        elif value == "operator" and opening is None and not depth:
            index = name_end(tokens, index)
            if tokens[index].value != "(":
                return index, None, None  # an allocation or conversion function
            specifiers.add(value)
            opening, depth = index, 1
        elif opening is None and value == "=" and not depth:
            return index, None, None  # the initializer of a variable
        elif opening is None:
            specifiers.add(value)
        elif value == "&" and tokens[index - 1].value in names and tokens[index - 2].value != "const":
            specifiers.add("parameter reference")
        elif value in ("&", "&&"):
            specifiers.add("reference")
            if value == "&&" and tokens[index - 1].value in names:
                specifiers.add("forwarding reference")
            if tokens[index - 1].value == "(" and depth > 1:
                specifiers.add("array reference")
        elif value == "noexcept" and closed and not depth:
            specifiers.add("noexcept")
        elif value == "*":
            specifiers.add("pointer")
        elif value == "const" and depth == 1 and tokens[index + 1].value in names:
            specifiers.add("const value")
        elif value == "=" and depth == 1:
            specifiers.add("default argument")
        elif value == "..." and depth == 1 and tokens[index - 1].value in (",", "("):
            specifiers.add("ellipsis")
        elif value == "," and depth == 1 and not closed and _unnamed(tokens, index, names):
            specifiers.add("unnamed parameter")
        if value in ("typename", "auto", *CLASS_KEYS) or tokens[index + 1].value == "<" and (
                names_alias(parser, tokens[index]) or retained_type_ahead(parser, index, parameters)):
            specifiers.add("typename")
        if depth == 1 and not closed and value in ("(", ","):
            if _names_class(parser, index + 1):
                specifiers.add("class value")
                if not _type_end(tokens, index + 1).value in ("&", "&&", "*"):
                    specifiers.add("class object")
            elif _names_callback(parser, index + 1):
                specifiers.add("callback")
            elif _names_enumeration(parser, index + 1):
                specifiers.add("enumeration")
        if depth > 1 and value == "(" and tokens[index + 1].value == "*" and not closed:
            specifiers.add("callback")
        index += 1
    if opening is None or "[" in specifiers or "operator" not in specifiers and tokens[
            opening - 1 if named_at is None else named_at].kind != "ID":
        return index, None, None
    if _declared_here(parser, tokens[opening - 1 if named_at is None else named_at].value, parameters):
        specifiers.add("redeclaration")
    return index, specifiers, opening


def _parenthesized_name(tokens, index):
    """Where the name of `(name)(A)` is, and the `(` of its parameters; (None, index) for any other declarator."""
    end = index
    while tokens[end].value == "(":
        end += 1
    opened = end - index
    while tokens[end].kind == "ID" or tokens[end].value in (":", "::"):
        end += 1
    name = end - 1
    while tokens[end].value == ")" and opened:
        end, opened = end + 1, opened - 1
    return (None, index) if opened or tokens[name].kind != "ID" or tokens[end].value != "(" else (name, end)


def _unnamed(tokens, end, names):
    """Whether the function parameter that ends before `end` is only a type."""
    last, before = tokens[end - 1], tokens[end - 2].value
    if last.value in ("*", "&", "&&", ">") or last.value in names:
        return True
    if last.value in TYPE_WORDS:
        return last.value != "void" or before != "("
    return last.kind == "ID" and before in ("(", ",", "const")


def _declared_here(parser, name, parameters):
    """Whether a template of this lane with this name has no definition yet.

    Its definition can lack what put the declaration into this lane, because
    it does not repeat the default arguments.
    """
    namespace = parser.scope.namespace()
    symbol = parser.scope.names.get(name) or parser.scope.parent and parser.scope.parent.names.get(name)
    candidates = [candidate for candidate in namespace.hidden_functions if candidate.name == name]
    if symbol and symbol.kind == "function":
        candidates += symbol.overloads
    return any([candidate.bind_signature_type is not None and candidate.retained_body is None
                and len(candidate.template_parameters) == len(parameters) for candidate in candidates])


def _type_names(parameters):
    return {parameter.name for parameter in parameters if isinstance(parameter, TypeParameter) and parameter.name}


def definition_ahead(parser, parameters):
    """Whether this function template definition belongs to this lane."""
    index, specifiers = _signature_ahead(parser, parameters)
    if specifiers is None or parser.cursor.tokens[index].value != "{":
        return False
    return (bool(specifiers & (_SIGNATURES | {"inline", "static", "constexpr", "&", "&&", "unnamed parameter"}))
            or any(map(has_default, parameters)) or any(map(lane_parameter, parameters))
            or _calls_parameter(parser, index, _type_names(parameters)) or body_ahead(parser, index, parameters))


def _calls_parameter(parser, body, names):
    """Whether the body that starts at `body` calls a parameter whose type is a template parameter, or names a member of it."""
    tokens, called = parser.cursor.tokens, set()
    for index in range(parser.cursor.position, body):
        before = index - 1
        while tokens[before].value in ("&", "&&", "const"):
            before -= 1
        if tokens[index].kind == "ID" and tokens[before].value in names:
            called.add(tokens[index].value)
    index, depth = body, 0
    while called and tokens[index].kind != "EOF":
        depth += {"{": 1, "}": -1}.get(tokens[index].value, 0)
        if not depth:
            return False
        if (tokens[index].value in called and tokens[index + 1].value in ("(", ".", "->")
                and tokens[index - 1].value not in (".", "->", ":", "::")):
            return True
        index += 1
    return False


def body_ahead(parser, index, parameters):
    """Whether the function body at `index` uses a form that only this lane binds."""
    return _body_needs_instantiation(parser, parser.cursor.tokens, index, _type_names(parameters))


def declaration_ahead(parser, parameters):
    """Whether this is a declaration that only this lane can define."""
    index, specifiers = _signature_ahead(parser, parameters)
    return (specifiers is not None and parser.cursor.tokens[index].value == ";"
            and (bool(specifiers & (_SIGNATURES | {"constexpr", "parameter reference", "parameter result"}))
                 or any(map(has_default, parameters)) or any(map(lane_parameter, parameters))))


def require_parameter_lane(parser, parameters, member_definition, coord):
    """Only this lane binds a parameter of enumeration, pointer or dependent type."""
    from pcc.frontends.cpp.retained_member_templates import outside_ahead
    if member_definition is None and any(map(lane_parameter, parameters)) and not (
            definition_ahead(parser, parameters) or declaration_ahead(parser, parameters)
            or outside_ahead(parser, parameters)):
        raise CppDiagnostic("cpp.unsupported.enum-templates",
                            "this non-type template parameter is not implemented in this declaration", coord)


def concrete_callbacks(types):
    """Whether this lane can bind the pointers to functions in these types."""
    for dtype in types:
        dtype = unqualified(dtype)
        while pointer_type(dtype) or isinstance(dtype, ReferenceType):
            dtype = unqualified(dtype.referent if isinstance(dtype, ReferenceType) else dtype.pointee)
        if contains_array(dtype) and contains_function(dtype):
            return False
        if function_type(dtype) and any(map(contains_function, (dtype.result,) + dtype.parameters)):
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
    from pcc.frontends.cpp.empty_values import split_parameters
    parameters = [parser._decl("__pcc_cpp_unnamed_" + str(index), dtype, coord)
                  for index, dtype in enumerate(instance.parameters)]
    parameters, _ = split_parameters(parser, parameters, [None] * len(parameters), instance.parameters)
    if getattr(instance, "class_owner", None) is not None and not instance.method_static:
        from pcc.frontends.cpp.members import object_pointer_type
        parameters.insert(0, parser._decl("this", object_pointer_type(instance), coord))
    from pcc.frontends.cpp.class_result_declarations import specialized_declaration
    return specialized_declaration(parser, instance, parameters, coord)


def retain(parser, symbol, parameter_symbols, declaration_scope):
    """Keep the definition; `symbol` is its canonical declaration."""
    from pcc.frontends.cpp.inline_constructors import collect_body
    if symbol.retained_body is not None:
        raise CppDiagnostic("cpp.redefinition", "redefinition of '" + symbol.name + "'", symbol.coord)
    symbol.parameter_symbols = parameter_symbols
    declare(parser, symbol)
    symbol.definition_serial = retained_serial(declaration_scope)
    symbol.definition_scope = declaration_scope
    symbol.retained_body = collect_body(parser)
    bind_template(parser, symbol)


def bind_pattern(parser, symbol, parameter_symbols, declaration_scope):
    """Bind the body that starts here to a typed Pattern, and keep its tokens for bind_tokens."""
    start, serial = parser.cursor.position, retained_serial(declaration_scope)
    depth, switches = parser.loop_depth, len(parser.switch_contexts)
    symbol.parameter_symbols = parameter_symbols
    try:
        symbol.pattern = parser._block(new_scope=False)
    except CppDiagnostic as error:
        # A Pattern has no rules for this form. The tokens can still give each specialization.
        if not error.code.startswith("cpp.unsupported."):
            raise
        parser.cursor.position, parser.loop_depth = start, depth
        del parser.switch_contexts[switches:]
        symbol.definition_parameters, symbol.scalar_reference_template = symbol.template_parameters, False
        retain(parser, symbol, parameter_symbols, declaration_scope)
        parser.templates_bind_tokens = True
        return
    symbol.kept_definition = (tuple(parser.cursor.tokens[start:parser.cursor.position]), serial, declaration_scope,
                              symbol.template_parameters)


def bind_tokens(parser, symbol):
    """Move a function template of a namespace from the Pattern lane to this one."""
    if symbol.bind_signature_type is not None or symbol.template_origin is not None:
        return
    declare(parser, symbol)
    symbol.scalar_reference_template = False
    if symbol.kept_definition is not None:
        (symbol.retained_body, symbol.definition_serial, symbol.definition_scope,
         symbol.definition_parameters) = symbol.kept_definition
    parser.templates_bind_tokens = True


def selects_lanes(parser):
    """Whether calls here have concrete arguments, which can move a template to this lane."""
    return (parser.template_function is None and not parser.instantiating_template
            and getattr(parser, "class_template_method", None) is None)


def _beyond_overloads(parser, templates, argument):
    """Whether Patterns have no rules for this argument of a call that can choose between templates.

    They bind a pointer only to one `T`, and a reference parameter only to a mutable arithmetic object.
    """
    dtype = argument.dtype
    if any([candidate.scalar_reference_template for candidate in templates]) and (
            len(templates) > 1 or dtype != unqualified(dtype) or is_enum_type(dtype)
            or not parser.types.arithmetic_operand(dtype)):
        return True
    return dtype == "nullptr" or pointer_type(dtype) and (len(templates) > 1 or any(
        [not isinstance(formal, TypeParameter) for formal in templates[0].parameters]))


def select_lane(parser, templates, arguments, explicit_arguments):
    """Move the templates that a call with these arguments needs in this lane."""
    from pcc.frontends.cpp.member_templates import beyond_patterns
    if not selects_lanes(parser):
        return
    explicit = [argument.value for argument in explicit_arguments or () if argument.kind == "type"]
    if (any([beyond_patterns(argument.dtype) or _beyond_overloads(parser, templates, argument) for argument in arguments])
            or any([not parser.types.arithmetic_operand(argument) or argument != unqualified(argument)
                    or beyond_patterns(argument) for argument in explicit if argument != "void"])):
        for candidate in templates:
            if candidate.template_parameters and getattr(candidate, "class_owner", None) is None:
                bind_tokens(parser, candidate)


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


def require_specialization(parser, selected, coord):
    """Check the concrete signature before the specialization is requested."""
    from pcc.frontends.cpp.class_template_members import has_tu_local_type
    types = tuple(dtype for dtype in selected.template_arguments if not isinstance(dtype, VALUE_ARGUMENTS))
    if has_tu_local_type(types):
        # No other unit can name this specialization.
        selected.internal_linkage = True
    for dtype in (selected.dtype,) + selected.parameters:
        if array_type(dtype):
            raise CppDiagnostic("cpp.unsupported.array-templates",
                                "array parameters in template specializations are not implemented", coord)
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


def skip_statement(parser):
    """Pass over the tokens of one statement without analyzing it."""
    from pcc.frontends.cpp.jumps import label_ahead
    labeled = label_ahead(parser)
    token = parser.cursor.take()
    if labeled or token.value in ("case", "default", "try"):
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
    if instance.bound_definition is not None:
        return instance.bound_definition
    from pcc.frontends.cpp.lifetimes import AutomaticLifetimes
    from pcc.frontends.cpp.parser import CppToken, TokenCursor
    from pcc.frontends.cpp.retained_class_templates import parameter_scope
    origin = instance.template_origin
    scope = parameter_scope(origin.definition_scope, origin.body_parameters, instance.template_arguments)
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
        from pcc.frontends.cpp.class_result_declarations import specialized_declaration
        declaration = specialized_declaration(parser, instance, declarations, origin.coord)
        instance.explicit_inline = True
        instance.constexpr_function = origin.constexpr_function
        if instance.internal_linkage:
            declaration.storage = ["static"]
        else:
            instance.definition_linkage = declaration.definition_linkage = "external_odr"
        function = parser._bind_function_body(instance, instance.dtype, body_scope, parameters,
                                              declaration, None, None, origin.coord)
    except CppDiagnostic as error:
        raise CppDiagnostic(error.code, error.message + " (while instantiating " + instance.c_name
                            + " requested at " + str(request_coord) + ")", error.coord)
    finally:
        root.definition_horizon = horizon
        for name, value in saved.items():
            setattr(parser, name, value)
    return function
