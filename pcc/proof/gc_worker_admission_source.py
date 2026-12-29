"""Completed lifecycle-lease transitions for the full collector.

The starter's outer positive-mode read is only a hint; the gate-held
admission rechecks it. A previously admitted starter can finish publication
after the permanent bar but before the bar owner acquires the gate.
The lease-protected join consumes that handle (even after early worker
exit). A new start under the barred gate cannot publish another one.
A successful thread join, valid platform gate exclusion, and the
single-survivor fork reset contract are premises of this projection.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Data, Nat
from pcc.proof.prelude import Cons, List, Nil
from dataclasses import dataclass

def admitted(positive: Bool, shutdown: Bool, worker: Bool) -> Bool:
    return positive and not shutdown and not worker

def started(admission: Bool, success: Bool) -> Nat:
    return 1 if admission and success else 0

def start_joined(old: Nat, admission: Bool) -> Nat:
    return old if admission else 0

def start_handles(old: Nat, admission: Bool, success: Bool) -> Nat:
    return started(admission, success) if admission else old

def close_joined(old: Nat, admission: Bool, success: Bool) -> Nat:
    return start_joined(old, admission) + start_handles(old, admission, success)

def after_join(handle: Nat) -> Nat:
    return 0

def later_starts(handles: Nat, attempts: List[Bool]) -> Nat:
    match attempts:
        case Nil():
            return handles
        case Cons(success, rest):
            return later_starts(start_handles(handles, admitted(False, False, False), success), rest)


# Only completed fork transitions: the parent and child memories are distinct.
# The child retains the inherited handle until an actual join-owner disposes
# it via the vanished-thread branch. This does not model reclaimed OS stack
# memory, raw unfinished starts, or all inherited heap roots.
class ForkState(Data):
    pass

@dataclass(frozen=True)
class F(ForkState):
    handle: Nat
    worker: Bool
    gate: Bool

def fork_state(handle: Nat, worker: Bool, gate: Bool, child: Bool) -> ForkState:
    return F(handle, False, False) if child else F(handle, worker, gate)

def vanished(same_generation: Bool, same_survivor: Bool) -> Bool:
    return not same_generation and not same_survivor

class JoinRoute(Data):
    pass

@dataclass(frozen=True)
class Empty(JoinRoute):
    pass

@dataclass(frozen=True)
class PlatformJoin(JoinRoute):
    pass

@dataclass(frozen=True)
class DisposeCopy(JoinRoute):
    pass

def join_route(handle: Nat, same_generation: Bool, same_survivor: Bool) -> JoinRoute:
    if handle == 0:
        return Empty()
    return DisposeCopy() if vanished(same_generation, same_survivor) else PlatformJoin()


# Projection of the ordinary inherited incremental step. Worker reset makes
# the pacing bypass impossible. An exact collection/materialized table still
# excludes progress; the child reset does not establish that those flags clear.
class ResumeRoute(Data):
    pass

@dataclass(frozen=True)
class Idle(ResumeRoute):
    pass

@dataclass(frozen=True)
class PacingSkip(ResumeRoute):
    pass

@dataclass(frozen=True)
class ExactOwner(ResumeRoute):
    pass

@dataclass(frozen=True)
class StoppedAdvance(ResumeRoute):
    pass

def resume_route(active: Bool, worker: Bool, covered: Bool,
                 collecting: Bool, materialized: Bool) -> ResumeRoute:
    if not active:
        return Idle()
    if worker and covered:
        return PacingSkip()
    if collecting or materialized:
        return ExactOwner()
    return StoppedAdvance()

def child_resume_route(active: Bool, covered: Bool, collecting: Bool,
                       materialized: Bool) -> ResumeRoute:
    return resume_route(active, False, covered, collecting, materialized)
