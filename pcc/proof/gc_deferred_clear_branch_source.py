"""Selected actual owned-slot clear and deferred last-owner branch.

Premises: role=1, a valid managed target, no direct disposal bypass,
counts_alone false, actual last count=1, accepted checked terminal gate,
stopped world and private scope open, successful raw allocation. This
branch does not cover the quiet single-thread leaf fast path.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.prelude import Unit
from pcc.proof.memory import World,Memory,Out,At,Null,Link,bind,load_ptr,store
from pcc.proof.deferred_queue_words_source import append_record


def clear_then_enqueue(w:World,m:Memory,b:Nat,o:Nat,pending:Nat)->Out[Unit]:
    # Source branch specialization: role is owned, the original word names
    # a managed object, the direct-dispose bypass is false, and the checked
    # stopped last-drop gate succeeds. The old pointer is loaded before
    # the slot is cleared, exactly as pcc_gc_cycle_clear_slot does.
    return bind(load_ptr(m,At(b,o),0),lambda image:lambda old:
        bind(store(image,At(b,o),0,Link(Null())),lambda cleared:lambda _:
            append_record(w,cleared,At(pending,0),old)))


