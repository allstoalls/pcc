"""The numbers with which the runtime counts the characters of a text.

Written by ``python -m pcc.proof.extract_character_count``. Do not edit: change
the runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.prelude import monus
from pcc.proof.runtime import Bool, Nat


def flag(byte: Nat) -> Nat:
    """``(word >> 7) & ((word >> 6) ^ -1) & ONES`` in one byte: its lowest bit."""
    return 1 if byte // 128 % 2 == 1 and not byte // 64 % 2 == 1 else 0


def starts(more: Nat) -> Nat:
    """What ``_utf8_word_starts`` answers for these flags."""
    return monus(8, more * 72340172838076673 % 18446744073709551616 // 72057594037927936)


def marked(byte: Nat) -> Bool:
    """Whether the test of four words finds something in this byte."""
    return byte // 128 % 2 == 1


def four_words() -> Nat:
    """What four words count for when the test finds nothing."""
    return 32


def begins(byte: Nat) -> Bool:
    """``(byte & 192) != 128``, for the bytes after the last word."""
    return not byte // 64 == 2
