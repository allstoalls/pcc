"""Ownership projection for a valid module instance namespace field.

The registry namespace stays owned for the operation, the receiver is live,
and all observed instance slots are valid. A retained snapshot and the
field's owner are separate units. The old and new objects can also alias.
The import protocol and dictionary copying are independent premises.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat

def units(present:Bool)->Nat:
    return 1 if present else 0

def total(outside:Nat,field:Bool,snapshot:Bool)->Nat:
    return outside+units(field)+units(snapshot)

def old_before(outside:Nat,present:Bool)->Nat:
    return total(outside,present,False)

def old_after_snapshot(outside:Nat,present:Bool)->Nat:
    return total(outside,present,present)

def old_after_swap(outside:Nat,present:Bool)->Nat:
    return total(outside,False,present)

def old_after_drop(outside:Nat)->Nat:
    return total(outside,False,False)

def alias_after_swap(outside:Nat)->Nat:
    return total(outside,True,True)

def alias_after_drop(outside:Nat)->Nat:
    return total(outside,True,False)

def new_prepared(outside:Nat)->Nat:
    return outside+1

def new_published(outside:Nat)->Nat:
    return total(outside,True,False)

def reader_uses_stripe(alone:Bool,immediate:Bool,containers:Bool)->Bool:
    if immediate or alone:
        return False
    return containers
