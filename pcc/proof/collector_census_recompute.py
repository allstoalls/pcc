"""The freshly materialized census supplies the actual whole marking pass.

The roster is derived from both enumeration streams and their successful
materialization. Its actual owner/next links, index lookup and slot memory
construct the collector's Line/Indexed, and initial zero scratch fields
construct Scratch. Exact census/allocator correspondence, complete slot
classification and root admission remain runtime witnesses.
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
    Links, Materialized, Registry, Valid, View, as_batch, empty, fresh_census, full_view_line,
    index_from_materialization, layout, lists, node_address, roster_member, tracked, view_head,
)
from pcc.proof.materialized_census_source import whole_input
from pcc.proof.memory import At, Cell, Count, Flags, Link, Memory, State, World, flags_zero
from pcc.proof.prelude import Both, Cons, Eq, List, Nil, Refl, cong, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, Pi, nonneg, suc


def roster_listed(items: List[Nat],q: Nat) -> Eq[listed(q,as_batch(items)),lists(q,items)]:
    match items:
        case Nil():
            return Refl()
        case Cons(x,rest):
            return cong(lambda b:q==x or b,roster_listed(rest,q))


def selected_tracked(v: View,limit: Nat,valid: Valid[v,limit],q: Nat,
        here: Eq[listed(q,as_batch(v.items)),True]) -> Eq[tracked(v,q),True]:
    match valid:
        case Registry(_,_,_,_,_,_,exact):
            return trans(exact(q),trans(sym(roster_listed(v.items,q)),here))


def full_census_recompute(w: World,v: View,limit: Nat,words: Fn[Nat,Cell],m: Memory,
        small: list[Nat],sm: Fn[Nat,Bool],large: list[Nat],lm: Fn[Nat,Bool],
        run: Materialized[empty(),whole_input(small,sm,large,lm),limit,v],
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
    match fresh_census(small,sm,large,lm,limit,v,run):
        case Both(valid,_):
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
