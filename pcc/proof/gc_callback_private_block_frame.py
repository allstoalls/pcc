"""Private callback-record storage frames an admitted mutator history.

Every actual ordinary count or field write, raw or cell birth/return,
and cached root edit is separated from the private record block.
The witnesses are per event, not a final memory equality. The resulting
frame preserves each word across the same released callback window.
The collector's own state-word writes are separate source actions.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Type,nonneg,suc,rewrite
from pcc.proof.prelude import Eq,Refl,And,Unit,List,trans,monus,cong,sym
from pcc.proof.memory import Memory,Cell,At,Null,Count,Link,put,same_ptr
from pcc.proof.collector_refinement import and_false
from pcc.proof.collection import Edge
from pcc.proof.collector_verdict import from_object,join
from pcc.proof.heap_safety import Heap,Acquire,Release,Allocate,Dispose,Root,perform
from pcc.proof.root_transfer import put_away
from pcc.proof.refcount_word_history_source import retained_word,dropped_word
from pcc.proof.checked_count_words_source import checked_retain,checked_drop
from pcc.proof.field_rebind_words_source import published_word
from pcc.proof.root_publication_word_source import published_root
from pcc.proof.gc_field_publish_word_agreement import publish_state
from pcc.proof.gc_ordinary_physical_history import PhysicalHistory,PhysicalEnd,CountRetained,CountDropped,FieldPublished,RootPublished
from pcc.proof.gc_registry_source_history import Registry,Image,initialized_created,released
from pcc.proof.gc_raw_ordinary_lifecycle import Lifecycle,LifecycleEnd,OrdinarySegment,RawBirthStep,RawTerminalStep,CheckedRetained,CheckedDropped,JointObservation
from pcc.proof.managed_registry_heap import born_memory,retired_memory
from pcc.proof.raw_birth_header_source import birth_header
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement,publish_at,retire_at
from pcc.proof.gc_mixed_cell_lifecycle import Mixed,MixedEnd,Legacy,CellBirth,CellReturn,mixed_observed
from pcc.proof.gc_mixed_callback_window import Window,WEnd,WQuiet,WMutation,WRegister,WWithdraw
from pcc.proof.gc_source_mutator_history import effect
from pcc.proof.world_stop import World
from pcc.proof.world_sight import Sight,act
from pcc.proof.world_runs import perform as world_step,learn
from pcc.proof.gc_cached_root_physical_history import add_memory,remove_memory,register_current,withdraw_current,register_cell_frame,withdraw_cell_frame
from pcc.proof.gc_scheduler_alias_history import after_withdrawal
from pcc.proof.scheduler_roster import registered_other,unregistered_other


def block_apart(b:Nat,o:Nat,v:Nat,p:Nat,apart:Eq[b==v,False])->Eq[same_ptr(At(b,o),At(v,p)),False]:
    return rewrite(apart,and_false(o==p))


def write_frame(m:Memory,v:Nat,p:Nat,x:Cell,b:Nat,o:Nat,apart:Eq[b==v,False])->Eq[
        put(m,At(v,p),0,x).heap(b)(o),m.heap(b)(o)]:
    return put_away(m,v,p,x,b,o,block_apart(b,o,v,p,apart))


def birth_frame(m:Memory,size:Nat,b:Nat,o:Nat,apart:Eq[b==m.next,False])->Eq[
        birth_header(m,size).heap(b)(o),m.heap(b)(o)]:
    carved:Eq[born_memory(m,size).heap(b)(o),m.heap(b)(o)]=rewrite(apart,Refl())
    return trans(write_frame(born_memory(m,size),m.next,0,Count(nonneg(1)),b,o,apart),carved)


def retired_frame(m:Memory,v:Nat,b:Nat,o:Nat,apart:Eq[b==v,False])->Eq[
        retired_memory(m,v).heap(b)(o),m.heap(b)(o)]:
    return rewrite(apart,Refl())


def OrdinaryApart(h:Heap,m:Memory,edges:List[Edge],end:Heap,final:Memory,last:List[Edge],
        run:PhysicalHistory[h,m,edges,end,final,last],b:Nat)->Type:
    match run:
        case PhysicalEnd():return Unit
        case CountRetained(v,_,_,_,rest):
            return And[Eq[b==v,False],OrdinaryApart(perform(h,Acquire(v)),retained_word(m,v,h.counts(v)),edges,end,final,last,rest,b)]
        case CountDropped(v,_,_,rest):
            return And[Eq[b==v,False],OrdinaryApart(perform(h,Release(v)),dropped_word(m,v,h.counts(v)),edges,end,final,last,rest,b)]
        case RootPublished(k,d,o,old,new,slots,xs,ys,edit,other,ledger,different,apart,rest):
            return And[Eq[b==d,False],OrdinaryApart(h,published_root(m,d,o,new),edges,end,final,last,rest,b)]
        case FieldPublished(source,xs,more,shape,k,d,o,old,new,slots,ys,edit,live,credit,apart,rest):
            return And[Eq[b==d,False],OrdinaryApart(publish_state(h,source,old,new),published_word(m,d,o,new),
                join(from_object(source,ys),more),end,final,last,rest,b)]


def ordinary_frame(h:Heap,m:Memory,edges:List[Edge],end:Heap,final:Memory,last:List[Edge],
        run:PhysicalHistory[h,m,edges,end,final,last],b:Nat,o:Nat,apart:OrdinaryApart(h,m,edges,end,final,last,run,b))->Eq[
            final.heap(b)(o),m.heap(b)(o)]:
    match run:
        case PhysicalEnd():return Refl()
        case CountRetained(v,_,_,_,rest):
            nxt=retained_word(m,v,h.counts(v))
            return trans(ordinary_frame(perform(h,Acquire(v)),nxt,edges,end,final,last,rest,b,o,apart.right),
                write_frame(m,v,0,Count(nonneg(suc(h.counts(v)))),b,o,apart.left))
        case CountDropped(v,_,_,rest):
            nxt=dropped_word(m,v,h.counts(v))
            return trans(ordinary_frame(perform(h,Release(v)),nxt,edges,end,final,last,rest,b,o,apart.right),
                write_frame(m,v,0,Count(nonneg(monus(h.counts(v),1))),b,o,apart.left))
        case RootPublished(k,d,index,old,new,slots,xs,ys,edit,other,ledger,different,header,rest):
            return trans(ordinary_frame(h,published_root(m,d,index,new),edges,end,final,last,rest,b,o,apart.right),
                write_frame(m,d,index,Link(At(new,0)),b,o,apart.left))
        case FieldPublished(source,xs,more,shape,k,d,index,old,new,slots,ys,edit,live,credit,header,rest):
            nxt=published_word(m,d,index,new)
            return trans(ordinary_frame(publish_state(h,source,old,new),nxt,join(from_object(source,ys),more),end,final,last,rest,b,o,apart.right),
                write_frame(m,d,index,Link(At(new,0)),b,o,apart.left))


def LifecycleApart(h:Heap,r:Registry,edges:List[Edge],end:Heap,final:Registry,last:List[Edge],
        run:Lifecycle[h,r,edges,end,final,last],b:Nat)->Type:
    match run:
        case LifecycleEnd():return Unit
        case OrdinarySegment(middle,memory,es,part,rest):
            return And[OrdinaryApart(h,r.memory,edges,middle,memory,es,part,b),
                LifecycleApart(middle,Image(memory,r.block_of,r.read),es,end,final,last,rest,b)]
        case RawBirthStep(size,keys,slot,key,bits,home,fresh,valid,cut,rest):
            return And[Eq[b==r.memory.next,False],LifecycleApart(perform(h,Allocate(r.memory.next)),
                initialized_created(r,keys,size,slot,key),edges,end,final,last,rest,b)]
        case RawTerminalStep(v,bits,origin,home,live,zero,unrooted,none,cut,rest):
            return And[Eq[b==v,False],LifecycleApart(perform(h,Dispose(v)),released(r,v,bits,origin,home),edges,end,final,last,rest,b)]
        case CheckedRetained(v,live,nonwrap,rest):
            return And[Eq[b==v,False],LifecycleApart(perform(h,Acquire(v)),
                Image(checked_retain(r.memory,v,h.counts(v)),r.block_of,r.read),edges,end,final,last,rest,b)]
        case CheckedDropped(v,owned,positive,rest):
            return And[Eq[b==v,False],LifecycleApart(perform(h,Release(v)),
                Image(checked_drop(r.memory,v,h.counts(v)),r.block_of,r.read),edges,end,final,last,rest,b)]


def lifecycle_frame(h:Heap,r:Registry,edges:List[Edge],end:Heap,final:Registry,last:List[Edge],
        run:Lifecycle[h,r,edges,end,final,last],b:Nat,o:Nat,apart:LifecycleApart(h,r,edges,end,final,last,run,b))->Eq[
            final.memory.heap(b)(o),r.memory.heap(b)(o)]:
    match run:
        case LifecycleEnd():return Refl()
        case OrdinarySegment(middle,memory,es,part,rest):
            return trans(lifecycle_frame(middle,Image(memory,r.block_of,r.read),es,end,final,last,rest,b,o,apart.right),
                ordinary_frame(h,r.memory,edges,middle,memory,es,part,b,o,apart.left))
        case RawBirthStep(size,keys,slot,key,bits,home,fresh,valid,cut,rest):
            nxt=initialized_created(r,keys,size,slot,key)
            return trans(lifecycle_frame(perform(h,Allocate(r.memory.next)),nxt,edges,end,final,last,rest,b,o,apart.right),
                birth_frame(r.memory,size,b,o,apart.left))
        case RawTerminalStep(v,bits,origin,home,live,zero,unrooted,none,cut,rest):
            return trans(lifecycle_frame(perform(h,Dispose(v)),released(r,v,bits,origin,home),edges,end,final,last,rest,b,o,apart.right),
                retired_frame(r.memory,v,b,o,apart.left))
        case CheckedRetained(v,live,nonwrap,rest):
            nxt=Image(checked_retain(r.memory,v,h.counts(v)),r.block_of,r.read)
            return trans(lifecycle_frame(perform(h,Acquire(v)),nxt,edges,end,final,last,rest,b,o,apart.right),
                write_frame(r.memory,v,0,Count(nonneg(suc(h.counts(v)))),b,o,apart.left))
        case CheckedDropped(v,owned,positive,rest):
            nxt=Image(checked_drop(r.memory,v,h.counts(v)),r.block_of,r.read)
            return trans(lifecycle_frame(perform(h,Release(v)),nxt,edges,end,final,last,rest,b,o,apart.right),
                write_frame(r.memory,v,0,Count(nonneg(monus(h.counts(v),1))),b,o,apart.left))


def MixedApart(h:Heap,r:Registry,edges:List[Edge],cells:CellTable,end:Heap,final:Registry,last:List[Edge],out:CellTable,
        run:Mixed[h,r,edges,cells,end,final,last,out],b:Nat)->Type:
    match run:
        case MixedEnd():return Unit
        case Legacy(middle,nxt,es,part,_,rest):
            return And[LifecycleApart(h,r,edges,middle,nxt,es,part,b),MixedApart(middle,nxt,es,cells,end,final,last,out,rest,b)]
        case CellBirth(size,key,fresh,valid,private,distinct,raw_distinct,rest):
            return And[Eq[b==r.memory.next,False],MixedApart(perform(h,Allocate(r.memory.next)),
                Image(birth_header(r.memory,size),r.block_of,r.read),edges,publish_at(cells,key,r.memory.next),end,final,last,out,rest,b)]
        case CellReturn(key,known,live,zero,unrooted,none,distinct,raw_distinct,rest):
            return And[Eq[b==cells.block(key),False],MixedApart(perform(h,Dispose(cells.block(key))),
                Image(retired_memory(r.memory,cells.block(key)),r.block_of,r.read),edges,retire_at(cells,key),end,final,last,out,rest,b)]


def mixed_frame(h:Heap,r:Registry,edges:List[Edge],cells:CellTable,end:Heap,final:Registry,last:List[Edge],out:CellTable,
        run:Mixed[h,r,edges,cells,end,final,last,out],b:Nat,o:Nat,apart:MixedApart(h,r,edges,cells,end,final,last,out,run,b))->Eq[
            final.memory.heap(b)(o),r.memory.heap(b)(o)]:
    match run:
        case MixedEnd():return Refl()
        case Legacy(middle,nxt,es,part,_,rest):
            return trans(mixed_frame(middle,nxt,es,cells,end,final,last,out,rest,b,o,apart.right),
                lifecycle_frame(h,r,edges,middle,nxt,es,part,b,o,apart.left))
        case CellBirth(size,key,fresh,valid,private,distinct,raw_distinct,rest):
            nxt=Image(birth_header(r.memory,size),r.block_of,r.read)
            return trans(mixed_frame(perform(h,Allocate(r.memory.next)),nxt,edges,publish_at(cells,key,r.memory.next),
                end,final,last,out,rest,b,o,apart.right),birth_frame(r.memory,size,b,o,apart.left))
        case CellReturn(key,known,live,zero,unrooted,none,distinct,raw_distinct,rest):
            v=cells.block(key)
            nxt=Image(retired_memory(r.memory,v),r.block_of,r.read)
            return trans(mixed_frame(perform(h,Dispose(v)),nxt,edges,retire_at(cells,key),
                end,final,last,out,rest,b,o,apart.right),retired_frame(r.memory,v,b,o,apart.left))


def WindowApart(w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        initial:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),
        end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge],out:CellTable,
        window:Window[w,s,h,r,edges,cells,initial,agreement,end,seen,j,final,last,out],b:Nat)->Type:
    match window:
        case WEnd():return Unit
        case WQuiet(move,quiet,allowed,rest):
            return WindowApart(world_step(w,move),learn(w,s,move),h,r,edges,cells,initial,agreement,end,seen,j,final,last,out,rest,b)
        case WMutation(thread,serial,opened,allowed,event,admitted,nxt,es,cs,actual,one,rest):
            middle=effect(h,event)
            proof=mixed_observed(h,r,edges,cells,middle,nxt,es,cs,initial,agreement,actual)
            return And[MixedApart(h,r,edges,cells,middle,nxt,es,cs,actual,b),
                WindowApart(w,act(w,s,thread,serial),middle,nxt,es,cs,proof.left,proof.right.left,end,seen,j,final,last,out,rest,b)]
        case WRegister(thread,serial,opened,allowed,obj,roots,own,roster,proof,same,rest):
            middle=perform(h,Root(obj))
            nxt=Image(add_memory(h,obj,roots,own,roster,proof),r.block_of,r.read)
            actual=register_current(h,r,edges,obj,roots,own,roster,proof,same,initial)
            cell=register_cell_frame(h,r,cells,obj,roots,own,roster,proof,same,agreement)
            return And[Eq[b==proof.node,False],WindowApart(w,act(w,s,thread,serial),middle,nxt,edges,cells,actual.left,cell,end,seen,j,final,last,out,rest,b)]
        case WWithdraw(thread,serial,opened,allowed,obj,roots,own,roster,proof,same,rest):
            middle=after_withdrawal(h,obj,roots,own,roster)
            nxt=Image(remove_memory(h,obj,roots,own,roster,proof),r.block_of,r.read)
            actual=withdraw_current(h,r,edges,obj,roots,own,roster,proof,same,initial)
            cell=withdraw_cell_frame(h,r,cells,obj,roots,own,roster,proof,same,agreement)
            return And[Eq[b==proof.node,False],WindowApart(w,act(w,s,thread,serial),middle,nxt,edges,cells,actual.left,cell,end,seen,j,final,last,out,rest,b)]


def callback_private_word(w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        initial:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),
        end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge],out:CellTable,
        window:Window[w,s,h,r,edges,cells,initial,agreement,end,seen,j,final,last,out],
        b:Nat,o:Nat,apart:WindowApart(w,s,h,r,edges,cells,initial,agreement,end,seen,j,final,last,out,window,b))->Eq[
            final.memory.heap(b)(o),r.memory.heap(b)(o)]:
    match window:
        case WEnd():return Refl()
        case WQuiet(move,quiet,allowed,rest):
            return callback_private_word(world_step(w,move),learn(w,s,move),h,r,edges,cells,initial,agreement,end,seen,j,final,last,out,rest,b,o,apart)
        case WMutation(thread,serial,opened,allowed,event,admitted,nxt,es,cs,actual,one,rest):
            middle=effect(h,event)
            proof=mixed_observed(h,r,edges,cells,middle,nxt,es,cs,initial,agreement,actual)
            return trans(callback_private_word(w,act(w,s,thread,serial),middle,nxt,es,cs,proof.left,proof.right.left,
                end,seen,j,final,last,out,rest,b,o,apart.right),mixed_frame(h,r,edges,cells,middle,nxt,es,cs,actual,b,o,apart.left))
        case WRegister(thread,serial,opened,allowed,obj,roots,own,roster,proof,same,rest):
            middle=perform(h,Root(obj))
            nxt=Image(add_memory(h,obj,roots,own,roster,proof),r.block_of,r.read)
            actual=register_current(h,r,edges,obj,roots,own,roster,proof,same,initial)
            cell=register_cell_frame(h,r,cells,obj,roots,own,roster,proof,same,agreement)
            other=registered_other(proof.m,proof.node,proof.following,proof.n,At(proof.sb,proof.so),proof.pending)
            motive:Fn[Memory,Cell]=lambda m:m.heap(b)(o)
            frame=trans(other(b)(o)(block_apart(b,o,proof.node,0,apart.left))(block_apart(b,o,proof.node,24,apart.left)),
                cong(motive,sym(same)))
            return trans(callback_private_word(w,act(w,s,thread,serial),middle,nxt,edges,cells,actual.left,cell,
                end,seen,j,final,last,out,rest,b,o,apart.right),frame)
        case WWithdraw(thread,serial,opened,allowed,obj,roots,own,roster,proof,same,rest):
            middle=after_withdrawal(h,obj,roots,own,roster)
            nxt=Image(remove_memory(h,obj,roots,own,roster,proof),r.block_of,r.read)
            actual=withdraw_current(h,r,edges,obj,roots,own,roster,proof,same,initial)
            cell=withdraw_cell_frame(h,r,cells,obj,roots,own,roster,proof,same,agreement)
            other=unregistered_other(proof.m,proof.node,proof.cache,proof.n,proof.pending)
            motive:Fn[Memory,Cell]=lambda m:m.heap(b)(o)
            frame=trans(other(b)(o)(block_apart(b,o,proof.node,0,apart.left))(block_apart(b,o,proof.node,24,apart.left)),
                cong(motive,sym(same)))
            return trans(callback_private_word(w,act(w,s,thread,serial),middle,nxt,edges,cells,actual.left,cell,
                end,seen,j,final,last,out,rest,b,o,apart.right),frame)
