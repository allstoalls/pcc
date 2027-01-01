"""Admitted heap-word projection of a stable immortal retain/drop.

These are valid live objects after publication, not arbitrary pointers
or an intermediate immortalization cut. The owned slot is still cleared
by role 1; the child's actual header count does not change. Diagnostic
counters are outside this heap-word projection.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.memory import Memory,At,Link,Null,put


def immortal_retain(m:Memory,q:Nat)->Memory:
    return m


def immortal_release(m:Memory,q:Nat)->Memory:
    return m


def clear_immortal_child(m:Memory,b:Nat,o:Nat,q:Nat)->Memory:
    return immortal_release(put(m,At(b,o),0,Link(Null())),q)
