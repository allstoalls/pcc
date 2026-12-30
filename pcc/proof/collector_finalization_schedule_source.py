"""Actual collector schedule from hold through clear, generated from source.

The cut loops and helper functions are phase interfaces, not re-proved
callees. Their observed AST fingerprints:
_append_dropped_holds: 91c703b1839cd9f304f9b11d26f790493946442d74f15fb953be10e44dcd7671
_capture_callback_holds: 1a66d0f2ca6b9572816ddb83492647f05c69dbfc3d4df2bbd669008b30b15179
_maybe_finalize_unreachable: 29b7b1ae92437d9d4a42e7d2522b0ffaa7dd7b6fd84aba2c5f03c9dcde7bf6d8
_pending_finalizer_index: 3c81071f15f8e8afa41c6fd234b3247bc4f8b20d583ff33edae42a1daec84341
_prepare_memoryview_exports: f116dd482d380e82379f5f6e432ae74c72d3319719be10e6af6fe832d67e293e
_recheck_batch: 4e021fd845acea30a02caa8cf9d54a8ebda7f60b4417578f67f7cdd1855cc129
_revalidate_callback_holds: ef2072c8fc2b3421a1e999df54c4e4ee2418e1d92116fe51a82f28066ef7d948
_settle_late_finalizers: cdac96c5c9c1fd45c5670782e2461dc7e6a6834473570033c1484b079b37cd71
collect_clear: 8b2de925b3faf7bdb557259a66f87841eb9d06145a27117401fc9453425e2eec
collect_hold: a46ff95fd9c4369d8613f87d7e78eb5b746decaab7da4445fd8d5486785e8d41
collect_rearm: d4a876c8c7b21dab2e558e6fa02e60fdcd8a3496b2f99b551b8f684103001ce8
"""
from __future__ import annotations
from pcc.proof.collector_finalization_events import (
    Schedule, End, Step, HoldBatch, PendingAllocate, PendingNull, QueueWeak, CaptureHolds, ValidateHolds, UnlockTable,
    ReleaseWorld, RunWeak, FinalizeBatch, ReacquireWorld, LockTable, RecheckBatch,
    SettleLate, RearmBatch, PrepareMemoryviewExports, ClearLateWeak, ClearReferents,
)
from pcc.proof.runtime import Bool, Int, Nat, nonneg


def schedule(weak: Nat, user: Bool, depth: Int) -> Schedule:
    return Step(HoldBatch((nonneg(1) if user else nonneg(0))), Step(PendingAllocate(16), Step(PendingNull(0), Step(PendingNull(8), Step(QueueWeak(nonneg(weak)), (Step(CaptureHolds(), Step(UnlockTable(), Step(ReleaseWorld(depth), (Step(RunWeak(), Step(FinalizeBatch(), Step(ReacquireWorld(depth), Step(LockTable(), Step(ValidateHolds(), (Step(RecheckBatch(), Step(SettleLate(), Step(RearmBatch(), Step(PrepareMemoryviewExports(), Step(ClearLateWeak(), Step(ClearReferents(), End())))))) if ((not (nonneg(weak) == nonneg(0))) or (not (nonneg(1) == nonneg(0)))) else Step(PrepareMemoryviewExports(), Step(ClearLateWeak(), Step(ClearReferents(), End()))))))))) if (nonneg(0) < nonneg(weak)) else Step(FinalizeBatch(), Step(ReacquireWorld(depth), Step(LockTable(), Step(ValidateHolds(), (Step(RecheckBatch(), Step(SettleLate(), Step(RearmBatch(), Step(PrepareMemoryviewExports(), Step(ClearLateWeak(), Step(ClearReferents(), End())))))) if ((not (nonneg(weak) == nonneg(0))) or (not (nonneg(1) == nonneg(0)))) else Step(PrepareMemoryviewExports(), Step(ClearLateWeak(), Step(ClearReferents(), End())))))))))))) if ((nonneg(0) < nonneg(weak)) or (not ((nonneg(1) if user else nonneg(0)) == nonneg(0)))) else (Step(RecheckBatch(), Step(SettleLate(), Step(RearmBatch(), Step(PrepareMemoryviewExports(), Step(ClearLateWeak(), Step(ClearReferents(), End())))))) if ((not (nonneg(weak) == nonneg(0))) or (not (nonneg(0) == nonneg(0)))) else Step(PrepareMemoryviewExports(), Step(ClearLateWeak(), Step(ClearReferents(), End()))))))))))
