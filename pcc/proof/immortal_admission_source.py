"""Actual conditional TRACKED publication and the immortalization cut.

The two header bits are projected exactly; other_equal represents equality
of the remaining header bits at the strong CAS. A failed attempt does not
write or own a count delta. The node path serializes table publication and
removal by the same shard. The setting of IMMORTAL and completed untrack
occur before no-park exit, so an exact stopped view cannot observe the
intermediate state. Existing concurrent view identity checks and a valid
live caller owner are premises; this is not an entire object-graph proof.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool, Data, Nat

class Flags(Data):
    pass

@dataclass(frozen=True)
class F(Flags):
    immortal: Bool
    tracked: Bool

class Attempt(Data):
    pass

@dataclass(frozen=True)
class A(Attempt):
    flags: Flags
    credit: Bool
    retry: Bool

# The previous word of the successful CAS says whether this caller owns
# the tracked-count increment. An already immortal observation writes none.
def compare_track(seen: Flags, current: Flags, other_equal: Bool) -> Attempt:
    match seen:
        case F(i,t):
            match current:
                case F(j,u):
                    if i:
                        return A(current,False,False)
                    if j or (t and not u) or (u and not t) or not other_equal:
                        return A(current,False,True)
                    return A(F(False,True),not t,False)

# The node-mode guard under the shard lock rejects existing membership or
# immortality; an overlapping publication before the flag is set is removed
# by the later untrack under that same shard.
def node_track(current: Flags) -> Attempt:
    match current:
        case F(i,t):
            return A(current,False,False) if i or t else A(F(False,True),True,False)

def immortal(current: Flags) -> Flags:
    match current:
        case F(i,t):
            return F(True,t)

def untrack(current: Flags) -> Flags:
    match current:
        case F(i,t):
            return F(i,False)

def tracked_debit(current: Flags) -> Bool:
    match current:
        case F(i,t):
            return t

def complete_immortal(current: Flags) -> Flags:
    return untrack(immortal(current))

# This is the first test in pcc_thread_safepoint, on the no-park depth.
# The registered running mutator does not report itself parked here.
def poll_suppressed(depth: Nat) -> Bool:
    return 0 < depth
