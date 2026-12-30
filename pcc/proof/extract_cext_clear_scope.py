"""Bind the exact scoped value-only C-extension clear callback transaction."""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
PINS={'freestanding_gc_cycle_collector.py': {'_collect': '8e804b69b2c7d7ee9c52a3138eb42d2fea6df9b16d591fc69f3f74cdf7634bf8',
                                           '_rearm_raw_weak_candidates': 'c536e2cdd95e6300fb61d9a0b7710e7322a7f2af4197d517f3fb12c4a5f1c21f',
                                           '_recheck_batch_mode': '2f81ae79655399d52c79fe5af9807166fcb27600495cad06edcf1abcdc2acddb',
                                           '_pending_finalizer_index': '3c81071f15f8e8afa41c6fd234b3247bc4f8b20d583ff33edae42a1daec84341',
                                           '_settle_value_only_clear': '277f448f9c22c9a936891ae7696a349c0075af234418aeaa6ea4c0b95c15da8e',
                                           '_capture_callback_holds': '1a66d0f2ca6b9572816ddb83492647f05c69dbfc3d4df2bbd669008b30b15179',
                                           '_revalidate_callback_holds': 'ef2072c8fc2b3421a1e999df54c4e4ee2418e1d92116fe51a82f28066ef7d948',
                                           '_recheck_batch': '4e021fd845acea30a02caa8cf9d54a8ebda7f60b4417578f67f7cdd1855cc129',
                                           '_append_dropped_holds': '91c703b1839cd9f304f9b11d26f790493946442d74f15fb953be10e44dcd7671',
                                           '_settle_late_finalizers': 'cdac96c5c9c1fd45c5670782e2461dc7e6a6834473570033c1484b079b37cd71'},
 'freestanding_gc_cycle_slots.py': {'pcc_gc_cycle_cext_edge_mode': 'dfc16e0c613f68afe3e71d4f73b699a2d733ca81b708b5d98ec8672546e27116',
                                       '_readonly_edges': '4d97ee1f155254c5d777b8d0beef60579386e8d8ca943c25f18ef85754f9cbfa',
                                       '_subtract_value': '5bba3b153ff33c4c97d212b05484824012980c659128184c2517bfda2d3c60b8',
                                       '_mark_value': 'b38dc85d29c40cdf3bece66362e2766d293e2b93015f571e0757bd8f93d19ec0',
                                       'pcc_gc_cycle_subtract_slot': '1932174b17e7ee1c169ff1c83bf8d09aadd14420d5f03bf8d01182fe6590b9bd',
                                       'pcc_gc_cycle_mark_slot': '77143f487bd11050f1f6b6e1ef380f0b17f4bec6fc55f99895644c4cf95b8fba'},
 'freestanding_gc_object_slots.py': {'pcc_gc_visit_object_readonly_edges': '4fa4f3e18dd245ddc4f240cbc9c7b783b8fd998503ca956b1cedcba3e9224616',
                                     'pcc_gc_visit_object_slots': '876dcf9671289a38d5cdc38468a68b570254e8e1115e01f4846008d0ff4d8af7'},
 'py_capi_object_runtime.py': {'pcc_capi_cext_clear_pending': 'b0f016b14e511b5bfa6c68bc0355e1e7daf017545fb06ce2afbdbd0fd9cd3846',
                               'pcc_capi_clear_cext_object': '57b0c87e00dd1edf0fc991992e2e91599ad7b99f6378fff5dbcc5c342d9c9e4b'},
 'py_weakref.py': {'_clear_gc0_late_targets': 'b86f7bbec1ad2dce91508e4a523adbc1e72f528ae1602e105c9a2bef472a50aa',
                    'py_weakref_clear_gc0_candidates_open': '7a43338d4aa5a7fb8b888657667c76f28a92a1951525e6e8701987beca57fc1a',
                    'py_weakref_clear_gc0_candidates': '9528e30a66799e3734005d90f8289349212e1b21d4b95f9f06b75ceca7f338d6'},
 'freestanding_gc_sweep_slots.py': {'pcc_gc_cycle_clear_slot': '236d6d7346065a18417de128a3b6c9ec7cfaafb8f83d5fd745d642c2369c8f81',
                                    'pcc_gc_cycle_direct_dispose_tag': '2954fc9e5b7c3a5f721d107177a8714acf0e69c66b8e3bc4752a278650c02898'}}

def translate(root=ROOT):
    root=Path(root)
    for file,hashes in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{name:("function",name) for name in hashes})
        for name,digest in hashes.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported extension clear scope: "+name)
    # Bind the phase sequence to the actual inner callback block, rather
    # than inferring writable ownership from an addressless report.
    collector=ast.parse((root/"freestanding_gc_cycle_collector.py").read_text())
    helper=function(collector,"_settle_value_only_clear")
    blocks=[n.body for n in ast.walk(helper) if isinstance(n,ast.If)
            and any(ast.unparse(x)=="pcc_capi_clear_cext_object(load_ptr(record, _CALLBACK_OBJECT))" for x in n.body)]
    wanted=[
        "record = ptr_add(records, i * _CALLBACK_RECORD_BYTES)",
        "if ptr_eq(obj, load_ptr(record, _CALLBACK_OBJECT)) == 0:\n    pcc_platform_abort()",
        "if _pending_finalizer_index(unreachable, count, 0) < count:\n    return collection_stw_start",
        "_rearm_raw_weak_candidates(unreachable, count)",
        "py_weakref_clear_gc0_candidates_open()",
        "_close_deferred_drops(deferred_drops)",
        "table_depth: i64 = pcc_gc_default_table_release_held()",
        "pcc_gc_record_collection_stw_pause(collection_stw_start, pcc_platform_monotonic_us())",
        "depth: i64 = pcc_thread_world_release_held()",
        "pcc_capi_clear_cext_object(load_ptr(record, _CALLBACK_OBJECT))",
        "pcc_thread_world_reacquire_held(depth)",
        "collection_stw_start = pcc_platform_monotonic_us()",
        "pcc_gc_default_table_reacquire_held(table_depth)",
        "_open_deferred_drops(deferred_drops)",
        "_revalidate_callback_holds(records, unreachable, count)",
        "_recheck_batch_mode(unreachable, count, 1)",
    ]
    if len(blocks)!=1 or [ast.unparse(x) for x in blocks[0]]!=wanted:
        raise ValueError("unsupported extension clear scope: phase order")
    return '''"""Raw-value extension clear, late weakref ordering and final opaque-edge fallback.

The initial read-only value traversal is not the disposal verdict. It
admits weakrefs and finalizers using the existing counted-hold queue
and early weak/finalizer ordering. If user code ran first, the held
identities are revalidated and value-mode recheck and bounded late
finalizers restore the current graph, with value mode off before every
user callback. For each eligible raw callback, the current batch pending
finalizer scan must be empty, the current dead identities are rearmed,
and their actual late weak targets silently cleared without closing the
late window. New refs registered during arbitrary user code enter that
window; a later recheck and the final weak close handle them. The callback
is invoked using the current held identity after all depth releases.
Then leases and timing token are restored, identities revalidated,
and value graph recomputed before another attempt. A pending finalizer
after an earlier clear halts further value-only clearing; the final
slot-only recheck and ordinary late finalizer settlement remain.
Unresolved addressless edges retain their targets.

This model requires valid synchronous complete/unique counted reports,
actual held identity, existing graph, weak directory and world/table
contracts. It does not prove arbitrary extension code or incremental
concurrent value traversal and is not full GC qualification.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Data,Nat

class Candidate(Data):
    pass

@dataclass(frozen=True)
class C(Candidate):
    safe_batch: Bool
    current_identity: Bool
    held: Bool
    positive: Bool
    reachable: Bool
    has_clear: Bool
    value_only: Bool

def may_clear(c: Candidate) -> Bool:
    return (c.safe_batch and c.current_identity and c.held and c.positive
            and not c.reachable and c.has_clear and c.value_only)

def after_recheck(c: Candidate,current_identity: Bool,reachable: Bool,safe: Bool) -> Candidate:
    return C(safe,current_identity,c.held,c.positive,reachable,c.has_clear,c.value_only)

def initial_value_used(seen: Bool) -> Bool:
    return seen

def raw_window_may_run(seen: Bool,prior_user_window: Bool,refreshed: Bool) -> Bool:
    return seen and (not prior_user_window or refreshed)

def dispatched(c: Candidate,fresh: Bool,late_cleared: Bool,unlocked: Bool) -> Bool:
    return may_clear(c) and fresh and late_cleared and unlocked

def weak_candidate(current: Bool,reachable: Bool) -> Bool:
    return current and not reachable

def late_target_after(target: Nat,current: Bool,reachable: Bool) -> Nat:
    return 0 if weak_candidate(current,reachable) else target

def after_open_clear(window: Bool) -> Bool:
    return window

class Phase(Data):
    pass

@dataclass(frozen=True)
class Fresh(Phase):
    pass

@dataclass(frozen=True)
class PendingFree(Phase):
    pass

@dataclass(frozen=True)
class Rearmed(Phase):
    pass

@dataclass(frozen=True)
class LatePrepared(Phase):
    pass

@dataclass(frozen=True)
class Outside(Phase):
    pass

@dataclass(frozen=True)
class Called(Phase):
    pass

@dataclass(frozen=True)
class Restored(Phase):
    pass

@dataclass(frozen=True)
class Validated(Phase):
    pass

@dataclass(frozen=True)
class Bad(Phase):
    pass

def advance_raw(phase: Phase,event: Nat) -> Phase:
    match phase,event:
        case Fresh(),0:
            return PendingFree()
        case PendingFree(),1:
            return Rearmed()
        case Rearmed(),2:
            return LatePrepared()
        case LatePrepared(),3:
            return Outside()
        case Outside(),4:
            return Called()
        case Called(),5:
            return Restored()
        case Restored(),6:
            return Validated()
        case Validated(),7:
            return Fresh()
        case _:
            return Bad()

def source_raw_events() -> list[Nat]:
    # Pending guard, rearm, silent late clear, all-depth release,
    # actual tp_clear, all-depth restore, identity revalidation, value recheck.
    return [0,1,2,3,4,5,6,7]

def run_raw(phase: Phase,events: list[Nat]) -> Phase:
    match events:
        case []:
            return phase
        case [event,*rest]:
            return run_raw(advance_raw(phase,event),rest)
'''

if __name__=="__main__":
    sys.stdout.write(translate())
