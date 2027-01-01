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
    'freestanding_gc_cycle_incremental.py': {
        '_find': '809ec3b4c9966e956bdfc5537a57fb80c70090811567df1ee2f291facf6f0153',
        '_hold': '8b10767435d65b07d06988209fd92af542a7edb7d5162e1fa55f86b27809df8f',
        '_release': 'c3f577513dc14e7decc6ff96ab4739ea857361c513d763b4c80def1968e6fa75',
        '_add': '63072bb08c4a50e7e7746654c09d0bb4f022446e5dd7a5f7f1cbb932b8ebb764',
        '_build': '0c9247cbf1e2fd34a55528b36342f81f109d8c24d72b700acb5d946939219d3d',
        '_scan': 'f38e0d9422473dab7977aadec49e255e2a1537d730cb70501d1e26386b9393a4',
        '_scan_requires_stop': '4b99c3e4babbfe38f610d5f75577a08a3135be13de1a934384092938dba5857c',
        '_subtract_value': 'b69491b12869a2e168e96afdb047dbef5e240346038500a3db3c82ba269dd157',
        '_group_value': 'f5d3e0c098f6202ea3602b26c8fcbb656e3910bcea7d0d022c1877f62fe2dfee',
        '_subtract_slot': '5d9e158f28e679247e3aea8f412d6b38dbd7c17ec361b3c5e7135eb356b3ca0c',
        '_reach': '835561af9f23522db0b7f4a2731ce96d8d9f58947e7b323b66ce28fe138b7146',
        '_mark_child': '027e4da862c00f9ffbd154accccd120bfcff3fff025835ca9d9f42ddc5cca28f',
        '_rooted': 'e0f600e9e00db2480e05da0bb940401f6bd5182447857a95d6551f56aabdfb5f',
        '_mark': '0a1320775daf947ccfcea37f1b3f0edc64414f18c5f7b59e584ea82a1caf35a5',
        '_group_start': '18a3feb0cf27d09657b128fa8cd2009b161d7bb700a23bafe0df41f688d1441c',
        '_group_slot': '855ae6b5cc43f154208c369cb84fbcf8814dfaf401dd1afb9e16a5227e1c398f',
        '_group': 'bb81ec4335dca018509b886c92cf3cb6442ea6cba46c550590b79eba0373dce4',
        '_sweep': 'b593a74b6698fb9793888d509e52fbc24851dbcfd8c0065c3ce9cebef705f1b2',
        '_pack': 'cecca18cba37001314c86ff9c4854ba27302eee4a4f00c01620751abf66090b6',
        'pcc_gc_cycle_full_abort': 'ba929f2c0e1bc6640549bb6bc6d7e1a86f85eb8588b0f89a070d389eed046ec1',
        '_start': '5d4709590cba679718aa7fec667a3d084596e08e6c23bdd1f33ccd3410b69e1f',
        '_concurrent_batch': 'b36a7193dcc00302fd72851956bc310fe27e586a5c3ab25dbebdc29b522795d2',
        '_stop': 'c4f79411f619abf9a4bb981ec7948c9d967d1faa238df7de3a764ced104cb991',
    },
    'freestanding_gc_index_table.py': {
        'py_gc_index_find': '02c248be01546acc1fa7237f22d2dbcab80231f48274518aeebcd402dd535b4d',
        'py_gc_index_insert': '9f0893ca20b991ef48c67317222d895ec30a528e6433e6b24b0ff405361db865',
        'py_gc_index_remove': 'c1b99affe8e286b8f03c42daf73a5c29f397bbe1d34599d0b86a529d4f936d91',
    },
    'freestanding_gc_tracking.py': {
        '_flag_only_tracking': '6d108f801532840bc793c9228aee02b185e4496a45741795c386cfaa71c1bad5',
        'py_gc_track': 'b1910cf03239fef210f28dafa25e00e7f394cb6e7a748d41aabdc596253ad159',
        'py_gc_untrack': '7760cdb822d89c92ad1073737410585cfaf172cf43974e522f4b3f185e580fae',
        'pcc_gc_tracked_materialize': 'e9db69dc2f7e353e3b450f52dd4f9d9401e1b0755d28ae4e88c5d95b37813d64',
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
    inc=trees["freestanding_gc_cycle_incremental.py"]
    for node in ast.walk(inc):
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in {
            "load_ptr","store_ptr","load_i64","store_i64","load_i32","store_i32",
        } and len(node.args)>1 and isinstance(node.args[1],ast.Name) and node.args[1].id in {"_NODE_OBJECT","_NODE_BITS"}:
            raise ValueError("non-atomic full-view word")
    for file,names in {
        "freestanding_gc_cycle_incremental.py":("atomic_load_i64","atomic_store_i64","atomic_load_i32","atomic_store_i32"),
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
