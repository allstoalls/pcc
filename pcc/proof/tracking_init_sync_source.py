"""Actual once-only mode transition at its locked admission point.

pcc_gc_fix_backend holds the graph lease and rechecks frozen before
calling enter_flag_mode. The mode helper independently rechecks after
taking every tracked shard, so a contender that initially observed zero
cannot retire/reset a later already published young representation.
Completed transition: materialized old nodes are released; then the
young bit is set; the release mode publication is last. Readers acquire
both words. This is an initialization cut, not an invariant that prevents
later legitimate materialization, nor a hardware memory-model proof.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool, Data, Nat

class Mode(Data):
    pass

@dataclass(frozen=True)
class M(Mode):
    published: Bool
    young: Nat
    materialized: Bool
    retirements: Nat

def admit(observed: Bool,locked: Mode) -> Mode:
    if observed or locked.published:
        return locked
    return M(True,131072,False,locked.retirements+1)

def flag_only(mode: Mode) -> Bool:
    return mode.published and not mode.materialized
