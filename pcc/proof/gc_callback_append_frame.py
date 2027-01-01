"""The real append/free helper preserves the observed managed heap.

The writes name private survivor-array words. The final free retires
only private record storage. Counted headers, managed object identities,
known cells and published raw-registry residents therefore preserve the
same observation, with explicit separation from the two private blocks.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,Bool,rewrite,suc
from pcc.proof.prelude import Eq,Refl,And,Both,List,Maybe,Cons,Nil,Nothing,Just,Inl,Inr,cong,trans,sym
from pcc.proof.memory import Memory,Cell,At,Link,Gone,is_gone,same_ptr
from pcc.proof.collection import Edge
from pcc.proof.collector_refinement import look,and_false
from pcc.proof.root_transfer import put_away
from pcc.proof.heap_safety import Heap
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_ordinary_physical_history import Observed
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,JointObserved
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory,ResidentFrame,Next,Stop,step_residents
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.managed_registry_heap import retired_memory,physical_live
from pcc.proof.gc_callback_append_run import Run,End,Skip,Copy,pushed


def outside(m:Memory,b:Nat,count:Nat,i:Nat,bag:Nat,index:Nat,items:List[Maybe[Nat]],end:Memory,final:Nat,
        run:Run[m,b,count,i,bag,index,items,end,final],q:Nat,o:Nat,apart:Eq[q==bag,False])->Eq[end.heap(q)(o),m.heap(q)(o)]:
    match items,run:
        case Nil(),End():return Refl()
        case Cons(Nothing(),rest),Skip(_,_,_,_,tail):
            return outside(m,b,count,suc(i),bag,index,rest,end,final,tail,q,o,apart)
        case Cons(Just(obj),rest),Copy(_,_,_,_,tail):
            away:Eq[same_ptr(At(q,o),At(bag,index*8)),False]=rewrite(apart,and_false(o==index*8))
            return trans(outside(pushed(m,bag,index,obj),b,count,suc(i),bag,suc(index),rest,end,final,tail,q,o,apart),
                put_away(m,bag,index*8,Link(At(obj,0)),q,o,away))


def after_private(m:Memory,b:Nat,count:Nat,bag:Nat,index:Nat,items:List[Maybe[Nat]],end:Memory,final:Nat,
        run:Run[m,b,count,0,bag,index,items,end,final],q:Nat,o:Nat,apart:And[Eq[q==bag,False],Eq[q==b,False]])->Eq[
            retired_memory(end,b).heap(q)(o),m.heap(q)(o)]:
    keep:Eq[retired_memory(end,b).heap(q)(o),end.heap(q)(o)]=rewrite(apart.right,Refl())
    return trans(keep,outside(m,b,count,0,bag,index,items,end,final,run,q,o,apart.left))


def roster_frame(h:Heap,m:Memory,end:Memory,objects:Fn[Nat,Bool],live:ObjectLive(h,m,objects),
        q:Nat,frame:Fn[Eq[objects(q),True],Eq[end.heap(q)(0),m.heap(q)(0)]])->Eq[h.live(q),objects(q) and not is_gone(end.heap(q)(0))]:
    match look(objects(q)):
        case Inl(yes):return trans(live(q),sym(cong(lambda word:objects(q) and not is_gone(word),frame(yes))))
        case Inr(no):return trans(live(q),trans(cong(lambda bit:bit and not is_gone(m.heap(q)(0)),no),
            sym(cong(lambda bit:bit and not is_gone(end.heap(q)(0)),no))))


def append_observed(h:Heap,r:Registry,edges:List[Edge],b:Nat,count:Nat,bag:Nat,index:Nat,items:List[Maybe[Nat]],end:Memory,final:Nat,
        run:Run[r.memory,b,count,0,bag,index,items,end,final],
        prior:JointObservation[h,r,edges],cells:CellTable,agreement:CellAgreement(h,r.memory,cells),
        objects:Fn[Nat,Bool],live:ObjectLive(h,r.memory,objects),
        counted_apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],And[Eq[q==bag,False],Eq[q==b,False]]]],
        resident_apart:Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],And[
            Eq[r.block_of(r.read(q))==bag,False],Eq[r.block_of(r.read(q))==b,False]]]],
        cell_apart:Pi[Nat,lambda q:Fn[Eq[cells.known(q),True],And[Eq[cells.block(q)==bag,False],Eq[cells.block(q)==b,False]]]],
        object_apart:Pi[Nat,lambda q:Fn[Eq[objects(q),True],And[Eq[q==bag,False],Eq[q==b,False]]]])->And[
            JointObservation[h,Image(retired_memory(end,b),r.block_of,r.read),edges],
            And[RegistryHistory[r,Image(retired_memory(end,b),r.block_of,r.read)],
                And[CellAgreement(h,retired_memory(end,b),cells),ObjectLive(h,retired_memory(end,b),objects)]]]:
    m=retired_memory(end,b)
    words:CountWords(h,m)=lambda q:lambda yes:trans(
        after_private(r.memory,b,count,bag,index,items,end,final,run,q,0,counted_apart(q)(yes)),prior.heap.words(q)(yes))
    frame:Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],Eq[physical_live(m,r.block_of,r.read(q)),physical_live(r.memory,r.block_of,r.read(q))]]]=lambda q:lambda nz:cong(
        lambda word:not is_gone(word),after_private(r.memory,b,count,bag,index,items,end,final,run,r.block_of(r.read(q)),0,resident_apart(q)(nz)))
    action=ResidentFrame(m)
    observed:JointObservation[h,Image(m,r.block_of,r.read),edges]=JointObserved(
        Observed(prior.heap.good,words,prior.heap.graph),step_residents(r,action,frame,prior.resident))
    cell_words:CellAgreement(h,m,cells)=lambda q:lambda known:Both(agreement(q)(known).left,
        trans(cong(lambda word:not is_gone(word),after_private(r.memory,b,count,bag,index,items,end,final,run,cells.block(q),0,cell_apart(q)(known))),agreement(q)(known).right))
    return Both(observed,Both(Next(action,frame,Stop()),Both(cell_words,
        lambda q:roster_frame(h,r.memory,m,objects,live,q,lambda yes:after_private(r.memory,b,count,bag,index,items,end,final,run,q,0,object_apart(q)(yes))))))
