"""The generations of the automatic collections, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_generations``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat


def due(young_runs: Int, middle_runs: Int, pending: Int, quarter: Int, threshold1: Int, threshold2: Int) -> Nat:
    """``_gc_generation_due``; ``quarter`` is ``after_full // 4``."""
    return 2 if threshold2 < middle_runs and quarter <= pending else (1 if threshold1 < young_runs else (0))


def pended(base: Int, tracked: Int) -> Int:
    """``_gc_full_pending``: what has come since the last full collection."""
    return 0 if tracked < base else tracked - base


def based(base: Int, tracked: Int) -> Int:
    """The level that it is counted from afterwards."""
    return tracked if tracked < base else base


class Step(Data):
    """What touches the middle generation, each with the world stopped."""


@dataclass(frozen=True)
class Young(Step):
    """A young collection (request 1) that kept these objects."""

    kept: list[Nat]


@dataclass(frozen=True)
class Middle(Step):
    """A young collection that takes the middle generation in (request 2)."""


@dataclass(frozen=True)
class Begin(Step):
    """A full collection begins."""


@dataclass(frozen=True)
class Finish(Step):
    """It gives its nodes up."""


def running(full: Bool, step: Step) -> Bool:
    """Whether a full collection has nodes after the step: ``pcc_gc_full_phase``."""
    match step:
        case Young(_):
            return full
        case Middle():
            return full
        case Begin():
            return True
        case Finish():
            return False


def noted(full: Bool, middle: list[Nat], step: Step) -> list[Nat]:
    """The addresses in ``pcc_gc_middle_blocks`` after the step."""
    match step:
        case Young(kept):
            return middle if full else append(kept, middle)
        case Middle():
            return middle if full else []
        case Begin():
            return []
        case Finish():
            return middle


def rejoined(cell: Fn[Nat, Bool], large: Fn[Nat, Bool], tracked: Fn[Nat, Bool], middle: list[Nat]) -> list[Nat]:
    """The addresses that ``_middle_rejoin`` makes young and gives a node."""
    match middle:
        case []:
            return []
        case [address, *rest]:
            return ([address, *rejoined(cell, large, tracked, rest)] if (cell(address) or large(address)) and tracked(address)
                    else rejoined(cell, large, tracked, rest))
