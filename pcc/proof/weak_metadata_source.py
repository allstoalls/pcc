"""Projected weak metadata writes and actual strong-slot roles.

The slice visitor's weakref family 19 has two locations: target @16
(role 3, ignored by subtraction/marking) and callback @24 (ordinary
strong role). Links @32 and @40 are not visited by that family.
The early deferral/unlink, target clear and late reattachment stores
touch only target, previous and next words of actual live weakrefs.
Queue ownership, directory allocator/hash writes, diagnostics, globals
and complete stable-list identity remain explicitly separate effects.
"""
from __future__ import annotations
from dataclasses import dataclass

from pcc.proof.memory import At, Link, Memory, Ptr, put
from pcc.proof.prelude import Cons, List, Nil
from pcc.proof.runtime import Bool, Data, Nat


class Kind(Data):
    pass


@dataclass(frozen=True)
class Target(Kind):
    pass


@dataclass(frozen=True)
class Prev(Kind):
    pass


@dataclass(frozen=True)
class Next(Kind):
    pass


class Edit(Data):
    pass


@dataclass(frozen=True)
class Write(Edit):
    block: Nat
    kind: Kind
    value: Ptr


def offset(kind: Kind) -> Nat:
    match kind:
        case Target():
            return 16
        case Prev():
            return 32
        case Next():
            return 40


def weak_strong_slot(o: Nat) -> Bool:
    return o==24


def apply_edit(m: Memory,e: Edit) -> Memory:
    return put(m,At(e.block,0),offset(e.kind),Link(e.value))


def apply_metadata(m: Memory,edits: List[Edit]) -> Memory:
    match edits:
        case Nil():
            return m
        case Cons(e,rest):
            return apply_metadata(apply_edit(m,e),rest)
