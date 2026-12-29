"""Bind the supported address-bearing C-extension GC visitor contract."""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
HEADER=ROOT.parents[2]/"utils/fake_libc_include/Python.h"
PINS={'py_capi_visit_runtime.py': {'_visit_cext': 'e73f8fc9fccc0c78098334c1963e1d306be4f831ccac631ce5fb16a7c2261c2e',
                              'pcc_capi_visit_cext_object_slot_ref': '427e9850cce1ef1e1c52d7d41b21900285a841a079e69d800c5d2f71572bb0a6',
                              'pcc_capi_visit_slot': '6bf1e20a1a745d5a7dd9122fc4ef61ded4d2592d2d824ffa1b8648f0e44d6960',
                              'pcc_capi_visit_cext_object_slots': '0c38e049fe9ed60064599abd7626d1bcdd0728d5f89b59c12df2dc40fae63bc1',
                              'pcc_capi_visit_cext_object_slot_i64_adapter': '0e7d59feffa91aeb3fc0dab1ae1d26a0950797f2aeecd5ac4c33438a8f586271',
                              'pcc_capi_visit_cext_object_slots_i64': '25aee20f411e5b29df75e5854eba9d02ee78bef5eb360464ebfc8fd49d071b93'},
 'freestanding_gc_object_slots.py': {'pcc_gc_visit_object_slots': '876dcf9671289a38d5cdc38468a68b570254e8e1115e01f4846008d0ff4d8af7',
                                     'pcc_gc_visit_object_slots_slice': '35c78f6176c56301a2b662ea12d01184d478e322befd988a7bea96ef820d6296'},
 'freestanding_gc_sweep_slots.py': {'pcc_gc_backend0_clear_slot': '9530080943640aead7be7f1ab1d5e372fa9bd17294c509d441c1e9abebbe73bf',
                                    'pcc_gc_backend0_clear_referents': '416a6988b1af3c97dfc0a2e52e7581d1c470098607accbbde9951d8d3115ed51'}}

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
visitor on that address with role 1. The i64 adapter reuses that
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
from pcc.proof.runtime import Bool

def slot_dispatched(slot: Bool,visitor: Bool,sentinel: Bool,context: Bool,callback: Bool) -> Bool:
    return slot and visitor and sentinel and context and callback

def direct_value_dispatched() -> Bool:
    return False
'''

if __name__=="__main__":
    sys.stdout.write(translate())
