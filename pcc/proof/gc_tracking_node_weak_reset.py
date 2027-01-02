"""Actual completed tracked-node publication resets weak and held bits.

A reused node can have old state words, but the successful source
initialization overwrites all flags before the completed locked image.
With the actual post-publication index and owner this node's weak query
misses, even when raw storage was reused. Interrupted publication and
full outside/dropped membership history remain separate.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,nonneg
from pcc.proof.prelude import Eq,Refl,And,Both,Tt,trans,cong
from pcc.proof.memory import World,Memory,At,Global,Link,Count,State,Done,cell,same_kind,put,store,Out
from pcc.proof.collector_refinement import Layout,Indexed,branch,step,one_if
from pcc.proof.root_transfer import put_here
from pcc.proof.gc_tracking_node_weak_reset_source import fresh_flags,initialize_track_words,initialized_track
from pcc.proof.gc_weak_candidate_query import weak_bit,actual_candidate_word
from pcc.proof.gc_weak_candidate_query_source import weak_candidate_query


def track_owner(m:Memory,n:Nat,v:Nat)->Memory:return put(m,At(n,0),0,Link(At(v,0)))


def track_scratch(m:Memory,n:Nat,v:Nat)->Memory:return put(track_owner(m,n,v),At(n,0),8,Count(nonneg(0)))


def actual_track_words(m:Memory,n:Nat,v:Nat,owner_room:Eq[same_kind(m.heap(n)(0),Link(At(v,0))),True],
        scratch_room:Eq[same_kind(m.heap(n)(8),Count(nonneg(0))),True],flag_room:Eq[same_kind(m.heap(n)(16),State(fresh_flags())),True])->Eq[
            initialize_track_words(m,n,v),Done(initialized_track(m,n,v),Tt())]:
    owner:Eq[store(m,At(n,0),0,Link(At(v,0))),Done(track_owner(m,n,v),Tt())]=branch(owner_room,Refl())
    scratch:Eq[store(track_owner(m,n,v),At(n,0),8,Count(nonneg(0))),Done(track_scratch(m,n,v),Tt())]=branch(scratch_room,Refl())
    flags:Eq[store(track_scratch(m,n,v),At(n,0),16,State(fresh_flags())),Done(initialized_track(m,n,v),Tt())]=branch(flag_room,Refl())
    return step(owner,step(scratch,flags))


def initialized_owner(m:Memory,n:Nat,v:Nat)->Eq[initialized_track(m,n,v).heap(n)(0),Link(At(v,0))]:
    return put_here(m,n,0,Link(At(v,0)))


def initialized_flags(m:Memory,n:Nat,v:Nat)->Eq[initialized_track(m,n,v).heap(n)(16),State(fresh_flags())]:
    return put_here(track_scratch(m,n,v),n,16,State(fresh_flags()))


def initialized_collecting(m:Memory,n:Nat,v:Nat,c:Nat)->Eq[cell(initialized_track(m,n,v),Global(c),0),cell(m,Global(c),0)]:return Refl()


def new_tracked_weak_miss(w:World,k:Layout,m:Memory,v:Nat,collecting:Nat,active:Int,index:Indexed[w,k],known:Eq[k.tracked(v),True],
        collecting_word:Eq[cell(m,Global(collecting),0),Count(active)],running:Eq[active==nonneg(0),False],
        owner_room:Eq[same_kind(m.heap(k.node(v))(0),Link(At(v,0))),True],scratch_room:Eq[same_kind(m.heap(k.node(v))(8),Count(nonneg(0))),True],
        flag_room:Eq[same_kind(m.heap(k.node(v))(16),State(fresh_flags())),True])->And[
            Eq[initialize_track_words(m,k.node(v),v),Done(initialized_track(m,k.node(v),v),Tt())],
            Eq[weak_candidate_query(w,initialized_track(m,k.node(v),v),Global(collecting),At(v,0)),Done(initialized_track(m,k.node(v),v),nonneg(0))]]:
    after=initialized_track(m,k.node(v),v)
    return Both(actual_track_words(m,k.node(v),v,owner_room,scratch_room,flag_room),actual_candidate_word(w,after,k,Global(collecting),active,v,fresh_flags(),index,known,
        trans(initialized_collecting(m,k.node(v),v,collecting),collecting_word),running,initialized_owner(m,k.node(v),v),initialized_flags(m,k.node(v),v)))
