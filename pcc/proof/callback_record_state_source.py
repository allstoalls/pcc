"""The captured record's state word is at byte eight of a 16-byte row.

The pinned finalizer code writes state=1 for its zero observation; the
pinned revalidation code writes state=2 when a row is dropped. Neither
operation writes the object pointer at byte zero.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg
from pcc.proof.memory import Memory,At,Count,put

def record_state(m:Memory,b:Nat,i:Nat,value:Nat)->Memory:
    return put(m,At(b,i*16+8),0,Count(nonneg(value)))
