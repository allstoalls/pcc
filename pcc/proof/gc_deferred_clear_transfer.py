"""A last owned-field debit enters the real collector deferred FIFO.

The owned slot carries an actual counted edge. Clearing the slot takes
that counted owner into the current operation; only then can the checked
last-drop route append it to the FIFO without decrementing the header.
The logical model loses the edge, not an arbitrary ordinary owner. The
physical overlay gains the owner from that exact edge.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Pi,Fn,Bool,nonneg,suc,linear,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Unit,Tt,sym,trans,cong
from pcc.proof.collection import Edge,Ref,Member
from pcc.proof.heap_safety import Heap,Sound,Run,Then,Stop,Take,Release,Unlink,perform,run_good
from pcc.proof.gc_mutator_field_moves import retained_positive
from pcc.proof.callback_hold_ownership import append
from pcc.proof.gc_deferred_owner_heap_overlay import queued,QueueLive,queued_sound
from pcc.proof.gc_deferred_owner_transfer_exact import actual_deferred_transfer,appended_live,physical_words_unchanged
from pcc.proof.deferred_drop_scope_source import may_defer
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.memory import Memory,World,Ptr,At,Null,Link,Count,Done,Out,bind,load_ptr,store,put,same_ptr
from pcc.proof.collector_refinement import reads_ptr,step,and_false
from pcc.proof.collector_clear import stores_link,refs_to
from pcc.proof.root_transfer import put_away
from pcc.proof.gc_deferred_queue_append_empty import empty_append,appended_empty
from pcc.proof.gc_deferred_queue_empty_frame import empty_append_outside
from pcc.proof.gc_deferred_clear_branch_source import clear_then_enqueue
from pcc.proof.deferred_queue_words_source import append_record
from pcc.proof.gc_deferred_queue_physical_rows import QueueWords,Row
from pcc.proof.arithmetic import zero_add


def after_clear(h:Heap,rows:List[Nat],s:Nat,v:Nat)->Heap:
    return queued(perform(h,Unlink(s,v)),append(rows,Cons(v,Nil())))


def take_run(h:Heap,s:Nat,v:Nat,edge:Member[Ref(s,v),h.edges])->Run[h,perform(h,Take(s,v))]:
    return Then(Take(s,v),edge,Stop())


def clear_run(h:Heap,s:Nat,v:Nat,edge:Member[Ref(s,v),h.edges])->Run[h,perform(h,Unlink(s,v))]:
    return Then(Unlink(s,v),edge,Stop())


def actual_clear_last_owner(h:Heap,rows:List[Nat],s:Nat,v:Nat,good:Sound[h],live:QueueLive(h,rows),
        edge:Member[Ref(s,v),h.edges],last:Eq[queued(h,rows).counts(v),1])->And[
            Eq[may_defer(True,True,queued(h,rows).counts(v)),True],Sound[after_clear(h,rows,s,v)]]:
    taken=perform(h,Take(s,v))
    good_taken=run_good(h,taken,take_run(h,s,v,edge),good)
    owned=retained_positive(h.owners,v)
    transfer=actual_deferred_transfer(taken,rows,v,good_taken,live,owned,last)
    logical=perform(h,Unlink(s,v))
    sound=run_good(h,logical,clear_run(h,s,v,edge),good)
    return Both(transfer.left,queued_sound(logical,append(rows,Cons(v,Nil())),sound,
        lambda q:lambda some:appended_live(taken,rows,v,good_taken,owned,live,q,some)))


def deferred_clear_header(h:Heap,rows:List[Nat],s:Nat,v:Nat,good:Sound[h],edge:Member[Ref(s,v),h.edges],q:Nat)->Eq[
        after_clear(h,rows,s,v).counts(q),queued(h,rows).counts(q)]:
    taken=perform(h,Take(s,v))
    good_taken=run_good(h,taken,take_run(h,s,v,edge),good)
    # The physical count of Take + logical Release + queue overlay is
    # definitionally the same as Unlink + queue overlay.
    return physical_words_unchanged(taken,rows,v,good_taken,retained_positive(h.owners,v),q).left


def cleared_word(m:Memory,b:Nat,o:Nat)->Memory:
    return put(m,At(b,o),0,Link(Null()))


def empty_clear_enqueue(w:World,m:Memory,b:Nat,o:Nat,pending:Nat,v:Nat,
        word:Eq[m.heap(b)(o),Link(At(v,0))],success:Eq[w.room(m.next),True],
        pair_new:Eq[pending==m.next,False],pair_away:Eq[pending==b,False],
        first:Eq[m.heap(pending)(0),Link(Null())],last:Eq[m.heap(pending)(8),Link(Null())])->And[
            Eq[clear_then_enqueue(w,m,b,o,pending),Done(appended_empty(cleared_word(m,b,o),pending,v),Tt())],
            And[QueueWords[appended_empty(cleared_word(m,b,o),pending,v),Cons(Row(m.next,v),Nil())],
                And[Eq[appended_empty(cleared_word(m,b,o),pending,v).heap(pending)(0),Link(At(m.next,0))],
                    Eq[appended_empty(cleared_word(m,b,o),pending,v).heap(pending)(8),Link(At(m.next,0))]]]]:
    cleared=cleared_word(m,b,o)
    h0=trans(put_away(m,b,o,Link(Null()),pending,0,rewrite(pair_away,and_false(0==o))),first)
    h8=trans(put_away(m,b,o,Link(Null()),pending,8,rewrite(pair_away,and_false(8==o))),last)
    appended=empty_append(w,cleared,pending,v,success,pair_new,h0,h8)
    read=cong(lambda loaded:bind(loaded,lambda image:lambda old:
        bind(store(image,At(b,o),0,Link(Null())),lambda cleared:lambda _:append_record(w,cleared,At(pending,0),old))),
        reads_ptr(m,At(b,o),0,At(v,0),word))
    written=cong(lambda stored:bind(stored,lambda image:lambda _:append_record(w,image,At(pending,0),At(v,0))),
        stores_link(m,b,o,At(v,0),Null(),word))
    return Both(trans(read,trans(written,appended.left)),appended.right)


def empty_clear_headers(h:Heap,s:Nat,v:Nat,good:Sound[h],edge:Member[Ref(s,v),h.edges],
        m:Memory,b:Nat,o:Nat,pending:Nat,words:CountWords(queued(h,Nil()),m),
        slot_apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[same_ptr(At(q,0),At(b,o)),False]]],
        raw_apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],And[Eq[q==m.next,False],Eq[q==pending,False]]]])->CountWords(
            after_clear(h,Nil(),s,v),appended_empty(cleared_word(m,b,o),pending,v)):
    return lambda q:lambda live:trans(empty_append_outside(cleared_word(m,b,o),pending,v,q,0,raw_apart(q)(live)),
        trans(put_away(m,b,o,Link(Null()),q,0,slot_apart(q)(live)),
            trans(words(q)(live),cong(lambda n:Count(nonneg(n)),sym(deferred_clear_header(h,Nil(),s,v,good,edge,q))))))


# The real clear may append after earlier owners have already been queued.
# Derive the same header frame for the nonempty route, accounting for the
# one existing tail link rather than assuming that every old word survives.
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,QueueApart,QueueFrame,queue_framed,owner_rows
from pcc.proof.gc_deferred_queue_link_tail import append_row,last_cell,Distinct,linked
from pcc.proof.gc_deferred_queue_append_empty import cell_words
from pcc.proof.gc_deferred_queue_append_nonempty import nonempty_append,appended_nonempty
from pcc.proof.managed_registry_heap import born_memory
from pcc.proof.gc_refcount_word_agreement import flipped_false


def nonempty_append_outside(m:Memory,p:Nat,c:Nat,rest:List[QueueRow],v:Nat,q:Nat,o:Nat,
        apart:And[Eq[q==m.next,False],And[Eq[q==p,False],Eq[q==last_cell(c,rest),False]]])->Eq[
            appended_nonempty(m,p,c,rest,v).heap(q)(o),m.heap(q)(o)]:
    new=m.next
    tail=last_cell(c,rest)
    raw=born_memory(m,16)
    one=put(raw,At(new,0),0,Link(Null()))
    two=cell_words(raw,new,v)
    three=linked(two,c,rest,new)
    return trans(put_away(three,p,8,Link(At(new,0)),q,o,rewrite(apart.right.left,and_false(o==8))),
        trans(put_away(two,tail,0,Link(At(new,0)),q,o,rewrite(apart.right.right,and_false(o==0))),
        trans(put_away(one,new,8,Link(At(v,0)),q,o,rewrite(apart.left,and_false(o==8))),
        trans(put_away(raw,new,0,Link(Null()),q,o,rewrite(apart.left,and_false(o==0))),rewrite(apart.left,Refl())))))


def clear_queue_frame(m:Memory,b:Nat,o:Nat,rows:List[QueueRow],apart:QueueApart(b,rows))->QueueFrame(m,cleared_word(m,b,o),rows):
    match rows:
        case Nil():return Tt()
        case Cons(Row(c,_),rest):
            return Both(lambda j:put_away(m,b,o,Link(Null()),c,j,rewrite(apart.left,and_false(j==o))),
                clear_queue_frame(m,b,o,rest,apart.right))


def nonempty_clear_enqueue(w:World,m:Memory,b:Nat,o:Nat,pending:Nat,v:Nat,c:Nat,u:Nat,rest:List[QueueRow],
        word:Eq[m.heap(b)(o),Link(At(v,0))],success:Eq[w.room(m.next),True],
        pair_new:Eq[pending==m.next,False],pair_away:Eq[pending==b,False],
        old:QueueWords[m,Cons(Row(c,u),rest)],distinct:Distinct(Cons(Row(c,u),rest)),
        fresh:QueueApart(m.next,Cons(Row(c,u),rest)),pair_apart:QueueApart(pending,Cons(Row(c,u),rest)),
        slot_apart:QueueApart(b,Cons(Row(c,u),rest)),
        first:Eq[m.heap(pending)(0),Link(At(c,0))],last:Eq[m.heap(pending)(8),Link(At(last_cell(c,rest),0))])->And[
            Eq[clear_then_enqueue(w,m,b,o,pending),Done(appended_nonempty(cleared_word(m,b,o),pending,c,rest,v),Tt())],
            And[QueueWords[appended_nonempty(cleared_word(m,b,o),pending,c,rest,v),append_row(Cons(Row(c,u),rest),m.next,v)],
                And[Eq[appended_nonempty(cleared_word(m,b,o),pending,c,rest,v).heap(pending)(0),Link(At(c,0))],
                    Eq[appended_nonempty(cleared_word(m,b,o),pending,c,rest,v).heap(pending)(8),Link(At(m.next,0))]]]]:
    cleared=cleared_word(m,b,o)
    rows=Cons(Row(c,u),rest)
    h0=trans(put_away(m,b,o,Link(Null()),pending,0,rewrite(pair_away,and_false(0==o))),first)
    h8=trans(put_away(m,b,o,Link(Null()),pending,8,rewrite(pair_away,and_false(8==o))),last)
    queue=queue_framed(m,cleared,rows,old,clear_queue_frame(m,b,o,rows,slot_apart))
    appended=nonempty_append(w,cleared,pending,c,u,rest,v,queue,distinct,fresh,pair_apart,pair_new,success,h0,h8)
    read=cong(lambda loaded:bind(loaded,lambda image:lambda old:
        bind(store(image,At(b,o),0,Link(Null())),lambda cleared:lambda _:append_record(w,cleared,At(pending,0),old))),
        reads_ptr(m,At(b,o),0,At(v,0),word))
    written=cong(lambda stored:bind(stored,lambda image:lambda _:append_record(w,image,At(pending,0),At(v,0))),
        stores_link(m,b,o,At(v,0),Null(),word))
    return Both(trans(read,trans(written,appended.left)),appended.right)


def nonempty_clear_headers(h:Heap,s:Nat,v:Nat,good:Sound[h],edge:Member[Ref(s,v),h.edges],
        delta:List[Nat],m:Memory,b:Nat,o:Nat,pending:Nat,c:Nat,rest:List[QueueRow],
        words:CountWords(queued(h,delta),m),
        slot_apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[same_ptr(At(q,0),At(b,o)),False]]],
        raw_apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],And[Eq[q==m.next,False],And[Eq[q==pending,False],Eq[q==last_cell(c,rest),False]]]]])->CountWords(
            after_clear(h,delta,s,v),appended_nonempty(cleared_word(m,b,o),pending,c,rest,v)):
    return lambda q:lambda live:trans(nonempty_append_outside(cleared_word(m,b,o),pending,c,rest,v,q,0,raw_apart(q)(live)),
        trans(put_away(m,b,o,Link(Null()),q,0,slot_apart(q)(live)),
            trans(words(q)(live),cong(lambda n:Count(nonneg(n)),sym(deferred_clear_header(h,delta,s,v,good,edge,q))))))


# A genuine last-drop FIFO admission cannot spend a candidate's distinct
# still-outstanding collection hold. Even after the source clears its
# held flag, this logical custody is retained until the survivor handoff.
from pcc.proof.collector_refinement import look
from pcc.proof.prelude import Inl,Inr,absurd
from pcc.proof.collection import into
from pcc.proof.candidate_revalidation import counted
from pcc.proof.runtime import impossible


def no_held_last_drop(h:Heap,rows:List[Nat],v:Nat,good:Sound[h],owned:Eq[1<=h.owners(v),True],
        last:Eq[queued(h,rows).counts(v),1])->Eq[h.held(v),False]:
    match look(h.held(v)):
        case Inr(no):return no
        case Inl(yes):
            count:Eq[h.counts(v),suc(h.owners(v)+into(h.edges,v))]=trans(good.exact(v),cong(lambda bit:counted(h.owners(v),into(h.edges,v),bit),yes))
            enough:Eq[2<=queued(h,rows).counts(v),True]=linear(count,owned)
            conflict:Eq[2<=1,True]=trans(sym(cong(lambda n:2<=n,last)),enough)
            return impossible(conflict)


def clear_last_not_held(h:Heap,rows:List[Nat],s:Nat,v:Nat,good:Sound[h],edge:Member[Ref(s,v),h.edges],
        last:Eq[queued(h,rows).counts(v),1])->Eq[h.held(v),False]:
    taken=perform(h,Take(s,v))
    return no_held_last_drop(taken,rows,v,run_good(h,taken,take_run(h,s,v,edge),good),retained_positive(h.owners,v),last)


# Derive the physical count/header separation directly from observed
# words, and the old counted graph edge from the exact slot inventory.
from pcc.proof.runtime import Int
from pcc.proof.memory import Slot
from pcc.proof.collector_refinement import Layout
from pcc.proof.arithmetic import band_left,band_right,nat_eq_true
from pcc.proof.gc_cached_root_physical_history import live_count_apart
from pcc.proof.gc_field_reads_publication import Rebound
from pcc.proof.gc_field_edge_agreement import prior_old_edge
from pcc.proof.gc_clear_owned_slot_observation import old_role,old_word,removed_refs,actual_cleared_graph
from pcc.proof.gc_ordinary_physical_history import EdgeWords
from pcc.proof.collector_verdict import from_object,join
from pcc.proof.gc_deferred_queue_append_nonempty import tail_null


def field_header_apart(h:Heap,m:Memory,b:Nat,o:Nat,v:Nat,word:Eq[m.heap(b)(o),Link(At(v,0))],
        words:CountWords(h,m),q:Nat,live:Eq[h.live(q),True])->Eq[same_ptr(At(q,0),At(b,o)),False]:
    match look(same_ptr(At(q,0),At(b,o))):
        case Inr(no):return no
        case Inl(yes):
            match nat_eq_true(q,b,band_right(0==o,q==b,yes)),nat_eq_true(0,o,band_left(0==o,q==b,yes)):
                case Refl(),Refl():
                    clash:Eq[Count(nonneg(h.counts(q))),Link(At(v,0))]=trans(sym(words(q)(live)),word)
                    return impossible(clash)


def count_one(n:Nat,e:Eq[Count(nonneg(n)),Count(nonneg(1))])->Eq[n,1]:
    match e:
        case Refl():return Refl()


def actual_last(h:Heap,rows:List[Nat],s:Nat,v:Nat,good:Sound[h],edge:Member[Ref(s,v),h.edges],m:Memory,
        words:CountWords(queued(h,rows),m),last:Eq[m.heap(v)(0),Count(nonneg(1))])->Eq[queued(h,rows).counts(v),1]:
    live=good.targets(s)(v)(edge)
    return count_one(queued(h,rows).counts(v),trans(sym(words(v)(live)),last))


def nil_owner_live(h:Heap,q:Nat,present:Eq[1<=refs_to(q,Nil()),True])->Eq[h.live(q),True]:
    return impossible(present)


def empty_live(h:Heap)->QueueLive(h,Nil()):
    return lambda q:lambda present:nil_owner_live(h,q,present)


def owner_append_one(rows:List[QueueRow],cell:Nat,v:Nat)->Eq[owner_rows(append_row(rows,cell,v)),append(owner_rows(rows),Cons(v,Nil()))]:
    match rows:
        case Nil():return Refl()
        case Cons(Row(_,owner),rest):return cong(lambda xs:Cons(owner,xs),owner_append_one(rest,cell,v))


def actual_empty_owned_transfer(w:World,h:Heap,k:Layout,m:Memory,b:Nat,o:Nat,source:Nat,v:Nat,new:Nat,
        slots:List[Slot],xs:List[Nat],ys:List[Nat],edit:Rebound[k,m,b,o,v,new,slots,xs,ys],more:List[Edge],
        prior:EdgeWords(h,join(from_object(source,xs),more)),
        role:Eq[old_role(k,m,b,o,v,new,slots,xs,ys,edit),nonneg(1)],good:Sound[h],
        words:CountWords(queued(h,Nil()),m),last_header:Eq[m.heap(v)(0),Count(nonneg(1))],
        pending:Nat,success:Eq[w.room(m.next),True],pair_new:Eq[pending==m.next,False],pair_away:Eq[pending==b,False],
        first:Eq[m.heap(pending)(0),Link(Null())],last:Eq[m.heap(pending)(8),Link(Null())],
        fresh:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[q==m.next,False]]])->And[
            Eq[clear_then_enqueue(w,m,b,o,pending),Done(appended_empty(cleared_word(m,b,o),pending,v),Tt())],
            And[Eq[h.held(v),False],And[Sound[after_clear(h,Nil(),source,v)],
                And[CountWords(after_clear(h,Nil(),source,v),appended_empty(cleared_word(m,b,o),pending,v)),
                    And[QueueWords[appended_empty(cleared_word(m,b,o),pending,v),Cons(Row(m.next,v),Nil())],
                        EdgeWords(after_clear(h,Nil(),source,v),
                            join(from_object(source,removed_refs(k,m,b,o,v,new,slots,xs,ys,edit)),more))]]]]]:
    edge=prior_old_edge(h,k,m,b,o,source,v,new,slots,xs,ys,edit,more,prior)
    word=old_word(k,m,b,o,v,new,slots,xs,ys,edit)
    admitted=actual_last(h,Nil(),source,v,good,edge,m,words,last_header)
    transfer=actual_clear_last_owner(h,Nil(),source,v,good,empty_live(h),edge,admitted)
    physical=empty_clear_enqueue(w,m,b,o,pending,v,word,success,pair_new,pair_away,first,last)
    headers=empty_clear_headers(h,source,v,good,edge,m,b,o,pending,words,
        lambda q:lambda live:field_header_apart(queued(h,Nil()),m,b,o,v,word,words,q,live),
        lambda q:lambda live:Both(fresh(q)(live),live_count_apart(queued(h,Nil()),m,pending,Null(),first,words,q,live)))
    graph=actual_cleared_graph(h,k,m,b,o,v,new,slots,xs,ys,edit,source,more,prior)
    return Both(physical.left,Both(clear_last_not_held(h,Nil(),source,v,good,edge,admitted),
        Both(transfer.right,Both(headers,Both(physical.right.left,graph)))))


def join_rows(early:List[QueueRow],late:List[QueueRow])->List[QueueRow]:
    match early:
        case Nil():return late
        case Cons(row,rest):return Cons(row,join_rows(rest,late))


def append_after_early(early:List[QueueRow],late:List[QueueRow],cell:Nat,v:Nat)->Eq[
        append_row(join_rows(early,late),cell,v),join_rows(early,append_row(late,cell,v))]:
    match early:
        case Nil():return Refl()
        case Cons(row,rest):return cong(lambda tail:Cons(row,tail),append_after_early(rest,late,cell,v))


def actual_nonempty_owned_transfer(w:World,h:Heap,k:Layout,m:Memory,b:Nat,o:Nat,source:Nat,v:Nat,new:Nat,
        slots:List[Slot],xs:List[Nat],ys:List[Nat],edit:Rebound[k,m,b,o,v,new,slots,xs,ys],more:List[Edge],
        prior:EdgeWords(h,join(from_object(source,xs),more)),
        role:Eq[old_role(k,m,b,o,v,new,slots,xs,ys,edit),nonneg(1)],good:Sound[h],
        pending:Nat,c:Nat,u:Nat,rest:List[QueueRow],early:List[QueueRow],late:List[QueueRow],
        split:Eq[Cons(Row(c,u),rest),join_rows(early,late)],
        words:CountWords(queued(h,owner_rows(late)),m),last_header:Eq[m.heap(v)(0),Count(nonneg(1))],
        live:QueueLive(h,owner_rows(late)),
        success:Eq[w.room(m.next),True],pair_new:Eq[pending==m.next,False],pair_away:Eq[pending==b,False],
        old:QueueWords[m,Cons(Row(c,u),rest)],distinct:Distinct(Cons(Row(c,u),rest)),
        fresh_records:QueueApart(m.next,Cons(Row(c,u),rest)),pair_apart:QueueApart(pending,Cons(Row(c,u),rest)),
        slot_apart:QueueApart(b,Cons(Row(c,u),rest)),
        first:Eq[m.heap(pending)(0),Link(At(c,0))],last:Eq[m.heap(pending)(8),Link(At(last_cell(c,rest),0))],
        fresh:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[q==m.next,False]]])->And[
            Eq[clear_then_enqueue(w,m,b,o,pending),Done(appended_nonempty(cleared_word(m,b,o),pending,c,rest,v),Tt())],
            And[Eq[h.held(v),False],And[Sound[after_clear(h,owner_rows(late),source,v)],
                And[CountWords(after_clear(h,owner_rows(late),source,v),appended_nonempty(cleared_word(m,b,o),pending,c,rest,v)),
                    And[QueueWords[appended_nonempty(cleared_word(m,b,o),pending,c,rest,v),append_row(Cons(Row(c,u),rest),m.next,v)],
                        And[Eq[append_row(Cons(Row(c,u),rest),m.next,v),join_rows(early,append_row(late,m.next,v))],
                            EdgeWords(after_clear(h,owner_rows(late),source,v),
                                join(from_object(source,removed_refs(k,m,b,o,v,new,slots,xs,ys,edit)),more))]]]]]]:
    # Physical rows already present at Ready are not a second overlay.
    rows=Cons(Row(c,u),rest)
    owners=owner_rows(late)
    edge=prior_old_edge(h,k,m,b,o,source,v,new,slots,xs,ys,edit,more,prior)
    word=old_word(k,m,b,o,v,new,slots,xs,ys,edit)
    admitted=actual_last(h,owners,source,v,good,edge,m,words,last_header)
    transfer=actual_clear_last_owner(h,owners,source,v,good,live,edge,admitted)
    physical=nonempty_clear_enqueue(w,m,b,o,pending,v,c,u,rest,word,success,pair_new,pair_away,old,distinct,fresh_records,
        pair_apart,slot_apart,first,last)
    headers=nonempty_clear_headers(h,source,v,good,edge,owners,m,b,o,pending,c,rest,words,
        lambda q:lambda yes:field_header_apart(queued(h,owners),m,b,o,v,word,words,q,yes),
        lambda q:lambda yes:Both(fresh(q)(yes),Both(live_count_apart(queued(h,owners),m,pending,At(c,0),first,words,q,yes),
            live_count_apart(queued(h,owners),m,last_cell(c,rest),Null(),tail_null(m,c,u,rest,old),words,q,yes))))
    graph=actual_cleared_graph(h,k,m,b,o,v,new,slots,xs,ys,edit,source,more,prior)
    late_only=trans(cong(lambda queue:append_row(queue,m.next,v),split),append_after_early(early,late,m.next,v))
    return Both(physical.left,Both(clear_last_not_held(h,owners,source,v,good,edge,admitted),
        Both(transfer.right,Both(headers,Both(physical.right.left,Both(late_only,graph))))))


# The same last-count=1 observation precludes any prior queued owner
# of this target, including already-counted early rows.
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.gc_private_tail_credit_history import Budget
from pcc.proof.callback_hold_ownership import refs_append


def clear_old_owner_zero(h:Heap,delta:List[Nat],s:Nat,v:Nat,good:Sound[h],live:QueueLive(h,delta),edge:Member[Ref(s,v),h.edges],
        last:Eq[queued(h,delta).counts(v),1])->And[Eq[h.owners(v),0],Eq[refs_to(v,delta),0]]:
    taken=perform(h,Take(s,v))
    good_taken=run_good(h,taken,take_run(h,s,v,edge),good)
    owned=retained_positive(h.owners,v)
    transfer=actual_deferred_transfer(taken,delta,v,good_taken,live,owned,last)
    one=transfer.right.right.left
    raised:Eq[taken.owners(v),suc(h.owners(v))]=rewrite(nat_eq_refl(v),Refl())
    exact=good_taken.exact(v)
    match look(taken.held(v)):
        case Inr(no):
            count:Eq[taken.counts(v),taken.owners(v)+into(taken.edges,v)]=trans(exact,cong(lambda bit:counted(taken.owners(v),into(taken.edges,v),bit),no))
            return Both(linear(one,raised,count),transfer.right.right.right)
        case Inl(yes):
            count:Eq[taken.counts(v),suc(taken.owners(v)+into(taken.edges,v))]=trans(exact,cong(lambda bit:counted(taken.owners(v),into(taken.edges,v),bit),yes))
            return Both(linear(one,raised,count),transfer.right.right.right)


def owner_join_rows(early:List[QueueRow],late:List[QueueRow])->Eq[owner_rows(join_rows(early,late)),append(owner_rows(early),owner_rows(late))]:
    match early:
        case Nil():return Refl()
        case Cons(Row(_,v),rest):return cong(lambda xs:Cons(v,xs),owner_join_rows(rest,late))


def late_last_target_absent(h:Heap,early:List[QueueRow],late:List[QueueRow],s:Nat,v:Nat,good:Sound[h],
        live:QueueLive(h,owner_rows(late)),edge:Member[Ref(s,v),h.edges],early_budget:Budget(h,owner_rows(early)),
        last:Eq[queued(h,owner_rows(late)).counts(v),1])->Eq[refs_to(v,owner_rows(join_rows(early,late))),0]:
    zero=clear_old_owner_zero(h,owner_rows(late),s,v,good,live,edge,last)
    early_zero:Eq[refs_to(v,owner_rows(early)),0]=linear(early_budget(v),zero.left)
    total=trans(cong(lambda xs:refs_to(v,xs),owner_join_rows(early,late)),refs_append(v,owner_rows(early),owner_rows(late)))
    return linear(total,early_zero,zero.right)
