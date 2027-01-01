"""Admitted historical object identities stay below the actual memory top.

Both raw and cell births use the next logical allocation identity, not
the machine address. Counts, field changes and terminal return do not
advance it. Thus the allocated-object bound needed by actual marker
scratch-word preservation follows from the combined lifecycle; only the
initial allocation roster bound and scratch-allocation separation
remain external witnesses.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Type,linear,suc
from pcc.proof.prelude import Eq,Refl,List,Inl,Inr
from pcc.proof.memory import Memory
from pcc.proof.collection import Edge,or_cases
from pcc.proof.collector_verdict import join,from_object
from pcc.proof.heap_safety import Heap,Allocate,Dispose,Acquire,Release,perform,with_one
from pcc.proof.gc_ordinary_physical_history import PhysicalHistory,PhysicalEnd,CountRetained,CountDropped,FieldPublished,RootPublished
from pcc.proof.refcount_word_history_source import retained_word,dropped_word
from pcc.proof.field_rebind_words_source import published_word
from pcc.proof.root_publication_word_source import published_root
from pcc.proof.gc_field_publish_word_agreement import publish_state
from pcc.proof.gc_raw_ordinary_lifecycle import Lifecycle,LifecycleEnd,OrdinarySegment,RawBirthStep,RawTerminalStep,CheckedRetained,CheckedDropped
from pcc.proof.gc_registry_source_history import Registry,Image,initialized_created,released
from pcc.proof.gc_lifecycle_live_identity import roster_after
from pcc.proof.checked_count_words_source import checked_retain,checked_drop
from pcc.proof.gc_mixed_cell_lifecycle import Mixed,MixedEnd,Legacy,CellBirth,CellReturn
from pcc.proof.gc_mixed_lifecycle_live import mixed_roster
from pcc.proof.gc_cell_roster_agreement import CellTable,publish_at,retire_at
from pcc.proof.raw_birth_header_source import birth_header
from pcc.proof.managed_registry_heap import retired_memory
from pcc.proof.arithmetic import nat_eq_true


def Bounded(objects:Fn[Nat,Bool],top:Nat)->Type:
    return Pi[Nat,lambda q:Fn[Eq[objects(q),True],Eq[q<top,True]]]


def ordinary_top(h:Heap,m:Memory,edges:List[Edge],end:Heap,final:Memory,last:List[Edge],
        history:PhysicalHistory[h,m,edges,end,final,last])->Eq[final.next,m.next]:
    match history:
        case PhysicalEnd():return Refl()
        case CountRetained(v,_,_,_,rest):
            return ordinary_top(perform(h,Acquire(v)),retained_word(m,v,h.counts(v)),edges,end,final,last,rest)
        case CountDropped(v,_,_,rest):
            return ordinary_top(perform(h,Release(v)),dropped_word(m,v,h.counts(v)),edges,end,final,last,rest)
        case RootPublished(k,b,o,old,new,slots,xs,ys,edit,other,ledger,different,apart,rest):
            return ordinary_top(h,published_root(m,b,o,new),edges,end,final,last,rest)
        case FieldPublished(s,xs,more,shape,k,b,o,old,new,slots,ys,edit,live,credit,apart,rest):
            match shape:
                case Refl():return ordinary_top(publish_state(h,s,old,new),published_word(m,b,o,new),
                    join(from_object(s,ys),more),end,final,last,rest)


def larger(objects:Fn[Nat,Bool],top:Nat,bound:Bounded(objects,top),q:Nat,yes:Eq[with_one(objects,top)(q),True])->Eq[q<suc(top),True]:
    match or_cases(top==q,objects(q),yes):
        case Inl(new):return linear(nat_eq_true(top,q,new))
        case Inr(old):return linear(bound(q)(old))


def legacy_bounded(h:Heap,r:Registry,edges:List[Edge],end:Heap,final:Registry,last:List[Edge],
        history:Lifecycle[h,r,edges,end,final,last],objects:Fn[Nat,Bool],prior:Bounded(objects,r.memory.next))->Bounded(
            roster_after(h,r,edges,end,final,last,history,objects),final.memory.next):
    match history:
        case LifecycleEnd():return prior
        case OrdinarySegment(middle,memory,es,part,rest):
            current:Bounded(objects,memory.next)=lambda q:lambda yes:linear(ordinary_top(h,r.memory,edges,middle,memory,es,part),prior(q)(yes))
            return legacy_bounded(middle,Image(memory,r.block_of,r.read),es,end,final,last,rest,objects,current)
        case RawBirthStep(size,keys,slot,key,bits,home,fresh,valid,cut,rest):
            return legacy_bounded(perform(h,Allocate(r.memory.next)),initialized_created(r,keys,size,slot,key),edges,end,final,last,rest,
                with_one(objects,r.memory.next),lambda q:lambda yes:larger(objects,r.memory.next,prior,q,yes))
        case RawTerminalStep(v,bits,origin,home,live,zero,unrooted,none,cut,rest):
            return legacy_bounded(perform(h,Dispose(v)),released(r,v,bits,origin,home),edges,end,final,last,rest,objects,prior)
        case CheckedRetained(v,live,nonwrap,rest):
            return legacy_bounded(perform(h,Acquire(v)),Image(checked_retain(r.memory,v,h.counts(v)),r.block_of,r.read),edges,end,final,last,rest,objects,prior)
        case CheckedDropped(v,owned,positive,rest):
            return legacy_bounded(perform(h,Release(v)),Image(checked_drop(r.memory,v,h.counts(v)),r.block_of,r.read),edges,end,final,last,rest,objects,prior)


def mixed_bounded(h:Heap,r:Registry,edges:List[Edge],cells:CellTable,end:Heap,final:Registry,last:List[Edge],out:CellTable,
        history:Mixed[h,r,edges,cells,end,final,last,out],objects:Fn[Nat,Bool],prior:Bounded(objects,r.memory.next))->Bounded(
            mixed_roster(h,r,edges,cells,end,final,last,out,history,objects),final.memory.next):
    match history:
        case MixedEnd():return prior
        case Legacy(middle,nxt,es,part,apart,rest):
            return mixed_bounded(middle,nxt,es,cells,end,final,last,out,rest,
                roster_after(h,r,edges,middle,nxt,es,part,objects),legacy_bounded(h,r,edges,middle,nxt,es,part,objects,prior))
        case CellBirth(size,key,fresh,valid,private,distinct,raw_distinct,rest):
            return mixed_bounded(perform(h,Allocate(r.memory.next)),Image(birth_header(r.memory,size),r.block_of,r.read),
                edges,publish_at(cells,key,r.memory.next),end,final,last,out,rest,with_one(objects,r.memory.next),
                lambda q:lambda yes:larger(objects,r.memory.next,prior,q,yes))
        case CellReturn(key,known,live,zero,unrooted,none,distinct,raw_distinct,rest):
            return mixed_bounded(perform(h,Dispose(cells.block(key))),Image(retired_memory(r.memory,cells.block(key)),r.block_of,r.read),
                edges,retire_at(cells,key),end,final,last,out,rest,objects,prior)
