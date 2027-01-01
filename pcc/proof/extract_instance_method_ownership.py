"""Bind the instance-method owner slot to its actual allocation and GC visitor."""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof.extract_primary_side_index import function

ROOT=Path(extract.RUNTIME)
DESCRIPTOR="py_capi_type_descriptor_runtime.py"
PINS={
    (DESCRIPTOR,"PyInstanceMethod_New"):"897906fb134972cdab30f96333515cbb01e13d67c80f75cfc42e9cb6c784f8f8",
    (DESCRIPTOR,"_im_traverse"):"04abf5fdc6514fa397beb6082f75c1a84caf2ddd4622acfbe3a9a9d9ff980c4c",
    (DESCRIPTOR,"_im_clear"):"39b4cb634905ad0ebba824763828aa49129dfba26d1f2f2704929dc08b7f575d",
    (DESCRIPTOR,"_im_dealloc"):"1ca6bd55f45a634db80372f0c1a3c58a2848b9e3fdd3ba5e6d359abd8ae245ea",
    (DESCRIPTOR,"PyInstanceMethod_Function"):"aa70b4143da5d73b3ee7502bab2fab05b5a1a0f5ee4b6dab04f6f0ad773a6c2d",
    ("py_capi_type_runtime.py","PyType_GenericAlloc"):"63493cb3256cb63fb69ef76098174867c0006ddcc83111ed899172da400653c3",
    ("py_capi_type_runtime.py","pcc_capi_type_alloc_untracked"):"a736a40753b04a5f7dc8b442645effc19dce5e45251f409f87c6f10fb4300b64",
    ("py_capi_type_runtime.py","pcc_capi_type_addr"):"7530424e24157c949cc84c743dfaea8d7e44b23e62a54f3d18247f2a58f4f491",
    ("py_capi_type_runtime.py","pcc_capi_type_is_gc"):"11564792bcc26a583f4f80d4a9323e11b08419a8ed2e98f5d3a1b696135a6b69",
    ("py_capi_visit_runtime.py","pcc_capi_visit_slot"):"5e31d8e6dba58a38554f083565e70eb86a4ba7a1cb0b271a1e20617b314ad943",
    ("py_obj.py","pcc_gc_store_ptr"):"6acb125c44804a62ed807fc328596e7ed6545c92c005d666433e7db02fd5bb7b",
}


def translate(root=ROOT):
    root=Path(root)
    for (file,name),digest in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{name:("function",name)})
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
            raise ValueError("unsupported instance method ownership source: "+name)
    tree=ast.parse((root/DESCRIPTOR).read_text())
    assignments=[n for n in tree.body if isinstance(n,ast.Assign) and any(
        isinstance(t,ast.Name) and t.id=="_INSTANCE_CALLABLE" for t in n.targets)]
    all_stores=[n for n in ast.walk(tree) if isinstance(n,ast.Name) and n.id=="_INSTANCE_CALLABLE" and isinstance(n.ctx,ast.Store)]
    if len(assignments)!=1 or len(all_stores)!=1 or ast.unparse(assignments[0])!="_INSTANCE_CALLABLE = 24":
        raise ValueError("instance callable must not overlap the type word")
    declarations=[n.value for n in tree.body if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call)
        and isinstance(n.value.func,ast.Name) and n.value.func.id=="define_global_struct_words"
        and isinstance(n.value.args[0],ast.Constant) and n.value.args[0].value=="PyInstanceMethod_Type"]
    if len(declarations)!=1 or ast.literal_eval(declarations[0].args[6])!=32 or ast.literal_eval(declarations[0].args[23])!=0x4000:
        raise ValueError("instance method layout or GC flag changed")
    return '''"""A ready C instance-method wrapper's actual ownership geometry.

The generic allocator reserves the type word at 16. The wrapper has a
distinct callable at 24 in a 32-byte body. Constructor retain/store,
traverse and clear all use that callable word. The slot visitor classifies
the type word as role 2 and the callable as role 1. Successful allocation
and a ready static type are premises, not a proof of cold type publication.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat

def type_word()->Nat:
    return 16

def callable_word()->Nat:
    return 24

def wrapper_bytes()->Nat:
    return 32

def slot_role(offset:Nat)->Nat:
    return 2 if offset==type_word() else 1
'''


if __name__=="__main__":
    sys.stdout.write(translate())
