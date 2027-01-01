"""Stopped snapshot agreement from physical header and graph observations.

Given the physical layout/registry liveness relation, observed count
words and the physical graph-history invariant, the separately assumed
count, incoming-count, and edge-membership agreements are derived.
Actual hold membership and root protection remain distinct witnesses.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg,linear
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Inl,Inr,trans,sym,cong,absurd
from pcc.proof.memory import Cell,Count
from pcc.proof.integer import pos
from pcc.proof.collection import Edge,Ref,Member,inside,into,tally
from pcc.proof.collector_refinement import look,true_is_false
from pcc.proof.collector_dispose import Deal,before
from pcc.proof.collector_verdict import listed
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_field_edge_agreement import positive_edge_count,member_from_positive
from pcc.proof.gc_deal_observed_owners import snapshot_edges,observed_deal
from pcc.proof.gc_snapshot_owner_agreement import counted_live,agreement_sound
from pcc.proof.gc_snapshot_root_refresh import refresh,refresh_sound


def count_word(c:Cell)->Nat:
    match c:
        case Count(i):return pos(i)
        case _:return 0


def all_objects(_:Nat)->Bool:
    return True


def inside_every(edges:List[Edge],q:Nat)->Eq[inside(all_objects,edges,q),into(edges,q)]:
    match edges:
        case Nil():return Refl()
        case Cons(Ref(_,v),rest):
            return cong(lambda n:tally(v==q,n),inside_every(rest,q))


def dead_count(h:Heap,q:Nat,good:Sound[h],dead:Eq[h.live(q),False])->Eq[h.counts(q),0]:
    match look(1<=h.counts(q)):
        case Inl(positive):return absurd(true_is_false(h.live(q),counted_live(h,q,good,positive),dead))
        case Inr(zero):return linear(zero)


def physical_counts(d:Deal,h:Heap,good:Sound[h],words:CountWords(h,d.j.s.base),
        lives:Pi[Nat,lambda q:Eq[d.live(q),h.live(q)]],
        header:Pi[Nat,lambda q:Fn[Eq[d.live(q),True],Eq[d.j.s.base.heap(q)(0),Count(nonneg(d.counts(q)))]]],
        absent:Pi[Nat,lambda q:Fn[Eq[d.live(q),False],Eq[d.counts(q),0]]],q:Nat)->Eq[d.counts(q),h.counts(q)]:
    match look(d.live(q)):
        case Inl(live):
            return cong(count_word,trans(sym(header(q)(live)),words(q)(trans(sym(lives(q)),live))))
        case Inr(dead):
            return trans(absent(q)(dead),sym(dead_count(h,q,good,trans(sym(lives(q)),dead))))


def graph_incoming(d:Deal,h:Heap,graph:Pi[Fn[Nat,Bool],lambda batch:Pi[Nat,lambda q:Eq[
        inside(batch,snapshot_edges(d),q),inside(batch,h.edges,q)]]],q:Nat)->Eq[into(snapshot_edges(d),q),into(h.edges,q)]:
    return trans(sym(inside_every(snapshot_edges(d),q)),trans(graph(all_objects)(q),inside_every(h.edges,q)))


def graph_membership(d:Deal,h:Heap,graph:Pi[Fn[Nat,Bool],lambda batch:Pi[Nat,lambda q:Eq[
        inside(batch,snapshot_edges(d),q),inside(batch,h.edges,q)]]],s:Nat,t:Nat,here:Member[Ref(s,t),snapshot_edges(d)])->Member[Ref(s,t),h.edges]:
    return member_from_positive(h.edges,s,t,trans(sym(cong(lambda n:1<=n,graph(lambda u:u==s)(t))),
        positive_edge_count(snapshot_edges(d),s,t,here)))


def sound_from_physical_snapshot(d:Deal,h:Heap,good:Sound[h],words:CountWords(h,d.j.s.base),
        lives:Pi[Nat,lambda q:Eq[d.live(q),h.live(q)]],
        header:Pi[Nat,lambda q:Fn[Eq[d.live(q),True],Eq[d.j.s.base.heap(q)(0),Count(nonneg(d.counts(q)))]]],
        absent:Pi[Nat,lambda q:Fn[Eq[d.live(q),False],Eq[d.counts(q),0]]],
        graph:Pi[Fn[Nat,Bool],lambda batch:Pi[Nat,lambda q:Eq[inside(batch,snapshot_edges(d),q),inside(batch,h.edges,q)]]],
        holds:Pi[Nat,lambda q:Eq[listed(q,d.items),h.held(q)]],
        roots:Pi[Nat,lambda q:Fn[Eq[d.rooted(q),True],Eq[h.live(q),True]]])->Sound[before(observed_deal(d))]:
    current=refresh(h,d.rooted)
    return agreement_sound(d,current,refresh_sound(h,d.rooted,good,roots),
        lambda q:physical_counts(d,h,good,words,lives,header,absent,q),lives,
        lambda q:graph_incoming(d,h,graph,q),holds,lambda q:Refl(),
        lambda s:lambda t:lambda here:graph_membership(d,h,graph,s,t,here))
