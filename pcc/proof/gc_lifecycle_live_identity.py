"""Actual object-roster liveness along the combined raw/ordinary history.

The tracked logical identity set grows exactly at admitted initialized
raw birth. Terminal release removes that identity's storage, not its
history. All other admitted count and field operations preserve the
object set and physical liveness. The initial roster must be the
actual managed-object roster; other lifecycle categories remain open.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,nonneg,suc
from pcc.proof.prelude import Eq,Refl,List,trans,sym,cong,monus
from pcc.proof.memory import Memory,Count
from pcc.proof.collection import Edge
from pcc.proof.collector_verdict import from_object,join
from pcc.proof.heap_safety import Heap,Acquire,Release,Allocate,Dispose,perform,with_one
from pcc.proof.refcount_word_history_source import retained_word,dropped_word
from pcc.proof.field_rebind_words_source import published_word
from pcc.proof.root_publication_word_source import published_root
from pcc.proof.gc_field_publish_word_agreement import publish_state
from pcc.proof.gc_ordinary_physical_history import PhysicalHistory,PhysicalEnd,CountRetained,CountDropped,FieldPublished,RootPublished
from pcc.proof.gc_ordinary_registry_frame import history_storage_frame,same_storage_word
from pcc.proof.gc_registry_source_history import Registry,Image,initialized_created,released
from pcc.proof.checked_count_words_source import checked_retain,checked_drop
from pcc.proof.gc_raw_live_identity import ObjectLive,birth_live_identity,retirement_live_identity
from pcc.proof.gc_raw_ordinary_lifecycle import (
    JointObservation,Lifecycle,LifecycleEnd,OrdinarySegment,RawBirthStep,RawTerminalStep,CheckedRetained,CheckedDropped,lifecycle_observed,
)


def ordinary_live_same(h:Heap,m:Memory,edges:List[Edge],end:Heap,final:Memory,final_edges:List[Edge],
        history:PhysicalHistory[h,m,edges,end,final,final_edges],q:Nat)->Eq[end.live(q),h.live(q)]:
    match history:
        case PhysicalEnd():return Refl()
        case CountRetained(v,_,_,_,rest):
            return ordinary_live_same(perform(h,Acquire(v)),retained_word(m,v,h.counts(v)),edges,end,final,final_edges,rest,q)
        case CountDropped(v,_,_,rest):
            return ordinary_live_same(perform(h,Release(v)),dropped_word(m,v,h.counts(v)),edges,end,final,final_edges,rest,q)
        case RootPublished(k,d,o,old,new,slots,xs,ys,edit,other,ledger,different,apart,rest):
            return ordinary_live_same(h,published_root(m,d,o,new),edges,end,final,final_edges,rest,q)
        case FieldPublished(source,xs,more,shape,k,d,o,old,new,slots,ys,edit,live,credit,apart,rest):
            match shape:
                case Refl():
                    return ordinary_live_same(publish_state(h,source,old,new),published_word(m,d,o,new),
                        join(from_object(source,ys),more),end,final,final_edges,rest,q)


def roster_after(h:Heap,r:Registry,edges:List[Edge],end:Heap,final:Registry,final_edges:List[Edge],
        history:Lifecycle[h,r,edges,end,final,final_edges],objects:Fn[Nat,Bool])->Fn[Nat,Bool]:
    match history:
        case LifecycleEnd():return objects
        case OrdinarySegment(middle,memory,next_edges,part,rest):
            return roster_after(middle,Image(memory,r.block_of,r.read),next_edges,end,final,final_edges,rest,objects)
        case RawBirthStep(size,keys,slot,key,bits,home,fresh,valid,cut,rest):
            return roster_after(perform(h,Allocate(r.memory.next)),initialized_created(r,keys,size,slot,key),
                edges,end,final,final_edges,rest,with_one(objects,r.memory.next))
        case RawTerminalStep(v,bits,origin,home,live,zero,unrooted,none,cut,rest):
            return roster_after(perform(h,Dispose(v)),released(r,v,bits,origin,home),edges,end,final,final_edges,rest,objects)
        case CheckedRetained(v,live,nonwrap,rest):
            return roster_after(perform(h,Acquire(v)),Image(checked_retain(r.memory,v,h.counts(v)),r.block_of,r.read),
                edges,end,final,final_edges,rest,objects)
        case CheckedDropped(v,owned,positive,rest):
            return roster_after(perform(h,Release(v)),Image(checked_drop(r.memory,v,h.counts(v)),r.block_of,r.read),
                edges,end,final,final_edges,rest,objects)


def lifecycle_live(h:Heap,r:Registry,edges:List[Edge],end:Heap,final:Registry,final_edges:List[Edge],
        history:Lifecycle[h,r,edges,end,final,final_edges],objects:Fn[Nat,Bool],
        initial:JointObservation[h,r,edges],prior:ObjectLive(h,r.memory,objects))->ObjectLive(
            end,final.memory,roster_after(h,r,edges,end,final,final_edges,history,objects)):
    match history:
        case LifecycleEnd():return prior
        case OrdinarySegment(middle,memory,next_edges,part,rest):
            nxt=Image(memory,r.block_of,r.read)
            one:Lifecycle[h,r,edges,middle,nxt,next_edges]=OrdinarySegment(middle,memory,next_edges,part,LifecycleEnd())
            proof=lifecycle_observed(h,r,edges,middle,nxt,next_edges,initial,one)
            current:ObjectLive(middle,memory,objects)=lambda q:trans(ordinary_live_same(h,r.memory,edges,middle,memory,next_edges,part,q),
                trans(prior(q),sym(cong(lambda live:objects(q) and live,history_storage_frame(h,r.memory,edges,middle,memory,next_edges,
                    initial.heap,part,lambda x:x,q)))))
            return lifecycle_live(middle,nxt,next_edges,end,final,final_edges,rest,objects,proof.left,current)
        case RawBirthStep(size,keys,slot,key,bits,home,fresh,valid,cut,rest):
            middle=perform(h,Allocate(r.memory.next))
            nxt=initialized_created(r,keys,size,slot,key)
            one:Lifecycle[h,r,edges,middle,nxt,edges]=RawBirthStep(size,keys,slot,key,bits,home,fresh,valid,cut,LifecycleEnd())
            proof=lifecycle_observed(h,r,edges,middle,nxt,edges,initial,one)
            current:ObjectLive(middle,nxt.memory,with_one(objects,r.memory.next))=lambda q:birth_live_identity(h,r.memory,size,objects,prior,q)
            return lifecycle_live(middle,nxt,edges,end,final,final_edges,rest,with_one(objects,r.memory.next),proof.left,current)
        case RawTerminalStep(v,bits,origin,home,live,zero,unrooted,none,cut,rest):
            middle=perform(h,Dispose(v))
            nxt=released(r,v,bits,origin,home)
            one:Lifecycle[h,r,edges,middle,nxt,edges]=RawTerminalStep(v,bits,origin,home,live,zero,unrooted,none,cut,LifecycleEnd())
            proof=lifecycle_observed(h,r,edges,middle,nxt,edges,initial,one)
            current:ObjectLive(middle,nxt.memory,objects)=lambda q:retirement_live_identity(h,r.memory,v,objects,prior,q)
            return lifecycle_live(middle,nxt,edges,end,final,final_edges,rest,objects,proof.left,current)
        case CheckedRetained(v,live,nonwrap,rest):
            middle=perform(h,Acquire(v))
            nxt=Image(checked_retain(r.memory,v,h.counts(v)),r.block_of,r.read)
            one:Lifecycle[h,r,edges,middle,nxt,edges]=CheckedRetained(v,live,nonwrap,LifecycleEnd())
            proof=lifecycle_observed(h,r,edges,middle,nxt,edges,initial,one)
            current:ObjectLive(middle,nxt.memory,objects)=lambda q:trans(prior(q),sym(cong(lambda alive:objects(q) and alive,
                same_storage_word(r.memory,v,0,Count(nonneg(h.counts(v))),Count(nonneg(suc(h.counts(v)))),
                    initial.heap.words(v)(live),Refl(),Refl(),lambda x:x,q))))
            return lifecycle_live(middle,nxt,edges,end,final,final_edges,rest,objects,proof.left,current)
        case CheckedDropped(v,owned,positive,rest):
            middle=perform(h,Release(v))
            nxt=Image(checked_drop(r.memory,v,h.counts(v)),r.block_of,r.read)
            one:Lifecycle[h,r,edges,middle,nxt,edges]=CheckedDropped(v,owned,positive,LifecycleEnd())
            proof=lifecycle_observed(h,r,edges,middle,nxt,edges,initial,one)
            live=initial.heap.good.owned(v)(owned)
            current:ObjectLive(middle,nxt.memory,objects)=lambda q:trans(prior(q),sym(cong(lambda alive:objects(q) and alive,
                same_storage_word(r.memory,v,0,Count(nonneg(h.counts(v))),Count(nonneg(monus(h.counts(v),1))),
                    initial.heap.words(v)(live),Refl(),Refl(),lambda x:x,q))))
            return lifecycle_live(middle,nxt,edges,end,final,final_edges,rest,objects,proof.left,current)
