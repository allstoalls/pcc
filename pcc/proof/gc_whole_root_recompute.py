"""Feed the constructed whole-view roots to the actual marking theorem."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Fn,Pi,Bool,nonneg,suc
from pcc.proof.prelude import Eq,List,Maybe
from pcc.proof.memory import World,Memory,Cell,Flags,Ptr,At,Link,State,Count
from pcc.proof.collection import Edge,inside
from pcc.proof.collector_batch import Whole,flags_after,held_flag,length,turned
from pcc.proof.collector_progress import room
from pcc.proof.collector_recheck import Judged,finalizer_ran
from pcc.proof.collector_refinement import Clear,Reads,no_flags
from pcc.proof.collector_runtime import Kinds,effort,is_root
from pcc.proof.collector_source import recompute_reachability
from pcc.proof.collector_verdict import graph,listed
from pcc.proof.collector_roots import Frames
from pcc.proof.collector_root_model import Handles
from pcc.proof.materialized_census import (
    View,Materialized,Links,empty,fresh_census,as_batch,layout,tracked,node_address,view_head,
)
from pcc.proof.materialized_census_source import whole_input
from pcc.proof.native_root_thread_snapshot import ThreadRow,ThreadChain,all_ptrs,all_groups
from pcc.proof.continuation_root_roster import Continuations
from pcc.proof.gc_whole_root_snapshot import whole_root_snapshot
from pcc.proof.collector_census_recompute import full_census_recompute


def full_census_recompute_from_rosters(w:World,v:View,limit:Nat,words:Fn[Nat,Cell],m:Memory,
        small:list[Nat],sm:Fn[Nat,Bool],large:list[Nat],lm:Fn[Nat,Bool],
        run:Materialized[empty(),whole_input(small,sm,large,lm),limit,v],
        refs:Fn[Nat,List[Nat]],total:Fn[Nat,Nat],others:List[Edge],spare:Nat,own:Fn[Nat,Flags],
        lookup:Pi[Nat,lambda q:Eq[w.node_of(At(q,0)),node_address(v,q)]],
        links:Links[v,m,v.items],head:Eq[words(6),Link(view_head(v,v.items))],
        counts:Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Eq[m.heap(q)(0),Count(nonneg(total(q)))]]],
        reads:Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Reads[layout(v,limit,words),m,w.slots_of(At(q,0)),refs(q)]]],
        zero_counts:Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Eq[m.heap(v.forward(q))(8),Count(nonneg(0))]]],
        zero_marks:Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Eq[m.heap(v.forward(q))(16),State(no_flags())]]],
        active:Eq[m.globals(0),State(no_flags())],single:Eq[m.globals(1),State(no_flags())],
        names:Pi[Nat,lambda x:Eq[m.globals(x),words(x)]],
        clear:Clear(layout(v,limit,words),m),top:Eq[limit,m.next],bound:Eq[limit<=m.next,True],
        none:Pi[Nat,lambda q:Eq[inside(lambda u:listed(u,as_batch(v.items)),others,q),0]],
        own_words:Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Eq[m.heap(q)(12),State(own(q))]]],
        frame:Ptr,wait:Ptr,handle:Ptr,stopped:Eq[w.stopped,True],
        has_frame:Eq[words(7),Link(frame)],has_wait:Eq[words(8),Link(wait)],has_handle:Eq[words(3),Link(handle)],
        legacy_groups:List[List[Maybe[Nat]]],continuation_groups:List[List[Maybe[Nat]]],handle_items:List[Maybe[Nat]],
        legacy:Frames[layout(v,limit,words),m,frame,legacy_groups],
        continuations:Continuations[layout(v,limit,words),m,wait,continuation_groups],
        handles:Handles[layout(v,limit,words),m,handle,handle_items],
        thread_head:Ptr,threads:List[ThreadRow],native:ThreadChain[layout(v,limit,words),m,thread_head,threads],
        same_frames:Eq[w.frames,all_ptrs(threads)],
        enough:Eq[room(layout(v,limit,words),no_flags(),flags_after(Whole(),lambda _:no_flags(),as_batch(v.items)),v.items)
             +(length(as_batch(v.items))+effort(Kinds(as_batch(v.items),all_groups(threads),legacy_groups,continuation_groups,handle_items)))
             <spare+suc(length(as_batch(v.items))),True])->Judged[
        layout(v,limit,words),m,lambda q:listed(q,as_batch(v.items)),graph(refs,as_batch(v.items),others),
        total,lambda q:held_flag(no_flags()),
        lambda q:is_root(Kinds(as_batch(v.items),all_groups(threads),legacy_groups,continuation_groups,handle_items),own,q),
        lambda q:finalizer_ran(no_flags()),lambda q:turned(Whole(),no_flags()),
        recompute_reachability(spare+suc(length(as_batch(v.items))),w,m)]:
    valid=fresh_census(small,sm,large,lm,limit,v,run).left
    roots=Kinds(as_batch(v.items),all_groups(threads),legacy_groups,continuation_groups,handle_items)
    rooted=whole_root_snapshot(w,v,limit,words,m,refs,total,lambda _:no_flags(),lambda _:nonneg(0),own,
        valid,links,head,own_words,frame,wait,handle,stopped,has_frame,has_wait,has_handle,
        legacy_groups,continuation_groups,handle_items,legacy,continuations,handles,thread_head,threads,native,same_frames)
    return full_census_recompute(w,v,limit,words,m,small,sm,large,lm,run,refs,total,others,spare,own,roots,
        lookup,links,head,counts,reads,zero_counts,zero_marks,active,single,names,clear,top,bound,none,rooted,enough)
