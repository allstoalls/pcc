"""Stopped-world managed index slice, pinned actual AST 445b69bc8165fa58998cefb8c3daa93648a5107ecda0557bd3842f635ab6bfc7.

The suffix is the physical slot stream starting at the actual cursor.
Stable live storage, nonnegative valid index/count/budget, exact flag-mask
predicate and disjoint output are premises. No claim across a back-shift
or an unlocked mutation. Capacity and budget decrease exactly as the
source increments total and examined. A null slot never reads flags.
For a non-null rebound table and active cursor, a changed table identity
resets the start to zero; already emitted old-table rows are not part of
the new ordered stream. Same-address back-shift/ABA and completed cursor
reactivation are not covered.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Fn, Nat


def start_position(previous: Nat, current: Nat, slot: Nat) -> Nat:
    return slot if previous == current else 0


def eligible(nonnull: Bool, required: Bool, excluded: Bool) -> Bool:
    if nonnull:
        return required and not excluded
    return False


def examined(rows: list[Nat], matches: Fn[Nat,Bool], capacity: Nat, budget: Nat) -> Nat:
    match capacity,budget,rows:
        case (0,_,_):
            return 0
        case (_,0,_):
            return 0
        case (_,_,[]):
            return 0
        case (_,_,[obj,*rest]):
            if matches(obj):
                return examined(rest,matches,capacity-1,budget-1)+1
            return examined(rest,matches,capacity,budget-1)+1


def writes(rows: list[Nat], matches: Fn[Nat,Bool], capacity: Nat, budget: Nat) -> list[Nat]:
    match capacity,budget,rows:
        case (0,_,_):
            return []
        case (_,0,_):
            return []
        case (_,_,[]):
            return []
        case (_,_,[obj,*rest]):
            if matches(obj):
                return [obj,*writes(rest,matches,capacity-1,budget-1)]
            return writes(rest,matches,capacity,budget-1)


def next_slot(start: Nat,rows: list[Nat],matches: Fn[Nat,Bool],capacity: Nat,budget: Nat) -> Nat:
    return start+examined(rows,matches,capacity,budget)


def done(rows: list[Nat], matches: Fn[Nat,Bool],capacity: Nat,budget: Nat) -> Bool:
    return examined(rows,matches,capacity,budget)==len(rows)
