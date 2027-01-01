"""Completed ordinary native atomic positive-count update projections.

The source retains by one relaxed atomic RMW and drops a nonterminal
count by successful release CAS (failed CAS retries). The old observed
value is the value at that write's linearization, not a stale earlier
load. Admission (ordinary, non-immortal, valid counted owner) and
nonwrapping signed 64-bit counts are premises; checked/terminal paths
and arbitrary callback effects are not projected as one write.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg,suc
from pcc.proof.prelude import monus
from pcc.proof.memory import Memory,At,Count,put

def retained_word(m:Memory,obj:Nat,old:Nat)->Memory:
    return put(m,At(obj,0),0,Count(nonneg(suc(old))))

def dropped_word(m:Memory,obj:Nat,old:Nat)->Memory:
    return put(m,At(obj,0),0,Count(nonneg(monus(old,1))))
