"""A ready C instance-method wrapper's actual ownership geometry.

The generic allocator reserves the type word at 16. The wrapper has a
distinct callable at 24 in a 32-byte body. Constructor retain/store,
traverse and clear all use that callable word. The slot visitor classifies
the type word as role 2 and the callable as role 1. Successful allocation
and a ready static type are premises, not a proof of cold type publication.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat

def type_word()->Nat:
    return 16

def callable_word()->Nat:
    return 24

def wrapper_bytes()->Nat:
    return 32

def slot_role(offset:Nat)->Nat:
    return 2 if offset==type_word() else 1
