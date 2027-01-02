"""The actual post-clear survivor allocation yields its own raw capacity.

No assumption that the physical bag already exists in Ready is used.
The allocator's fresh identity is `m.next` at this exact cut, after any
late FIFO records. Successful count+1 capacity supplies every pointer
word. Fresh Gone versus actual managed Count/raw Link forces separation
from their word-zero identities and derives the exact old queue frame.
The raw allocation changes no existing counted owner. A logical source
projection may reserve the eventual symbolic bag earlier; the physical
allocation identity and subsequent actual row stores remain to connect.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Pi,Fn,Type,nonneg,linear,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Tt,Inl,Inr,trans,sym,cong
from pcc.proof.memory import Memory,World,At,Raw,Gone,Link,Count,Ptr,Done
from pcc.proof.collector_refinement import look
from pcc.proof.arithmetic import nat_eq_true,nat_eq_refl
from pcc.proof.collector_worklist import usable
from pcc.proof.managed_registry_heap import born_memory
from pcc.proof.gc_survivor_array_allocation_source import allocate_survivors
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,QueueWords,QueueEnd,QueueNext,QueueFrame,head,queue_framed,QueueApart


def bag_bytes(n:Nat)->Nat:return (n+1)*8


def BagRoom(m:Memory,bag:Nat,n:Nat)->Type:return Pi[Nat,lambda i:Fn[Eq[i<n+1,True],Eq[usable(m.heap(bag)(i*8)),True]]]


def signed_size(n:Nat,bounded:Eq[n<=1152921504606846974,True])->Eq[bag_bytes(n)<9223372036854775808,True]:return linear(bounded)


def actual_survivor_alloc(w:World,m:Memory,n:Nat,bounded:Eq[n<=1152921504606846974,True],success:Eq[w.room(m.next),True])->Eq[
        allocate_survivors(w,m,n),Done(born_memory(m,bag_bytes(n)),At(m.next,0))]:
    return rewrite(success,Refl())


def new_bag_raw(m:Memory,n:Nat,i:Nat,within:Eq[i<n+1,True])->Eq[born_memory(m,bag_bytes(n)).heap(m.next)(i*8),Raw()]:
    bound:Eq[i*8+8<=bag_bytes(n),True]=linear(within)
    return rewrite(nat_eq_refl(m.next),rewrite(bound,Refl()))


def new_bag_room(m:Memory,n:Nat)->BagRoom(born_memory(m,bag_bytes(n)),m.next,n):return lambda i:lambda within:cong(usable,new_bag_raw(m,n,i,within))


def old_word_frame(m:Memory,n:Nat,b:Nat,o:Nat,apart:Eq[b==m.next,False])->Eq[born_memory(m,bag_bytes(n)).heap(b)(o),m.heap(b)(o)]:return rewrite(apart,Refl())


def count_not_fresh(m:Memory,b:Nat,c:Int,fresh:Eq[m.heap(m.next)(0),Gone()],word:Eq[m.heap(b)(0),Count(c)])->Eq[b==m.next,False]:
    match look(b==m.next):
        case Inr(no):return no
        case Inl(yes):
            match nat_eq_true(b,m.next,yes):
                case Refl():
                    clash:Eq[Gone(),Count(c)]=trans(sym(fresh),word)
                    return impossible(clash)


def link_not_fresh(m:Memory,b:Nat,p:Ptr,fresh:Eq[m.heap(m.next)(0),Gone()],word:Eq[m.heap(b)(0),Link(p)])->Eq[b==m.next,False]:
    match look(b==m.next):
        case Inr(no):return no
        case Inl(yes):
            match nat_eq_true(b,m.next,yes):
                case Refl():
                    clash:Eq[Gone(),Link(p)]=trans(sym(fresh),word)
                    return impossible(clash)


def bag_count_frame(m:Memory,n:Nat,b:Nat,c:Int,fresh:Eq[m.heap(m.next)(0),Gone()],word:Eq[m.heap(b)(0),Count(c)])->Eq[
        born_memory(m,bag_bytes(n)).heap(b)(0),Count(c)]:return trans(old_word_frame(m,n,b,0,count_not_fresh(m,b,c,fresh,word)),word)


def allocation_queue_frame(m:Memory,n:Nat,rows:List[QueueRow],fresh:Eq[m.heap(m.next)(0),Gone()],words:QueueWords[m,rows])->QueueFrame(m,born_memory(m,bag_bytes(n)),rows):
    match rows,words:
        case Nil(),QueueEnd():return Tt()
        case Cons(Row(cell,_),rest),QueueNext(following,_,more):
            apart=link_not_fresh(m,cell,head(rest),fresh,following)
            return Both(lambda o:old_word_frame(m,n,cell,o,apart),allocation_queue_frame(m,n,rest,fresh,more))


def actual_alloc_preserves_queue(w:World,m:Memory,n:Nat,p:Nat,tail:Ptr,rows:List[QueueRow],fresh:Eq[m.heap(m.next)(0),Gone()],
        success:Eq[w.room(m.next),True],bounded:Eq[n<=1152921504606846974,True],
        first:Eq[m.heap(p)(0),Link(head(rows))],last:Eq[m.heap(p)(8),Link(tail)],queue:QueueWords[m,rows])->And[
            Eq[allocate_survivors(w,m,n),Done(born_memory(m,bag_bytes(n)),At(m.next,0))],And[BagRoom(born_memory(m,bag_bytes(n)),m.next,n),
            And[Eq[born_memory(m,bag_bytes(n)).heap(p)(0),Link(head(rows))],And[Eq[born_memory(m,bag_bytes(n)).heap(p)(8),Link(tail)],
                QueueWords[born_memory(m,bag_bytes(n)),rows]]]]]:
    apart=link_not_fresh(m,p,head(rows),fresh,first)
    return Both(actual_survivor_alloc(w,m,n,bounded,success),Both(new_bag_room(m,n),Both(
        trans(old_word_frame(m,n,p,0,apart),first),Both(trans(old_word_frame(m,n,p,8,apart),last),
            queue_framed(m,born_memory(m,bag_bytes(n)),rows,queue,allocation_queue_frame(m,n,rows,fresh,queue))))))
