"""Iterator state field ownership, with a valid live receiver and slot.

The concrete source snapshot owns a counted heap reference independently
of the receiver's field. Null and tagged values own no count; an immediate
observation is used only for tag tests and decoding. The source holds a
stable internal tuple while traversing it. Field publication, scalar
replacement and collector traversal use the same instance transaction.
Logical concurrent next() ordering is not a premise or a conclusion.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat

def units(present:Bool)->Nat:
    return 1 if present else 0

def before_snapshot(outside:Nat,present:Bool)->Nat:
    return outside+units(present)

def after_snapshot(outside:Nat,present:Bool)->Nat:
    return outside+units(present)+units(present)

def after_replacement(outside:Nat,present:Bool)->Nat:
    return outside+units(present)

def after_release(outside:Nat)->Nat:
    return outside

def snapshot_releases(acquired:Bool)->Nat:
    return units(acquired)

def scalar_prepare(outside:Nat,old_counted:Bool)->Nat:
    return outside+units(old_counted)

def scalar_finish(outside:Nat)->Nat:
    return outside

def reader_uses_stripe(alone:Bool,immediate:Bool,containers:Bool)->Bool:
    if alone or immediate:
        return False
    return containers
