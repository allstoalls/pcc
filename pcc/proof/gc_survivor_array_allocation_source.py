"""Actual selected successful allocation after clear and before free.

The source requests (count + 1) * 8 bytes; NULL fail-stops. Actual
allocation happens after all stopped referent-clears, including their
possible deferred FIFO allocations. The returned pointer is the new
allocation identity, not a presumed preexisting Ready array. The signed
size bound, successful allocation admission, and heap/registry separation
are explicit. The subsequent stack marker word is a separate operation.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg
from pcc.proof.memory import World,Memory,Out,Ptr,malloc


def allocate_survivors(w:World,m:Memory,count:Nat)->Out[Ptr]:
    return malloc(w,m,nonneg((count+1)*8))
