"""The actual dictionary metadata reset transports the whole stopped cut.

The dictionary table/hash and index resets are Count writes, so all
actual FIFO Link fields are preserved by type, without restating the
queue. The numeric header overlay is protected by the ordinary raw
backing admission (a raw block is not any kept counted object) and the
fixed nonzero object length offsets. This constructs the new stopped
cut from the exact source execution and prior cut, not independent
final header counts or FIFO rows.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,suc,nonneg,negsuc,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Tt,trans,cong
from pcc.proof.memory import Memory,At,Ptr,Link,Count,Done,put
from pcc.proof.arithmetic import zero_add
from pcc.proof.collector_free import and_no
from pcc.proof.root_transfer import put_away
from pcc.proof.gc_list_storage_identity import object_raw_disjoint
from pcc.proof.gc_dict_clear_metadata_source import dict_clear_metadata
from pcc.proof.gc_dict_clear_metadata_reads import CountLoop,CountEnd,CountNext,DictRows,count_loop_retained,length_word_frame,after_lengths,actual_dict_rows
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,QueueWords,QueueEnd,QueueNext,head
from pcc.proof.gc_deferred_clear_transfer import join_rows
from pcc.proof.gc_stopped_queue_late_append import StoppedQueue,QueueAt,queue_last
from pcc.proof.gc_stopped_overlay_header_words import admitted_header_frame
from pcc.proof.gc_stopped_overlay_source_steps import StoppedCut,AtDebit


def count_loop_other_block(b:Nat,start:Nat,stride:Nat,i:Nat,n:Nat,value:Int,m:Memory,z:Memory,run:CountLoop[b,start,stride,i,n,value,m,z],
        q:Nat,o:Nat,other:Eq[q==b,False])->Eq[z.heap(q)(o),m.heap(q)(o)]:
    match n,run:
        case 0,CountEnd():return Refl()
        case _,CountNext(_,_,tail):
            off=start+i*stride
            mid=put(m,At(b,0),off,Count(value))
            frame:Eq[mid.heap(q)(o),m.heap(q)(o)]=rewrite(zero_add(off),put_away(m,b,off,Count(value),q,o,and_no(o==off,q==b,other)))
            return trans(count_loop_other_block(b,start,stride,suc(i),n-1,value,mid,z,tail,q,o,other),frame)


def dict_link_frame(m:Memory,mid:Memory,z:Memory,obj:Nat,rows:DictRows[m,mid,z,obj],q:Nat,o:Nat,p:Ptr,
        word:Eq[m.heap(q)(o),Link(p)])->Eq[after_lengths(z,obj).heap(q)(o),m.heap(q)(o)]:
    first=count_loop_retained(rows.backing,rows.entry_offset,24,0,rows.used,nonneg(0),m,mid,rows.entry_resets,q,o,p,word)
    second=count_loop_retained(rows.index_block,rows.index_offset,8,0,rows.capacity,negsuc(0),mid,z,rows.index_resets,q,o,p,trans(first,word))
    third=length_word_frame(z,obj,rows.length,rows.used_after,rows.length_word,rows.used_after_word,q,o,p,trans(second,trans(first,word)))
    return trans(third,trans(second,first))


def dict_queue_rows(m:Memory,mid:Memory,z:Memory,obj:Nat,rows:DictRows[m,mid,z,obj],fifo:List[QueueRow],queue:QueueWords[m,fifo])->QueueWords[after_lengths(z,obj),fifo]:
    match fifo,queue:
        case Nil(),QueueEnd():return QueueEnd()
        case Cons(Row(c,v),rest),QueueNext(following,owner,tail):
            return QueueNext(trans(dict_link_frame(m,mid,z,obj,rows,c,0,head(rest),following),following),
                trans(dict_link_frame(m,mid,z,obj,rows,c,8,At(v,0),owner),owner),dict_queue_rows(m,mid,z,obj,rows,rest,tail))


def dict_queue(p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory,mid:Memory,z:Memory,obj:Nat,rows:DictRows[m,mid,z,obj],
        queue:StoppedQueue[p,early,late,m])->StoppedQueue[p,early,late,after_lengths(z,obj)]:
    return QueueAt(trans(dict_link_frame(m,mid,z,obj,rows,p,0,head(join_rows(early,late)),queue.first),queue.first),
        trans(dict_link_frame(m,mid,z,obj,rows,p,8,queue_last(join_rows(early,late)),queue.last),queue.last),
        dict_queue_rows(m,mid,z,obj,rows,join_rows(early,late),queue.rows))


def dict_header_frame(m:Memory,mid:Memory,z:Memory,obj:Nat,rows:DictRows[m,mid,z,obj],keep:Fn[Nat,Bool],
        raw_entries:Eq[keep(rows.backing),False],raw_indices:Eq[keep(rows.index_block),False],q:Nat,live:Eq[keep(q),True])->Eq[
            after_lengths(z,obj).heap(q)(0),m.heap(q)(0)]:
    first=count_loop_other_block(rows.backing,rows.entry_offset,24,0,rows.used,nonneg(0),m,mid,rows.entry_resets,q,0,
        object_raw_disjoint(keep,q,rows.backing,live,raw_entries))
    second=count_loop_other_block(rows.index_block,rows.index_offset,8,0,rows.capacity,negsuc(0),mid,z,rows.index_resets,q,0,
        object_raw_disjoint(keep,q,rows.index_block,live,raw_indices))
    before=put(z,At(obj,0),16,Count(nonneg(0)))
    third=put_away(z,obj,16,Count(nonneg(0)),q,0,Refl())
    fourth=put_away(before,obj,48,Count(nonneg(0)),q,0,Refl())
    return trans(fourth,trans(third,trans(second,first)))


def actual_dict_stopped_cut(p:Nat,early:List[QueueRow],late:List[QueueRow],keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],
        f:Fn[Nat,Nat],m:Memory,mid:Memory,z:Memory,obj:Nat,rows:DictRows[m,mid,z,obj],kids:List[Nat],
        cut:StoppedCut[p,early,late,keep,skip,reserved,f,m,kids],raw_entries:Eq[keep(rows.backing),False],raw_indices:Eq[keep(rows.index_block),False])->And[
            Eq[dict_clear_metadata(m,obj),Done(after_lengths(z,obj),Tt())],StoppedCut[p,early,late,keep,skip,reserved,f,after_lengths(z,obj),kids]]:
    headers=admitted_header_frame(m,after_lengths(z,obj),keep,f,late,cut.headers,lambda q:lambda live:
        dict_header_frame(m,mid,z,obj,rows,keep,raw_entries,raw_indices,q,live))
    return Both(actual_dict_rows(m,mid,z,obj,rows),AtDebit(headers,dict_queue(p,early,late,m,mid,z,obj,rows,cut.queue),cut.paid))
