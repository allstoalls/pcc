"""A flag that is 0 only over an empty slot may as well be 1.

``pcc.ir.optimization.indexed_flags`` finds the flags that say whether a slot
owns its value, and among them those that say no more than the slot itself:
wherever a function stores a value in the slot it writes 1, and wherever it
writes 0 the slot is empty. The flag then decides only whether the slot is let
go of, and to let go of an empty slot does nothing.

A run is the list of what it does with one slot. ``Fill`` stores a value that
the slot owns, with the flag. ``Take`` empties the slot without a release and
writes 0: its reference went elsewhere. ``Drop`` lets go of the slot if the
flag says so and writes 0. ``Swap`` is a call that puts a new owned value there
and releases the old one if its bit is set. The function goes on alike after
either answer of a flag, so the flag changes nothing else.

``same_releases``: with 1 in place of every read, the run releases the same
values in the same order. ``same_slot``: it leaves the same value in the slot.

That a block of the function does one of these four things each time it writes
the flag or the slot is what the pass checks in the block; it refuses any other
flag (tests/python/test_indexed_flags.py). That what the runtime puts in a root
is owned is a premise.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Eq, Just, Maybe, Nothing, Refl, cong
from pcc.proof.runtime import Bool, Data, Nat, impossible


class Step(Data):
    """What a run does with a slot and its flag."""


@dataclass(frozen=True)
class Fill(Step):
    value: Nat


@dataclass(frozen=True)
class Take(Step):
    pass


@dataclass(frozen=True)
class Drop(Step):
    pass


@dataclass(frozen=True)
class Swap(Step):
    value: Nat


def let_go(slot: Maybe[Nat], then: list[Nat]) -> list[Nat]:
    """What pcc_gc_clear_root releases: nothing for an empty slot."""
    match slot:
        case Nothing():
            return then
        case Just(value):
            return [value, *then]


def released(steps: list[Step], flag: Bool, slot: Maybe[Nat]) -> list[Nat]:
    """The values that the run releases, in order."""
    match steps:
        case []:
            return []
        case [Fill(value), *rest]:
            return released(rest, True, Just(value))
        case [Take(), *rest]:
            return released(rest, False, Nothing())
        case [Drop(), *rest]:
            if flag:
                return let_go(slot, released(rest, False, Nothing()))
            return released(rest, False, slot)
        case [Swap(value), *rest]:
            if flag:
                return let_go(slot, released(rest, True, Just(value)))
            return released(rest, True, Just(value))


def released_always(steps: list[Step], slot: Maybe[Nat]) -> list[Nat]:
    """The same with 1 for each read of the flag."""
    match steps:
        case []:
            return []
        case [Fill(value), *rest]:
            return released_always(rest, Just(value))
        case [Take(), *rest]:
            return released_always(rest, Nothing())
        case [Drop(), *rest]:
            return let_go(slot, released_always(rest, Nothing()))
        case [Swap(value), *rest]:
            return let_go(slot, released_always(rest, Just(value)))


def left(steps: list[Step], flag: Bool, slot: Maybe[Nat]) -> Maybe[Nat]:
    """What the run leaves in the slot."""
    match steps:
        case []:
            return slot
        case [Fill(value), *rest]:
            return left(rest, True, Just(value))
        case [Take(), *rest]:
            return left(rest, False, Nothing())
        case [Drop(), *rest]:
            if flag:
                return left(rest, False, Nothing())
            return left(rest, False, slot)
        case [Swap(value), *rest]:
            return left(rest, True, Just(value))


def left_always(steps: list[Step], slot: Maybe[Nat]) -> Maybe[Nat]:
    match steps:
        case []:
            return slot
        case [Fill(value), *rest]:
            return left_always(rest, Just(value))
        case [Take(), *rest]:
            return left_always(rest, Nothing())
        case [Drop(), *rest]:
            return left_always(rest, Nothing())
        case [Swap(value), *rest]:
            return left_always(rest, Just(value))


def fits(flag: Bool, slot: Maybe[Nat]) -> Bool:
    """The flag is 0 only over an empty slot."""
    match slot:
        case Nothing():
            return True
        case Just(_):
            return flag


def same_releases(steps: list[Step], flag: Bool, slot: Maybe[Nat], ok: Eq[fits(flag, slot), True]) -> Eq[
    released(steps, flag, slot), released_always(steps, slot)
]:
    match steps:
        case []:
            return Refl()
        case [Fill(value), *rest]:
            return same_releases(rest, True, Just(value), Refl())
        case [Take(), *rest]:
            return same_releases(rest, False, Nothing(), Refl())
        case [Drop(), *rest]:
            match flag:
                case True:
                    return cong(lambda then: let_go(slot, then), same_releases(rest, False, Nothing(), Refl()))
                case False:
                    match slot:
                        case Nothing():
                            return same_releases(rest, False, Nothing(), Refl())
                        case Just(_):
                            return impossible(ok)
        case [Swap(value), *rest]:
            match flag:
                case True:
                    return cong(lambda then: let_go(slot, then), same_releases(rest, True, Just(value), Refl()))
                case False:
                    match slot:
                        case Nothing():
                            return same_releases(rest, True, Just(value), Refl())
                        case Just(_):
                            return impossible(ok)


def same_slot(steps: list[Step], flag: Bool, slot: Maybe[Nat], ok: Eq[fits(flag, slot), True]) -> Eq[
    left(steps, flag, slot), left_always(steps, slot)
]:
    match steps:
        case []:
            return Refl()
        case [Fill(value), *rest]:
            return same_slot(rest, True, Just(value), Refl())
        case [Take(), *rest]:
            return same_slot(rest, False, Nothing(), Refl())
        case [Drop(), *rest]:
            match flag:
                case True:
                    return same_slot(rest, False, Nothing(), Refl())
                case False:
                    match slot:
                        case Nothing():
                            return same_slot(rest, False, Nothing(), Refl())
                        case Just(_):
                            return impossible(ok)
        case [Swap(value), *rest]:
            return same_slot(rest, True, Just(value), Refl())


def every_run_from_its_start(steps: list[Step]) -> Eq[released(steps, False, Nothing()), released_always(steps, Nothing())]:
    """A frame begins with empty slots."""
    return same_releases(steps, False, Nothing(), Refl())
