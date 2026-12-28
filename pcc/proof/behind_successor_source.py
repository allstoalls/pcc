"""When an edge may go past a block whose values are used further on, as jump threading decides it.

Written by ``python -m pcc.proof.extract_behind_successor``. Do not edit:
change the pass and write it again. A block is a number.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Bool, Data, Nat


class Names(Data):
    """Some blocks."""


@dataclass(frozen=True)
class NoName(Names):
    """None."""


@dataclass(frozen=True)
class Name(Names):
    first: Nat
    others: Names


class Blocks(Data):
    """The blocks of a function, each with its predecessors."""


@dataclass(frozen=True)
class NoBlock(Blocks):
    """No more."""


@dataclass(frozen=True)
class Block(Blocks):
    name: Nat
    before: Names
    rest: Blocks


def before(blocks: Blocks, place: Nat) -> Names:
    match blocks:
        case NoBlock():
            return NoName()
        case Block(name, names, rest):
            return names if name == place else before(rest, place)


def alone(names: Names) -> Bool:
    """Whether there is one."""
    match names:
        case NoName():
            return False
        case Name(_, others):
            match others:
                case NoName():
                    return True
                case Name(_, _):
                    return False


def first(names: Names) -> Nat:
    match names:
        case NoName():
            return 0
        case Name(one, _):
            return one


def behind(blocks: Blocks, place: Nat, block: Nat, successor: Nat, steps: Nat) -> Bool:
    match steps:
        case 0:
            return False
        case _:
            return True if place == successor else (
                False if place == block else alone(before(blocks, place)) and behind(blocks, first(before(blocks, place)), block, successor, steps - 1)
            )


def is_behind(blocks: Blocks, place: Nat, block: Nat, successor: Nat) -> Bool:
    """What the pass asks of each place where a value of ``block`` is used."""
    return behind(blocks, place, block, successor, 64)
