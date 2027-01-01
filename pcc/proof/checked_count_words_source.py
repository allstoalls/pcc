"""Checked completed native count writes.

Admission is a valid live object, ordinary counted credit (for a drop),
and the source branch actually doing the write. Checked retain may
resurrect an allocated count-zero object. The kernel reads and changes
the count by one RMW; checked terminal drop reaches zero and publishes
the flag before invoking the deallocation tail. The count projection
ends before any callback or release. Deferred last-drop transfer leaves
the current count unchanged; its queue ownership is separate.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.memory import Memory
from pcc.proof.refcount_word_history_source import retained_word,dropped_word

def checked_retain(m:Memory,v:Nat,old:Nat)->Memory:
    return retained_word(m,v,old)

def checked_drop(m:Memory,v:Nat,old:Nat)->Memory:
    return dropped_word(m,v,old)
