"""Source-bound publication/invalidation ledger of a concurrent full-view node."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
FILES={
    'freestanding_gc_backend0_incremental.py': {
        '_find': 'a36772691f03b72fbc190edcd677077589afb7c2cee53dee99ba7ae75717562b',
        '_hold': 'f017e092436cc69c2d2e64e9f9f7d428017d5be05ca4970cafd63f3f4826636e',
        '_release': 'ca93639bde3490faf84901e68b7c360fa0634a33696338b1ebefa11c8467a095',
        '_add': '708bdc653e958286e7cb280fd6e00999c8e28e3bab13524cf618bc6f6dae7932',
        '_build': 'bc84ec8c208f7746446ba50932a852e5f57a83815242b93bbbd6a7b03d7acd6b',
        '_scan': 'f5f735deea9d5e2865ee6142fa4b92c2f13a194db12a3c8bc966c67347ab401a',
        '_scan_requires_stop': '6c2d8982e313da34ea4bdfe3cc73271c625520dd12c6b2e1de1f7efb41740162',
        '_subtract_value': 'f8d5ad2eb13b7dd85d92b7d7540fa18a9ec696959e39867a549e68d3ecc8fdcb',
        '_group_value': '907d7edef9906bbbc0f3efaecb32285a8ac76305df0cef1c2898e5930b050285',
        '_subtract_slot': '152aa45b9460f0771e3573085e49a186386525066a8713618303837149afba63',
        '_reach': '0e68d1c79ad1f250e63c666ece2a5b5b37b13ed60b0bd1cf049032444838bb69',
        '_mark_child': 'd2e3a563a53a7dca4e54a7c3839e855d50020bccb0401a542d22b648b07d137d',
        '_rooted': 'fb653c220395191c2689449cc998ade317498b01354c54fb82a629ab2ed4ef71',
        '_mark': '8b31707228289f2064a05731df15b6ec1b5de3f081efed8c5149a3fea00fd026',
        '_group_start': '8655424c40cf76b26ae2e0695199b3bfa2fcb7bdfbbd5cc1b140ae9d6432c2ff',
        '_group_slot': '54a34cad62d9fe4002c2b8d94810f996c3301d52f1953241b09795e12578500e',
        '_group': '365410e2c7d3db7af9ad831e2ce55e8c916b41568cf4752b42c3f0f5fc1c9e1c',
        '_sweep': '237072d110d6bc366b9d1f96be6e7230db5dc10c776a9184ce8cd4336a6d5dae',
        '_pack': 'd530203d1c01d701fb7d9a9924b9620cbe37fa5ab442b816850f7fc0f1b948f1',
        'pcc_gc_backend0_full_abort': 'f6fafbf1e294b6e70e73c4e25be10c5f312552198e75157e95d6be2fe5132145',
        '_start': '45acf604fbfd85ea9ffab45b613fd761911c1030b19dd03e5f069eb7c7ec7af6',
        '_concurrent_batch': '977104aa55c4fd4a51cd7d471a40cdcb68b3db9e79b05dd6a1bf008545c6563b',
        '_stop': '8706f888b12ab68399054a32c662f3c5238760cd5f6c704b356f24f7ed4b720a',
    },
    'freestanding_gc_index_table.py': {
        'py_gc_index_find': '02c248be01546acc1fa7237f22d2dbcab80231f48274518aeebcd402dd535b4d',
        'py_gc_index_insert': '9f0893ca20b991ef48c67317222d895ec30a528e6433e6b24b0ff405361db865',
        'py_gc_index_remove': 'c1b99affe8e286b8f03c42daf73a5c29f397bbe1d34599d0b86a529d4f936d91',
    },
    'freestanding_gc_tracking.py': {
        '_flag_only_tracking': '6d108f801532840bc793c9228aee02b185e4496a45741795c386cfaa71c1bad5',
        'py_gc_track': 'af0b383ab220d734447e6593eb4cb8a38476ccd2ebcfb32299c755ea0a9f42a5',
        'py_gc_untrack': '7760cdb822d89c92ad1073737410585cfaf172cf43974e522f4b3f185e580fae',
        'pcc_gc_tracked_materialize': 'ed1d38626c0ddccacf224ad4917405fe9466d7faa6986767beb689ad2d1a49b6',
    },
    'freestanding_allocator.py': {
        'pcc_allocator_object_cells_enumerate_slice': 'e817bf94b6567457551fb9827dd2e71eb2f58fd5bd015431d616e4a1b918d037',
        'pcc_gc_granule_is_object_start': '46e46dfb9939f634b43700fc4aa81ff7011985efef88d66c474258358a4fee50',
        'pcc_allocator_trim_objects': '6f49a50df1092140cd43f9a139b7cb0dbafbde1aa45f00094d5d2a0fdc5eebe7',
        '_recarve_object_slab_locked': '70fb01856e7db37bec5586fdf12ec4dd06fd0e52d091ab64d6e4ba5c5f29e61b',
        'pcc_allocator_object_side_slot': '34e8f8ff8bf3dad3dc2a1b68e118ea85d8a2a1711adcd15845a3d7dc94b28627',
        '_object_side_slot_general': '4bb3dc9d80d056b8334dd40c6984364608133149e01a67f7b31a2f6310cc9f08',
    },
}


def translate(root=ROOT):
    root=Path(root)
    trees={}
    for file,hashes in FILES.items():
        t=trees[file]=ast.parse((root/file).read_text())
        validate_bindings(t,{name:("function",name) for name in hashes})
        for name,wanted in hashes.items():
            if hashlib.sha256(normalized(function(t,name)).encode()).hexdigest()!=wanted:
                raise ValueError("unsupported full-view publication source: "+name)
    # No ordinary read/write of the concurrently accessed identity or phase
    # word in the full-view owner, including readers not listed above.
    inc=trees["freestanding_gc_backend0_incremental.py"]
    for node in ast.walk(inc):
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in {
            "load_ptr","store_ptr","load_i64","store_i64","load_i32","store_i32",
        } and len(node.args)>1 and isinstance(node.args[1],ast.Name) and node.args[1].id in {"_NODE_OBJECT","_NODE_BITS"}:
            raise ValueError("non-atomic full-view word")
    for file,names in {
        "freestanding_gc_backend0_incremental.py":("atomic_load_i64","atomic_store_i64","atomic_load_i32","atomic_store_i32"),
        "freestanding_gc_index_table.py":("atomic_load_i64","atomic_store_i64","int_to_ptr","ptr_diff"),
        "freestanding_gc_tracking.py":("atomic_load_i32","atomic_store_i64"),
        "freestanding_allocator.py":("atomic_load_i32",),
    }.items():
        validate_bindings(trees[file],{n:("pcc.unsafe",n) for n in names})
    return '''"""Actual atomic full-view side-word and object lease protocol.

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
'''


if __name__=="__main__":
    sys.stdout.write(translate())
