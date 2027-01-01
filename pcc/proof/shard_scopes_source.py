"""Source shard scopes, true=acquire and false=release.

The actual key stays the same during each local acquisition/release.
Loops re-enter with the original local depth, and repeated immutable
merged/concurrent conditions are split consistently.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Nat

# freestanding_gc_cycle_incremental.py:_build
# freestanding_gc_cycle_incremental.py:_find
# freestanding_gc_cycle_incremental.py:_hold
# freestanding_gc_cycle_incremental.py:_rooted
# freestanding_gc_cycle_incremental.py:_sweep
# freestanding_gc_tracking.py:_track_shared
# freestanding_gc_tracking.py:_untrack_shared

def shard_paths() -> list[tuple[list[Bool],Nat]]:
    return [
        ([], 0),
        ([True], 1),
        ([True, False], 0)
    ]
