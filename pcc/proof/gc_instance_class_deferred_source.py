"""Actual final instance class-slot owner handoff during stopped disposal.

Only the selected ordinary instance deallocator branch is projected:
the original class slot at byte 16 is reloaded after other owner
releases, nulled, then its nonnull counted owner is decref'd. The
actual full slot visitor reports the class at ordinal zero as role 2.
For the checked terminal-last branch with the stopped deferred scope
open, the original class owner becomes one FIFO record instead of
decrementing the physical header. For the nonterminal branch, exactly
one count is decremented. Other deallocator actions remain separate.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.prelude import Unit
from pcc.proof.memory import World,Memory,At,Out,Null,Link,bind,load_ptr,store,release
from pcc.proof.deferred_queue_words_source import append_record


def class_then_enqueue(w:World,m:Memory,owner:Nat,pending:Nat)->Out[Unit]:
    return bind(load_ptr(m,At(owner,16),0),lambda image:lambda cls:
        bind(store(image,At(owner,16),0,Link(Null())),lambda cleared:lambda _:
            append_record(w,cleared,At(pending,0),cls)))


def class_then_pay(m:Memory,owner:Nat)->Out[Unit]:
    return bind(load_ptr(m,At(owner,16),0),lambda image:lambda cls:
        bind(store(image,At(owner,16),0,Link(Null())),lambda cleared:lambda _:
            release(cleared,cls)))
