"""Explicit instantiation definitions of function templates.

N4659 [temp.explicit], [temp.deduct.decl]. `template R f<A>(P);` selects the
one specialization of a visible template whose type is exactly the declared
type, and requests its definition from the registry that calls use. No call
has to follow: the unit still defines the function.

Class templates, member functions, variable templates and explicit
instantiation declarations (`extern template`) stay explicit gaps.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Scope, function_specialization
from pcc.frontends.cpp.templates import deduce, same_type
from pcc.frontends.cpp.types import unqualified


def ahead(parser):
    tokens, index = parser.cursor.tokens, parser.cursor.position
    return tokens[index].value == "template" and tokens[index + 1].value != "<"


def _unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.explicit-instantiation", message, coord)


def matching_specializations(parser, group, parameters, result, explicit):
    found = []
    for origin in group.overloads:
        if not origin.template_parameters:
            continue
        bindings = deduce(origin, parameters, explicit, parser.types, unbound_is_nonviable=True)
        if bindings is None:
            continue
        specialization = function_specialization(origin, bindings, explicit)
        if (same_type(specialization.dtype, result) and len(specialization.parameters) == len(parameters)
                and all(same_type(unqualified(first), unqualified(second))
                        for first, second in zip(specialization.parameters, parameters))):
            found.append(specialization)
    return found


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


def parse(parser):
    keyword = parser._expect("template")
    if parser.language_linkage == "C":
        raise CppDiagnostic("cpp.template-c-linkage", "templates cannot have C language linkage", keyword.coord)
    while parser._peek().value == "__attribute__":
        parser._inert_attribute()
    token = parser._peek()
    if token.value in ("class", "struct", "union"):
        _unsupported(token.coord, "explicit instantiation of a class template is not implemented")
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
    if getattr(group, "class_owner", None) is not None:
        _unsupported(name.coord, "explicit instantiation of a member function is not implemented")
    explicit = parser._explicit_template_arguments(allow_class_types=True) if parser._peek().value == "<" else None
    if parser._peek().value != "(":
        _unsupported(parser._peek().coord, "only function template instantiations are implemented")
    parser._expect("(")
    parameters, parent = [], parser.scope
    parser.scope = Scope(parent)
    try:
        parser._parameter_clause(parameters, [], check_lowering=False)
    finally:
        parser.scope = parent
    parser._expect(")")
    parser._expect(";")
    found = matching_specializations(parser, group, tuple(dtype for _name, dtype in parameters), result, explicit)
    if not found:
        raise CppDiagnostic("cpp.no-matching-function",
                            "no specialization of '" + group.name + "' has the instantiated type", name.coord)
    if len(found) > 1:
        _unsupported(name.coord, "partial ordering of explicitly instantiated templates is not implemented")
    selected = found[0]
    origin = selected.template_origin
    _check_scope(parser, name, origin)
    if origin.retained_body is None and origin.pattern is None:
        raise CppDiagnostic("cpp.template-definition", "an explicit instantiation requires the template's definition",
                            name.coord)
    if selected in parser.explicit_instantiations:
        raise CppDiagnostic("cpp.redefinition", "duplicate explicit instantiation of '" + group.name + "'", name.coord)
    parser._check_call_value_abi(selected, name.coord)
    if origin.retained_body is not None:
        from pcc.frontends.cpp.retained_templates import require_specialization
        require_specialization(parser, selected, name.coord)
        if selected.nonthrowing:
            parser.nonthrowing_definitions.add(selected.c_name)
    from pcc.frontends.cpp.explicit_specializations import ExplicitSpecialization
    entry = parser.instance_registry.get((origin, selected.template_arguments))
    if entry is not None and isinstance(entry.context, ExplicitSpecialization):
        return None  # [temp.explicit]/4
    entry = parser.instance_registry.request((origin, selected.template_arguments), selected, context=name.coord)
    parser.explicit_instantiations.add(entry.value)
    return None
