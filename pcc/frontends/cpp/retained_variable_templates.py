"""Variable templates with internal linkage: `template<typename T> static S v[] = {...};`.

N4659 [temp]/1, [temp.inst]/6, [basic.start.static]. The tokens of the
definition are kept and bound for each specialization, as function template
bodies are (retained_templates.py), so its type and its initializer can depend
on types, constants, enumerators and functions. A use gives the specialization
its type and its static initializer, which follow the rules of an object at
namespace scope (objects.py). Dynamic initialization stays diagnosed.

Only templates at namespace scope that are `static` or in an unnamed namespace
belong here. One with external linkage needs a weak definition, which Mach-O
objects do not have here. A `constexpr` one is a constant arithmetic or
enumeration object, and its initializer must have a constant value.

`template<> T v<A> = ...;` defines the one specialization for its arguments
([temp.expl.spec]). It has the linkage of the template and a type of its own.
It is `constexpr` only if it says so. A use that comes first is an error.
Partial specializations are explicit gaps.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp import floating_constants
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Scope, Symbol, declaration_serial
from pcc.frontends.cpp.types import ConstType, ReferenceType, array_type, is_enum_type, qualify_const, unqualified


def _unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.variable-templates", message, coord)


class RetainedVariable:
    """The definition of one variable template."""

    def __init__(self, tokens, scope):
        self.tokens = tokens
        self.scope = scope
        self.serial = declaration_serial()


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


def definition_ahead(parser, member_definition, scope):
    return member_definition is None and _name_ahead(parser, scope) is not None


def parse_definition(parser, parameters, scope):
    """Keep the definition; the cursor is after `template <...>`."""
    index = _name_ahead(parser, scope)
    name = parser.cursor.tokens[index]
    if name.kind != "ID":
        _unsupported(name.coord, "this variable template declaration is not implemented")
    if parser.cursor.tokens[index - 1].value in (":", "::"):
        _unsupported(name.coord, "a qualified variable template declaration is not implemented")
    if scope.kind != "namespace":
        _unsupported(name.coord, "static member variable templates are not implemented")
    if any(parameter.name == name.value for parameter in parameters):
        raise CppDiagnostic("cpp.template-parameter-shadowing", "variable template shadows a parameter", name.coord)
    symbol = Symbol(name.value, "variable-template", name.coord, dtype=None)
    symbol.template_parameters = tuple(parameters)
    symbol.internal_linkage = True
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
    symbol.retained_variable = RetainedVariable(tuple(tokens), scope)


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
    from pcc.frontends.cpp.parser import Expression
    if parser.parsing_template or parser.template_function is not None or parser.instantiating_template:
        _unsupported(coord, "this template definition cannot use a static variable template")
    if parser._peek().value != "<":
        raise CppDiagnostic("cpp.template-argument-count", "a variable template requires its template arguments", coord)
    symbol = _specialization(parser, origin, parser._explicit_template_arguments(allow_class_types=True), coord)
    fact = parser._symbol_constant_fact(symbol, coord)
    return Expression(c_ast.ID(symbol.c_name, coord), symbol.dtype, True, symbol, constant_fact=fact,
                      discarded_known=unqualified(symbol.dtype) == "nullptr",
                      discarded_fact=fact, decltype_entity=symbol.dtype)


def _arguments(parser, origin, explicit, coord):
    from pcc.frontends.cpp.retained_templates import default_argument
    from pcc.frontends.cpp.templates import bind_explicit
    parameters = origin.template_parameters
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
        symbol = _request(parser, origin, arguments, coord)
        _define(parser, origin, symbol, arguments, coord)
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
    arguments = _arguments(parser, origin, parser._explicit_template_arguments(allow_class_types=True), name.coord)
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
    symbol.namespace_object = symbol.internal_linkage = True
    symbol.owner = origin.owner
    symbol.template_origin, symbol.template_arguments = origin, arguments
    parser.instance_registry.request((origin, arguments), symbol, VariableTemplateInstance(None, symbol, arguments))
    return symbol


def _define(parser, origin, symbol, arguments, request_coord):
    from pcc.frontends.cpp.retained_class_templates import enter, leave, parameter_scope
    pattern = origin.retained_variable
    parameters = parameter_scope(pattern.scope, origin.template_parameters, arguments)
    saved = enter(parser, pattern.tokens, Scope(parameters), parameters, pattern.serial)
    try:
        declaration = _bind(parser, symbol)
    except CppDiagnostic as error:
        raise CppDiagnostic(error.code, error.message + " (while instantiating " + symbol.c_name
                            + " requested at " + str(request_coord) + ")", error.coord)
    finally:
        leave(parser, saved)
    parser.variable_definitions.append(declaration)


def _bind(parser, symbol):
    constexpr = False
    while parser._peek().value in ("static", "constexpr", "__attribute__"):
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
    """The definition of one specialization, with the cursor at its initializer."""
    from pcc.frontends.cpp.objects import array_initializer, check_static_array, static_initializer, zero_initializer
    if isinstance(dtype, ReferenceType):
        raise CppDiagnostic("cpp.unsupported.references",
                            "namespace reference objects require lifetime semantics", coord)
    if is_class_type(dtype):
        raise CppDiagnostic("cpp.unsupported.static-class-lifetime",
                            "namespace class objects require lifetime/static initialization semantics", coord)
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
    declaration = parser._decl(symbol.c_name, dtype, coord, initializer)
    declaration.storage = ["static"]
    return declaration
