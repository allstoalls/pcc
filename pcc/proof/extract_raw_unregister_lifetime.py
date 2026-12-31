"""Select the raw terminal unregister/release cut from production source."""
import ast
import hashlib
from pathlib import Path
from pcc.proof import extract, extract_managed_pointer_remove
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT=Path(extract.RUNTIME)
PINS={
    ("py_gc_backend.py","pcc_gc_pointer_unregister"):"2c13d98e3e4565221863c7dcdae0063a87985095b7089eba1a3f1a98db95ec40",
    ("py_gc_backend.py","pcc_gc_free_object_memory"):"3f6083c88347ecb6904d72ab753dad06646ef831cd2787329709db6fd774fe89",
    ("py_gc_backend.py","pcc_gc_note_object_freeing"):"bb1e4c132cd9f13580fc04119f1ee54571471ff4933bee6fb5d786c5e302eb54",
    ("freestanding_allocator.py","pcc_gc_granule_object_retire"):"32335ca510e4d1eb535088d9d6bb2302aeb564e288cf007a9e05a4597a4fde68",
    ("freestanding_allocator.py","pcc_free"):"d99788c30c7ccbc52dde0390926d34f248fffd3f2c060219e608df7ab2977cff",
    ("freestanding_gc_index_table.py","pcc_gc_managed_pointer_index_remove"):"cac76227bb095ba09f1010e5e2cc7e07a2798bd9d24dbd50ec09bb7f19e6ae34",
}

def translate(root=ROOT):
    root=Path(root)
    for (file,name),digest in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{name:("function",name)})
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
            raise ValueError("changed unregister lifetime boundary: "+name)
    tree=ast.parse((root/"py_gc_backend.py").read_text())
    unregister=function(tree,"pcc_gc_pointer_unregister")
    tail=ast.parse("""_object_graph_lock()
result: int = pcc_gc_managed_pointer_index_remove(o)
_object_graph_unlock()
return result
""").body
    if [normalized(n) for n in unregister.body[-4:]] != [normalized(n) for n in tail]:
        raise ValueError("changed locked raw unregister")
    release=function(tree,"pcc_gc_free_object_memory")
    tail=ast.parse("""if pcc_gc_pointer_unregister(o) < 0:
    return
free(o)
""").body
    if [normalized(n) for n in release.body[-2:]] != [normalized(n) for n in tail]:
        raise ValueError("changed terminal release guard")
    if extract_managed_pointer_remove.translate(root/"freestanding_gc_index_table.py") != Path(extract.__file__).with_name("managed_pointer_remove_source.py").read_text():
        raise ValueError("changed managed pointer removal projection")
    return '''"""Raw terminal release cut, generated from production source.

Scope: the ordinary raw unregister tail and the final guarded free in
pcc_gc_free_object_memory. The earlier managed, owner and lease checks
and the same identity across lock changes are premises, not silently
collapsed into successful registration. A negative result retains storage.
"""
from __future__ import annotations
from pcc.proof.runtime import Int, nonneg
from pcc.proof.prelude import Tt, Unit
from pcc.proof.memory import Memory, Ptr, Out, Done, free

def admitted_release(m: Memory, obj: Ptr, unregister: Int) -> Out[Unit]:
    return Done(m,Tt()) if unregister < nonneg(0) else free(m,obj)
'''

if __name__=="__main__":
    Path(__file__).with_name("raw_unregister_lifetime_source.py").write_text(translate())
