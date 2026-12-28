"""The object that texts of no or one byte share, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_shared_text``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Nat


def holds(place: Nat) -> list[Nat]:
    """The bytes of the object at this place of ``pcc_ascii_image_chars``."""
    return [place] if place < 128 else []


def picked(text: list[Nat]) -> Nat:
    """``pcc_ascii_image_text``: a place of the table, or 129 for none."""
    match text:
        case []:
            return 128
        case [byte, *rest]:
            match rest:
                case []:
                    return byte if byte < 128 else 129
                case _:
                    return 129
