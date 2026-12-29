"""Source-bound stable extension traversal handoff.
Concurrent scanning releases temporary ownership without consuming a slot.
The stopped turn retries the same identity and cursor; mark retains its gray
node. Only the stopped branch calls the extension visitor. The exact young
verdict still controls disposal. Mutator churn, aborts, opaque traversal
cost and rendezvous latency are separate parameters.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Data,Nat

class ScanResult(Data):
    pass

@dataclass(frozen=True)
class NeedStop(ScanResult):
    pass

@dataclass(frozen=True)
class Done(ScanResult):
    pass

def extension_scan(concurrent: Bool,live: Bool) -> ScanResult:
    return NeedStop() if concurrent and live else Done()

def next_index(index:Nat,result:ScanResult)->Nat:
    match result:
        case NeedStop():
            return index
        case Done():
            return index+1

def next_ordinal(ordinal:Nat,result:ScanResult)->Nat:
    match result:
        case NeedStop():
            return ordinal
        case Done():
            return 0

def gray_after(gray:Nat,result:ScanResult)->Nat:
    match result:
        case NeedStop():
            return gray
        case Done():
            return 0

def stable_requests(extensions:Nat,phases:Nat)->Nat:
    return extensions*phases
