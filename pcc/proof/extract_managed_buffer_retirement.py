"""Bind the private buffer owner and resource-cut ordering to the current source.

The one counted returned owner moves from the managed object's field to
its intact record. The record is not an ordinary pointer slot. The phase
projection describes the successful, still-selected resource branch; failure
marks the resource graph rather than clearing it. Complete graph reachability,
a valid batch hold, and the C buffer contract are premises, not supplied by
the resource arithmetic.
"""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT = Path(extract.RUNTIME)
PINS = {'py_capi_buffer_runtime.py': {'_managed_buffer': 'e87e655659e1212e91303d20c441f6738cab76f7f956c5982e7915533e10d46d',
                               'pcc_capi_managed_buffer_take': '1e3c295ddef1f625803c9af535a9843209c405ad320ec299b550c27645797240',
                               'pcc_capi_managed_buffer_drop_record': '8061a2c339a2645f110c68da5c512feec1e2d23a45a9c26880c7b052263d874b',
                               'py_dealloc_managed_buffer': 'c3958f8f80f35d7d7edb9908202d1f1f38d15d9f65851f85a9fa545fa031ae71',
                               'pcc_capi_managed_buffer_exporter': '77d40ea0a9c7cbed180c0da1128e0b17a722d8f7a7a360d36946faef68a06d17',
                               '_adopt_internal_view_lease': '7ed371220bd91f54e9f45e365f8ed929556103ca6045ef4f55b47cff181c3eee',
                               'pcc_capi_exporter_view': 'a5383570b5e78d368a3763b07bfbc550b79bbf70adc5188e230799cc01ad8a92', '_view_of_record': 'e337772426b277e1a8167e5b9c5d3b90fe9a5376bad0c565ae4427bb3e6ce39f',
                               '_memoryview_owned_buffer': 'a4314b0be8b1120eb68636caa1986cc8bc386b10d460805fa6a150d051df3361',
                               '_refresh_record': 'bda978639e107ebde676682103663f90fdc7a0d8e6fe6df7a145e11476946cad',
                               'pcc_PyMemoryView_GET_BASE': '4668e9c82223d0ab28da1d9970fc944cdf150a4e630304707901e3c774bc0c37'},
 'py_capi_misc_runtime.py': {'PyBuffer_Release': 'b82ff7852a35740630902d57197e41f1672fb9b71795aef9165ba4fd76ac3713'},
 'py_memoryview_runtime.py': {'_new': 'b847e3a9d062e891806e65cf099a644d44d4c5d13b22a525eb7a6fd82e46bbd8',
                              '_publish': '590fcdffa9fc32bd11e36b98671cd42d9ad5305789aa380105221e4975caaefa',
                              '_clone': '886e76dc4a03fffa142775c1877eec981a3d09498e8bfbb50d117ece9781c3ac',
                              'py_memoryview_release': 'b8635c4b76affbda250c35deb03f29be08f955dacbddb7ffb0a3b7ec88050b35',
                              'py_dealloc_memoryview': '8f51225ef646f23191d750f9b93586445a09d412ed27367872dd1f2f61976c62',
                              'py_memoryview_exporter': '97fe642cfaddd3966c4574b49ce1fa08f5a89d030a93517c4d7a4cb8a01bc831'},
 'freestanding_gc_object_slots.py': {'_visit_fixed_owner_slots': 'a4fc3a1ef514ec9e58cb46ed49ea9342a1f164b70e73fd23737a6859e50d2dee',
                                     'pcc_gc_visit_object_slots_slice': 'deafba0b66a9e880bb11c7b09f512830d5de8f1bee6f3d5479736b7b0fb221b5'},
 'freestanding_gc_cycle_collector.py': {'_collect': '8e804b69b2c7d7ee9c52a3138eb42d2fea6df9b16d591fc69f3f74cdf7634bf8',
                                        '_pending_managed_buffer': 'f71113d44e292c9fc4ea0f59fe3761bc31c8c1991682fdd8b3fd7006511c6c90',
                                        '_managed_buffer_views_admitted': 'cb0380e09eee95a942a1cfebbe18bbc273470664cf0d42b98eb00a6e46cf3ad2',
                                        '_close_managed_buffer_views': 'b573428580602cb8c8be48a593bf6cac6bf91b16e7a0c9159ba1caf55144a8f2',
                                        '_settle_managed_buffers': '3bf6fda83f997393ac64c65b27df62923626e794a32b23c4cd5aba62017c3f26',
                                        '_retain_external_buffer_views': '072d600a9ba13d0c964f7356e621f91b5576ff67a46d05c2c17be461e2e152ea',
                               '_retain_exported_views': '71bff8a99358d80904d19d60a61acbbe6b86ae77fa6b7b0b9268e11bf138ee3a',
                                        '_dealloc_unreachable': 'adb5e3d3f5667665ddb8b179f6dc981978d7cb6a0f38ddf648721132ca40d92c',
                                        '_revalidate_callback_holds': 'ef2072c8fc2b3421a1e999df54c4e4ee2418e1d92116fe51a82f28066ef7d948',
                                        '_settle_late_finalizers': 'cdac96c5c9c1fd45c5670782e2461dc7e6a6834473570033c1484b079b37cd71'},
 'freestanding_gc_cycle_incremental.py': {'_hold': '8b10767435d65b07d06988209fd92af542a7edb7d5162e1fa55f86b27809df8f',
                                          '_scan': '5cb39f74410fa69270a055aa8611f26d710dcbb0c930318dc62ae3851ac4fcc9'},
 'freestanding_gc_tracking.py': {'py_gc_track': 'b1910cf03239fef210f28dafa25e00e7f394cb6e7a748d41aabdc596253ad159'},
 'py_obj_dealloc.py': {'_dealloc_dispatch': '544894b196367202f0e72a52eee6038ffd2698209c0ac7c6dc3a7e30d4fd1867'},
 'py_obj.py': {'pcc_gc_alloc': 'a8672d602bdee45b85f5506d9c82f6db95cdce69480b06a5bafa23abd231eb82',
               '_finish_dead': '431832593f86da81d0681b3a0f29a50b8e941c91d50067662e24845cd7cf7624',
               '_py_decref_prepare': 'f0459709428cbd9969cfbcbdb2b0dcccda310b39c8262aa359542233756cbc69'}}

def translate(root=ROOT):
    trees={}
    for file,pins in PINS.items():
        tree=trees[file]=ast.parse((Path(root)/file).read_text())
        validate_bindings(tree,{name:("function",name) for name in pins})
        for name,wanted in pins.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
                raise ValueError("unsupported managed buffer source: "+name)
    abi=ast.parse((Path(root)/"py_abi_constants.py").read_text())
    for name,value in {"PY_TYPE_MANAGED_BUFFER":36, "PYMEMORYVIEWOBJECT_BASE_OFFSET":16,
                       "PYMEMORYVIEWOBJECT_START_OFFSET":32, "PYMEMORYVIEWOBJECT_EXPORTS_OFFSET":72}.items():
        expected=normalized(ast.parse(f"{name} = {value}").body[0])
        if sum(normalized(stmt)==expected for stmt in abi.body)!=1:
            raise ValueError("unsupported managed-buffer ABI: "+name)
    for file,bindings in {
        "py_capi_buffer_runtime.py": {
            "pcc_gc_alloc": "(c_int64, c_int32, c_int32), c_ptr",
            "py_gc_track": "(c_ptr,), c_void",
            "PyBuffer_Release": "(c_ptr,), c_void",
            "PyMem_Free": "(c_ptr,), c_void",
        },
        "freestanding_gc_cycle_collector.py": {
            "pcc_capi_managed_buffer_take": "(c_ptr,), c_ptr",
            "pcc_capi_managed_buffer_drop_record": "(c_ptr,), c_void",
            "pcc_py_gc_minor_graph_lock_depth": "(), c_int64",
        },
    }.items():
        tree=trees[file]
        validate_bindings(tree,{name:("other",name) for name in bindings})
        for name,sig in bindings.items():
            expected=normalized(ast.parse(f'{name} = extern("{name}", {sig})').body[0])
            if sum(normalized(stmt)==expected for stmt in tree.body)!=1:
                raise ValueError("unsupported resource ABI: "+name)
    helper=function(trees["freestanding_gc_cycle_collector.py"],"_settle_managed_buffers")
    branch=[n for n in ast.walk(helper) if isinstance(n,ast.If)
            and ast.unparse(n.test)=="_managed_buffer_views_admitted(unreachable, count, base) != 0"]
    if len(branch)!=1:
        raise ValueError("missing managed resource admission")
    expected=[
        "_rearm_raw_weak_candidates(unreachable, count)",
        "py_weakref_clear_gc0_candidates_open()",
        "_close_managed_buffer_views(unreachable, count, base)",
        "buffer = pcc_capi_managed_buffer_take(base)",
        "if ptr_is_null(buffer) != 0:\n    pcc_platform_abort()",
        "_close_deferred_drops(deferred_drops)",
        "table_depth: i64 = pcc_gc_default_table_release_held()",
        "pcc_gc_record_collection_stw_pause(collection_stw_start, pcc_platform_monotonic_us())",
        "depth: i64 = pcc_thread_world_release_held()",
        "pcc_capi_managed_buffer_drop_record(buffer)",
        "pcc_thread_world_reacquire_held(depth)",
        "collection_stw_start = pcc_platform_monotonic_us()",
        "pcc_gc_default_table_reacquire_held(table_depth)",
        "_open_deferred_drops(deferred_drops)",
        "_revalidate_callback_holds(records, unreachable, count)",
        "_recheck_batch_mode(unreachable, count, 0)",
        "collection_stw_start = _settle_late_finalizers(records, unreachable, count, deferred_drops, collection_stw_start, 0)",
        "_retain_external_buffer_views()",
        "attempts = attempts + 1",
        "index = _pending_managed_buffer(unreachable, count, 0)",
        "continue",
    ]
    if [ast.unparse(n) for n in branch[0].body]!=expected:
        raise ValueError("unsupported resource handoff sequence")
    return '''"""One-owner transfer and ordered resource clear, source-bound."""
from __future__ import annotations
from pcc.proof.runtime import Nat, Bool
from pcc.proof.prelude import List, Cons, Nil

# Stage ordinals: held, weak cut, closed views, detached record,
# deferred scope closed, table released, world released, record released,
# world restored, table restored, deferred scope restored,
# identities revalidated, verdict rechecked, late finalizers settled,
# exported views retained again. Other orderings reject.
def source_steps() -> List[Nat]:
    return Cons(0,Cons(1,Cons(2,Cons(3,Cons(4,Cons(5,Cons(6,Cons(7,Cons(8,Cons(9,Cons(10,Cons(11,Cons(12,Cons(13,Nil()))))))))))))))

def eligible(selected:Bool, external:Nat, leases:Nat, graph:Nat)->Bool:
    return selected and external==0 and leases==0 and graph==0

def closed_count(views:Nat, remaining:Nat)->Nat:
    match views,remaining:
        case 0,_:
            return remaining
        case _,0:
            return 0
        case _,_:
            return closed_count(views-1,remaining-1)

def slot_owner(active:Bool)->Nat:
    return 1 if active else 0

def detached_owner(active:Bool, detached:Bool)->Nat:
    return 1 if active and detached else 0

def resource_release(detached:Nat)->Nat:
    return detached-1 if detached>0 else 0
'''

if __name__=="__main__":
    sys.stdout.write(translate())
