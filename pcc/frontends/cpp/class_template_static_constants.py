"""N4659 [dcl.constexpr], [class.static.data], [temp.inst].

One real inline const integral object per class-template specialization.
The initializer can name an integral non-type template parameter or have
a known integral value. Keep the typed expression for each specialization.
The class has no additional instance storage. Qualified reads, constant
proofs, references and addresses select the same canonical symbol. Layout
merely declares it; only a potentially evaluated use instantiates storage.
The C AST external_odr_data marker owns the readonly weak ELF definition. A
target without weak data uses the value only and rejects the address.
Other constexpr initializers/types, variable templates and general inline
static members remain explicit capability boundaries.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.constants import KNOWN, converted_fact
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.members import mangle_member
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.static_data_members import constant_value, has_inline_definitions
from pcc.frontends.cpp.templates import Pattern, TypeParameter
from pcc.frontends.cpp.types import qualify_const, unqualified


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.class-template-static-constant", message, coord)


def parse_static_constant(parser, owner, access):
    from pcc.frontends.cpp.class_templates import member_declaration_type, parse_array_bound
    keyword = parser.cursor.take()
    parser.cursor.take()  # paired static/constexpr specifier checked by caller
    if owner.scope.internal_linkage or owner.class_key == "union":
        unsupported(keyword.coord, "static constexpr template member requires an externally linked non-union class")
    dtype = member_declaration_type(parser)
    plain = unqualified(dtype)
    if not isinstance(plain, TypeParameter) and not parser.types.integral(plain):
        unsupported(keyword.coord, "static constexpr template member requires an integral scalar")
    name = parser._identifier()
    if (name.value == owner.name or name.value in owner.member_scope.names
            or any(parameter.name == name.value for parameter in owner.parameters)):
        raise CppDiagnostic("cpp.redeclaration", "duplicate or shadowing static constexpr member", name.coord)
    parser._expect("=")
    expression = parse_array_bound(parser, owner)
    parser._require_value(expression)
    node = expression.node
    # A bool literal is an integer converted to bool in the typed pattern.
    # Reuse the proof without assuming a particular literal node shape.
    known_integer = parser.types.integral(expression.dtype) and parser._constant_fact(expression).status == KNOWN
    if not isinstance(node, Pattern) or (node.kind != "template-value" and not known_integer):
        unsupported(name.coord, "expected an integral constant or a direct integral template parameter")
    parser._expect(";")
    symbol = Symbol(name.value, "template-static-constant", name.coord, dtype=qualify_const(dtype))
    symbol.class_owner, symbol.access = owner.injected, access
    symbol.template_static_initializer = expression
    owner.member_scope.declare(symbol)
    owner.static_constants.append(symbol)


def declare_constants(parser, owner, definition, arguments):
    from pcc.frontends.cpp.class_templates import substitute_member
    dtype = definition.dtype
    definition.template_static_constants = {}
    for pattern in owner.static_constants:
        concrete = substitute_member(pattern.dtype, arguments, dtype, pattern.coord, parser)
        if not parser.types.integral(unqualified(concrete)):
            unsupported(pattern.coord, "substituted static constexpr member is not an integral scalar")
        symbol = Symbol(pattern.name, "value", pattern.coord, dtype=concrete)
        symbol.class_owner, symbol.access = dtype, pattern.access
        symbol.c_name = mangle_member(dtype, pattern.name, ())[:-1]
        symbol.static_data_member = True
        symbol.template_static_constant = True
        symbol.template_static_initializer = pattern.template_static_initializer
        symbol.template_static_bindings = arguments
        definition.scope.declare(symbol)
        definition.template_static_constants[pattern] = symbol


def materialize(parser, symbol, coord):
    if symbol.defined or parser.unevaluated_depth:
        return
    expression = parser._instantiate_expression(symbol.template_static_initializer,
                                                symbol.template_static_bindings, {})
    proof = converted_fact(parser._constant_fact(expression), symbol.dtype, parser.types, coord)
    if proof.status != KNOWN:
        raise CppDiagnostic("cpp.invalid-static-constant", "constexpr initializer is not a target constant", coord)
    if has_inline_definitions(parser):
        init = parser._enum_constant_projection(unqualified(symbol.dtype), proof.value, coord).node
        declaration = parser._decl(symbol.c_name, symbol.dtype, coord, init)
        declaration.definition_linkage = "external_odr_data"
        parser.class_template_declarations.append(declaration)
    symbol.constant_fact = proof
    symbol.initialization_complete = True
    symbol.defined = True


def value_expression(parser, symbol, coord):
    from pcc.frontends.cpp.parser import Expression
    materialize(parser, symbol, coord)
    if symbol.defined and not has_inline_definitions(parser):
        return constant_value(parser, symbol, coord)
    return Expression(c_ast.ID(symbol.c_name, coord), symbol.dtype, True, symbol,
                      constant_fact=symbol.constant_fact, decltype_entity=symbol.dtype)


def replay_constant(parser, symbol, coord):
    if symbol.kind == "template-static-constant":
        specialization = getattr(parser, "template_specialization", None)
        if specialization is None:
            context = getattr(parser, "class_template_instance", None)
            specialization = None if context is None else context.symbol.class_owner
        constants = getattr(getattr(specialization, "definition", None), "template_static_constants", None)
        if constants is None or symbol not in constants:
            unsupported(coord, "static member requires its own class-template specialization")
        symbol = constants[symbol]
    return value_expression(parser, symbol, coord)
