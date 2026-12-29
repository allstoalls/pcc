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
                              'py_memoryview_release': 'dd501ab381685d185bda6868d5c28bba99561c578b7125cd164c3dc593435798',
                              'pcc_memoryview_gc_has_exports': 'e852ac18ee58f978a0b1f41ba6e1cf4d83048d8d9e99675b8b5ba33e69cf2a86',
                              'pcc_memoryview_gc_prepare_clear': 'abe1639d5cf83b0fd87baf407d0521b38895d3fe1efa0e75acf72a4bcdf71d7c',
                              'py_dealloc_memoryview': '8f51225ef646f23191d750f9b93586445a09d412ed27367872dd1f2f61976c62',
                              'py_memoryview_over_memory': '21a7ad1c8e68bb3296c44e7b52f5f94125bfe44de49b81785a0bf961219fe1a2'},
 'py_capi_buffer_runtime.py': {'_view_of_buffer': '7e978790bce0ac6e844c4397d3ebd63a1ffae7dc4806b58a0e946905efbfe4bf',
                               '_view_describe': 'f8457546a8c9a009ddb85d99462cf01677603e20ac8135c93f67ed7e5af10d87',
                               'PyObject_GetBuffer': '9bf00174aa68ca319ffb118ee44540820db59d0e9d3d350400cfb2880fa8e543'},
 'py_capi_misc_runtime.py': {'PyBuffer_Release': '5410e012e3ea33bd19021027aeb1aae58fe5f75b94d598a23d9921917e36ee6f'},
 'py_class.py': {'py_bytearray_payload': '2939816246d334cfb4bd268b998a8e27163e55bab0cecf6283129c212ccbb672',
                 '_instance_builtin_payload_slot': '23f75f0d399c037b9c580803c113445170b30c9f1317142d559508d55be84599'},
 'py_obj_stubs.py': {'py_bytearray_view_export': '4adb581786fe444d0fbd639922e291b561d51e4c0c13bc0d1ece720da213d8a6'},
 'py_obj.py': {'pcc_gc_store_ptr': '6acb125c44804a62ed807fc328596e7ed6545c92c005d666433e7db02fd5bb7b',
               'pcc_gc_store_field_ptr': '96dffc62aca59ec8499f702be81c03898055aeff2d1a675e3ecda70468046978',
               'pcc_gc_alloc': '2bdc192445d2677b70a9759a246a656b8d8e93667a00548c0e5f9f9fa54d19df'},
 'freestanding_gc_backend0_collector.py': {'_collect': '6bd99244e4bbbe4090f58fd312cecb1dc3368f45d44fcbde23ea56acd4cb3f64',
                                           '_retain_exported_views': '8bee832bfc2ed5794a1c8cb9bd6889f204503b83afb69a7ab46633b9dd3f6de7',
                                           '_filter_exported_views': '8ec604853820d6ea21dd3addd4f30d184d0c3db3d1da7ec698fc00e3a726ce57',
                                           '_prepare_memoryview_exports': 'd0d2ada8c9dbc8cbfa2ec9e03227a8722c7200943d1bd32819bbb1e333d2c153',
                                           '_rearm_raw_weak_candidates': 'a7974ac606b0ecfdf8cc9e9fcae4a6f514a1be74613532e3a03f35ac63bc0874',
                                           '_dealloc_unreachable': '74f7c997cd53c46e22142e360a0640d4cefd08d2039c1d3fcaeefc99bbc77705'},
 'freestanding_gc_backend0_incremental.py': {'_scan': 'f5f735deea9d5e2865ee6142fa4b92c2f13a194db12a3c8bc966c67347ab401a',
                                             '_concurrent_batch': '977104aa55c4fd4a51cd7d471a40cdcb68b3db9e79b05dd6a1bf008545c6563b'},
 'freestanding_gc_object_slots.py': {'_visit_fixed_owner_slots': '4c545107b2d03f33c4e41c1f0f0f6945133620c20789a1e4df3184dd006a2151',
                                     'pcc_gc_visit_object_slots_slice': '35c78f6176c56301a2b662ea12d01184d478e322befd988a7bea96ef820d6296'},
 'freestanding_gc_sweep_slots.py': {'pcc_gc_backend0_clear_slot': '9530080943640aead7be7f1ab1d5e372fa9bd17294c509d441c1e9abebbe73bf',
                                    'pcc_gc_backend0_clear_referents': '416a6988b1af3c97dfc0a2e52e7581d1c470098607accbbde9951d8d3115ed51'},
 'freestanding_thread_kernel_pthread.py': {'pcc_thread_world_stop_epoch_held': '7be25b6d79285f382894a71a49df5a6789351dde016265ef63fa4e6d653505f0',
                                           'pcc_container_lock': '6678866b7d0f7752235b7dd5cbb4c2f60eadae0326a1ee6b124ba8cc37eb68ba',
                                           'pcc_container_unlock': '585bcdfce1890acdf5462154a01ad9bf001ace30b5e6f38716d12d7258279293'},
 'freestanding_gc_tracking.py': {'py_gc_track': 'af0b383ab220d734447e6593eb4cb8a38476ccd2ebcfb32299c755ea0a9f42a5'},
 'freestanding_gc_backend0_slots.py': {'pcc_gc_backend0_mark_reachable': '374c4294184fb0a9437b0f2eb2633de94831c8b74e81a1ee64ffba8ab3e891c9'}}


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
    return '''"""Stopped resource preparation before any candidate owner slots clear.
Source-bound local projection: each selected live view names a stable base;
its actual storage receives exactly one decrement if it is a bytearray or
a bytearray subclass. Both graph identity and base count are unchanged by
preparation. The final slot clear debits the base according to its verdict;
the deallocator sees NULL and performs no second export decrement.
Active C exports conservatively retain their view and its graph. Array
compaction takes place before callback records are acquired, never after.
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
'''


if __name__=="__main__":
    sys.stdout.write(translate())
