"""Handle ownership from the possible in-flight starter to permanent closure."""
from __future__ import annotations

from pcc.proof.gc_worker_admission_source import (
    admitted, after_join, close_joined, later_starts, start_handles, started,
)
from pcc.proof.prelude import Cons, Eq, List, Nil, Refl
from pcc.proof.runtime import Bool, Nat, linear

def no_new_admission(shutdown: Bool, worker: Bool) -> Eq[
    admitted(False, shutdown, worker), False
]:
    return Refl()

def all_handles_consumed(old: Nat, pending_admission: Bool, success: Bool) -> Eq[
    close_joined(old, pending_admission, success), old + started(pending_admission, success)
]:
    match pending_admission:
        case True:
            match success:
                case True:
                    return Refl()
                case False:
                    return Refl()
        case False:
            return linear()

def no_reopen(handles: Nat, attempts: List[Bool]) -> Eq[
    later_starts(handles, attempts), handles
]:
    match attempts:
        case Nil():
            return Refl()
        case Cons(success, rest):
            return no_reopen(handles, rest)

def barred_after_inflight(old: Nat, pending: Bool, success: Bool, attempts: List[Bool]) -> Eq[
    later_starts(after_join(start_handles(old, pending, success)), attempts), 0
]:
    return no_reopen(0, attempts)


# The inherited wrapper is a process-local copy. The mutator fork caller is
# not the GC worker. Provided the new generation differs from the inherited
# handle generation, the child does not wait for the vanished OS thread.
from pcc.proof.gc_worker_admission_source import (
    DisposeCopy, Empty, F, PlatformJoin, fork_state, join_route,
)
from pcc.proof.prelude import And, Both

def fork_parent_child(handle: Nat, worker: Bool, gate: Bool) -> And[
    Eq[fork_state(handle, worker, gate, False), F(handle, worker, gate)],
    Eq[fork_state(handle, worker, gate, True), F(handle, False, False)],
]:
    return Both(Refl(), Refl())

def fork_handle_routes() -> And[
    Eq[join_route(1, True, False), PlatformJoin()],
    And[Eq[join_route(1, False, False), DisposeCopy()],
        Eq[join_route(0, False, False), Empty()]],
]:
    return Both(Refl(), Both(Refl(), Refl()))

def fork_child_cannot_reopen_after_join(attempts: List[Bool]) -> Eq[
    later_starts(after_join(1), attempts), 0
]:
    return no_reopen(0, attempts)


from pcc.proof.gc_worker_admission_source import (
    ExactOwner, Idle, StoppedAdvance, child_resume_route,
)

def fork_child_stops_to_resume(covered: Bool) -> Eq[
    child_resume_route(True, covered, False, False), StoppedAdvance()
]:
    return Refl()

def fork_child_idle(covered: Bool, collecting: Bool, materialized: Bool) -> Eq[
    child_resume_route(False, covered, collecting, materialized), Idle()
]:
    return Refl()

def fork_child_exact_exclusion(covered: Bool, materialized: Bool) -> Eq[
    child_resume_route(True, covered, True, materialized), ExactOwner()
]:
    return Refl()

def fork_child_materialized_exclusion(covered: Bool) -> Eq[
    child_resume_route(True, covered, False, True), ExactOwner()
]:
    return Refl()
