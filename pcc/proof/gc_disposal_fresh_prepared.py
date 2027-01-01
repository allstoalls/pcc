"""Assemble the quiet-path Prepared contract from one physical snapshot.

Its owned/base lists, exterior edges, free predicate, initial memory
frame, plan, multiplicity inclusion and fresh set are constructed here.
The remaining physical witnesses are explicit: real layout and word
readings, complete role/edge inventory, selected coverage, clear-slot
order, closing rules, storage separation and maintained heap soundness.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,rewrite,nonneg
from pcc.proof.prelude import Eq,Refl,List
from pcc.proof.memory import At,Count,State,Link
from pcc.proof.collection import Edge,Member,First,Later
from pcc.proof.heap_safety import Sound
from pcc.proof.collector_refinement import Reads,covered
from pcc.proof.collector_ground import Parted,Apart
from pcc.proof.collector_clear import frees,Lists
from pcc.proof.collector_plan import Job,Duty,Closing
from pcc.proof.collector_dispose import Deal,Dealt,before,doomed,nothing
from pcc.proof.collector_progress import seen
from pcc.proof.collector_end_to_end import Prepared,Prepare
from pcc.proof.collector_free import Room
from pcc.proof.collector_select import Row,unmarked
from pcc.proof.collector_settle import Once
from pcc.proof.collector_batch import length
from pcc.proof.collector_disposal_kind import deferred_kind
from pcc.proof.collector_verdict import listed
from pcc.proof.materialized_census import as_batch
from pcc.proof.gc_deal_observed_owners import observed_deal
from pcc.proof.gc_disposal_slot_partition import full_owned,full_bases,split_from_same_reads
from pcc.proof.gc_disposal_derived_contracts import exterior,exterior_no_internal,split_implies_fewer,base_types_imply_spares
from pcc.proof.gc_disposal_initial_memory import initial_kept,tags_from_words,fresh_raw_untouched
from pcc.proof.gc_disposal_fresh_plan import planned_final,row_spread,plan_fresh
from pcc.proof.gc_disposal_clear_inventory import FreshRows,lists_from_same_reads
from pcc.proof.gc_disposal_selected_less import exact_selection_implies_less


def fresh_job(d:Deal,reads:Pi[Nat,lambda u:Reads[d.j.s.k,d.j.s.base,d.j.s.w.slots_of(At(u,0)),d.refs(u)]])->Job:
    return Duty(d.j.s,d.j.kind,d.j.desk,d.j.bag,d.j.start,d.j.cleared,
        lambda v:frees(d.j.s.k,d.active,d.g,d.j.kind,v),full_bases(d.j.s.w,d.j.s.k,d.j.s.base,d.refs,reads))


def fresh_deal(d:Deal,us:List[Nat],whole:List[Edge],
        reads:Pi[Nat,lambda u:Reads[d.j.s.k,d.j.s.base,d.j.s.w.slots_of(At(u,0)),d.refs(u)]])->Deal:
    j=fresh_job(d,reads)
    return observed_deal(Dealt(j,d.active,d.g,d.counts,d.j.s.base,d.live,d.owners,d.rooted,d.finalized,
        d.refs,full_owned(d.j.s.w,d.j.s.k,d.j.s.base,d.refs,reads),as_batch(us),
        exterior(lambda q:listed(q,as_batch(us)),whole),planned_final(j,lambda _:False,as_batch(us)),d.spare))


def fresh_choice(d:Deal,reads:Pi[Nat,lambda u:Reads[d.j.s.k,d.j.s.base,d.j.s.w.slots_of(At(u,0)),d.refs(u)]],
        v:Nat,covered_here:Eq[covered(d.j.s.k,d.active,d.g,v),True])->Eq[
            unmarked(d.g(v)) and not deferred_kind(d.j.kind(v)),fresh_job(d,reads).freed(v)]:
    return rewrite(covered_here,Refl())


def fresh_prepared(d:Deal,us:List[Nat],whole:List[Edge],
        reads:Pi[Nat,lambda u:Reads[d.j.s.k,d.j.s.base,d.j.s.w.slots_of(At(u,0)),d.refs(u)]],
        apart:Parted[d.j.s],
        states:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],Eq[d.j.s.base.heap(d.j.s.k.node(v))(16),State(d.g(v))]]],
        counted:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[d.j.s.base.heap(v)(0),Count(nonneg(d.counts(v)))]]],
        words:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[d.j.s.base.heap(v)(8),Count(d.j.kind(v))]]],
        no_tag_slot:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[d.j.s.spot(v)(8),False]]],
        subset:Eq[d.j.s.base.globals(0),State(d.active)],
        row:Row[d.j.s.k,d.j.s.base,d.j.desk,d.j.start,0,us],unique:Once(as_batch(us)),
        known:Pi[Nat,lambda v:Fn[Eq[listed(v,as_batch(us)),True],Eq[d.j.s.k.tracked(v),True]]],
        owners:Pi[Nat,lambda v:Fn[Eq[listed(v,as_batch(us)),True],Eq[d.j.s.base.heap(d.j.s.k.node(v))(0),Link(At(v,0))]]],
        coverage:Pi[Nat,lambda v:Fn[Eq[listed(v,as_batch(us)),True],Eq[covered(d.j.s.k,d.active,d.g,v),True]]],
        closing:Pi[Nat,lambda v:Fn[Eq[listed(v,as_batch(us)),True],Eq[fresh_job(d,reads).freed(v),True],
            Closing[fresh_job(d,reads),v,d.j.s.w.slots_of(At(v,0)),fresh_job(d,reads).bases(v)]]],
        clear_rows:FreshRows[d.j.s,lambda v:unmarked(d.g(v)),lambda b:lambda o:nothing(b,o),as_batch(us),d.j.cleared],
        targets:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[v,d.refs(u)],Eq[d.j.s.thing(v),True]]]],
        whole_roster:Fn[Nat,Bool],
        tracked_roster:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],Eq[whole_roster(v),True]]],
        selected_exact:Pi[Nat,lambda v:Eq[listed(v,as_batch(us)),whole_roster(v) and not seen(d.g(v))]],
        desk_node:Eq[d.j.s.k.is_node(d.j.desk),False],bag_node:Eq[d.j.s.k.is_node(d.j.bag),False],
        desk_thing:Eq[d.j.s.thing(d.j.desk),False],bag_thing:Eq[d.j.s.thing(d.j.bag),False],
        desk_spot:Pi[Nat,lambda o:Eq[d.j.s.spot(d.j.desk)(o),False]],
        bag_spot:Pi[Nat,lambda o:Eq[d.j.s.spot(d.j.bag)(o),False]],
        two:Eq[d.j.desk==d.j.bag,False],
        room:Room(d.j.desk,d.j.start,length(as_batch(us)),d.j.s.base),
        space:Room(d.j.bag,0,length(as_batch(us)),d.j.s.base),
        good:Sound[before(fresh_deal(d,us,whole,reads))],
        base_tags:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[v,fresh_job(d,reads).bases(u)],Eq[deferred_kind(d.j.kind(v)),True]]]])->Prepared[fresh_deal(d,us,whole,reads)]:
    match apart:
        case Apart(index,_,_,_,_):
            j=fresh_job(d,reads)
            split=split_from_same_reads(d.j.s.w,d.j.s.k,d.j.s.base,d.refs,reads)
            return Prepare(apart,index,initial_kept(d.j.s,d.g,d.counts,states,counted),
                tags_from_words(d.j.s,d.j.kind,words,no_tag_slot),subset,
                lists_from_same_reads(d.j.s,lambda v:unmarked(d.g(v)),lambda b:lambda o:nothing(b,o),as_batch(us),d.j.cleared,d.refs,reads,targets,clear_rows),
                plan_fresh(j,d.g,lambda _:False,0,us,apart,row_spread(j,0,us,row,known,owners),unique,
                    lambda v:lambda _:Refl(),lambda v:lambda here:fresh_choice(d,reads,v,coverage(v)(here)),
                    closing,desk_node,bag_node,desk_thing,bag_thing),
                lambda v:Refl(),
                lambda v:lambda gone:exact_selection_implies_less(fresh_deal(d,us,whole,reads),whole_roster,tracked_roster,selected_exact,lambda _:Refl(),v,gone),
                lambda o:fresh_raw_untouched(d.j.s,d.j.desk,desk_node,desk_thing,desk_spot,o),
                lambda o:fresh_raw_untouched(d.j.s,d.j.bag,bag_node,bag_thing,bag_spot,o),
                desk_thing,bag_thing,two,room,space,good,split,
                split_implies_fewer(d.refs,full_owned(d.j.s.w,d.j.s.k,d.j.s.base,d.refs,reads),j.bases,split),
                base_types_imply_spares(fresh_deal(d,us,whole,reads),base_tags,lambda v:Refl()),
                lambda v:exterior_no_internal(lambda q:listed(q,as_batch(us)),whole,v),unique)
