"""The actual early and late weak-candidate queries name the same dead member.

Early weak arming precedes the counted batch holds. The real callback
records can only remove candidates. The final inline rearm (or the raw
rearm following a later resource-driven marking pass) sets the weak bit
of every still-unmarked member. The node address/owner comes from the
actual array roster, not from the target-hit oracle.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,Pi,suc,nonneg,impossible
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Maybe,Just,Nothing,And,Both,Inl,Inr,trans,sym,cong,subst,Tt,Unit
from pcc.proof.memory import At,Bits,Flags,Link,Memory,Ptr,Count,Done,Out,cell
from pcc.proof.collector_batch import at,length
from pcc.proof.collector_refinement import look
from pcc.proof.collector_verdict import listed,at_same,at_other,or_other
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collection import or_cases
from pcc.proof.collector_progress import seen
from pcc.proof.collector_ground import Ground,Parted,Kept,Apart,node_is_node
from pcc.proof.collector_hold import Spread,SpreadEnd,SpreadBlank,SpreadGone,SpreadObject,over,armed,held,rearmed,Went,Answered,raised,asked,link_now,state_now,node_free,index_of
from pcc.proof.collector_disposal_source import collect_flag_loop1,collect_hold_loop1,collect_rearm_loop1
from pcc.proof.gc_weak_candidate_query import weak_bit,actual_hit_selected
from pcc.proof.gc_weak_candidate_query_source import weak_candidate_query
from pcc.proof.raw_weak_rearm import raw_rearmed
from pcc.proof.raw_weak_rearm_source import rearm_raw_weak_candidates_loop1
from pcc.proof.callback_hold_ownership_source import Record
from pcc.proof.gc_revalidated_batch_once import original_objects,revalidated_objects,retained_membership


def update_pred_other(g:Fn[Nat,Flags],change:Fn[Flags,Flags],p:Fn[Flags,Bool],u:Nat,v:Nat,
        distinct:Eq[v==u,False],before:Eq[p(g(v)),True])->Eq[p(at(u,change(g(u)),g)(v)),True]:
    return trans(cong(p,at_other(u,change(g(u)),g,v,distinct)),before)


def preserve_pred_at(g:Fn[Nat,Flags],change:Fn[Flags,Flags],p:Fn[Flags,Bool],u:Nat,v:Nat,
        keep:Pi[Flags,lambda f:Fn[Eq[p(f),True],Eq[p(change(f)),True]]],before:Eq[p(g(v)),True])->Eq[p(at(u,change(g(u)),g)(v)),True]:
    match look(v==u):
        case Inl(same):
            prior=trans(cong(lambda q:p(g(q)),sym(nat_eq_true(v,u,same))),before)
            return trans(cong(p,at_same(u,change(g(u)),g,v,same)),keep(g(u))(prior))
        case Inr(other):return update_pred_other(g,change,p,u,v,other,before)


def preserve_pred_over(g:Fn[Nat,Flags],items:List[Maybe[Nat]],change:Fn[Flags,Flags],p:Fn[Flags,Bool],v:Nat,
        keep:Pi[Flags,lambda f:Fn[Eq[p(f),True],Eq[p(change(f)),True]]],before:Eq[p(g(v)),True])->Eq[p(over(change,g,items)(v)),True]:
    match items:
        case Nil():return before
        case Cons(Nothing(),rest):return preserve_pred_over(g,rest,change,p,v,keep,before)
        case Cons(Just(u),rest):return preserve_pred_over(at(u,change(g(u)),g),rest,change,p,v,keep,
            preserve_pred_at(g,change,p,u,v,keep,before))


def set_member_pred(g:Fn[Nat,Flags],items:List[Maybe[Nat]],change:Fn[Flags,Flags],p:Fn[Flags,Bool],v:Nat,
        sets:Pi[Flags,lambda f:Eq[p(change(f)),True]],here:Eq[listed(v,items),True])->Eq[p(over(change,g,items)(v)),True]:
    match items:
        case Nil():return impossible(here)
        case Cons(Nothing(),rest):return set_member_pred(g,rest,change,p,v,sets,here)
        case Cons(Just(u),rest):
            next=at(u,change(g(u)),g)
            match or_cases(v==u,listed(v,rest),here):
                case Inl(same):
                    hit=trans(cong(p,at_same(u,change(g(u)),g,v,same)),sets(g(u)))
                    return preserve_pred_over(next,rest,change,p,v,lambda f:lambda _:sets(f),hit)
                case Inr(later):return set_member_pred(next,rest,change,p,v,sets,later)


def armed_true(f:Flags)->Eq[weak_bit(armed(f)),True]:
    match f:
        case Bits(_,_,_,_,_,_,_):return Refl()


def held_weak(f:Flags,was:Eq[weak_bit(f),True])->Eq[weak_bit(held(f)),True]:
    match f:
        case Bits(_,_,_,_,_,_,_):return was


def early_flags(g:Fn[Nat,Flags],items:List[Maybe[Nat]])->Fn[Nat,Flags]:
    return over(held,over(armed,g,items),items)


def early_bit(g:Fn[Nat,Flags],items:List[Maybe[Nat]],v:Nat,here:Eq[listed(v,items),True])->Eq[weak_bit(early_flags(g,items)(v)),True]:
    return preserve_pred_over(over(armed,g,items),items,held,weak_bit,v,lambda f:lambda was:held_weak(f,was),
        set_member_pred(g,items,armed,weak_bit,v,armed_true,here))


def eligible(f:Flags)->Bool:
    return seen(f) or weak_bit(f)


def inline_eligible(f:Flags)->Eq[eligible(rearmed(f)),True]:
    match f:
        case Bits(True,_,_,_,_,_,_):return Refl()
        case Bits(False,_,_,_,_,_,_):return Refl()


def raw_eligible(f:Flags)->Eq[eligible(raw_rearmed(f)),True]:
    match f:
        case Bits(True,_,_,_,_,_,_):return Refl()
        case Bits(False,_,_,_,_,_,_):return Refl()


def late_bit(g:Fn[Nat,Flags],items:List[Maybe[Nat]],change:Fn[Flags,Flags],sets:Pi[Flags,lambda f:Eq[eligible(change(f)),True]],
        v:Nat,here:Eq[listed(v,items),True],dead:Eq[seen(over(change,g,items)(v)),False])->Eq[weak_bit(over(change,g,items)(v)),True]:
    f=over(change,g,items)(v)
    return or_other(seen(f),weak_bit(f),set_member_pred(g,items,change,eligible,v,sets,here),dead)


def roster_owner(s:Ground,a:Nat,start:Nat,i:Nat,items:List[Maybe[Nat]],rows:Spread[s,a,start,i,items],v:Nat,
        here:Eq[listed(v,items),True])->And[Eq[s.k.tracked(v),True],Eq[s.base.heap(s.k.node(v))(0),Link(At(v,0))]]:
    match items,rows:
        case Nil(),SpreadEnd():return impossible(here)
        case Cons(Nothing(),rest),SpreadBlank(_,more):return roster_owner(s,a,start,suc(i),rest,more,v,here)
        case Cons(Nothing(),rest),SpreadGone(_,_,_,_,more):return roster_owner(s,a,start,suc(i),rest,more,v,here)
        case Cons(Just(u),rest),SpreadObject(known,_,owner,more):
            match or_cases(v==u,listed(v,rest),here):
                case Inl(same):
                    return subst(lambda q:And[Eq[s.k.tracked(q),True],Eq[s.base.heap(s.k.node(q))(0),Link(At(q,0))]],
                        sym(nat_eq_true(v,u,same)),Both(known,owner))
                case Inr(later):return roster_owner(s,a,start,suc(i),rest,more,v,later)


def query_of_kept(s:Ground,g:Fn[Nat,Flags],counts:Fn[Nat,Nat],m:Memory,a:Nat,start:Nat,items:List[Maybe[Nat]],
        rows:Spread[s,a,start,0,items],apart:Parted[s],kept:Kept[s,g,counts,m],v:Nat,here:Eq[listed(v,items),True],
        collecting:Ptr,active:Int,word:Eq[cell(m,collecting,0),Count(active)],running:Eq[active==nonneg(0),False],marked:Eq[weak_bit(g(v)),True])->Eq[
            weak_candidate_query(s.w,m,collecting,At(v,0)),Done(m,nonneg(1))]:
    exact=roster_owner(s,a,start,0,items,rows,v,here)
    match apart:
        case Apart(index,_,_,_,_):
            return actual_hit_selected(s.w,m,s.k,collecting,active,v,g(v),index,exact.left,word,running,
                link_now(s,g,counts,m,s.k.node(v),0,Link(At(v,0)),kept,node_free(s,s.k.node(v),apart,index_of(s,apart,v,exact.left)),exact.right),
                state_now(s,g,counts,m,v,kept,exact.left),marked)


# The two actual early loops share the same original roster; the held
# snapshot is the output of the second source loop starting at flag.after.
def actual_early_hit(s:Ground,g:Fn[Nat,Flags],counts:Fn[Nat,Nat],initial:Memory,a:Nat,start:Nat,items:List[Maybe[Nat]],
        rows:Spread[s,a,start,0,items],apart:Parted[s],fuel:Nat,
        flag:Went[s,over(armed,g,items),counts,collect_flag_loop1(fuel,s.w,initial,nonneg(length(items)),At(a,start),nonneg(0))],
        hold:Answered[s,early_flags(g,items),raised(counts,items),asked(s.w,nonneg(0),items),
            collect_hold_loop1(fuel,s.w,flag.after,nonneg(length(items)),At(a,start),nonneg(0),nonneg(0))],v:Nat,here:Eq[listed(v,items),True],
        collecting:Ptr,active:Int,word:Eq[cell(hold.after,collecting,0),Count(active)],running:Eq[active==nonneg(0),False])->Eq[
            weak_candidate_query(s.w,hold.after,collecting,At(v,0)),Done(hold.after,nonneg(1))]:
    return query_of_kept(s,early_flags(g,items),raised(counts,items),hold.after,a,start,items,rows,apart,hold.kept,v,here,
        collecting,active,word,running,early_bit(g,items,v,here))


def actual_inline_hit(s:Ground,g:Fn[Nat,Flags],counts:Fn[Nat,Nat],initial:Memory,a:Nat,start:Nat,items:List[Maybe[Nat]],
        rows:Spread[s,a,start,0,items],apart:Parted[s],fuel:Nat,
        rearm:Went[s,over(rearmed,g,items),counts,collect_rearm_loop1(fuel,s.w,initial,nonneg(length(items)),At(a,start),nonneg(0))],
        v:Nat,here:Eq[listed(v,items),True],dead:Eq[seen(over(rearmed,g,items)(v)),False],collecting:Ptr,active:Int,
        word:Eq[cell(rearm.after,collecting,0),Count(active)],running:Eq[active==nonneg(0),False])->Eq[
            weak_candidate_query(s.w,rearm.after,collecting,At(v,0)),Done(rearm.after,nonneg(1))]:
    return query_of_kept(s,over(rearmed,g,items),counts,rearm.after,a,start,items,rows,apart,rearm.kept,v,here,
        collecting,active,word,running,late_bit(g,items,rearmed,inline_eligible,v,here,dead))


def actual_raw_hit(s:Ground,g:Fn[Nat,Flags],counts:Fn[Nat,Nat],initial:Memory,a:Nat,start:Nat,items:List[Maybe[Nat]],
        rows:Spread[s,a,start,0,items],apart:Parted[s],fuel:Nat,
        rearm:Went[s,over(raw_rearmed,g,items),counts,rearm_raw_weak_candidates_loop1(fuel,s.w,initial,At(a,start),nonneg(length(items)),nonneg(0))],
        v:Nat,here:Eq[listed(v,items),True],dead:Eq[seen(over(raw_rearmed,g,items)(v)),False],collecting:Ptr,active:Int,
        word:Eq[cell(rearm.after,collecting,0),Count(active)],running:Eq[active==nonneg(0),False])->Eq[
            weak_candidate_query(s.w,rearm.after,collecting,At(v,0)),Done(rearm.after,nonneg(1))]:
    return query_of_kept(s,over(raw_rearmed,g,items),counts,rearm.after,a,start,items,rows,apart,rearm.kept,v,here,
        collecting,active,word,running,late_bit(g,items,raw_rearmed,raw_eligible,v,here,dead))


def revalidated_was_early(records:List[Record],original:List[Maybe[Nat]],current:List[Maybe[Nat]],
        captured:Eq[original_objects(records),original],retained:Eq[revalidated_objects(records),current],v:Nat,
        here:Eq[listed(v,current),True])->Eq[listed(v,original),True]:
    return trans(cong(lambda xs:listed(v,xs),sym(captured)),retained_membership(records,v,trans(cong(lambda xs:listed(v,xs),retained),here)))
