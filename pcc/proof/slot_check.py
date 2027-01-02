"""The check of a promotion to registers, as the proof reads it.

``extract_slot_plan.py`` has the text of the optimizer's functions that this
says in checked functions, and refuses any other. A test runs both on the same
plans.

It is about one slot. Blocks and values are numbers. ``ends`` has for a block
the value that its last access left in the slot, and ``Nothing`` if it has no
access. ``entering`` is the dictionary that the check builds: what the slot has
to hold on entry to a block.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Bool, Data, Fn, Nat
from pcc.proof.slot_values import Has, Held, Nothing


class Access(Data):
    """A load or a store of the slot."""


@dataclass(frozen=True)
class Reads(Access):
    """A load, with the value that the plan puts in its place."""
    value: Nat


@dataclass(frozen=True)
class Writes(Access):
    value: Nat


class Ends(Data):
    """What the accesses of a block come to."""


@dataclass(frozen=True)
class Wrong(Ends):
    pass


@dataclass(frozen=True)
class Ended(Ends):
    """What the block leaves in the slot, and the values that it expects there on entry."""
    end: Held
    expects: list[Nat]


class Wanted(Data):
    pass


@dataclass(frozen=True)
class Wants(Wanted):
    """The slot is to hold the value on entry to the block."""
    block: Nat
    value: Nat


class Join(Data):
    pass


@dataclass(frozen=True)
class Joins(Join):
    """A new PHI: its block, its name, and the value that it takes from each block before."""
    block: Nat
    value: Nat
    arriving: Fn[Nat, Nat]


class Asked(Data):
    """What is asked for next, or that a block before leaves another value."""


@dataclass(frozen=True)
class Stops(Asked):
    pass


@dataclass(frozen=True)
class More(Asked):
    starts: list[Wanted]


class Answer(Data):
    pass


@dataclass(frozen=True)
class Refused(Answer):
    pass


@dataclass(frozen=True)
class Going(Answer):
    """What the slot holds on entry to the blocks seen so far, and what is still asked for."""
    entering: Fn[Nat, Held]
    starts: list[Wanted]


def known_at(held: Held) -> Bool:
    match held:
        case Nothing():
            return False
        case Has(_):
            return True


def accessed(accesses: list[Access], end: Held, expects: list[Nat]) -> Ends:
    """The accesses of one block in their order."""
    match accesses:
        case []:
            return Ended(end, expects)
        case [Reads(value), *rest]:
            match end:
                case Nothing():
                    return accessed(rest, Has(value), [value, *expects])
                case Has(left):
                    return accessed(rest, Has(left), expects) if left == value else Wrong()
        case [Writes(value), *rest]:
            return accessed(rest, Has(value), expects)


def entered(entering: Fn[Nat, Held], block: Nat, value: Nat) -> Fn[Nat, Held]:
    return lambda b: Has(value) if block == b else entering(b)


def asks(ends: Fn[Nat, Held], reachable: Fn[Nat, Bool], value: Fn[Nat, Nat], befores: list[Nat], starts: list[Wanted]) -> Asked:
    """The blocks before one: each has to leave its value in the slot."""
    match befores:
        case []:
            return More(starts)
        case [before, *rest]:
            return ask(ends, reachable, value, before, rest, starts, ends(before))


def ask(ends: Fn[Nat, Held], reachable: Fn[Nat, Bool], value: Fn[Nat, Nat], before: Nat, rest: list[Nat], starts: list[Wanted], end: Held) -> Asked:
    match end:
        case Has(left):
            return asks(ends, reachable, value, rest, starts) if left == value(before) else Stops()
        case Nothing():
            return asks(ends, reachable, value, rest, [Wants(before, value(before)), *starts] if reachable(before) else starts)


def joined(ends: Fn[Nat, Held], befores: Fn[Nat, list[Nat]], reachable: Fn[Nat, Bool], apart: Fn[Nat, Bool], entry: Nat,
           joins: list[Join], entering: Fn[Nat, Held], starts: list[Wanted]) -> Answer:
    """The new PHIs."""
    match joins:
        case []:
            return Going(entering, starts)
        case [Joins(block, value, arriving), *rest]:
            return Refused() if block == entry or apart(block) or known_at(entering(block)) else join_on(
                ends, befores, reachable, apart, entry, rest, entered(entering, block, value), asks(ends, reachable, arriving, befores(block), starts))


def join_on(ends: Fn[Nat, Held], befores: Fn[Nat, list[Nat]], reachable: Fn[Nat, Bool], apart: Fn[Nat, Bool], entry: Nat,
            rest: list[Join], entering: Fn[Nat, Held], asked: Asked) -> Answer:
    match asked:
        case Stops():
            return Refused()
        case More(starts):
            return joined(ends, befores, reachable, apart, entry, rest, entering, starts)


def rounds(fuel: Nat, ends: Fn[Nat, Held], befores: Fn[Nat, list[Nat]], reachable: Fn[Nat, Bool], apart: Fn[Nat, Bool], entry: Nat,
           unwritten: Nat, entering: Fn[Nat, Held], starts: list[Wanted]) -> Answer:
    """The loop over what is asked for. It accepts when nothing is left."""
    match fuel:
        case 0:
            return Refused()
        case _:
            match starts:
                case []:
                    return Going(entering, [])
                case [Wants(block, value), *rest]:
                    return enter(fuel - 1, ends, befores, reachable, apart, entry, unwritten, entering, block, value, rest, entering(block))


def enter(fuel: Nat, ends: Fn[Nat, Held], befores: Fn[Nat, list[Nat]], reachable: Fn[Nat, Bool], apart: Fn[Nat, Bool], entry: Nat,
          unwritten: Nat, entering: Fn[Nat, Held], block: Nat, value: Nat, rest: list[Wanted], held: Held) -> Answer:
    match held:
        case Has(had):
            return rounds(fuel, ends, befores, reachable, apart, entry, unwritten, entering, rest) if had == value else Refused()
        case Nothing():
            return Refused() if apart(block) or block == entry and (not value == unwritten) else go_on(
                fuel, ends, befores, reachable, apart, entry, unwritten, entered(entering, block, value),
                asks(ends, reachable, lambda before: value, befores(block), rest))


def go_on(fuel: Nat, ends: Fn[Nat, Held], befores: Fn[Nat, list[Nat]], reachable: Fn[Nat, Bool], apart: Fn[Nat, Bool], entry: Nat,
          unwritten: Nat, entering: Fn[Nat, Held], asked: Asked) -> Answer:
    match asked:
        case Stops():
            return Refused()
        case More(starts):
            return rounds(fuel, ends, befores, reachable, apart, entry, unwritten, entering, starts)


def looped(fuel: Nat, ends: Fn[Nat, Held], befores: Fn[Nat, list[Nat]], reachable: Fn[Nat, Bool], apart: Fn[Nat, Bool], entry: Nat,
           unwritten: Nat, answer: Answer) -> Answer:
    match answer:
        case Refused():
            return Refused()
        case Going(entering, starts):
            return rounds(fuel, ends, befores, reachable, apart, entry, unwritten, entering, starts)


def holds(fuel: Nat, ends: Fn[Nat, Held], befores: Fn[Nat, list[Nat]], reachable: Fn[Nat, Bool], apart: Fn[Nat, Bool], entry: Nat,
          unwritten: Nat, joins: list[Join], starts: list[Wanted]) -> Answer:
    """The whole check of one slot."""
    return looped(fuel, ends, befores, reachable, apart, entry, unwritten,
                  joined(ends, befores, reachable, apart, entry, joins, lambda block: Nothing(), starts))


def none_of(member: Fn[Nat, Bool], befores: list[Nat]) -> Bool:
    match befores:
        case []:
            return True
        case [before, *rest]:
            return (not member(before)) and none_of(member, rest)


def closed(blocks: list[Nat], member: Fn[Nat, Bool], befores: Fn[Nat, list[Nat]]) -> Bool:
    match blocks:
        case []:
            return True
        case [block, *rest]:
            return (member(block) or none_of(member, befores(block))) and closed(rest, member, befores)


def resolved(replacements: Fn[Nat, Nat], final: Fn[Nat, Nat], removed: list[Nat]) -> Bool:
    """Whether each removed load becomes what the value that it read becomes."""
    match removed:
        case []:
            return True
        case [name, *rest]:
            return final(name) == final(replacements(name)) and resolved(replacements, final, rest)
