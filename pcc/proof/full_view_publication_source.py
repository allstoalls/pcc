"""Actual atomic full-view side-word and object lease protocol.

A resolved exact cell side word is writer-serialized by the address shard.
The incremental build initializes its block-owned node, then release-publishes
the pointer through py_gc_index_insert. Lock-free _find acquires the side
word. It may see a node that has just been untracked; the block remains
allocated while this graph view is in use. Noncell index lookup is under
the shard. No node identity/phase-bit access in the full-view owner is a
plain load/store. The collector is the only writer of phase bits.

Untrack under the same shard release-clears the side word and, for full
view nodes, the original node's object word. It never recycles that block
node. A scan may have read the old address and then encounters retirement:
_hold takes the shard, rechecks the object's identity, reads a positive
count and CAS-increments it before releasing the shard. Thus retirement
first refuses the hold; hold first supplies a real counted owner until
_release (or its checked mutator queue). Object memory, not merely the
node, is protected by that owner. Immortality is the other hold result.

The full build reads a cell only after the exact live acquire test, then
acquires header flags and counts. A new tracking event publishes TRACKED
and the young bit together; old tracked objects untrack under this shard
while full_view_active is published. Cells are stable mapped spans,
whereas the large index is enumerated only while stopped. Source
phase contracts: flag-only mode and active full view; the concurrent
batch holds the graph/no-park lease and cannot overlap a materialized
collector. Other threads may track new young objects without publishing
a side node in that branch.

The proof cut requires valid exact allocator side-word resolution, stable
object-slab mapping, shard serialization and platform acquire/release
semantics. The full-cycle block lifetime contract is separate from the
object's counted owner. No arbitrary C extension code or allocator cache
implementation is proved by this projection.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool,Data,Nat
from dataclasses import dataclass


class Publication(Data):
    pass


@dataclass(frozen=True)
class Slot(Publication):
    initialized: Bool
    published: Bool
    names_object: Bool
    block_alive: Bool


def private_node() -> Publication:
    return Slot(True,False,True,True)


def release_publish(state: Publication) -> Publication:
    return Slot(state.initialized,state.initialized,state.names_object,state.block_alive)


def release_remove_index(state: Publication) -> Publication:
    return Slot(state.initialized,False,state.names_object,state.block_alive)


def release_clear_identity(state: Publication) -> Publication:
    return Slot(state.initialized,state.published,False,state.block_alive)


def acquires_index(state: Publication) -> Bool:
    return state.published


def hold_result(matches: Bool,immortal: Bool,count: Nat) -> Nat:
    return (2 if immortal else (0 if count==0 else 1)) if matches else 0


def held_count(count: Nat,result: Nat) -> Nat:
    return count+1 if result==1 else count


class PhaseBits(Data):
    pass


@dataclass(frozen=True)
class Bits(PhaseBits):
    view: Bool
    reached: Bool
    grouped: Bool
    packed: Bool


def mark_reached(bits: PhaseBits) -> PhaseBits:
    return Bits(bits.view,True,bits.grouped,bits.packed)


def mark_grouped(bits: PhaseBits) -> PhaseBits:
    return Bits(bits.view,bits.reached,True,bits.packed)


def mark_packed(bits: PhaseBits) -> PhaseBits:
    return Bits(bits.view,bits.reached,bits.grouped,True)


def eligible(live: Bool,tracked: Bool,young: Bool) -> Bool:
    # The LIVE test precedes and gates the header flag checks.
    return live and tracked and not young
