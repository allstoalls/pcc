"""`{.member = value}`, C++20 [dcl.init.aggr]/3.1, [over.ics.list]/2.

Only an aggregate class takes such a list. The designators name direct members
in the order of their declaration, each at most once. A member without a clause
gets its default initializer, or `{}`. The compilers accept the form in C++17 too.

Explicit gaps: members of an anonymous union.
"""
from pcc.frontends.cpp.classes import is_class_type, require_complete
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.initializers import ListInitializer
from pcc.frontends.cpp.types import unqualified


class Omitted(ListInitializer):
    """The place of a member that the list does not name."""

    def __init__(self, coord):
        super().__init__([], coord)


def ordered(initializer, dtype):
    """The clauses in the order of the members of `dtype`, without designators."""
    if initializer.designators is None:
        return initializer
    owner = unqualified(dtype)
    if not is_class_type(owner):
        raise CppDiagnostic("cpp.invalid-designator", "designators need an aggregate class", initializer.coord)
    require_complete(owner, initializer.coord)
    if not owner.definition.aggregate:
        raise CppDiagnostic("cpp.invalid-designator", "designators need an aggregate class", initializer.coord)
    members = owner.definition.elements
    direct = len(members) - len(owner.definition.members)
    clauses, position = [], 0
    for token, clause in zip(initializer.designators, initializer.values):
        index = next((index for index, member in enumerate(members) if index >= direct and member.name == token.value), None)
        if index is None and any(member.name == "<unnamed>" for member in members):
            raise CppDiagnostic("cpp.unsupported.designators",
                                "a designator of a member of an anonymous union is not implemented", token.coord)
        if index is None:
            raise CppDiagnostic("cpp.invalid-designator",
                                "'" + token.value + "' is not a direct member of the class", token.coord)
        if owner.is_union:
            if clauses:
                raise CppDiagnostic("cpp.too-many-initializers", "a union takes at most one initializer", token.coord)
            result = ListInitializer([clause], initializer.coord)
            result.union_member = members[index]
            clauses.append(result)
            continue
        if index < position:
            raise CppDiagnostic("cpp.invalid-designator",
                                "designators must follow the order of the members", token.coord)
        clauses += [Omitted(token.coord) for _ in range(index - position)] + [clause]
        position = index + 1
    return clauses[0] if owner.is_union else ListInitializer(clauses, initializer.coord)
