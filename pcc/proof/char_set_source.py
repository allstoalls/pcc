"""The set of a string's ASCII characters, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_char_set``. Do not edit: change
``py_str_accessors.py`` and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Fn, Nat


def cleared(place: Nat) -> Bool:
    """The bytes of an entry after ``memset``."""
    return False


def marked(bits: Fn[Nat, Bool], byte: Nat) -> Fn[Nat, Bool]:
    return (lambda place: True if place == byte else bits(place)) if byte < 128 else bits


def filled(text: list[Nat], bits: Fn[Nat, Bool]) -> Fn[Nat, Bool]:
    """``_fill_char_set`` from one byte of the string on."""
    match text:
        case []:
            return bits
        case [byte, *rest]:
            return filled(rest, marked(bits, byte))
