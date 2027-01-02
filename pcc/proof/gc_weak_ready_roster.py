"""A final actual Ready-dead target was an early armed row and is rearmed.

The final mark comes from the observed Ready node word, transported back
through the admitted late source frame to the actual rearm output. This
removes an independently supplied dead-mark premise at that output.
The actual early/late list membership, query times and complete weak
scan/auxiliary history remain distinct obligations.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,Pi,nonneg
from pcc.proof.prelude import Eq,List,Maybe,And,Both,Unit,Tt,trans,sym,cong
from pcc.proof.memory import At,Flags,Ptr,Count,Memory,Out,Done,cell
from pcc.proof.collector_batch import length
from pcc.proof.collector_progress import seen
from pcc.proof.collector_dispose import Deal,Ready,doomed,chosen,judged,unseen,fuel_of
from pcc.proof.collector_hold import Spread,Went,Answered,over,armed,held,rearmed,raised,asked
from pcc.proof.collector_ground import Ground,Parted,node_is_node
from pcc.proof.collector_end_to_end import rearm_site,rearm_apart,flag_word,node_word
from pcc.proof.collector_disposal_source import collect_flag_loop1,collect_hold_loop1,collect_rearm
from pcc.proof.raw_weak_rearm import raw_rearmed
from pcc.proof.raw_weak_rearm_source import rearm_raw_weak_candidates_loop1
from pcc.proof.late_weakref import Late,late_program
from pcc.proof.callback_hold_ownership_source import Record
from pcc.proof.gc_revalidated_batch_once import original_objects,revalidated_objects
from pcc.proof.gc_weak_candidate_query_source import weak_candidate_query
from pcc.proof.gc_weak_candidate_roster import early_flags,actual_early_hit,revalidated_was_early,query_of_kept,roster_owner,late_bit,inline_eligible,raw_eligible,eligible
from pcc.proof.collector_verdict import listed
from pcc.proof.arithmetic import band_right
from pcc.proof.collector_refinement import look
from pcc.proof.prelude import Inl,Inr
from pcc.proof.runtime import impossible


def ready_dead_seen(d:Deal,v:Nat,dead:Eq[doomed(d,v),True])->Eq[seen(d.g(v)),False]:
    mark=band_right(listed(v,d.items),not seen(d.g(v)),dead)
    match look(seen(d.g(v))):
        case Inl(yes):
            clash:Eq[False,True]=trans(sym(cong(lambda b:not b,yes)),mark)
            return impossible(clash)
        case Inr(no):return no


def actual_ready_early_hit(d:Deal,records:List[Record],original:List[Maybe[Nat]],captured:Eq[original_objects(records),original],
        current:Eq[revalidated_objects(records),d.items],s:Ground,g:Fn[Nat,Flags],counts:Fn[Nat,Nat],initial:Memory,a:Nat,start:Nat,
        rows:Spread[s,a,start,0,original],apart:Parted[s],fuel:Nat,
        flag:Went[s,over(armed,g,original),counts,collect_flag_loop1(fuel,s.w,initial,nonneg(length(original)),At(a,start),nonneg(0))],
        hold:Answered[s,early_flags(g,original),raised(counts,original),asked(s.w,nonneg(0),original),
            collect_hold_loop1(fuel,s.w,flag.after,nonneg(length(original)),At(a,start),nonneg(0),nonneg(0))],
        v:Nat,dead:Eq[doomed(d,v),True],collecting:Ptr,active:Int,
        word:Eq[cell(hold.after,collecting,0),Count(active)],running:Eq[active==nonneg(0),False])->Eq[
            weak_candidate_query(s.w,hold.after,collecting,At(v,0)),Done(hold.after,nonneg(1))]:
    return actual_early_hit(s,g,counts,initial,a,start,original,rows,apart,fuel,flag,hold,v,
        revalidated_was_early(records,original,d.items,captured,current,v,chosen(d,v,dead)),collecting,active,word,running)


def seen_at_late_input(d:Deal,r:Ready[d],base:Memory,g:Fn[Nat,Flags],out:Out[Unit],rearm:Went[rearm_site(d,base),g,d.counts,out],
        late_out:Out[Unit],late:Late[d.j.s.k,rearm.after,late_out],same:Eq[late.after,d.m],v:Nat,tracked:Eq[d.j.s.k.tracked(v),True])->Eq[seen(g(v)),seen(d.g(v))]:
    before=trans(cong(lambda m:node_word(m,d.j.s.k.node(v)),sym(same)),late.nodes(d.j.s.k.node(v))(16)(node_is_node(r.index,v,tracked)))
    flags=flag_word(d.g(v),g(v),trans(sym(r.kept.states(v)(tracked)),trans(before,rearm.kept.states(v)(tracked))))
    return cong(seen,sym(flags))


def actual_ready_late_hit(d:Deal,r:Ready[d],base:Memory,g:Fn[Nat,Flags],change:Fn[Flags,Flags],
        sets:Pi[Flags,lambda f:Eq[eligible(change(f)),True]],
        rows:Spread[rearm_site(d,base),d.j.desk,d.j.start,0,d.items],out:Out[Unit],
        rearm:Went[rearm_site(d,base),over(change,g,d.items),d.counts,out],late_out:Out[Unit],
        late:Late[d.j.s.k,rearm.after,late_out],same:Eq[late.after,d.m],v:Nat,dead:Eq[doomed(d,v),True],collecting:Ptr,active:Int,
        word:Eq[cell(rearm.after,collecting,0),Count(active)],running:Eq[active==nonneg(0),False])->Eq[
            weak_candidate_query(d.j.s.w,rearm.after,collecting,At(v,0)),Done(rearm.after,nonneg(1))]:
    here=chosen(d,v,dead)
    exact=roster_owner(rearm_site(d,base),d.j.desk,d.j.start,0,d.items,rows,v,here)
    unseen=trans(seen_at_late_input(d,r,base,over(change,g,d.items),out,rearm,late_out,late,same,v,exact.left),ready_dead_seen(d,v,dead))
    return query_of_kept(rearm_site(d,base),over(change,g,d.items),d.counts,rearm.after,d.j.desk,d.j.start,d.items,rows,
        rearm_apart(d,base,r.apart),rearm.kept,v,here,collecting,active,word,running,late_bit(g,d.items,change,sets,v,here,unseen))


def actual_ready_inline_hit(d:Deal,r:Ready[d],base:Memory,g:Fn[Nat,Flags],rows:Spread[rearm_site(d,base),d.j.desk,d.j.start,0,d.items],
        rearm:Went[rearm_site(d,base),over(rearmed,g,d.items),d.counts,
            collect_rearm(fuel_of(d),d.j.s.w,base,nonneg(length(d.items)),At(d.j.desk,d.j.start))],
        weak_rows:list[Nat],hit:Fn[Nat,Bool],aux:Fn[Memory,Out[Unit]],late:Late[d.j.s.k,rearm.after,late_program(rearm.after,weak_rows,hit,aux)],
        same:Eq[late.after,d.m],v:Nat,dead:Eq[doomed(d,v),True],collecting:Ptr,active:Int,
        word:Eq[cell(rearm.after,collecting,0),Count(active)],running:Eq[active==nonneg(0),False])->Eq[
            weak_candidate_query(d.j.s.w,rearm.after,collecting,At(v,0)),Done(rearm.after,nonneg(1))]:
    return actual_ready_late_hit(d,r,base,g,rearmed,inline_eligible,rows,
        collect_rearm(fuel_of(d),d.j.s.w,base,nonneg(length(d.items)),At(d.j.desk,d.j.start)),rearm,
        late_program(rearm.after,weak_rows,hit,aux),late,same,v,dead,collecting,active,word,running)


def actual_ready_raw_hit(d:Deal,r:Ready[d],base:Memory,g:Fn[Nat,Flags],rows:Spread[rearm_site(d,base),d.j.desk,d.j.start,0,d.items],
        rearm:Went[rearm_site(d,base),over(raw_rearmed,g,d.items),d.counts,
            rearm_raw_weak_candidates_loop1(fuel_of(d),d.j.s.w,base,At(d.j.desk,d.j.start),nonneg(length(d.items)),nonneg(0))],
        weak_rows:list[Nat],hit:Fn[Nat,Bool],aux:Fn[Memory,Out[Unit]],late:Late[d.j.s.k,rearm.after,late_program(rearm.after,weak_rows,hit,aux)],
        same:Eq[late.after,d.m],v:Nat,dead:Eq[doomed(d,v),True],collecting:Ptr,active:Int,
        word:Eq[cell(rearm.after,collecting,0),Count(active)],running:Eq[active==nonneg(0),False])->Eq[
            weak_candidate_query(d.j.s.w,rearm.after,collecting,At(v,0)),Done(rearm.after,nonneg(1))]:
    return actual_ready_late_hit(d,r,base,g,raw_rearmed,raw_eligible,rows,
        rearm_raw_weak_candidates_loop1(fuel_of(d),d.j.s.w,base,At(d.j.desk,d.j.start),nonneg(length(d.items)),nonneg(0)),rearm,
        late_program(rearm.after,weak_rows,hit,aux),late,same,v,dead,collecting,active,word,running)
