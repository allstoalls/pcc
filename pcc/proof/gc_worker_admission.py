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
