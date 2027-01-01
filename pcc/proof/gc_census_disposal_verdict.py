"""The actual fresh census verdict, transported to disposal's graph order.

Source materialization derives the complete batch and uniqueness. The
selected objects are a unique subset of that physical census. The same
actual pointer reads build the selected-group/exterior disposal graph.
No separate mark verdict is assumed.
"""
from __future__ import annotations
from pcc.proof.collection import Edge,Ref,Member,inside
from pcc.proof.collector_batch import Whole,flags_after,held_flag,length,turned
from pcc.proof.collector_progress import room
from pcc.proof.collector_recheck import Judged,finalizer_ran,setting
from pcc.proof.collector_refinement import Clear,Reads,no_flags
from pcc.proof.collector_runtime import Rooted,Roots,effort,is_root
from pcc.proof.collector_source import recompute_reachability
from pcc.proof.collector_verdict import graph,listed,from_object
from pcc.proof.collector_settle import Once
from pcc.proof.materialized_census import Links,Materialized,View,as_batch,empty,layout,node_address,tracked,view_head
from pcc.proof.materialized_census_source import whole_input
from pcc.proof.memory import At,Cell,Count,Flags,Link,Memory,State,World
from pcc.proof.prelude import Eq,List,Maybe,sym
from pcc.proof.runtime import Bool,Fn,Nat,Pi,nonneg,suc
from pcc.proof.collector_census_recompute import full_census_recompute
from pcc.proof.gc_materialized_batch_once import fresh_once
from pcc.proof.gc_disposal_derived_contracts import exterior,exterior_no_internal
from pcc.proof.gc_graph_regroup import pick
from pcc.proof.gc_graph_grouping_actual import pick_from_full,exterior_excludes,actual_group_counts,actual_group_members
from pcc.proof.gc_mark_graph_transport import regroup_judged


def census_graph(v:View,refs:Fn[Nat,List[Nat]],external:List[Edge])->List[Edge]:
    return graph(refs,as_batch(v.items),exterior(lambda q:listed(q,as_batch(v.items)),external))


def disposal_graph(v:View,refs:Fn[Nat,List[Nat]],external:List[Edge],selected:List[Maybe[Nat]])->List[Edge]:
    return graph(refs,selected,exterior(lambda q:listed(q,selected),census_graph(v,refs,external)))


def actual_census_disposal_verdict(w:World,v:View,limit:Nat,words:Fn[Nat,Cell],m:Memory,
        small:list[Nat],sm:Fn[Nat,Bool],large:list[Nat],lm:Fn[Nat,Bool],
        run:Materialized[empty(),whole_input(small,sm,large,lm),limit,v],
        refs:Fn[Nat,List[Nat]],total:Fn[Nat,Nat],external:List[Edge],spare:Nat,
        own:Fn[Nat,Flags],roots:Roots,
        lookup:Pi[Nat,lambda q:Eq[w.node_of(At(q,0)),node_address(v,q)]],
        links:Links[v,m,v.items],head:Eq[words(6),Link(view_head(v,v.items))],
        counts:Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Eq[m.heap(q)(0),Count(nonneg(total(q)))]]],
        reads:Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Reads[layout(v,limit,words),m,w.slots_of(At(q,0)),refs(q)]]],
        zero_counts:Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Eq[m.heap(v.forward(q))(8),Count(nonneg(0))]]],
        zero_marks:Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Eq[m.heap(v.forward(q))(16),State(no_flags())]]],
        active:Eq[m.globals(0),State(no_flags())],single:Eq[m.globals(1),State(no_flags())],
        names:Pi[Nat,lambda x:Eq[m.globals(x),words(x)]],
        clear:Clear(layout(v,limit,words),m),top:Eq[limit,m.next],bound:Eq[limit<=m.next,True],
        rooted:Rooted[setting(Whole(),w,layout(v,limit,words),m,refs,total,lambda _:no_flags(),no_flags(),
            lambda _:nonneg(0),v.items,as_batch(v.items)),m,own,roots],
        enough:Eq[room(layout(v,limit,words),no_flags(),flags_after(Whole(),lambda _:no_flags(),as_batch(v.items)),v.items)
            +(length(as_batch(v.items))+effort(roots))<spare+suc(length(as_batch(v.items))),True],
        selected:List[Maybe[Nat]],selected_once:Once(selected),
        subset:Pi[Nat,lambda q:Fn[Eq[listed(q,selected),True],Eq[listed(q,as_batch(v.items)),True]]])->Judged[
        layout(v,limit,words),m,lambda q:listed(q,as_batch(v.items)),disposal_graph(v,refs,external,selected),
        total,lambda q:held_flag(no_flags()),lambda q:is_root(roots,own,q),
        lambda q:finalizer_ran(no_flags()),lambda q:turned(Whole(),no_flags()),
        recompute_reachability(spare+suc(length(as_batch(v.items))),w,m)]:
    batch:Fn[Nat,Bool]=lambda q:listed(q,as_batch(v.items))
    outside=exterior(batch,external)
    original=census_graph(v,refs,external)
    regrouped=disposal_graph(v,refs,external,selected)
    once=fresh_once(whole_input(small,sm,large,lm),limit,v,run)
    verdict=full_census_recompute(w,v,limit,words,m,small,sm,large,lm,run,refs,total,outside,spare,own,roots,lookup,
        links,head,counts,reads,zero_counts,zero_marks,active,single,names,clear,top,bound,
        lambda q:exterior_no_internal(batch,external,q),rooted,enough)
    groups:Pi[Nat,lambda q:Fn[Eq[listed(q,selected),True],Eq[pick(lambda s:s==q,original),from_object(q,refs(q))]]]=(
        lambda q:lambda here:pick_from_full(q,refs,as_batch(v.items),outside,once,subset(q)(here),
            exterior_excludes(q,batch,external,subset(q)(here))))
    return regroup_judged(layout(v,limit,words),m,batch,original,regrouped,total,
        lambda q:held_flag(no_flags()),lambda q:is_root(roots,own,q),lambda q:finalizer_ran(no_flags()),
        lambda q:turned(Whole(),no_flags()),recompute_reachability(spare+suc(length(as_batch(v.items))),w,m),verdict,
        lambda q:sym(actual_group_counts(refs,selected,original,selected_once,groups,batch,q)),
        lambda s:lambda t:lambda edge:actual_group_members(refs,selected,original,selected_once,groups,Ref(s,t),edge))
