"""Source-bind the private raw lease list, its authenticated adoption and GC ordering.

A managed owner is a graph edge, not an external root. Clearing the
classification before detaching the graph edge makes either intermediate
state conservative. Valid C acquisitions, list integrity, actual graph
verdict and collector batch ownership remain explicit premises.
"""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
PINS={'py_capi_buffer_runtime.py': {'PyObject_GetBuffer': 'e1ebc5359ee97fe97e02030da4b85e75d6b3a0a48eb9e028b65ded0a9804cad1',
                               '_buffer_get_open_roots': 'cc4567bf5ff50c69ff8d7c9e196c46330b28518680287a434f8b1a95a7596f35',
                               '_buffer_get_close_roots': 'cbe08128bc2a83234fdb8a3fe1b1a763d122eec069b9c52c14cef65f6cfa57bc',
                               '_view_describe': 'f8457546a8c9a009ddb85d99462cf01677603e20ac8135c93f67ed7e5af10d87',
                               '_adopt_internal_view_lease': '7ed371220bd91f54e9f45e365f8ed929556103ca6045ef4f55b47cff181c3eee',
                               'pcc_capi_exporter_view': 'a5383570b5e78d368a3763b07bfbc550b79bbf70adc5188e230799cc01ad8a92', '_view_of_record': 'e337772426b277e1a8167e5b9c5d3b90fe9a5376bad0c565ae4427bb3e6ce39f',
                               'pcc_capi_managed_buffer_take': '1e3c295ddef1f625803c9af535a9843209c405ad320ec299b550c27645797240',
                               'pcc_capi_managed_buffer_drop_record': '8061a2c339a2645f110c68da5c512feec1e2d23a45a9c26880c7b052263d874b'},
 'py_capi_misc_runtime.py': {'PyBuffer_Release': 'b82ff7852a35740630902d57197e41f1672fb9b71795aef9165ba4fd76ac3713'},
 'freestanding_gc_cycle_collector.py': {'_retain_external_buffer_views': '072d600a9ba13d0c964f7356e621f91b5576ff67a46d05c2c17be461e2e152ea',
                                        '_filter_exported_views': '09af69bfe8cc962fb33e22d255d4df67fe2c64fb44d62e1d4f988554b25d50eb',
                                        '_managed_buffer_views_admitted': 'cb0380e09eee95a942a1cfebbe18bbc273470664cf0d42b98eb00a6e46cf3ad2',
                                        '_settle_managed_buffers': '3bf6fda83f997393ac64c65b27df62923626e794a32b23c4cd5aba62017c3f26',
                                        '_pending_managed_buffer': 'f71113d44e292c9fc4ea0f59fe3761bc31c8c1991682fdd8b3fd7006511c6c90',
                                        '_close_managed_buffer_views': 'b573428580602cb8c8be48a593bf6cac6bf91b16e7a0c9159ba1caf55144a8f2',
                                        '_prepare_memoryview_exports': 'f116dd482d380e82379f5f6e432ae74c72d3319719be10e6af6fe832d67e293e',
                                        '_recheck_batch': '4e021fd845acea30a02caa8cf9d54a8ebda7f60b4417578f67f7cdd1855cc129',
                                        '_collect': '8e804b69b2c7d7ee9c52a3138eb42d2fea6df9b16d591fc69f3f74cdf7634bf8'},
 'freestanding_gc_cycle_slots.py': {'pcc_gc_cycle_is_unreachable': '6162bcf6a73c3e60c09ab292b8e151fa8c6d3a6ba6171a2b7e9d89bc93f245b2'},
 'freestanding_runtime_high_substrate.py': {'pcc_py_gc_minor_graph_lock': 'e9ad513627885e7b5f052cf08e4fb24c3c264d3b5281f4d7ae196175dec00fc8',
                                            'pcc_py_gc_minor_graph_unlock': '7982b49cd6b55ca67fe077ab5613f84103673fc73dc798a7f68ae028c5035f16'},
 'py_memoryview_runtime.py': {'_new': 'b847e3a9d062e891806e65cf099a644d44d4c5d13b22a525eb7a6fd82e46bbd8',
                               '_clone': '886e76dc4a03fffa142775c1877eec981a3d09498e8bfbb50d117ece9781c3ac',
                               'pcc_memoryview_over_strided_items': '2acb856bdb349f20f31a0a48601dd905ac102e9a1d24b7ad48e8eeb424480eed',
                               '_publish': '590fcdffa9fc32bd11e36b98671cd42d9ad5305789aa380105221e4975caaefa',
                               'py_memoryview_release': 'b8635c4b76affbda250c35deb03f29be08f955dacbddb7ffb0a3b7ec88050b35',
                              'pcc_memoryview_gc_has_exports': 'e852ac18ee58f978a0b1f41ba6e1cf4d83048d8d9e99675b8b5ba33e69cf2a86'}}

def translate(root=ROOT):
    trees={}
    for f,pins in PINS.items():
        t=trees[f]=ast.parse((Path(root)/f).read_text())
        validate_bindings(t,{n:("function",n) for n in pins})
        for n,d in pins.items():
            if hashlib.sha256(normalized(function(t,n)).encode()).hexdigest()!=d:
                raise ValueError("unsupported internal lease source: "+n)
    return '''"""Internal raw buffer ownership and bounded dependency search."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool
from pcc.proof.prelude import monus

# The marker is set only after pointer membership and returned-owner
# equality, and after publishing the actual managed graph edge.
def adopted(member:Bool,owner_matches:Bool,edge:Bool)->Bool:
    return member and owner_matches and edge

def external_root(active:Bool,internal:Bool)->Bool:
    return active and not internal

def protected(active:Bool,internal:Bool,edge:Bool)->Bool:
    return not active or external_root(active,internal) or edge

def reachable_through_owner(manager_root:Bool,edge:Bool)->Bool:
    return manager_root and edge

# Successful release starts a fresh search. A blocked row instead advances
# one index without consuming a callback. The final fallback retains any
# unresolved pending resource.
def ordered_dependency(inner:Nat,resource:Nat,outer:Nat)->Bool:
    return inner<resource and resource<outer

def budget(count:Nat,attempts:Nat,index:Nat)->Nat:
    return monus(count,attempts)*(count+1)+monus(count,index)
'''

if __name__=="__main__":
    sys.stdout.write(translate())
