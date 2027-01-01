"""Preserve the exact completed-cell roster during raw and ordinary operations.

Separation is checked on each admitted raw birth/release identity; ordinary
count and field changes preserve cell storage and liveness by construction.
This is a frame over the existing physical lifecycle, not a final-state
agreement premise.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Type,nonneg,suc,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,List,Unit,trans,sym,monus
from pcc.proof.memory import Count
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap,Allocate,Dispose,Acquire,Release,perform
from pcc.proof.gc_refcount_word_agreement import flipped_false
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement,birth_other_storage
from pcc.proof.gc_registry_source_history import Registry,Image,initialized_created,released
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,Lifecycle,LifecycleEnd,OrdinarySegment,RawBirthStep,RawTerminalStep,CheckedRetained,CheckedDropped,lifecycle_observed
from pcc.proof.gc_lifecycle_live_identity import ordinary_live_same
from pcc.proof.gc_ordinary_registry_frame import history_storage_frame,same_storage_word
from pcc.proof.managed_registry_heap import other_storage_unchanged
from pcc.proof.checked_count_words_source import checked_retain,checked_drop


def Apart(cells:CellTable,v:Nat)->Type:
    return Pi[Nat,lambda q:Fn[Eq[cells.known(q),True],Eq[cells.block(q)==v,False]]]


def Separated(h:Heap,r:Registry,edges:List[Edge],end:Heap,final:Registry,last:List[Edge],
        history:Lifecycle[h,r,edges,end,final,last],cells:CellTable)->Type:
    match history:
        case LifecycleEnd():return Unit
        case OrdinarySegment(middle,memory,es,_,rest):
            return Separated(middle,Image(memory,r.block_of,r.read),es,end,final,last,rest,cells)
        case RawBirthStep(size,keys,slot,key,_,_,_,_,_,rest):
            return And[Apart(cells,r.memory.next),Separated(perform(h,Allocate(r.memory.next)),
                initialized_created(r,keys,size,slot,key),edges,end,final,last,rest,cells)]
        case RawTerminalStep(v,bits,origin,home,_,_,_,_,_,rest):
            return And[Apart(cells,v),Separated(perform(h,Dispose(v)),released(r,v,bits,origin,home),
                edges,end,final,last,rest,cells)]
        case CheckedRetained(v,_,_,rest):
            return Separated(perform(h,Acquire(v)),Image(checked_retain(r.memory,v,h.counts(v)),r.block_of,r.read),
                edges,end,final,last,rest,cells)
        case CheckedDropped(v,_,_,rest):
            return Separated(perform(h,Release(v)),Image(checked_drop(r.memory,v,h.counts(v)),r.block_of,r.read),
                edges,end,final,last,rest,cells)


def raw_birth_other(h:Heap,v:Nat,q:Nat,apart:Eq[q==v,False])->Eq[perform(h,Allocate(v)).live(q),h.live(q)]:
    return rewrite(flipped_false(q,v,apart),Refl())


def raw_dispose_other(h:Heap,v:Nat,q:Nat,apart:Eq[q==v,False])->Eq[perform(h,Dispose(v)).live(q),h.live(q)]:
    return rewrite(flipped_false(q,v,apart),Refl())


def legacy_cells(h:Heap,r:Registry,edges:List[Edge],end:Heap,final:Registry,last:List[Edge],
        history:Lifecycle[h,r,edges,end,final,last],initial:JointObservation[h,r,edges],
        cells:CellTable,prior:CellAgreement(h,r.memory,cells),
        apart:Separated(h,r,edges,end,final,last,history,cells))->CellAgreement(end,final.memory,cells):
    match history:
        case LifecycleEnd():return prior
        case OrdinarySegment(middle,memory,es,part,rest):
            nxt=Image(memory,r.block_of,r.read)
            one:Lifecycle[h,r,edges,middle,nxt,es]=OrdinarySegment(middle,memory,es,part,LifecycleEnd())
            after=lifecycle_observed(h,r,edges,middle,nxt,es,initial,one).left
            frame:CellAgreement(middle,memory,cells)=lambda q:lambda known:Both(
                trans(ordinary_live_same(h,r.memory,edges,middle,memory,es,part,cells.block(q)),prior(q)(known).left),
                trans(history_storage_frame(h,r.memory,edges,middle,memory,es,initial.heap,part,cells.block,q),prior(q)(known).right))
            return legacy_cells(middle,nxt,es,end,final,last,rest,after,cells,frame,apart)
        case RawBirthStep(size,keys,slot,key,bits,home,fresh,valid,cut,rest):
            middle=perform(h,Allocate(r.memory.next))
            nxt=initialized_created(r,keys,size,slot,key)
            one:Lifecycle[h,r,edges,middle,nxt,edges]=RawBirthStep(size,keys,slot,key,bits,home,fresh,valid,cut,LifecycleEnd())
            after=lifecycle_observed(h,r,edges,middle,nxt,edges,initial,one).left
            frame:CellAgreement(middle,nxt.memory,cells)=lambda q:lambda known:Both(
                trans(raw_birth_other(h,r.memory.next,cells.block(q),apart.left(q)(known)),prior(q)(known).left),
                trans(birth_other_storage(r.memory,size,cells.block,q,apart.left(q)(known)),prior(q)(known).right))
            return legacy_cells(middle,nxt,edges,end,final,last,rest,after,cells,frame,apart.right)
        case RawTerminalStep(v,bits,origin,home,live,zero,unrooted,none,cut,rest):
            middle=perform(h,Dispose(v))
            nxt=released(r,v,bits,origin,home)
            one:Lifecycle[h,r,edges,middle,nxt,edges]=RawTerminalStep(v,bits,origin,home,live,zero,unrooted,none,cut,LifecycleEnd())
            after=lifecycle_observed(h,r,edges,middle,nxt,edges,initial,one).left
            frame:CellAgreement(middle,nxt.memory,cells)=lambda q:lambda known:Both(
                trans(raw_dispose_other(h,v,cells.block(q),apart.left(q)(known)),prior(q)(known).left),
                trans(other_storage_unchanged(r.memory,v,cells.block,q,apart.left(q)(known)),prior(q)(known).right))
            return legacy_cells(middle,nxt,edges,end,final,last,rest,after,cells,frame,apart.right)
        case CheckedRetained(v,live,nonwrap,rest):
            middle=perform(h,Acquire(v))
            nxt=Image(checked_retain(r.memory,v,h.counts(v)),r.block_of,r.read)
            one:Lifecycle[h,r,edges,middle,nxt,edges]=CheckedRetained(v,live,nonwrap,LifecycleEnd())
            after=lifecycle_observed(h,r,edges,middle,nxt,edges,initial,one).left
            frame:CellAgreement(middle,nxt.memory,cells)=lambda q:lambda known:Both(prior(q)(known).left,
                trans(same_storage_word(r.memory,v,0,Count(nonneg(h.counts(v))),Count(nonneg(suc(h.counts(v)))),
                    initial.heap.words(v)(live),Refl(),Refl(),cells.block,q),prior(q)(known).right))
            return legacy_cells(middle,nxt,edges,end,final,last,rest,after,cells,frame,apart)
        case CheckedDropped(v,owned,positive,rest):
            middle=perform(h,Release(v))
            nxt=Image(checked_drop(r.memory,v,h.counts(v)),r.block_of,r.read)
            one:Lifecycle[h,r,edges,middle,nxt,edges]=CheckedDropped(v,owned,positive,LifecycleEnd())
            after=lifecycle_observed(h,r,edges,middle,nxt,edges,initial,one).left
            live=initial.heap.good.owned(v)(owned)
            frame:CellAgreement(middle,nxt.memory,cells)=lambda q:lambda known:Both(prior(q)(known).left,
                trans(same_storage_word(r.memory,v,0,Count(nonneg(h.counts(v))),Count(nonneg(monus(h.counts(v),1))),
                    initial.heap.words(v)(live),Refl(),Refl(),cells.block,q),prior(q)(known).right))
            return legacy_cells(middle,nxt,edges,end,final,last,rest,after,cells,frame,apart)
