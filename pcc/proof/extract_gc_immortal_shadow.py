"""Pin the admitted ordinary immortal count paths and actual GC slot clear.

This projects heap words only, not diagnostics counters or arbitrary
unmanaged references. At a stable stopped cut the child is a valid live
immortal outside the collection; the early/checked/single-thread paths
then do not decrement its header.
"""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
FILES={
    "py_obj.py":{
        "py_incref":"2535c166a24d6df7ec18d36498a689a9aa0f26f2b647ef7b6bd2e130d30e2842",
        "pcc_gc_retain_alone":"0dec59e8e606b40377a37cd4020574f3b857e66d6e80cfe828ae5077dbbe70f1",
        "_py_incref_checked_tail":"a2ed95a42e43726ceb3ffb1b088d3752094fe77a6bcdb27bfb4feaa9b67a66f2",
        "py_decref":"51f7a205d81ec3ebca91800cead175b4bb50f75bc4cde0456036b5372c0f9e91",
        "_let_go_alone":"4cd35c3ce6ae9f2eac00e93e0b6bd71612e668bc9172facb8471708a09f7f201",
        "_end_alone":"2e3b87add9563c9bb4ee83fd605a10f6d1818f2f06125d145e2b12a99b055ba9",
        "_leaf_ends_alone":"8b16b8e55d292df751f4397f180409fbf2536aad05d6827b94183bc0f1ac68ae",
        "_end_sequence_alone":"76fc59e66b6fcef7a414cdacbdddbbda1d9dca2d8ccfa628c02901e69879338e",
        "_py_decref_checked_tail":"6afe39b6c654ad9c1891595678130e5b2456ad0836165293a45e7ba0980ec700",
    },
    "freestanding_gc_sweep_slots.py":{
        "pcc_gc_cycle_clear_slot":"236d6d7346065a18417de128a3b6c9ec7cfaafb8f83d5fd745d642c2369c8f81",
    },
}


def translate(root=ROOT):
    root=Path(root)
    for filename,functions in FILES.items():
        tree=ast.parse((root/filename).read_text())
        expected={name:("function",name) for name in functions}
        if filename=="py_obj.py":
            expected.update({name:("pcc.unsafe",name) for name in ("load_i32","load_i64","atomic_load_i64","atomic_rmw_i64","atomic_cas_i64","store_i64")})
            expected.update({name:("pcc.runtime.py.py_abi_constants",name) for name in ("PY_FLAG_IMMORTAL","PYOBJECTHEADER_REFCOUNT_OFFSET","PYOBJECTHEADER_FLAGS_OFFSET")})
        else:
            expected.update({name:("pcc.unsafe",name) for name in ("load_ptr","store_ptr","null","is_tagged_int","ptr_is_null")})
            expected["py_decref"]=("other","py_decref")
            assigned=[n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="py_decref" for t in n.targets)]
            if len(assigned)!=1 or ast.unparse(assigned[0])!="py_decref = extern('py_decref', (c_ptr,), c_void)":
                raise ValueError("changed slot-clear decref binding")
        validate_bindings(tree,expected)
        for name,wanted in functions.items():
            actual=hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()
            if actual!=wanted:
                raise ValueError("unsupported immortal refcount source: "+name)
    tree=ast.parse((root/"py_abi_constants.py").read_text())
    for name,value in (("PY_FLAG_IMMORTAL",1),("PYOBJECTHEADER_REFCOUNT_OFFSET",0),("PYOBJECTHEADER_FLAGS_OFFSET",12)):
        matches=[s for s in tree.body if isinstance(s,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in s.targets)]
        if len(matches)!=1 or ast.unparse(matches[0])!=f"{name} = {value}":
            raise ValueError("changed immortal header geometry: "+name)
    # All five singleton storage objects must be initialized as immortal
    # headers. A static object that is not published cannot be substituted.
    tree=ast.parse((root/"py_substrate.py").read_text())
    validate_bindings(tree,{"define_global_header":("pcc.unsafe","define_global_header"),"PY_FLAG_IMMORTAL":("pcc.runtime.py.py_abi_constants","PY_FLAG_IMMORTAL")})
    for name in ("py_none_storage","py_true_storage","py_false_storage","py_ellipsis_storage","py_notimplemented_storage"):
        calls=[n for n in tree.body if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call)
               and isinstance(n.value.func,ast.Name) and n.value.func.id=="define_global_header"
               and n.value.args and isinstance(n.value.args[0],ast.Constant) and n.value.args[0].value==name]
        if len(calls)!=1 or len(calls[0].value.args)!=4 or ast.unparse(calls[0].value.args[1])!="1" or ast.unparse(calls[0].value.args[3])!="PY_FLAG_IMMORTAL":
            raise ValueError("changed static immortal header: "+name)
    return '''"""Admitted heap-word projection of a stable immortal retain/drop.

These are valid live objects after publication, not arbitrary pointers
or an intermediate immortalization cut. The owned slot is still cleared
by role 1; the child's actual header count does not change. Diagnostic
counters are outside this heap-word projection.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.memory import Memory,At,Link,Null,put


def immortal_retain(m:Memory,q:Nat)->Memory:
    return m


def immortal_release(m:Memory,q:Nat)->Memory:
    return m


def clear_immortal_child(m:Memory,b:Nat,o:Nat,q:Nat)->Memory:
    return immortal_release(put(m,At(b,o),0,Link(Null())),q)
'''

if __name__=="__main__":
    sys.stdout.write(translate())
