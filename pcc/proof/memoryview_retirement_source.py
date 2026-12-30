"""Stopped resource preparation before any candidate owner slots clear.
Source-bound local projection: each selected live view names a stable base;
its actual storage receives exactly one decrement if it is a bytearray or
a bytearray subclass. Both graph identity and base count are unchanged by
preparation. The final slot clear debits the base according to its verdict;
the deallocator sees NULL and performs no second export decrement.
Externally held C exports retain their view and its graph at initial
admission. The authenticated internal buffer edges are handled separately
by internal_buffer_lease. The final preparation still conservatively retains
any remaining active exports. Array compaction precedes callback holds.
Exact export census, graph verdict, no callback during preparation, and
unique selected identities are premises. Opaque C exporter ownership is
not closed by this projection.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat

def base_after_prepare(base:Nat)->Nat:
    return base

def export_after_prepare(exports:Nat,storage:Bool)->Nat:
    return exports-1 if storage and exports>0 else exports

def base_after_clear(base:Nat)->Nat:
    return 0

def dealloc_after_clear(exports:Nat)->Nat:
    return exports

def retire(views:Nat,remaining:Nat)->Nat:
    match views,remaining:
        case 0,_:
            return remaining
        case _,0:
            return 0
        case _,_:
            return retire(views-1,remaining-1)

def next_kept(kept:Nat,marked:Bool)->Nat:
    return kept if marked else kept+1

# Physical prefix writer appends exactly once for each unmarked node,
# with stable input identity and stable mark bits.
from pcc.proof.lists import append, kept
from pcc.proof.runtime import Fn

def compact_append(prefix:list[Nat],node:Nat,keep:Fn[Nat,Bool])->list[Nat]:
    return append(prefix,kept([node],keep))

# Live is the start word's non-null test. Only the original is borrowed;
# the base is sampled after revalidation at commit. The graph lease admits
# the record and increments exports before unlocking. Release checks count
# under the same lease and closes admission before unlocking. C returns
# debit an existing count and cannot reopen admission.
def lease_count(live:Bool,exports:Nat)->Nat:
    return exports+1 if live else exports

def release_live(live:Bool,exports:Nat)->Bool:
    return live and exports>0

def release_wins(live:Bool,exports:Nat)->Bool:
    return live and exports==0

def return_count(exports:Nat)->Nat:
    return exports-1 if exports>0 else 0
