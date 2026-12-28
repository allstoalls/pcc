"""The sieve before a young collection's verdict, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_young_sieve``. Do not edit: change
``freestanding_gc_young_sieve.py`` and write it again.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Bool, Data, Fn, Int, Nat


class State(Data):
    """What the sieve works with."""


@dataclass(frozen=True)
class Sieve(State):
    """The size words, how many objects of the view have no reference from
    outside, and the rescued objects that are still to look into."""

    word: Fn[Nat, Int]
    left: Int
    stack: list[Nat]


def put(word: Fn[Nat, Int], place: Nat, value: Int) -> Fn[Nat, Int]:
    return lambda other: value if other == place else word(other)


def outside(references: Int) -> Int:
    """The size word of an object that joins the view."""
    return -4611686018427387904 + (references if 0 < references and references <= 4294967296 else 4294967296)


def takes(word: Fn[Nat, Int], flags: Fn[Nat, Bool], address: Nat) -> Bool:
    """Whether ``_gather`` takes this address: a live object with the flags, seen for the first time."""
    return flags(address) and not (word(address) < 0)


def gathered(flags: Fn[Nat, Bool], references: Fn[Nat, Int], addresses: list[Nat], word: Fn[Nat, Int]) -> Fn[Nat, Int]:
    """The size words after ``_gather``."""
    match addresses:
        case []:
            return word
        case [address, *rest]:
            return gathered(flags, references, rest, put(word, address, outside(references(address))) if takes(word, flags, address) else word)


def items(flags: Fn[Nat, Bool], references: Fn[Nat, Int], addresses: list[Nat], word: Fn[Nat, Int]) -> list[Nat]:
    """The objects of the view, in the order in which it finds them."""
    match addresses:
        case []:
            return []
        case [address, *rest]:
            return ([address, *items(flags, references, rest, put(word, address, outside(references(address))))] if takes(word, flags, address)
                    else items(flags, references, rest, word))


def less(flags: Fn[Nat, Bool], state: State, child: Nat) -> State:
    """``_subtract_slot``: a reference from inside to ``child``."""
    match state:
        case Sieve(word, left, stack):
            return (Sieve(put(word, child, word(child) - 1), left + 1 if word(child) == -4611686018427387903 else left, stack)
                    if flags(child) and word(child) < 0 else state)


def rescued(flags: Fn[Nat, Bool], state: State, child: Nat) -> State:
    """``_rescue_slot``: ``child`` has a referrer that stays."""
    match state:
        case Sieve(word, left, stack):
            return (Sieve(put(word, child, -4611686009837453312), left - 1, [child, *stack])
                    if flags(child) and word(child) <= -4611686018427387904 else state)


def passed(flags: Fn[Nat, Bool], state: State, children: list[Nat]) -> State:
    """``_subtract_slot`` for each of these slots."""
    match children:
        case []:
            return state
        case [child, *rest]:
            return passed(flags, less(flags, state, child), rest)


def subtracted(flags: Fn[Nat, Bool], slots: Fn[Nat, list[Nat]], view: list[Nat], state: State) -> State:
    """``_subtract``."""
    match view:
        case []:
            return state
        case [address, *rest]:
            return subtracted(flags, slots, rest, passed(flags, state, slots(address)))


def looked(flags: Fn[Nat, Bool], state: State, children: list[Nat]) -> State:
    """``_rescue_slot`` for each of these slots."""
    match children:
        case []:
            return state
        case [child, *rest]:
            return looked(flags, rescued(flags, state, child), rest)


class Turn(Data):
    """What a round of the loops in ``_rescue`` looks into."""


@dataclass(frozen=True)
class Item(Turn):
    """An object of the view on its own turn."""

    address: Nat


@dataclass(frozen=True)
class Top(Turn):
    """The rescued object on top of the stack."""


def seeds(word: Int) -> Bool:
    """Whether ``_rescue`` looks into an object on its own turn."""
    return -4611686018427387904 < word and word <= -4611686014132420608


def popped(state: State) -> State:
    match state:
        case Sieve(word, left, [_, *rest]):
            return Sieve(word, left, rest)
        case Sieve(_, _, []):
            return state


def turned(flags: Fn[Nat, Bool], slots: Fn[Nat, list[Nat]], state: State, turn: Turn) -> State:
    match state, turn:
        case (Sieve(word, _, _), Item(address)):
            return looked(flags, state, slots(address)) if seeds(word(address)) else state
        case (Sieve(_, _, [address, *_]), Top()):
            return looked(flags, popped(state), slots(address))
        case (Sieve(_, _, []), Top()):
            return state


def rescue(flags: Fn[Nat, Bool], slots: Fn[Nat, list[Nat]], state: State, order: list[Turn]) -> State:
    """``_rescue``, whichever turns it takes and wherever it stops."""
    match order:
        case []:
            return state
        case [turn, *rest]:
            return rescue(flags, slots, turned(flags, slots, state, turn), rest)


def low(word: Int) -> Bool:
    """Whether ``_view`` takes an object for one that nothing rescued."""
    return word <= -4611686018427387904


def unsaved(view: list[Nat], state: State) -> list[Nat]:
    """The objects that ``_view`` gives a node to."""
    match state:
        case Sieve(word, left, _):
            return [] if left == 0 else [address for address in view if low(word(address))]


def restored(size: Fn[Nat, Int], view: list[Nat], word: Fn[Nat, Int]) -> Fn[Nat, Int]:
    """The size words after ``_restore`` or ``_view``; ``size`` has what the items kept."""
    match view:
        case []:
            return word
        case [address, *rest]:
            return restored(size, rest, put(word, address, size(address)))
