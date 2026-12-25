"""The unchanged model of named roots and registered handle chains.

A stored value names an object or names no object; a handle is vacant
or holds a readable root slot. These are data and list relations only,
independent of the stopped collector's traversal in collector_roots.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.collector_refinement import Layout
from pcc.proof.memory import At, Link, Memory, Null, Ptr, is_null, is_tagged
from pcc.proof.prelude import Cons, Eq, Just, List, Maybe, Nil, Nothing
from pcc.proof.runtime import Bool, Data, Nat, Type, suc


def many[A: Type](items: List[A]) -> Nat:
    match items:
        case Nil():
            return 0
        case Cons(_, rest):
            return suc(many(rest))


def is_item(v: Nat, item: Maybe[Nat]) -> Bool:
    match item:
        case Nothing():
            return False
        case Just(u):
            return v == u


def named(v: Nat, items: List[Maybe[Nat]]) -> Bool:
    match items:
        case Nil():
            return False
        case Cons(first, rest):
            return is_item(v, first) or named(v, rest)


class Names[q: Ptr, item: Maybe[Nat]](Data):
    """The object that a stored pointer names, if it names one."""


@dataclass(frozen=True)
class AnObject[u: Nat](Names[At(u, 0), Just(u)]):
    pass


@dataclass(frozen=True)
class NoObject[q: Ptr](Names[q, Nothing()]):
    plain: Eq[is_null(q) or is_tagged(q), True]


class Handles[k: Layout, m: Memory, p: Ptr, items: List[Maybe[Nat]]](Data):
    """The scheduler's chain of single slots."""


@dataclass(frozen=True)
class NoHandle[k: Layout, m: Memory](Handles[k, m, Null(), Nil()]):
    pass


@dataclass(frozen=True)
class Vacant[k: Layout, m: Memory, b: Nat, rest: List[Maybe[Nat]]](Handles[k, m, At(b, 0), Cons(Nothing(), rest)]):
    """A handle that its thread keeps for later."""
    next: Ptr
    apart: Eq[k.is_node(b), False]
    has_slot: Eq[m.heap(b)(0), Link(Null())]
    has_next: Eq[m.heap(b)(8), Link(next)]
    more: Handles[k, m, next, rest]


@dataclass(frozen=True)
class Handle[k: Layout, m: Memory, b: Nat, first: Maybe[Nat], rest: List[Maybe[Nat]]](
    Handles[k, m, At(b, 0), Cons(first, rest)]
):
    c: Nat
    o: Nat
    q: Ptr
    next: Ptr
    apart: Eq[k.is_node(b), False]
    has_slot: Eq[m.heap(b)(0), Link(At(c, o))]
    has_next: Eq[m.heap(b)(8), Link(next)]
    outside: Eq[k.is_node(c), False]
    word: Eq[m.heap(c)(o), Link(q)]
    names: Names[q, first]
    more: Handles[k, m, next, rest]
