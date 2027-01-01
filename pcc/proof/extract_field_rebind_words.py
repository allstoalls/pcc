"""Bind the ordinary atomic field swap's actual lock/word/count boundaries."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof import extract_refcount_word_history

ROOT=Path(extract.RUNTIME)
OBJ={
    "pcc_gc_store_field_ptr":"96dffc62aca59ec8499f702be81c03898055aeff2d1a675e3ecda70468046978",
    "_fields_lock_themselves":"94ebe0060e0fcf3b3fad1938ea3420b165fc1d7ddaefb15de57935bb010da020",
    "_gc0_owner_fast_path":"a6d1a17c05edb6a3e80a0ea7c6c7bb321186d006227363b17d356e1b1d6df48f",
}
LOCK={
    "pcc_container_lock":"6678866b7d0f7752235b7dd5cbb4c2f60eadae0326a1ee6b124ba8cc37eb68ba",
    "pcc_container_unlock":"585bcdfce1890acdf5462154a01ad9bf001ace30b5e6f38716d12d7258279293",
}


def translate(root=ROOT):
    root=Path(root)
    extract_refcount_word_history.translate(root)
    tree=ast.parse((root/"py_obj.py").read_text())
    expected={name:("pcc.unsafe",name) for name in ("load_ptr","store_ptr","atomic_load_i64","atomic_rmw_i64","atomic_cas_i64")}
    expected.update({name:("function",name) for name in OBJ})
    validate_bindings(tree,expected)
    for name,wanted in OBJ.items():
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
            raise ValueError("unsupported field publication source: "+name)
    for name in LOCK:
        bindings=[n for n in tree.body if isinstance(n,ast.Assign)
                  and any(isinstance(t,ast.Name) and t.id==name for t in n.targets)]
        stores=[n for n in ast.walk(tree) if isinstance(n,ast.Name) and n.id==name and isinstance(n.ctx,ast.Store)]
        if len(bindings)!=1 or len(stores)!=1 or ast.unparse(bindings[0])!=f"{name} = extern('{name}', (c_ptr,), c_void)":
            raise ValueError("changed field lock binding: "+name)
    kernel=ast.parse((root/"freestanding_thread_kernel_pthread.py").read_text())
    validate_bindings(kernel,{name:("function",name) for name in LOCK})
    for name,wanted in LOCK.items():
        if hashlib.sha256(normalized(function(kernel,name)).encode()).hexdigest()!=wanted:
            raise ValueError("unsupported field lock source: "+name)
    return '''"""The ordinary atomic field swap has three source-observable cuts.

The new counted credit is retained first, before the container lock.
The locked displaced-word read and store transfer the two ownership
locations without changing a header. Unlock can poll. The displaced
credit is returned afterwards, by a successful nonterminal count write
or the ordinary checked/terminal path. These cuts must not be collapsed
into one atomic callback event. Valid layout/slot identity, actual
lock admission and the separate count-write conditions remain premises.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.memory import Memory,At,Link,put

def published_word(m:Memory,b:Nat,o:Nat,new:Nat)->Memory:
    return put(m,At(b,o),0,Link(At(new,0)))
'''


if __name__=="__main__":
    sys.stdout.write(translate())
