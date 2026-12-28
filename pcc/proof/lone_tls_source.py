"""How the runtime finds a thread-local variable on macOS.

Written by ``python -m pcc.proof.extract_lone_tls``. Do not edit: change
pcc/ir/optimization/lone_tls_address.py and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Nat


def answer(word: Bool, again: Bool, known: Nat, own: Nat) -> Nat:
    """The address that a lookup gives. ``word`` and ``again``: whether
    pcc_counts_alone was 1 at its first and at its second read; ``known``: the
    kept address or 0; ``own``: what the resolver gives to this thread."""
    return (own if known == 0 else known) if word else own


def writes(word: Bool, again: Bool, known: Nat) -> Bool:
    """Whether the lookup keeps an address."""
    return (again if known == 0 else False) if word else again


def written(own: Nat) -> Nat:
    """The address that it keeps."""
    return own
