"""Actual cache word projections at atomic linearization points.

Raw fills and retirement serialize under the allocator lock; raw descriptors
remain mapped but their slab binding may retire. Unlocked fills publish only
kind-1 descriptors after acquiring a radix leaf, and cached reads acquire the
published descriptor. Kind-1 descriptors never retire. The cache projection
retirement is a compare-exchange against the exact raw descriptor, so it does
not clear a competing object fill. The sweep over all 16 page keys visits
every slot that could contain that raw descriptor. Object slab coverage uses
the completed registration premise; initialization is not itself a cache
transaction. The benchmark toggle is only exact under quiescent callers.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat

def retire_slot(current: Nat, raw: Nat) -> Nat:
    return 0 if current == raw else current

def unlocked_fill(current: Nat, span: Nat, kind: Nat, enabled: Bool) -> Nat:
    return span if span != 0 and kind == 1 and enabled else current
