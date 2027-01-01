"""Actual raw rearm row loop preserves the current early memory image.

This is the bounded projection of _rearm_raw_weak_candidates: skip null
or removed nodes; for a present node, read flags once, clear the weak
bit, set it iff unmarked, and write the flags once. The admitted count
and private candidate array are stable during this stopped-world loop.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,nonneg,suc,linear
from pcc.proof.prelude import Eq,Refl,Unit,Tt,List,Maybe,Nil,Cons,Nothing,Just
from pcc.proof.memory import World,Memory,Ptr,At,Null,Link,State,Flags,Out,Done,Unfinished,bind,is_null,load_ptr,load_i32,store,put
from pcc.proof.collector_batch import at,length
from pcc.proof.collector_ground import Ground,Kept,Parted,touched,restated
from pcc.proof.collector_hold import Spread,SpreadEnd,SpreadBlank,SpreadGone,SpreadObject,Went,Goes,goes_first,over,link_now,node_free,index_of,state_now
from pcc.proof.collector_refinement import reads_ptr,reads_flags,stores_state,branch,otherwise,step
from pcc.proof.gc_raw_rearm_flags import raw_rearmed


def raw_store(m:Memory,node:Ptr)->Out[Unit]:
    return bind(load_i32(m,node,16),lambda m:lambda flags:store(m,node,16,State(raw_rearmed(flags))))


def raw_row(m:Memory,node:Ptr)->Out[Unit]:
    return Done(m,Tt()) if is_null(node) else bind(load_ptr(m,node,0),
        lambda m:lambda obj:Done(m,Tt()) if is_null(obj) else raw_store(m,node))


def raw_rearm_loop(fuel:Nat,w:World,m:Memory,n:Nat,array:Nat,start:Nat,i:Nat)->Out[Unit]:
    match fuel:
        case 0:return Unfinished()
        case _:
            return bind(load_ptr(m,At(array,start+i*8),0),lambda m:lambda node:bind(raw_row(m,node),
                lambda m:lambda _:raw_rearm_loop(fuel-1,w,m,n,array,start,suc(i)))) if i<n else Done(m,Tt())


def store_raw_exact(m:Memory,n:Nat,f:Flags,state:Eq[m.heap(n)(16),State(f)])->Eq[
        raw_store(m,At(n,0)),Done(put(m,At(n,0),16,State(raw_rearmed(f))),Tt())]:
    return step(reads_flags(m,At(n,0),16,f,state),stores_state(m,At(n,0),16,f,raw_rearmed(f),state))


def raw_known(m:Memory,n:Nat,u:Nat,f:Flags,owner:Eq[load_ptr(m,At(n,0),0),Done(m,At(u,0))],
        state:Eq[m.heap(n)(16),State(f)])->Eq[raw_row(m,At(n,0)),Done(put(m,At(n,0),16,State(raw_rearmed(f))),Tt())]:
    return step(owner,store_raw_exact(m,n,f,state))


def raw_gone(m:Memory,n:Nat,owner:Eq[load_ptr(m,At(n,0),0),Done(m,Null())])->Eq[raw_row(m,At(n,0)),Done(m,Tt())]:
    return step(owner,Refl())


def raw_inside(i:Nat,n:Nat,more:Nat,size:Eq[n,i+suc(more)])->Eq[i<n,True]:
    return linear(size)


def raw_past(i:Nat,n:Nat,size:Eq[n,i+0])->Eq[i<n,False]:
    return linear(size)


def raw_next(i:Nat,n:Nat,more:Nat,size:Eq[n,i+suc(more)])->Eq[n,suc(i)+more]:
    return linear(size)


def early_raw_loop(s:Ground,g:Fn[Nat,Flags],counts:Fn[Nat,Nat],m:Memory,array:Nat,start:Nat,i:Nat,n:Nat,items:List[Maybe[Nat]],
        spare:Nat,apart:Parted[s],desk:Pi[Nat,lambda o:Eq[touched(s,array,o),False]],cells:Spread[s,array,start,i,items],
        kept:Kept[s,g,counts,m],size:Eq[n,i+length(items)])->Went[
        s,over(lambda f:raw_rearmed(f),g,items),counts,
        raw_rearm_loop(spare+suc(length(items)),s.w,m,n,array,start,i)]:
    match items,cells:
        case Nil(),SpreadEnd():return Goes(m,otherwise(raw_past(i,n,size),Refl()),kept)
        case Cons(Nothing(),rest),SpreadBlank(word,more):
            return goes_first(s,over(lambda f:raw_rearmed(f),g,rest),counts,
                raw_rearm_loop(spare+suc(length(items)),s.w,m,n,array,start,i),
                raw_rearm_loop(spare+suc(length(rest)),s.w,m,n,array,start,suc(i)),
                branch(raw_inside(i,n,length(rest),size),step(reads_ptr(m,At(array,start+i*8),0,Null(),
                    link_now(s,g,counts,m,array,start+i*8,Link(Null()),kept,desk(start+i*8),word)),Refl())),
                early_raw_loop(s,g,counts,m,array,start,suc(i),n,rest,spare,apart,desk,more,kept,raw_next(i,n,length(rest),size)))
        case Cons(Nothing(),rest),SpreadGone(b,word,empty,free,more):
            return goes_first(s,over(lambda f:raw_rearmed(f),g,rest),counts,
                raw_rearm_loop(spare+suc(length(items)),s.w,m,n,array,start,i),
                raw_rearm_loop(spare+suc(length(rest)),s.w,m,n,array,start,suc(i)),
                branch(raw_inside(i,n,length(rest),size),step(reads_ptr(m,At(array,start+i*8),0,At(b,0),
                    link_now(s,g,counts,m,array,start+i*8,Link(At(b,0)),kept,desk(start+i*8),word)),
                    step(raw_gone(m,b,reads_ptr(m,At(b,0),0,Null(),link_now(s,g,counts,m,b,0,Link(Null()),kept,free,empty))),Refl()))),
                early_raw_loop(s,g,counts,m,array,start,suc(i),n,rest,spare,apart,desk,more,kept,raw_next(i,n,length(rest),size)))
        case Cons(Just(u),rest),SpreadObject(known,word,owner,more):
            next=put(m,At(s.k.node(u),0),16,State(raw_rearmed(g(u))))
            updated=at(u,raw_rearmed(g(u)),g)
            return goes_first(s,over(lambda f:raw_rearmed(f),updated,rest),counts,
                raw_rearm_loop(spare+suc(length(items)),s.w,m,n,array,start,i),
                raw_rearm_loop(spare+suc(length(rest)),s.w,next,n,array,start,suc(i)),
                branch(raw_inside(i,n,length(rest),size),step(reads_ptr(m,At(array,start+i*8),0,At(s.k.node(u),0),
                    link_now(s,g,counts,m,array,start+i*8,Link(At(s.k.node(u),0)),kept,desk(start+i*8),word)),
                    step(raw_known(m,s.k.node(u),u,g(u),reads_ptr(m,At(s.k.node(u),0),0,At(u,0),
                        link_now(s,g,counts,m,s.k.node(u),0,Link(At(u,0)),kept,node_free(s,s.k.node(u),apart,index_of(s,apart,u,known)),owner)),
                        state_now(s,g,counts,m,u,kept,known)),Refl()))),
                early_raw_loop(s,updated,counts,next,array,start,suc(i),n,rest,spare,apart,desk,more,
                    restated(s,g,counts,m,u,raw_rearmed(g(u)),apart,kept,known),raw_next(i,n,length(rest),size)))
