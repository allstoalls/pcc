"""Actual collector schedule from hold through clear, generated from source.

The cut loops and helper functions are phase interfaces, not re-proved
callees. Their observed AST fingerprints:
_maybe_finalize_unreachable: 11308bc4f67bfe73f11aab1bf88a78778ded0f897ddf82e18e8574fdfed89baa
_recheck_batch: a251f1284cb1f16ee6a25e7e4b48a48871c1a948137e4fae4eb472ea85012b49
collect_clear: cf6d85d81e15d1ed50da1d7b09fe63b5bf609acafe02297873ae70a19a9fbf48
collect_hold: a46ff95fd9c4369d8613f87d7e78eb5b746decaab7da4445fd8d5486785e8d41
collect_rearm: d4a876c8c7b21dab2e558e6fa02e60fdcd8a3496b2f99b551b8f684103001ce8
"""
from __future__ import annotations
from pcc.proof.collector_finalization_events import (
    Schedule, End, Step, HoldBatch, PendingAllocate, PendingNull, QueueWeak, UnlockTable,
    ReleaseWorld, RunWeak, FinalizeBatch, ReacquireWorld, LockTable, RecheckBatch,
    RearmBatch, ClearLateWeak, ClearReferents,
)
from pcc.proof.runtime import Bool, Int, Nat, nonneg


def schedule(weak: Nat, user: Bool, depth: Int) -> Schedule:
    return Step(HoldBatch((nonneg(1) if user else nonneg(0))), Step(PendingAllocate(16), Step(PendingNull(0), Step(PendingNull(8), Step(QueueWeak(nonneg(weak)), (Step(UnlockTable(), Step(ReleaseWorld(depth), (Step(RunWeak(), Step(FinalizeBatch(), Step(ReacquireWorld(depth), Step(LockTable(), (Step(RecheckBatch(), Step(RearmBatch(), Step(ClearLateWeak(), Step(ClearReferents(), End())))) if ((not (nonneg(weak) == nonneg(0))) or (not (nonneg(1) == nonneg(0)))) else Step(ClearLateWeak(), Step(ClearReferents(), End()))))))) if (nonneg(0) < nonneg(weak)) else Step(FinalizeBatch(), Step(ReacquireWorld(depth), Step(LockTable(), (Step(RecheckBatch(), Step(RearmBatch(), Step(ClearLateWeak(), Step(ClearReferents(), End())))) if ((not (nonneg(weak) == nonneg(0))) or (not (nonneg(1) == nonneg(0)))) else Step(ClearLateWeak(), Step(ClearReferents(), End()))))))))) if ((nonneg(0) < nonneg(weak)) or (not ((nonneg(1) if user else nonneg(0)) == nonneg(0)))) else (Step(RecheckBatch(), Step(RearmBatch(), Step(ClearLateWeak(), Step(ClearReferents(), End())))) if ((not (nonneg(weak) == nonneg(0))) or (not (nonneg(0) == nonneg(0)))) else Step(ClearLateWeak(), Step(ClearReferents(), End())))))))))
