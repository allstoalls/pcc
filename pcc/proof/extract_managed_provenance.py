"""Exact stable stopped-snapshot provenance decision control flow.

The actual per-source reads and graph lock boundaries become explicit
snapshot inputs. This does not model concurrent negative probes as exact.
"""
from pathlib import Path
import ast,hashlib,sys
from pcc.proof import extract
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof.extract_primary_side_index import function
ROOT=Path(extract.RUNTIME)
PINS={
 ("py_gc_backend.py","_pointer_is_managed_no_lock"):"14bc75dd7427491b82926098db19afcc335bbf1c6984ec14d19d9d79d9081936",
 ("py_gc_backend.py","pcc_gc_pointer_is_managed"):"84edd2d1fe3dddf42dac0e443d3394c1694279e4c343d426b9264685c90f27f7",
 ("freestanding_allocator.py","pcc_gc_granule_is_object_start"):"46e46dfb9939f634b43700fc4aa81ff7011985efef88d66c474258358a4fee50",
 ("freestanding_allocator.py","_granule_object_start_uncached"):"9a7a483a7ea63658fe3309835ce86f7cbdbcfd77b9183b145e849216fb6cdf3d",
 ("freestanding_gc_index_table.py","pcc_gc_object_index_seen"):"ddeef7110c02fb736fcbe6657b37e8b51c6da062588d4aeba71c38ba19584780",
 ("freestanding_gc_index_table.py","pcc_gc_managed_pointer_index_seen"):"0b614b50848743b619266eec2f8fec8b016debfaf8033cf6f049e9276f07611c",
 ("freestanding_gc_index_table.py","pcc_gc_managed_pointer_index_contains"):"45dc931a2988378a0e89428a6973b6de66158f576b95b62d05c0b09c63faaed6",
 ("freestanding_gc_index_table.py","pcc_gc_object_index_find"):"0630af3a77413292aeb9051d761f736c56b99b8ce959ec5245d623599b5a94e8",
 ("py_capi_type_runtime.py","pcc_capi_is_type_object_value"):"8c18241ef25d80cb411c4bfe31371e96dfe9bddfc4abfd68df04453a259aa9d6",
 ("py_capi_type_runtime.py","_is_type_object"):"e97d123b7a35bc2b36d4dec32bfcc7d46d3fc57d157892d0fa6ffbc79edee6d5",
 ("freestanding_gc_index_table.py","_object_index_find_once"):"7de52468d1b946a5894d94e70b3e0bcdbc66817551cd4ebde918dce13c1686c8",
 ("freestanding_gc_index_table.py","_object_index_record_find"):"cc17e682228827372e79ece01505157d3f6131de5daf41c01e71c4da622b8871",
 ("freestanding_gc_index_table.py","pcc_gc_index_py_find_published"):"f91a4298286ad39af99793076acebe0353be1378b46eac884152beb863dd8fa3",
 ("freestanding_gc_index_table.py","pcc_gc_index_py_find_slot"):"7c66abeaaff3efaf4004aba5d77db7fa2e8b47b3c6f12ed4b2f11454b713d7ef",
 ("freestanding_gc_index_table.py","_managed_pointer_find_slot"):"44004efda6825599898d9d3f3974c45a3b8ee5ae92563ec8dcd0a718878b8292",
 ("freestanding_gc_index_table.py","pcc_gc_index_py_seen"):"944373cb7088d74cec68f18878d2806e6933817cebb7f83a815aec06acb31d8e",
}
HEADER='''"""Actual managed-pointer query, specialized to a stable read snapshot.

Each value is the actual result/identity of its named source read. Lock
acquire/release is projected only as a heap frame in this stopped query.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.memory import Done,Memory,Out,Ptr,World,bind,is_null,is_tagged,same_ptr
from pcc.proof.prelude import Tt
from pcc.proof.runtime import Data,Int,nonneg

class Provenance(Data):pass

@dataclass(frozen=True)
class Snapshot(Provenance):
    none:Ptr
    not_implemented:Ptr
    ellipsis:Ptr
    empty_tuple:Ptr
    yes:Ptr
    no:Ptr
    granule:Int
    object_seen:Int
    managed_seen:Int
    managed_contains:Int
    object_found:Ptr
    type_value:Int


'''

def translate(root=ROOT):
    root=Path(root)
    for (file,name),digest in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{name:("function",name)})
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
            raise ValueError("unsupported provenance source: "+name)
    module=extract.collector_module()
    kinds={"pcc_gc_granule_is_object_start":"Int","pcc_gc_managed_pointer_index_contains":"Int",
        "pcc_gc_object_index_find":"Ptr","pcc_capi_is_type_object_value":"Int",
        "pcc_gc_object_index_seen":"Int","pcc_gc_managed_pointer_index_seen":"Int"}
    for name,result in kinds.items():module.functions[name]=(("Ptr",),result,False)
    for name in ("_object_graph_lock","_object_graph_unlock"):
        module.functions[name]=((),"Unit",False)
    module.read(str(root/"py_gc_backend.py"),("_pointer_is_managed_no_lock","pcc_gc_pointer_is_managed"))
    if module.globals!={"py_None":0,"py_NotImplemented":1,"py_Ellipsis":2,"pcc_empty_tuple_storage":3,
            "unused_word":4,"py_True":5,"py_False":6}:
        raise ValueError("changed singleton source roster")
    reads={"pcc_gc_granule_is_object_start":"granule","pcc_gc_object_index_seen":"object_seen",
        "pcc_gc_managed_pointer_index_seen":"managed_seen","pcc_gc_managed_pointer_index_contains":"managed_contains",
        "pcc_gc_object_index_find":"object_found","pcc_capi_is_type_object_value":"type_value"}
    singletons={0:"none",1:"not_implemented",2:"ellipsis",5:"yes",6:"no"}
    result=[]
    for text in module.lines:
        text=text.replace("o: Ptr) -> Out[Int]:","o: Ptr, snap: Provenance) -> Out[Int]:",1)
        for n,name in singletons.items():text=text.replace(f"load_ptr(m, Global({n}), 0)",f"Done(m, snap.{name})")
        text=text.replace("Global(3)","snap.empty_tuple")
        for call,field in reads.items():text=text.replace(f"{call}(w, m, o)",f"Done(m, snap.{field})")
        text=text.replace("_object_graph_lock(w, m)","Done(m, Tt())").replace("_object_graph_unlock(w, m)","Done(m, Tt())")
        text=text.replace("pointer_is_managed_no_lock(w, m, o)","pointer_is_managed_no_lock(w, m, o, snap)")
        result.append(text)
    return HEADER+"\n\n".join(result)

if __name__=="__main__":
    sys.stdout.write(translate())
