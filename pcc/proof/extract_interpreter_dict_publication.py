"""Source-bound lock/ownership cuts for the shared interpreter dictionary."""
import ast
import hashlib
import sys
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof.extract_primary_side_index import function

ROOT=Path(extract.RUNTIME)
MISC="py_capi_misc_runtime.py"
PINS={
    (MISC,"PyInterpreterState_GetDict"):"9420efcde9a4720546874931e4e40286005e35783357bd3b9c4fab897d37b6d6",
    (MISC,"PyThreadState_Get"):"9b33748342f21d185b93181602cf8cc7547115cde26d93559a3dae98de849c97",
    (MISC,"PyGILState_GetThisThreadState"):"6256f5128ca9e568fff9d74d45c6cabb2cd50af6a69d59d3cbcc016eaff880b3",
    (MISC,"PyThreadState_GetUnchecked"):"ef4ea901bb28a52165a5b3722868b798d725bd1fbf2c33e6ed253f22b46ae220",
    (MISC,"PyInterpreterState_Main"):"876535264f4b635b104387a3c9538f05bf73dcc8c087f3912bdcee17d01b8550",
    ("freestanding_runtime_high_substrate.py","pcc_py_gc_minor_graph_lock"):"e9ad513627885e7b5f052cf08e4fb24c3c264d3b5281f4d7ae196175dec00fc8",
    ("freestanding_runtime_high_substrate.py","pcc_py_gc_minor_graph_unlock"):"7982b49cd6b55ca67fe077ab5613f84103673fc73dc798a7f68ae028c5035f16",
    ("freestanding_thread_kernel_pthread.py","pcc_thread_registered"):"9010784d28c119a1518851a6a5b6a151c6d10ec6fee2731b73eaa1eb6a05239b",
    ("freestanding_thread_kernel_pthread.py","pcc_thread_is_running"):"fb043b3c2262479e1ffddf230802a0e5aca70309b7e153ac89e716a1126fffa8",
}


def translate(root=ROOT):
    root=Path(root)
    for (file,name),wanted in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{name:("function",name)})
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
            raise ValueError("unsupported interpreter publication source: "+name)
    tree=ast.parse((root/MISC).read_text())
    for name in ("pcc_py_gc_minor_graph_lock","pcc_py_gc_minor_graph_unlock"):
        if sum(ast.unparse(n)==f"{name} = extern('{name}', (), c_void)" for n in tree.body)!=1:
            raise ValueError("changed interpreter graph lock binding")
    for declaration in ('define_global_ptr_null("pcc_capi_interpreter_dict")',
                        'define_thread_local_ptr_null("pcc_capi_tstate_interp")'):
        expected=normalized(ast.parse(declaration).body[0])
        if sum(normalized(n)==expected for n in tree.body)!=1:
            raise ValueError("changed interpreter storage declaration")
    uses=[n for n in ast.walk(tree) if isinstance(n,ast.Constant) and n.value=="pcc_capi_interpreter_dict"]
    if len(uses)!=2:
        raise ValueError("unexpected interpreter dictionary slot access")
    return '''"""Locked source publication of one interpreter dictionary.

An initialized dictionary is borrowed from a non-replaced slot.
A fresh candidate is allocated before reacquiring the graph lock.
The first serialized contender transfers its counted owner into
the slot without changing the count. A losing candidate is released
after unlocking. The TLS thread-state word holds a static interpreter
pointer; it does not hold a new managed-object credit.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool
from pcc.proof.prelude import Maybe,Nothing,Just
from pcc.proof.memory import Memory,Global,At,Link,put

def selected(slot:Maybe[Nat],candidate:Nat)->Nat:
    match slot:
        case Nothing():return candidate
        case Just(v):return v

def publish(slot:Maybe[Nat],candidate:Nat)->Maybe[Nat]:
    return Just(selected(slot,candidate))

def published_dict(m:Memory,slot:Nat,candidate:Nat)->Memory:
    return put(m,Global(slot),0,Link(At(candidate,0)))
'''


if __name__=="__main__":
    sys.stdout.write(translate())
