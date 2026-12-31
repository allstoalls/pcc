"""Exact source projection for final positive-export admission.

The atomic acquire's read projection is only valid under the stable stopped
epoch; this does not define the C lease list as the complete root census.
"""
from pathlib import Path
import ast
import sys
from pcc.proof import extract
from pcc.proof import extract_memoryview_retirement as retirement

ROOT=retirement.ROOT
HEADER='''"""Production positive-export admission loop (stopped-world acquire projection)."""
from __future__ import annotations
from pcc.proof.memory import (
    Bits,Count,Done,Flags,Global,Link,Memory,Null,Out,Ptr,State,Unfinished,World,
    bind,flags_and,flags_not,flags_or,flags_zero,is_null,item,load_i32,load_ptr,load_i64,load_number,store,
)
from pcc.proof.prelude import Tt,Unit
from pcc.proof.runtime import Int,Nat,Fn,nonneg
from pcc.proof.collector_source import pcc_gc_cycle_mark_reachable


'''

def translate(root=ROOT):
    root=Path(root)
    retirement.translate(root)
    module=extract.collector_module()
    fn=module.parse(str(root/"py_memoryview_runtime.py"))["pcc_memoryview_gc_has_exports"]
    found=0
    for node in ast.walk(fn):
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=="atomic_load_i64":
            if len(node.args)!=3 or ast.literal_eval(node.args[2])!="acquire":
                raise ValueError("wrong export-count acquire")
            node.func.id="load_i64"
            node.args=node.args[:2]
            found+=1
    if found!=1:
        raise ValueError("wrong export-count acquire census")
    extract.Function(module,fn).write()
    module.functions["pcc_gc_cycle_mark_reachable"]=(("Ptr",),"Unit",True)
    path=str(root/"freestanding_gc_cycle_collector.py")
    module.read(path,("_retain_exported_views",))
    # The separate one-row term is the exact loop body excluding only the
    # index advance. The proof must show it fits the generated loop.
    fn=module.parse(path)["_retain_exported_views"]
    loops=[stmt for stmt in fn.body if isinstance(stmt,ast.While)]
    if len(loops)!=1 or ast.unparse(loops[0].body[-1])!="i = i + 1":
        raise ValueError("wrong export admission loop")
    row=ast.parse("def retain_exported_row(unreachable, result: i64, i: i64) -> i64:\n    return result").body[0]
    row.body=loops[0].body[:-1]+row.body
    extract.Function(module,row).write()
    text=module.lines[-1]
    needle="lambda m: lambda result: Done(m, result)"
    before,hit,suffix=text.rpartition(needle)
    if not hit or suffix.strip()!="))))":
        raise ValueError("wrong final row continuation")
    continuation=(before+ "lambda m: lambda result: finish(m)(result)"+suffix)
    continuation=continuation.replace("def retain_exported_row(", "def retain_exported_row_then(", 1)
    continuation=continuation.replace("i: Int) -> Out[Int]:", "i: Int, finish: Fn[Memory,Int,Out[Int]]) -> Out[Int]:", 1)
    return HEADER+"\n\n".join([*module.lines,continuation])

if __name__=="__main__":
    sys.stdout.write(translate())
