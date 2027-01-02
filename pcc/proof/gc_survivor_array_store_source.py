"""Selected actual _collect survivor row store (not the whole loop).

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
