"""The type arguments that a call of a generic function leaves out (https://go.dev/ref/spec#Type_inference)."""
from __future__ import annotations

from . import lookup
from . import types as t


class Inference:
    def __init__(self, parameters):
        self.parameters, self.bound = tuple(parameters), {}

    def unify(self, x, y, loose=False):
        """Make x and y the same type. `loose` is for assignments: a declared type matches its underlying type, and a
        channel for both directions one for a single direction."""
        if x is y:
            return True
        mine = self.bound
        if y.parameter and y in self.parameters and not (x.parameter and x in self.parameters):
            x, y = y, x
        if x.parameter and x in self.parameters:
            if x in mine:
                before = mine[x]
                if before.parameter and before in self.parameters and before is not x:
                    return self.unify(before, y, loose)
                if not self.unify(before, y, loose):
                    return False
                # The declared type says more than the type literal, and a channel for one direction less.
                if loose and y.named and not before.named and not y.parameter:
                    mine[x] = y
                elif loose and isinstance(y, t.Chan) and isinstance(before, t.Chan) and y.direction != "both":
                    mine[x] = y
                return True
            if y.parameter and y in mine and mine[y] is x:
                return True
            mine[x] = y
            return True
        if x.parameter or y.parameter:
            return False
        if loose and x.named != y.named:
            if x.named and not isinstance(x.underlying, t.Interface):
                x = x.underlying
            elif y.named and not isinstance(y.underlying, t.Interface):
                y = y.underlying
            if x is y:
                return True
        if x.named and y.named and x.declaration is y.declaration:
            return all(self.unify(a, b) for a, b in zip(x.arguments, y.arguments))
        xi, yi = t.is_interface(x), t.is_interface(y)
        if loose and xi:
            # A value with methods goes to an interface that has them.
            if x.named and y.named and yi and x.declaration is not y.declaration and not x.arguments:
                return True
            for name, package, signature in x.underlying.methods:
                found = lookup.lookup(y, name, package)
                if found is None or found is lookup.AMBIGUOUS or found.field is not None:
                    return False
                if found.method is not None and found.method.parameters:
                    return False
                if not self.unify(signature, lookup.signature(found)):
                    return False
            return True
        if x.named or y.named or x.basic or y.basic or x.__class__ is not y.__class__:
            return False
        if isinstance(x, (t.Pointer, t.SliceType)):
            return self.unify(x.element, y.element)
        if isinstance(x, t.Array):
            return x.length == y.length and self.unify(x.element, y.element)
        if isinstance(x, t.Map):
            return self.unify(x.key, y.key) and self.unify(x.element, y.element)
        if isinstance(x, t.Chan):
            return (x.direction == y.direction or loose and "both" in (x.direction, y.direction)) and self.unify(
                x.element, y.element)
        if isinstance(x, t.Function):
            return (len(x.parameters) == len(y.parameters) and len(x.results) == len(y.results)
                    and x.variadic == y.variadic
                    and all(map(self.unify, x.parameters + x.results, y.parameters + y.results)))
        if isinstance(x, t.Struct):
            return len(x.fields) == len(y.fields) and all(
                a.name == b.name and a.embedded == b.embedded and a.tag == b.tag and self.unify(a.type, b.type)
                for a, b in zip(x.fields, y.fields))
        if isinstance(x, t.Interface):
            return [m[:2] for m in x.methods] == [m[:2] for m in y.methods] and all(
                self.unify(a[2], b[2]) for a, b in zip(x.methods, y.methods))
        return False

    def constraints(self):
        """Use the constraints, until they say nothing new."""
        for _ in range(len(self.parameters) + 2):
            before = dict(self.bound)
            for parameter in self.parameters:
                known = self.bound.get(parameter)
                core = lookup.core_type(parameter.constraint)
                if core is not None:
                    tilde, type = core
                    if known is not None and not (known.parameter and known in self.parameters):
                        if not self.unify(type, known.underlying if tilde and not type.named else known, tilde):
                            return False
                    elif not tilde:
                        self.bound[parameter] = type
                    elif known is None and len(parameter.constraint.underlying.terms) == 1:
                        self.bound[parameter] = type
                elif known is not None and not known.parameter:
                    wanted = parameter.constraint.underlying
                    for name, package, signature in getattr(wanted, "methods", ()):
                        found = lookup.lookup(known, name, package)
                        if found is not None and found is not lookup.AMBIGUOUS and found.field is None:
                            self.unify(signature, lookup.signature(found))
            if before == self.bound:
                break
        return True

    def arguments(self):
        """The type for each parameter, or None for those that nothing determines."""
        for _ in range(len(self.parameters) + 1):
            changed = False
            for parameter, type in list(self.bound.items()):
                found = t.substitute(type, {p: b for p, b in self.bound.items() if b is not p})
                if found is not type:
                    self.bound[parameter], changed = found, True
            if not changed:
                break
        mine = set(self.parameters)
        found = []
        for parameter in self.parameters:
            type = self.bound.get(parameter)
            found.append(None if type is None or t.mentions(type, mine) else type)
        return tuple(found)

    def known(self, type):
        return t.substitute(type, self.bound)
