"""The actual pending-pair detach preserves the whole ordinary heap cut.

Source reads and saves the original queue head, clears both stack-pair
words, and only then enters the FIFO owner loop. Frame each managed
observation from those two stores. The caller supplies the exact pair
at this cut (pair transport from its opening and all appends is separate).
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,rewrite
from pcc.proof.prelude import Eq,Refl,List,And,Both,trans,cong
from pcc.proof.memory import Memory,Ptr,At,Null,Link,Done,is_gone,put
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap
from pcc.proof.collector_refinement import and_false
from pcc.proof.root_transfer import put_away
from pcc.proof.gc_registry_source_history import Registry,Image,ResidentFrame,Next,Stop,step_residents,RegistryHistory
from pcc.proof.managed_registry_heap import physical_live
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_ordinary_physical_history import Observed
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,JointObserved
from pcc.proof.gc_private_tail_named_frame import suffix_frame
from pcc.proof.gc_callback_append_frame import roster_frame
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,QueueApart,head
from pcc.proof.gc_deferred_queue_detach import detached,actual_detach
from pcc.proof.deferred_queue_words_source import detach_queue
from pcc.proof.gc_deferred_fifo_state import PendingFIFO,AtFIFO


def detach_outside(m:Memory,p:Nat,q:Nat,o:Nat,apart:Eq[q==p,False])->Eq[detached(m,p).heap(q)(o),m.heap(q)(o)]:
    return trans(put_away(put(m,At(p,0),0,Link(Null())),p,8,Link(Null()),q,o,rewrite(apart,and_false(o==8))),
        put_away(m,p,0,Link(Null()),q,o,rewrite(apart,and_false(o==0))))


def observed_detach(bag:Nat,pair:Nat,rows:List[QueueRow],survivors:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        objects:Fn[Nat,Bool],pending:PendingFIFO[bag,rows,rows,survivors,h,r,edges,cells,objects],
        tail:Ptr,first:Eq[r.memory.heap(pair)(0),Link(head(rows))],last:Eq[r.memory.heap(pair)(8),Link(tail)],
        queue_apart:QueueApart(pair,rows),bag_apart:Eq[bag==pair,False],
        counted_apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[q==pair,False]]],
        resident_apart:Pi[Nat,lambda key:Fn[Eq[r.read(key)==0,False],Eq[r.block_of(r.read(key))==pair,False]]],
        cell_apart:Pi[Nat,lambda key:Fn[Eq[cells.known(key),True],Eq[cells.block(key)==pair,False]]],
        object_apart:Pi[Nat,lambda q:Fn[Eq[objects(q),True],Eq[q==pair,False]]])->And[
            Eq[detach_queue(r.memory,At(pair,0)),Done(detached(r.memory,pair),head(rows))],
            And[PendingFIFO[bag,rows,rows,survivors,h,Image(detached(r.memory,pair),r.block_of,r.read),edges,cells,objects],
                RegistryHistory[r,Image(detached(r.memory,pair),r.block_of,r.read)]]]:
    real=actual_detach(r.memory,pair,rows,tail,pending.queue,queue_apart,first,last)
    m=detached(r.memory,pair)
    words:CountWords(h,m)=lambda q:lambda yes:trans(detach_outside(r.memory,pair,q,0,counted_apart(q)(yes)),pending.observed.heap.words(q)(yes))
    frame:Pi[Nat,lambda key:Fn[Eq[r.read(key)==0,False],Eq[physical_live(m,r.block_of,r.read(key)),
        physical_live(r.memory,r.block_of,r.read(key))]]]=lambda key:lambda nz:cong(lambda word:not is_gone(word),
            detach_outside(r.memory,pair,r.block_of(r.read(key)),0,resident_apart(key)(nz)))
    action=ResidentFrame(m)
    observed:JointObservation[h,Image(m,r.block_of,r.read),edges]=JointObserved(
        Observed(pending.observed.heap.good,words,pending.observed.heap.graph),
        step_residents(r,action,frame,pending.observed.resident))
    agreed:CellAgreement(h,m,cells)=lambda key:lambda known:Both(pending.agreed(key)(known).left,
        trans(cong(lambda word:not is_gone(word),detach_outside(r.memory,pair,cells.block(key),0,cell_apart(key)(known))),
            pending.agreed(key)(known).right))
    live:ObjectLive(h,m,objects)=lambda q:roster_frame(h,r.memory,m,objects,pending.live,q,
        lambda yes:detach_outside(r.memory,pair,q,0,object_apart(q)(yes)))
    array=suffix_frame(r.memory,m,bag,0,0,survivors,pending.array,lambda o:detach_outside(r.memory,pair,bag,o,bag_apart))
    return Both(real.left,Both(AtFIFO(observed,agreed,live,real.right.left,array,pending.budget),Next(action,frame,Stop())))
