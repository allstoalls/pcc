"""The real drain detaches both stack-pair pointers before any owner release.

The returned head is read from the actual pending pair. Resetting the
head and tail cannot change the private records, so all original owner
words and following pointers still name the detached FIFO.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,List,Nil,Cons,Tt,trans,cong
from pcc.proof.memory import Memory,At,Null,Link,Ptr,Done,bind,load_ptr,store,put
from pcc.proof.collector_refinement import reads_ptr,and_false
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,QueueWords,QueueApart,QueueFrame,queue_framed,head
from pcc.proof.gc_deferred_queue_append_empty import link_store
from pcc.proof.deferred_queue_words_source import detach_queue


def detached(m:Memory,p:Nat)->Memory:
    return put(put(m,At(p,0),0,Link(Null())),At(p,0),8,Link(Null()))


def detach_frame(m:Memory,p:Nat,rows:List[QueueRow],apart:QueueApart(p,rows))->QueueFrame(m,detached(m,p),rows):
    match rows:
        case Nil():return Tt()
        case Cons(Row(c,_),rest):return Both(lambda o:trans(put_away(put(m,At(p,0),0,Link(Null())),p,8,Link(Null()),c,o,
            rewrite(apart.left,and_false(o==8))),put_away(m,p,0,Link(Null()),c,o,rewrite(apart.left,and_false(o==0)))),
            detach_frame(m,p,rest,apart.right))


def actual_detach(m:Memory,p:Nat,rows:List[QueueRow],tail:Ptr,queue:QueueWords[m,rows],apart:QueueApart(p,rows),
        first:Eq[m.heap(p)(0),Link(head(rows))],last:Eq[m.heap(p)(8),Link(tail)])->And[
            Eq[detach_queue(m,At(p,0)),Done(detached(m,p),head(rows))],
            And[QueueWords[detached(m,p),rows],And[Eq[detached(m,p).heap(p)(0),Link(Null())],Eq[detached(m,p).heap(p)(8),Link(Null())]]]]:
    one=put(m,At(p,0),0,Link(Null()))
    last_word=trans(put_away(m,p,0,Link(Null()),p,8,Refl()),last)
    first_store=link_store(m,p,0,head(rows),Null(),first)
    last_store=link_store(one,p,8,tail,Null(),last_word)
    end=trans(cong(lambda read:bind(read,lambda image:lambda h:bind(store(image,At(p,0),0,Link(Null())),lambda image:lambda _:
        bind(store(image,At(p,0),8,Link(Null())),lambda image:lambda _:Done(image,h)))),reads_ptr(m,At(p,0),0,head(rows),first)),
        trans(cong(lambda out:bind(out,lambda image:lambda _:bind(store(image,At(p,0),8,Link(Null())),lambda image:lambda _:Done(image,head(rows)))),first_store),
            cong(lambda out:bind(out,lambda image:lambda _:Done(image,head(rows))),last_store)))
    return Both(end,Both(queue_framed(m,detached(m,p),rows,queue,detach_frame(m,p,rows,apart)),Both(
        trans(put_away(one,p,8,Link(Null()),p,0,Refl()),put_here(m,p,0,Link(Null()))),put_here(one,p,8,Link(Null())))))
