"""Inline constexpr integral namespace variable templates (C++17).

One declaration-bound Pattern, one shared InstanceRegistry specialization per
concrete type argument tuple, one real readonly ODR object if evaluated. A
target without weak data uses the value only and rejects the address.
The template says `inline`, and each parameter is a type without a default. The
others are those of retained_variable_templates.py.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.constants import KNOWN, converted_fact
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.lowered_unit import required_fact
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.static_data_members import constant_value, has_inline_definitions
from pcc.frontends.cpp.templates import Pattern, TypeParameter, dependent, value_dependent
from pcc.frontends.cpp.types import Substitutions, qualify_const, unqualified


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.constexpr-variable-template", message, coord)


class VariableTemplatePattern:
    def __init__(self, origin):
        self.symbol = origin
        self.initializer = None
        self.scope = None


class VariableTemplateInstance:
    def __init__(self, pattern, symbol, arguments):
        self.pattern, self.symbol, self.arguments = pattern, symbol, arguments
        self.specialized = None  # The value of a partial or explicit specialization.


def parse_definition(parser, scope, parameters, name, dtype):
    if (scope is None or scope.kind != "namespace" or scope.internal_linkage
            or not parser.types.integral(unqualified(dtype))
            or not all(isinstance(parameter, TypeParameter) and parameter.default_type is None
                       for parameter in parameters)):
        unsupported(name.coord, "inline constexpr variable template requires external integral scalar storage and type parameters")
    if any(parameter.name == name.value for parameter in parameters):
        raise CppDiagnostic("cpp.template-parameter-shadowing", "variable template shadows a parameter", name.coord)
    origin = Symbol(name.value, "variable-template", name.coord, dtype=qualify_const(dtype))
    origin.template_parameters = tuple(parameters)
    pattern = VariableTemplatePattern(origin)
    pattern.scope = parser.scope
    origin.variable_template_pattern = pattern
    scope.declare(origin)
    parser._expect("=")
    previous = parser.template_function
    parser.template_function = pattern
    try:
        initializer = parser._expression()
        parser._require_value(initializer)
    finally:
        parser.template_function = previous
    # No untyped initializer or unsupported substitution may enter C lowering.
    if not isinstance(initializer.node, Pattern):
        unsupported(name.coord, "variable template initializer requires a typed expression Pattern")
    if not value_dependent(initializer):
        proof = converted_fact(required_fact(parser, initializer), origin.dtype, parser.types, name.coord)
        if proof.status != KNOWN:
            unsupported(name.coord, "nondependent initializer must have a definition-point constant proof")
    pattern.initializer = initializer
    parser._expect(";")
    return None


def mangle_variable(origin, arguments):
    path = origin.owner.namespace_path()
    substitutions = Substitutions()
    substitutions.extend([("namespace-prefix", path[:i + 1]) for i in range(len(path)) if path[:i + 1] != ("std",)])
    substitutions.append(("variable-template-prefix", origin))
    from pcc.frontends.cpp.template_abi import mangle_function_arguments
    fixed = len(origin.template_parameters)
    variadic = getattr(getattr(origin, "retained_variable", None), "variadic", False)
    name = (str(len(origin.name)) + origin.name + "I"
            + mangle_function_arguments(origin.template_parameters, arguments, substitutions,
                                        packs=((fixed, len(arguments) - fixed, None),) if variadic else (),
                                        overloadable=False) + "E")
    if path == ("std",):
        name = "St" + name
    elif path:
        prefix, parts = ("St", path[1:]) if path[0] == "std" else ("", path)
        name = "N" + prefix + "".join(str(len(p)) + p for p in parts) + name + "E"
    return "_Z" + name


def explicit_arguments(parser, origin):
    """The `<...>` after the name of a variable template."""
    pattern = getattr(origin, "retained_variable", None)
    variadic = pattern is not None and pattern.variadic
    return parser._explicit_template_arguments(
        allow_class_types=True, class_argument=True, class_parameters=origin.template_parameters,
        type_pack=variadic and pattern.pack_type is None, value_pack=variadic and pattern.pack_type is not None)


def parse_use(parser, origin, coord):
    from pcc.frontends.cpp.parser import Expression
    if parser._peek().value != "<":
        unsupported(coord, "a variable template requires explicit type arguments")
    explicit = explicit_arguments(parser, origin)
    if len(explicit) != len(origin.template_parameters) or any(a.kind != "type" for a in explicit):
        raise CppDiagnostic("cpp.template-argument-kind", "variable template requires its complete type argument list", coord)
    arguments = tuple(a.value for a in explicit)
    if parser.template_function is not None:
        fact = None
        if not any(dependent(argument) for argument in arguments):
            # Nondependent variable-template use must prove its initializer
            # at definition time, not in a later instantiating caller.
            fact = value_expression(parser, origin, arguments, coord).constant_fact
        return Expression(Pattern("variable-template-value", coord, (origin, arguments)),
                          origin.dtype, True, constant_fact=fact, decltype_entity=origin.dtype)
    return value_expression(parser, origin, arguments, coord)


def specialization(parser, origin, arguments, coord):
    from pcc.frontends.cpp.class_template_members import has_tu_local_type
    if any(dependent(a) for a in arguments):
        unsupported(coord, "variable template arguments remain dependent")
    key = (origin, arguments)
    entry = parser.instance_registry.get(key)
    if entry is None:
        symbol = Symbol(origin.name, "value", coord, c_name=mangle_variable(origin, arguments), dtype=origin.dtype)
        symbol.namespace_object, symbol.internal_linkage = True, has_tu_local_type(arguments)
        symbol.template_origin, symbol.template_arguments = origin, arguments
        context = VariableTemplateInstance(origin.variable_template_pattern, symbol, arguments)
        from pcc.frontends.cpp.variable_template_partials import value
        context.specialized = value(parser, origin, arguments, coord)
        if context.specialized is not None:
            symbol.dtype, symbol.partial_value = qualify_const(context.specialized.dtype), True
        entry = parser.instance_registry.request(key, symbol, context)
    return entry.context


def value_expression(parser, origin, arguments, coord):
    from pcc.frontends.cpp.parser import Expression
    context = specialization(parser, origin, arguments, coord)
    symbol = context.symbol
    if not symbol.defined and not parser.unevaluated_depth:
        if getattr(symbol, "variable_initializing", False) or context.pattern.initializer is None:
            raise CppDiagnostic("cpp.invalid-constexpr-initializer", "recursive variable template initialization", coord)
        symbol.variable_initializing = True
        # This namespace variable owns its initializer's lexical/template
        # context even when first requested by another template's body.
        # In particular sizeof(T) cannot substitute the caller's class T.
        previous = (parser.scope, parser.template_function, parser.parsing_template,
                    getattr(parser, "class_template_instance", None),
                    getattr(parser, "template_specialization", None),
                    getattr(parser, "member_template_instance", None))
        parser.scope = context.pattern.scope
        parser.template_function = None
        parser.parsing_template = False
        parser.class_template_instance = None
        parser.template_specialization = None
        parser.member_template_instance = None
        from pcc.frontends.cpp.constant_calls import resume, suspend
        evaluation = suspend(parser)
        try:
            result = context.specialized
            if result is None:
                result = parser._instantiate_expression(context.pattern.initializer, context.arguments, {})
            proof = converted_fact(required_fact(parser, result), symbol.dtype, parser.types, coord)
            if proof.status != KNOWN:
                raise CppDiagnostic("cpp.invalid-constexpr-initializer", "variable template initializer is not a target constant", coord)
            if has_inline_definitions(parser):
                init = parser._enum_constant_projection(unqualified(symbol.dtype), proof.value, coord).node
                declaration = parser._decl(symbol.c_name, symbol.dtype, coord, init)
                if symbol.internal_linkage:  # Another unit can use the same name for its own closure type.
                    declaration.storage = ["static"]
                else:
                    declaration.definition_linkage = "external_odr_data"
                parser.class_template_declarations.append(declaration)
            symbol.constant_fact = proof
            symbol.initialization_complete = True
            symbol.defined = True
            parser.lowered.publish(symbol, None)
        finally:
            resume(parser, evaluation)
            (parser.scope, parser.template_function, parser.parsing_template,
             parser.class_template_instance, parser.template_specialization,
             parser.member_template_instance) = previous
            symbol.variable_initializing = False
    if symbol.defined and not has_inline_definitions(parser):
        return constant_value(parser, symbol, coord)
    return Expression(c_ast.ID(symbol.c_name, coord), symbol.dtype, True, symbol,
                      constant_fact=symbol.constant_fact, decltype_entity=symbol.dtype)


def replay_use(parser, value, bindings, coord):
    from pcc.frontends.cpp.dependent_template_values import substitute_arguments
    origin, arguments = value
    return value_expression(parser, origin, substitute_arguments(parser, arguments, bindings), coord)


def finish_instance(context):
    # Eager semantic proof on evaluated use; the shared worklist owns completion.
    # A mere sizeof/decltype request has no storage and needs no definition.
    return None
