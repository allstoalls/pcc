"""Exact selected survivor row publication from the current node owner."""
import ast
from pathlib import Path
from pcc.proof import extract_gc_survivor_array_allocation as allocation
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=allocation.ROOT


def translate(root=ROOT):
    root=Path(root)
    allocation.translate(root)
    tree=ast.parse((root/'freestanding_gc_cycle_collector.py').read_text())
    validate_bindings(tree,{'load_ptr':('pcc.unsafe','load_ptr'),'store_ptr':('pcc.unsafe','store_ptr')})
    body=function(tree,'_collect')
    store=normalized(ast.parse('store_ptr(survivors, survivor_count * 8, load_ptr(node, 0))').body[0])
    increment=normalized(ast.parse('survivor_count = survivor_count + 1').body[0])
    branches=[n for n in ast.walk(body) if isinstance(n,ast.If) and n.body and normalized(n.body[0])==store]
    if len(branches)!=1 or normalized(branches[0].body[-1])!=increment:
        raise ValueError('changed survivor row owner/order/index')
    return SOURCE


SOURCE='''"""Selected actual _collect survivor row store (not the whole loop).

The source kept-node branch reloads that node's current object word,
then writes it at survivor_count*8, may mark the index, then increments
survivor_count once. The current valid selected branch and usable raw
array word are premises. No pointer is guessed from the earlier batch.
Metadata/marker actions are separate actual framed operations.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.prelude import Unit
from pcc.proof.memory import Memory,Out,At,Link,bind,load_ptr,store


def store_survivor_node(m:Memory,bag:Nat,index:Nat,node:Nat)->Out[Unit]:
    return bind(load_ptr(m,At(node,0),0),lambda image:lambda owner:store(image,At(bag,0),index*8,Link(owner)))
'''


if __name__=='__main__':print(translate(),end='')
