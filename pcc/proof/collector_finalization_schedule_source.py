"""Actual collector schedule from hold through clear, generated from source.

The cut loops and helper functions are phase interfaces, not re-proved
callees. Their observed AST fingerprints:
_append_dropped_holds: 0a5557aa340ac019b3a1d107299ab0a2c814959e0464296a0ebd41073d530585
_capture_callback_holds: a4835a2e3bf9f2e8d7c27fd0005379835fe960d1a09796d2f8e87899ba0372ee
_maybe_finalize_unreachable: ba575563acd486131170658d7f65579d97bf4190762124628eedb46c6a520b81
_pending_finalizer_index: 947276899ceee36d87236a25f4d94170a88566f5b55fe90423bf2e9fd160dae3
_prepare_memoryview_exports: d0d2ada8c9dbc8cbfa2ec9e03227a8722c7200943d1bd32819bbb1e333d2c153
_recheck_batch: a251f1284cb1f16ee6a25e7e4b48a48871c1a948137e4fae4eb472ea85012b49
_revalidate_callback_holds: 40a3339623dee6947efe14767441d20aa21d5dec2354390b9f4c05003dbfb43b
_settle_late_finalizers: 86c54f385b7e6894c96a48fe0489de22a8cad32ba6bc6e4c4c27a0a1aa6626b3
collect_clear: cf6d85d81e15d1ed50da1d7b09fe63b5bf609acafe02297873ae70a19a9fbf48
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
