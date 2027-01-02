"""Source binding for memoryview publication, its resource cut, and scan lease."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT=Path(extract.RUNTIME)
PINS = {'py_memoryview_runtime.py': {'_export_storage': '7940d62289a45152b03dff98b0802c7e8a6bd0e4a0f280560531aaf587c347d3',
                              '_count_export': 'aa4d8392f8b010e11a1e551526d09b0bb9b415ade23800844e67cba2f67b3c79',
                              '_new': 'b847e3a9d062e891806e65cf099a644d44d4c5d13b22a525eb7a6fd82e46bbd8',
                              '_publish': '590fcdffa9fc32bd11e36b98671cd42d9ad5305789aa380105221e4975caaefa',
                              '_clone': '886e76dc4a03fffa142775c1877eec981a3d09498e8bfbb50d117ece9781c3ac',
                              '_storage_view': '1cf2cc9c441bb3eac480fa39ed70835dd6180affae73747e64ab476c457ffc68',
                              '_over_items': 'c87e59b80cce943d0134ef4bb64f8a609a3a6fc002f3fbfa951bfbd0366f0d63',
                              'py_memoryview_over_items': '0c6577185f4c1c7a3f1a782a4dbc821776c650fecc67753b29716a2735e547b0',
                              'pcc_memoryview_over_strided_items': '2acb856bdb349f20f31a0a48601dd905ac102e9a1d24b7ad48e8eeb424480eed',
                              'py_memoryview_new': 'a07bfc451b843cde6cdcea63ee062f141cbf7975ccfd5b6800e2bc9a159a37e3',
                              'py_memoryview_slice': '14c07adf170ff3b8542ea51cef86362d31ad82605e5d6e92984ba5dfb1ae3a4e',
                              '_cast_member': '320862fea2540f506a2871ffc3baaa42b0d8ffa552289c808c50cbe86ba42c81',
                              '_toreadonly_member': '48f8b4b9a5ffb62b7eac5850753055b242483f4c1c70360278330c2fa2b60afb',
                              '_buffer_member': '7295ecd6af5109f5326f96973070c6f71113ab0b7091206df0674ce2f2eec3cb',
                              'py_memoryview_release': 'b8635c4b76affbda250c35deb03f29be08f955dacbddb7ffb0a3b7ec88050b35',
                              'pcc_memoryview_gc_has_exports': 'e852ac18ee58f978a0b1f41ba6e1cf4d83048d8d9e99675b8b5ba33e69cf2a86',
                              'pcc_memoryview_gc_prepare_clear': 'abe1639d5cf83b0fd87baf407d0521b38895d3fe1efa0e75acf72a4bcdf71d7c',
                              'py_dealloc_memoryview': '8f51225ef646f23191d750f9b93586445a09d412ed27367872dd1f2f61976c62',
                              'py_memoryview_over_memory': '21a7ad1c8e68bb3296c44e7b52f5f94125bfe44de49b81785a0bf961219fe1a2'},
 'py_capi_buffer_runtime.py': {'_view_of_buffer': '7e978790bce0ac6e844c4397d3ebd63a1ffae7dc4806b58a0e946905efbfe4bf',
                               '_view_describe': 'f8457546a8c9a009ddb85d99462cf01677603e20ac8135c93f67ed7e5af10d87',
                               'PyObject_GetBuffer': 'e1ebc5359ee97fe97e02030da4b85e75d6b3a0a48eb9e028b65ded0a9804cad1'},
 'py_capi_misc_runtime.py': {'PyBuffer_Release': 'b82ff7852a35740630902d57197e41f1672fb9b71795aef9165ba4fd76ac3713'},
 'py_class.py': {'py_bytearray_payload': '2939816246d334cfb4bd268b998a8e27163e55bab0cecf6283129c212ccbb672',
                 '_instance_builtin_payload_slot': '23f75f0d399c037b9c580803c113445170b30c9f1317142d559508d55be84599'},
 'py_obj_stubs.py': {'py_bytearray_view_export': '4adb581786fe444d0fbd639922e291b561d51e4c0c13bc0d1ece720da213d8a6'},
 'py_obj.py': {'pcc_gc_store_ptr': '6acb125c44804a62ed807fc328596e7ed6545c92c005d666433e7db02fd5bb7b',
               'pcc_gc_store_field_ptr': '96dffc62aca59ec8499f702be81c03898055aeff2d1a675e3ecda70468046978',
               'pcc_gc_alloc': '18570384dfcca6009e96de458570868056767005e32edb255e7a752d2db707e2'},
 'freestanding_gc_cycle_collector.py': {'_collect': '8e804b69b2c7d7ee9c52a3138eb42d2fea6df9b16d591fc69f3f74cdf7634bf8',
                                           '_retain_external_buffer_views': '072d600a9ba13d0c964f7356e621f91b5576ff67a46d05c2c17be461e2e152ea',
                               '_retain_exported_views': '71bff8a99358d80904d19d60a61acbbe6b86ae77fa6b7b0b9268e11bf138ee3a',
                                           '_filter_exported_views': '09af69bfe8cc962fb33e22d255d4df67fe2c64fb44d62e1d4f988554b25d50eb',
                                           '_prepare_memoryview_exports': 'f116dd482d380e82379f5f6e432ae74c72d3319719be10e6af6fe832d67e293e',
                                           '_rearm_raw_weak_candidates': 'c536e2cdd95e6300fb61d9a0b7710e7322a7f2af4197d517f3fb12c4a5f1c21f',
                                           '_dealloc_unreachable': 'adb5e3d3f5667665ddb8b179f6dc981978d7cb6a0f38ddf648721132ca40d92c'},
 'freestanding_gc_cycle_incremental.py': {'_scan': 'f38e0d9422473dab7977aadec49e255e2a1537d730cb70501d1e26386b9393a4',
                                             '_concurrent_batch': 'b36a7193dcc00302fd72851956bc310fe27e586a5c3ab25dbebdc29b522795d2'},
 'freestanding_gc_object_slots.py': {'_visit_fixed_owner_slots': 'a4fc3a1ef514ec9e58cb46ed49ea9342a1f164b70e73fd23737a6859e50d2dee',
                                     'pcc_gc_visit_object_slots_slice': 'deafba0b66a9e880bb11c7b09f512830d5de8f1bee6f3d5479736b7b0fb221b5'},
 'freestanding_gc_sweep_slots.py': {'pcc_gc_cycle_clear_slot': '236d6d7346065a18417de128a3b6c9ec7cfaafb8f83d5fd745d642c2369c8f81',
                                    'pcc_gc_cycle_clear_referents': 'cc6a9859e67b681b2e48769ea56736f0896439a96435943304e7c373808c386e'},
 'freestanding_thread_kernel_pthread.py': {'pcc_thread_world_stop_epoch_held': '7be25b6d79285f382894a71a49df5a6789351dde016265ef63fa4e6d653505f0',
                                           'pcc_container_lock': 'fe1228c968f9aafb734b925dae150af92561be81b263f97e71b7037f2e7d80f3',
                                           'pcc_container_unlock': 'f8409ebb2cd0445c3da1689544d9716a4b7681e780a6afcfc09aeeabb3e92c86'},
 'freestanding_gc_tracking.py': {'py_gc_track': 'b1910cf03239fef210f28dafa25e00e7f394cb6e7a748d41aabdc596253ad159'},
 'freestanding_gc_cycle_slots.py': {'pcc_gc_cycle_mark_reachable': '7cbd12df386ed8a00b42d18b63aa68eba9c6c5b5817c8520a43d0d7e96e587af'}}
for file, pins in {'py_memoryview_runtime.py': {'_start': '7755c26b72e926f169ef03927db5d91d176bf29dfe1cae0f85e6637ed418984c'},
 'py_capi_buffer_runtime.py': {'_is_view': '7b08816fe283b8e09b9bd694aa6a8e0ec98862cb117aa47fca8e5aeb90fcd6cc',
                               '_buffer_leaf': '872b5bd6cd0f1582aff16506b6a9b8a3fd90b9dc6419e4a2b615636b9ba1fae3',
                               '_buffer_get_open_roots': 'cc4567bf5ff50c69ff8d7c9e196c46330b28518680287a434f8b1a95a7596f35',
                               '_buffer_get_close_roots': 'cbe08128bc2a83234fdb8a3fe1b1a763d122eec069b9c52c14cef65f6cfa57bc'},
 'freestanding_runtime_high_substrate.py': {'pcc_py_gc_minor_graph_lock': 'e9ad513627885e7b5f052cf08e4fb24c3c264d3b5281f4d7ae196175dec00fc8',
                                            'pcc_py_gc_minor_graph_unlock': '7982b49cd6b55ca67fe077ab5613f84103673fc73dc798a7f68ae028c5035f16'},
 'freestanding_thread_kernel_pthread.py': {'pcc_thread_graph_lock_acquire_for': '7f4d005e07ed0bd2fea18ed243c91f1be9fc39090dcf58ef94ff4ed84838b302',
                                           'pcc_thread_graph_lock_release': '955efcba42291f1c6c53c9bde2f66cfb597638829d1ce96975a61670f3c01bbf',
                                           '_graph_wait_acquire': '55f81a5ca5691a290a86d3d8018b84cafa876c8a73b5f6844cd75286090401ed',
                                           '_graph_wait_release': '820742df868d88edba78f9d3d0d80fce13851c981c35c7af1bd897c4b7e0da67'},
 'freestanding_gc_frame_registry.py': {'pcc_gc_note_frame_enter_local_checked': 'cd5c6f432d4a5790cecb9ce69d7b6ee7aefac1c31008acc03e4f4edb5cfeefd6'},
 'freestanding_gc_root_operations.py': {'pcc_gc_resolve_borrowed_root_slot_unlocked': '07e7cf65f75131181a7831bacc2ea52de32d15c569f97b6c638062c7a5bd7661'}}.items():
    PINS.setdefault(file, {}).update(pins)


def translate(root=ROOT):
    for file,pins in PINS.items():
        tree=ast.parse((Path(root)/file).read_text())
        validate_bindings(tree,{name:("function",name) for name in pins})
        for name,want in pins.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=want:
                raise ValueError("unsupported memoryview retirement: "+name)
    abi=ast.parse((Path(root)/"py_abi_constants.py").read_text())
    for name,value in {"PY_TYPE_MEMORYVIEW":19,"PY_TYPE_BYTEARRAY":18,
                       "PYMEMORYVIEWOBJECT_BASE_OFFSET":16,"PYMEMORYVIEWOBJECT_START_OFFSET":32,
                       "PYMEMORYVIEWOBJECT_EXPORTS_OFFSET":72,"PYBYTEARRAYOBJECT_EXPORTS_OFFSET":40}.items():
        wanted=normalized(ast.parse(f"{name} = {value}").body[0])
        if sum(normalized(stmt)==wanted for stmt in abi.body)!=1:
            raise ValueError("unsupported memoryview resource ABI: "+name)
    buffer=ast.parse((Path(root)/"py_capi_buffer_runtime.py").read_text())
    for statement in ('_GET_ORIGINAL = 0', '_GET_ROOT_BYTES = 8',
                      'define_global_i32("pcc_capi_buffer_get_borrowed_map", -1)'):
        wanted=normalized(ast.parse(statement).body[0])
        if sum(normalized(stmt)==wanted for stmt in buffer.body)!=1:
            raise ValueError("unsupported buffer borrowed-root map: "+statement)
    return '''"""Stopped resource preparation before any candidate owner slots clear.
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
'''


if __name__=="__main__":
    sys.stdout.write(translate())
