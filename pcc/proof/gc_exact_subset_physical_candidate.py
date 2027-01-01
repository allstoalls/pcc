"""The actual stopped subset verdict writes its exact physical candidates."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Int,nonneg,suc,linear
from pcc.proof.prelude import Eq,Refl,List,Maybe,Unit,And,Both,trans,sym,subst,cong
from pcc.proof.arithmetic import zero_add
from pcc.proof.memory import World,Memory,Flags,Out,At,Link
from pcc.proof.collection import Edge,Member
from pcc.proof.collector_batch import Subset,length
from pcc.proof.collector_progress import seen
from pcc.proof.collector_refinement import Layout,Indexed
from pcc.proof.collector_lists import Pairs
from pcc.proof.collector_select import Picked,Counts,picked,picks_pairs
from pcc.proof.collector_selection import tests
from pcc.proof.collector_settle import Once
from pcc.proof.collector_disposal_source import collect_select_loop1
from pcc.proof.collector_verdict import listed
from pcc.proof.materialized_census import as_batch
from pcc.proof.gc_candidate_before_mark import allocated,ClearBeyond,opened_after_mark,room_after_mark
from pcc.proof.gc_actual_subset_mark import SubsetReady,pair_member_tracked
from pcc.proof.collector_whole_hold import among_member
from pcc.proof.gc_materialized_batch_once import batch_among
from pcc.proof.gc_candidate_row_identity import same_picked_objects
from pcc.proof.arithmetic import band_left


def subset_physical_candidate(w:World,k:Layout,early:Memory,cap:Nat,items:List[Maybe[Nat]],refs:Fn[Nat,List[Nat]],
        others:List[Edge],total:Fn[Nat,Nat],flags:Fn[Nat,Flags],roots:Fn[Nat,Bool],out:Out[Unit],
        proof:SubsetReady[k,allocated(early,cap),items,refs,others,total,flags,roots,out],
        b:Nat,o:Nat,own:Fn[Nat,Flags],spare:Nat,index:Indexed[w,k],pairs:Eq[k.words(2),Link(At(b,o))],
        records:Pairs[w,k,early,own,b,o,0,items],facts:Counts[k,early,total,items],
        clear:ClearBeyond(early),nonnode:Eq[k.is_node(early.next),False],fits:Eq[length(items)<=cap,True])->Picked[
        k,proof.verdict.after,early.next,0,0,picked(tests(Subset()),proof.verdict.g,total,items),
        collect_select_loop1(spare+suc(length(items)),w,proof.verdict.after,nonneg(length(items)),At(early.next,0),nonneg(0),nonneg(0))]:
    return picks_pairs(w,k,early,proof.verdict.g,total,proof.verdict.after,early.next,0,0,cap,own,b,o,0,length(items),
        items,spare,index,pairs,records,facts,lambda offset:clear(early.next)(offset)(linear()),nonnode,
        opened_after_mark(k,early,cap,proof.verdict.after,proof.verdict.g,clear,proof.verdict.kept_,proof.verdict.states,proof.verdict.names),
        room_after_mark(k,early,cap,proof.verdict.after,nonnode,proof.verdict.kept_),
        trans(cong(lambda n:n<=cap,zero_add(length(items))),fits),sym(zero_add(length(items))))


def subset_observed_candidate(w:World,k:Layout,m:Memory,items:List[Maybe[Nat]],refs:Fn[Nat,List[Nat]],others:List[Edge],
        total:Fn[Nat,Nat],flags:Fn[Nat,Flags],roots:Fn[Nat,Bool],marker:Out[Unit],
        proof:SubsetReady[k,m,items,refs,others,total,flags,roots,marker],array:Nat,base:Nat,i:Nat,us:List[Nat],out:Out[Int],
        observed:Picked[k,proof.verdict.after,array,base,i,us,out],
        actual:Picked[k,proof.verdict.after,array,base,i,picked(tests(Subset()),proof.verdict.g,total,items),out],
        index:Indexed[w,k],known_observed:Pi[Nat,lambda q:Fn[Member[q,us],Eq[k.tracked(q),True]]],
        known_items:Pi[Nat,lambda q:Fn[Eq[listed(q,items),True],Eq[k.tracked(q),True]]])->And[
        Once(as_batch(us)),Pi[Nat,lambda q:Eq[listed(q,as_batch(us)),listed(q,items) and not seen(proof.verdict.g(q))]]]:
    selected=picked(tests(Subset()),proof.verdict.g,total,items)
    actual_known:Pi[Nat,lambda q:Fn[Member[q,selected],Eq[k.tracked(q),True]]]=lambda q:lambda here:known_items(q)(
        band_left(listed(q,items),not seen(proof.verdict.g(q)),trans(sym(proof.picked_exact(q)),
            trans(batch_among(selected,q),among_member(q,selected,here)))))
    same=same_picked_objects(w,k,proof.verdict.after,array,base,i,us,selected,out,observed,actual,index,known_observed,actual_known)
    return Both(subst(lambda row:Once(as_batch(row)),sym(same),proof.picked_unique),
        subst(lambda row:Pi[Nat,lambda q:Eq[listed(q,as_batch(row)),listed(q,items) and not seen(proof.verdict.g(q))]],
            sym(same),proof.picked_exact))
