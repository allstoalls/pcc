"""Type inference by unification, shared by OCaml and Haskell.

A type is a Variable or a Constructed type; functions and tuples are
constructed types too. Each variable has the level of the innermost binding
group that can still change it. Leaving a group generalizes the variables of
deeper levels, so no environment is searched. What a language adds, such as
the value restriction or type classes, stays in its frontend.
"""
from dataclasses import dataclass


class Variable:
    __slots__ = ("level", "link", "classes")

    def __init__(self, level):
        self.level = level
        self.link = None     # The type that this variable stands for.
        self.classes = ()    # Constraints, for a language with type classes.


class Constructed:
    __slots__ = ("name", "arguments")

    def __init__(self, name, arguments=()):
        self.name, self.arguments = name, tuple(arguments)


@dataclass(frozen=True)
class Scheme:
    variables: tuple
    type: object


class Mismatch(Exception):
    """Two types differ, or one would contain itself (`infinite`)."""

    def __init__(self, left, right, infinite=False):
        super().__init__("types differ")
        self.left, self.right, self.infinite = left, right, infinite


def function(parameter, result):
    return Constructed("->", (parameter, result))


def functions(parameters, result):
    for parameter in reversed(parameters):
        result = function(parameter, result)
    return result


def prune(type_):
    """The type itself, without the variables that stand for it."""
    found = type_
    while isinstance(found, Variable) and found.link is not None:
        found = found.link
    while isinstance(type_, Variable) and type_.link is not None:
        type_.link, type_ = found, type_.link
    return found


def variables_of(type_):
    """The free variables, in the order of their first use."""
    found, pending = {}, [type_]
    while pending:
        item = prune(pending.pop())
        if isinstance(item, Variable):
            found[item] = None
        else:
            pending.extend(reversed(item.arguments))
    return tuple(found)


class Inference:
    def __init__(self):
        self.level = 0
        self.bound = None  # Called with (variable, type) when a variable with classes gets a type.

    def fresh(self):
        return Variable(self.level)

    def enter(self):
        self.level += 1

    def leave(self):
        self.level -= 1

    def unify(self, left, right):
        pending = [(left, right)]
        while pending:
            a, b = pending.pop()
            a, b = prune(a), prune(b)
            if a is b:
                continue
            if isinstance(a, Variable):
                self.assign(a, b, left, right)
            elif isinstance(b, Variable):
                self.assign(b, a, left, right)
            elif a.name != b.name or len(a.arguments) != len(b.arguments):
                raise Mismatch(left, right)
            else:
                pending.extend(zip(a.arguments, b.arguments))

    def assign(self, variable, type_, left, right):
        """Let the variable stand for the type, whose variables must outlive it."""
        for item in variables_of(type_):
            if item is variable:
                raise Mismatch(left, right, infinite=True)
            item.level = min(item.level, variable.level)
        variable.link = type_
        if variable.classes:
            if isinstance(type_, Variable):
                type_.classes = tuple(dict.fromkeys(type_.classes + variable.classes))
            else:
                self.bound(variable, type_)

    def generalize(self, type_):
        """Quantify the variables that belong to the group just left."""
        return Scheme(tuple(item for item in variables_of(type_) if item.level > self.level), type_)

    def hold(self, type_):
        """Keep the variables open, as those of a value that may be mutable."""
        for item in variables_of(type_):
            item.level = min(item.level, self.level)

    def instantiate(self, scheme):
        return self.instance(scheme)[0]

    def instance(self, scheme):
        """(type, the fresh variables in the order of the scheme's)."""
        if not scheme.variables:
            return scheme.type, ()
        fresh = {}
        for variable in scheme.variables:
            fresh[variable] = copy = self.fresh()
            copy.classes = variable.classes
        return replace(scheme.type, fresh), tuple(fresh.values())


def replace(type_, mapping):
    """The type with some variables replaced; parts without them are shared."""
    type_ = prune(type_)
    if isinstance(type_, Variable):
        return mapping.get(type_, type_)
    if not type_.arguments:
        return type_
    arguments = tuple(replace(item, mapping) for item in type_.arguments)
    if all(new is prune(old) for new, old in zip(arguments, type_.arguments)):
        return type_
    return Constructed(type_.name, arguments)
