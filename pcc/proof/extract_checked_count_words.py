"""Bind checked completed count writes and the terminal handoff cut."""
import ast
import hashlib
import sys
from pathlib import Path
from pcc.proof import extract,extract_refcount_word_history
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof.extract_primary_side_index import function

ROOT=Path(extract.RUNTIME)
PINS={
    ("py_obj.py","_py_decref_prepare"):"f0459709428cbd9969cfbcbdb2b0dcccda310b39c8262aa359542233756cbc69",
    ("py_obj.py","_py_decref_checked_tail"):"6afe39b6c654ad9c1891595678130e5b2456ad0836165293a45e7ba0980ec700",
    ("py_obj.py","_py_incref_checked_tail"):"a2ed95a42e43726ceb3ffb1b088d3752094fe77a6bcdb27bfb4feaa9b67a66f2",
    ("py_obj.py","_py_decref_finish_values"):"b902379a5c268f960706f08d73c70ed21b0204481fb91018be4f667fc35c06ff",
    ("py_obj.py","_defer_collector_last_owner"):"3a99d813b4f29d09e2704507513c276173dd284e6ee78f0a730b343aac3175e0",
    ("freestanding_thread_kernel_pthread.py","pcc_refcount_incref"):"4a985fcd32ab1ada0f60c534a3fccb8877fbf426673cf7cb5f906b83dfffe847",
    ("freestanding_thread_kernel_pthread.py","pcc_refcount_decref"):"a6ac597b594a845ff71c1003015161050b535724a3d2927a9b4ec7cd2300bc69",
    ("freestanding_gc_cycle_collector.py","pcc_gc_defer_last_drop"):"7ca66c5f74ef8192e7d37bcb76a072bdd99659de5f4bccd825e237f254240b07",
}


def translate(root=ROOT):
    root=Path(root)
    extract_refcount_word_history.translate(root)
    for (file,name),wanted in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{name:("function",name)})
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
            raise ValueError("unsupported checked count source: "+name)
    obj=ast.parse((root/"py_obj.py").read_text())
    for name in ("pcc_refcount_incref","pcc_refcount_decref"):
        stores=[n for n in obj.body if isinstance(n,ast.Assign) and
                any(isinstance(t,ast.Name) and t.id==name for t in n.targets)]
        all_stores=[n for n in ast.walk(obj) if isinstance(n,ast.Name) and n.id==name and isinstance(n.ctx,ast.Store)]
        if len(stores)!=1 or len(all_stores)!=1 or ast.unparse(stores[0])!=f"{name} = extern('{name}', (c_ptr,), c_int64)":
            raise ValueError("changed checked count binding: "+name)
    kernel=ast.parse((root/"freestanding_thread_kernel_pthread.py").read_text())
    validate_bindings(kernel,{"atomic_rmw_i64":("pcc.unsafe","atomic_rmw_i64")})
    validate_bindings(obj,{"atomic_rmw_i32":("pcc.unsafe","atomic_rmw_i32"),
                           "store_i64":("pcc.unsafe","store_i64")})
    return '''"""Checked completed native count writes.

Admission is a valid live object, ordinary counted credit (for a drop),
and the source branch actually doing the write. Checked retain may
resurrect an allocated count-zero object. The kernel reads and changes
the count by one RMW; checked terminal drop reaches zero and publishes
the flag before invoking the deallocation tail. The count projection
ends before any callback or release. Deferred last-drop transfer leaves
the current count unchanged; its queue ownership is separate.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.memory import Memory
from pcc.proof.refcount_word_history_source import retained_word,dropped_word

def checked_retain(m:Memory,v:Nat,old:Nat)->Memory:
    return retained_word(m,v,old)

def checked_drop(m:Memory,v:Nat,old:Nat)->Memory:
    return dropped_word(m,v,old)
'''


if __name__=="__main__":
    sys.stdout.write(translate())
