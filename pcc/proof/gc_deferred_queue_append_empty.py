"""Successful real empty FIFO append creates one actual private owner row."""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,Cons,Nil,Tt,trans,cong
from pcc.proof.memory import Memory,World,At,Null,Link,Raw,Ptr,Done,store,put,malloc,same_ptr
from pcc.proof.collector_refinement import stored,step,reads_ptr,and_false
from pcc.proof.arithmetic import nat_eq_refl,zero_add
from pcc.proof.managed_registry_heap import born_memory
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.gc_refcount_word_agreement import flipped_false
from pcc.proof.deferred_queue_words_source import append_record,write_record,link_tail
from pcc.proof.gc_deferred_queue_append_run import actual_link,actual_record,actual_append
from pcc.proof.gc_deferred_queue_physical_rows import QueueWords,QueueNext,QueueEnd,Row


def link_store(m:Memory,b:Nat,o:Nat,old:Ptr,new:Ptr,prior:Eq[m.heap(b)(o),Link(old)])->Eq[
        store(m,At(b,0),o,Link(new)),Done(put(m,At(b,0),o,Link(new)),Tt())]:
    return cong(lambda c:stored(m,At(b,0),o,Link(new),c),trans(cong(lambda j:m.heap(b)(j),zero_add(o)),prior))


def raw_store(m:Memory,b:Nat,o:Nat,p:Ptr,raw:Eq[m.heap(b)(o),Raw()])->Eq[
        store(m,At(b,0),o,Link(p)),Done(put(m,At(b,0),o,Link(p)),Tt())]:
    return cong(lambda c:stored(m,At(b,0),o,Link(p),c),trans(cong(lambda j:m.heap(b)(j),zero_add(o)),raw))


def cell_words(m:Memory,c:Nat,u:Nat)->Memory:
    return put(put(m,At(c,0),0,Link(Null())),At(c,0),8,Link(At(u,0)))


def pair_linked(m:Memory,p:Nat,c:Nat)->Memory:
    return put(put(m,At(p,0),0,Link(At(c,0))),At(p,0),8,Link(At(c,0)))


def appended_empty(m:Memory,p:Nat,u:Nat)->Memory:
    return pair_linked(cell_words(born_memory(m,16),m.next,u),p,m.next)


def empty_append(w:World,m:Memory,p:Nat,u:Nat,success:Eq[w.room(m.next),True],away:Eq[p==m.next,False],
        first:Eq[m.heap(p)(0),Link(Null())],last:Eq[m.heap(p)(8),Link(Null())])->And[
        Eq[append_record(w,m,At(p,0),At(u,0)),Done(appended_empty(m,p,u),Tt())],
        And[QueueWords[appended_empty(m,p,u),Cons(Row(m.next,u),Nil())],
            And[Eq[appended_empty(m,p,u).heap(p)(0),Link(At(m.next,0))],Eq[appended_empty(m,p,u).heap(p)(8),Link(At(m.next,0))]]]]:
    c=m.next
    raw=born_memory(m,16)
    blank0:Eq[raw.heap(c)(0),Raw()]=rewrite(nat_eq_refl(c),Refl())
    blank8:Eq[raw.heap(c)(8),Raw()]=rewrite(nat_eq_refl(c),Refl())
    one=put(raw,At(c,0),0,Link(Null()))
    place8:Eq[one.heap(c)(8),Raw()]=trans(put_away(raw,c,0,Link(Null()),c,8,Refl()),blank8)
    two=cell_words(raw,c,u)
    h0:Eq[two.heap(p)(0),Link(Null())]=trans(put_away(one,c,8,Link(At(u,0)),p,0,Refl()),
        trans(put_away(raw,c,0,Link(Null()),p,0,rewrite(away,Refl())),rewrite(away,first)))
    h8:Eq[two.heap(p)(8),Link(Null())]=trans(put_away(one,c,8,Link(At(u,0)),p,8,rewrite(away,Refl())),
        trans(put_away(raw,c,0,Link(Null()),p,8,Refl()),rewrite(away,last)))
    three=put(two,At(p,0),0,Link(At(c,0)))
    after=appended_empty(m,p,u)
    keep8:Eq[three.heap(p)(8),Link(Null())]=trans(put_away(two,p,0,Link(At(c,0)),p,8,Refl()),h8)
    linked=actual_link(two,At(p,0),At(c,0),Null(),three,after,link_store(two,p,0,Null(),At(c,0),h0),link_store(three,p,8,Null(),At(c,0),keep8))
    write=actual_record(raw,At(p,0),At(c,0),At(u,0),one,two,Null(),after,raw_store(raw,c,0,Null(),blank0),
        raw_store(one,c,8,At(u,0),place8),reads_ptr(two,At(p,0),8,Null(),h8),linked)
    malloced:Eq[malloc(w,m,nonneg(16)),Done(raw,At(c,0))]=rewrite(success,Refl())
    real=actual_append(w,m,At(p,0),At(u,0),raw,c,after,malloced,write)
    # The raw record is distinct from its stack pending pair.
    from_pair:Eq[c==p,False]=flipped_false(p,c,away)
    next_word:Eq[after.heap(c)(0),Link(Null())]=trans(put_away(three,p,8,Link(At(c,0)),c,0,Refl()),
        trans(put_away(two,p,0,Link(At(c,0)),c,0,rewrite(from_pair,Refl())),
            trans(put_away(one,c,8,Link(At(u,0)),c,0,Refl()),put_here(raw,c,0,Link(Null())))))
    obj_word:Eq[after.heap(c)(8),Link(At(u,0))]=trans(put_away(three,p,8,Link(At(c,0)),c,8,rewrite(from_pair,Refl())),
        trans(put_away(two,p,0,Link(At(c,0)),c,8,Refl()),put_here(one,c,8,Link(At(u,0)))))
    head_word=trans(put_away(three,p,8,Link(At(c,0)),p,0,Refl()),put_here(two,p,0,Link(At(c,0))))
    return Both(real,Both(QueueNext(next_word,obj_word,QueueEnd()),Both(head_word,put_here(three,p,8,Link(At(c,0))))))
