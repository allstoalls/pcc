"""Explicit specializations of function templates, declared in a namespace.

N4659 [temp.expl.spec], [temp.deduct.decl]. `template <> R f<A>(P)` declares
the one specialization of a visible template whose type is exactly the declared
type. It is an ordinary function, not a template: its body is bound where it
stands, and a definition without `inline` is a strong one ([temp.expl.spec]/12).
Calls reach it through the instance registry, which holds it in place of the
specialization that the primary template would give.

A specialization that a use has already requested cannot be declared
afterwards ([temp.expl.spec]/6). It is `constexpr` or deleted only if it says so
itself, whatever the primary template is. A `constexpr` one is implicitly inline
([temp.expl.spec]/12). Its exception specification must be that of the
template ([except.spec]/4). `template <> R C::f<A>(P)` specializes a member
template of an ordinary class. Default arguments, conversion functions and
constructors stay explicit gaps.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.explicit_instantiations import matching_specializations, member_qualifiers
from pcc.frontends.cpp.inheritance import unchecked_access
from pcc.frontends.cpp.sema import Scope, Symbol


def _unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.explicit-specialization", message, coord)


class ExplicitSpecialization:
    """The registry context of a specialization that this unit declares itself."""

    def __init__(self, coord):
        self.coord = coord
        self.declared = self.defined = False


def _specifiers(parser):
    """Whether the specialization is inline and whether it is constexpr."""
    inline = constexpr = None
    while parser._peek().value in ("inline", "constexpr", "static", "extern", "__attribute__"):
        token = parser._peek()
        if token.value == "__attribute__":
            parser._inert_attribute()
        elif token.value == "inline":
            if inline is not None:
                raise CppDiagnostic("cpp.duplicate-specifier", "duplicate inline", token.coord)
            inline = parser.cursor.take()
        elif token.value == "constexpr":
            if constexpr is not None:
                raise CppDiagnostic("cpp.duplicate-constexpr-specifier",
                                    "constexpr may occur only once in a declaration", token.coord)
            constexpr = parser.cursor.take()
        else:
            raise CppDiagnostic("cpp.invalid-storage-specifier",
                                "an explicit specialization cannot have a storage class", token.coord)
    return inline is not None or constexpr is not None, constexpr is not None


def check_scope(scope, name, origin):
    """[temp.expl.spec]/2: an explicit specialization is declared in a namespace that encloses the template."""
    owner = origin.owner
    while owner is not None and owner is not scope:
        if len(name.parts) == 1 and not name.global_scope and not owner.inline:
            owner = None
            break
        owner = owner.parent
    if owner is None:
        raise CppDiagnostic("cpp.invalid-explicit-specialization",
                            "an explicit specialization requires an enclosing namespace of its template", name.coord)


def parse(parser):
    """After `template <>`: the declaration to emit, or None."""
    from pcc.frontends.cpp.outside_members import define_function, member_ahead
    start = parser._peek().coord
    if parser.scope.kind != "namespace":
        _unsupported(start, "explicit specializations of members are not implemented")
    if member_ahead(parser):
        return define_function(parser, explicit=True)
    inline, constexpr = _specifiers(parser)
    from pcc.frontends.cpp.constructors import constructor_ahead
    if constructor_ahead(parser):
        _unsupported(parser._peek().coord, "an explicit specialization of a constructor is not implemented")
    with unchecked_access(parser):
        result = parser._abstract_pointer_type(parser._type(check_lowering=False))
        name = parser._name()
    if parser._peek().value in (":", "::"):
        _unsupported(name.coord, "explicit specializations of members are not implemented")
    with unchecked_access(parser):
        group = parser.scope.resolve_name(name)
    if group is not None and group.kind in ("class-template", "type"):
        _unsupported(name.coord, "explicit specializations of members are not implemented")
    if group is not None and group.kind == "variable-template":
        from pcc.frontends.cpp.retained_variable_templates import specialize
        check_scope(parser.scope, name, group)
        if inline and not constexpr:
            _unsupported(name.coord, "an inline specialization of this variable template is not implemented")
        return specialize(parser, group, name, result, constexpr)
    if group is None or group.kind != "function" or not any(
            candidate.template_parameters for candidate in group.overloads):
        raise CppDiagnostic("cpp.invalid-explicit-specialization",
                            "'" + str(name.parts[-1]) + "' does not name a function template", name.coord)
    owner = getattr(group, "class_owner", None)
    from pcc.frontends.cpp.operators import OPERATOR_CODES
    if owner is not None and (getattr(owner, "instantiation", None) is not None or not (
            str(name.parts[-1]).isidentifier() or str(name.parts[-1]) in OPERATOR_CODES)):
        _unsupported(name.coord, "an explicit specialization of this member is not implemented")
    explicit = None
    if parser._peek().value == "<":
        with unchecked_access(parser):
            explicit = parser._explicit_template_arguments(allow_class_types=True)
    if parser._peek().value != "(":
        _unsupported(parser._peek().coord, "only explicit specializations of function templates are implemented")
    parser._expect("(")
    parameters, symbols, parent = [], [], parser.scope
    parameter_scope = parser.scope = Scope(parent if owner is None else owner.definition.scope)
    parameter_scope.unchecked_access = True
    try:
        parser._parameter_clause(parameters, symbols, check_lowering=False)
    finally:
        parser.scope, parameter_scope.unchecked_access = parent, False
    parser._expect(")")
    qualifiers = None if owner is None else member_qualifiers(parser)
    from pcc.frontends.cpp.deleted_functions import ahead as deleted_ahead
    from pcc.frontends.cpp.exception_specifications import parse_exception_specification
    nonthrowing = bool(parse_exception_specification(parser))
    if parser._peek().value not in (";", "{") and not deleted_ahead(parser):
        _unsupported(parser._peek().coord, "this explicit specialization is not implemented")
    found = matching_specializations(parser, group, tuple(dtype for _, dtype in parameters), result, explicit, qualifiers)
    if not found:
        raise CppDiagnostic("cpp.no-matching-function",
                            "no specialization of '" + group.name + "' has the declared type", name.coord)
    if len(found) > 1:
        raise CppDiagnostic("cpp.ambiguous-overload",
                            "several specializations of '" + group.name + "' have the declared type", name.coord)
    return _declare(parser, found[0], name, inline, constexpr, nonthrowing, parameters, symbols, parameter_scope)


def _declare(parser, selected, name, inline, constexpr, nonthrowing, parameters, symbols, parameter_scope):
    from pcc.frontends.cpp.deleted_functions import ahead as deleted_ahead, finish as finish_deleted
    origin, coord = selected.template_origin, name.coord
    check_scope(parser.scope, name, origin)
    if origin.noreturn:
        _unsupported(coord, "an explicit specialization of a function that does not return is not implemented")
    key = (origin, selected.template_arguments)
    entry = parser.instance_registry.get(key)
    if entry is None and key not in parser.constant_calls.used:
        parser._check_call_value_abi(selected, coord)
        if origin.bind_signature_type is not None:
            from pcc.frontends.cpp.retained_templates import require_specialization
            require_specialization(parser, selected, coord)
        selected.deleted_template = False  # Only `= delete` here deletes it.
        entry = parser.instance_registry.request(key, selected, ExplicitSpecialization(coord))
        selected.explicit_inline = inline
        selected.constexpr_function = constexpr
        selected.coord = coord
        selected.explicitly_specialized = True
        parser.function_projection_names.add(selected.c_name)
    elif entry is None or not isinstance(entry.context, ExplicitSpecialization):
        raise CppDiagnostic("cpp.specialization-after-instantiation",
                            "this explicit specialization of '" + origin.name + "' follows a use of it", coord)
    selected, state = entry.value, entry.context
    if selected.constexpr_function != constexpr:
        raise CppDiagnostic("cpp.conflicting-constexpr", "function declarations must agree on constexpr", coord)
    if selected.nonthrowing != nonthrowing:
        raise CppDiagnostic("cpp.conflicting-exception-specification",
                            "function declarations have different exception specifications", coord)
    if deleted_ahead(parser):
        finish_deleted(parser, selected, coord, redeclaration=state.declared)
        state.defined = True
        return None
    state.declared = True
    if parser._peek().value == ";":
        parser.cursor.take()
        if not inline:
            return _prototype(parser, selected, parameters, symbols, coord)[0]
        return None
    if state.defined:
        raise CppDiagnostic("cpp.redefinition", "redefinition of '" + origin.name + "'", coord)
    state.defined = True
    for symbol in symbols:
        if symbol is not None:
            symbol.c_name = parser._local_projection_name(symbol.name)
    this, owner = _this(parser, selected, coord), getattr(selected, "class_owner", None)
    declaration, objects = _prototype(parser, selected, parameters, symbols, coord, this)
    selected.parameter_objects = objects
    selected.defined = True
    if inline and not selected.internal_linkage:
        selected.explicit_inline = True
        selected.definition_linkage = declaration.definition_linkage = "external_odr"
    parsing = parser.parsing_template
    parser.parsing_template = False
    try:
        from pcc.frontends.cpp.constant_calls import bind_body
        return bind_body(parser, selected, parameter_scope.parent, symbols,
                         lambda: parser._bind_function_body(selected, selected.dtype, parameter_scope, symbols,
                                                            declaration, this,
                                                            None if owner is None else owner.definition, coord))
    finally:
        parser.parsing_template = parsing


def _this(parser, selected, coord):
    """The object parameter of a member function that is not static, or None."""
    if getattr(selected, "class_owner", None) is None or selected.method_static:
        return None
    from pcc.frontends.cpp.members import object_pointer_type
    return Symbol("this", "value", coord, c_name=parser._local_projection_name("this"),
                  dtype=object_pointer_type(selected))


def _prototype(parser, selected, parameters, symbols, coord, this=None):
    from pcc.frontends.cpp.empty_values import split_parameters
    declarations = [parser._decl(symbols[index].c_name if symbols[index] is not None
                                 else "__pcc_cpp_unnamed_" + str(index), dtype, coord)
                    for index, (_, dtype) in enumerate(parameters)]
    declarations, objects = split_parameters(parser, declarations, symbols, [dtype for _, dtype in parameters])
    this = this or _this(parser, selected, coord)
    if this is not None:
        declarations.insert(0, parser._decl(this.c_name, this.dtype, coord))
    from pcc.frontends.cpp.class_result_declarations import specialized_declaration
    declaration = specialized_declaration(parser, selected, declarations, coord)
    if selected.internal_linkage:
        declaration.storage = ["static"]
    return declaration, objects


def emit(parser, entry):
    """The definition is already among the declarations of the unit."""
    selected = entry.value
    if not entry.context.defined and (selected.internal_linkage or selected.explicit_inline):
        raise CppDiagnostic("cpp.template-definition",
                            "no other unit can define '" + selected.name + "', and this one has no definition",
                            entry.context.coord)
