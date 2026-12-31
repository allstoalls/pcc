"""Translate the physical resource-tail rearm helper, not the inline main loop.

The raw helper always clears the old weak-candidate bit before setting it
for a still-dead current node. The exact source translation is produced by
the project's collector extractor; it is not the inline rearm projection.
"""
from pathlib import Path
import ast
import sys
from pcc.proof import extract
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
FILE="freestanding_gc_cycle_collector.py"
NAME="_rearm_raw_weak_candidates"
HEADER='''"""Exact translation of the resource-tail raw weak-candidate loop."""
from __future__ import annotations
from pcc.proof.memory import (
    Bits,Count,Done,Flags,Global,Link,Memory,Null,Out,Ptr,State,Unfinished,World,
    bind,flags_and,flags_not,flags_or,flags_zero,is_null,item,load_i32,load_ptr,store,
)
from pcc.proof.prelude import Tt,Unit
from pcc.proof.runtime import Int,Nat,nonneg


'''

def translate(root=ROOT):
    path=Path(root)/FILE
    tree=ast.parse(path.read_text())
    validate_bindings(tree,{
        NAME:("function",NAME),
        **{n:("pcc.unsafe",n) for n in ("ptr_is_null","load_ptr","load_i32","store_i32")},
        "c_abi_export":("pcc.extern","c_abi_export"),
        "_COLLECTOR_WEAK_CANDIDATE":("other","_COLLECTOR_WEAK_CANDIDATE"),
        "_SUBSET_REACHABLE":("other","_SUBSET_REACHABLE"),
    })
    for n,value in {"_COLLECTOR_WEAK_CANDIDATE":16,"_SUBSET_REACHABLE":1}.items():
        decl=normalized(ast.parse(f"{n} = {value}").body[0])
        if sum(normalized(x)==decl for x in tree.body)!=1:
            raise ValueError("changed raw rearm ABI: "+n)
    module=extract.collector_module()
    module.read(str(path),(NAME,))
    return HEADER+"\n\n".join(module.lines)

if __name__=="__main__":
    sys.stdout.write(translate())
