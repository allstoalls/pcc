"""One actual source verdict determines the exact disposal census.

No caller-provided selected set or membership premise: the source
marker's flags and counts determine the unique candidate sequence; the
physical per-owner groups are regrouped around exactly that sequence.
The same mark words and physical marker output are retained.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,nonneg,suc
from pcc.proof.prelude import Eq,Refl,List,Maybe,Both,trans,sym,Unit
from pcc.proof.arithmetic import band_left
from pcc.proof.memory import Memory,Flags,Out,World,Cell,At,Link,Count,State
from pcc.proof.collection import Edge,Ref,Member
from pcc.proof.collector_batch import Whole,held_flag,turned,flags_after,length
from pcc.proof.collector_refinement import Layout,no_flags,Reads,Clear
from pcc.proof.collector_progress import seen,room
from pcc.proof.collector_recheck import Judged,Judge,finalizer_ran,setting
from pcc.proof.collector_runtime import Roots,Rooted,is_root,effort
from pcc.proof.collector_select import picked
from pcc.proof.collector_selection import tests
from pcc.proof.collector_settle import Once
from pcc.proof.collector_source import recompute_reachability
from pcc.proof.collector_verdict import listed,from_object
from pcc.proof.materialized_census import View,Materialized,empty,as_batch,layout,tracked,node_address,view_head,Links
from pcc.proof.materialized_census_source import whole_input
from pcc.proof.collector_census_recompute import full_census_recompute
from pcc.proof.gc_materialized_batch_once import fresh_once
from pcc.proof.gc_census_disposal_verdict import census_graph,disposal_graph
from pcc.proof.gc_disposal_derived_contracts import exterior,exterior_no_internal
from pcc.proof.gc_graph_regroup import pick
from pcc.proof.gc_graph_grouping_actual import pick_from_full,exterior_excludes,actual_group_counts,actual_group_members
from pcc.proof.gc_mark_graph_transport import regroup_marks
from pcc.proof.gc_actual_selected_exact import actual_picked_exact


def actual_selected(v:View,total:Fn[Nat,Nat],g:Fn[Nat,Flags])->List[Maybe[Nat]]:
    return as_batch(picked(tests(Whole()),g,total,as_batch(v.items)))


class ExactCensus[k:Layout,m:Memory,v:View,refs:Fn[Nat,List[Nat]],ext:List[Edge],
        total:Fn[Nat,Nat],roots:Fn[Nat,Bool],out:Out[Unit]](Data):pass


@dataclass(frozen=True)
class Exact[k:Layout,m:Memory,v:View,refs:Fn[Nat,List[Nat]],ext:List[Edge],
        total:Fn[Nat,Nat],roots:Fn[Nat,Bool],out:Out[Unit]](ExactCensus[k,m,v,refs,ext,total,roots,out]):
    original:Judged[k,m,lambda q:listed(q,as_batch(v.items)),census_graph(v,refs,ext),
        total,lambda q:held_flag(no_flags()),roots,lambda q:finalizer_ran(no_flags()),lambda q:turned(Whole(),no_flags()),out]
    unique:Once(actual_selected(v,total,original.g))
    exact:Pi[Nat,lambda q:Eq[listed(q,actual_selected(v,total,original.g)),
        listed(q,as_batch(v.items)) and not seen(original.g(q))]]
    grouped:Judged[k,m,lambda q:listed(q,as_batch(v.items)),
        disposal_graph(v,refs,ext,actual_selected(v,total,original.g)),
        total,lambda q:held_flag(no_flags()),roots,lambda q:finalizer_ran(no_flags()),lambda q:turned(Whole(),no_flags()),out]
    same:Eq[grouped.g,original.g]


def exact_from_marker(k:Layout,m:Memory,v:View,rows:list[Nat],limit:Nat,
        materialized:Materialized[empty(),rows,limit,v],
        refs:Fn[Nat,List[Nat]],ext:List[Edge],total:Fn[Nat,Nat],roots:Fn[Nat,Bool],out:Out[Unit],
        prior:Judged[k,m,lambda q:listed(q,as_batch(v.items)),census_graph(v,refs,ext),
            total,lambda q:held_flag(no_flags()),roots,lambda q:finalizer_ran(no_flags()),
            lambda q:turned(Whole(),no_flags()),out])->ExactCensus[k,m,v,refs,ext,total,roots,out]:
    batch:Fn[Nat,Bool]=lambda q:listed(q,as_batch(v.items))
    original=census_graph(v,refs,ext)
    outside=exterior(batch,ext)
    selected=actual_selected(v,total,prior.g)
    match actual_picked_exact(k,m,v,rows,limit,materialized,original,total,roots,out,prior):
        case Both(unique,exact):
            subset:Pi[Nat,lambda q:Fn[Eq[listed(q,selected),True],Eq[batch(q),True]]]=lambda q:lambda here:band_left(
                batch(q),not seen(prior.g(q)),trans(sym(exact(q)),here))
            once=fresh_once(rows,limit,v,materialized)
            groups:Pi[Nat,lambda q:Fn[Eq[listed(q,selected),True],Eq[pick(lambda s:s==q,original),from_object(q,refs(q))]]]=(
                lambda q:lambda here:pick_from_full(q,refs,as_batch(v.items),outside,once,subset(q)(here),
                    exterior_excludes(q,batch,ext,subset(q)(here))))
            regrouped=disposal_graph(v,refs,ext,selected)
            match prior:
                case Judge(after,g,ended,kept_,states,words,names,done):
                    forwarded=regroup_marks(batch,original,regrouped,total,
                        lambda q:held_flag(no_flags()),roots,lambda q:finalizer_ran(no_flags()),lambda q:seen(g(q)),done,
                        lambda q:sym(actual_group_counts(refs,selected,original,unique,groups,batch,q)),
                        lambda s:lambda t:lambda edge:actual_group_members(refs,selected,original,unique,groups,Ref(s,t),edge))
                    return Exact(prior,unique,exact,Judge(after,g,ended,kept_,states,words,names,forwarded),Refl())


def full_exact_census(w:World,v:View,limit:Nat,words:Fn[Nat,Cell],m:Memory,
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
            +(length(as_batch(v.items))+effort(roots))<spare+suc(length(as_batch(v.items))),True])->ExactCensus[
        layout(v,limit,words),m,v,refs,external,total,lambda q:is_root(roots,own,q),
        recompute_reachability(spare+suc(length(as_batch(v.items))),w,m)]:
    batch:Fn[Nat,Bool]=lambda q:listed(q,as_batch(v.items))
    verdict=full_census_recompute(w,v,limit,words,m,small,sm,large,lm,run,refs,total,exterior(batch,external),
        spare,own,roots,lookup,links,head,counts,reads,zero_counts,zero_marks,active,single,names,clear,top,bound,
        lambda q:exterior_no_internal(batch,external,q),rooted,enough)
    return exact_from_marker(layout(v,limit,words),m,v,whole_input(small,sm,large,lm),limit,run,refs,external,total,
        lambda q:is_root(roots,own,q),recompute_reachability(spare+suc(length(as_batch(v.items))),w,m),verdict)
