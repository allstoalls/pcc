"""Actual set metadata transports its stopped physical queue and counts.

Unlike the dictionary and channel metadata branches, the set also
stores pointer words. For a real mapped base allocation with at least
one capacity row, its first hash at offset zero is an actual Count.
A FIFO/pending block's offset zero is an actual Link, so the set table
cannot be that raw queue block. Empty row loops do not require this
separation. The object lengths are separate numeric stores. Counted
headers are protected by the actual raw table not-kept admission.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Int,Fn,suc,nonneg
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,And,Both,Tt,trans,sym
from pcc.proof.memory import Memory,At,Ptr,Link,Null,Count,put,Done
from pcc.proof.root_transfer import put_away
from pcc.proof.gc_stopped_history_retained_word import link_count_apart
from pcc.proof.gc_list_storage_identity import object_raw_disjoint
from pcc.proof.gc_set_channel_metadata_source import set_clear_metadata
from pcc.proof.gc_set_metadata_rows import (SetRows,SetEnd,SetNext,null_key,set_rows_other_block,MappedSet,
    set_after_lengths,set_lengths_keep_link,actual_set_mapped)
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,QueueWords,QueueEnd,QueueNext,head
from pcc.proof.gc_deferred_clear_transfer import join_rows
from pcc.proof.gc_stopped_queue_late_append import StoppedQueue,QueueAt,queue_last
from pcc.proof.gc_stopped_overlay_header_words import admitted_header_frame
from pcc.proof.gc_stopped_overlay_source_steps import StoppedCut,AtDebit


def set_first_hash_disjoint(b:Nat,n:Nat,m:Memory,z:Memory,rows:SetRows[b,0,0,suc(n),m,z],q:Nat,p:Ptr,
        first:Eq[m.heap(q)(0),Link(p)])->Eq[q==b,False]:
    match rows:
        case SetNext(_,_,old,hashword,_):
            before=trans(sym(put_away(m,b,8,Link(Null()),b,0,Refl())),hashword)
            return link_count_apart(m,q,0,b,0,p,old,first,before)


def set_queue_block_frame(b:Nat,n:Nat,m:Memory,z:Memory,rows:SetRows[b,0,0,n,m,z],q:Nat,p:Ptr,
        first:Eq[m.heap(q)(0),Link(p)],o:Nat)->Eq[z.heap(q)(o),m.heap(q)(o)]:
    match n,rows:
        case 0,SetEnd():return Refl()
        case _,SetNext(_,_,_,_,_):
            return set_rows_other_block(b,0,0,n,m,z,rows,q,o,set_first_hash_disjoint(b,n-1,m,z,rows,q,p,first))


def set_queue_word(m:Memory,z:Memory,obj:Nat,b:Nat,n:Nat,rows:MappedSet[m,z,obj,b,0,n],q:Nat,root:Ptr,
        first:Eq[m.heap(q)(0),Link(root)],o:Nat,p:Ptr,word:Eq[m.heap(q)(o),Link(p)])->Eq[
            set_after_lengths(z,obj).heap(q)(o),m.heap(q)(o)]:
    reset=set_queue_block_frame(b,n,m,z,rows.reset,q,root,first,o)
    return trans(set_lengths_keep_link(z,obj,rows.size,rows.fill,rows.size_word,rows.fill_word,q,o,p,trans(reset,word)),reset)


def set_queue_rows(m:Memory,z:Memory,obj:Nat,b:Nat,n:Nat,rows:MappedSet[m,z,obj,b,0,n],fifo:List[QueueRow],queue:QueueWords[m,fifo])->QueueWords[
        set_after_lengths(z,obj),fifo]:
    match fifo,queue:
        case Nil(),QueueEnd():return QueueEnd()
        case Cons(Row(c,v),rest),QueueNext(following,owner,tail):
            return QueueNext(trans(set_queue_word(m,z,obj,b,n,rows,c,head(rest),following,0,head(rest),following),following),
                trans(set_queue_word(m,z,obj,b,n,rows,c,head(rest),following,8,At(v,0),owner),owner),set_queue_rows(m,z,obj,b,n,rows,rest,tail))


def set_stopped_queue(p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory,z:Memory,obj:Nat,b:Nat,n:Nat,rows:MappedSet[m,z,obj,b,0,n],
        queue:StoppedQueue[p,early,late,m])->StoppedQueue[p,early,late,set_after_lengths(z,obj)]:
    fifo=join_rows(early,late)
    return QueueAt(trans(set_queue_word(m,z,obj,b,n,rows,p,head(fifo),queue.first,0,head(fifo),queue.first),queue.first),
        trans(set_queue_word(m,z,obj,b,n,rows,p,head(fifo),queue.first,8,queue_last(fifo),queue.last),queue.last),
        set_queue_rows(m,z,obj,b,n,rows,fifo,queue.rows))


def set_header_frame(m:Memory,z:Memory,obj:Nat,b:Nat,n:Nat,rows:MappedSet[m,z,obj,b,0,n],keep:Fn[Nat,Bool],
        raw:Eq[keep(b),False],q:Nat,live:Eq[keep(q),True])->Eq[set_after_lengths(z,obj).heap(q)(0),m.heap(q)(0)]:
    reset=set_rows_other_block(b,0,0,n,m,z,rows.reset,q,0,object_raw_disjoint(keep,q,b,live,raw))
    one=put(z,At(obj,0),16,Count(nonneg(0)))
    first=put_away(z,obj,16,Count(nonneg(0)),q,0,Refl())
    second=put_away(one,obj,32,Count(nonneg(0)),q,0,Refl())
    return trans(second,trans(first,reset))


def actual_set_stopped_cut(p:Nat,early:List[QueueRow],late:List[QueueRow],keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],
        m:Memory,z:Memory,obj:Nat,b:Nat,n:Nat,rows:MappedSet[m,z,obj,b,0,n],raw:Eq[keep(b),False],kids:List[Nat],
        cut:StoppedCut[p,early,late,keep,skip,reserved,f,m,kids])->And[
            Eq[set_clear_metadata(m,obj),Done(set_after_lengths(z,obj),Tt())],StoppedCut[p,early,late,keep,skip,reserved,f,set_after_lengths(z,obj),kids]]:
    headers=admitted_header_frame(m,set_after_lengths(z,obj),keep,f,late,cut.headers,lambda q:lambda live:set_header_frame(m,z,obj,b,n,rows,keep,raw,q,live))
    return Both(actual_set_mapped(m,z,obj,b,0,n,rows),AtDebit(headers,set_stopped_queue(p,early,late,m,z,obj,b,n,rows,cut.queue),cut.paid))


# Re-admit the post-metadata visitor from actual current capacity and
# entries words. The external allocation witness excludes aliasing the
# table with its logical set object, not an independent final layout.
from pcc.proof.prelude import Maybe
from pcc.proof.memory import Slot
from pcc.proof.gc_list_storage_identity import Backing,External,ExternalBacking
from pcc.proof.gc_set_metadata_rows import actual_set_post_roster,actual_present
from pcc.proof.core_slot_slices_source import set_slot,trace


def set_rescan_words(m:Memory,z:Memory,obj:Nat,b:Nat,n:Nat,rows:MappedSet[m,z,obj,b,0,n],other:Eq[obj==b,False])->And[
        Eq[set_after_lengths(z,obj).heap(obj)(24),Count(nonneg(n))],Eq[set_after_lengths(z,obj).heap(obj)(40),Link(At(b,0))]]:
    cap=set_rows_other_block(b,0,0,n,m,z,rows.reset,obj,24,other)
    entries=set_rows_other_block(b,0,0,n,m,z,rows.reset,obj,40,other)
    one=put(z,At(obj,0),16,Count(nonneg(0)))
    cap_first=put_away(z,obj,16,Count(nonneg(0)),obj,24,Refl())
    cap_second=put_away(one,obj,32,Count(nonneg(0)),obj,24,Refl())
    actual_cap=trans(cap_second,trans(cap_first,trans(cap,rows.capacity_word)))
    actual_entries=trans(set_lengths_keep_link(z,obj,rows.size,rows.fill,rows.size_word,rows.fill_word,obj,40,At(b,0),trans(entries,rows.entries)),
        trans(entries,rows.entries))
    return Both(actual_cap,actual_entries)


def actual_set_rescan_from_backing(thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],m:Memory,z:Memory,obj:Nat,b:Nat,n:Nat,
        rows:MappedSet[m,z,obj,b,0,n],backing:Backing[thing,raw_owner,External(obj,b)],dummy:Ptr)->And[
            Eq[set_clear_metadata(m,obj),Done(set_after_lengths(z,obj),Tt())],And[
                And[Eq[set_after_lengths(z,obj).heap(obj)(24),Count(nonneg(n))],Eq[set_after_lengths(z,obj).heap(obj)(40),Link(At(b,0))]],
                Eq[trace(lambda j:set_slot(b,True,lambda q:actual_present(set_after_lengths(z,obj),b,dummy,q),j),0,n),Nil[Slot]()]]]:
    match backing:
        case ExternalBacking(live,raw,_):
            actual=actual_set_post_roster(m,z,obj,b,n,rows,dummy)
            words=set_rescan_words(m,z,obj,b,n,rows,object_raw_disjoint(thing,obj,b,live,raw))
            return Both(actual.left,Both(words,actual.right))
