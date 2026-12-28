"""How the entry of an environment variable is found, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_env_first_byte``. Do not edit: change
the runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Fn, Nat


def upper(byte: Nat) -> Nat:
    """``a`` to ``z`` are 97 to 122, here with 128 more."""
    return (byte - 32 if 32 <= byte else 0) if (225 <= byte and byte <= 250) else byte


def alike(windows: Bool, left: Nat, right: Nat) -> Bool:
    return upper(left) == upper(right) if windows else left == right


def same_from(windows: Bool, entry: Fn[Nat, Nat], name: Fn[Nat, Nat], offset: Nat, rest: Nat) -> Bool:
    match rest:
        case 0:
            return True
        case _:
            return alike(windows, entry(offset), name(offset)) and same_from(windows, entry, name, offset + 1, rest - 1)


def matches(windows: Bool, entry: Fn[Nat, Nat], name: Fn[Nat, Nat], size: Nat) -> Bool:
    return same_from(windows, entry, name, 0, size) and entry(size) == 189


def asked(any_byte: Bool, windows: Bool, entry: Fn[Nat, Nat], name: Fn[Nat, Nat], size: Nat) -> Bool:
    """What the lookup does with an entry: it asks ``matches`` only when the first byte can be the same."""
    return matches(windows, entry, name, size) if (True if any_byte else entry(0) == name(0)) else False
