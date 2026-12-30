"""Actual finalizer resettlement: bounded retries, then stopped retention.

The pending predicate projects the current validated row: a live node,
unmarked and with a pending finalizer: a class's, a suspended generator's,
an open file's or a C extension's.
The scanner tests successive row indices, stopping on the first such row,
or returns count. The first retry scan starts at zero. At most count
retries are admitted, incrementing attempts once each. In each retry
the chosen owned record (one record, not its borrowed node) supplies the
object; scope is closed, all depth tokens released, user dispatch runs,
tokens restored, scope reopened, every hold revalidated and batch reachability
recomputed. The next scan starts at zero on the new verdict.

If a retry cannot finish (including a concurrent change to the class),
the stopped fallback visits pending rows in increasing order: mark its
whole graph and fail-stop if the selected row did not become marked; the
next search starts at index+1. Marking is monotone and valid graph
reachability is the existing mark proof premise; no mutator can change
pending predicates while stopped. Equivalence to one forward scan follows
from the first-match/skipped-prefix theorems. The finite retry counter
bounds windows, not arbitrary user callback wall time.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Fn, Nat


def search(p: Fn[Nat,Bool],start: Nat,left: Nat) -> Nat:
    match left:
        case 0:
            return start
        case _:
            return start if p(start) else search(p,start+1,left-1)


def retry_allowed(index: Nat,count: Nat,attempts: Nat) -> Bool:
    return index < count and attempts < count


def retry_count(index: Nat,count: Nat,attempts: Nat) -> Nat:
    return attempts+1 if retry_allowed(index,count,attempts) else attempts


def fallback_next(index: Nat) -> Nat:
    return index+1


def retain_scan(p: Fn[Nat,Bool],mark: Fn[Fn[Nat,Bool],Nat,Nat,Bool],
        start: Nat,left: Nat) -> Fn[Nat,Bool]:
    match left:
        case 0:
            return p
        case _:
            return retain_scan(mark(p)(start) if p(start) else p,mark,start+1,left-1)
