"""Core terms, values and case trees of the proof kernel.

Terms use de Bruijn indices.  Values use de Bruijn levels and closures.  A
case tree addresses the variables of its clause context by level; that context
only grows, so a level names the same variable in every subtree.
"""

from __future__ import annotations

from dataclasses import dataclass, field


# -- universe levels ---------------------------------------------------------

@dataclass(frozen=True, slots=True)
class Level:
    """``max(constant, u + n, v + m, ...)`` for level parameters ``u``, ``v``.

    A level without parameters is a plain ``int``.  ``parts`` holds pairs of a
    parameter's position and what is added to it.  :func:`make_level` builds
    the only spelling of each level, so equal levels are equal objects.  The
    elaborator writes a level it still has to find as a negative position; the
    kernel rejects those.
    """

    constant: int
    parts: tuple


def make_level(constant, parts):
    """The level ``max(constant, u + n for each (u, n) in parts)``.

    A parameter is at least 0, so ``u + n`` is at least ``n`` and a constant
    that small says nothing.
    """
    largest = {}
    for position, offset in parts:
        largest[position] = max(offset, largest.get(position, offset))
    if not largest:
        return constant
    if constant <= max(largest.values()):
        constant = 0
    return Level(constant, tuple(sorted(largest.items())))


def level_parameter(position):
    return Level(0, ((position, 0),))


def own_levels(count):
    """The level arguments with which a declaration refers to itself."""
    return tuple(level_parameter(position) for position in range(count))


def level_parts(level):
    return (level, ()) if isinstance(level, int) else (level.constant, level.parts)


def level_add(level, amount):
    constant, parts = level_parts(level)
    if not parts:
        return constant + amount
    raised = constant + amount if constant else 0
    return make_level(raised, [(position, offset + amount) for position, offset in parts])


def level_max(left, right):
    if isinstance(left, int) and isinstance(right, int):
        return max(left, right)
    left, left_parts = level_parts(left)
    right, right_parts = level_parts(right)
    return make_level(max(left, right), left_parts + right_parts)


def level_at_most(left, right):
    """Whether ``left <= right`` for every choice of the parameters.

    Setting all parameters to 0 decides the constant; making one of them
    large shows that ``right`` must hold it with at least the same offset.
    """
    constant, parts = level_parts(left)
    bound, bound_parts = level_parts(right)
    offsets = dict(bound_parts)
    return constant <= max([bound, *offsets.values()]) and all(
        position in offsets and offset <= offsets[position] for position, offset in parts
    )


def level_instance(level, levels):
    """``level`` with parameter ``i`` replaced by ``levels[i]``."""
    if isinstance(level, int):
        return level
    result = level.constant
    for position, offset in level.parts:
        result = level_max(result, level_add(levels[position], offset))
    return result


# -- terms -------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class Var:
    index: int


@dataclass(frozen=True, slots=True)
class Sort:
    level: object  # int or Level


@dataclass(frozen=True, slots=True)
class Const:
    """A global: a data type, a constructor or a defined function.

    ``levels`` gives a level for each level parameter of its declaration.
    """

    name: str
    levels: tuple = ()


@dataclass(frozen=True, slots=True)
class App:
    fn: object
    arg: object


@dataclass(frozen=True, slots=True)
class Lam:
    name: str
    domain: object
    body: object


@dataclass(frozen=True, slots=True)
class Pi:
    name: str
    domain: object
    codomain: object


@dataclass(frozen=True, slots=True)
class NatLit:
    """A natural number written in binary: ``suc`` applied ``value`` times to ``zero``.

    A literal is only a compact spelling of that chain.  The machine exposes
    one ``suc`` at a time when a case tree splits on it, so every rule that
    holds for the chain holds for the literal.
    """

    value: int


@dataclass(frozen=True, slots=True)
class Field:
    """A field of a record, as a head that is applied to the record's value.

    ``index`` counts the arguments of ``constructor`` after the parameters.
    ``name`` is only shown.
    """

    constructor: str
    index: int
    name: str = field(default="", compare=False)


@dataclass(frozen=True, slots=True)
class Meta:
    """A metavariable.  Elaboration only; the kernel rejects it."""

    ident: int


def apps(head, args):
    term = head
    for arg in args:
        term = App(term, arg)
    return term


def unapply(term):
    """Split ``f a b c`` into ``(f, [a, b, c])``."""
    args = []
    while isinstance(term, App):
        args.append(term.arg)
        term = term.fn
    args.reverse()
    return term, args


# -- case trees --------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class Leaf:
    """A body, as a term in the leaf's clause context."""

    body: object


@dataclass(frozen=True, slots=True)
class Split:
    """Case analysis on the context variable at ``level``.

    Each branch appends the constructor's non-parameter arguments to the
    clause context.  Constructors whose indices cannot match have no branch.
    """

    level: int
    branches: tuple  # of (constructor name, subtree)

    def branch(self, constructor):
        for name, subtree in self.branches:
            if name == constructor:
                return subtree
        return None


@dataclass(frozen=True, slots=True)
class With:
    """Abstraction over an expression.

    Appends one variable ``w`` of the scrutinee's type to the clause context,
    then one copy of each context variable listed in ``rebinds``.  A rebind is
    ``(level, type)``: the copy's type is a term over ``w`` and the earlier
    copies, and must give back the original variable's type when ``w`` is the
    scrutinee and each copy is its original.  ``motive`` is the goal over
    ``w`` and the copies, with the same requirement.

    At run time ``w`` holds the scrutinee and each copy holds its original.
    """

    scrutinee: object
    motive: object
    body: object
    rebinds: tuple = ()  # of (level, type term)


# -- values ------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class Closure:
    env: tuple
    body: object


@dataclass(frozen=True, slots=True)
class VSort:
    level: object


@dataclass(frozen=True, slots=True)
class VPi:
    name: str
    domain: object
    closure: Closure


@dataclass(frozen=True, slots=True)
class VLam:
    name: str
    domain: object
    closure: Closure


@dataclass(frozen=True, slots=True)
class VData:
    """A data type applied to parameters and indices, possibly partially."""

    name: str
    args: tuple
    levels: tuple = ()


@dataclass(frozen=True, slots=True)
class VCon:
    """A constructor applied to parameters and arguments, possibly partially."""

    name: str
    args: tuple
    levels: tuple = ()


@dataclass(frozen=True, slots=True)
class VNat:
    """The value of a :class:`NatLit`."""

    value: int


@dataclass(frozen=True, slots=True)
class HVar:
    level: int


@dataclass(frozen=True, slots=True)
class HMeta:
    ident: int


@dataclass(frozen=True, slots=True)
class HFun:
    name: str
    levels: tuple = ()


@dataclass(frozen=True, slots=True)
class HField:
    """A field of a record value that no constructor has built."""

    field: Field
    subject: object


@dataclass(frozen=True, slots=True)
class VNeutral:
    """A stuck computation: a head applied to a spine of arguments."""

    head: object
    spine: tuple


def var(level):
    return VNeutral(HVar(level), ())


def map_levels(term, change):
    """``term`` with ``change`` applied to every universe level in it."""
    if isinstance(term, Sort):
        return Sort(change(term.level))
    if isinstance(term, Const):
        if not term.levels:
            return term
        return Const(term.name, tuple(change(level) for level in term.levels))
    if isinstance(term, App):
        return App(map_levels(term.fn, change), map_levels(term.arg, change))
    if isinstance(term, Lam):
        return Lam(term.name, map_levels(term.domain, change), map_levels(term.body, change))
    if isinstance(term, Pi):
        return Pi(term.name, map_levels(term.domain, change), map_levels(term.codomain, change))
    return term


def map_tree_levels(tree, change):
    """:func:`map_levels` on every term of a case tree."""
    if isinstance(tree, Leaf):
        return Leaf(map_levels(tree.body, change))
    if isinstance(tree, Split):
        return Split(
            tree.level,
            tuple((name, map_tree_levels(subtree, change)) for name, subtree in tree.branches),
        )
    return With(
        map_levels(tree.scrutinee, change),
        map_levels(tree.motive, change),
        map_tree_levels(tree.body, change),
        tuple((level, map_levels(term, change)) for level, term in tree.rebinds),
    )


def contains_meta(term):
    stack = [term]
    while stack:
        node = stack.pop()
        if isinstance(node, Meta):
            return True
        if isinstance(node, App):
            stack.append(node.fn)
            stack.append(node.arg)
        elif isinstance(node, Lam):
            stack.append(node.domain)
            stack.append(node.body)
        elif isinstance(node, Pi):
            stack.append(node.domain)
            stack.append(node.codomain)
    return False


def mentions_const(term, name):
    stack = [term]
    while stack:
        node = stack.pop()
        if isinstance(node, Const):
            if node.name == name:
                return True
        elif isinstance(node, App):
            stack.append(node.fn)
            stack.append(node.arg)
        elif isinstance(node, Lam):
            stack.append(node.domain)
            stack.append(node.body)
        elif isinstance(node, Pi):
            stack.append(node.domain)
            stack.append(node.codomain)
    return False


def free_levels(term, depth):
    """Levels below ``depth`` that a term at ``depth`` refers to."""
    found = set()
    stack = [(term, depth)]
    while stack:
        node, here = stack.pop()
        if isinstance(node, Var):
            level = here - 1 - node.index
            if level < depth:
                found.add(level)
        elif isinstance(node, App):
            stack.append((node.fn, here))
            stack.append((node.arg, here))
        elif isinstance(node, Lam):
            stack.append((node.domain, here))
            stack.append((node.body, here + 1))
        elif isinstance(node, Pi):
            stack.append((node.domain, here))
            stack.append((node.codomain, here + 1))
    return found


def tree_terms(tree):
    """Every term a case tree contains."""
    found = []
    stack = [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, Leaf):
            found.append(node.body)
        elif isinstance(node, Split):
            for _, subtree in node.branches:
                stack.append(subtree)
        elif isinstance(node, With):
            found.append(node.scrutinee)
            found.append(node.motive)
            for _, type_term in node.rebinds:
                found.append(type_term)
            stack.append(node.body)
    return found
