"""The actual captured record allocation preserves the same counted heap.

A successful private source capture introduces a raw collector block,
not a managed object. All previously live headers, published raw
registry residents and known cells refer to other blocks. The original
allocation roster excludes this fresh private block. The actual capture
therefore constructs the callback's initial observation and copied
object words rather than assuming a new heap snapshot.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,Data,Type,Bool,rewrite,impossible,nonneg,suc,linear
from pcc.proof.prelude import Eq,Refl,List,Maybe,And,Both,trans,sym,cong,Inl,Inr,Nil,Cons
from pcc.proof.memory import Memory,Cell,Gone,is_gone,At,Done,Count,Ptr,Link,malloc,same_ptr,World
from pcc.proof.collection import Edge
from pcc.proof.collector_ground import Ground
from pcc.proof.collector_hold import Spread
from pcc.proof.collector_batch import length
from pcc.proof.collector_refinement import look,and_false,differ
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.heap_safety import Heap
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory,ResidentFrame,Next,Stop,step_residents
from pcc.proof.managed_registry_heap import physical_live,born_memory
from pcc.proof.gc_ordinary_physical_history import Observed
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,JointObserved
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.callback_record_allocation_source import capture_records
from pcc.proof.gc_callback_record_capture import CaptureRun,CaptureEnd,CaptureNext,write_row,write_object,object_ptr,actual_capture,captured_words
from pcc.proof.root_transfer import put_away
from pcc.proof.gc_callback_record_identity_words import Objects,capture_objects
from dataclasses import dataclass


class Ready[s:Ground,r:Registry,h:Heap,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        array:Nat,start:Nat,items:List[Maybe[Nat]]](Data):pass


@dataclass(frozen=True)
class CapturedReady[s:Ground,r:Registry,h:Heap,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        array:Nat,start:Nat,items:List[Maybe[Nat]]](
        Ready[s,r,h,edges,cells,objects,array,start,items]):
    end:Memory
    actual:Eq[capture_records(s.w,s.base,At(array,start),length(items),length(items)),Done(end,At(s.base.next,0))]
    observed:JointObservation[h,Image(end,r.block_of,r.read),edges]
    cell_words:CellAgreement(h,end,cells)
    live:ObjectLive(h,end,objects)
    registry:RegistryHistory[r,Image(end,r.block_of,r.read)]
    captured:Objects[end,s.base.next,0,items]


def header(m:Memory,q:Nat)->Cell:
    return m.heap(q)(0)


def HeadersFrame(before:Memory,end:Memory,fresh:Nat)->Type:
    return Pi[Nat,lambda q:Fn[Eq[q==fresh,False],Eq[end.heap(q)(0),before.heap(q)(0)]]]


def object_word(h:Heap,before:Memory,end:Memory,objects:Fn[Nat,Bool],fresh:Nat,live:ObjectLive(h,before,objects),
        roster:Eq[objects(fresh),False],frame:HeadersFrame(before,end,fresh),q:Nat)->Eq[
            h.live(q),objects(q) and not is_gone(end.heap(q)(0))]:
    match look(q==fresh):
        case Inr(other):return trans(live(q),sym(cong(lambda word:objects(q) and not is_gone(word),frame(q)(other))))
        case Inl(same):
            match nat_eq_true(q,fresh,same):
                case Refl():return trans(live(q),trans(cong(lambda value:value and not is_gone(before.heap(q)(0)),roster),
                    sym(cong(lambda value:value and not is_gone(end.heap(q)(0)),roster))))


def live_header_apart(s:Ground,r:Registry,h:Heap,edges:List[Edge],prior:JointObservation[h,r,edges],
        memory:Eq[r.memory,s.base],fresh:Eq[s.base.heap(s.base.next)(0),Gone()],q:Nat,live:Eq[h.live(q),True])->Eq[q==s.base.next,False]:
    match look(q==s.base.next):
        case Inr(other):return other
        case Inl(same):
            match nat_eq_true(q,s.base.next,same):
                case Refl():
                    impossible_word:Eq[Count(nonneg(h.counts(q))),Gone()]=trans(sym(prior.heap.words(q)(live)),
                        trans(cong(lambda m:header(m,q),memory),fresh))
                    return impossible(impossible_word)


def resident_apart(s:Ground,r:Registry,h:Heap,edges:List[Edge],prior:JointObservation[h,r,edges],
        memory:Eq[r.memory,s.base],fresh:Eq[s.base.heap(s.base.next)(0),Gone()],q:Nat,
        nz:Eq[r.read(q)==0,False])->Eq[r.block_of(r.read(q))==s.base.next,False]:
    match look(r.block_of(r.read(q))==s.base.next):
        case Inr(other):return other
        case Inl(same):
            equal=nat_eq_true(r.block_of(r.read(q)),s.base.next,same)
            word=trans(cong(lambda m:header(m,r.block_of(r.read(q))),memory),
                trans(cong(lambda b:s.base.heap(b)(0),equal),fresh))
            bad:Eq[True,False]=trans(sym(prior.resident(q)(nz)),cong(lambda x:not is_gone(x),word))
            return impossible(bad)


def copy_outside(m:Memory,array:Ptr,b:Nat,i:Nat,count:Nat,items:List[Maybe[Nat]],end:Memory,
        run:CaptureRun[m,array,b,i,count,items,end],q:Nat,o:Nat,apart:Eq[q==b,False])->Eq[end.heap(q)(o),m.heap(q)(o)]:
    match items,run:
        case Nil(),CaptureEnd():return Refl()
        case Cons(item,rest),CaptureNext(_,_,_,_,_,_,tail):
            first:Eq[same_ptr(At(q,o),At(b,i*16)),False]=rewrite(apart,and_false(o==i*16))
            second:Eq[same_ptr(At(q,o),At(b,i*16+8)),False]=rewrite(apart,and_false(o==i*16+8))
            return trans(copy_outside(write_row(m,b,i,item),array,b,suc(i),count,rest,end,tail,q,o,apart),
                trans(put_away(write_object(m,b,i,item),b,i*16+8,Count(nonneg(0)),q,o,second),
                    put_away(m,b,i*16,Link(object_ptr(item)),q,o,first)))


def born_outside(m:Memory,n:Nat,q:Nat,o:Nat,apart:Eq[q==m.next,False])->Eq[
        born_memory(m,n*16).heap(q)(o),m.heap(q)(o)]:
    return rewrite(apart,Refl())


def allocation_succeeds(w:World,m:Memory,n:Nat,success:Eq[w.room(m.next),True])->Eq[
        malloc(w,m,nonneg(n*16)),Done(born_memory(m,n*16),At(m.next,0))]:
    return rewrite(success,Refl())


def capture_run_ready(s:Ground,r:Registry,h:Heap,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        initial:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),live:ObjectLive(h,r.memory,objects),
        memory:Eq[r.memory,s.base],array:Nat,start:Nat,items:List[Maybe[Nat]],end:Memory,
        run:CaptureRun[born_memory(s.base,length(items)*16),At(array,start),s.base.next,0,length(items),items,end],
        fresh:Eq[s.base.heap(s.base.next)(0),Gone()],
        success:Eq[s.w.room(s.base.next),True],positive:Eq[0<length(items),True],bounded:Eq[length(items)<=576460752303423487,True],
        cell_apart:Pi[Nat,lambda q:Fn[Eq[cells.known(q),True],Eq[cells.block(q)==s.base.next,False]]],
        roster:Eq[objects(s.base.next),False])->Ready[s,r,h,edges,cells,objects,array,start,items]:
    n=length(items)
    allocated=born_memory(s.base,n*16)
    ran=actual_capture(allocated,At(array,start),s.base.next,0,n,items,end,run)
    nozero:Eq[n==0,False]=differ(n,0,lambda equal:linear(positive,equal))
    within:Eq[576460752303423487<n,False]=linear(bounded)
    actual:Eq[capture_records(s.w,s.base,At(array,start),n,n),Done(end,At(s.base.next,0))]=rewrite(
        nozero,rewrite(within,rewrite(allocation_succeeds(s.w,s.base,n,success),rewrite(ran,Refl()))))
    old_header:HeadersFrame(r.memory,end,s.base.next)=lambda q:lambda apart:trans(
        copy_outside(allocated,At(array,start),s.base.next,0,n,items,end,run,q,0,apart),
        trans(born_outside(s.base,n,q,0,apart),sym(cong(lambda m:header(m,q),memory))))
    counted:CountWords(h,end)=lambda q:lambda yes:trans(old_header(q)(live_header_apart(s,r,h,edges,initial,memory,fresh,q,yes)),initial.heap.words(q)(yes))
    resident:Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],
        Eq[physical_live(end,r.block_of,r.read(q)),physical_live(r.memory,r.block_of,r.read(q))]]]=lambda q:lambda nz:cong(
            lambda word:not is_gone(word),old_header(r.block_of(r.read(q)))(resident_apart(s,r,h,edges,initial,memory,fresh,q,nz)))
    action=ResidentFrame(end)
    observation:JointObservation[h,Image(end,r.block_of,r.read),edges]=JointObserved(
        Observed(initial.heap.good,counted,initial.heap.graph),step_residents(r,action,resident,initial.resident))
    cell_words:CellAgreement(h,end,cells)=lambda q:lambda known:Both(agreement(q)(known).left,
        trans(cong(lambda word:not is_gone(word),old_header(cells.block(q))(cell_apart(q)(known))),agreement(q)(known).right))
    return CapturedReady(end,actual,observation,cell_words,lambda q:object_word(h,r.memory,end,objects,s.base.next,live,roster,old_header,q),Next(action,resident,Stop()),
        capture_objects(end,s.base.next,0,items,captured_words(allocated,At(array,start),s.base.next,0,n,items,end,run)))
