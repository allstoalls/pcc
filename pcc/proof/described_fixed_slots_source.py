"""Fixed-only callback trace, extracted from the described-layout visitor.

Written by ``python -m pcc.proof.extract_described_fixed``. Do not edit.
Premises and limits are in that extractor; this is not a GC lifetime proof.
"""
from __future__ import annotations
from pcc.proof.memory import At, Field, Slot
from pcc.proof.prelude import Cons, List, Nil
from pcc.proof.runtime import Fn, Nat, nonneg


def fixed_visit(read: Fn[Nat, Nat], owner: Nat, total: Nat, cursor: Nat, budget: Nat) -> List[Slot]:
    match budget:
        case 0:
            return Nil()
        case _:
            return Cons(Field(At(owner, read(40 + cursor * 8)), nonneg(1)), fixed_visit(read, owner, total, cursor + 1, budget - 1)) if cursor < total else Nil()
