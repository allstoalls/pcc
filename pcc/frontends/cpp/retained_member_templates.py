"""Member function templates whose bodies are bound for each specialization.

N4659 [temp.mem], [temp.inst]/2, [temp.param]. member_templates.py binds a
member template's body once, to typed Patterns. This lane keeps the tokens of
an in-class definition, as retained_templates.py does for a free function. It
owns the member templates of a class template specialization, whose own
parameters are already declared as its arguments, and those of another class
with a form that the other lane has no rules for: `constexpr`, default
arguments, a parameter of enumeration, pointer or dependent type, a reference
result, a signature with `typename`, an alias template or a pointer to a function, and the bodies that
retained_templates.py lists. Declarations, overloads and calls stay with the
other modules.

The body is bound in the scope of the complete class, with the template
parameters declared between the class and the function parameters. One that no
call instantiates is not checked ([temp.res]/8). A definition outside the class
belongs here only if the template has a pack (parameter_packs.py).
"""
from pcc.frontends.cpp.deduced_results import bind_template
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Scope, Symbol, retained_serial


def ahead(parser, definition, parameters):
    """Whether the in-class definition or declaration of a member template ahead is of this lane."""
    from pcc.frontends.cpp.retained_templates import _signature_ahead
    index, specifiers = _signature_ahead(parser, parameters)
    tokens = parser.cursor.tokens
    if specifiers is not None and [token.value for token in tokens[index - 2:index + 1]] == ["=", "delete", ";"]:
        return True
    start = parser.cursor.position
    if any([first.value == "operator" and second.value in ("new", "delete")
            for first, second in zip(tokens[start:index], tokens[start + 1:index])]):
        return True
    return _of_this_lane(parser, parameters, index, specifiers, definition)


def outside_ahead(parser, parameters):
    """Whether `R C::member(...) {` of an ordinary class starts here and this lane has to define the member template."""
    from pcc.frontends.cpp.retained_templates import declarator_ahead
    index, specifiers, opening = declarator_ahead(parser, parameters)
    tokens = parser.cursor.tokens
    if specifiers is None or "operator" in specifiers or tokens[index].value != "{":
        return False
    name = opening - 1
    definition = _qualifier(parser, tokens, name)
    if definition is None:
        return False
    member = definition.scope.names.get(tokens[name].value)
    return (member is not None and member.kind == "function" and any(
                [candidate.bind_signature_type is not None for candidate in member.overloads])
            or _of_this_lane(parser, parameters, index, specifiers, definition))


def _qualifier(parser, tokens, name):
    """The definition of the ordinary class before the `::` at the end of which `name` stands, or None."""
    from pcc.frontends.cpp.declarators import QualifiedName, separator_at
    from pcc.frontends.cpp.types import unqualified
    path, first = [], name
    while first - parser.cursor.position >= 2:
        length = 1 if tokens[first - 1].value == "::" else 2
        if not separator_at(tokens, first - length) or tokens[first - length - 1].kind != "ID":
            break
        first -= length + 1
        path.insert(0, tokens[first])
    symbol, _ = parser.scope.declarator_qualifier(QualifiedName(path, False, tokens[first].coord)) if path else (None, ())
    return getattr(unqualified(symbol.dtype), "definition", None) if symbol is not None and symbol.kind == "type" else None


def _of_this_lane(parser, parameters, index, specifiers, definition):
    from pcc.frontends.cpp.function_arguments import lane_parameter
    from pcc.frontends.cpp.retained_templates import _calls_parameter, _type_names, body_ahead
    from pcc.frontends.cpp.template_defaults import has_default
    tokens = parser.cursor.tokens
    if specifiers is None or tokens[index].value not in ("{", ";"):
        return False
    return (getattr(definition.dtype, "instantiation", None) is not None
            or bool(specifiers & {"constexpr", "typename", "default argument", "&", "&&", "array reference", "noexcept",
                                  "class object", "class result", "callback", "forwarding reference"})
            or any(map(has_default, parameters)) or any(map(lane_parameter, parameters))
            or tokens[index].value == "{" and (_calls_parameter(parser, index, _type_names(parameters))
                                               or body_ahead(parser, index, parameters)))


def retain(parser, definition, symbol, parameter_symbols, outside=False):
    from pcc.frontends.cpp.inline_constructors import collect_body
    if symbol.defined and not outside:  # declare_member_template() has checked a definition outside the class.
        raise CppDiagnostic("cpp.redefinition", "member template already defined", symbol.coord)
    symbol.defined = True
    retain_tokens(parser, definition, symbol, parameter_symbols, collect_body(parser))


def retain_deleted(parser, definition, symbol, parameter_symbols):
    """[dcl.fct.def.delete]: `= delete;` after a member template, which only overload resolution uses."""
    if symbol.defined:
        raise CppDiagnostic("cpp.redefinition", "member template already defined", symbol.coord)
    for expected in ("=", "delete", ";"):
        parser._expect(expected)
    symbol.defined = True
    retain_tokens(parser, definition, symbol, parameter_symbols, ())


def retain_tokens(parser, definition, symbol, parameter_symbols, tokens):
    from pcc.frontends.cpp.retained_templates import declare
    instantiation = getattr(definition.dtype, "instantiation", None)
    symbol.definition_serial = (parser.kept_definition.serial if parser.kept_definition is not None
                                else retained_serial(definition.scope) if instantiation is None
                                else instantiation.pattern.definition_serial)
    symbol.parameter_symbols, symbol.class_definition = parameter_symbols, definition
    symbol.definition_scope = definition.scope
    declare(parser, symbol)
    symbol.retained_body = tuple(tokens)
    bind_template(parser, symbol)


def instantiate_body(parser, instance, request_coord):
    if instance.bound_definition is not None:
        return instance.bound_definition
    from pcc.frontends.cpp.class_template_members import has_tu_local_type
    from pcc.frontends.cpp.member_template_instances import concrete_type
    from pcc.frontends.cpp.members import object_pointer_type
    from pcc.frontends.cpp.retained_class_templates import enter, leave, parameter_scope
    origin, arguments = instance.template_origin, instance.template_arguments
    types = (arguments + tuple(getattr(instance.class_owner, "template_arguments", ()) or ())
             + (instance.dtype,) + instance.parameters)
    if not instance.internal_linkage and (instance.class_owner.closure is not None or has_tu_local_type(types)):
        # No other unit can name this specialization.
        instance.internal_linkage = True
    scope = parameter_scope(origin.class_definition.scope, origin.body_parameters, arguments)
    body_scope = Scope(scope)
    body_scope.forbidden_redeclarations = frozenset(scope.names)
    tokens = origin.member_tokens if origin.retained_body is None else origin.retained_body
    saved = enter(parser, tokens, body_scope, scope, origin.definition_serial)
    try:
        parameters, declarations, this = [], [], None
        if not instance.method_static:
            this = Symbol("this", "value", origin.coord, c_name=parser._local_projection_name("this"),
                          dtype=object_pointer_type(instance))
            declarations.append(parser._decl(this.c_name, this.dtype, this.coord))
        for index, (source, dtype) in enumerate(zip(origin.parameter_symbols, instance.parameters)):
            coord = origin.coord if source is None else source.coord
            if source is not None:  # A top-level const is not in the signature.
                dtype = concrete_type(parser, source.dtype, arguments)
            if dtype == "void":
                raise CppDiagnostic("cpp.invalid-parameter", "substitution formed a void parameter", coord)
            if source is None:
                parameters.append(None)
                declarations.append(parser._decl("__pcc_cpp_unnamed_" + str(index), dtype, coord))
                continue
            symbol = body_scope.declare(Symbol(source.name, "value", coord, dtype=dtype,
                                               c_name=parser._local_projection_name(source.name)))
            parameters.append(symbol)
            declarations.append(parser._decl(symbol.c_name, dtype, coord))
        from pcc.frontends.cpp.empty_values import split_parameters
        hidden = declarations[:1] if this is not None else []
        declarations, instance.parameter_objects = split_parameters(
            parser, declarations[len(hidden):], parameters, instance.parameters)
        declarations = hidden + declarations
        from pcc.frontends.cpp.class_result_declarations import specialized_declaration
        declaration = specialized_declaration(parser, instance, declarations, origin.coord)
        instance.explicit_inline = True
        if instance.internal_linkage:
            declaration.storage = ["static"]
        else:
            instance.definition_linkage = declaration.definition_linkage = "external_odr"
        function = parser._bind_function_body(instance, instance.dtype, body_scope, parameters, declaration,
                                              this, origin.class_definition, origin.coord)
        if parser._peek().kind != "EOF":
            raise CppDiagnostic("cpp.unsupported.syntax", "unexpected member template body tail", parser._peek().coord)
        return function
    except CppDiagnostic as error:
        raise CppDiagnostic(error.code, error.message + " (while instantiating " + instance.c_name
                            + " requested at " + str(request_coord) + ")", error.coord)
    finally:
        leave(parser, saved)
