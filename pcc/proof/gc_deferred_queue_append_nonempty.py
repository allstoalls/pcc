"""The successful nonempty enqueue joins the actual last private record.

The tail pointer is physically read from the pending pair and must equal
last_cell of the exact old chain. Raw allocation and initialization are
separated from that chain; the last word is then overwritten with the
new record pointer and the pending tail updated. Existing owners and
order are preserved, while all allocations remain explicit premises.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,And,Both,Tt,trans,cong
from pcc.proof.memory import Memory,World,Ptr,At,Null,Raw,Link,Done,malloc,store,put
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collector_refinement import and_false,reads_ptr,step
from pcc.proof.managed_registry_heap import born_memory
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.gc_refcount_word_agreement import flipped_false
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,QueueWords,QueueNext,QueueEnd,QueueFrame,QueueApart,queue_framed,head
from pcc.proof.gc_deferred_queue_link_tail import append_row,Distinct,last_cell,last_apart,linked,link_queue
from pcc.proof.gc_deferred_queue_append_empty import cell_words,raw_store,link_store
from pcc.proof.deferred_queue_words_source import append_record
from pcc.proof.gc_deferred_queue_append_run import actual_link,actual_record,actual_append


def init_frame(m:Memory,owner:Nat,rows:List[QueueRow],apart:QueueApart(m.next,rows))->QueueFrame(m,cell_words(born_memory(m,16),m.next,owner),rows):
    new=m.next
    match rows:
        case Nil():return Tt()
        case Cons(Row(c,_),rest):
            raw=born_memory(m,16)
            one=put(raw,At(new,0),0,Link(Null()))
            return Both(lambda o:trans(put_away(one,new,8,Link(At(owner,0)),c,o,rewrite(apart.left,and_false(o==8))),
                trans(put_away(raw,new,0,Link(Null()),c,o,rewrite(apart.left,and_false(o==0))),rewrite(apart.left,Refl()))),
                init_frame(m,owner,rest,apart.right))


def tail_null(m:Memory,cell:Nat,u:Nat,rest:List[QueueRow],queue:QueueWords[m,Cons(Row(cell,u),rest)])->Eq[m.heap(last_cell(cell,rest))(0),Link(Null())]:
    match rest,queue:
        case Nil(),QueueNext(next,_,QueueEnd()):return next
        case Cons(Row(next,owner),tail),QueueNext(_,_,more):return tail_null(m,next,owner,tail,more)


def append_apart(p:Nat,rows:List[QueueRow],new:Nat,u:Nat,apart:QueueApart(p,rows),new_apart:Eq[new==p,False])->QueueApart(p,append_row(rows,new,u)):
    match rows:
        case Nil():return Both(new_apart,Tt())
        case Cons(Row(c,owner),rest):return Both(apart.left,append_apart(p,rest,new,u,apart.right,new_apart))


def pair_tail_frame(m:Memory,p:Nat,new:Nat,rows:List[QueueRow],apart:QueueApart(p,rows))->QueueFrame(m,put(m,At(p,0),8,Link(At(new,0))),rows):
    match rows:
        case Nil():return Tt()
        case Cons(Row(c,_),rest):return Both(lambda o:put_away(m,p,8,Link(At(new,0)),c,o,rewrite(apart.left,and_false(o==8))),
            pair_tail_frame(m,p,new,rest,apart.right))


def appended_nonempty(m:Memory,p:Nat,cell:Nat,rest:List[QueueRow],owner:Nat)->Memory:
    return put(linked(cell_words(born_memory(m,16),m.next,owner),cell,rest,m.next),At(p,0),8,Link(At(m.next,0)))


def nonempty_append(w:World,m:Memory,p:Nat,cell:Nat,u:Nat,rest:List[QueueRow],owner:Nat,
        old:QueueWords[m,Cons(Row(cell,u),rest)],distinct:Distinct(Cons(Row(cell,u),rest)),
        fresh:QueueApart(m.next,Cons(Row(cell,u),rest)),pair_apart:QueueApart(p,Cons(Row(cell,u),rest)),
        away:Eq[p==m.next,False],success:Eq[w.room(m.next),True],
        first:Eq[m.heap(p)(0),Link(At(cell,0))],last:Eq[m.heap(p)(8),Link(At(last_cell(cell,rest),0))])->And[
            Eq[append_record(w,m,At(p,0),At(owner,0)),Done(appended_nonempty(m,p,cell,rest,owner),Tt())],
            And[QueueWords[appended_nonempty(m,p,cell,rest,owner),append_row(Cons(Row(cell,u),rest),m.next,owner)],
                And[Eq[appended_nonempty(m,p,cell,rest,owner).heap(p)(0),Link(At(cell,0))],
                    Eq[appended_nonempty(m,p,cell,rest,owner).heap(p)(8),Link(At(m.next,0))]]]]:
    new=m.next
    old_tail=last_cell(cell,rest)
    raw=born_memory(m,16)
    blank0:Eq[raw.heap(new)(0),Raw()]=rewrite(nat_eq_refl(new),Refl())
    blank8:Eq[raw.heap(new)(8),Raw()]=rewrite(nat_eq_refl(new),Refl())
    one=put(raw,At(new,0),0,Link(Null()))
    place8:Eq[one.heap(new)(8),Raw()]=trans(put_away(raw,new,0,Link(Null()),new,8,Refl()),blank8)
    two=cell_words(raw,new,owner)
    old_named=queue_framed(m,two,Cons(Row(cell,u),rest),old,init_frame(m,owner,Cons(Row(cell,u),rest),fresh))
    new_next=trans(put_away(one,new,8,Link(At(owner,0)),new,0,Refl()),put_here(raw,new,0,Link(Null())))
    new_owner=put_here(one,new,8,Link(At(owner,0)))
    h0:Eq[two.heap(p)(0),Link(At(cell,0))]=trans(put_away(one,new,8,Link(At(owner,0)),p,0,Refl()),
        trans(put_away(raw,new,0,Link(Null()),p,0,rewrite(away,Refl())),rewrite(away,first)))
    h8:Eq[two.heap(p)(8),Link(At(old_tail,0))]=trans(put_away(one,new,8,Link(At(owner,0)),p,8,rewrite(away,Refl())),
        trans(put_away(raw,new,0,Link(Null()),p,8,Refl()),rewrite(away,last)))
    tail_word=tail_null(two,cell,u,rest,old_named)
    three=linked(two,cell,rest,new)
    pair_away=flipped_false(old_tail,p,last_apart(p,cell,u,rest,pair_apart))
    keep8:Eq[three.heap(p)(8),Link(At(old_tail,0))]=trans(put_away(two,old_tail,0,Link(At(new,0)),p,8,Refl()),h8)
    after=appended_nonempty(m,p,cell,rest,owner)
    linked_run=actual_link(two,At(p,0),At(new,0),At(old_tail,0),three,after,link_store(two,old_tail,0,Null(),At(new,0),tail_word),
        link_store(three,p,8,At(old_tail,0),At(new,0),keep8))
    write=actual_record(raw,At(p,0),At(new,0),At(owner,0),one,two,At(old_tail,0),after,raw_store(raw,new,0,Null(),blank0),
        raw_store(one,new,8,At(owner,0),place8),reads_ptr(two,At(p,0),8,At(old_tail,0),h8),linked_run)
    malloced:Eq[malloc(w,m,nonneg(16)),Done(raw,At(new,0))]=rewrite(success,Refl())
    actual=actual_append(w,m,At(p,0),At(owner,0),raw,new,after,malloced,write)
    named=link_queue(two,cell,u,rest,new,owner,old_named,fresh,distinct,new_next,new_owner)
    rows=append_row(Cons(Row(cell,u),rest),new,owner)
    final_rows=queue_framed(three,after,rows,named,pair_tail_frame(three,p,new,rows,
        append_apart(p,Cons(Row(cell,u),rest),new,owner,pair_apart,flipped_false(p,new,away))))
    head_word=trans(put_away(three,p,8,Link(At(new,0)),p,0,Refl()),
        trans(put_away(two,old_tail,0,Link(At(new,0)),p,0,rewrite(pair_away,Refl())),h0))
    return Both(actual,Both(final_rows,Both(head_word,put_here(three,p,8,Link(At(new,0))))))
