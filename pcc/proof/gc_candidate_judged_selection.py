"""Feed actual whole marking output into physical preallocated selection."""
from __future__ import annotations

from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg,suc,linear
from pcc.proof.prelude import Eq,List,And,Both
from pcc.proof.memory import World,Memory,Cell,Count,Flags,Link,At,Out,flags_zero
from pcc.proof.prelude import Unit
from pcc.proof.collector_refinement import Reads
from pcc.proof.collection import Edge
from pcc.proof.collector_verdict import graph,listed
from pcc.proof.collector_recheck import Judged
from pcc.proof.collector_batch import length
from pcc.proof.collector_select import Picked,picked
from pcc.proof.collector_disposal_source import collect_select_loop2
from pcc.proof.collector_settle import Once
from pcc.proof.materialized_census import (
    View,Materialized,Links,empty,as_batch,layout,tracked,node_address,view_head,
    materialized_valid,empty_valid,index_from_materialization,full_view_line,step_codes,
)
from pcc.proof.materialized_census_source import added_count
from pcc.proof.gc_candidate_before_mark import (
    allocated,wider_valid,next_is_not_materialized_node,ClearBeyond,
    selected_after_actual_mark,fresh_materialized_capacity,
)
from pcc.proof.gc_materialized_batch_once import fresh_candidate_once


def select_fresh_marked_view(w:World,v:View,words:Fn[Nat,Cell],early:Memory,rows:list[Nat],
        run:Materialized[empty(),rows,early.next,v],refs:Fn[Nat,List[Nat]],total:Fn[Nat,Nat],others:List[Edge],
        held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],flags:Fn[Nat,Flags],
        out:Out[Unit],spare:Nat,lookup:Pi[Nat,lambda q:Eq[w.node_of(At(q,0)),node_address(v,q)]],
        links:Links[v,early,v.items],head:Eq[words(6),Link(view_head(v,v.items))],
        counts:Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Eq[early.heap(q)(0),Count(nonneg(total(q)))]]],
        reads:Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Reads[layout(v,suc(early.next),words),early,w.slots_of(At(q,0)),refs(q)]]],
        clear:ClearBeyond(early),
        verdict:Judged[layout(v,suc(early.next),words),allocated(early,length(as_batch(v.items))),
            lambda q:listed(q,as_batch(v.items)),graph(refs,as_batch(v.items),others),total,held,rooted,finalized,flags,out])->And[
        Picked[layout(v,suc(early.next),words),verdict.after,early.next,0,0,
            picked(lambda f:flags_zero(f),verdict.g,total,as_batch(v.items)),
            collect_select_loop2(spare+suc(length(as_batch(v.items))),w,verdict.after,At(early.next,0),nonneg(0),view_head(v,v.items))],
        And[Once(as_batch(picked(lambda f:flags_zero(f),verdict.g,total,as_batch(v.items)))),
            Eq[length(as_batch(v.items)),added_count(step_codes(empty(),rows,early.next,v,run),0)]]]:
    valid=materialized_valid(empty(),rows,early.next,v,empty_valid(early.next),run)
    wide=wider_valid(v,early.next,valid)
    k=layout(v,suc(early.next),words)
    cap=length(as_batch(v.items))
    line=full_view_line(w,v,suc(early.next),words,early,refs,total,wide,links,head,counts,reads).right
    picked_array=selected_after_actual_mark(w,k,early,cap,verdict.after,verdict.g,refs,total,view_head(v,v.items),
        as_batch(v.items),spare,index_from_materialization(w,v,suc(early.next),words,wide,lookup),line,clear,
        next_is_not_materialized_node(v,early.next,valid),verdict.kept_,verdict.states,verdict.names,linear())
    return Both(picked_array,Both(fresh_candidate_once(rows,early.next,v,run,lambda f:flags_zero(f),verdict.g,total),
        fresh_materialized_capacity(rows,early.next,v,run)))
