"""Roster of actual Python runtime registry mutation sites.

This is a coverage guard, not a theorem that each site's ownership is
already admitted. C ABI entry calls and compiler-generated literal calls
need their own environment/ownership contracts.
"""
from collections import Counter
import ast
from pathlib import Path
from pcc.proof import extract

ROOT = Path(extract.RUNTIME)
NAMES = frozenset(("pcc_gc_pointer_register", "pcc_gc_pointer_unregister",
                   "pcc_gc_managed_pointer_index_insert", "pcc_gc_managed_pointer_index_remove",
                   "pcc_gc_pointer_register_raw_into_root"))

# Count repeated syntactic call sites, including the two branches of
# pcc_gc_pointer_unregister and pcc_gc_free_object_memory.
EXPECTED = (
    ("freestanding_ascii_chars.py","image_at","pcc_gc_pointer_register",1),
    ("py_capi_core_runtime.py","pcc_capi_publish_static_header","pcc_gc_pointer_register",1),
    ("py_capi_memory_runtime.py","PyObject_Free","pcc_gc_pointer_unregister",1),
    ("py_capi_object_attr_runtime.py","PyObject_Init","pcc_gc_pointer_register",1),
    ("py_capi_object_attr_runtime.py","PyObject_InitVar","pcc_gc_pointer_register",1),
    ("py_capi_type_runtime.py","PyType_Ready","pcc_gc_pointer_register",1),
    ("py_capi_type_runtime.py","PyType_Ready","pcc_gc_pointer_unregister",1),
    ("py_counted_objects.py","pcc_rt_object_alloc","pcc_gc_pointer_register",1),
    # A large mapping only; _end gives it to pcc_gc_free_object_memory, which unregisters it.
    ("py_deferred_counts.py","pcc_rt_deferred_alloc","pcc_gc_pointer_register",1),
    ("py_file.py","_std_stream_new","pcc_gc_pointer_register",1),
    ("py_file_layers.py","_new_lower","pcc_gc_pointer_register",1),
    ("py_gc_backend.py","pcc_gc_pointer_register","pcc_gc_managed_pointer_index_insert",1),
    ("py_gc_backend.py","pcc_gc_pointer_register_raw_into_root","pcc_gc_managed_pointer_index_insert",1),
    ("py_gc_backend.py","pcc_gc_pointer_register_static_literal","pcc_gc_pointer_register",1),
    ("py_gc_backend.py","pcc_gc_pointer_unregister","pcc_gc_managed_pointer_index_remove",2),
    ("py_gc_backend.py","pcc_gc_free_object_memory","pcc_gc_pointer_unregister",2),
    ("py_gc_backend.py","pcc_gc_note_object_freeing","pcc_gc_managed_pointer_index_insert",1),
    ("py_int_core.py","_publish_heap_bigint","pcc_gc_pointer_register",1),
    ("py_obj.py","pcc_gc_alloc","pcc_gc_pointer_register",1),
    ("py_obj.py","pcc_gc_described_alloc_into_root","pcc_gc_pointer_register_raw_into_root",1),
    ("py_substrate.py","py_subs_object_root","pcc_gc_pointer_register",1),
)

def mutation_sites(root=ROOT,overrides=None):
    root=Path(root)
    counts=Counter()
    overrides={} if overrides is None else overrides
    for file in sorted(root.glob("*.py")):
        tree=ast.parse(overrides.get(file.name,file.read_text()))
        aliases={name:name for name in NAMES}
        for entry in tree.body:
            if isinstance(entry,ast.Assign) and len(entry.targets)==1 and isinstance(entry.targets[0],ast.Name):
                value=entry.value
                if (isinstance(value,ast.Call) and isinstance(value.func,ast.Name)
                        and value.func.id=="extern" and value.args
                        and isinstance(value.args[0],ast.Constant) and value.args[0].value in NAMES):
                    aliases[entry.targets[0].id]=value.args[0].value
            if isinstance(entry,ast.ImportFrom):
                for item in entry.names:
                    if item.name in NAMES:
                        aliases[item.asname or item.name]=item.name
        # Count a nested function under its enclosing top-level definition;
        # an unexpected module-level mutation is a distinct roster entry.
        for top in tree.body:
            name=top.name if isinstance(top,(ast.FunctionDef,ast.AsyncFunctionDef)) else "<module>"
            for node in ast.walk(top):
                if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in aliases:
                    counts[(file.name,name,aliases[node.func.id])]+=1
    return tuple(sorted((*key,count) for key,count in counts.items()))

def verify_roster(root=ROOT,overrides=None):
    current=mutation_sites(root,overrides)
    wanted=tuple(sorted(EXPECTED))
    if current!=wanted:
        raise ValueError("changed managed registry mutation roster: "+
            str((set(current)-set(wanted),set(wanted)-set(current))))
    return current
