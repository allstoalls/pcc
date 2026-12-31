"""Translate the actual scalar preparation and its storage dispatch.

The epoch's sign is supplied by the stopped-world admission proof. The
subclass payload lookup remains an explicit, side-effect-free source-call
witness; all surrounding tag tests, export count tests and writes are real
translated code.
"""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof import extract_memoryview_retirement as retirement
from pcc.proof.extract_root_transfer import normalized
from pcc.proof.extract_primary_side_index import function
ROOT=retirement.ROOT
HEADER='''"""Actual scalar memoryview preparation and storage dispatch."""
from __future__ import annotations
from pcc.proof.memory import (
    Count,Done,Fault,Link,Memory,Null,Out,Ptr,World,bind,is_null,is_tagged,item,
    load_i64,load_number,load_ptr,store,
)
from pcc.proof.prelude import Tt,Unit
from pcc.proof.runtime import Int,Fn,nonneg
from pcc.proof.positive_export_admission_source import pcc_memoryview_gc_has_exports


'''
PINS={
    ("py_obj.py","pcc_gc_load_ptr"):"b1761e545ba93cce39b8bf47cf1234fd5cbf8e67521da42678adbb16fb40ad27",
    ("py_memoryview_runtime.py","_tag"):"cb2175ea6587b37af0e64c7d1d0d8d6a0099c2d9a43145bf677b87293083c759",
    ("py_class.py","_instance_storage_slot_count"):"b3ac224b09ee9c0b05882d7ff613652276313b86cd2c92191e7c9f49e854f5aa",
}

def translate(root=ROOT):
    root=Path(root)
    retirement.translate(root)
    for (file,name),digest in PINS.items():
        tree=ast.parse((root/file).read_text())
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
            raise ValueError("unsupported scalar preparation dependency: "+name)
    module=extract.collector_module()
    module.functions["py_bytearray_payload"]=(("Ptr",),"Ptr",False)
    module.functions["pcc_thread_world_stop_epoch_held"]=((),"Int",False)
    module.functions["pcc_memoryview_gc_has_exports"]=(("Ptr",),"Int",False)
    module.read(str(root/"py_memoryview_runtime.py"),("_tag","_export_storage","pcc_memoryview_gc_prepare_clear"))
    tag,storage,prepare=module.lines
    if storage.count("py_bytearray_payload(w, m, base)")!=1:
        raise ValueError("changed scalar storage resolution")
    storage=storage.replace("base: Ptr) -> Out[Ptr]:","base: Ptr, payload: Fn[Memory,Ptr,Out[Ptr]]) -> Out[Ptr]:",1)
    storage=storage.replace("py_bytearray_payload(w, m, base)","payload(m)(base)")
    if prepare.count("pcc_thread_world_stop_epoch_held(w, m)")!=1 or prepare.count("export_storage(w, m, base)")!=1:
        raise ValueError("changed scalar admission or storage call")
    prepare=prepare.replace("view: Ptr) -> Out[Unit]:","view: Ptr, epoch: Int, payload: Fn[Memory,Ptr,Out[Ptr]]) -> Out[Unit]:",1)
    prepare=prepare.replace("pcc_thread_world_stop_epoch_held(w, m)","Done(m, epoch)")
    prepare=prepare.replace("export_storage(w, m, base)","export_storage(w, m, base, payload)")
    return HEADER+"\n\n".join([tag,storage,prepare])

if __name__=="__main__":
    sys.stdout.write(translate())
