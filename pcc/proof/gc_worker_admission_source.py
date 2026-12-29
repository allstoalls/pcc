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
from pcc.proof.runtime import Bool, Nat
from pcc.proof.prelude import Cons, List, Nil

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
