"""A number from the environment, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_gc_setting``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.gc_shared_controls_source import threshold_set
from pcc.proof.prelude import monus
from pcc.proof.runtime import Int, Nat, negsuc, nonneg


def cut(value: Nat, most: Nat) -> Nat:
    return most if most < value else value


def spelled(text: list[Nat], value: Nat, unset: Int, most: Nat) -> Int:
    """The loop, from a place in the text on."""
    match text:
        case []:
            return nonneg(value)
        case [ch, *rest]:
            if ch < 48 or 57 < ch:
                return unset
            return spelled(rest, cut(value * 10 + monus(ch, 48), most), unset, most)


def setting(text: list[Nat], unset: Int, most: Nat) -> Int:
    match text:
        case []:
            return unset
        case [_, *_]:
            return spelled(text, 0, unset, most)


def threshold_at_start(old: Nat, text: list[Nat]) -> Nat:
    """The collector's threshold after the configuration has read PCC_GC_THRESHOLD."""
    return threshold_set(old, setting(text, negsuc(0), 2147483647))
