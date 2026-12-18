"""Variable templates with internal linkage: `template<typename T> static S v[] = {...};`.

N4659 [temp]/1, [temp.inst]/6, [basic.start.static]. The tokens of the
definition are kept and bound for each specialization, as function template
bodies are (retained_templates.py), so its type and its initializer can depend
on types, constants, enumerators and functions. A use gives the specialization
its type and its static initializer, which follow the rules of an object at
namespace scope (objects.py). Dynamic initialization stays diagnosed.

Only `static` templates at namespace scope belong here. One with external
linkage needs a weak definition, which Mach-O objects do not have here.
Partial and explicit specializations are explicit gaps.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Scope, Symbol, declaration_serial
from pcc.frontends.cpp.types import ConstType, ReferenceType, array_type, unqualified


def _unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.variable-templates", message, coord)


class RetainedVariable:
    """The definition of one variable template."""

    def __init__(self, tokens, scope):
        self.tokens = tokens
        self.scope = scope
        self.serial = declaration_serial()


def _name_ahead(parser):
    """The index of the declared name, or None when this is no static variable."""
    from pcc.frontends.cpp.retained_templates import attribute_end
    tokens, index, static = parser.cursor.tokens, parser.cursor.position, False
    while tokens[index].value not in (";", "=", "{", "["):
        value = tokens[index].value
        if value == "__attribute__":
            index = attribute_end(tokens, index)
            continue
        if tokens[index].kind == "EOF" or value in ("(", "operator", "inline", "constexpr", "extern"):
            return None
        static = static or value == "static"
        index += 1
    return index - 1 if static else None


def definition_ahead(parser, member_definition):
    return member_definition is None and _name_ahead(parser) is not None


def parse_definition(parser, parameters, scope):
    """Keep the definition; the cursor is after `template <...>`."""
    index = _name_ahead(parser)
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


def _specialization(parser, origin, explicit, coord):
    from pcc.frontends.cpp.retained_templates import default_argument
    from pcc.frontends.cpp.templates import bind_explicit
    from pcc.frontends.cpp.variable_templates import VariableTemplateInstance, mangle_variable
    parameters = origin.template_parameters
    if len(explicit) > len(parameters):
        raise CppDiagnostic("cpp.template-argument-count", "too many template arguments", explicit[-1].coord)
    bindings = bind_explicit(parameters, explicit, parser.types, origin.bind_signature_type)
    for parameter in parameters[len(explicit):]:
        bindings[parameter.index] = default_argument(origin, parameter, bindings)
        if bindings[parameter.index] is None:
            raise CppDiagnostic("cpp.template-argument-count",
                                "a variable template requires an argument for '" + parameter.name + "'", coord)
    arguments = tuple(bindings)
    entry = parser.instance_registry.get((origin, arguments))
    if entry is None:
        symbol = Symbol(origin.name, "value", coord, c_name=mangle_variable(origin, arguments), dtype=None)
        symbol.namespace_object = symbol.internal_linkage = True
        symbol.owner = origin.owner
        symbol.template_origin, symbol.template_arguments = origin, arguments
        entry = parser.instance_registry.request((origin, arguments), symbol,
                                                 VariableTemplateInstance(None, symbol, arguments))
        _define(parser, origin, symbol, arguments, coord)
    if not entry.value.defined:
        _unsupported(coord, "a variable template specialization that its own definition names is not implemented")
    return entry.value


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
    from pcc.frontends.cpp.objects import array_initializer, check_static_array, static_initializer, zero_initializer
    while parser._peek().value in ("static", "__attribute__"):
        if parser._accept("static") is None:
            parser._inert_attribute()
    storage = []
    dtype = parser._type(check_lowering=False, storage_specifiers=storage)
    name, dtype = parser._declarator(dtype, allow_class_element=True)
    if isinstance(dtype, ReferenceType):
        raise CppDiagnostic("cpp.unsupported.references",
                            "namespace reference objects require lifetime semantics", name.coord)
    if is_class_type(dtype):
        raise CppDiagnostic("cpp.unsupported.static-class-lifetime",
                            "namespace class objects require lifetime/static initialization semantics", name.coord)
    has_initializer = parser._peek().value in ("=", "{")
    proof = None
    if array_type(dtype):
        check_static_array(parser, dtype, has_initializer, name.coord)
        initializer, dtype = array_initializer(parser, dtype, has_initializer, name.coord)
    else:
        parser._check_object_type(dtype, name.coord)
        if has_initializer:
            initializer, proof = static_initializer(parser, dtype, name.coord)
        else:
            initializer = zero_initializer(parser, dtype, name.coord)
    if parser._peek().value != ";":
        _unsupported(parser._peek().coord, "this variable template declaration is not implemented")
    symbol.dtype = dtype
    if isinstance(dtype, ConstType) and proof is not None:
        symbol.constant_fact = proof
    symbol.defined = symbol.initialization_complete = True
    declaration = parser._decl(symbol.c_name, dtype, name.coord, initializer)
    declaration.storage = ["static"]
    return declaration
