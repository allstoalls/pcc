"""Freeing disjoint private metadata preserves the managed heap observation.

This applies to deferred FIFO records, survivor pointer arrays, and
private marker bytes. The actual raw block's end is separate from any
object deallocation: no counted object, published registry resident,
or known slab-cell identity may alias it. The frame is derived from
that one physical free, rather than an unchanged-heap assumption.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,Bool,rewrite
from pcc.proof.prelude import Eq,List,And,Both,Tt,Refl,trans,sym,cong
from pcc.proof.memory import Memory,Cell,At,Done,free,is_gone
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory,ResidentFrame,Next,Stop,step_residents
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,JointObserved
from pcc.proof.gc_ordinary_physical_history import Observed
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_callback_append_frame import roster_frame
from pcc.proof.managed_registry_heap import retired_memory,other_storage_unchanged
from pcc.proof.collector_refinement import otherwise


def free_word(m:Memory,b:Nat,q:Nat,o:Nat,apart:Eq[q==b,False])->Eq[retired_memory(m,b).heap(q)(o),m.heap(q)(o)]:
    return rewrite(apart,Refl())


def private_free(h:Heap,r:Registry,edges:List[Edge],cells:CellTable,b:Nat,
        prior:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),
        objects:Fn[Nat,Bool],live:ObjectLive(h,r.memory,objects),present:Eq[is_gone(r.memory.heap(b)(0)),False],
        counted_apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[q==b,False]]],
        resident_apart:Pi[Nat,lambda key:Fn[Eq[r.read(key)==0,False],Eq[r.block_of(r.read(key))==b,False]]],
        cell_apart:Pi[Nat,lambda key:Fn[Eq[cells.known(key),True],Eq[cells.block(key)==b,False]]],
        object_apart:Pi[Nat,lambda q:Fn[Eq[objects(q),True],Eq[q==b,False]]])->And[
            Eq[free(r.memory,At(b,0)),Done(retired_memory(r.memory,b),Tt())],
            And[JointObservation[h,Image(retired_memory(r.memory,b),r.block_of,r.read),edges],
                And[CellAgreement(h,retired_memory(r.memory,b),cells),
                    And[ObjectLive(h,retired_memory(r.memory,b),objects),RegistryHistory[r,Image(retired_memory(r.memory,b),r.block_of,r.read)]]]]]:
    memory=retired_memory(r.memory,b)
    words:CountWords(h,memory)=lambda q:lambda yes:trans(free_word(r.memory,b,q,0,counted_apart(q)(yes)),prior.heap.words(q)(yes))
    frame=ResidentFrame(memory)
    resident=step_residents(r,frame,lambda key:lambda nz:other_storage_unchanged(r.memory,b,r.block_of,r.read(key),resident_apart(key)(nz)),prior.resident)
    observed:JointObservation[h,Image(memory,r.block_of,r.read),edges]=JointObserved(Observed(prior.heap.good,words,prior.heap.graph),resident)
    cell:CellAgreement(h,memory,cells)=lambda key:lambda known:Both(agreement(key)(known).left,
        trans(other_storage_unchanged(r.memory,b,cells.block,key,cell_apart(key)(known)),agreement(key)(known).right))
    return Both(otherwise(present,Refl()),Both(observed,Both(cell,Both(
        lambda q:roster_frame(h,r.memory,memory,objects,live,q,lambda yes:free_word(r.memory,b,q,0,object_apart(q)(yes))),
        Next(frame,lambda key:lambda nz:other_storage_unchanged(r.memory,b,r.block_of,r.read(key),resident_apart(key)(nz)),Stop())))))
