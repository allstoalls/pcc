"""Successful stopped-world late weak-clear target-store projection.

The stable late chain supplies each visited weakref and the actual candidate
predicate result (nonnull, untagged, collecting, matching indexed node owner,
weak-candidate bit). Each affirmative result clears only target @16.
The diagnostic hook, directory restore, raw allocation/hash operations and
window close are phase interfaces. Their memory frame and the chain's
identity/termination, live weakref cells and predicate correctness remain
explicit premises. This is not a proof of those opaque callees.
"""
from __future__ import annotations

from pcc.proof.memory import At, Cell, Link, Memory, Null, put
from pcc.proof.runtime import Bool, Fn, Nat

def clear_target(m: Memory, wr: Nat, hit: Bool) -> Memory:
    return put(m,At(wr,0),16,Link(Null())) if hit else m

def late_scan(m: Memory, rows: list[Nat], hit: Fn[Nat,Bool]) -> Memory:
    match rows:
        case []:
            return m
        case [wr,*rest]:
            return late_scan(clear_target(m,wr,hit(wr)),rest,hit)
