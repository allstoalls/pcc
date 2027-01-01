"""Source method result publication before extension unlock.

The activation registers its 16 owning slots, slot zero is the managed
result lane, and the explicit no-park interval publishes the foreign
NEW result before a possibly yielding extension-lock leave. Native
type values use a separate raw cell. This model assumes successful
registration, valid classification and foreign NEW ownership.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool
from pcc.proof.memory import Memory,Ptr,Link,put

def at_unlock(m:Memory,managed:Ptr,raw:Ptr,value:Ptr,native_type:Bool)->Memory:
    return put(m,raw,0,Link(value)) if native_type else put(m,managed,0,Link(value))

def managed_slot()->Nat:
    return 0

def owner_slots()->Nat:
    return 16
