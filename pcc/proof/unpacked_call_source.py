"""What a call with unpacked operands points at and keeps, translated from the sources of the runtime and the compiler.

Written by ``python -m pcc.proof.extract_unpacked_call``. Do not edit: change
the source and write it again.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append, length, mapped
from pcc.proof.prelude import Data, band, bnot
from pcc.proof.runtime import Bool, Nat


class Operand(Data):
    """A positional operand and the values that it gives."""


@dataclass(frozen=True)
class Single(Operand):
    value: Nat


@dataclass(frozen=True)
class Fixed(Operand):
    """``*x`` of a tuple, whose items are slots themselves."""
    values: list[Nat]


@dataclass(frozen=True)
class Changing(Operand):
    """``*x`` of a list, which another call can change: its items are copied."""
    values: list[Nat]


class Entry(Data):
    pass


@dataclass(frozen=True)
class Item(Entry):
    name: Nat
    value: Nat


class Keyword(Data):
    """A keyword operand."""


@dataclass(frozen=True)
class Named(Keyword):
    name: Nat
    value: Nat


@dataclass(frozen=True)
class Mapping(Keyword):
    """``**m`` of a dict, which is copied too."""
    entries: list[Entry]


class Place(Data):
    """The slot that a word of the call points at."""


@dataclass(frozen=True)
class There(Place):
    """One that the caller or the tuple keeps, and its value."""
    value: Nat


@dataclass(frozen=True)
class Here(Place):
    """A word of ``held``."""
    index: Nat


def copies(first: Nat, values: list[Nat]) -> list[Place]:
    match values:
        case []:
            return []
        case [_, *rest]:
            return [Here(first), *copies(first + 1, rest)]


def positional(operands: list[Operand], owners: Nat) -> list[Place]:
    """Where the positional values stand, with ``owners`` words of ``held`` in use."""
    match operands:
        case []:
            return []
        case [Single(value), *rest]:
            return [There(value), *positional(rest, owners)]
        case [Fixed(values), *rest]:
            return append(mapped(values, There), positional(rest, owners))
        case [Changing(values), *rest]:
            return append(copies(owners, values), positional(rest, owners + length(values)))


def positional_held(operands: list[Operand]) -> list[Nat]:
    """What these operands put into ``held``."""
    match operands:
        case []:
            return []
        case [Changing(values), *rest]:
            return append(values, positional_held(rest))
        case [_, *rest]:
            return positional_held(rest)


def entry_places(entries: list[Entry], owners: Nat) -> list[Place]:
    match entries:
        case []:
            return []
        case [_, *rest]:
            return [Here(owners + 0), *entry_places(rest, owners + 2)]


def entry_held(entries: list[Entry]) -> list[Nat]:
    """The name has an owner too, for the callee can clear the dict."""
    match entries:
        case []:
            return []
        case [Item(name, value), *rest]:
            return [value, name, *entry_held(rest)]


def keyword(operands: list[Keyword], owners: Nat) -> list[Place]:
    """Where the values of the keywords stand."""
    match operands:
        case []:
            return []
        case [Named(_, value), *rest]:
            return [There(value), *keyword(rest, owners)]
        case [Mapping(entries), *rest]:
            return append(entry_places(entries, owners), keyword(rest, owners + length(entry_held(entries))))


def keyword_held(operands: list[Keyword]) -> list[Nat]:
    match operands:
        case []:
            return []
        case [Mapping(entries), *rest]:
            return append(entry_held(entries), keyword_held(rest))
        case [_, *rest]:
            return keyword_held(rest)


def counted(index: Nat, words: Nat) -> list[Nat]:
    """The words of ``held`` that get an owner, ``words`` of them from ``index`` on."""
    match words:
        case 0:
            return []
        case _:
            return [index, *counted(index + 1, words - 1)]


def released(count: Nat) -> list[Nat]:
    """The words whose owners ``_unpacked_release`` gives back, one after the other."""
    match count:
        case 0:
            return []
        case _:
            return [count - 1, *released(count - 1)]


def values_at_most() -> Nat:
    return 8


def words_held() -> Nat:
    return 16


def made_in_place(star: Bool, several: Bool, constant: Bool, quiet: Bool) -> Bool:
    """Whether the compiler makes ``*x`` a tuple before it evaluates the next
    operand. ``quiet``: evaluating those that follow runs nothing."""
    return band(star, band(several, band(bnot(constant), bnot(quiet))))
