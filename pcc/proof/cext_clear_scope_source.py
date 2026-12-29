"""Scoped raw-value clear admission and the final opaque-edge fallback.

The initial read-only value traversal is not the disposal verdict. If
a current unreachable candidate has weakrefs or a pending finalizer,
the actual collector reverts to slot-only discovery before batch
selection. Otherwise it has counted collection holds, captures their
object identities and considers one attempt per current candidate. The
clear callback is gated by current unreachable/owned/live identity,
a tp_clear callback and positive detection of a value-only traversal.
If any earlier user window ran, the raw cut declines the stale verdict.
The callback is called after releasing all held table and world levels,
then restores them, renews the stopped-interval timestamp, revalidates owned identities and recomputes the
current value graph. Any newly pending weak or finalizer work excludes
further raw clear attempts. The final disposal verdict is recomputed
with value mode off, and other late settlement stays in the existing
exact collector. A remaining omitted counted edge contributes outside
residue and retains its target.

The model assumes valid synchronous extension traversal and a live
actual hold, complete/unique reported counted edges for initial
discovery, and the existing world/table release and recheck
contracts. It is a scoped no-preexisting-weak/finalizer protocol,
not general direct-value tp_clear support or full GC qualification.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Data,Nat

class Candidate(Data):
    pass

@dataclass(frozen=True)
class C(Candidate):
    safe_batch: Bool
    current_identity: Bool
    held: Bool
    positive: Bool
    reachable: Bool
    has_clear: Bool
    value_only: Bool

def may_clear(c: Candidate) -> Bool:
    return (c.safe_batch and c.current_identity and c.held and c.positive
            and not c.reachable and c.has_clear and c.value_only)

def after_recheck(c: Candidate,current_identity: Bool,reachable: Bool,safe: Bool) -> Candidate:
    return C(safe,current_identity,c.held,c.positive,reachable,c.has_clear,c.value_only)

def initial_value_used(seen: Bool,safe_batch: Bool) -> Bool:
    return seen and safe_batch

def raw_window_may_run(seen: Bool,prior_user_window: Bool) -> Bool:
    return seen and not prior_user_window
