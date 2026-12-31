"""Actual raw weak-candidate rearm loop used after resource callbacks.

Unlike the inline fresh-recheck rearm loop, this helper always clears
the old weak-candidate bit before deciding on the current mark. Thus an
earlier stale weak-candidate flag cannot survive resurrection.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg,suc,rewrite
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Maybe,Just,Nothing,Tt,Unit,trans,cong,sym
from pcc.proof.memory import (
    At,Bits,Flags,Link,Memory,Null,Out,State,Done,bind,flags_and,flags_or,flags_not,
    load_i32,load_ptr,store,put,is_null,
)
from pcc.proof.collector_batch import at,length,inside_array,past_array,next_size
from pcc.proof.collector_refinement import branch,otherwise,reads_ptr,reads_flags,stores_state,step,look
from pcc.proof.collector_ground import Ground,Kept,Parted,restated,touched
from pcc.proof.collector_hold import (
    Spread,SpreadEnd,SpreadBlank,SpreadGone,SpreadObject,Went,Goes,goes_first,
    link_now,node_free,index_of,state_now,names_object,armed,over,
)
from pcc.proof.collector_select import unmarked
from pcc.proof.collector_progress import seen
from pcc.proof.raw_weak_rearm_source import rearm_raw_weak_candidates,rearm_raw_weak_candidates_loop1

def clear_weak_bit(f:Flags)->Flags:
    return flags_and(f,flags_not(Bits(False,False,False,False,True,False,False)))

def raw_rearmed(f:Flags)->Flags:
    return armed(clear_weak_bit(f)) if unmarked(clear_weak_bit(f)) else clear_weak_bit(f)

def weak_bit(f:Flags)->Bool:
    match f:
        case Bits(_,_,_,_,candidate,_,_): return candidate

def raw_rearm_mark_unchanged(f:Flags)->Eq[seen(raw_rearmed(f)),seen(f)]:
    match f:
        case Bits(True,_,_,_,_,_,_):return Refl()
        case Bits(False,_,_,_,_,_,_):return Refl()

def raw_rearm_candidate_exact(f:Flags)->Eq[weak_bit(raw_rearmed(f)),unmarked(f)]:
    match f:
        case Bits(True,_,_,_,_,_,_):return Refl()
        case Bits(False,_,_,_,_,_,_):return Refl()

def raw_store(m:Memory,n:Nat,f:Flags,state:Eq[m.heap(n)(16),State(f)])->Eq[
        bind(load_i32(m,At(n,0),16),lambda m:lambda t:
            bind(Done(m,clear_weak_bit(t)),lambda m:lambda flags:
                bind((bind(Done(m,armed(flags)),lambda m:lambda next_flags:Done(m,next_flags))
                      if unmarked(flags) else Done(m,flags)),
                    lambda m:lambda next_flags:bind(store(m,At(n,0),16,State(next_flags)),lambda m:lambda _:Done(m,Tt()))))),
        Done(put(m,At(n,0),16,State(raw_rearmed(f))),Tt())]:
    match f:
        case Bits(True,_,_,_,_,_,_):
            return step(reads_flags(m,At(n,0),16,f,state),
                step(stores_state(m,At(n,0),16,f,raw_rearmed(f),state),Refl()))
        case Bits(False,_,_,_,_,_,_):
            return step(reads_flags(m,At(n,0),16,f,state),
                step(stores_state(m,At(n,0),16,f,raw_rearmed(f),state),Refl()))

def raw_rearms_batch(s:Ground,g:Fn[Nat,Flags],counts:Fn[Nat,Nat],m:Memory,array:Nat,start:Nat,i:Nat,n:Nat,
        items:List[Maybe[Nat]],spare:Nat,apart:Parted[s],desk:Pi[Nat,lambda o:Eq[touched(s,array,o),False]],
        cells:Spread[s,array,start,i,items],kept:Kept[s,g,counts,m],size:Eq[n,i+length(items)])->Went[
        s,over(lambda f:raw_rearmed(f),g,items),counts,
        rearm_raw_weak_candidates_loop1(spare+suc(length(items)),s.w,m,At(array,start),nonneg(n),nonneg(i))]:
    match items,cells:
        case (Nil(),SpreadEnd()):return Goes(m,otherwise(past_array(i,n,size),Refl()),kept)
        case (Cons(Nothing(),rest),SpreadBlank(word,more)):
            return goes_first(s,over(lambda f:raw_rearmed(f),g,rest),counts,
                rearm_raw_weak_candidates_loop1(spare+suc(length(Cons(Nothing(),rest))),s.w,m,At(array,start),nonneg(n),nonneg(i)),
                rearm_raw_weak_candidates_loop1(spare+suc(length(rest)),s.w,m,At(array,start),nonneg(n),nonneg(suc(i))),
                branch(inside_array(i,n,length(rest),size),step(
                    reads_ptr(m,At(array,start+i*8),0,Null(),link_now(s,g,counts,m,array,start+i*8,Link(Null()),kept,desk(start+i*8),word)),Refl())),
                raw_rearms_batch(s,g,counts,m,array,start,suc(i),n,rest,spare,apart,desk,more,kept,
                    next_size(i,n,length(rest),size)))
        case (Cons(Nothing(),rest),SpreadGone(b,word,empty,free,more)):
            return goes_first(s,over(lambda f:raw_rearmed(f),g,rest),counts,
                rearm_raw_weak_candidates_loop1(spare+suc(length(Cons(Nothing(),rest))),s.w,m,At(array,start),nonneg(n),nonneg(i)),
                rearm_raw_weak_candidates_loop1(spare+suc(length(rest)),s.w,m,At(array,start),nonneg(n),nonneg(suc(i))),
                branch(inside_array(i,n,length(rest),size),step(
                    reads_ptr(m,At(array,start+i*8),0,At(b,0),link_now(s,g,counts,m,array,start+i*8,Link(At(b,0)),kept,desk(start+i*8),word)),
                    step(names_object(m,b,Null(),reads_ptr(m,At(b,0),0,Null(),link_now(s,g,counts,m,b,0,Link(Null()),kept,free,empty))),Refl()))),
                raw_rearms_batch(s,g,counts,m,array,start,suc(i),n,rest,spare,apart,desk,more,kept,
                    next_size(i,n,length(rest),size)))
        case (Cons(Just(u),rest),SpreadObject(known,word,owner,more)):
            return goes_first(s,over(lambda f:raw_rearmed(f),at(u,raw_rearmed(g(u)),g),rest),counts,
                rearm_raw_weak_candidates_loop1(spare+suc(length(Cons(Just(u),rest))),s.w,m,At(array,start),nonneg(n),nonneg(i)),
                rearm_raw_weak_candidates_loop1(spare+suc(length(rest)),s.w,
                    put(m,At(s.k.node(u),0),16,State(raw_rearmed(g(u)))),At(array,start),nonneg(n),nonneg(suc(i))),
                branch(inside_array(i,n,length(rest),size),step(
                    reads_ptr(m,At(array,start+i*8),0,At(s.k.node(u),0),
                        link_now(s,g,counts,m,array,start+i*8,Link(At(s.k.node(u),0)),kept,desk(start+i*8),word)),
                    step(names_object(m,s.k.node(u),At(u,0),
                        reads_ptr(m,At(s.k.node(u),0),0,At(u,0),link_now(s,g,counts,m,s.k.node(u),0,Link(At(u,0)),
                            kept,node_free(s,s.k.node(u),apart,index_of(s,apart,u,known)),owner))),
                        step(raw_store(m,s.k.node(u),g(u),state_now(s,g,counts,m,u,kept,known)),Refl())))),
                raw_rearms_batch(s,at(u,raw_rearmed(g(u)),g),counts,
                    put(m,At(s.k.node(u),0),16,State(raw_rearmed(g(u)))),array,start,suc(i),n,rest,spare,apart,desk,more,
                    restated(s,g,counts,m,u,raw_rearmed(g(u)),apart,kept,known),next_size(i,n,length(rest),size)))

from pcc.proof.collector_verdict import at_same,at_other
from pcc.proof.arithmetic import nat_eq_true,nat_eq_refl
from pcc.proof.prelude import Inl,Inr
from pcc.proof.runtime import impossible

def raw_update_preserves(g: Fn[Nat,Flags],u: Nat,v: Nat) -> Eq[
        seen(at(u,raw_rearmed(g(u)),g)(v)),seen(g(v))]:
    match look(v==u):
        case Inl(same):
            return trans(cong(lambda f:seen(f),at_same(u,raw_rearmed(g(u)),g,v,same)),trans(
                raw_rearm_mark_unchanged(g(u)),cong(lambda q:seen(g(q)),sym(nat_eq_true(v,u,same)))))
        case Inr(other):
            return cong(lambda f:seen(f),at_other(u,raw_rearmed(g(u)),g,v,other))


def raw_rearm_roster(g:Fn[Nat,Flags],items:List[Maybe[Nat]],v:Nat)->Eq[
        seen(over(lambda f:raw_rearmed(f),g,items)(v)),seen(g(v))]:
    match items:
        case Nil():return Refl()
        case Cons(Nothing(),rest):return raw_rearm_roster(g,rest,v)
        case Cons(Just(u),rest):return trans(raw_rearm_roster(at(u,raw_rearmed(g(u)),g),rest,v),raw_update_preserves(g,u,v))

from pcc.proof.late_weakref_source import clear_target

# A basic weakref whose target has already been marked is not selected
# by the freshly rebuilt raw candidate bit. Once a silent weak cut has
# happened, later resurrection does not recreate that target field.
def early_rescue_keeps_target(m:Memory,wr:Nat,f:Flags,present:Eq[seen(f),True])->Eq[
        clear_target(m,wr,weak_bit(raw_rearmed(f))),m]:
    match f:
        case Bits(True,_,_,_,_,_,_):return Refl()
        case Bits(False,_,_,_,_,_,_):return impossible(present)

def late_cut_then_rescue_stays_null(m:Memory,wr:Nat)->Eq[
        clear_target(clear_target(m,wr,True),wr,False).heap(wr)(16),Link(Null())]:
    return rewrite(nat_eq_refl(wr),Refl())

from pcc.proof.collection import or_cases
from pcc.proof.collector_verdict import listed

def unmarked_not_seen(f:Flags)->Eq[unmarked(f),not seen(f)]:
    match f:
        case Bits(True,_,_,_,_,_,_):return Refl()
        case Bits(False,_,_,_,_,_,_):return Refl()

def update_unmarked_preserved(g:Fn[Nat,Flags],u:Nat,v:Nat)->Eq[
        unmarked(at(u,raw_rearmed(g(u)),g)(v)),unmarked(g(v))]:
    return trans(unmarked_not_seen(at(u,raw_rearmed(g(u)),g)(v)),
        trans(cong(lambda b:not b,raw_update_preserves(g,u,v)),sym(unmarked_not_seen(g(v)))))

def update_candidate_hit(g:Fn[Nat,Flags],u:Nat,v:Nat,same:Eq[v==u,True])->Eq[
        weak_bit(at(u,raw_rearmed(g(u)),g)(v)),unmarked(g(v))]:
    return trans(cong(weak_bit,at_same(u,raw_rearmed(g(u)),g,v,same)),
        trans(raw_rearm_candidate_exact(g(u)),cong(lambda q:unmarked(g(q)),sym(nat_eq_true(v,u,same)))))

def exact_candidate_kept(g:Fn[Nat,Flags],items:List[Maybe[Nat]],v:Nat,
        exact:Eq[weak_bit(g(v)),unmarked(g(v))])->Eq[
        weak_bit(over(lambda f:raw_rearmed(f),g,items)(v)),unmarked(g(v))]:
    match items:
        case Nil():return exact
        case Cons(Nothing(),rest):return exact_candidate_kept(g,rest,v,exact)
        case Cons(Just(u),rest):
            next=at(u,raw_rearmed(g(u)),g)
            match look(v==u):
                case Inl(same):return trans(exact_candidate_kept(next,rest,v,
                    trans(update_candidate_hit(g,u,v,same),sym(update_unmarked_preserved(g,u,v)))),
                    update_unmarked_preserved(g,u,v))
                case Inr(other):return trans(exact_candidate_kept(next,rest,v,
                    trans(cong(weak_bit,at_other(u,raw_rearmed(g(u)),g,v,other)),
                        trans(exact,sym(update_unmarked_preserved(g,u,v))))),update_unmarked_preserved(g,u,v))

def raw_candidate_for_member(g:Fn[Nat,Flags],items:List[Maybe[Nat]],v:Nat,here:Eq[listed(v,items),True])->Eq[
        weak_bit(over(lambda f:raw_rearmed(f),g,items)(v)),unmarked(g(v))]:
    match items:
        case Nil():return impossible(here)
        case Cons(Nothing(),rest):return raw_candidate_for_member(g,rest,v,here)
        case Cons(Just(u),rest):
            next=at(u,raw_rearmed(g(u)),g)
            match or_cases(v==u,listed(v,rest),here):
                case Inl(same):return trans(exact_candidate_kept(next,rest,v,
                    trans(update_candidate_hit(g,u,v,same),sym(update_unmarked_preserved(g,u,v)))),
                    update_unmarked_preserved(g,u,v))
                case Inr(later):return trans(raw_candidate_for_member(next,rest,v,later),update_unmarked_preserved(g,u,v))

def marked_member_does_not_lose_weak_target(m:Memory,wr:Nat,g:Fn[Nat,Flags],items:List[Maybe[Nat]],v:Nat,
        here:Eq[listed(v,items),True],marked:Eq[seen(g(v)),True])->Eq[
        clear_target(m,wr,weak_bit(over(lambda f:raw_rearmed(f),g,items)(v))),m]:
    return rewrite(raw_candidate_for_member(g,items,v,here),
        rewrite(unmarked_not_seen(g(v)),rewrite(marked,Refl())))
