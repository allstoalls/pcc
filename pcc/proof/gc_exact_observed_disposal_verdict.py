"""Transfer the one actual census marker to its physical observed row.

The graph, marks and post-marker memory all come from ExactCensus.
Equality of source selector output fixes the observed row, rather than
assuming an independent marked verdict or selected-membership equation.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Int,Type
from pcc.proof.prelude import Eq,List,Maybe,Unit,And,Both,subst,sym,trans,cong
from pcc.proof.arithmetic import band_left
from pcc.proof.memory import World,Memory,Out,Flags
from pcc.proof.collection import Member,Edge
from pcc.proof.collector_refinement import Layout,Indexed,no_flags
from pcc.proof.collector_batch import Whole,held_flag,turned
from pcc.proof.collector_recheck import Judged,Judge,finalizer_ran
from pcc.proof.collector_safety import Marked
from pcc.proof.collector_progress import seen
from pcc.proof.collector_selection import tests
from pcc.proof.collector_select import Picked,picked
from pcc.proof.collector_whole_hold import among_member
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_settle import Once
from pcc.proof.materialized_census import View,as_batch
from pcc.proof.gc_materialized_batch_once import batch_among
from pcc.proof.gc_fresh_exact_disposal import ExactCensus
from pcc.proof.gc_census_disposal_verdict import disposal_graph
from pcc.proof.gc_candidate_row_identity import same_picked_objects
from pcc.proof.gc_exact_observed_candidate import exact_observed_row


def verdict_for_observed_row(k:Layout,m:Memory,v:View,refs:Fn[Nat,List[Nat]],ext:List[Edge],
        total:Fn[Nat,Nat],roots:Fn[Nat,Bool],marker:Out[Unit],
        proof:ExactCensus[k,m,v,refs,ext,total,roots,marker],us:List[Nat],
        row_same:Eq[us,picked(tests(Whole()),proof.original.g,total,as_batch(v.items))])->Judged[
        k,m,lambda q:listed(q,as_batch(v.items)),disposal_graph(v,refs,ext,as_batch(us)),total,
        lambda q:held_flag(no_flags()),roots,lambda q:finalizer_ran(no_flags()),lambda q:turned(Whole(),no_flags()),marker]:
    selected=picked(tests(Whole()),proof.original.g,total,as_batch(v.items))
    batch:Fn[Nat,Bool]=lambda q:listed(q,as_batch(v.items))
    selected_graph=disposal_graph(v,refs,ext,as_batch(selected))
    family:Fn[Fn[Nat,Flags],Type]=lambda flags:Marked[batch,selected_graph,total,
        lambda q:held_flag(no_flags()),roots,lambda q:finalizer_ran(no_flags()),lambda q:seen(flags(q))]
    flags_same=subst(family,proof.same,proof.grouped.done)
    graph_same=cong(lambda row:disposal_graph(v,refs,ext,as_batch(row)),row_same)
    marked=subst(lambda edges:Marked[batch,edges,total,
        lambda q:held_flag(no_flags()),roots,lambda q:finalizer_ran(no_flags()),lambda q:seen(proof.original.g(q))],
        sym(graph_same),flags_same)
    return Judge(proof.original.after,proof.original.g,proof.original.ended,proof.original.kept_,
        proof.original.states,proof.original.words,proof.original.names,marked)


def actual_observed_verdict(w:World,k:Layout,m:Memory,v:View,refs:Fn[Nat,List[Nat]],ext:List[Edge],
        total:Fn[Nat,Nat],roots:Fn[Nat,Bool],marker:Out[Unit],
        proof:ExactCensus[k,m,v,refs,ext,total,roots,marker],
        array:Nat,base:Nat,i:Nat,us:List[Nat],out:Out[Int],
        observed:Picked[k,proof.original.after,array,base,i,us,out],
        actual:Picked[k,proof.original.after,array,base,i,
            picked(tests(Whole()),proof.original.g,total,as_batch(v.items)),out],
        index:Indexed[w,k],
        observed_known:Pi[Nat,lambda q:Fn[Member[q,us],Eq[k.tracked(q),True]]],
        census_known:Pi[Nat,lambda q:Fn[Eq[listed(q,as_batch(v.items)),True],Eq[k.tracked(q),True]]])->And[
        Judged[k,m,lambda q:listed(q,as_batch(v.items)),disposal_graph(v,refs,ext,as_batch(us)),total,
        lambda q:held_flag(no_flags()),roots,lambda q:finalizer_ran(no_flags()),lambda q:turned(Whole(),no_flags()),marker],
        And[Once(as_batch(us)),Pi[Nat,lambda q:Eq[listed(q,as_batch(us)),
            listed(q,as_batch(v.items)) and not seen(proof.original.g(q))]]]]:
    selected=picked(tests(Whole()),proof.original.g,total,as_batch(v.items))
    actual_known:Pi[Nat,lambda q:Fn[Member[q,selected],Eq[k.tracked(q),True]]]=lambda q:lambda here:census_known(q)(
        band_left(listed(q,as_batch(v.items)),not seen(proof.original.g(q)),trans(sym(proof.exact(q)),
            trans(batch_among(selected,q),among_member(q,selected,here)))))
    same=same_picked_objects(w,k,proof.original.after,array,base,i,us,selected,out,observed,actual,index,observed_known,actual_known)
    return Both(verdict_for_observed_row(k,m,v,refs,ext,total,roots,marker,proof,us,same),
        exact_observed_row(w,k,m,v,refs,ext,total,roots,marker,proof,array,base,i,us,out,observed,actual,index,
            observed_known,census_known))
