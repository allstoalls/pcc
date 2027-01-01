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


class Inherited:
    """What a class has from its direct bases.

    A base class is complete where a base-specifier names it, and a complete
    class gets no further members. These facts therefore depend on the
    base-clause alone, and a class adds its bases to what they have themselves.
    """

    def __init__(self, bases):
        from pcc.frontends.cpp.inheritance import is_empty_class
        self.bases = bases
        self.chain, self.virtual_bases, self.construction_order = [], [], []
        for specifier in bases:
            base, known = unqualified(specifier.dtype), inherited(specifier.dtype)
            virtual = [base] if specifier.virtual else []
            _add(self.chain, [specifier.dtype, *known.chain])
            _add(self.virtual_bases, virtual + known.virtual_bases)
            _add(self.construction_order, known.construction_order + virtual)
        # A dependent base of a template has no definition.
        defined = [specifier.dtype for specifier in bases
                   if getattr(unqualified(specifier.dtype), "definition", None) is not None]
        definitions = [unqualified(dtype).definition for dtype in defined]
        self.polymorphic = any([definition.polymorphic for definition in definitions])
        self.dynamic = bool(self.virtual_bases) or any([definition.dynamic for definition in definitions])
        self.empty = all([is_empty_class(dtype) for dtype in defined])
        # Of a complete class, for its virtual tables (virtual_tables.py).
        self.offset_slots = self.slot_positions = self.table_starts = self.array_plan = None


def _add(found, classes):
    """Add those of the distinct `classes` that `found` does not have."""
    known = {id(item) for item in found}
    found.extend([item for item in classes if id(item) not in known])


def inherited(dtype):
    """The Inherited of a class, or of a definition that is not complete. A ClassDefinition keeps it."""
    definition = dtype if hasattr(dtype, "bases") else getattr(unqualified(dtype), "definition", None)
    if definition is None:
        return Inherited(())
    found = getattr(definition, "inherited", None)
    if found is None or found.bases is not definition.bases:
        found = Inherited(definition.bases)
        if hasattr(definition, "inherited"):
            definition.inherited = found
    return found


def base_chain(dtype):
    """The proper base classes of a class, each once and after the classes that name it first."""
    return list(inherited(dtype).chain)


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
    found, route, pending = [], [], [(0, specifier) for specifier in specifiers(derived)[::-1]]
    while pending:
        depth, specifier = pending.pop()
        route[depth:] = [specifier]
        current = unqualified(specifier.dtype)
        if base is None or current is base:
            found.append(tuple(route))
        pending.extend([(depth + 1, following) for following in specifiers(current)[::-1]])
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
    return list(inherited(dtype).virtual_bases)


def construction_order(dtype):
    """The virtual base classes in the order of their initialization ([class.base.init]/13.1)."""
    return list(inherited(dtype).construction_order)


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
    named = [item.owner for item in definition.using_declarations if item.member == name]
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
