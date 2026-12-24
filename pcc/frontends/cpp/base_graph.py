"""The base classes of a class: subobjects, member lookup and access.

N4659 [class.mi], [class.member.lookup], [class.access.base], [class.paths] and
[class.protected]. A route is the sequence of base-specifiers from a class to
one of its base class subobjects. All the routes that end with the same steps
after a virtual base class lead to one subobject.
"""
from dataclasses import dataclass

from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import unqualified

ACCESS_ORDER = {"public": 0, "protected": 1, "private": 2}


@dataclass(frozen=True)
class BaseSpecifier:
    dtype: object
    access: str
    coord: object
    # Whether the base-specifier names a template parameter ([temp.dep]/3).
    dependent: bool = False
    virtual: bool = False


def specifiers(dtype):
    """The direct bases of a class, or of a definition that is not complete, in the order of their declaration."""
    if hasattr(dtype, "bases"):
        return dtype.bases
    definition = getattr(unqualified(dtype), "definition", None)
    return () if definition is None else definition.bases


def direct_bases(dtype):
    return [specifier.dtype for specifier in specifiers(dtype)]


def base_chain(dtype):
    """The proper base classes of a class, each once and after the classes that name it first."""
    found, pending = [], direct_bases(dtype)[::-1]
    while pending:
        current = pending.pop()
        if any([item is current for item in found]):
            continue
        found.append(current)
        pending.extend(direct_bases(current)[::-1])
    return found


def is_proper_base(base, derived):
    base = unqualified(base)
    return any([item is base for item in base_chain(derived)])


def subobject(route):
    """The identity of the base class subobject at the end of a route."""
    start = max([index for index, step in enumerate(route) if step.virtual], default=None)
    if start is None:
        return False, tuple([id(step) for step in route])
    # Specifiers of different classes name the same virtual base class.
    return id(unqualified(route[start].dtype)), tuple([id(step) for step in route[start + 1:]])


def routes(derived, base=None):
    """All routes from a class to its base class subobjects, or to those of the class `base`."""
    base = None if base is None else unqualified(base)
    found, pending = [], [(specifier,) for specifier in specifiers(derived)[::-1]]
    while pending:
        route = pending.pop()
        current = unqualified(route[-1].dtype)
        if base is None or current is base:
            found.append(route)
        pending.extend([(*route, specifier) for specifier in specifiers(current)[::-1]])
    return found


def ambiguous(derived, base):
    return len({subobject(route) for route in routes(derived, base)}) > 1


def route(derived, base, coord):
    """A route to the one subobject of the class `base` ([class.member.lookup]/8)."""
    found = routes(derived, base)
    if not found:
        raise ValueError("a route requires a proper base")
    if len({subobject(item) for item in found}) > 1:
        raise CppDiagnostic("cpp.ambiguous-base", "'" + unqualified(base).name + "' is an ambiguous base of '"
                            + unqualified(derived).name + "'", coord)
    return found[0]


def virtual_bases(dtype):
    """The virtual base classes, direct and indirect, in inheritance graph order."""
    found = []
    for item in routes(dtype):
        base = unqualified(item[-1].dtype)
        if item[-1].virtual and not any([known is base for known in found]):
            found.append(base)
    return found


def construction_order(dtype):
    """The virtual base classes in the order of their initialization ([class.base.init]/13.1)."""
    found = []

    def visit(current):
        for specifier in specifiers(current):
            visit(specifier.dtype)
            base = unqualified(specifier.dtype)
            if specifier.virtual and not any([known is base for known in found]):
                found.append(base)
    visit(dtype)
    return found


def _is_static(symbol):
    if symbol.kind == "function":
        return all([getattr(candidate, "method_static", False) for candidate in symbol.overloads])
    return symbol.kind != "member" or getattr(symbol, "static_member", False)


def find_member(dtype, name, bases=None):
    """[class.member.lookup]: (symbol, the class that declares it), or (None, None).

    `dtype` can be a definition that is not complete. Then only the bases are searched, or only `bases`.
    """
    if hasattr(dtype, "bases"):
        bases = dtype.bases if bases is None else bases
        if len(bases) != 1:
            return _merged(dtype, name, bases)
        dtype = bases[0].dtype
    current = unqualified(dtype)
    while True:
        symbol = current.definition.scope.names.get(name)
        if symbol is not None:
            return symbol, current
        bases = specifiers(current)
        if len(bases) != 1:
            return _merged(current, name, bases)
        current = unqualified(bases[0].dtype)


def _declarations(derived, name, prefix, bases):
    """The declarations of `name` that nothing in their own base class hides, as (symbol, class, route)."""
    definition = derived if hasattr(derived, "bases") else unqualified(derived).definition
    named = [owner for member, _coord, owner in definition.using_declarations if member == name]
    found = []
    for specifier in bases:
        base = unqualified(specifier.dtype)
        if named and not any([owner is base or is_proper_base(owner, base) for owner in named]):
            continue
        symbol = base.definition.scope.names.get(name)
        if symbol is not None:
            found.append((symbol, base, (*prefix, specifier)))
        else:
            found.extend(_declarations(base, name, (*prefix, specifier), specifiers(base)))
    return found


def _merged(derived, name, bases):
    found = _declarations(derived, name, (), bases) if bases else []
    # [class.member.lookup]/6: a declaration in a subobject hides those in the base class subobjects of it.
    visible = []
    for item in found:
        identity = subobject(item[2])
        hidden = any([other is not item and identity in [subobject((*other[2], *rest)) for rest in routes(other[1])]
                      for other in found])
        if not hidden and not any([subobject(known[2]) == identity for known in visible]):
            visible.append(item)
    if not visible:
        return None, None
    symbol, owner, _route = visible[0]
    if any([other[0] is not symbol and not _same_type(symbol, other[0]) for other in visible]) or (
            len(visible) > 1 and not _is_static(symbol)):
        raise CppDiagnostic("cpp.ambiguous-member", "member '" + name + "' is found in different base classes of '"
                            + (derived.dtype if hasattr(derived, "bases") else unqualified(derived)).name + "'", symbol.coord)
    return symbol, owner


def _same_type(first, second):
    from pcc.frontends.cpp.templates import same_type
    return first.kind == second.kind == "type" and same_type(first.dtype, second.dtype)


def route_access(route, declared):
    """The access of a member at the end of a route as a member of the class at its start, or None.

    [class.access.base]/1. A private member of a base class is inaccessible in the derived class.
    """
    access = declared
    for specifier in reversed(route):
        if access == "private":
            return None
        if ACCESS_ORDER[specifier.access] > ACCESS_ORDER[access]:
            access = specifier.access
    return access
