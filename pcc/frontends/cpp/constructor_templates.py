"""Constructor templates of a class.

N4659 [temp.mem], [class.ctor], [temp.deduct.call], [class.copy.ctor]/5. The
class keeps the tokens of the mem-initializers and the body, as
retained_member_templates.py does for a member function. A specialization is an
ordinary constructor of the class. It is bound in the scope of the complete
class, with the template parameters declared between the class and the function
parameters.

The template arguments come from deduction only: a constructor has no name that
could take a template argument list. Definitions outside the class are not
implemented.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic, SubstitutionFailure
from pcc.frontends.cpp.retained_class_templates import DeferredMember, enter, leave, parameter_scope
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.templates import signature_key
from pcc.frontends.cpp.types import unqualified

_SPECIFIERS = ("explicit", "constexpr", "inline")


def ahead(parser, definition):
    """Whether the member template ahead is a constructor."""
    from pcc.frontends.cpp.retained_templates import attribute_end
    tokens, index = parser.cursor.tokens, parser.cursor.position
    while tokens[index].value in _SPECIFIERS or tokens[index].value == "__attribute__":
        index = attribute_end(tokens, index) if tokens[index].value == "__attribute__" else index + 1
    return tokens[index].value == definition.dtype.name and tokens[index + 1].value == "("


def parse(parser, definition, parameters):
    """The rest of `template <parameters> C(...)` in the class `definition`."""
    from pcc.frontends.cpp.constructors import declare_constructor
    from pcc.frontends.cpp.default_arguments import merge
    from pcc.frontends.cpp.deleted_functions import ahead as deleted_ahead, declaration_ahead, finish
    from pcc.frontends.cpp.exception_specifications import parse_exception_specification, record
    from pcc.frontends.cpp.inline_constructors import collect_definition
    from pcc.frontends.cpp.member_template_calls import signature_operation
    from pcc.frontends.cpp.retained_member_templates import retain_tokens
    variant, parser.pack_variant = parser.pack_variant, None
    specifiers = set()
    while parser._peek().value in _SPECIFIERS or parser._peek().value == "__attribute__":
        if parser._peek().value == "__attribute__":
            parser._inert_attribute()
        else:
            specifiers.add(parser.cursor.take().value)
    name = parser._identifier()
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
    record(parser, symbol, exception_specification)
    if variant is not None:
        variant.mark(symbol)
        variant.symbol = symbol
    for previous in definition.constructors.overloads:
        if previous.template_parameters and signature_key(previous) == signature_key(symbol):
            raise CppDiagnostic("cpp.redeclaration", "constructor cannot be redeclared within its class", name.coord)
    definition.constructors.overloads.append(symbol)
    merge(parser, symbol, default_arguments, definition.scope)
    if deleted_ahead(parser):
        finish(parser, symbol, name.coord, redeclaration=False)
        symbol.constructor_deleted = True
        retain_tokens(parser, definition, symbol, parameter_symbols, ())
        return
    if parser._peek().value not in (":", "{"):
        raise CppDiagnostic("cpp.unsupported.member-templates",
                            "a constructor template requires a definition in its class", name.coord)
    retain_tokens(parser, definition, symbol, parameter_symbols, collect_definition(parser, definition.dtype))
    symbol.defined = True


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

    def bind(self, parser):
        from pcc.frontends.cpp.constructors import _declaration, bind_constructor_body
        from pcc.frontends.cpp.inline_constructors import DeferredConstructor, project_definition
        from pcc.frontends.cpp.member_template_instances import concrete_type
        symbol, origin = self.symbol, self.symbol.template_origin
        arguments, coord = symbol.template_arguments, origin.coord
        scope = parameter_scope(self.definition.scope, origin.template_parameters, arguments)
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
