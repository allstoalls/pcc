"""`using Base::member;` in a class (N4659 [namespace.udecl]).

Lookup in the class already finds the members of its bases, so most of these
declarations change nothing. Where one changes the access of a member, or joins
the member functions of the class, the class gets a view of each member that it
names: a copy of the symbol that belongs to the class and has the access of the
using-declaration. Lookup, overload resolution and access checks see the view.
What uses the selected member then takes `used_member` of the view, and converts
the object to the class that declares it, for which /16 needs no access.
"""
from copy import copy
from dataclasses import dataclass

from pcc.frontends.cpp.base_graph import find_member, is_proper_base
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.types import unqualified


@dataclass(frozen=True)
class UsingDeclaration:
    member: str
    coord: object
    owner: object  # The class before the last `::`.
    access: str


def _unsupported(message, coord):
    raise CppDiagnostic("cpp.unsupported.base-classes", message, coord)


def _last_name(tokens):
    """The identifier of the last part of a nested-name-specifier, without its template arguments."""
    depth, last = 0, None
    for token in tokens:
        if token.kind == "ID" and depth == 0:
            last = token.value
        depth += {"<": 1, ">": -1, ">>": -2}.get(token.value, 0)
    return last


def parse(parser, definition):
    parser._expect("using")
    while True:
        _declarator(parser, definition)
        if parser._accept(",") is None:
            break
    parser._expect(";")


def _declarator(parser, definition):
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.member_pointers import naming_type, nested_name_end
    from pcc.frontends.cpp.operators import declaration_name
    parser._accept("typename")
    coord = parser._peek().coord
    tokens, start = parser.cursor.tokens, parser.cursor.position
    end = nested_name_end(tokens, start)
    if end is None:
        raise CppDiagnostic("cpp.invalid-using-declaration", "a class using-declaration must name a member of a base", coord)
    before = _last_name(tokens[start:end[0]])
    owner = naming_type(parser, end[0])
    parser.cursor.position = end[1]
    if parser._peek().value == "~":
        raise CppDiagnostic("cpp.invalid-using-declaration", "a using-declaration cannot name a destructor", coord)
    member = declaration_name(parser).value
    if parser._peek().value not in (",", ";"):
        _unsupported("this class using-declaration is not implemented", parser._peek().coord)
    if not is_class_type(owner):
        raise CppDiagnostic("cpp.invalid-using-declaration", "a class using-declaration must name a member of a base", coord)
    if member in (before, owner.name):  # [class.qual]/2
        direct = [specifier for specifier in definition.bases if unqualified(specifier.dtype) is owner]
        if not direct:
            raise CppDiagnostic("cpp.invalid-using-declaration", "only a direct base has constructors to inherit", coord)
        if definition.inherits_constructors is not None:
            _unsupported("inheriting the constructors of two bases is not implemented", coord)
        definition.inherits_constructors = direct[0], coord  # inherited_constructors.py
        return
    if not is_proper_base(owner, definition):
        raise CppDiagnostic("cpp.invalid-using-declaration", "a class using-declaration must name a member of a base", coord)
    if member == "operator=":  # The own functions of this class hide it for ordinary lookup.
        found, declaring = _own_assignments(owner), owner
    else:
        found, declaring = find_member(owner, member)
    if found is None:
        raise CppDiagnostic("cpp.no-member", "class '" + owner.name + "' has no member '" + member + "'", coord)
    from pcc.frontends.cpp.inheritance import member_accessible
    for item in found.overloads or ([] if member == "operator=" else [found]):
        if not member_accessible(parser.scope, declaring, getattr(item, "access", "public"), owner):
            raise CppDiagnostic("cpp.member-access", "'" + member + "' is a member that this class cannot use", coord)
    declarations = definition.used_assignments if member == "operator=" else definition.using_declarations
    declarations.append(UsingDeclaration(member, coord, owner, definition.access))


def _own_assignments(owner):
    from pcc.frontends.cpp.classes import require_complete
    require_complete(owner, owner.coord)
    return owner.definition.scope.names.get("operator=") or Symbol("operator=", "function", owner.coord)


def _assignments(parser, owner):
    """The `operator=` functions of a class, with the implicit ones and those of its using-declarations.

    A function without a C name stands for an implicit one that is a C structure copy.
    """
    from pcc.frontends.cpp.implicit_members import assignment_candidates, structure_copies
    group = assignment_candidates(parser, owner)
    found = list(_own_assignments(owner).overloads) + structure_copies(owner) if group is None else list(group.overloads)
    own = [_signature(method) for method in found]
    for item in owner.definition.used_assignments:
        found += [_view(owner.definition, item, method) for method in _assignments(parser, unqualified(item.owner))
                  if _signature(method) not in own]
    return found


def used_assignments(parser, dtype, coord):
    """The candidates for an assignment to a class with a `using Base::operator=;`, or None."""
    owner = unqualified(dtype)
    if getattr(owner, "definition", None) is None or not owner.definition.used_assignments:
        return None
    group = Symbol("operator=", "function", coord)
    group.class_owner, group.access = owner, "public"
    group.overloads = _assignments(parser, owner)
    return group


def assign(parser, lhs, rhs, coord):
    """`lhs = rhs` if a function of a base that the class names in a using-declaration does it, or None."""
    from pcc.frontends.cpp.class_values import assign as assign_class
    from pcc.frontends.cpp.inheritance import base_subobject
    from pcc.frontends.cpp.member_template_calls import call, has_templates, selected_member
    from pcc.frontends.cpp.members import call_member, single_overload
    from pcc.frontends.cpp.operators import assigned_in_order
    from pcc.frontends.cpp.references import ordinary_class_result_context
    group = used_assignments(parser, lhs.dtype, coord) if ordinary_class_result_context(parser) else None
    if group is None:
        return None
    receiver = parser._unary_expression("&", lhs, coord)
    method = selected_member(parser, group, receiver, [rhs], coord)
    if method.used_member is None:
        return None
    if method.used_member.c_name is None:
        parser.scope.check_member_access(method, coord)
        return assign_class(parser, base_subobject(parser, lhs, method.used_member.class_owner, coord), rhs, coord)
    group.overloads = [candidate for candidate in group.overloads
                       if candidate.used_member is not None and candidate.used_member.c_name is not None]
    if has_templates(group):
        return assigned_in_order(parser, lhs, rhs, coord, lambda held: call(
            parser, group, parser._unary_expression("&", lhs, coord), [held], coord))
    return assigned_in_order(parser, lhs, rhs, coord, lambda held: call_member(
        parser, single_overload(group, method, coord), parser._unary_expression("&", lhs, coord), [held], coord))


def declare(definition):
    """Give the class the views that its using-declarations need, after its own members."""
    names = {}
    for item in definition.using_declarations:
        names.setdefault(item.member, []).append(item)
    for name, items in names.items():
        own = definition.scope.names.get(name)
        if own is None and len(items) == 1 and _unchanged(definition, items[0]):
            continue
        for item in items:
            _declare(definition, item)


def _unchanged(definition, item):
    from pcc.frontends.cpp.inheritance import effective_access
    found, declaring = find_member(item.owner, item.member)
    return all([effective_access(definition, declaring, getattr(member, "access", "public")) == item.access
                for member in found.overloads or [found]])


def _view(definition, item, member):
    view = copy(member)
    view.used_member = member.used_member or member  # A base class can have a view itself.
    view.class_owner, view.access, view.owner = definition.dtype, item.access, definition.scope
    return view


def _declare(definition, item):
    names = definition.scope.names
    found, _declaring = find_member(item.owner, item.member)
    group = names.get(item.member)
    if found.kind != "function":
        if group is not None and group.used_member is not (found.used_member or found):
            raise CppDiagnostic("cpp.redeclaration", "'" + item.member + "' is also another member", item.coord)
        names[item.member] = _view(definition, item, found)
        return
    if group is None:
        group = names[item.member] = Symbol(item.member, "function", item.coord)
        group.class_owner, group.access = definition.dtype, "public"
    elif group.kind != "function" or group.class_owner is not definition.dtype:
        raise CppDiagnostic("cpp.redeclaration", "'" + item.member + "' is also another member", item.coord)
    own = [_signature(method) for method in group.overloads if method.used_member is None]
    # [namespace.udecl]/15: a function of the class hides the one of the base with its signature.
    group.overloads.extend([_view(definition, item, method) for method in found.overloads
                            if _signature(method) not in own])


def _signature(method):
    from pcc.frontends.cpp.templates import type_key
    return (len(method.template_parameters), tuple(map(type_key, method.parameters)), method.variadic,
            method.method_const, method.method_ref_qualifier)


def selected(parser, method, receiver, coord):
    """The member function itself, and the pointer to its object for the call."""
    member = method.used_member
    if member is None:
        return method, receiver
    if receiver is not None and not getattr(member, "method_static", False):
        from pcc.frontends.cpp.inheritance import base_pointer
        receiver = base_pointer(parser, receiver, member.class_owner, coord)
    return member, receiver
