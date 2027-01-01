"""A pending survivor suffix is framed across a callback, row by row.

The real tail reads one pointer, calls its release (which may run user
code), and only then reads the next pointer. A complete block frame
therefore transports the *remaining* Named proof, not a frozen heap or
an assertion about already released identities. The physical-history
specialization supplies this frame from the admitted events.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Pi,suc
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,trans
from pcc.proof.memory import Memory,Cell
from pcc.proof.collector_free import Named,NamedEnd,NamedNext


def suffix_frame(before:Memory,after:Memory,b:Nat,start:Nat,i:Nat,rows:List[Nat],
        named:Named[before,b,start,i,rows],
        frame:Pi[Nat,lambda o:Eq[after.heap(b)(o),before.heap(b)(o)]])->Named[after,b,start,i,rows]:
    match rows,named:
        case Nil(),NamedEnd():return NamedEnd()
        case Cons(_,rest),NamedNext(word,more):
            return NamedNext(trans(frame(start+i*8),word),suffix_frame(before,after,b,start,suc(i),rest,more,frame))
