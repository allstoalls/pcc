"""Which case of ``py_obj_add`` takes two objects with these tags.

Written by ``python -m pcc.proof.extract_add_order``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Nat


def extension(tag: Nat, extensions: Nat) -> Bool:
    """``pcc_capi_is_cext_type_tag``."""
    return 65536 <= tag and tag < 65536 + extensions


def case_of(at: Nat, bt: Nat, extensions: Nat) -> Nat:
    """The first ``if`` after the one for two operands of one tag that takes them, by its number."""
    if ((True if ((not False) and (bt == 3)) else False) if False else (False if (not (at == 3)) else (True if (False or (bt == 3)) else False))):
        return 0
    if (extension(at, extensions) or extension(bt, extensions)):
        return 1
    if ((at == 5) and ((bt == 11) or (104 <= bt)) and (not extension(bt, extensions))):
        return 2
    if ((at == 4) and ((bt == 11) or (104 <= bt)) and (not extension(bt, extensions))):
        return 3
    if (((at == 17) or (at == 18)) and ((bt == 11) or (104 <= bt)) and (not extension(bt, extensions))):
        return 4
    if ((True if ((at == 11) or (104 <= at) or (at == 10)) else False) or (True if ((bt == 11) or (104 <= bt) or (bt == 10)) else False)):
        return 5
    if (((at == 2) or (at == 1)) and ((bt == 2) or (bt == 1))):
        return 6
    if (False if ((not (at == 16)) and (not (bt == 16))) else (False if ((not (at == 2)) and (not (at == 1)) and (not (at == 3)) and (not (at == 16))) else (False if ((not (bt == 2)) and (not (bt == 1)) and (not (bt == 3)) and (not (bt == 16))) else True))):
        return 7
    if (((at == 3) or (at == 2) or (at == 1)) and ((bt == 3) or (bt == 2) or (bt == 1))):
        return 8
    if (((at == 17) or (at == 18)) and ((bt == 17) or (bt == 18))):
        return 9
    if (at == 4):
        return 10
    if (at == 5):
        return 11
    if (at == 7):
        return 12
    if ((at == 17) or (at == 18)):
        return 13
    return 14


def text_refused() -> Nat:
    """The ``if`` that refuses every operand after a str."""
    return 10


def str_tag() -> Nat:
    return 4


def list_refused() -> Nat:
    """The ``if`` that refuses every operand after a list."""
    return 11


def list_tag() -> Nat:
    return 5


def tuple_refused() -> Nat:
    """The ``if`` that refuses every operand after a tuple."""
    return 12


def tuple_tag() -> Nat:
    return 7
