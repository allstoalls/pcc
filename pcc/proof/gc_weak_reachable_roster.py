"""Actual rechecked reachable roster members do not hit weak clearing.

Recheck removes the old weak-candidate bit. The real marking proof's
flags are either that exact reset word or its lit variant; lighting only
sets the reachability bit. Inline rearm leaves a reached word alone and
raw rearm explicitly clears stale weak bits. With the same physical
Spread and active collector, a reached member's actual candidate query
returns zero. This is the complementary direction to the dead-hit proof.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,List,Maybe,Inl,Inr,trans,sym,cong
from pcc.proof.memory import At,Bits,Flags,Memory,Ptr,Count,Link,Done,cell
from pcc.proof.collection import Edge
from pcc.proof.collector_batch import Recheck,turned,length
from pcc.proof.collector_progress import seen,lit
from pcc.proof.collector_verdict import listed,or_other
from pcc.proof.arithmetic import not_true
from pcc.proof.collector_refinement import one_if
from pcc.proof.collector_ground import Ground,Parted,Apart,Kept,Site
from pcc.proof.collector_hold import Spread,Went,over,rearmed,node_free,index_of,link_now,state_now
from pcc.proof.collector_recheck import Judged
from pcc.proof.collector_source import recheck_batch
from pcc.proof.collector_disposal_source import collect_rearm_loop1
from pcc.proof.raw_weak_rearm import raw_rearmed,raw_candidate_for_member,raw_rearm_roster,unmarked_not_seen
from pcc.proof.raw_weak_rearm import weak_bit as raw_weak_bit
from pcc.proof.raw_weak_rearm_source import rearm_raw_weak_candidates_loop1
from pcc.proof.gc_weak_candidate_roster import roster_owner,preserve_pred_over
from pcc.proof.gc_weak_candidate_query import weak_bit,actual_candidate_word
from pcc.proof.gc_weak_candidate_query_source import weak_candidate_query


def reset_no_weak(f:Flags)->Eq[weak_bit(turned(Recheck(),f)),False]:
    match f:
        case Bits(_,_,_,_,_,_,_):return Refl()


def lit_keeps_weak(f:Flags)->Eq[weak_bit(lit(f)),weak_bit(f)]:
    match f:
        case Bits(_,_,_,_,_,_,_):return Refl()


def recheck_member_no_weak(s:Ground,initial:Memory,a:Nat,start:Nat,items:List[Maybe[Nat]],edges:List[Edge],counts:Fn[Nat,Nat],
        held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],flags:Fn[Nat,Flags],fuel:Nat,
        verdict:Judged[s.k,initial,lambda q:listed(q,items),edges,counts,held,rooted,finalized,lambda q:turned(Recheck(),flags(q)),
            recheck_batch(fuel,s.w,initial,At(a,start),nonneg(length(items)))],v:Nat,here:Eq[listed(v,items),True])->Eq[weak_bit(verdict.g(v)),False]:
    match verdict.words(v)(here):
        case Inl(same):return trans(cong(weak_bit,same),reset_no_weak(flags(v)))
        case Inr(lit_word):return trans(cong(weak_bit,lit_word),trans(lit_keeps_weak(turned(Recheck(),flags(v))),reset_no_weak(flags(v))))


def reachable_protected(f:Flags)->Bool:return not seen(f) or not weak_bit(f)


def reset_protected(f:Flags,clean:Eq[weak_bit(f),False])->Eq[reachable_protected(f),True]:
    match f:
        case Bits(False,_,_,_,_,_,_):return Refl()
        case Bits(True,_,_,_,_,_,_):return rewrite(clean,Refl())


def inline_keeps_protected(f:Flags,prior:Eq[reachable_protected(f),True])->Eq[reachable_protected(rearmed(f)),True]:
    match f:
        case Bits(True,_,_,_,_,_,_):return prior
        case Bits(False,_,_,_,_,_,_):return Refl()


def inline_reached_no_weak(g:Fn[Nat,Flags],items:List[Maybe[Nat]],v:Nat,clean:Eq[weak_bit(g(v)),False],
        reached:Eq[seen(over(rearmed,g,items)(v)),True])->Eq[weak_bit(over(rearmed,g,items)(v)),False]:
    f=over(rearmed,g,items)(v)
    protection=preserve_pred_over(g,items,rearmed,reachable_protected,v,lambda word:lambda prior:inline_keeps_protected(word,prior),reset_protected(g(v),clean))
    return not_true(weak_bit(f),or_other(not seen(f),not weak_bit(f),protection,cong(lambda x:not x,reached)))


def same_weak_bit(f:Flags)->Eq[weak_bit(f),raw_weak_bit(f)]:
    match f:
        case Bits(_,_,_,_,_,_,_):return Refl()


def raw_reached_no_weak(g:Fn[Nat,Flags],items:List[Maybe[Nat]],v:Nat,here:Eq[listed(v,items),True],
        reached:Eq[seen(over(raw_rearmed,g,items)(v)),True])->Eq[weak_bit(over(raw_rearmed,g,items)(v)),False]:
    before=trans(sym(raw_rearm_roster(g,items,v)),reached)
    return trans(same_weak_bit(over(raw_rearmed,g,items)(v)),trans(raw_candidate_for_member(g,items,v,here),trans(unmarked_not_seen(g(v)),cong(lambda x:not x,before))))


def query_of_reached_kept(s:Ground,g:Fn[Nat,Flags],counts:Fn[Nat,Nat],m:Memory,a:Nat,start:Nat,items:List[Maybe[Nat]],
        rows:Spread[s,a,start,0,items],apart:Parted[s],kept:Kept[s,g,counts,m],v:Nat,here:Eq[listed(v,items),True],
        collecting:Ptr,active:Int,word:Eq[cell(m,collecting,0),Count(active)],running:Eq[active==nonneg(0),False],
        no:Eq[weak_bit(g(v)),False])->Eq[weak_candidate_query(s.w,m,collecting,At(v,0)),Done(m,nonneg(0))]:
    exact=roster_owner(s,a,start,0,items,rows,v,here)
    match apart:
        case Apart(index,_,_,_,_):
            query=actual_candidate_word(s.w,m,s.k,collecting,active,v,g(v),index,exact.left,word,running,
                link_now(s,g,counts,m,s.k.node(v),0,Link(At(v,0)),kept,node_free(s,s.k.node(v),apart,index_of(s,apart,v,exact.left)),exact.right),
                state_now(s,g,counts,m,v,kept,exact.left))
            return trans(query,cong(lambda bit:Done(m,one_if(bit)),no))


def rechecked_site(s:Ground,m:Memory)->Ground:return Site(s.w,s.k,s.thing,lambda b:lambda o:False,m)


def actual_inline_reached_miss(s:Ground,initial:Memory,a:Nat,start:Nat,items:List[Maybe[Nat]],edges:List[Edge],counts:Fn[Nat,Nat],
        held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],flags:Fn[Nat,Flags],fuel:Nat,
        verdict:Judged[s.k,initial,lambda q:listed(q,items),edges,counts,held,rooted,finalized,lambda q:turned(Recheck(),flags(q)),
            recheck_batch(fuel,s.w,initial,At(a,start),nonneg(length(items)))],
        rows:Spread[rechecked_site(s,verdict.after),a,start,0,items],apart:Parted[rechecked_site(s,verdict.after)],
        rearm_fuel:Nat,rearm:Went[rechecked_site(s,verdict.after),over(rearmed,verdict.g,items),counts,
            collect_rearm_loop1(rearm_fuel,s.w,verdict.after,nonneg(length(items)),At(a,start),nonneg(0))],
        v:Nat,here:Eq[listed(v,items),True],reached:Eq[seen(over(rearmed,verdict.g,items)(v)),True],collecting:Ptr,active:Int,
        word:Eq[cell(rearm.after,collecting,0),Count(active)],running:Eq[active==nonneg(0),False])->Eq[
            weak_candidate_query(s.w,rearm.after,collecting,At(v,0)),Done(rearm.after,nonneg(0))]:
    zero=recheck_member_no_weak(s,initial,a,start,items,edges,counts,held,rooted,finalized,flags,fuel,verdict,v,here)
    return query_of_reached_kept(rechecked_site(s,verdict.after),over(rearmed,verdict.g,items),counts,rearm.after,a,start,items,rows,apart,rearm.kept,
        v,here,collecting,active,word,running,inline_reached_no_weak(verdict.g,items,v,zero,reached))


def actual_raw_reached_miss(s:Ground,g:Fn[Nat,Flags],counts:Fn[Nat,Nat],initial:Memory,a:Nat,start:Nat,items:List[Maybe[Nat]],
        rows:Spread[s,a,start,0,items],apart:Parted[s],fuel:Nat,
        rearm:Went[s,over(raw_rearmed,g,items),counts,rearm_raw_weak_candidates_loop1(fuel,s.w,initial,At(a,start),nonneg(length(items)),nonneg(0))],
        v:Nat,here:Eq[listed(v,items),True],reached:Eq[seen(over(raw_rearmed,g,items)(v)),True],collecting:Ptr,active:Int,
        word:Eq[cell(rearm.after,collecting,0),Count(active)],running:Eq[active==nonneg(0),False])->Eq[
            weak_candidate_query(s.w,rearm.after,collecting,At(v,0)),Done(rearm.after,nonneg(0))]:
    return query_of_reached_kept(s,over(raw_rearmed,g,items),counts,rearm.after,a,start,items,rows,apart,rearm.kept,v,here,collecting,active,word,running,
        raw_reached_no_weak(g,items,v,here,reached))
