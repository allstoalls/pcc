"""Explicit instantiations of function templates, member templates and classes.

N4659 [temp.explicit], [temp.deduct.decl]. `template R f<A>(P);` selects the
one specialization of a visible template whose type is exactly the declared
type, and requests its definition from the registry that calls use. No call
has to follow: the unit still defines the function.

`template class C<A>;` gives the unit the members of the specialization that
are defined here ([temp.explicit]/10). `extern template class C<A>;` says that
another unit has them. This one may still define those that it uses. The same
holds for `extern template R f<A>(P);`.

`template R C::f<A>(P);` names a member template of an ordinary class. Members
that are no templates and variable templates stay explicit gaps.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic, SubstitutionFailure
from pcc.frontends.cpp.sema import Scope, function_specialization
from pcc.frontends.cpp.templates import deduce, same_type
from pcc.frontends.cpp.types import unqualified


def ahead(parser):
    tokens, index = parser.cursor.tokens, parser.cursor.position
    return tokens[index].value == "template" and tokens[index + 1].value != "<"


def _unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.explicit-instantiation", message, coord)


def matching_specializations(parser, group, parameters, result, explicit, qualifiers=None):
    """The specializations with this type. `qualifiers` has the const and the reference qualifier of a member."""
    from pcc.frontends.cpp.member_template_instances import make_candidate
    from pcc.frontends.cpp.parameter_packs import expanded
    found = []
    for origin in expanded(group, parameters, explicit).overloads:
        if not origin.template_parameters or qualifiers is not None and (
                qualifiers != (origin.method_const, origin.method_ref_qualifier)):
            continue
        bindings = deduce(origin, parameters, explicit, parser.types, unbound_is_nonviable=True, result=result)
        if bindings is None:
            continue
        try:
            specialization = (function_specialization(origin, bindings, explicit) if qualifiers is None
                              else make_candidate(parser, origin, bindings))
        except SubstitutionFailure:
            continue
        if (same_type(specialization.dtype, result) and len(specialization.parameters) == len(parameters)
                and all(same_type(unqualified(first), unqualified(second))
                        for first, second in zip(specialization.parameters, parameters))):
            found.append(specialization)
    return found


def member_qualifiers(parser):
    """The const and the reference qualifier after the parameters of a member function."""
    const = parser._accept("const") is not None
    if parser._peek().value == "volatile":
        raise CppDiagnostic("cpp.unsupported.explicit-specialization", "a volatile member function is not implemented",
                            parser._peek().coord)
    reference = parser.cursor.take().value if parser._peek().value in ("&", "&&") else None
    return const, reference


def _check_scope(parser, name, origin):
    """[temp.explicit]/3: where the instantiation may appear."""
    scope = parser.scope
    if len(name.parts) == 1 and not name.global_scope:
        owner = origin.owner
        while owner is not scope and owner.inline and owner.parent is not None:
            owner = owner.parent
        valid = owner is scope
    else:
        owner = origin.owner
        while owner is not None and owner is not scope:
            owner = owner.parent
        valid = owner is not None
    if not valid:
        raise CppDiagnostic("cpp.invalid-explicit-instantiation",
                            "an explicit instantiation requires an enclosing namespace of its template", name.coord)


def declaration_ahead(parser):
    tokens, index = parser.cursor.tokens, parser.cursor.position
    return tokens[index].value == "extern" and tokens[index + 1].value == "template"


def parse_declaration(parser):
    """`extern template class C<A>;` or `extern template R f<A>(P);`"""
    parser._expect("extern")
    keyword = parser._expect("template")
    if parser._peek().value in ("class", "struct", "union"):
        _class(parser, keyword)
        parser._expect(";")
    else:
        _function(parser)


def _class(parser, keyword):
    """The specialization that the declaration ahead names."""
    from pcc.frontends.cpp.class_templates import specialize
    parser.cursor.take()
    while parser._peek().value == "__attribute__":
        parser._inert_attribute()
    name = parser._name()
    template = parser.scope.resolve_name(name)
    if template is None or template.kind != "class-template":
        raise CppDiagnostic("cpp.invalid-explicit-instantiation",
                            "'" + str(name.parts[-1]) + "' does not name a class template", name.coord)
    _check_scope(parser, name, template)
    return specialize(parser, template, keyword.coord)


def _instantiate_class(parser, keyword):
    from pcc.frontends.cpp.classes import require_complete
    dtype = _class(parser, keyword)
    parser._expect(";")
    require_complete(dtype, keyword.coord)
    if dtype.instantiation.pattern.full_specialization:
        return None  # [temp.explicit]/4
    if dtype in parser.explicit_class_instantiations:
        raise CppDiagnostic("cpp.redefinition", "duplicate explicit instantiation of '" + dtype.name + "'",
                            keyword.coord)
    parser.explicit_class_instantiations.add(dtype)
    dtype.instantiation.request_all(parser)
    for symbol in dtype.definition.scope.names.values():
        if symbol.kind == "value" and symbol.template_definition is not None:
            symbol.template_definition()
    return None


def parse(parser):
    keyword = parser._expect("template")
    if parser.language_linkage == "C":
        raise CppDiagnostic("cpp.template-c-linkage", "templates cannot have C language linkage", keyword.coord)
    while parser._peek().value == "__attribute__":
        parser._inert_attribute()
    if parser._peek().value in ("class", "struct", "union"):
        return _instantiate_class(parser, keyword)
    selected, name = _function(parser)
    origin = selected.template_origin
    member = getattr(origin, "class_owner", None) is not None
    if origin.retained_body is None and origin.pattern is None and getattr(origin, "member_tokens", None) is None:
        raise CppDiagnostic("cpp.template-definition", "an explicit instantiation requires the template's definition",
                            name.coord)
    if selected in parser.explicit_instantiations:
        raise CppDiagnostic("cpp.redefinition", "duplicate explicit instantiation of '" + selected.name + "'", name.coord)
    parser._check_call_value_abi(selected, name.coord)
    if origin.retained_body is not None and not member:
        from pcc.frontends.cpp.retained_templates import require_specialization
        require_specialization(parser, selected, name.coord)
    from pcc.frontends.cpp.explicit_specializations import ExplicitSpecialization
    entry = parser.instance_registry.get((origin, selected.template_arguments))
    if entry is not None and isinstance(entry.context, ExplicitSpecialization):
        return None  # [temp.explicit]/4
    entry = parser.instance_registry.request((origin, selected.template_arguments), selected, context=name.coord)
    parser.explicit_instantiations.add(entry.value)
    return None


def _function(parser):
    """The specialization that `R f<A>(P);` or `R C::f<A>(P);` names, and that name."""
    while parser._peek().value == "__attribute__":
        parser._inert_attribute()
    token = parser._peek()
    if token.value in ("inline", "constexpr", "static", "extern"):
        raise CppDiagnostic("cpp.invalid-explicit-instantiation",
                            "an explicit instantiation cannot use the '" + token.value + "' specifier", token.coord)
    result = parser._abstract_pointer_type(parser._type(check_lowering=False))
    name = parser._name()
    group = parser.scope.resolve_name(name)
    if group is not None and group.kind == "variable-template":
        _unsupported(name.coord, "explicit instantiation of a variable template is not implemented")
    if group is None or group.kind != "function" or not any(
            candidate.template_parameters for candidate in group.overloads):
        raise CppDiagnostic("cpp.invalid-explicit-instantiation",
                            "'" + str(name.parts[-1]) + "' does not name a function template", name.coord)
    owner = getattr(group, "class_owner", None)
    if owner is not None and getattr(owner, "instantiation", None) is not None:
        _unsupported(name.coord, "explicit instantiation of this member function is not implemented")
    explicit = parser._explicit_template_arguments(allow_class_types=True) if parser._peek().value == "<" else None
    if parser._peek().value != "(":
        _unsupported(parser._peek().coord, "only function template instantiations are implemented")
    parser._expect("(")
    parameters, parent = [], parser.scope
    parser.scope = Scope(parent if owner is None else owner.definition.scope)
    try:
        parser._parameter_clause(parameters, [], check_lowering=False)
    finally:
        parser.scope = parent
    parser._expect(")")
    qualifiers = None if owner is None else member_qualifiers(parser)
    from pcc.frontends.cpp.exception_specifications import parse_exception_specification
    parse_exception_specification(parser)
    parser._expect(";")
    found = matching_specializations(parser, group, tuple(dtype for _name, dtype in parameters), result, explicit,
                                     qualifiers)
    if not found:
        raise CppDiagnostic("cpp.no-matching-function",
                            "no specialization of '" + group.name + "' has the instantiated type", name.coord)
    if len(found) > 1:
        _unsupported(name.coord, "partial ordering of explicitly instantiated templates is not implemented")
    _check_scope(parser, name, found[0].template_origin)
    return found[0], name
