"""The actual logged temporary view feeds the same exact stopped marker.

Unlike the complete heap census, a logged/handover view may deliberately
omit tracked objects. It is the current validated selection, never a
preliminary discovery verdict or old address identity. Physical counts,
complete visitors and the current stopped roots are still witnesses.
"""
from __future__ import annotations

from pcc.proof.collection import Edge, inside
from pcc.proof.collector_batch import Whole, flags_after, held_flag, length, turned
from pcc.proof.collector_progress import room
from pcc.proof.collector_recheck import Judged, finalizer_ran, setting
from pcc.proof.collector_recompute import recompute_marks
from pcc.proof.collector_refinement import Clear, Reads, Scratch, no_flags
from pcc.proof.collector_runtime import Rooted, Roots, effort, is_root
from pcc.proof.collector_source import recompute_reachability
from pcc.proof.collector_verdict import graph, listed
from pcc.proof.materialized_census import (
    Links, Materialized, Registry, Valid, View, as_batch, empty, empty_valid, materialized_valid, census_membership, candidates, full_view_line,
    index_from_materialization, layout, lists, node_address, roster_member, tracked, view_head,
)
from pcc.proof.materialized_census_source import whole_input
from pcc.proof.memory import At, Cell, Count, Flags, Link, Memory, State, World, flags_zero
from pcc.proof.prelude import Both, Cons, Eq, List, Nil, Refl, cong, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, Pi, nonneg, suc, rewrite


from pcc.proof.logged_materialization_source import logged_input
from pcc.proof.gc_handover_sync_source import admitted
from pcc.proof.gc_disposal_derived_contracts import exterior,exterior_no_internal
from pcc.proof.gc_fresh_exact_disposal import ExactCensus,exact_from_marker
from pcc.proof.gc_census_disposal_verdict import census_graph
from pcc.proof.collector_census_recompute import selected_tracked
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collector_refinement import look,and_false
from pcc.proof.prelude import Inl,Inr


def filter_membership(hints:list[Nat],cell:Fn[Nat,Bool],large:Fn[Nat,Bool],current:Fn[Nat,Bool],q:Nat)->Eq[
        candidates(q,logged_input(hints,cell,large,current)),
        candidates(q,hints) and admitted(cell(q),large(q),current(q))]:
    match hints:
        case []:return Refl()
        case [obj,*rest]:
            tail=filter_membership(rest,cell,large,current,q)
            match look(q==obj),look(admitted(cell(obj),large(obj),current(obj))):
                case Inl(same),Inl(yes):
                    hit=trans(cong(lambda u:admitted(cell(u),large(u),current(u)),nat_eq_true(q,obj,same)),yes)
                    return rewrite(yes,rewrite(same,rewrite(hit,Refl())))
                case Inl(same),Inr(no):
                    hit=trans(cong(lambda u:admitted(cell(u),large(u),current(u)),nat_eq_true(q,obj,same)),no)
                    return rewrite(no,rewrite(same,rewrite(hit,trans(tail,trans(cong(lambda p:candidates(q,rest) and p,hit),and_false(candidates(q,rest)))))))
                case Inr(away),Inl(yes):return rewrite(yes,rewrite(away,tail))
                case Inr(away),Inr(no):return rewrite(no,rewrite(away,tail))


def actual_logged_membership(v:View,hints:list[Nat],cell:Fn[Nat,Bool],large:Fn[Nat,Bool],current:Fn[Nat,Bool],limit:Nat,
        run:Materialized[empty(),logged_input(hints,cell,large,current),limit,v],q:Nat)->Eq[
        tracked(v,q),candidates(q,hints) and admitted(cell(q),large(q),current(q))]:
    return trans(census_membership(empty(),logged_input(hints,cell,large,current),limit,v,run,q),
        filter_membership(hints,cell,large,current,q))

def logged_recompute(w: World,v: View,limit: Nat,words: Fn[Nat,Cell],m: Memory,
        hints:list[Nat],cell:Fn[Nat,Bool],large:Fn[Nat,Bool],current:Fn[Nat,Bool],
        run:Materialized[empty(),logged_input(hints,cell,large,current),limit,v],
        refs: Fn[Nat,List[Nat]],total: Fn[Nat,Nat],others: List[Edge],spare: Nat,
        own: Fn[Nat,Flags],roots: Roots,
        lookup: Pi[Nat,lambda q:Eq[w.node_of(At(q,0)),node_address(v,q)]],
        links: Links[v,m,v.items],head: Eq[words(6),Link(view_head(v,v.items))],
        counts: Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Eq[m.heap(q)(0),Count(nonneg(total(q)))]]],
        reads: Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Reads[layout(v,limit,words),m,w.slots_of(At(q,0)),refs(q)]]],
        zero_counts: Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Eq[m.heap(v.forward(q))(8),Count(nonneg(0))]]],
        zero_marks: Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Eq[m.heap(v.forward(q))(16),State(no_flags())]]],
        active: Eq[m.globals(0),State(no_flags())],single: Eq[m.globals(1),State(no_flags())],
        names: Pi[Nat,lambda x:Eq[m.globals(x),words(x)]],
        clear: Clear(layout(v,limit,words),m),top: Eq[limit,m.next],
        bound: Eq[limit<=m.next,True],
        none: Pi[Nat,lambda q:Eq[inside(lambda u:listed(u,as_batch(v.items)),others,q),0]],
        rooted: Rooted[setting(Whole(),w,layout(v,limit,words),m,refs,total,lambda _:no_flags(),no_flags(),
            lambda _:nonneg(0),v.items,as_batch(v.items)),m,own,roots],
        enough: Eq[room(layout(v,limit,words),no_flags(),
            flags_after(Whole(),lambda _:no_flags(),as_batch(v.items)),v.items)
            +(length(as_batch(v.items))+effort(roots))<spare+suc(length(as_batch(v.items))),True]) -> Judged[
        layout(v,limit,words),m,lambda q:listed(q,as_batch(v.items)),graph(refs,as_batch(v.items),others),
        total,lambda q:held_flag(no_flags()),lambda q:is_root(roots,own,q),
        lambda q:finalizer_ran(no_flags()),lambda q:turned(Whole(),no_flags()),
        recompute_reachability(spare+suc(length(as_batch(v.items))),w,m)]:
    valid=materialized_valid(empty(),logged_input(hints,cell,large,current),limit,v,empty_valid(limit),run)
    match full_view_line(w,v,limit,words,m,refs,total,valid,links,head,counts,reads):
        case Both(head_word,line):
            return recompute_marks(spare+suc(length(as_batch(v.items))),w,layout(v,limit,words),m,
                refs,total,lambda _:no_flags(),no_flags(),lambda _:nonneg(0),v.items,others,
                view_head(v,v.items),as_batch(v.items),spare,own,roots,
                index_from_materialization(w,v,limit,words,valid,lookup),Refl(),head_word,line,
                Scratch(zero_counts,zero_marks,active,single,bound,clear,names),none,reads,
                lambda q:lambda live:roster_member(v,limit,valid,q,live),clear,top,
                lambda q:lambda here:selected_tracked(v,limit,valid,q,here),
                lambda q:lambda here:Refl(),rooted,Refl(),enough)


def exact_logged_census(w:World,v:View,limit:Nat,words:Fn[Nat,Cell],m:Memory,
        hints:list[Nat],cell:Fn[Nat,Bool],large:Fn[Nat,Bool],current:Fn[Nat,Bool],
        run:Materialized[empty(),logged_input(hints,cell,large,current),limit,v],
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
    verdict=logged_recompute(w,v,limit,words,m,hints,cell,large,current,run,refs,total,exterior(batch,external),
        spare,own,roots,lookup,links,head,counts,reads,zero_counts,zero_marks,active,single,names,clear,top,bound,
        lambda q:exterior_no_internal(batch,external,q),rooted,enough)
    return exact_from_marker(layout(v,limit,words),m,v,logged_input(hints,cell,large,current),limit,run,refs,external,total,
        lambda q:is_root(roots,own,q),recompute_reachability(spare+suc(length(as_batch(v.items))),w,m),verdict)
