"""The lists of the kept mappings and what a mapping's state word says.

Written by ``python -m pcc.proof.extract_kept_mappings``. Do not edit: change
the allocator and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Fn, Nat


def left(full: Bool, mappings: list[Nat]) -> list[Nat]:
    """What stays of a list: nothing when there is no room for one more."""
    return [] if full else mappings


def lists_with(lists: Fn[Nat, list[Nat]], here: Nat, user: Nat, full: Bool) -> Fn[Nat, list[Nat]]:
    return lambda i: [user, *left(full, lists(i))] if i == here else left(full, lists(i))


def state_with(kept: Fn[Nat, Bool], user: Nat, full: Bool) -> Fn[Nat, Bool]:
    return lambda q: True if q == user else (False if full else kept(q))


def is_full(held: Nat, size: Nat) -> Bool:
    return 8388608 < held + size


def bytes_with(held: Nat, size: Nat) -> Nat:
    return (0 if is_full(held, size) else held) + size


def following(mappings: list[Nat]) -> list[Nat]:
    match mappings:
        case []:
            return []
        case [_, *rest]:
            return rest


def lists_without(lists: Fn[Nat, list[Nat]], here: Nat) -> Fn[Nat, list[Nat]]:
    return lambda i: following(lists(i)) if i == here else lists(i)


def state_without(kept: Fn[Nat, Bool], user: Nat) -> Fn[Nat, Bool]:
    return lambda q: False if q == user else kept(q)
