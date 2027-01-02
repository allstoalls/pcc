"""What may stand between a ``retain`` and the release that takes it back.

Written by ``python -m pcc.proof.extract_taken_back``. Do not edit: change the
compiler and write it again.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.heap_safety import Acquire, Heap, perform
from pcc.proof.runtime import Data, Nat


class Between(Data):
    pass


@dataclass(frozen=True)
class Reads(Between):
    """An instruction, or a call of a helper, that changes no memory."""


@dataclass(frozen=True)
class RetainsToo(Between):
    """Another ``retain``, maybe of the same object."""
    v: Nat


def does(h: Heap, step: Between) -> Heap:
    match step:
        case Reads():
            return h
        case RetainsToo(v):
            return perform(h, Acquire(v))
