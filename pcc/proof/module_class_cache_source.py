"""Projection for strong-CAS publication of a completed immortal class.

Construction returns one unpublished owner; no external candidate escapes.
A successful compare-exchange transfers that owner to the permanent cache;
a failed candidate clears immortality and releases the frame owner.
Readers acquire the same non-replaced word. These are scoped lifetime
and atomic-operation premises, not a proof of every class operation.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat

def selected(bound:Bool,old:Nat,candidate:Nat)->Nat:
    return old if bound else candidate

def cache_owner(won:Bool)->Nat:
    return 1 if won else 0

def retired_owner(won:Bool)->Nat:
    return 0 if won else 1

def candidate_immortal(won:Bool)->Bool:
    return won

def local_owner_after(won:Bool)->Nat:
    return 0

def published_after(bound:Bool,complete:Bool)->Bool:
    return bound or complete
