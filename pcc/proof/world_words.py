"""The words of the stop protocol, and how a section of the runtime ends."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Data, Fn, Nat, Type


class Shared(Data):
    pass


@dataclass(frozen=True)
class Words(Shared):
    """What the world mutex guards."""
    stop: Nat
    requested: Nat
    owner: Nat
    depth: Nat
    epoch: Nat
    parked: Nat
    exited: Nat
    live: Nat
    next: Nat


class Private(Data):
    pass


@dataclass(frozen=True)
class Own(Private):
    """What a thread keeps for itself: its number, the parked bit, the stop it parked for, and its record's state."""
    name: Nat
    bit: Nat
    slept: Nat
    mark: Nat


class Turn(Data):
    pass


@dataclass(frozen=True)
class Leaves(Turn):
    """The function returns ``back``."""
    words: Shared
    own: Private
    back: Nat


@dataclass(frozen=True)
class Refused(Turn):
    """The function returns -1."""
    words: Shared
    own: Private


@dataclass(frozen=True)
class Waits(Turn):
    words: Shared
    own: Private


@dataclass(frozen=True)
class Fails(Turn):
    """The process aborts."""


@dataclass(frozen=True)
class Below(Turn):
    """A count goes below zero."""


def then[A: Type, B: Type](x: A, go: Fn[A, B]) -> B:
    return go(x)


def onward[A: Type, B: Type, C: Type](x: And[A, B], go: Fn[A, B, C]) -> C:
    match x:
        case Both(a, b):
            return go(a)(b)
