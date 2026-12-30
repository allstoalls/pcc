"""Source-derived layout for the owned native FILE read root window.

The positive-length binary path reaching fread has the borrowed and owned
frame linked (if enabled and registration succeeds), successful first-slot
copy, and the wait bracket entirely before cleanup. Cleanup drops the
owned inputs and then leaves both maps. The count-based theorem also applies
when the registry is disabled if the retained reference is counted.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat

def first_slot() -> Nat:
    return 0

def slot_bytes() -> Nat:
    return 8

def owned_slots() -> Nat:
    return 8

def borrowed_slots() -> Nat:
    return 5

def cleanup_start() -> Nat:
    return 5
