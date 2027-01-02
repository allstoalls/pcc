"""Source boundary for the canonical immortal module class."""
import ast
import hashlib
import sys
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT=Path(extract.RUNTIME)
PINS={
 "py_compiled_module_runtime.py":{
  "_module_class_publish":"7e381e706d814f0928c17b1edf2ad3791f4802f84b7797d0f38b33ddc1daf5a5",
  "pcc_runtime_module_class":"ca54cbb2c7ff902f014119af7d5d4c101a5fcadc48a29ac1d6ffb3c415da24cd",
 },
 "py_class_create.py":{
  "py_class_new":"8c4fca6285a8316546070f35d3f25a11b63edc4fb536d064a87b6d41a6a9d337", "_class_new_body":"392568ca0d22914e6b9498c78498a11680e2fc9762143c1ae90df48e5e6e3e6d",
  "pcc_class_new_cache_candidate":"7685e76710cf808bbacdb6a443138cfda9875f9adca8a8c48c21cbf9f16b21b8",
  "pcc_class_publish_cache_candidate":"5a4994cb9426982d632b90588e07390df1d2885cdb1ca693e16693ca9506c3d6",
  "_class_construct_finish":"88cf969ecb68b408c0b06f1902bf50a115bef0822bf189b7d701eeab0e3dfae5",
  "_class_list_add":"6b27832a352d22b2f747e5f59417287007f86499a17efae25ecb9041b45a6394",
  "_class_list_remove":"b8c9dc1910dc98f77b5f38a391e7a2c43bb6d6856a83dfd3ba3dbe9f6242dc56",
  "py_class_dealloc":"38f9fef92354b32bee9fff66a6b3f06c86e9ff033a797bb668049c333090c0ec",
 },
 "py_obj.py":{
  "pcc_gc_store_root":"ce5d1fca4d51121bc65c304d8c96f1a16b2d8d8739c4ae449dc26c13cbc876df",
  "py_decref":"51f7a205d81ec3ebca91800cead175b4bb50f75bc4cde0456036b5372c0f9e91",
 },
}
SYMBOL="pcc_runtime_module_class_cache"
READERS={
 "py_capi_type_runtime.py":3,"py_class.py":5,"py_class_special.py":1,
 "py_obj_ops_dispatch.py":3,"py_obj_stubs.py":1,"py_pickle_copy_runtime.py":1,
}

def translate(root=ROOT):
    root=Path(root)
    for file,pins in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{n:("function",n) for n in pins})
        for n,digest in pins.items():
            if hashlib.sha256(normalized(function(tree,n)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported module class cache: "+n)
    want=normalized(ast.parse('int_to_ptr(atomic_load_i64(global_addr("pcc_runtime_module_class_cache"), 0, "acquire"))',mode="eval").body)
    counts={}
    for path in root.glob("*.py"):
        source=path.read_text()
        if SYMBOL not in source:
            continue
        tree=ast.parse(source)
        nodes=[n for n in ast.walk(tree) if isinstance(n,ast.Constant) and n.value==SYMBOL]
        readers=sum(normalized(n)==want for n in ast.walk(tree) if isinstance(n,ast.Call))
        if path.name=="py_compiled_module_runtime.py":
            if len(nodes)!=3 or readers!=1:
                raise ValueError("unexpected module class cache access")
            for text in ('define_global_ptr_null("pcc_runtime_module_class_cache")',
                         'define_global_i32("pcc_module_class_candidate_frame_map", 1)'):
                expected=normalized(ast.parse(text).body[0])
                if sum(normalized(n)==expected for n in tree.body)!=1:
                    raise ValueError("unsupported module class declaration")
        else:
            if readers!=len(nodes):
                raise ValueError("non-acquiring module class reader: "+path.name)
            counts[path.name]=readers
    if counts!=READERS:
        raise ValueError("unexpected module class readers")
    return '''"""Projection for graph-locked release publication of a completed immortal class.

Construction returns one mortal, unlisted, untracked owner. A winner
registers the class and becomes immortal under the graph lock, transfers
its owner to the release-published cache. A losing candidate remains
mortal and releases its frame owner.
Readers acquire the same non-replaced word. These are scoped lifetime
and atomic-operation premises, not a proof of every class operation.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat

def selected(bound:Bool,old:Nat,candidate:Nat)->Nat:
    return old if bound else candidate

def cache_owner(won:Bool)->Nat:
    return 1 if won else 0

def retired_owner(won:Bool)->Nat:
    return 0 if won else 1

def candidate_immortal(won:Bool)->Bool:
    return won

def local_owner_after(won:Bool)->Nat:
    return 0

def published_after(bound:Bool,complete:Bool)->Bool:
    return bound or complete
'''

if __name__=="__main__":
    sys.stdout.write(translate())
