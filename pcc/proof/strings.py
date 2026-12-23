"""Python's strings in checked functions.

A string is the list of the numbers of its letters. The checker reads
``len(s)`` as :func:`size`, ``s + t`` as :func:`joined`, ``s[i]`` as
:func:`letter`, ``s[i:j]`` as :func:`part`, ``s == t`` as :func:`same_text` and
``for c in s`` as a loop over :func:`letters`. Python itself runs the source.
"""

from __future__ import annotations

from pcc.proof.lists import (
    append, append_assoc, dropped, item, length, length_append, mapped, same, same_refl, same_true, taken,
)
from pcc.proof.prelude import Eq, cong, monus
from pcc.proof.runtime import Bool, Nat, codes, text

__all__ = [
    "joined",
    "joined_assoc",
    "letter",
    "letters",
    "part",
    "same_text",
    "same_text_refl",
    "same_text_true",
    "size",
    "size_joined",
]


def size(s: str) -> Nat:
    return length(codes(s))


def joined(s: str, t: str) -> str:
    return text(append(codes(s), codes(t)))


def letter(s: str, i: Nat, inside: Eq[i < size(s), True]) -> str:
    return text([item(codes(s), i, inside)])


def letters(s: str) -> list[str]:
    return mapped(codes(s), lambda code: text([code]))


def part(s: str, start: Nat, stop: Nat) -> str:
    return text(taken(dropped(codes(s), start), monus(stop, start)))


def same_text(s: str, t: str) -> Bool:
    return same(codes(s), codes(t))


# -- what is true of them -------------------------------------------------------

def size_joined(s: str, t: str) -> Eq[size(joined(s, t)), size(s) + size(t)]:
    return length_append(codes(s), codes(t))


def same_text_refl(s: str) -> Eq[same_text(s, s), True]:
    return same_refl(codes(s))


def same_text_true(s: str, t: str, p: Eq[same_text(s, t), True]) -> Eq[s, t]:
    return cong(lambda letters: text(letters), same_true(codes(s), codes(t), p))


def joined_assoc(s: str, t: str, r: str) -> Eq[joined(joined(s, t), r), joined(s, joined(t, r))]:
    return cong(lambda letters: text(letters), append_assoc(codes(s), codes(t), codes(r)))
