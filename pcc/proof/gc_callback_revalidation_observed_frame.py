"""Transport the same counted observation over actual revalidation metadata.

The array and raw record cells do not own strong references. The node
flag write is metadata, too. Each admitted source write changes a
non-Gone word, is disjoint from every live object header, and preserves
the actual registry's physical residents and the model graph. Hence the
post-revalidation memory can supply RecordsWords without postulating a
second independent heap observation.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,Bool,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,List,trans
from pcc.proof.memory import Memory,Ptr,At,Null,Cell,Link,Count,Flags,State,Bits,flags_or,same_ptr,put,is_gone
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_ordinary_physical_history import Observed
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,JointObserved,join_registries
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory,HeaderFrame,Next,Stop,step_residents
from pcc.proof.gc_ordinary_registry_frame import same_storage_word
from pcc.proof.managed_registry_heap import physical_live
from pcc.proof.root_transfer import put_away
from pcc.proof.callback_hold_ownership_source import Captured,EmptyRecord,valid
from pcc.proof.callback_revalidation_writes_source import blank,dropped,finalized_zero,revalidate_write


def metadata_write(h:Heap,r:Registry,edges:List[Edge],b:Nat,o:Nat,old:Cell,new:Cell,
        read:Eq[r.memory.heap(b)(o),old],old_live:Eq[is_gone(old),False],new_live:Eq[is_gone(new),False],
        apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[same_ptr(At(q,0),At(b,o)),False]]],
        prior:JointObservation[h,r,edges])->And[
            JointObservation[h,Image(put(r.memory,At(b,o),0,new),r.block_of,r.read),edges],
            RegistryHistory[r,Image(put(r.memory,At(b,o),0,new),r.block_of,r.read)]]:
    nxt=put(r.memory,At(b,o),0,new)
    words:CountWords(h,nxt)=lambda q:lambda live:trans(put_away(r.memory,b,o,new,q,0,apart(q)(live)),prior.heap.words(q)(live))
    frame:Pi[Nat,lambda k:Eq[physical_live(nxt,r.block_of,k),physical_live(r.memory,r.block_of,k)]]=lambda k:same_storage_word(
        r.memory,b,o,old,new,read,old_live,new_live,r.block_of,k)
    action=HeaderFrame(nxt)
    return Both(JointObserved(Observed(prior.heap.good,words,prior.heap.graph),step_residents(r,action,frame,prior.resident)),
        Next(action,frame,Stop()))


def empty_observed(h:Heap,r:Registry,edges:List[Edge],desk:Nat,start:Nat,b:Nat,i:Nat,old:Ptr,
        row:Eq[r.memory.heap(desk)(start+i*8),Link(old)],
        array_apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[same_ptr(At(q,0),At(desk,start+i*8)),False]]],
        prior:JointObservation[h,r,edges])->And[
            JointObservation[h,Image(blank(r.memory,desk,start,i),r.block_of,r.read),edges],
            RegistryHistory[r,Image(blank(r.memory,desk,start,i),r.block_of,r.read)]]:
    return metadata_write(h,r,edges,desk,start+i*8,Link(old),Link(Null()),row,Refl(),Refl(),array_apart,prior)


def rejected_observed(h:Heap,r:Registry,edges:List[Edge],desk:Nat,start:Nat,b:Nat,i:Nat,
        q:Nat,saved:Nat,current:Nat,owner:Nat,held:Bool,retire:Bool,zero:Bool,f:Flags,
        rejected:Eq[valid(Captured(q,saved,current,owner,held,retire)),False],old:Ptr,old_state:Nat,
        row:Eq[r.memory.heap(desk)(start+i*8),Link(old)],state:Eq[r.memory.heap(b)(i*16+8),Count(nonneg(old_state))],
        distinct:Eq[same_ptr(At(b,i*16+8),At(desk,start+i*8)),False],
        array_apart:Pi[Nat,lambda v:Fn[Eq[h.live(v),True],Eq[same_ptr(At(v,0),At(desk,start+i*8)),False]]],
        record_apart:Pi[Nat,lambda v:Fn[Eq[h.live(v),True],Eq[same_ptr(At(v,0),At(b,i*16+8)),False]]],
        prior:JointObservation[h,r,edges])->And[
            JointObservation[h,Image(revalidate_write(r.memory,desk,start,b,i,Captured(q,saved,current,owner,held,retire),zero,f),r.block_of,r.read),edges],
            RegistryHistory[r,Image(revalidate_write(r.memory,desk,start,b,i,Captured(q,saved,current,owner,held,retire),zero,f),r.block_of,r.read)]]:
    a=empty_observed(h,r,edges,desk,start,b,i,old,row,array_apart,prior)
    middle=Image(blank(r.memory,desk,start,i),r.block_of,r.read)
    still=trans(put_away(r.memory,desk,start+i*8,Link(Null()),b,i*16+8,distinct),state)
    z=metadata_write(h,middle,edges,b,i*16+8,Count(nonneg(old_state)),Count(nonneg(2)),still,Refl(),Refl(),record_apart,a.left)
    end=Image(dropped(r.memory,desk,start,b,i),r.block_of,r.read)
    return rewrite(rejected,Both(z.left,join_registries(r,middle,end,a.right,z.right)))


def accepted_observed(h:Heap,r:Registry,edges:List[Edge],desk:Nat,start:Nat,b:Nat,i:Nat,
        q:Nat,saved:Nat,current:Nat,owner:Nat,held:Bool,retire:Bool,zero:Bool,f:Flags,
        accepted:Eq[valid(Captured(q,saved,current,owner,held,retire)),True],
        flag:Eq[r.memory.heap(current)(16),State(f)],
        node_apart:Pi[Nat,lambda v:Fn[Eq[h.live(v),True],Eq[same_ptr(At(v,0),At(current,16)),False]]],
        prior:JointObservation[h,r,edges])->And[
            JointObservation[h,Image(revalidate_write(r.memory,desk,start,b,i,Captured(q,saved,current,owner,held,retire),zero,f),r.block_of,r.read),edges],
            RegistryHistory[r,Image(revalidate_write(r.memory,desk,start,b,i,Captured(q,saved,current,owner,held,retire),zero,f),r.block_of,r.read)]]:
    match r:
        case Image(m,keys,read):
            match zero:
                case False:return rewrite(accepted,Both(prior,Stop()))
                case True:return rewrite(accepted,metadata_write(h,r,edges,current,16,State(f),
                    State(flags_or(f,Bits(False,False,False,True,False,False,False))),flag,Refl(),Refl(),node_apart,prior))
