"""Fields and methods of types, also of embedded ones, and what implements an interface
(https://go.dev/ref/spec#Selectors, https://go.dev/ref/spec#Method_sets)."""
from __future__ import annotations

from . import types as t
from .tokens import exported


class Found:
    """`path` are the numbers of the fields on the way. The last one is the field itself if `field` is not None."""
    __slots__ = ("path", "indirect", "field", "method", "owner", "index", "type")

    def __init__(self, path, indirect, field=None, method=None, owner=None, index=None, type=None):
        self.path, self.indirect, self.field, self.method = path, indirect, field, method
        self.owner, self.index, self.type = owner, index, type


AMBIGUOUS = object()


def lookup(type, name, package):
    """What `x.name` is for an x of the type, None, or AMBIGUOUS. `package` is the one where this is written."""
    key = name if exported(name) else (name, package)
    known = type._methods
    if known is None:
        known = type._methods = {}
    if key not in known:
        known[key] = _lookup(type, name, None if exported(name) else package)
    return known[key]


def _lookup(type, name, package):
    base, indirect = type, False
    if isinstance(type, t.Pointer):
        base, indirect = type.element, True
        if isinstance(base.underlying, (t.Interface, t.Pointer)):
            return None if isinstance(base.underlying, t.Interface) else None
    elif type.named and isinstance(type.underlying, t.Pointer):
        # A named pointer type has the fields of what it points to, and no methods.
        found = _lookup(type.underlying, name, package)
        return found if found is not None and found is not AMBIGUOUS and found.field is not None else None
    current, seen = [(base, (), indirect, False)], set()
    while current:
        found, following, counted = [], [], {}
        for one, path, through, twice in current:
            if one.named:
                if one in seen:
                    continue
                seen.add(one)
                method = one.declaration.methods.get(name)
                if method is not None and (package is None or one.declaration.package is package):
                    found.append((Found(path, through, method=method, owner=one), twice))
                    continue
            under = one.underlying
            if isinstance(under, t.Struct):
                for index, field in enumerate(under.fields):
                    if field.name == name and (package is None or field.package is package):
                        found.append((Found(path + (index,), through, field=field, type=field.type), twice))
                        continue
                    if field.embedded:
                        inner, deeper = field.type, through
                        if isinstance(inner, t.Pointer):
                            inner, deeper = inner.element, True
                        if inner.named or isinstance(inner.underlying, (t.Struct, t.Interface)):
                            counted[inner] = counted.get(inner, 0) + (2 if twice else 1)
                            following.append((inner, path + (index,), deeper, twice))
            elif isinstance(under, t.Interface):
                for index, (own, owner, type_) in enumerate(under.methods):
                    if own == name and (package is None or owner is package):
                        found.append((Found(path, through, owner=one, index=index, type=type_), twice))
        if found:
            return found[0][0] if len(found) == 1 and not found[0][1] else AMBIGUOUS
        current, used = [], set()
        for inner, path, deeper, twice in following:
            if inner not in used:
                used.add(inner)
                current.append((inner, path, deeper, counted[inner] > 1))
    return None


def method_names(type):
    """(name, package or None) of every method that the type or a pointer to it can have."""
    found, seen = {}, set()

    def go(one):
        if isinstance(one, t.Pointer):
            one = one.element
        if one in seen:
            return
        seen.add(one)
        if one.named:
            for name in one.declaration.methods:
                found[name, None if exported(name) else one.declaration.package] = True
        under = one.underlying
        if isinstance(under, t.Struct):
            for field in under.fields:
                if field.embedded:
                    go(field.type)
        elif isinstance(under, t.Interface):
            for name, package, _ in under.methods:
                found[name, package] = True

    go(type)
    return found


def callable_on(type, found):
    """Whether a value of the type, and not only a variable, has the method."""
    return found.method is None or not found.method.pointer or found.indirect


def _in_method_set(type, found):
    """Whether an interface can reach what `lookup` found. A method with type parameters of its own satisfies none."""
    return not (found is None or found is AMBIGUOUS or found.field is not None or not callable_on(type, found)
                or found.method is not None and found.method.parameters)


def signature(found):
    """The type of a method that `lookup` found."""
    if found.method is None:
        return found.type
    return found.method.instance(found.owner.arguments).type


_sets = {}


def method_set(type):
    """The methods of values of a type in the order of the runtime: (name, package, Found)."""
    known = _sets.get(type)
    if known is None:
        rows = []
        if not isinstance(type, t.Pointer) or not isinstance(type.element.underlying, (t.Pointer, t.Interface)):
            for name, package in method_names(type):
                found = lookup(type, name, package)
                if not _in_method_set(type, found):
                    continue
                rows.append((name, package, found))
        rows.sort(key=lambda row: (row[0], row[1].path if row[1] else ""))
        known = _sets[type] = tuple(rows)
    return known


def missing_method(type, wanted):
    """The name of a method of the interface `wanted` that the type does not have, or None."""
    if not wanted.methods:
        return None
    under = type.underlying
    if isinstance(under, t.Interface):
        own = {(name, package): found for name, package, found in under.methods}
        for name, package, signature_ in wanted.methods:
            if own.get((name, package)) is not signature_:
                return name
        return None
    for name, package, signature_ in wanted.methods:
        found = lookup(type, name, package)
        if not _in_method_set(type, found):
            return name
        if signature(found) is not signature_:
            return name
    return None


def implements(type, wanted):
    return missing_method(type, wanted) is None


def satisfies(type, constraint):
    """Whether a type can be the argument for a type parameter (https://go.dev/ref/spec#Satisfying_a_type_constraint)."""
    wanted = constraint.underlying
    if not isinstance(wanted, t.Interface):
        return type is constraint
    if not implements(type, wanted):
        return False
    if wanted.comparable and not t.comparable(type):
        return False
    if wanted.terms is None:
        return True
    under = type.underlying
    if isinstance(under, t.Interface):
        return under.terms is not None and all(one in wanted.terms or (False, one[1]) in wanted.terms
                                               for one in under.terms)
    return any(one is type or tilde and one.underlying is under for tilde, one in wanted.terms)


def core_type(constraint):
    """(tilde, type) that all types of a constraint have as their underlying type, or None."""
    wanted = constraint.underlying
    if not isinstance(wanted, t.Interface) or not wanted.terms:
        return None
    unders = {one.underlying for _, one in wanted.terms}
    if len(unders) != 1:
        return None
    if len(wanted.terms) == 1:
        return wanted.terms[0]
    return True, unders.pop()
