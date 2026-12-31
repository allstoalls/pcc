"""Bind the supported address-bearing C-extension GC visitor contract."""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
HEADER=ROOT.parents[2]/"pcc/include/python/Python.h"
PINS={'py_capi_visit_runtime.py': {'_visit_cext': '7ada08caeaa41c48b808d0ff28ea7bf2ce6f532b1185cbdf293b91939d5f6b26',
                              'pcc_capi_visit_cext_object_slot_ref': '427e9850cce1ef1e1c52d7d41b21900285a841a079e69d800c5d2f71572bb0a6',
                              'pcc_capi_visit_slot': '5e31d8e6dba58a38554f083565e70eb86a4ba7a1cb0b271a1e20617b314ad943',
                              'pcc_capi_visit_cext_object_slots': '0c38e049fe9ed60064599abd7626d1bcdd0728d5f89b59c12df2dc40fae63bc1',
                              'pcc_capi_visit_cext_object_slot_i64_adapter': '0e7d59feffa91aeb3fc0dab1ae1d26a0950797f2aeecd5ac4c33438a8f586271',
                              'pcc_capi_visit_cext_object_slots_i64': '25aee20f411e5b29df75e5854eba9d02ee78bef5eb360464ebfc8fd49d071b93'},
 'freestanding_gc_object_slots.py': {'pcc_gc_visit_object_slots': '876dcf9671289a38d5cdc38468a68b570254e8e1115e01f4846008d0ff4d8af7',
                                     'pcc_gc_visit_object_slots_slice': 'deafba0b66a9e880bb11c7b09f512830d5de8f1bee6f3d5479736b7b0fb221b5'},
 'freestanding_gc_sweep_slots.py': {'pcc_gc_cycle_clear_slot': '236d6d7346065a18417de128a3b6c9ec7cfaafb8f83d5fd745d642c2369c8f81',
                                    'pcc_gc_cycle_clear_referents': 'cc6a9859e67b681b2e48769ea56736f0896439a96435943304e7c373808c386e'}}

def translate(root=ROOT,header=HEADER):
    root=Path(root)
    for file,hashes in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{name:("function",name) for name in hashes})
        for name,digest in hashes.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported extension slot visitor source: "+name)
    text=Path(header).read_text()
    # Both the compiler pointer-slot builtin and portable macro deliver the
    # address; a direct call of the value callback does not.
    if text.count('pcc_capi_visit_slot(_pcc_slot, visit, arg)')!=1 or text.count(
        'pcc_capi_visit_slot((PyObject **)&(op), visit, arg)')!=1:
        raise ValueError("changed Py_VISIT address contract")
    objects=ast.parse((root/"freestanding_gc_object_slots.py").read_text())
    decl=normalized(ast.parse(
       'pcc_capi_visit_cext_object_slots_i64 = extern("pcc_capi_visit_cext_object_slots_i64", (c_ptr,c_ptr,c_ptr), c_int32)'
    ).body[0])
    if sum(normalized(s)==decl for s in objects.body)!=1:
        raise ValueError("changed visitor bridge ABI")
    return '''"""Supported extension writable-slot adapter and deliberate omission.

Py_VISIT uses pcc_capi_visit_slot with the actual field address.
When its visit pointer equals the extension sentinel and both
context and callback are present, it invokes the original slot
visitor on that address with role 1. The address of the object's own
type goes out with role 2 instead, as the class of an ordinary
instance does: it is an edge, and the clearing visitor leaves it to
tp_dealloc. The i64 adapter reuses that
role/address with the original context. A value-only direct
sentinel invocation returns zero without dispatching a slot.
The generic clearing visitor writes through role-1 addresses,
so a temporary local slot cannot stand in for a real field.

The projection presupposes synchronous, valid extension code and
distinct owning fields, with their actual counted references.
It does not establish arbitrary tp_traverse completeness or
termination. The slot-only direct-value omission is intentional: read-only value
adapters and scoped clear callbacks have separate contracts. This
is not full C-extension GC qualification.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat

def slot_dispatched(slot: Bool,visitor: Bool,sentinel: Bool,context: Bool,callback: Bool) -> Bool:
    return slot and visitor and sentinel and context and callback

def direct_value_dispatched() -> Bool:
    return False

def dispatched_role(own_type: Bool) -> Nat:
    return 2 if own_type else 1

def cleared(role: Nat) -> Bool:
    return role==1
'''

if __name__=="__main__":
    sys.stdout.write(translate())
