"""Age filters of the real flag-only incremental GC build.

A newly tracked object is young. An examined survivor loses its young
bit even while the full cycle is active (the middle flag only chooses
where to remember it). The old-tracked build filter can now admit it,
subject to its actual validated cell and index insertion. Track epochs
rather than reused numeric addresses when charging an admission.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool

def new_young()->Bool:
    return True

def after_examined_survivor(active:Bool)->Bool:
    return False

def can_admit(tracked:Bool,young:Bool,unique_insert:Bool)->Bool:
    return tracked and (not young and unique_insert)
