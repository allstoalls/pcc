"""Raw terminal release cut, generated from production source.

Scope: the ordinary raw unregister tail and the final guarded free in
pcc_gc_free_object_memory. The earlier managed, owner and lease checks
and the same identity across lock changes are premises, not silently
collapsed into successful registration. A negative result retains storage.
"""
from __future__ import annotations
from pcc.proof.runtime import Int, nonneg
from pcc.proof.prelude import Tt, Unit
from pcc.proof.memory import Memory, Ptr, Out, Done, free

def admitted_release(m: Memory, obj: Ptr, unregister: Int) -> Out[Unit]:
    return Done(m,Tt()) if unregister < nonneg(0) else free(m,obj)
