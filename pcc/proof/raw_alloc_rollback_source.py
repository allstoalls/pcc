"""Private raw object allocation rollback, generated from checked source.

The cut begins after actual fresh allocation and header initialization.
The non-cell origin and valid unique private allocation are premises.
A zero cell-publication result admits raw registration; a negative
registration result has no published key (managed insertion projection).
The modeled free ends that private block. Mapping/allocator accounting
realization is checked separately; no claim about restoring unrelated
allocator caches or diagnostic rows. Other publication paths are outside
this cut, and Fault here means unmodeled, not runtime abort.
"""
from __future__ import annotations
from pcc.proof.memory import Memory, Ptr, Out, Done, Fault, Null, bind, free
from pcc.proof.runtime import Int, nonneg

def raw_rollback(m: Memory, obj: Ptr, publication: Int, registration: Int) -> Out[Ptr]:
    return (Done(m, Null()) if publication < nonneg(0) else
        (bind(free(m, obj), lambda m: lambda _: Done(m, Null()))
         if publication == nonneg(0) and registration < nonneg(0)
         else Fault()))
