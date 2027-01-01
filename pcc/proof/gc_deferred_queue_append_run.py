"""Compose actual FIFO allocation and publication source effects explicitly.

The two record writes, actual old-tail read, linked tail and allocation
pointer are connected by the source bind continuations. Explicit
congruence avoids inferring a continuation specialized to the concrete
pointer or to a single memory word.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg
from pcc.proof.prelude import Eq,Unit,Tt,cong,trans
from pcc.proof.memory import Memory,World,Ptr,At,Null,Link,Out,Done,Fault,is_null,malloc,store,load_ptr,bind
from pcc.proof.deferred_queue_words_source import append_record,write_record,link_tail


def actual_link(m:Memory,pending:Ptr,cell:Ptr,tail:Ptr,mid:Memory,after:Memory,
        first:Eq[store(m,pending,0,Link(cell)) if is_null(tail) else store(m,tail,0,Link(cell)),Done(mid,Tt())],
        second:Eq[store(mid,pending,8,Link(cell)),Done(after,Tt())])->Eq[link_tail(m,pending,cell,tail),Done(after,Tt())]:
    return trans(cong(lambda result:bind(result,lambda image:lambda _:store(image,pending,8,Link(cell))),first),second)


def actual_record(m:Memory,pending:Ptr,cell:Ptr,owner:Ptr,one:Memory,two:Memory,tail:Ptr,after:Memory,
        first:Eq[store(m,cell,0,Link(Null())),Done(one,Tt())],second:Eq[store(one,cell,8,Link(owner)),Done(two,Tt())],
        read:Eq[load_ptr(two,pending,8),Done(two,tail)],linked:Eq[link_tail(two,pending,cell,tail),Done(after,Tt())])->Eq[
            write_record(m,pending,cell,owner),Done(after,Tt())]:
    read_link=trans(cong(lambda result:bind(result,lambda image:lambda t:link_tail(image,pending,cell,t)),read),linked)
    second_end=trans(cong(lambda result:bind(result,lambda image:lambda _:
        bind(load_ptr(image,pending,8),lambda image:lambda t:link_tail(image,pending,cell,t))),second),read_link)
    return trans(cong(lambda result:bind(result,lambda image:lambda _:
        bind(store(image,cell,8,Link(owner)),lambda image:lambda _:
            bind(load_ptr(image,pending,8),lambda image:lambda t:link_tail(image,pending,cell,t)))),first),second_end)


def actual_append(w:World,m:Memory,pending:Ptr,owner:Ptr,raw:Memory,cell:Nat,after:Memory,
        allocated:Eq[malloc(w,m,nonneg(16)),Done(raw,At(cell,0))],written:Eq[write_record(raw,pending,At(cell,0),owner),Done(after,Tt())])->Eq[
            append_record(w,m,pending,owner),Done(after,Tt())]:
    return trans(cong(lambda result:bind(result,lambda image:lambda q:Fault() if is_null(q) else write_record(image,pending,q,owner)),allocated),written)
