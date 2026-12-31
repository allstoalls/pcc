"""Explicit instantiations of function templates, member templates and classes.

N4659 [temp.explicit], [temp.deduct.decl]. `template R f<A>(P);` selects the
one specialization of a visible template whose type is exactly the declared
type, and requests its definition from the registry that calls use. No call
has to follow: the unit still defines the function.

`template class C<A>;` gives the unit the members of the specialization that
are defined here ([temp.explicit]/10). `extern template class C<A>;` says that
another unit has them. This one may still define those that it uses. The same
holds for `extern template R f<A>(P);`.

`template R C::f<A>(P);` names a member template of a class, and `template C::C(P);`
its constructor template. `template R C<A>::f(P);` and `template R C<A>::m;` name
members of a specialization. Variable templates stay explicit gaps.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic, SubstitutionFailure
from pcc.frontends.cpp.inheritance import unchecked_access
from pcc.frontends.cpp.sema import Scope, function_specialization
from pcc.frontends.cpp.templates import deduce, forms_aliases, same_type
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
    found, mismatch = [], None
    for origin in expanded(group, parameters, explicit).overloads:
        if not origin.template_parameters or qualifiers is not None and (
                qualifiers != (origin.method_const, origin.method_ref_qualifier)):
            continue
        try:
            bindings = deduce(origin, parameters, explicit, parser.types, unbound_is_nonviable=True, result=result)
            if bindings is not None and not forms_aliases(origin, bindings):
                bindings = None
        except CppDiagnostic as error:
            if error.code.startswith("cpp.unsupported."):
                raise
            bindings, mismatch = None, error  # [temp.arg.explicit]/2: the arguments are those of another template.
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
    if mismatch is not None and not found:
        raise mismatch
    from pcc.frontends.cpp.template_ordering import most_specialized
    return most_specialized(found)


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
        return _check_enclosing(parser, name, origin.owner)
    if not valid:
        raise CppDiagnostic("cpp.invalid-explicit-instantiation",
                            "an explicit instantiation requires an enclosing namespace of its template", name.coord)


def _check_enclosing(parser, name, owner):
    while owner is not None and owner is not parser.scope:
        owner = owner.parent
    if owner is None:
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
    with unchecked_access(parser):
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
    dtype.instantiation.instantiate_explicitly(parser)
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
    origin = getattr(selected, "template_origin", None)
    if _defined(selected, origin):
        return _instantiate(parser, selected, origin, name)
    if selected in [other for other, _origin, _name in parser.awaiting_instantiations]:
        raise CppDiagnostic("cpp.redefinition", "duplicate explicit instantiation of '" + selected.name + "'", name.coord)
    parser.awaiting_instantiations.append((selected, origin, name))
    return None


def _defined(selected, origin):
    """Whether the unit has defined the template, or the member of a class template, so far."""
    if origin is not None:
        return (origin.retained_body is not None or origin.pattern is not None
                or getattr(origin, "member_tokens", None) is not None)
    if selected.kind == "value":
        selected.bind_constant()
        return selected.template_definition is not None or selected.defined
    from pcc.frontends.cpp.outside_members import has_body
    return selected.defined if selected.class_template_instance is None else has_body(selected)


def finish(parser):
    """[temp.point]/8: the end of the unit is a point of instantiation too, so the definition can follow."""
    for selected, origin, name in parser.awaiting_instantiations:
        if not _defined(selected, origin):
            raise CppDiagnostic("cpp.template-definition", "an explicit instantiation requires the "
                                + ("member" if origin is None else "template") + "'s definition", name.coord)
        _instantiate(parser, selected, origin, name)


def _instantiate(parser, selected, origin, name):
    if origin is None:
        return _instantiate_member(parser, selected, name)
    member = getattr(origin, "class_owner", None) is not None
    known = parser.instance_registry.get((origin, selected.template_arguments))
    if (selected if known is None else known.value) in parser.explicit_instantiations:
        raise CppDiagnostic("cpp.redefinition", "duplicate explicit instantiation of '" + selected.name + "'", name.coord)
    parser._check_call_value_abi(selected, name.coord)
    if origin.retained_body is not None and not member:
        from pcc.frontends.cpp.retained_templates import require_specialization
        require_specialization(parser, selected, name.coord)
    from pcc.frontends.cpp.explicit_specializations import ExplicitSpecialization
    entry = parser.instance_registry.get((origin, selected.template_arguments))
    if entry is not None and isinstance(entry.context, ExplicitSpecialization):
        return None  # [temp.explicit]/4
    if getattr(origin, "constructor", False):
        selected.class_template_instance.request(parser, name.coord)
        parser.explicit_instantiations.add(parser.instance_registry.get((origin, selected.template_arguments)).value)
        return None
    entry = parser.instance_registry.request((origin, selected.template_arguments), selected, context=name.coord)
    parser.explicit_instantiations.add(entry.value)
    return None


def _constructors(parser):
    """The constructors of the class that `C::C` names, that name, and the class if it is a specialization."""
    from pcc.frontends.cpp.classes import require_complete
    from pcc.frontends.cpp.declarators import QualifiedName, parse_qualified_name
    name = parse_qualified_name(parser.cursor, parser._identifier)
    target, _ = parser.scope.declarator_qualifier(QualifiedName(name.tokens[:-1], name.global_scope, name.coord))
    owner = unqualified(target.dtype)
    require_complete(owner, name.coord)
    named = owner if getattr(owner, "instantiation", None) is not None else None  # through a typedef
    return owner.definition.constructors, name, named


def _function(parser):
    """The specialization that `R f<A>(P);` or `R C::f<A>(P);` names, and that name."""
    while parser._peek().value == "__attribute__":
        parser._inert_attribute()
    token, named = parser._peek(), None
    if token.value in ("inline", "constexpr", "static", "extern"):
        raise CppDiagnostic("cpp.invalid-explicit-instantiation",
                            "an explicit instantiation cannot use the '" + token.value + "' specifier", token.coord)
    from pcc.frontends.cpp.constructors import constructor_ahead
    with unchecked_access(parser):
        if _names_special_member(parser):
            result, (group, name, named) = "void", _specialization_member(parser)
        elif constructor_ahead(parser):
            result, (group, name, named) = "void", _constructors(parser)
        else:
            result = parser._abstract_pointer_type(parser._type(check_lowering=False))
            if _specialization_ahead(parser) is None:
                name = parser._name()
                group = parser.scope.resolve_name(name)
            else:
                group, name, named = _specialization_member(parser)
    owner = getattr(group, "class_owner", None)
    if owner is not None and getattr(owner, "instantiation", None) is not None:
        named = owner  # A typedef can also name the specialization.
    if named is not None and group is not None and group.kind != "function":
        return _static_member(parser, group, name, result), name
    if group is not None and group.kind == "variable-template":
        _unsupported(name.coord, "explicit instantiation of a variable template is not implemented")
    if group is None or group.kind != "function" or named is None and not any(
            candidate.template_parameters for candidate in group.overloads):
        raise CppDiagnostic("cpp.invalid-explicit-instantiation", "'" + str(name.parts[-1])
                            + "' does not name a " + ("function template" if named is None else "member function"),
                            name.coord)
    owner = getattr(group, "class_owner", None) if named is None else named
    explicit = None
    if parser._peek().value == "<":
        with unchecked_access(parser):
            explicit = parser._explicit_template_arguments(allow_class_types=True)
    if parser._peek().value != "(":
        _unsupported(parser._peek().coord, "only function template instantiations are implemented")
    parser._expect("(")
    parameters, parent = [], parser.scope
    parser.scope = Scope(parent if owner is None else owner.definition.scope)
    parser.scope.unchecked_access = True
    try:
        parser._parameter_clause(parameters, [], check_lowering=False)
    finally:
        parser.scope = parent
    parser._expect(")")
    qualifiers = (None if owner is None or group is owner.definition.constructors or name.parts[-1].startswith("~")
                  else member_qualifiers(parser))
    from pcc.frontends.cpp.exception_specifications import parse_exception_specification
    parse_exception_specification(parser)
    parser._expect(";")
    parameters = tuple(dtype for _name, dtype in parameters)
    found = [] if named is None or explicit is not None else _declared_member(group, parameters, result, qualifiers)
    if found:
        _check_enclosing(parser, name, named.instantiation.declaration_scope)
        return found[0], name
    found = matching_specializations(parser, group, parameters, result, explicit, qualifiers)
    if not found:
        raise CppDiagnostic("cpp.no-matching-function",
                            "no specialization of '" + group.name + "' has the instantiated type", name.coord)
    if len(found) > 1:
        raise CppDiagnostic("cpp.ambiguous-overload",
                            "several specializations of '" + group.name + "' have the instantiated type", name.coord)
    if named is None:
        _check_scope(parser, name, found[0].template_origin)
    else:
        _check_enclosing(parser, name, named.instantiation.declaration_scope)
    return found[0], name


def _specialization_ahead(parser):
    """The end of the nested name at the cursor if it names a class template specialization, or None."""
    from pcc.frontends.cpp.member_pointers import nested_name_end
    start, tokens = parser.cursor.position, parser.cursor.tokens
    end = nested_name_end(tokens, start)
    return end if end is not None and any(token.value == "<" for token in tokens[start:end[0]]) else None


def _names_special_member(parser):
    """Whether `C<A>::C(` or `C<A>::~C(` is at the cursor, or `T::~C(` for another name of a class."""
    from pcc.frontends.cpp.member_pointers import nested_name_end
    end, tokens = _specialization_ahead(parser), parser.cursor.tokens
    if end is None:
        end = nested_name_end(tokens, parser.cursor.position)
        return end is not None and tokens[end[1]].value == "~"
    if tokens[end[1]].value == "~":
        return True
    depth, opening = 0, end[0]
    if tokens[opening - 1].value == ">":
        while True:
            opening -= 1
            depth += {">": 1, ">>": 2, "<": -1}.get(tokens[opening].value, 0)
            if not depth:
                break
    return tokens[end[1]].value == tokens[opening - 1].value and tokens[end[1] + 1].value == "("


def _specialization_member(parser):
    """The member of a specialization that the declarator names, its name and the class."""
    from pcc.frontends.cpp.classes import is_class_type, require_complete
    from pcc.frontends.cpp.declarators import QualifiedName
    from pcc.frontends.cpp.member_pointers import naming_type, nested_name_end
    from pcc.frontends.cpp.operators import declaration_name
    start = parser.cursor.position
    end = nested_name_end(parser.cursor.tokens, start)
    first = parser.cursor.tokens[start]
    special = _names_special_member(parser)
    owner = naming_type(parser, end[0])
    if not is_class_type(owner):
        raise CppDiagnostic("cpp.not-a-class", "the qualifier of a member names no class", first.coord)
    require_complete(owner, first.coord)
    if getattr(owner, "instantiation", None) is None:
        _unsupported(first.coord, "explicit instantiation of a member of this class is not implemented")
    parser.cursor.position = end[1]
    destructor = parser._accept("~") is not None
    token = declaration_name(parser)
    if destructor:
        if token.value not in (owner.name, parser.cursor.tokens[end[0] - 1].value):
            raise CppDiagnostic("cpp.invalid-destructor", "a destructor has the name of its class", token.coord)
        if owner.definition.destructor is None:
            _unsupported(token.coord, "explicit instantiation of an implicit destructor is not implemented")
        token = type(token)(token.kind, "~" + token.value, token.coord)
    name = QualifiedName([first, token], first.value == ":", token.coord)
    if destructor:
        return owner.definition.destructor, name, owner
    return owner.definition.constructors if special else owner.definition.scope.names.get(token.value), name, owner


def _declared_member(group, parameters, result, qualifiers):
    """The member function of a specialization with this type that is no template."""
    return [function for function in getattr(group, "overloads", None) or [group]
            if not function.template_parameters and (qualifiers is None or qualifiers == (
                function.method_const, function.method_ref_qualifier))
            and (qualifiers is None or same_type(function.dtype, result))
            and len(function.parameters) == len(parameters) and all(
                same_type(unqualified(first), unqualified(second))
                for first, second in zip(function.parameters, parameters))]


def _static_member(parser, member, name, dtype):
    """`template T C<A>::m;`"""
    if member.kind != "value" or not same_type(member.dtype, dtype):
        raise CppDiagnostic("cpp.invalid-explicit-instantiation",
                            "'" + str(name.parts[-1]) + "' is no static data member of this type", name.coord)
    parser._expect(";")
    return member


def _instantiate_member(parser, member, name):
    """[temp.explicit]/4, /8: the definition of a member of a specialization is needed here."""
    if member in parser.explicit_instantiations:
        raise CppDiagnostic("cpp.redefinition", "duplicate explicit instantiation of '" + member.name + "'", name.coord)
    if member.kind == "value":
        if member.template_definition is not None:
            member.template_definition()
    elif member.class_template_instance is not None:
        member.class_template_instance.request(parser, name.coord)
    parser.explicit_instantiations.add(member)
    return None
