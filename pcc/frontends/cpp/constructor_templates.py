"""Constructor templates of a class.

N4659 [temp.mem], [class.ctor], [temp.deduct.call], [class.copy.ctor]/5. The
class keeps the tokens of the mem-initializers and the body, as
retained_member_templates.py does for a member function. A specialization is an
ordinary constructor of the class. It is bound in the scope of the complete
class, with the template parameters declared between the class and the function
parameters.

The template arguments come from deduction only: a constructor has no name that
could take a template argument list.

[temp.mem]/1: `template <class T> C::C(T) {...}` defines one that the class
declares. The specializations that are used before it get their bodies from it.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic, SubstitutionFailure
from pcc.frontends.cpp.retained_class_templates import DeferredMember, enter, leave, parameter_scope
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.templates import same_signature
from pcc.frontends.cpp.types import unqualified

_SPECIFIERS = ("explicit", "constexpr", "inline")


def ahead(parser, definition):
    """Whether the member template ahead is a constructor."""
    from pcc.frontends.cpp.retained_templates import attribute_end
    tokens, index = parser.cursor.tokens, parser.cursor.position
    while tokens[index].value in _SPECIFIERS or tokens[index].value == "__attribute__":
        index = attribute_end(tokens, index) if tokens[index].value == "__attribute__" else index + 1
    return tokens[index].value == definition.dtype.name and tokens[index + 1].value == "("


def outside_ahead(parser):
    """Whether the member template ahead is a constructor that is defined outside its class."""
    from pcc.frontends.cpp.constructors import constructor_ahead
    with parser.cursor.tentative():
        _specifiers(parser)
        return constructor_ahead(parser)


def _specifiers(parser):
    specifiers = set()
    while parser._peek().value in _SPECIFIERS or parser._peek().value == "__attribute__":
        if parser._peek().value == "__attribute__":
            parser._inert_attribute()
        else:
            specifiers.add(parser.cursor.take().value)
    return specifiers


def parse(parser, definition, parameters):
    """The rest of `template <parameters> C(...)` in the class `definition`."""
    from pcc.frontends.cpp.default_arguments import merge
    from pcc.frontends.cpp.deleted_functions import ahead as deleted_ahead, finish
    from pcc.frontends.cpp.inline_constructors import collect_definition
    from pcc.frontends.cpp.retained_member_templates import retain_tokens
    variant, parser.pack_variant = parser.pack_variant, None
    specifiers = _specifiers(parser)
    name = parser._identifier()
    symbol, parameter_symbols, default_arguments = _declarator(parser, definition, parameters, name, specifiers, variant)
    if parser._peek().value in (":", "{"):
        _require_operands(symbol)
    previous = _declared(definition, symbol)
    if previous is not None:
        raise CppDiagnostic("cpp.redeclaration", "constructor cannot be redeclared within its class", name.coord)
    definition.constructors.overloads.append(symbol)
    merge(parser, symbol, default_arguments, definition.scope)
    if deleted_ahead(parser):
        finish(parser, symbol, name.coord, redeclaration=False)
        symbol.constructor_deleted = True
        retain_tokens(parser, definition, symbol, parameter_symbols, ())
        return
    if parser._peek().value == ";":
        from pcc.frontends.cpp.retained_templates import declare
        parser.cursor.take()
        symbol.parameter_symbols, symbol.class_definition = parameter_symbols, definition
        symbol.definition_scope = definition.scope
        declare(parser, symbol)
        return
    retain_tokens(parser, definition, symbol, parameter_symbols, collect_definition(parser))
    symbol.defined = symbol.in_class_body = True


def define(parser, parameters):
    """The rest of `template <parameters> C::C(...) ...`, which gives a declared constructor template its body."""
    from pcc.frontends.cpp.classes import require_complete, require_enclosing_scope
    from pcc.frontends.cpp.declarators import QualifiedName, parse_qualified_name
    from pcc.frontends.cpp.inline_constructors import collect_definition
    from pcc.frontends.cpp.member_templates import member_parameter_scope
    from pcc.frontends.cpp.retained_member_templates import retain_tokens
    variant, parser.pack_variant = parser.pack_variant, None
    specifiers = _specifiers(parser)
    if "explicit" in specifiers:
        raise CppDiagnostic("cpp.invalid-explicit-constructor", "explicit requires an in-class constructor declaration",
                            parser._peek().coord)
    template_scope = parser.scope
    name = parse_qualified_name(parser.cursor, parser._identifier)
    target, accessed = template_scope.declarator_qualifier(
        QualifiedName(name.tokens[:-1], name.global_scope, name.coord))
    owner = unqualified(target.dtype)
    require_complete(owner, name.coord)
    definition = owner.definition
    for access in template_scope.header_access + accessed:
        definition.scope.check_named_member_access(*access)
    require_enclosing_scope(parser, owner, template_scope.parent, name.coord)
    names = Scope(template_scope)
    member_parameter_scope(names, template_scope, definition)
    parser.scope = names.parent
    try:
        symbol, parameter_symbols, default_arguments = _declarator(
            parser, definition, parameters, name.identifier, specifiers, variant)
    finally:
        parser.scope = template_scope
    if any(default_arguments):
        raise CppDiagnostic("cpp.unsupported.default-argument-context",
                            "default arguments in the definition of a member template are not implemented", name.coord)
    previous = _declared(definition, symbol)
    if previous is None:
        raise CppDiagnostic("cpp.no-matching-member", "definition does not match a declared constructor template",
                            name.coord)
    if previous.defined:
        raise CppDiagnostic("cpp.redefinition", "constructor template already defined", name.coord)
    if previous.constexpr != symbol.constexpr:
        raise CppDiagnostic("cpp.conflicting-constexpr", "the declarations differ in constexpr", name.coord)
    if previous.bind_condition is None and symbol.bind_condition is None and previous.nonthrowing != symbol.nonthrowing:
        raise CppDiagnostic("cpp.conflicting-exception-specification",
                            "the definition has a different exception specification", name.coord)
    if parser._peek().value not in (":", "{", "try"):
        raise CppDiagnostic("cpp.member-definition-required",
                            "an out-of-class member declaration must be a definition", name.coord)
    _require_operands(symbol)
    previous.definition_parameters = parameters
    retain_tokens(parser, definition, previous, parameter_symbols, collect_definition(parser))
    previous.defined = True
    if variant is not None:
        variant.symbol = previous


def _require_operands(symbol):
    from pcc.frontends.cpp.pending_signatures import require_template_operand
    for dtype in symbol.parameters:
        require_template_operand(dtype, symbol.coord)


def _declared(definition, symbol):
    for previous in definition.constructors.overloads:
        if previous.template_parameters and same_signature(previous, symbol) and (
                previous.variadic == symbol.variadic):
            return previous
    return None


def _declarator(parser, definition, parameters, name, specifiers, variant):
    """The symbol of the constructor whose parameters start here, their symbols and their default arguments."""
    from pcc.frontends.cpp.constructors import declare_constructor
    from pcc.frontends.cpp.deleted_functions import declaration_ahead
    from pcc.frontends.cpp.exception_specifications import parse_exception_specification, record
    from pcc.frontends.cpp.member_template_calls import signature_operation
    parent, params, parameter_symbols, default_arguments = parser.scope, [], [], []
    parser.bodyless_declaration = declaration_ahead(parser)
    parser.scope = Scope(parent)
    parser.dependent_member_types = parser.retained_signature = True
    parser.signature_parameters = (parameters, definition.scope)
    try:
        parser._expect("(")
        signature_operation(parser, parser._parameter_clause, params, parameter_symbols, check_lowering=False,
                            defaults=default_arguments)
        parser._expect(")")
        exception_specification = parse_exception_specification(parser, template=True)
    finally:
        parser.scope = parent
        parser.bodyless_declaration = parser.dependent_member_types = parser.retained_signature = False
        parser.signature_parameters = None
    symbol = declare_constructor(definition, tuple([unqualified(dtype) for _, dtype in params]), name.coord,
                                 explicit="explicit" in specifiers, constexpr="constexpr" in specifiers,
                                 exception_specification=exception_specification)
    symbol.template_parameters = parameters
    symbol.alias_template_ids = tuple(parser.alias_template_ids or ())
    record(parser, symbol, exception_specification)
    if variant is not None:
        variant.mark(symbol)
        variant.symbol = symbol
    return symbol, parameter_symbols, default_arguments


_COPIED = ("class_owner", "access", "owner", "constructor", "constructor_explicit", "constexpr",
           "constructor_user_provided", "constructor_defaulted", "constructor_defaulted_on_first_declaration",
           "constructor_exception_specification", "constructor_trivial", "constructor_deleted",
           "method_static", "method_const", "method_ref_qualifier", "internal_linkage", "default_arguments", "deleted")


def specialize(origin, arguments):
    """The declaration of `origin` for these template arguments."""
    from pcc.frontends.cpp.class_template_members import has_tu_local_type
    from pcc.frontends.cpp.inline_methods import own_definition
    from pcc.frontends.cpp.member_template_instances import mangle_member_instance
    owner = origin.class_owner
    parameters = tuple([origin.bind_signature_type(dtype, arguments) for dtype in origin.parameters])
    if len(parameters) == 1 and parameters[0] is owner:
        raise SubstitutionFailure("cpp.invalid-constructor",
                                  "a constructor template does not give a constructor that takes its class by value",
                                  origin.coord)
    symbol = Symbol(origin.name, "function", origin.coord, dtype="void", parameters=parameters,
                    c_name=mangle_member_instance(origin, arguments), arity=len(parameters))
    symbol.template_origin, symbol.template_arguments = origin, arguments
    for key in _COPIED:
        if hasattr(origin, key):
            setattr(symbol, key, getattr(origin, key))
    from pcc.frontends.cpp.exception_specifications import specialize as specialize_exceptions
    specialize_exceptions(symbol, origin)
    if not symbol.internal_linkage and has_tu_local_type(
            arguments + tuple(getattr(owner, "template_arguments", ()) or ()) + parameters):
        # No other unit can name this specialization.
        symbol.internal_linkage = symbol.static_definition = True
    own_definition(symbol)
    symbol.class_template_instance = ConstructorSpecialization(origin.class_definition, symbol)
    return symbol


class ConstructorSpecialization(DeferredMember):
    """The definition of one specialization, bound when an initialization selects it."""

    def __init__(self, definition, symbol):
        super().__init__(None, definition, None)
        self.symbol = symbol

    def request(self, parser, coord):
        from pcc.backend.definition_linkage import supports_external_odr_function_definitions
        if not self.symbol.internal_linkage and not supports_external_odr_function_definitions(
                parser.types.target_triple):
            raise CppDiagnostic("cpp.unsupported.external-odr",
                                "member template instantiations require owned external-ODR definitions", coord)
        parser.instance_registry.request((self.symbol.template_origin, self.symbol.template_arguments),
                                         self.symbol, self)

    def _external(self, parser):
        """The declaration of a specialization that this unit uses and another unit defines."""
        from pcc.frontends.cpp.constructors import _declaration
        symbol = self.symbol
        if symbol.internal_linkage:
            raise CppDiagnostic("cpp.template-definition", "no other unit can define this constructor of '" + symbol.name
                                + "', and this one has no definition", symbol.coord)
        symbol.explicit_inline, symbol.definition_linkage = False, "external"
        return _declaration(parser, symbol, [(None, dtype) for dtype in symbol.parameters],
                            [None] * len(symbol.parameters), False)[0]

    def bind(self, parser):
        from pcc.frontends.cpp.constructors import _declaration, bind_constructor_body
        from pcc.frontends.cpp.inline_constructors import DeferredConstructor, project_definition
        from pcc.frontends.cpp.member_template_instances import concrete_type
        symbol, origin = self.symbol, self.symbol.template_origin
        arguments, coord = symbol.template_arguments, origin.coord
        if origin.retained_body is None:
            return self._external(parser)
        scope = parameter_scope(self.definition.scope, origin.body_parameters, arguments)
        body_scope = Scope(scope)
        body_scope.forbidden_redeclarations = frozenset(scope.names)
        saved = enter(parser, origin.retained_body, body_scope, scope, origin.definition_serial)
        try:
            params, parameter_symbols = [], []
            for source, dtype in zip(origin.parameter_symbols, symbol.parameters):
                if dtype == "void":
                    raise CppDiagnostic("cpp.invalid-parameter", "substitution formed a void parameter", coord)
                if source is None:
                    params.append((None, dtype))
                    parameter_symbols.append(None)
                    continue
                dtype = concrete_type(parser, source.dtype, arguments)  # Keeps a top-level const.
                parameter = body_scope.declare(Symbol(source.name, "value", source.coord, dtype=dtype,
                                                      c_name=parser._local_projection_name(source.name)))
                params.append((parameter, dtype))
                parameter_symbols.append(parameter)
            declaration, this = _declaration(parser, symbol, params, parameter_symbols, True)
            pending = DeferredConstructor(symbol, body_scope, declaration, this, origin.retained_body, coord)
            pending.function = bind_constructor_body(parser, self.definition, symbol, body_scope, declaration, this,
                                                     coord)
            if parser._peek().kind != "EOF":
                raise CppDiagnostic("cpp.unsupported.syntax", "unexpected constructor template tail",
                                    parser._peek().coord)
            symbol.defined = True
            return project_definition(parser, pending)
        except CppDiagnostic as error:
            raise CppDiagnostic(error.code, error.message + " (while instantiating " + symbol.c_name + ")",
                                error.coord)
        finally:
            leave(parser, saved)
