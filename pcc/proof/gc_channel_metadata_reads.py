"""Actual channel metadata is the same finite typed Count reset.

Core channels reset the numeric words at 32,40,48; endpoint kinds 1/2
write one at 32. No owning slot changes in this operation. The exact
source load of kind selects the branch, and every stored numeric word
has an actual old Count. Existing nonweak Reads are preserved. The
capacity and cleared owning-slot roster are separate source facts.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,List,And,Both,Tt,trans
from pcc.proof.memory import Memory,At,Count,Slot,Done,put
from pcc.proof.collector_refinement import Layout,Reads,reads_count,stores_count,step
from pcc.proof.gc_set_channel_metadata_source import core_metadata,endpoint_metadata,channel_clear_metadata
from pcc.proof.gc_dict_clear_metadata_source import reset_counts
from pcc.proof.gc_dict_clear_metadata_reads import CountLoop,CountNext,CountEnd,count_loop_reads


def core_run(m:Memory,z:Memory,obj:Nat,run:CountLoop[obj,32,8,0,3,nonneg(0),m,z])->Eq[core_metadata(m,obj),Done(z,Tt())]:
    match run:
        case CountNext(a,first,CountNext(b,second,CountNext(c,third,CountEnd()))):
            one=put(m,At(obj,0),32,Count(nonneg(0)))
            two=put(one,At(obj,0),40,Count(nonneg(0)))
            return step(stores_count(m,At(obj,0),32,a,nonneg(0),first),step(
                stores_count(one,At(obj,0),40,b,nonneg(0),second),stores_count(two,At(obj,0),48,c,nonneg(0),third)))


def endpoint_run(m:Memory,z:Memory,obj:Nat,run:CountLoop[obj,32,8,0,1,nonneg(1),m,z])->Eq[endpoint_metadata(m,obj),Done(z,Tt())]:
    match run:
        case CountNext(old,word,CountEnd()):return stores_count(m,At(obj,0),32,old,nonneg(1),word)


def actual_core_metadata_reads(k:Layout,m:Memory,z:Memory,obj:Nat,kind:Eq[m.heap(obj)(16),Count(nonneg(0))],
        run:CountLoop[obj,32,8,0,3,nonneg(0),m,z],slots:List[Slot],refs:List[Nat],reads:Reads[k,m,slots,refs])->And[
            Eq[channel_clear_metadata(m,obj),Done(z,Tt())],Reads[k,z,slots,refs]]:
    actual=core_run(m,z,obj,run)
    return Both(rewrite(reads_count(m,At(obj,0),16,nonneg(0),kind),actual),
        count_loop_reads(k,obj,32,8,0,3,nonneg(0),m,z,run,slots,refs,reads))


def actual_endpoint_metadata_reads(k:Layout,m:Memory,z:Memory,obj:Nat,kind:Int,kindword:Eq[m.heap(obj)(16),Count(kind)],
        core:Eq[kind==nonneg(0),False],endpoint:Eq[kind==nonneg(1) or kind==nonneg(2),True],
        run:CountLoop[obj,32,8,0,1,nonneg(1),m,z],slots:List[Slot],refs:List[Nat],reads:Reads[k,m,slots,refs])->And[
            Eq[channel_clear_metadata(m,obj),Done(z,Tt())],Reads[k,z,slots,refs]]:
    actual=endpoint_run(m,z,obj,run)
    return Both(rewrite(reads_count(m,At(obj,0),16,kind,kindword),rewrite(core,rewrite(endpoint,actual))),
        count_loop_reads(k,obj,32,8,0,1,nonneg(1),m,z,run,slots,refs,reads))


# Every actual channel metadata store is at a strictly positive word
# offset, and numeric. Hence it preserves all kept headers and all FIFO
# words, even when the channel itself is kept. No external block/header
# frame is needed for these fixed inline source routes.
from pcc.proof.runtime import Fn,suc,linear,impossible
from pcc.proof.prelude import Nil,Cons
from pcc.proof.memory import Link,Ptr
from pcc.proof.arithmetic import zero_add,le_add,le_trans
from pcc.proof.collector_refinement import and_left_false
from pcc.proof.root_transfer import put_away
from pcc.proof.gc_dict_clear_metadata_reads import count_loop_retained
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,QueueWords,QueueEnd,QueueNext,head
from pcc.proof.gc_deferred_clear_transfer import join_rows
from pcc.proof.gc_stopped_queue_late_append import StoppedQueue,QueueAt,queue_last
from pcc.proof.gc_stopped_overlay_header_words import admitted_header_frame
from pcc.proof.gc_stopped_overlay_source_steps import StoppedCut,AtDebit


def positive_offset(n:Nat,p:Eq[1<=n,True])->Eq[0==n,False]:
    match n:
        case 0:return impossible(p)
        case _:return Refl()


def loop_header_frame(b:Nat,start:Nat,stride:Nat,i:Nat,n:Nat,value:Int,m:Memory,z:Memory,
        run:CountLoop[b,start,stride,i,n,value,m,z],positive:Eq[1<=start,True],q:Nat)->Eq[z.heap(q)(0),m.heap(q)(0)]:
    match n,run:
        case 0,CountEnd():return Refl()
        case _,CountNext(_,_,tail):
            off=start+i*stride
            mid=put(m,At(b,0),off,Count(value))
            notzero=positive_offset(off,le_trans(1,start,off,positive,le_add(start,i*stride)))
            first:Eq[mid.heap(q)(0),m.heap(q)(0)]=rewrite(zero_add(off),
                put_away(m,b,off,Count(value),q,0,and_left_false(0==off,q==b,notzero)))
            return trans(loop_header_frame(b,start,stride,suc(i),n-1,value,mid,z,tail,positive,q),first)


def loop_queue_words(b:Nat,start:Nat,stride:Nat,i:Nat,n:Nat,value:Int,m:Memory,z:Memory,
        run:CountLoop[b,start,stride,i,n,value,m,z],rows:List[QueueRow],queue:QueueWords[m,rows])->QueueWords[z,rows]:
    match rows,queue:
        case Nil(),QueueEnd():return QueueEnd()
        case Cons(Row(c,v),rest),QueueNext(following,owner,tail):
            return QueueNext(trans(count_loop_retained(b,start,stride,i,n,value,m,z,run,c,0,head(rest),following),following),
                trans(count_loop_retained(b,start,stride,i,n,value,m,z,run,c,8,At(v,0),owner),owner),
                loop_queue_words(b,start,stride,i,n,value,m,z,run,rest,tail))


def loop_stopped_queue(p:Nat,early:List[QueueRow],late:List[QueueRow],b:Nat,start:Nat,stride:Nat,i:Nat,n:Nat,value:Int,m:Memory,z:Memory,
        run:CountLoop[b,start,stride,i,n,value,m,z],queue:StoppedQueue[p,early,late,m])->StoppedQueue[p,early,late,z]:
    rows=join_rows(early,late)
    return QueueAt(trans(count_loop_retained(b,start,stride,i,n,value,m,z,run,p,0,head(rows),queue.first),queue.first),
        trans(count_loop_retained(b,start,stride,i,n,value,m,z,run,p,8,queue_last(rows),queue.last),queue.last),
        loop_queue_words(b,start,stride,i,n,value,m,z,run,rows,queue.rows))


def loop_stopped_cut(p:Nat,early:List[QueueRow],late:List[QueueRow],keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],
        b:Nat,start:Nat,stride:Nat,i:Nat,n:Nat,value:Int,m:Memory,z:Memory,run:CountLoop[b,start,stride,i,n,value,m,z],
        positive:Eq[1<=start,True],kids:List[Nat],cut:StoppedCut[p,early,late,keep,skip,reserved,f,m,kids])->StoppedCut[p,early,late,keep,skip,reserved,f,z,kids]:
    headers=admitted_header_frame(m,z,keep,f,late,cut.headers,lambda q:lambda live:loop_header_frame(b,start,stride,i,n,value,m,z,run,positive,q))
    return AtDebit(headers,loop_stopped_queue(p,early,late,b,start,stride,i,n,value,m,z,run,cut.queue),cut.paid)


def actual_channel_core_cut(p:Nat,early:List[QueueRow],late:List[QueueRow],keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],
        m:Memory,z:Memory,obj:Nat,kind:Eq[m.heap(obj)(16),Count(nonneg(0))],run:CountLoop[obj,32,8,0,3,nonneg(0),m,z],
        kids:List[Nat],cut:StoppedCut[p,early,late,keep,skip,reserved,f,m,kids])->And[
            Eq[channel_clear_metadata(m,obj),Done(z,Tt())],StoppedCut[p,early,late,keep,skip,reserved,f,z,kids]]:
    actual:Eq[channel_clear_metadata(m,obj),Done(z,Tt())]=rewrite(reads_count(m,At(obj,0),16,nonneg(0),kind),core_run(m,z,obj,run))
    return Both(actual,loop_stopped_cut(p,early,late,keep,skip,reserved,f,obj,32,8,0,3,nonneg(0),m,z,run,Refl(),kids,cut))


def actual_channel_endpoint_cut(p:Nat,early:List[QueueRow],late:List[QueueRow],keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],
        m:Memory,z:Memory,obj:Nat,kind:Int,kindword:Eq[m.heap(obj)(16),Count(kind)],core:Eq[kind==nonneg(0),False],
        endpoint:Eq[kind==nonneg(1) or kind==nonneg(2),True],run:CountLoop[obj,32,8,0,1,nonneg(1),m,z],
        kids:List[Nat],cut:StoppedCut[p,early,late,keep,skip,reserved,f,m,kids])->And[
            Eq[channel_clear_metadata(m,obj),Done(z,Tt())],StoppedCut[p,early,late,keep,skip,reserved,f,z,kids]]:
    actual:Eq[channel_clear_metadata(m,obj),Done(z,Tt())]=rewrite(reads_count(m,At(obj,0),16,kind,kindword),rewrite(core,rewrite(endpoint,endpoint_run(m,z,obj,run))))
    return Both(actual,loop_stopped_cut(p,early,late,keep,skip,reserved,f,obj,32,8,0,1,nonneg(1),m,z,run,Refl(),kids,cut))
