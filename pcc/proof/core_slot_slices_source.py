"""Actual core slice ordinal mapping in a stable current layout.

The front-end ABI constants and complete public slice and whole-visit
bodies are pinned. All positions count, including absent entries. List
and tuple use length, dict twice its used-entry count (value before key),
set capacity (null/dummy skipped), and virtual-channel core capacity
(up to 1048576) or one endpoint reference. The object/frame validity,
nonnegative bounded sizes and immutable layout during this exact visit
are premises. A clearing visitor's permitted writes are separately
restricted by the disposal contract (especially dictionary value before
key). No arbitrary user mutation during a visitor is modeled.
"""
from __future__ import annotations
from pcc.proof.memory import At, Field, Slot
from pcc.proof.prelude import Cons, Just, List, Maybe, Nil, Nothing
from pcc.proof.runtime import Bool, Fn, Nat, nonneg

def list_slot(items: Nat,mapped: Bool,i: Nat) -> Maybe[Slot]:
    return Just(Field(At(items,i*8),nonneg(1))) if mapped else Nothing()

def tuple_slot(owner: Nat,i: Nat) -> Maybe[Slot]:
    return Just(Field(At(owner,24+i*8),nonneg(1)))

def dict_slot(entries: Nat,mapped: Bool,present: Fn[Nat,Bool],i: Nat) -> Maybe[Slot]:
    entry=i//2
    if mapped and present(entry):
        return Just(Field(At(entries,entry*24+(16 if i%2==0 else 8)),nonneg(1)))
    return Nothing()

def set_slot(entries: Nat,mapped: Bool,present: Fn[Nat,Bool],i: Nat) -> Maybe[Slot]:
    return Just(Field(At(entries,i*16+8),nonneg(1))) if mapped and present(i) else Nothing()

def channel_core_slot(owner: Nat,i: Nat) -> Maybe[Slot]:
    return Just(Field(At(owner,128+i*8),nonneg(1)))

def channel_endpoint_slot(owner: Nat,i: Nat) -> Maybe[Slot]:
    return Just(Field(At(owner,24),nonneg(1)))

def instance_slot(owner: Nat,i: Nat) -> Maybe[Slot]:
    return Just(Field(At(owner,16),nonneg(2))) if i==0 else Just(Field(At(owner,24+(i-1)*8),nonneg(1)))

def weak_slot(owner: Nat,i: Nat) -> Maybe[Slot]:
    return Just(Field(At(owner,16+i*8),nonneg(3 if i==0 else 1)))

def append_slot(slot: Maybe[Slot],rest: List[Slot]) -> List[Slot]:
    match slot:
        case Nothing():
            return rest
        case Just(s):
            return Cons(s,rest)

def trace(inspect: Fn[Nat,Maybe[Slot]],start: Nat,count: Nat) -> List[Slot]:
    match count:
        case 0:
            return Nil()
        case _:
            return append_slot(inspect(start),trace(inspect,start+1,count-1))

def bounded_trace(inspect: Fn[Nat,Maybe[Slot]],total: Nat,cursor: Nat,budget: Nat) -> List[Slot]:
    match budget:
        case 0:
            return Nil()
        case _:
            return append_slot(inspect(cursor),bounded_trace(inspect,total,cursor+1,budget-1)) if cursor<total else Nil()
