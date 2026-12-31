"""Bind distinct C-extension value and slot traversal callbacks."""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

SOURCE=Path(extract.RUNTIME)/"py_capi_visit_runtime.py"
PINS={'pcc_capi_visit_cext_object_edge_ref': '8d5175bad67815e69c6fce68c8d16beeb1120680b5ce4b886de6b224db4d3442',
'pcc_capi_visit_cext_object_slot_ref': '427e9850cce1ef1e1c52d7d41b21900285a841a079e69d800c5d2f71572bb0a6',
 'pcc_capi_visit_slot': '5e31d8e6dba58a38554f083565e70eb86a4ba7a1cb0b271a1e20617b314ad943',
 '_visit_cext': '7ada08caeaa41c48b808d0ff28ea7bf2ce6f532b1185cbdf293b91939d5f6b26',
 'pcc_capi_visit_cext_object_slots': '0c38e049fe9ed60064599abd7626d1bcdd0728d5f89b59c12df2dc40fae63bc1',
 'pcc_capi_visit_cext_object_edges': 'e132cccf1de3bfc81572d973354ceb1b82638fabd664608677f3f06507119979',
 'pcc_capi_visit_cext_object_slots_i64': '25aee20f411e5b29df75e5854eba9d02ee78bef5eb360464ebfc8fd49d071b93'}

def translate(source=SOURCE):
    tree=ast.parse(Path(source).read_text())
    validate_bindings(tree,{
        **{name:("function",name) for name in PINS},
        **{name:("pcc.unsafe",name) for name in (
            "call_void_ptr2","call_void_ptr_i64_ptr","call_i64_ptr3",
            "stack_alloc","store_i64","store_ptr","load_i64","load_ptr","ptr_is_null",
        )},
    })
    for name,wanted in PINS.items():
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
            raise ValueError("unsupported C-extension edge bridge: "+name)
    return '''"""Actual context-selected C-extension callback mode.

The same synchronous tp_traverse receives a 32-byte private context,
containing a callback, context, direct-seen word and the object. The slot sentinel
retains the original first two words and ignores direct values. In slot mode only an actual
address is dispatched, with role 2 for the object's own type and with
role 1 otherwise; direct value visits are omitted.
In edge mode the address-bearing path reads the actual value and the
direct path takes that value itself. Both dispatch the separately
typed value callback. Neither fabricates a slot or invokes the
writable callback on a temporary. The application of this edge API
in the collector and callback-safe tp_clear transaction are not
established by this adapter cut.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Data,Nat

class Observation(Data):
    pass

@dataclass(frozen=True)
class NoneSeen(Observation):
    pass

@dataclass(frozen=True)
class SlotSeen(Observation):
    address: Nat
    role: Nat

@dataclass(frozen=True)
class EdgeSeen(Observation):
    child: Nat

def slot_visit(edge_mode: Bool,address: Nat,child: Nat,
        valid: Bool,own_type: Bool) -> Observation:
    if not valid:
        return NoneSeen()
    if edge_mode:
        return EdgeSeen(child) if child!=0 else NoneSeen()
    return SlotSeen(address,2 if own_type else 1)

def direct_visit(edge_mode: Bool,child: Nat,valid: Bool) -> Observation:
    return EdgeSeen(child) if edge_mode and valid and child!=0 else NoneSeen()

def visit_status(edge_mode: Bool,direct_seen: Bool) -> Nat:
    return 2 if edge_mode and direct_seen else 1
'''

if __name__=="__main__":
    sys.stdout.write(translate())
