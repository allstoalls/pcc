"""Variable templates that are bound for each specialization.

N4659 [temp]/1, [temp.inst]/6, [basic.start.static]. The tokens of the
definition are kept and bound for each specialization, as function template
bodies are (retained_templates.py), so its type and its initializer can depend
on types, constants, enumerators and functions. A use gives the specialization
its type and its static initializer, which follow the rules of an object at
namespace scope (objects.py). Dynamic initialization stays diagnosed.

Templates at namespace scope that are `static` or in an unnamed namespace belong
here, `template<typename T> static S v[] = {...};`. So does one with external
linkage that is `constexpr`, unless variable_templates.py implements it. A
`constexpr` one is a constant arithmetic or enumeration object, whose
initializer must have a constant value, or a constant class object
(inline_variables.py). One with external linkage is used by
value, like a constexpr member (static_data_members.py), and has an object only
where its address is needed. Its last parameter can be a pack
(variadic_templates.py). Without `inline` it has external linkage all the same
(CWG2387).

`template<> T v<A> = ...;` defines the one specialization for its arguments
([temp.expl.spec]). It has the linkage of the template and a type of its own.
It is `constexpr` only if it says so. A use that comes first is an error.
Partial specializations are those of variable_template_partials.py.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp import floating_constants
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.constants import KNOWN
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Scope, Symbol, declaration_serial
from pcc.frontends.cpp.types import ConstType, ReferenceType, array_type, is_enum_type, qualify_const, unqualified


def _unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.variable-templates", message, coord)


class RetainedVariable:
    """The definition of one variable template."""

    def __init__(self, tokens, scope, parameters, pack):
        self.tokens = tokens
        self.scope = scope
        self.serial = declaration_serial()
        self.parameters, self.coord = tuple(parameters), tokens[0].coord
        self.variadic = pack is not None
        self.pack_name, self.pack_type = pack or (None, None)
        self.expansions = {}  # The tokens for each number of elements.


def _constant_name_ahead(parser, scope):
    """The index of the name in `constexpr T v = ...;` with external linkage, or None."""
    from pcc.frontends.cpp.retained_templates import attribute_end
    if scope.kind != "namespace" or scope.internal_linkage:
        return None
    tokens, index, depth, constexpr = parser.cursor.tokens, parser.cursor.position, 0, False
    while depth or tokens[index].value not in (";", "=", "{", "["):
        value = tokens[index].value
        if value == "__attribute__":
            index = attribute_end(tokens, index)
            continue
        if tokens[index].kind == "EOF" or not depth and value in ("(", "operator", "static", "extern"):
            return None
        constexpr = constexpr or value == "constexpr"
        depth += {"<": 1, ">": -1, ">>": -2}.get(value, 0)
        index += 1
    named = tokens[index - 1].kind == "ID" and tokens[index - 2].value not in (":", "::")
    return index - 1 if constexpr and named and tokens[index].value in ("=", "{") else None


def _constant_ahead(parser, scope, parameters):
    """Whether a constexpr definition with external linkage needs this lane."""
    from pcc.frontends.cpp.function_arguments import lane_parameter
    from pcc.frontends.cpp.retained_templates import attribute_end, names_retained_variable
    from pcc.frontends.cpp.template_defaults import has_default
    from pcc.frontends.cpp.templates import TypeParameter
    index = _constant_name_ahead(parser, scope)
    if index is None:
        return False
    tokens, start = parser.cursor.tokens, parser.cursor.position
    if (all(tokens[at].value != "inline" for at in range(start, index)) or any(map(has_default, parameters))
            or not all(isinstance(parameter, TypeParameter) and not lane_parameter(parameter) for parameter in parameters)):
        return True
    end = index
    while tokens[end].kind != "EOF" and tokens[end].value != ";":
        end += 1
        # The other lane has no pattern for a dependent `typename C<T>::type`.
        if tokens[end].value == "typename" or tokens[end].value == "<" and names_retained_variable(parser, end):
            return True
    with parser.cursor.tentative():
        while parser._peek().value in ("inline", "constexpr", "__attribute__"):
            parser.cursor.position = (attribute_end(tokens, parser.cursor.position)
                                      if parser._peek().value == "__attribute__" else parser.cursor.position + 1)
        try:
            return not parser.types.integral(unqualified(parser._type(check_lowering=False)))
        except CppDiagnostic:
            return True


def _name_ahead(parser, scope):
    """The index of the declared name, or None when this is no variable with internal linkage."""
    from pcc.frontends.cpp.retained_templates import attribute_end
    tokens, index, static = parser.cursor.tokens, parser.cursor.position, False
    while tokens[index].value not in (";", "=", "{", "["):
        value = tokens[index].value
        if value == "__attribute__":
            index = attribute_end(tokens, index)
            continue
        if tokens[index].kind == "EOF" or value in ("(", "operator", "inline", "extern"):
            return None
        static = static or value == "static"
        index += 1
    internal = scope.kind == "namespace" and scope.internal_linkage and tokens[index - 2].value not in (":", "::")
    return index - 1 if static or internal else None


def definition_ahead(parser, member_definition, scope, parameters):
    return member_definition is None and (_name_ahead(parser, scope) is not None
                                          or _constant_ahead(parser, scope, parameters))


def pack_definition_ahead(parser, member_definition, scope):
    """Whether a variable template whose last parameter is a pack follows."""
    return member_definition is None and (_name_ahead(parser, scope) is not None
                                          or _constant_name_ahead(parser, scope) is not None)


def constant_ahead(parser, scope):
    """Whether a constexpr definition with external linkage follows."""
    return _constant_name_ahead(parser, scope) is not None


def check_definition(parser, parameters, scope, define):
    """Bind the constexpr definition ahead with typed operands, or keep its tokens if one has no such form."""
    name = parser.cursor.tokens[_constant_name_ahead(parser, scope)].value
    start, halved, previous = parser.cursor.position, parser.cursor.halved, scope.names.get(name)
    try:
        define()
    except CppDiagnostic as error:
        if not error.code.startswith("cpp.unsupported") or previous is not None:
            raise
        scope.names.pop(name, None)
        parser.cursor.position, parser.cursor.halved = start, halved
        parse_definition(parser, parameters, scope)


def parse_definition(parser, parameters, scope, pack=None):
    """Keep the definition; the cursor is after `template <...>`. `pack` is the name and type of its pack."""
    index = _name_ahead(parser, scope)
    internal = index is not None
    if not internal:
        index = _constant_name_ahead(parser, scope)
    name = parser.cursor.tokens[index]
    if name.kind != "ID":
        _unsupported(name.coord, "this variable template declaration is not implemented")
    if parser.cursor.tokens[index - 1].value in (":", "::"):
        _unsupported(name.coord, "a qualified variable template declaration is not implemented")
    if scope.kind != "namespace":
        _unsupported(name.coord, "static member variable templates are not implemented")
    if any(parameter.name == name.value for parameter in parameters) or pack is not None and pack[0] == name.value:
        raise CppDiagnostic("cpp.template-parameter-shadowing", "variable template shadows a parameter", name.coord)
    symbol = Symbol(name.value, "variable-template", name.coord, dtype=None)
    symbol.template_parameters = tuple(parameters)
    symbol.internal_linkage = internal
    from pcc.frontends.cpp.retained_templates import declare
    declare(parser, symbol)
    scope.declare(symbol)
    tokens, depth = [], 0
    while True:
        token = parser.cursor.take()
        tokens.append(token)
        if token.kind == "EOF":
            raise CppDiagnostic("cpp.unsupported.syntax", "unterminated variable template definition", name.coord)
        depth += {"{": 1, "(": 1, "[": 1, "}": -1, ")": -1, "]": -1}.get(token.value, 0)
        if token.value == ";" and not depth:
            break
    symbol.retained_variable = RetainedVariable(tuple(tokens), scope, parameters, pack)


def retained(symbol):
    return getattr(symbol, "retained_variable", None) is not None


def place_definitions(parser, declarations, first):
    """Put the new definitions before the declaration at `first`, which uses them.

    The records that this declaration defines stay in front: they can be the
    element type of such an array.
    """
    while first < len(declarations) and isinstance(getattr(declarations[first], "type", None),
                                                   (c_ast.Struct, c_ast.Union)):
        first += 1
    declarations[first:first] = parser.variable_definitions
    parser.variable_definitions = []


def parse_use(parser, origin, coord):
    """`v<arguments>`, an lvalue that names one specialization."""
    if parser.parsing_template or parser.template_function is not None or parser.instantiating_template:
        _unsupported(coord, "this template definition cannot use a variable template of this kind")
    if parser._peek().value != "<":
        raise CppDiagnostic("cpp.template-argument-count", "a variable template requires its template arguments", coord)
    from pcc.frontends.cpp.variable_templates import explicit_arguments
    symbol = _specialization(parser, origin, explicit_arguments(parser, origin), coord)
    from pcc.frontends.cpp.static_data_members import constant_value, object_expression
    if not symbol.internal_linkage and not is_class_type(symbol.dtype):
        return constant_value(parser, symbol, coord)
    return object_expression(parser, symbol, coord)


def _arguments(parser, origin, explicit, coord):
    pattern = origin.retained_variable
    if pattern.variadic:
        from pcc.frontends.cpp.variadic_templates import bind_arguments
        return bind_arguments(pattern, explicit,
                              lambda parameters, given: _bind_parameters(parser, origin, parameters, given, coord))
    return _bind_parameters(parser, origin, origin.template_parameters, explicit, coord)


def _bind_parameters(parser, origin, parameters, explicit, coord):
    from pcc.frontends.cpp.retained_templates import default_argument
    from pcc.frontends.cpp.templates import bind_explicit
    if len(explicit) > len(parameters):
        raise CppDiagnostic("cpp.template-argument-count", "too many template arguments", explicit[-1].coord)
    bindings = bind_explicit(parameters, explicit, parser.types, origin.bind_signature_type)
    for parameter in parameters[len(explicit):]:
        bindings[parameter.index] = default_argument(origin, parameter, bindings)
        if bindings[parameter.index] is None:
            raise CppDiagnostic("cpp.template-argument-count",
                                "a variable template requires an argument for '" + parameter.name + "'", coord)
    return tuple(bindings)


def _specialization(parser, origin, explicit, coord):
    arguments = _arguments(parser, origin, explicit, coord)
    entry = parser.instance_registry.get((origin, arguments))
    if entry is None:
        from pcc.frontends.cpp import variable_template_partials
        found = variable_template_partials.value(parser, origin, arguments, coord)
        symbol = _request(parser, origin, arguments, coord)
        if found is None:
            _define(parser, origin, symbol, arguments, coord)
        else:
            declaration = variable_template_partials.define(parser, symbol, found, coord)
            if declaration is not None:
                parser.variable_definitions.append(declaration)
    else:
        symbol = entry.value
    if not symbol.defined:
        _unsupported(coord, "a variable template specialization that its own definition names is not implemented")
    return symbol


def specialize(parser, origin, name, dtype, constexpr):
    """`v<arguments> = initializer;` after `template<> T`."""
    if not retained(origin):
        _unsupported(name.coord, "explicit specializations of this variable template are not implemented")
    if parser._peek().value != "<":
        raise CppDiagnostic("cpp.template-argument-count",
                            "an explicit specialization of a variable template names its arguments", name.coord)
    from pcc.frontends.cpp.variable_templates import explicit_arguments
    arguments = _arguments(parser, origin, explicit_arguments(parser, origin), name.coord)
    if parser._peek().value not in ("=", "{", ";"):
        _unsupported(parser._peek().coord, "this explicit specialization is not implemented")
    entry = parser.instance_registry.get((origin, arguments))
    if entry is not None:
        if getattr(entry.context, "explicit", False):
            raise CppDiagnostic("cpp.redefinition", "redefinition of '" + origin.name + "'", name.coord)
        raise CppDiagnostic("cpp.specialization-after-instantiation",
                            "this explicit specialization of '" + origin.name + "' follows a use of it", name.coord)
    symbol = _request(parser, origin, arguments, name.coord)
    parser.instance_registry.get((origin, arguments)).context.explicit = True
    parsing, parser.parsing_template = parser.parsing_template, False
    try:
        declaration = _object(parser, symbol, dtype, constexpr, name.coord)
        parser._expect(";")
    finally:
        parser.parsing_template = parsing
    return declaration


def _request(parser, origin, arguments, coord):
    """The registered, still undefined, specialization for these arguments."""
    from pcc.frontends.cpp.variable_templates import VariableTemplateInstance, mangle_variable
    symbol = Symbol(origin.name, "value", coord, c_name=mangle_variable(origin, arguments), dtype=None)
    symbol.namespace_object, symbol.internal_linkage = True, origin.internal_linkage
    symbol.owner = origin.owner
    symbol.template_origin, symbol.template_arguments = origin, arguments
    parser.instance_registry.request((origin, arguments), symbol, VariableTemplateInstance(None, symbol, arguments))
    return symbol


def _define(parser, origin, symbol, arguments, request_coord):
    from pcc.frontends.cpp.retained_class_templates import enter, leave, parameter_scope
    from pcc.frontends.cpp.variadic_templates import bind_pack
    pattern = origin.retained_variable
    parameters = parameter_scope(pattern.scope, origin.template_parameters, arguments)
    tokens = bind_pack(parser, parameters, pattern, arguments, pattern.tokens, pattern.serial, "variable")
    saved = enter(parser, tokens, Scope(parameters), parameters, pattern.serial)
    try:
        declaration = _bind(parser, symbol)
    except CppDiagnostic as error:
        raise CppDiagnostic(error.code, error.message + " (while instantiating " + symbol.c_name
                            + " requested at " + str(request_coord) + ")", error.coord)
    finally:
        leave(parser, saved)
    if declaration is not None:
        parser.variable_definitions.append(declaration)


def _bind(parser, symbol):
    constexpr = False
    while parser._peek().value in ("static", "constexpr", "inline", "__attribute__"):
        if parser._peek().value == "__attribute__":
            parser._inert_attribute()
        elif parser.cursor.take().value == "constexpr":
            constexpr = True
    storage = []
    dtype = parser._type(check_lowering=False, storage_specifiers=storage)
    name, dtype = parser._declarator(dtype, allow_class_element=True)
    declaration = _object(parser, symbol, dtype, constexpr, name.coord)
    if parser._peek().value != ";":
        _unsupported(parser._peek().coord, "this variable template declaration is not implemented")
    return declaration


def _object(parser, symbol, dtype, constexpr, coord):
    """The definition of one specialization, with the cursor at its initializer.

    A constant with external linkage has none here: its uses decide whether it needs an object.
    """
    from pcc.frontends.cpp.objects import array_initializer, check_static_array, static_initializer, zero_initializer
    if isinstance(dtype, ReferenceType):
        raise CppDiagnostic("cpp.unsupported.references",
                            "namespace reference objects require lifetime semantics", coord)
    if is_class_type(dtype):
        if not constexpr:
            raise CppDiagnostic("cpp.unsupported.static-class-lifetime",
                                "namespace class objects require lifetime/static initialization semantics", coord)
        from pcc.frontends.cpp.inline_variables import constant_object
        symbol.dtype, symbol.object_declaration = qualify_const(dtype), None
        symbol.inline_object = constant_object(parser, symbol, symbol.dtype, coord)
        symbol.constexpr_object = symbol.defined = symbol.initialization_complete = True
        return None
    has_initializer = parser._peek().value in ("=", "{")
    if constexpr:
        # [dcl.constexpr]/1,9: implicitly const, with a constant value.
        if not has_initializer:
            raise CppDiagnostic("cpp.invalid-constexpr-object", "a constexpr object requires an initializer", coord)
        dtype = qualify_const(dtype)
        if (not parser.types.integral(unqualified(dtype)) and not is_enum_type(dtype)
                and floating_constants.width(dtype, parser.types) is None):
            raise CppDiagnostic("cpp.unsupported.constexpr-objects",
                                "constexpr objects are implemented for arithmetic and enumeration types only", coord)
    proof = None
    if array_type(dtype):
        check_static_array(parser, dtype, has_initializer, coord)
        initializer, dtype = array_initializer(parser, dtype, has_initializer, coord)
    else:
        parser._check_object_type(dtype, coord)
        if has_initializer:
            initializer, proof = static_initializer(parser, dtype, coord)
        else:
            initializer = zero_initializer(parser, dtype, coord)
    symbol.dtype = dtype
    if isinstance(dtype, ConstType) and proof is not None:
        symbol.constant_fact = proof
    symbol.constexpr_object = constexpr
    symbol.defined = symbol.initialization_complete = True
    if not symbol.internal_linkage:
        if not constexpr:
            _unsupported(coord, "a specialization with external linkage must be constexpr here")
        if symbol.constant_fact is None or symbol.constant_fact.status not in (KNOWN, floating_constants.FLOATING):
            _unsupported(coord, "the value of this constexpr variable is not computed here")
        symbol.constexpr_variable, symbol.object_declaration = True, None
        return None
    declaration = parser._decl(symbol.c_name, dtype, coord, initializer)
    declaration.storage = ["static"]
    return declaration
