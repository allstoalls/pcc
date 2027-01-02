"""Exact stopped actual weak candidate query, including index owner and flag."""
from pathlib import Path
import ast
from pcc.proof import extract,extract_late_weakref
from pcc.proof.extract_root_transfer import validate_bindings

ROOT=Path(extract.RUNTIME)


def translate(root=ROOT):
    root=Path(root)
    # Existing exact gate checks weak-candidate body, ABI and bit constant,
    # including the actual source caller and target-store layout.
    extract_late_weakref.translate(root/'py_weakref.py',root/'freestanding_gc_cycle_collector.py')
    tree=ast.parse((root/'freestanding_gc_cycle_collector.py').read_text())
    validate_bindings(tree,{'atomic_load_i32':('pcc.unsafe','atomic_load_i32')})
    return SOURCE


SOURCE='''"""Actual stopped weak-candidate query before the target clear.

`collecting` denotes the actual global_addr("py_gc_collecting") in this
memory image. Under stopped-world admission its atomic acquire read is a
stable numeric word. The primary query is the world's actual node lookup;
null/tagged, collecting=0, absent index, mismatched physical node owner
all return 0. Only the exact node's weak-candidate bit (16) returns 1.
"""
from __future__ import annotations
from pcc.proof.runtime import Int,nonneg
from pcc.proof.memory import World,Memory,Ptr,Out,Done,bind,is_null,is_tagged,same_ptr,load_number,load_ptr,load_i32,flags_and,flags_zero,Bits


def weak_candidate_query(w:World,m:Memory,collecting:Ptr,obj:Ptr)->Out[Int]:
    return Done(m,nonneg(0)) if is_null(obj) or is_tagged(obj) else bind(load_number(m,collecting,0),lambda image:lambda active:
        Done(image,nonneg(0)) if active==nonneg(0) else bind(Done(image,w.node_of(obj)),lambda image:lambda node:
            Done(image,nonneg(0)) if is_null(node) else bind(load_ptr(image,node,0),lambda image:lambda owner:
                Done(image,nonneg(0)) if not same_ptr(owner,obj) else bind(load_i32(image,node,16),lambda image:lambda flags:
                    Done(image,nonneg(0) if flags_zero(flags_and(flags,Bits(False,False,False,False,True,False,False))) else nonneg(1))))))
'''


if __name__=='__main__':print(translate(),end='')
