"""Exact GC0 collection interval accounting, excluding unlocked user windows.

A successful initial stop obtains one clock token after the second
ownership gate. In each first, late-finalizer, value-clear or managed-buffer handoff,
the preceding interval is recorded before relinquishing the world;
successful restoration replaces that token immediately after world
reacquisition, before table reacquisition. Each helper returns its
current token, including an early raw-clear exit. Each normal terminal
exit records the current interval once. The post-verdict private
release does not belong to this interval ledger.

The atomic public recorder increments count once per accepted sample,
adds the nonnegative duration (clamped to one for identical timestamps),
and updates max by CAS. Monotonic valid timestamps and a quiescent
telemetry snapshot are premises. The measured intervals begin *after*
successful stop and end *before* world release; rendezvous/release
latency is not measured here. An unlocked callback's elapsed time
is excluded. This is not a proof of a wall-clock pause-budget cap.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Data,Nat

class Windows(Data):
    pass

@dataclass(frozen=True)
class Last(Windows):
    stopped: Nat

@dataclass(frozen=True)
class Before(Windows):
    stopped: Nat
    gap: Nat
    rest: Windows

def measured(duration: Nat) -> Nat:
    return 1 if duration==0 else duration

def samples(w: Windows) -> list[Nat]:
    match w:
        case Last(stopped):
            return [measured(stopped)]
        case Before(stopped,_,rest):
            return [measured(stopped),*samples(rest)]

def stopped_sum(w: Windows) -> Nat:
    match w:
        case Last(stopped):
            return stopped
        case Before(stopped,_,rest):
            return stopped+stopped_sum(rest)

def gap_sum(w: Windows) -> Nat:
    match w:
        case Last(_):
            return 0
        case Before(_,gap,rest):
            return gap+gap_sum(rest)

def elapsed(w: Windows) -> Nat:
    match w:
        case Last(stopped):
            return stopped
        case Before(stopped,gap,rest):
            return stopped+gap+elapsed(rest)

def windows(w: Windows) -> Nat:
    match w:
        case Last(_):
            return 0
        case Before(_,_,rest):
            return 1+windows(rest)
