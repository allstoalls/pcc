"""The same physical queue read identifies the checked release target.

Following is saved before user code: the source consumes the second
word of that exact pair, not a separately chosen object identity.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.prelude import Eq,List,Cons,Tt,Both,And,cong,trans
from pcc.proof.memory import Memory,At,Ptr,Out,Done,bind,release,load_ptr
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,QueueWords,queue_read,head
from pcc.proof.prelude import Unit


def release_pair(image:Memory,pair:And[Ptr,Ptr])->Out[Unit]:
    return release(image,pair.right)


def read_release(m:Memory,cell:Nat)->Out[Unit]:
    return bind(bind(load_ptr(m,At(cell,0),0),lambda image:lambda next:bind(load_ptr(image,At(cell,0),8),
        lambda end:lambda obj:Done(end,Both(next,obj)))),lambda image:lambda pair:release_pair(image,pair))


def actual_read_release(m:Memory,cell:Nat,u:Nat,rest:List[QueueRow],queue:QueueWords[m,Cons(Row(cell,u),rest)],end:Memory,
        cut:Eq[release(m,At(u,0)),Done(end,Tt())])->Eq[read_release(m,cell),Done(end,Tt())]:
    return trans(cong(lambda out:bind(out,lambda image:lambda pair:release_pair(image,pair)),queue_read(m,cell,u,rest,queue)),cut)
