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
    link = None

    def __init__(self, name, arguments=()):
        self.name, self.arguments = name, tuple(arguments)


class Rigid(Constructed):
    """An unknown type that a signature or a pattern introduces.

    A pattern may reveal what it is. `Inference.refine` then gives it a link,
    which `restore` removes after the part of the program that the pattern guards.
    """
    __slots__ = ("link", "age")
    ages = 0

    def __init__(self, name):
        super().__init__(name)
        self.link = None
        Rigid.ages += 1
        self.age = Rigid.ages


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
    found, lasting = type_, True
    while found.link is not None:
        lasting = lasting and type(found) is Variable
        found = found.link
    while lasting and type_.link is not None:
        type_.link, type_ = found, type_.link
    return found


def named(type_):
    """Like `prune`, but an unknown type that a pattern revealed keeps its name."""
    while type(type_) is Variable and type_.link is not None:
        type_ = type_.link
    return type_


def mentions(type_, part):
    pending = [type_]
    while pending:
        item = prune(pending.pop())
        if item is part:
            return True
        if not isinstance(item, Variable):
            pending.extend(item.arguments)
    return False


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
        self.refined = []  # The unknown types with a link, in order.

    def fresh(self):
        return Variable(self.level)

    def enter(self):
        self.level += 1

    def leave(self):
        self.level -= 1

    def unify(self, left, right):
        pending = [(left, right)]
        while pending:
            first, second = pending.pop()
            a, b = prune(first), prune(second)
            if a is b:
                continue
            if isinstance(a, Variable):
                self.assign(a, named(second), left, right)
            elif isinstance(b, Variable):
                self.assign(b, named(first), left, right)
            elif a.name != b.name or len(a.arguments) != len(b.arguments):
                raise Mismatch(left, right)
            else:
                pending.extend(zip(a.arguments, b.arguments))

    def refine(self, left, right):
        """Assume that two types are equal, until `restore`. False if they cannot be."""
        pending = [(left, right)]
        while pending:
            a, b = map(prune, pending.pop())
            if a is b:
                continue
            if isinstance(a, Variable) or isinstance(b, Variable):
                self.unify(a, b)
            elif isinstance(a, Rigid) or isinstance(b, Rigid):
                if not isinstance(a, Rigid) or isinstance(b, Rigid) and b.age > a.age:
                    a, b = b, a
                if mentions(b, a):
                    return False
                a.link = b
                self.refined.append(a)
            elif a.name != b.name or len(a.arguments) != len(b.arguments):
                return False
            else:
                pending.extend(zip(a.arguments, b.arguments))
        return True

    def restore(self, count):
        """Forget what was assumed after the first `count` refinements."""
        for item in self.refined[count:]:
            item.link = None
        del self.refined[count:]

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
