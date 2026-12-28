"""Static data members of explicit specializations, defined in a namespace.

N4659 [temp.expl.spec]/5: a member of an explicitly specialized class is defined
like a member of an ordinary class, without `template <>`:
`const float limits<float>::nan = value;`. [depr.static_constexpr] also permits
`constexpr T C<arguments>::m;`, which defines nothing new, for a member of any
specialization.

The same declaration of a member that a class template gives a specialization
needs `template <>` and is itself an explicit specialization. That, and member
functions of explicit specializations defined outside their class, stay
explicit gaps.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic


def ahead(parser):
    """Whether `specifiers name<...>::member` starts here, as an object and not a function."""
    tokens, index = parser.cursor.tokens, parser.cursor.position
    depth, member = 0, None
    while tokens[index].kind != "EOF":
        value = tokens[index].value
        if not depth and value == "operator":
            # An operator-function-id cannot name a static data member.
            # Its <, > or >> belongs to the name, not a template argument
            # list that extends the lookahead into the following declaration.
            return False
        if not depth and value in ("=", ";", "{", "(", "[", ","):
            break
        depth += {"<": 1, ">": -1, ">>": -2}.get(value, 0)
        if not depth and value == ">" and tokens[index + 1].value in (":", "::"):
            member = index + (2 if tokens[index + 1].value == "::" else 3)
        index += 1
    return member == index - 1 and tokens[index].value != "("


def define(parser):
    """The definition to emit, or None for a redeclaration."""
    from pcc.frontends.cpp.classes import require_complete
    from pcc.frontends.cpp.static_data_members import parse_static_data_member
    constexpr = storage = owner = None
    while parser._peek().value in ("constexpr", "static", "extern", "inline"):
        specifier = parser.cursor.take()
        if specifier.value == "constexpr" and constexpr is None:
            constexpr = specifier
        elif specifier.value in ("static", "extern") and storage is None:
            storage = specifier
        else:
            raise CppDiagnostic("cpp.unsupported.template-id-declarators",
                                "this specifier of a static data member definition is not implemented", specifier.coord)
    dtype = parser._type(check_lowering=False)

    def member_name():
        nonlocal owner
        owner = _owner(parser)
        return parser._identifier()

    name, dtype = parser._declarator(dtype, parse_name=member_name)
    require_complete(owner, name.coord)
    if constexpr is None:
        instantiation = getattr(owner, "instantiation", None)
        if instantiation is None or not instantiation.pattern.full_specialization:
            raise CppDiagnostic("cpp.unsupported.explicit-specializations",
                                "a static member of an implicit instantiation is not defined this way", name.coord)
    return parse_static_data_member(parser, name, dtype, storage, None, owner.definition, constexpr=constexpr)


def _owner(parser):
    """`qualifier::name<arguments>::`, as the class that it names."""
    from pcc.frontends.cpp.class_templates import specialize
    from pcc.frontends.cpp.declarators import _scope_separator
    name = parser._name()
    template = parser.scope.resolve_name(name)
    if template is None or template.kind != "class-template":
        raise CppDiagnostic("cpp.unsupported.template-id-declarators",
                            "this declaration of a static data member is not implemented", name.coord)
    owner = specialize(parser, template, name.coord)
    enclosing = template.owner
    while enclosing is not None and enclosing is not parser.scope:
        enclosing = enclosing.parent
    if enclosing is None:
        raise CppDiagnostic("cpp.member-definition-namespace",
                            "member definition is not in an enclosing namespace", name.coord)
    if _scope_separator(parser.cursor) is None:
        raise CppDiagnostic("cpp.unsupported.template-id-declarators",
                            "this declaration of a static data member is not implemented", name.coord)
    return owner
