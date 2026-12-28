"""What a test of the order of a str and one ASCII character answers.

Written by ``python -m pcc.proof.extract_text_order``. Do not edit: change
the code generator and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Nat


def less(first: Nat, letter: Nat, length: Nat) -> Bool:
    return first < letter


def not_less(first: Nat, letter: Nat, length: Nat) -> Bool:
    return letter <= first


def not_more(first: Nat, letter: Nat, length: Nat) -> Bool:
    return True if first < letter else (length == 1 if first == letter else False)


def more(first: Nat, letter: Nat, length: Nat) -> Bool:
    return True if letter < first else ((False if length == 1 else True) if first == letter else False)
