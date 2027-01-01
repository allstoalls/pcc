"""Locked source publication of one interpreter dictionary.

An initialized dictionary is borrowed from a non-replaced slot.
A fresh candidate is allocated before reacquiring the graph lock.
The first serialized contender transfers its counted owner into
the slot without changing the count. A losing candidate is released
after unlocking. The TLS thread-state word holds a static interpreter
pointer; it does not hold a new managed-object credit.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool
from pcc.proof.prelude import Maybe,Nothing,Just
from pcc.proof.memory import Memory,Global,At,Link,put

def selected(slot:Maybe[Nat],candidate:Nat)->Nat:
    match slot:
        case Nothing():return candidate
        case Just(v):return v

def publish(slot:Maybe[Nat],candidate:Nat)->Maybe[Nat]:
    return Just(selected(slot,candidate))

def published_dict(m:Memory,slot:Nat,candidate:Nat)->Memory:
    return put(m,Global(slot),0,Link(At(candidate,0)))
