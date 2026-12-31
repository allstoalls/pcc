"""Translate exactly the final view preparation branch and physical row loop.
The scalar call is made an explicit continuation awaiting the resolved-storage
implementation proof; it is not silently replaced with a no-op.
"""
from pathlib import Path
import sys
import ast
from pcc.proof import extract_memoryview_retirement as retirement
from pcc.proof import extract
ROOT=retirement.ROOT
HEADER='''"""Actual final memoryview preparation control flow with scalar call interface."""
from __future__ import annotations
from pcc.proof.memory import (
    Bits,Done,Memory,Out,Ptr,Unfinished,World,bind,flags_and,flags_zero,is_null,item,
    load_ptr,load_i32,load_number,
)
from pcc.proof.prelude import Tt,Unit
from pcc.proof.runtime import Nat,Int,Fn,nonneg
from pcc.proof.positive_export_admission_source import retain_exported_views
from pcc.proof.raw_weak_rearm_source import rearm_raw_weak_candidates


'''

def translate(root=ROOT):
    root=Path(root)
    retirement.translate(root)
    module=extract.collector_module()
    module.functions["retain_exported_views"]=(("Ptr","Int"),"Int",True)
    module.exported["_retain_exported_views"]="retain_exported_views"
    module.functions["rearm_raw_weak_candidates"]=(("Ptr","Int"),"Unit",True)
    module.exported["_rearm_raw_weak_candidates"]="rearm_raw_weak_candidates"
    module.functions["pcc_memoryview_gc_prepare_clear"]=(("Ptr",),"Unit",False)
    module.read(str(root/"freestanding_gc_cycle_collector.py"),("_prepare_memoryview_exports",))
    loop,entry=module.lines
    signature=", prepare: Fn[Memory,Ptr,Out[Unit]]) -> Out[Unit]:"
    if loop.count("pcc_memoryview_gc_prepare_clear(w, m, obj)")!=1 or loop.count("prepare_memoryview_exports_loop1(fuel - 1, w, m, unreachable, count, i)")!=1:
        raise ValueError("changed final prepare source call")
    loop=loop.replace("i: Int) -> Out[Unit]:","i: Int"+signature,1)
    loop=loop.replace("pcc_memoryview_gc_prepare_clear(w, m, obj)","prepare(m)(obj)")
    loop=loop.replace("prepare_memoryview_exports_loop1(fuel - 1, w, m, unreachable, count, i)","prepare_memoryview_exports_loop1(fuel - 1, w, m, unreachable, count, i, prepare)")
    if entry.count("prepare_memoryview_exports_loop1(fuel, w, m, unreachable, count, i)")!=1:
        raise ValueError("changed final prepare source loop")
    entry=entry.replace("count: Int) -> Out[Unit]:","count: Int"+signature,1)
    entry=entry.replace("prepare_memoryview_exports_loop1(fuel, w, m, unreachable, count, i)","prepare_memoryview_exports_loop1(fuel, w, m, unreachable, count, i, prepare)")
    fn=module.parse(str(root/"freestanding_gc_cycle_collector.py"))["_prepare_memoryview_exports"]
    loops=[stmt for stmt in fn.body if isinstance(stmt,ast.While)]
    if len(loops)!=1 or ast.unparse(loops[0].body[-1])!="i = i + 1":
        raise ValueError("wrong preparation row loop")
    row=ast.parse("def prepare_memoryview_row(unreachable, i: i64) -> None:\n    return").body[0]
    row.body=loops[0].body[:-1]+row.body
    extract.Function(module,row).write()
    rowtext=module.lines[-1]
    if rowtext.count("pcc_memoryview_gc_prepare_clear(w, m, obj)")!=1:
        raise ValueError("wrong scalar call in row")
    rowtext=rowtext.replace("i: Int) -> Out[Unit]:","i: Int"+signature,1)
    rowtext=rowtext.replace("pcc_memoryview_gc_prepare_clear(w, m, obj)","prepare(m)(obj)")
    before,hit,suffix=rowtext.rpartition("lambda m: lambda _: Done(m, Tt())")
    if not hit:
        raise ValueError("wrong selected-row continuation")
    continuation=(before+"lambda m: lambda _: finish(m)"+suffix)
    continuation=continuation.replace("def prepare_memoryview_row(", "def prepare_memoryview_row_then(", 1)
    continuation=continuation.replace("prepare: Fn[Memory,Ptr,Out[Unit]]) -> Out[Unit]:",
        "prepare: Fn[Memory,Ptr,Out[Unit]], finish: Fn[Memory,Out[Unit]]) -> Out[Unit]:",1)
    return HEADER+"\n\n".join([loop,entry,rowtext,continuation])

if __name__=="__main__":
    sys.stdout.write(translate())
