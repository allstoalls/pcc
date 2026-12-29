"""Raw-value extension clear, late weakref ordering and final opaque-edge fallback.

The initial read-only value traversal is not the disposal verdict. It
admits weakrefs and finalizers using the existing counted-hold queue
and early weak/finalizer ordering. If user code ran first, the held
identities are revalidated and value-mode recheck and bounded late
finalizers restore the current graph, with value mode off before every
user callback. For each eligible raw callback, the current batch pending
finalizer scan must be empty, the current dead identities are rearmed,
and their actual late weak targets silently cleared without closing the
late window. New refs registered during arbitrary user code enter that
window; a later recheck and the final weak close handle them. The callback
is invoked using the current held identity after all depth releases.
Then leases and timing token are restored, identities revalidated,
and value graph recomputed before another attempt. A pending finalizer
after an earlier clear halts further value-only clearing; the final
slot-only recheck and ordinary late finalizer settlement remain.
Unresolved addressless edges retain their targets.

This model requires valid synchronous complete/unique counted reports,
actual held identity, existing graph, weak directory and world/table
contracts. It does not prove arbitrary extension code or incremental
concurrent value traversal and is not full GC qualification.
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

def initial_value_used(seen: Bool) -> Bool:
    return seen

def raw_window_may_run(seen: Bool,prior_user_window: Bool,refreshed: Bool) -> Bool:
    return seen and (not prior_user_window or refreshed)

def dispatched(c: Candidate,fresh: Bool,late_cleared: Bool,unlocked: Bool) -> Bool:
    return may_clear(c) and fresh and late_cleared and unlocked

def weak_candidate(current: Bool,reachable: Bool) -> Bool:
    return current and not reachable

def late_target_after(target: Nat,current: Bool,reachable: Bool) -> Nat:
    return 0 if weak_candidate(current,reachable) else target

def after_open_clear(window: Bool) -> Bool:
    return window

class Phase(Data):
    pass

@dataclass(frozen=True)
class Fresh(Phase):
    pass

@dataclass(frozen=True)
class PendingFree(Phase):
    pass

@dataclass(frozen=True)
class Rearmed(Phase):
    pass

@dataclass(frozen=True)
class LatePrepared(Phase):
    pass

@dataclass(frozen=True)
class Outside(Phase):
    pass

@dataclass(frozen=True)
class Called(Phase):
    pass

@dataclass(frozen=True)
class Restored(Phase):
    pass

@dataclass(frozen=True)
class Validated(Phase):
    pass

@dataclass(frozen=True)
class Bad(Phase):
    pass

def advance_raw(phase: Phase,event: Nat) -> Phase:
    match phase,event:
        case Fresh(),0:
            return PendingFree()
        case PendingFree(),1:
            return Rearmed()
        case Rearmed(),2:
            return LatePrepared()
        case LatePrepared(),3:
            return Outside()
        case Outside(),4:
            return Called()
        case Called(),5:
            return Restored()
        case Restored(),6:
            return Validated()
        case Validated(),7:
            return Fresh()
        case _:
            return Bad()

def source_raw_events() -> list[Nat]:
    # Pending guard, rearm, silent late clear, all-depth release,
    # actual tp_clear, all-depth restore, identity revalidation, value recheck.
    return [0,1,2,3,4,5,6,7]

def run_raw(phase: Phase,events: list[Nat]) -> Phase:
    match events:
        case []:
            return phase
        case [event,*rest]:
            return run_raw(advance_raw(phase,event),rest)
