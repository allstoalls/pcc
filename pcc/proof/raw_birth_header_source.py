"""Successful ordinary raw allocation's projected count word.

Fresh raw storage is private while the runtime zeroes and initializes
the header. Only successful raw registration publishes the identity.
The projected memory describes allocation identity and count word,
not payload initialization, tag layout or a failed allocation.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg
from pcc.proof.memory import Memory,At,Count,put
from pcc.proof.managed_registry_heap import born_memory

def birth_header(m:Memory,size:Nat)->Memory:
    return put(born_memory(m,size),At(m.next,0),0,Count(nonneg(1)))
