"""Counted ownership projection for a valid descriptor subclass payload.

The receiver and slot identity are held valid. The field transaction makes
the empty check and successful retain/publication indivisible. A reader
returns its own reference, and replacing the slot transfers only the slot
owner, not the reader's reference. Valid refcounts and mutual exclusion
of the actual lock are premises.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat

def units(present:Bool)->Nat:
    return 1 if present else 0

def installs(bound:Bool,valid:Bool)->Bool:
    if bound:
        return False
    return valid

def bound_after(bound:Bool,valid:Bool)->Bool:
    if bound:
        return True
    return valid

def reader_held(outside:Nat,slot:Bool)->Nat:
    return outside+units(slot)+units(slot)

def reader_after_replacement(outside:Nat,slot:Bool)->Nat:
    return outside+units(slot)

def reader_finished(outside:Nat)->Nat:
    return outside

def candidate_after_first_install(outside:Nat)->Nat:
    return outside+2

def candidate_after_lost_install(outside:Nat)->Nat:
    return outside
