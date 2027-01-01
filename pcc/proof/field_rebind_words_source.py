"""The ordinary atomic field swap has three source-observable cuts.

The new counted credit is retained first, before the container lock.
The locked displaced-word read and store transfer the two ownership
locations without changing a header. Unlock can poll. The displaced
credit is returned afterwards, by a successful nonterminal count write
or the ordinary checked/terminal path. These cuts must not be collapsed
into one atomic callback event. Valid layout/slot identity, actual
lock admission and the separate count-write conditions remain premises.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.memory import Memory,At,Link,put

def published_word(m:Memory,b:Nat,o:Nat,new:Nat)->Memory:
    return put(m,At(b,o),0,Link(At(new,0)))
