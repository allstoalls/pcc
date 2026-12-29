"""Source-bound GC0 hold/callback/finalize/recheck/clear orchestration.

Entry/exit phase facts are conditional on raw_seen = 0 (the slot-only path).
The value-only clear path has a distinct scope proof in cext_clear_scope. The selected batch, exclusive
collector ownership, actual successful hold and platform lock/world calls,
accurate pending/weak counts, correct callback/predicate/disposal
implementations and rechecked memory are premises, not conclusions.
The UnlockTable transition is now an all-depth release, not a recursive
decrement. Its actual depth token and restoration are proved separately in
table_callback_handoff. Nested table and world-stop depths are allowed only
when actual release removes every level and restoration uses the exact tokens.
The held-batch node storage and identities are stable across callbacks,
or separately correctly revalidated; an object RC hold alone is not a
node lease when a C-extension callback explicitly untracks/retracks.
The existing loop/mark proofs are separate.

Unlike the previous prose-only leftover of the loop extractor, this theorem
checks the order of every projected source event in the actual inter-phase
segment. No program callback can be represented as a permitted transition
before unlock and world release; if the world ran, reacquire the very same
depth token, lock, recheck, rearm, clear late weak references, and only then
enter the already separately translated referent-clear loop.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collector_finalization_events import (
    Schedule, Step, End, HoldBatch, PendingAllocate, PendingNull, QueueWeak,
    CaptureHolds, ValidateHolds, UnlockTable, ReleaseWorld, RunWeak, FinalizeBatch, ReacquireWorld, LockTable,
    RecheckBatch, SettleLate, RearmBatch, PrepareMemoryviewExports, ClearLateWeak, ClearReferents, Begin, Held, Queued,
    Unlocked, Running, Finalized, Restopped, Relocked, Rechecked, Rearmed, LateCleared,
    Bad, advance, accepted,
)
from pcc.proof.collector_finalization_schedule_source import schedule
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Int, Nat, nonneg, negsuc, suc, rewrite


def prefix(pending: Int, callbacks: Int, rest: Schedule) -> Schedule:
    return Step(HoldBatch(pending), Step(PendingAllocate(16), Step(PendingNull(0),
        Step(PendingNull(8), Step(QueueWeak(callbacks), rest)))))


def clear_tail() -> Schedule:
    return Step(PrepareMemoryviewExports(), Step(ClearLateWeak(), Step(ClearReferents(), End())))


def after_finalization(depth: Int) -> Schedule:
    return Step(ReacquireWorld(depth), Step(LockTable(), Step(ValidateHolds(), Step(RecheckBatch(),
        Step(SettleLate(), Step(RearmBatch(), clear_tail()))))))


def resumed_user(depth: Int) -> Schedule:
    return Step(CaptureHolds(), Step(UnlockTable(), Step(ReleaseWorld(depth),
        Step(FinalizeBatch(), after_finalization(depth)))))


def resumed_weak(depth: Int) -> Schedule:
    return Step(CaptureHolds(), Step(UnlockTable(), Step(ReleaseWorld(depth),
        Step(RunWeak(), Step(FinalizeBatch(), after_finalization(depth))))))


def source_quiet(depth: Int) -> Eq[
    schedule(0, False, depth),
    prefix(nonneg(0), nonneg(0), clear_tail())]:
    return Refl()


def source_user(depth: Int) -> Eq[
    schedule(0, True, depth),
    prefix(nonneg(1), nonneg(0), resumed_user(depth))]:
    return Refl()


def source_weak(n: Nat, user: Bool, depth: Int) -> Eq[
    schedule(suc(n), user, depth),
    prefix(nonneg(1) if user else nonneg(0), nonneg(suc(n)), resumed_weak(depth))]:
    return Refl()


def same_depth(depth: Int) -> Eq[depth == depth, True]:
    match depth:
        case nonneg(n):
            return nat_eq_refl(n)
        case negsuc(_):
            return nat_eq_refl(~depth)


def quiet_is_safe(depth: Int) -> Eq[accepted(schedule(0, False, depth), Begin()), True]:
    return Refl()


def user_is_safe(depth: Int) -> Eq[accepted(schedule(0, True, depth), Begin()), True]:
    return rewrite(same_depth(depth), Refl())


def weak_is_safe(n: Nat, user: Bool, depth: Int) -> Eq[accepted(schedule(suc(n), user, depth), Begin()), True]:
    return rewrite(same_depth(depth), Refl())


def every_source_schedule(weak: Nat, user: Bool, depth: Int) -> Eq[accepted(schedule(weak, user, depth), Begin()), True]:
    """A nonnegative weak count and accurate held-loop bit cover all slot-only paths."""
    match weak:
        case 0:
            match user:
                case False:
                    return quiet_is_safe(depth)
                case True:
                    return user_is_safe(depth)
        case _:
            return weak_is_safe(weak - 1, user, depth)


# Independent, explicit negative properties of the validation machine.
# These illustrate why the actual branch-word equalities matter: merely
# reaching a final function is not a safe schedule.
def no_weak_while_stopped(p: Int, w: Int) -> Eq[advance(Queued(p, w), RunWeak()), Bad()]:
    return Refl()


def no_finalize_while_table_unlocked_but_world_stopped(w: Int) -> Eq[advance(Unlocked(w), FinalizeBatch()), Bad()]:
    return Refl()


def no_finalize_before_pending_weak(depth: Int) -> Eq[advance(Running(depth, True), FinalizeBatch()), Bad()]:
    return Refl()


def wrong_world_depth_is_rejected(depth: Int, token: Int, unequal: Eq[depth == token, False]) -> Eq[
    advance(Finalized(depth), ReacquireWorld(token)), Bad()]:
    return rewrite(unequal, Refl())


def no_recheck_while_world_running(d: Int) -> Eq[advance(Finalized(d), RecheckBatch()), Bad()]:
    return Refl()


def no_recheck_before_table_locked() -> Eq[advance(Restopped(), RecheckBatch()), Bad()]:
    return Refl()


def no_late_clear_before_recheck() -> Eq[advance(Relocked(), ClearLateWeak()), Bad()]:
    return Refl()


def no_late_clear_before_rearm() -> Eq[advance(Rechecked(), ClearLateWeak()), Bad()]:
    return Refl()


def no_referent_clear_before_late_weak_clear() -> Eq[advance(Rearmed(), ClearReferents()), Bad()]:
    return Refl()


def quiet_world_must_not_skip_late_weak_clear() -> Eq[advance(Queued(nonneg(0), nonneg(0)), ClearReferents()), Bad()]:
    return Refl()


def no_release_without_capture(pending: Int, callbacks: Int) -> Eq[
    advance(Queued(pending, callbacks), UnlockTable()), Bad()]:
    return Refl()


def no_recheck_without_identity_validation() -> Eq[advance(Relocked(), RecheckBatch()), Bad()]:
    return Refl()


def no_rearm_without_late_finalizer_settlement() -> Eq[advance(Rechecked(), RearmBatch()), Bad()]:
    return Refl()


def no_prepare_while_running(depth:Int)->Eq[advance(Running(depth,False),PrepareMemoryviewExports()),Bad()]:
    return Refl()


def no_weak_clear_before_resource_prepare()->Eq[advance(Rearmed(),ClearLateWeak()),Bad()]:
    return Refl()
