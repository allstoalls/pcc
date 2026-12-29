"""Actual private release after completed verdict.

After _finish_subset removes the independently allocated subset record
array from its globals, collecting=0, dematerialize, and the collector
drops its own table/world levels. Detached node pointers are drained and
the raw array is freed. The independently allocated survivor array owns
one original RC hold per entry, including dropped identities; held bits
were cleared before release and it is not a published root-list object.
If there are survivors or deferred last-drop owners, every remaining borrowed table/world level is
released before decref, then precisely restored afterwards. The zero
case does not release caller levels. Private allocation disjointness and
the actual RC accounting throughout mutator steps are premises, not
consequences of syntax alone.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat, Bool
from pcc.proof.table_callback_handoff_source import (
    unlock_steps, lock_steps, world_release_steps, world_stop_steps,
)


def release_needed(survivors: Nat,drops: Nat) -> Bool:
    return survivors>0 or drops>0


def table_at_release(survivors: Nat,drops: Nat,depth: Nat) -> Nat:
    return unlock_steps(depth,depth) if release_needed(survivors,drops) else depth


def world_at_release(survivors: Nat,drops: Nat,depth: Nat) -> Nat:
    return world_release_steps(depth,depth) if release_needed(survivors,drops) else depth


def table_at_return(survivors: Nat,drops: Nat,depth: Nat) -> Nat:
    return lock_steps(depth,table_at_release(survivors,drops,depth)) if release_needed(survivors,drops) else depth


def world_at_return(survivors: Nat,drops: Nat,depth: Nat) -> Nat:
    return world_stop_steps(depth,world_at_release(survivors,drops,depth)) if release_needed(survivors,drops) else depth
