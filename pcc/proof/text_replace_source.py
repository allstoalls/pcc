"""How ``str.replace`` finds the places of ``old`` and writes the pieces between them.

Written by ``python -m pcc.proof.extract_text_replace``. Do not edit: change
the runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.lists import append
from pcc.proof.prelude import monus
from pcc.proof.runtime import Bool, Fn, Int, Nat, suc


def turned_away(start: Int, size: Int, width: Int, step: Int) -> Bool:
    """What ``_find`` asks before it reads a byte."""
    return start < 0 or start > size or width < 0 or (step != 1 and step != 2)


def first(hit: Fn[Nat, Bool], at: Nat, places: Nat) -> Nat:
    """How far from ``at`` the first of ``places`` starts stands that ``hit`` is true of; ``places`` for none."""
    match places:
        case 0:
            return 0
        case _:
            return 0 if hit(at) else suc(first(hit, at + 1, places - 1))


def seek(letter: Fn[Nat, Bool], rest: Fn[Nat, Bool], rounds: Nat, at: Nat, places: Nat) -> Nat:
    """``pcc_byte_find``: memchr goes to the next first letter, memcmp asks for the rest."""
    match rounds:
        case 0:
            return places
        case _:
            if first(letter, at, places) < places:
                if rest(at + first(letter, at, places)):
                    return first(letter, at, places)
                return suc(first(letter, at, places)) + seek(letter, rest, rounds - 1, suc(at + first(letter, at, places)), monus(places, suc(first(letter, at, places))))
            return places


def copy(text: Fn[Nat, Nat], at: Nat, size: Nat) -> list[Nat]:
    """memmove of ``size`` bytes from ``at``."""
    match size:
        case 0:
            return []
        case _:
            return [text(at), *copy(text, at + 1, size - 1)]


def pieces(text: Fn[Nat, Nat], new: list[Nat], hit: Fn[Nat, Bool], w: Nat, left: Nat, at: Nat, size: Nat) -> list[Nat]:
    """The second loop with ``left`` matches to write; ``old`` has ``w + 1`` bytes."""
    match left:
        case 0:
            return copy(text, at, size)
        case _:
            if first(hit, at, monus(size, w)) < monus(size, w):
                return append(copy(text, at, first(hit, at, monus(size, w))), append(new, pieces(
                    text, new, hit, w, left - 1, at + first(hit, at, monus(size, w)) + suc(w), monus(size, first(hit, at, monus(size, w)) + suc(w)))))
            return copy(text, at, size)


def count(hit: Fn[Nat, Bool], w: Nat, left: Nat, at: Nat, size: Nat) -> Nat:
    """The first loop with a limit of ``left``."""
    match left:
        case 0:
            return 0
        case _:
            if first(hit, at, monus(size, w)) < monus(size, w):
                return suc(count(hit, w, left - 1, at + first(hit, at, monus(size, w)) + suc(w), monus(size, first(hit, at, monus(size, w)) + suc(w))))
            return 0
