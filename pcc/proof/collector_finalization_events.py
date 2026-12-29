"""Ordered effects between the collector's held batch and its slot clear.

A macro event describes one actual source call (or the exact cut of one
previously translated loop). Its internal memory, locking, root and user-code
semantics are separate proof obligations. The entry assumes a stopped world,
locked collector table, selected batch, and a successful hold-loop call.
Sibling proofs describe how those loops operate on a valid memory view.

The table lock must have exactly one outstanding acquisition at entry:
UnlockTable is the actual release of table ownership, not merely decrementing
a recursive lock depth. Successful world release/reacquisition must actually
give/recover the mutator-exclusion view, with no competing collector using
this batch. In particular, the batch's held object/node identities, readable
node storage and exact counts/roots must remain valid through callbacks or
be correctly revalidated. The object RC hold alone does not lease node
storage against explicit C-extension untrack/retrack. CaptureHolds records
the acquired object identities before the unlock; ValidateHolds checks
the current node/owner/hold after reacquisition, leaving dropped identities
owned for release rather than following stale node storage. An external recursive
table owner, an overlapping collector and an invalidated held-node lease are
outside this model. The phase machine checks required ordering; it does
not prove platform mutator exclusion, locking, callback roots or callee effects.
"""
from __future__ import annotations

from dataclasses import dataclass
from pcc.proof.runtime import Bool, Data, Int, Nat, nonneg


class Event(Data):
    pass


@dataclass(frozen=True)
class HoldBatch(Event):
    pending: Int


@dataclass(frozen=True)
class PendingAllocate(Event):
    size: Nat


@dataclass(frozen=True)
class PendingNull(Event):
    offset: Nat


@dataclass(frozen=True)
class QueueWeak(Event):
    callbacks: Int


@dataclass(frozen=True)
class CaptureHolds(Event):
    pass


@dataclass(frozen=True)
class ValidateHolds(Event):
    pass


@dataclass(frozen=True)
class UnlockTable(Event):
    pass


@dataclass(frozen=True)
class ReleaseWorld(Event):
    depth: Int


@dataclass(frozen=True)
class RunWeak(Event):
    pass


@dataclass(frozen=True)
class FinalizeBatch(Event):
    pass


@dataclass(frozen=True)
class ReacquireWorld(Event):
    depth: Int


@dataclass(frozen=True)
class LockTable(Event):
    pass


@dataclass(frozen=True)
class RecheckBatch(Event):
    pass


@dataclass(frozen=True)
class SettleLate(Event):
    pass


@dataclass(frozen=True)
class RearmBatch(Event):
    pass


@dataclass(frozen=True)
class PrepareMemoryviewExports(Event):
    pass


@dataclass(frozen=True)
class ClearLateWeak(Event):
    pass


@dataclass(frozen=True)
class ClearReferents(Event):
    pass


class Schedule(Data):
    pass


@dataclass(frozen=True)
class End(Schedule):
    pass


@dataclass(frozen=True)
class Step(Schedule):
    event: Event
    rest: Schedule


# This validation machine models phase capabilities, not concrete lock
# implementation. The only states that permit user callbacks are Running
# and WeakDone, reached by UnlockTable then ReleaseWorld.
class Gate(Data):
    pass


@dataclass(frozen=True)
class Begin(Gate):
    pass


@dataclass(frozen=True)
class Held(Gate):
    pending: Int


@dataclass(frozen=True)
class Allocated(Gate):
    pending: Int


@dataclass(frozen=True)
class FirstNull(Gate):
    pending: Int


@dataclass(frozen=True)
class BothNull(Gate):
    pending: Int


@dataclass(frozen=True)
class Queued(Gate):
    pending: Int
    callbacks: Int


@dataclass(frozen=True)
class Captured(Gate):
    callbacks: Int


@dataclass(frozen=True)
class Unlocked(Gate):
    callbacks: Int


@dataclass(frozen=True)
class Running(Gate):
    depth: Int
    has_callbacks: Bool


@dataclass(frozen=True)
class WeakDone(Gate):
    depth: Int


@dataclass(frozen=True)
class Finalized(Gate):
    depth: Int


@dataclass(frozen=True)
class Restopped(Gate):
    pass


@dataclass(frozen=True)
class Relocked(Gate):
    pass


@dataclass(frozen=True)
class Validated(Gate):
    pass


@dataclass(frozen=True)
class Rechecked(Gate):
    pass


@dataclass(frozen=True)
class Settled(Gate):
    pass


@dataclass(frozen=True)
class Rearmed(Gate):
    pass


@dataclass(frozen=True)
class ResourcesPrepared(Gate):
    pass


@dataclass(frozen=True)
class LateCleared(Gate):
    pass


@dataclass(frozen=True)
class Finished(Gate):
    pass


@dataclass(frozen=True)
class Bad(Gate):
    pass


def advance(gate: Gate, event: Event) -> Gate:
    match gate, event:
        case (Begin(), HoldBatch(pending)):
            return Held(pending)
        case (Held(pending), PendingAllocate(16)):
            return Allocated(pending)
        case (Allocated(pending), PendingNull(0)):
            return FirstNull(pending)
        case (FirstNull(pending), PendingNull(8)):
            return BothNull(pending)
        case (BothNull(pending), QueueWeak(callbacks)):
            return Queued(pending, callbacks)
        case (Queued(pending, callbacks), CaptureHolds()):
            return Captured(callbacks) if nonneg(0) < callbacks or not (pending == nonneg(0)) else Bad()
        case (Captured(callbacks), UnlockTable()):
            return Unlocked(callbacks)
        case (Queued(pending, callbacks), PrepareMemoryviewExports()):
            # With no user code, the initial stopped-world verdict is still
            # the view used by the clear loop, subject to its own premises.
            return ResourcesPrepared() if callbacks == nonneg(0) and pending == nonneg(0) else Bad()
        case (Unlocked(callbacks), ReleaseWorld(depth)):
            return Running(depth, nonneg(0) < callbacks)
        case (Running(depth, True), RunWeak()):
            return WeakDone(depth)
        case (Running(depth, False), FinalizeBatch()):
            return Finalized(depth)
        case (WeakDone(depth), FinalizeBatch()):
            return Finalized(depth)
        case (Finalized(depth), ReacquireWorld(token)):
            return Restopped() if depth == token else Bad()
        case (Restopped(), LockTable()):
            return Relocked()
        case (Relocked(), ValidateHolds()):
            return Validated()
        case (Validated(), RecheckBatch()):
            return Rechecked()
        case (Rechecked(), SettleLate()):
            return Settled()
        case (Settled(), RearmBatch()):
            return Rearmed()
        case (Rearmed(), PrepareMemoryviewExports()):
            return ResourcesPrepared()
        case (ResourcesPrepared(), ClearLateWeak()):
            return LateCleared()
        case (LateCleared(), ClearReferents()):
            return Finished()
        case _:
            return Bad()


def accepted(schedule: Schedule, gate: Gate) -> Bool:
    match schedule:
        case End():
            match gate:
                case Finished():
                    return True
                case _:
                    return False
        case Step(event, rest):
            return accepted(rest, advance(gate, event))
