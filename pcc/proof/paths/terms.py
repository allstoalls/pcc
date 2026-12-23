"""What the kernel reads.

Variables have names. ``dim`` fields hold formulas over names of directions:
a number 0 or 1, a name, or a tuple ``("~", a)``, ``("&", a, b)`` or
``("|", a, b)``. A system is a tuple of pairs of a face and a term, where a
face is a tuple of pairs of a ``dim`` and an end.
"""

from __future__ import annotations

from dataclasses import dataclass


class Term:
    __slots__ = ()


@dataclass(frozen=True)
class Var(Term):
    name: str


@dataclass(frozen=True)
class Universe(Term):
    level: int


@dataclass(frozen=True)
class Pi(Term):
    name: str
    domain: Term
    body: Term


@dataclass(frozen=True)
class Lam(Term):
    """The kernel reads it against a type, so it does not name its domain."""

    name: str
    body: Term


@dataclass(frozen=True)
class App(Term):
    fn: Term
    arg: Term


@dataclass(frozen=True)
class Sigma(Term):
    name: str
    domain: Term
    body: Term


@dataclass(frozen=True)
class Pair(Term):
    first: Term
    second: Term


@dataclass(frozen=True)
class Part(Term):
    """The first (0) or second (1) part of a pair."""

    pair: Term
    index: int


@dataclass(frozen=True)
class Path(Term):
    """Paths over the line ``type`` of types, in the direction ``name``."""

    name: str
    type: Term
    start: Term
    end: Term


@dataclass(frozen=True)
class Line(Term):
    """The path that is ``body`` in the direction ``name``."""

    name: str
    body: Term


@dataclass(frozen=True)
class At(Term):
    """A path at a place."""

    path: Term
    dim: object


@dataclass(frozen=True)
class Comp(Term):
    """The lid of an open box.

    ``base`` is the bottom, at ``name = 0``; ``sides`` are the sides, which
    may use ``name``; the result is the top, of the type ``type`` at 1.
    """

    name: str
    type: Term
    base: Term
    sides: tuple


@dataclass(frozen=True)
class Glue(Term):
    """``base`` with, on each face, an equivalent type in its place.

    The sides are pairs of a type and an equivalence from it to ``base``.
    """

    base: Term
    sides: tuple


@dataclass(frozen=True)
class GlueIntro(Term):
    """An element of the glued type ``type``: ``base`` and what lies over it."""

    base: Term
    sides: tuple
    type: Term


@dataclass(frozen=True)
class Unglue(Term):
    """What lies under ``value``, an element of ``Glue(base, sides)``."""

    value: Term
    base: Term
    sides: tuple


@dataclass(frozen=True)
class Let(Term):
    name: str
    type: Term
    value: Term
    body: Term


@dataclass(frozen=True)
class Const(Term):
    """A definition, with ``shift`` added to every universe in it."""

    name: str
    shift: int = 0


@dataclass(frozen=True)
class DataType(Term):
    name: str
    args: tuple
    shift: int = 0


@dataclass(frozen=True)
class Con(Term):
    """A constructor with the parameters of its type, its fields and places."""

    name: str
    params: tuple
    args: tuple
    dims: tuple = ()
    shift: int = 0


# -- declarations -----------------------------------------------------------------

@dataclass(frozen=True)
class Constructor:
    """``fields`` are pairs of a name and a type.

    With directions ``dims`` it gives a cube whose ``sides`` are known.
    """

    name: str
    fields: tuple
    dims: tuple = ()
    sides: tuple = ()


@dataclass(frozen=True)
class Data:
    name: str
    params: tuple
    level: int
    constructors: tuple


@dataclass(frozen=True)
class Leaf:
    body: Term


@dataclass(frozen=True)
class Split:
    """Cases on a variable: ``(constructor, field names, direction names, tree)``."""

    name: str
    cases: tuple


@dataclass(frozen=True)
class Definition:
    name: str
    params: tuple
    result: Term
    tree: object


def children(term):
    """The terms directly inside ``term``, those in systems included."""
    stack = list(vars(term).values())
    while stack:
        value = stack.pop()
        if isinstance(value, Term):
            yield value
        elif isinstance(value, tuple):
            stack.extend(value)


def used(term):
    """The names of variables and directions written in ``term``, bound ones too."""
    known = term.__dict__.get("_used")
    if known is None:
        known = {term.name} if isinstance(term, Var) else set()
        dims = list(getattr(term, "dims", ()))
        if isinstance(term, At):
            dims.append(term.dim)
        dims += [dim for face, _ in getattr(term, "sides", ()) for dim, _ in face]
        while dims:
            dim = dims.pop()
            if isinstance(dim, tuple):
                dims.extend(dim[1:])
            elif isinstance(dim, str):
                known.add(dim)
        for child in children(term):
            known |= used(child)
        known = frozenset(known)
        term.__dict__["_used"] = known
    return known


def mentions(term, name):
    """Whether the variable or definition ``name`` occurs anywhere in ``term``."""
    stack = [term]
    while stack:
        node = stack.pop()
        if isinstance(node, (Var, Const, DataType)) and node.name == name:
            return True
        stack.extend(children(node))
    return False
