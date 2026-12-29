"""Bind the exact scoped value-only C-extension clear callback transaction."""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
PINS={'freestanding_gc_backend0_collector.py': {'_collect': '6bd99244e4bbbe4090f58fd312cecb1dc3368f45d44fcbde23ea56acd4cb3f64',
                                           '_rearm_raw_weak_candidates': 'a7974ac606b0ecfdf8cc9e9fcae4a6f514a1be74613532e3a03f35ac63bc0874',
                                           '_recheck_batch_mode': '14155a130eae1b1236f45aa3dcca1f02b483d7cc720e62469f5aea0fe5fcd1a4',
                                           '_pending_finalizer_index': '947276899ceee36d87236a25f4d94170a88566f5b55fe90423bf2e9fd160dae3',
                                           '_settle_value_only_clear': 'd462b5219ab869996fa7b7a766d6a11fabf3811bfd38815f0603c0bc7e95f641',
                                           '_capture_callback_holds': 'a4835a2e3bf9f2e8d7c27fd0005379835fe960d1a09796d2f8e87899ba0372ee',
                                           '_revalidate_callback_holds': '40a3339623dee6947efe14767441d20aa21d5dec2354390b9f4c05003dbfb43b',
                                           '_recheck_batch': 'a251f1284cb1f16ee6a25e7e4b48a48871c1a948137e4fae4eb472ea85012b49',
                                           '_append_dropped_holds': '0a5557aa340ac019b3a1d107299ab0a2c814959e0464296a0ebd41073d530585',
                                           '_settle_late_finalizers': '86c54f385b7e6894c96a48fe0489de22a8cad32ba6bc6e4c4c27a0a1aa6626b3'},
 'freestanding_gc_backend0_slots.py': {'pcc_gc_backend0_cext_edge_mode': '7e9697f196ca34c852c03a1d8b09607cf80895df5cd60682df32808131b873f7',
                                       '_readonly_edges': '27ce3499b3260b803de4fce2cfe210cf6bd0ed338545600b7f374a84a814c2d7',
                                       '_subtract_value': '695ed90dc08f1d54cd6b577f26e0a6fb2e179c4972f9e819ac9f992658d9ae70',
                                       '_mark_value': '981cbd8e8f51caf0dc5fbdfd7d9dfb7527276b7afc1c1a9a337d3b63436842b5',
                                       'pcc_gc_backend0_subtract_slot': '4056b102444e9e417f8377dc6c9fe32559318aa15b9e72bd7dc7476a2dde61c0',
                                       'pcc_gc_backend0_mark_slot': 'ff5bbbb1958e2d0edf7d0bd2a02cce8b12d4c38f38b3221ece0541711dbbac83'},
 'freestanding_gc_object_slots.py': {'pcc_gc_visit_object_readonly_edges': '4fa4f3e18dd245ddc4f240cbc9c7b783b8fd998503ca956b1cedcba3e9224616',
                                     'pcc_gc_visit_object_slots': '876dcf9671289a38d5cdc38468a68b570254e8e1115e01f4846008d0ff4d8af7'},
 'py_capi_object_runtime.py': {'pcc_capi_cext_clear_pending': 'b0f016b14e511b5bfa6c68bc0355e1e7daf017545fb06ce2afbdbd0fd9cd3846',
                               'pcc_capi_clear_cext_object': '57b0c87e00dd1edf0fc991992e2e91599ad7b99f6378fff5dbcc5c342d9c9e4b'},
 'py_weakref.py': {'_clear_gc0_late_targets': '6686ec10f78145075376d4a287b180effa5b9bfa56db9ca064e47e4fcf1447bb',
                    'py_weakref_clear_gc0_candidates_open': '7a43338d4aa5a7fb8b888657667c76f28a92a1951525e6e8701987beca57fc1a',
                    'py_weakref_clear_gc0_candidates': '9528e30a66799e3734005d90f8289349212e1b21d4b95f9f06b75ceca7f338d6'},
 'freestanding_gc_sweep_slots.py': {'pcc_gc_backend0_clear_slot': '9530080943640aead7be7f1ab1d5e372fa9bd17294c509d441c1e9abebbe73bf',
                                    'pcc_gc_backend0_direct_dispose_tag': '6a1143d37482ccdf593008e5b625c725b373a9af1e2f7d6e5139e994e0fbb015'}}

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
    collector=ast.parse((root/"freestanding_gc_backend0_collector.py").read_text())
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
