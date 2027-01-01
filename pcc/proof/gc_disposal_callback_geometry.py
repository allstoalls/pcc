"""Prepare the callback disposal from the revalidated physical record roster.

The actual record-to-array witness produces StableRows. Capture
uniqueness is transported through deletion; the source recheck
supplies the covered-member relation. Slot geometry and maintained
ownership construct all the other disposal-side contracts as in the
quiet branch, but the plan retains actual null holes.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,suc,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Just,Nothing,And,Both,subst,sym,trans
from pcc.proof.arithmetic import band_left,band_right,both
from pcc.proof.memory import At,Count,State,Link
from pcc.proof.collection import Edge,Ref,Member,into
from pcc.proof.heap_safety import Heap,Run,Sound,empty_heap
from pcc.proof.collector_ground import Parted,Apart
from pcc.proof.collector_clear import dead,frees
from pcc.proof.collector_refinement import Reads,covered
from pcc.proof.collector_dispose import Deal,Dealt,before,nothing,doomed,unseen
from pcc.proof.collector_end_to_end import Prepared,Prepare
from pcc.proof.collector_plan import Job
from pcc.proof.collector_hold import Spread,SpreadEnd,SpreadBlank,SpreadObject
from pcc.proof.collector_free import Room
from pcc.proof.collector_select import unmarked
from pcc.proof.collector_progress import seen
from pcc.proof.collector_settle import Once
from pcc.proof.collector_batch import length
from pcc.proof.collector_disposal_kind import deferred_kind
from pcc.proof.collector_verdict import listed
from pcc.proof.callback_hold_ownership_source import Record
from pcc.proof.gc_revalidated_batch_once import original_objects,revalidated_objects,transferred_once
from pcc.proof.gc_deal_observed_owners import observed_deal,snapshot_edges
from pcc.proof.gc_snapshot_owner_agreement import run_agreement_sound
from pcc.proof.gc_disposal_fresh_prepared import fresh_job,fresh_choice
from pcc.proof.gc_disposal_fresh_plan import planned_final
from pcc.proof.gc_disposal_slot_partition import full_owned,split_from_same_reads
from pcc.proof.gc_disposal_derived_contracts import exterior,exterior_no_internal,split_implies_fewer,base_types_imply_spares
from pcc.proof.gc_disposal_initial_memory import initial_kept,tags_from_words,fresh_raw_untouched
from pcc.proof.gc_disposal_clear_inventory import FreshRows,lists_from_same_reads
from pcc.proof.gc_disposal_physical_slot_freshness import AddressesOnce,present,finish_words
from pcc.proof.gc_disposal_global_slot_freshness import addresses_for,fresh_rows_from_global_addresses
from pcc.proof.gc_disposal_closing_from_reads import PhysicalRoles,closing_from_reads
from pcc.proof.gc_disposal_revalidated_plan import RecordsWords,StableRows,StableEnd,StableBlank,StableObject,rows_from_records,plan_revalidated


def callback_deal(d:Deal,records:List[Record],whole:List[Edge],
        reads:Pi[Nat,lambda u:Reads[d.j.s.k,d.j.s.base,d.j.s.w.slots_of(At(u,0)),d.refs(u)]])->Deal:
    j=fresh_job(d,reads)
    items=revalidated_objects(records)
    return observed_deal(Dealt(j,d.active,d.g,d.counts,d.j.s.base,d.live,d.owners,d.rooted,d.finalized,
        d.refs,full_owned(d.j.s.w,d.j.s.k,d.j.s.base,d.refs,reads),items,
        exterior(lambda q:listed(q,items),whole),planned_final(j,lambda _:False,items),d.spare))


def stable_spread(j:Job,i:Nat,items:List[Maybe[Nat]],rows:StableRows[j,i,items])->Spread[j.s,j.desk,j.start,i,items]:
    match items,rows:
        case Nil(),StableEnd():return SpreadEnd()
        case Cons(Nothing(),rest),StableBlank(word,more):
            return SpreadBlank(word,stable_spread(j,suc(i),rest,more))
        case Cons(Just(u),rest),StableObject(known,word,owner,more):
            return SpreadObject(known,word,owner,stable_spread(j,suc(i),rest,more))


def covered_free_selected(d:Deal,
        covered_member:Pi[Nat,lambda v:Fn[Eq[covered(d.j.s.k,d.active,d.g,v),True],Eq[listed(v,d.items),True]]],
        dies:Pi[Nat,lambda v:Eq[frees(d.j.s.k,d.active,d.g,d.j.kind,v),d.j.freed(v)]],
        v:Nat,gone:Eq[d.j.freed(v),True])->Eq[doomed(d,v),True]:
    yes=trans(dies(v),gone)
    dead_yes=band_left(dead(d.j.s.k,d.active,d.g,v),not deferred_kind(d.j.kind(v)),yes)
    cover_yes=band_left(covered(d.j.s.k,d.active,d.g,v),unmarked(d.g(v)),dead_yes)
    mark_no=trans(sym(unseen(d.g(v))),band_right(covered(d.j.s.k,d.active,d.g,v),unmarked(d.g(v)),dead_yes))
    return both(covered_member(v)(cover_yes),mark_no)


def prepare_with_sound(d:Deal,records:List[Record],whole:List[Edge],
        reads:Pi[Nat,lambda u:Reads[d.j.s.k,d.j.s.base,d.j.s.w.slots_of(At(u,0)),d.refs(u)]],
        apart:Parted[d.j.s],
        states:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],Eq[d.j.s.base.heap(d.j.s.k.node(v))(16),State(d.g(v))]]],
        counted:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[d.j.s.base.heap(v)(0),Count(nonneg(d.counts(v)))]]],
        words:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[d.j.s.base.heap(v)(8),Count(d.j.kind(v))]]],
        no_tag_slot:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[d.j.s.spot(v)(8),False]]],
        subset:Eq[d.j.s.base.globals(0),State(d.active)],
        actual_rows:RecordsWords[fresh_job(d,reads),0,records],original:List[Maybe[Nat]],unique:Once(original),
        captured:Eq[original_objects(records),original],
        coverage:Pi[Nat,lambda v:Fn[Eq[listed(v,revalidated_objects(records)),True],Eq[covered(d.j.s.k,d.active,d.g,v),True]]],
        covered_member:Pi[Nat,lambda v:Fn[Eq[covered(d.j.s.k,d.active,d.g,v),True],Eq[listed(v,revalidated_objects(records)),True]]],
        roles:Pi[Nat,lambda v:Fn[Eq[listed(v,revalidated_objects(records)),True],Eq[fresh_job(d,reads).freed(v),True],
            PhysicalRoles[fresh_job(d,reads),v,d.j.s.w.slots_of(At(v,0))]]],
        slot_unique:AddressesOnce(addresses_for(d.j.s.w,lambda v:unmarked(d.g(v)),revalidated_objects(records))),
        clear_spot:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[
            Eq[present(b,o,addresses_for(d.j.s.w,lambda v:unmarked(d.g(v)),revalidated_objects(records))),True],Eq[d.j.s.spot(b)(o),True]]]],
        clear_end:Eq[finish_words(lambda b:lambda o:nothing(b,o),addresses_for(d.j.s.w,lambda v:unmarked(d.g(v)),revalidated_objects(records))),d.j.cleared],
        targets:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[v,d.refs(u)],Eq[d.j.s.thing(v),True]]]],
        desk_node:Eq[d.j.s.k.is_node(d.j.desk),False],bag_node:Eq[d.j.s.k.is_node(d.j.bag),False],
        desk_thing:Eq[d.j.s.thing(d.j.desk),False],bag_thing:Eq[d.j.s.thing(d.j.bag),False],
        desk_spot:Pi[Nat,lambda o:Eq[d.j.s.spot(d.j.desk)(o),False]],
        bag_spot:Pi[Nat,lambda o:Eq[d.j.s.spot(d.j.bag)(o),False]],
        two:Eq[d.j.desk==d.j.bag,False],
        room:Room(d.j.desk,d.j.start,length(revalidated_objects(records)),d.j.s.base),
        space:Room(d.j.bag,0,length(revalidated_objects(records)),d.j.s.base),
        good:Sound[before(callback_deal(d,records,whole,reads))],
        base_tags:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[v,fresh_job(d,reads).bases(u)],Eq[deferred_kind(d.j.kind(v)),True]]]])->And[
            Prepared[callback_deal(d,records,whole,reads)],Spread[d.j.s,d.j.desk,d.j.start,0,revalidated_objects(records)]]:
    match apart:
        case Apart(index,_,_,_,_):
            f=callback_deal(d,records,whole,reads)
            j=fresh_job(d,reads)
            items=revalidated_objects(records)
            rows=rows_from_records(j,0,records,actual_rows)
            one=transferred_once(records,original,items,captured,Refl(),unique)
            unmarked_vertex:Fn[Nat,Bool]=lambda v:unmarked(d.g(v))
            done:Fn[Nat,Nat,Bool]=lambda b:lambda o:nothing(b,o)
            fresh_rows=subst(lambda end:FreshRows[d.j.s,unmarked_vertex,done,items,end],clear_end,
                fresh_rows_from_global_addresses(d.j.s,unmarked_vertex,done,items,d.refs,reads,slot_unique,lambda b:lambda o:lambda _:Refl(),clear_spot))
            split=split_from_same_reads(d.j.s.w,d.j.s.k,d.j.s.base,d.refs,reads)
            prepared:Prepared[f]=Prepare(apart,index,initial_kept(d.j.s,d.g,d.counts,states,counted),
                tags_from_words(d.j.s,d.j.kind,words,no_tag_slot),subset,
                lists_from_same_reads(d.j.s,unmarked_vertex,done,items,d.j.cleared,d.refs,reads,targets,fresh_rows),
                plan_revalidated(j,d.g,lambda _:False,0,items,apart,rows,one,lambda v:lambda _:Refl(),
                    lambda v:lambda here:fresh_choice(d,reads,v,coverage(v)(here)),
                    lambda v:lambda here:lambda freed:closing_from_reads(j,v,d.j.s.w.slots_of(At(v,0)),d.refs(v),reads(v),roles(v)(here)(freed)),
                    desk_node,bag_node,desk_thing,bag_thing),
                lambda v:Refl(),lambda v:lambda gone:covered_free_selected(f,covered_member,lambda _:Refl(),v,gone),
                lambda o:fresh_raw_untouched(d.j.s,d.j.desk,desk_node,desk_thing,desk_spot,o),
                lambda o:fresh_raw_untouched(d.j.s,d.j.bag,bag_node,bag_thing,bag_spot,o),
                desk_thing,bag_thing,two,room,space,good,split,
                split_implies_fewer(d.refs,full_owned(d.j.s.w,d.j.s.k,d.j.s.base,d.refs,reads),j.bases,split),
                base_types_imply_spares(f,base_tags,lambda v:Refl()),
                lambda v:exterior_no_internal(lambda q:listed(q,items),whole,v),one)
            return Both(prepared,stable_spread(j,0,items,rows))


def prepare_from_callback_records(d:Deal,records:List[Record],whole:List[Edge],
        reads:Pi[Nat,lambda u:Reads[d.j.s.k,d.j.s.base,d.j.s.w.slots_of(At(u,0)),d.refs(u)]],
        apart:Parted[d.j.s],
        states:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],Eq[d.j.s.base.heap(d.j.s.k.node(v))(16),State(d.g(v))]]],
        counted:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[d.j.s.base.heap(v)(0),Count(nonneg(d.counts(v)))]]],
        words:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[d.j.s.base.heap(v)(8),Count(d.j.kind(v))]]],
        no_tag_slot:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[d.j.s.spot(v)(8),False]]],
        subset:Eq[d.j.s.base.globals(0),State(d.active)],
        actual_rows:RecordsWords[fresh_job(d,reads),0,records],original:List[Maybe[Nat]],unique:Once(original),
        captured:Eq[original_objects(records),original],
        coverage:Pi[Nat,lambda v:Fn[Eq[listed(v,revalidated_objects(records)),True],Eq[covered(d.j.s.k,d.active,d.g,v),True]]],
        covered_member:Pi[Nat,lambda v:Fn[Eq[covered(d.j.s.k,d.active,d.g,v),True],Eq[listed(v,revalidated_objects(records)),True]]],
        roles:Pi[Nat,lambda v:Fn[Eq[listed(v,revalidated_objects(records)),True],Eq[fresh_job(d,reads).freed(v),True],
            PhysicalRoles[fresh_job(d,reads),v,d.j.s.w.slots_of(At(v,0))]]],
        slot_unique:AddressesOnce(addresses_for(d.j.s.w,lambda v:unmarked(d.g(v)),revalidated_objects(records))),
        clear_spot:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[
            Eq[present(b,o,addresses_for(d.j.s.w,lambda v:unmarked(d.g(v)),revalidated_objects(records))),True],Eq[d.j.s.spot(b)(o),True]]]],
        clear_end:Eq[finish_words(lambda b:lambda o:nothing(b,o),addresses_for(d.j.s.w,lambda v:unmarked(d.g(v)),revalidated_objects(records))),d.j.cleared],
        targets:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[v,d.refs(u)],Eq[d.j.s.thing(v),True]]]],
        desk_node:Eq[d.j.s.k.is_node(d.j.desk),False],bag_node:Eq[d.j.s.k.is_node(d.j.bag),False],
        desk_thing:Eq[d.j.s.thing(d.j.desk),False],bag_thing:Eq[d.j.s.thing(d.j.bag),False],
        desk_spot:Pi[Nat,lambda o:Eq[d.j.s.spot(d.j.desk)(o),False]],
        bag_spot:Pi[Nat,lambda o:Eq[d.j.s.spot(d.j.bag)(o),False]],
        two:Eq[d.j.desk==d.j.bag,False],
        room:Room(d.j.desk,d.j.start,length(revalidated_objects(records)),d.j.s.base),
        space:Room(d.j.bag,0,length(revalidated_objects(records)),d.j.s.base),
        h:Heap,run:Run[empty_heap(),h],
        same_counts:Pi[Nat,lambda v:Eq[d.counts(v),h.counts(v)]],
        same_lives:Pi[Nat,lambda v:Eq[d.live(v),h.live(v)]],
        same_incoming:Pi[Nat,lambda v:Eq[into(snapshot_edges(callback_deal(d,records,whole,reads)),v),into(h.edges,v)]],
        same_holds:Pi[Nat,lambda v:Eq[listed(v,revalidated_objects(records)),h.held(v)]],
        same_roots:Pi[Nat,lambda v:Eq[d.rooted(v),h.rooted(v)]],
        edge_map:Pi[Nat,lambda s:Pi[Nat,lambda v:Fn[Member[Ref(s,v),snapshot_edges(callback_deal(d,records,whole,reads))],Member[Ref(s,v),h.edges]]]],
        base_tags:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[v,fresh_job(d,reads).bases(u)],Eq[deferred_kind(d.j.kind(v)),True]]]])->And[
            Prepared[callback_deal(d,records,whole,reads)],Spread[d.j.s,d.j.desk,d.j.start,0,revalidated_objects(records)]]:
    f=callback_deal(d,records,whole,reads)
    good=run_agreement_sound(f,h,run,same_counts,same_lives,same_incoming,same_holds,same_roots,edge_map)
    return prepare_with_sound(d,records,whole,reads,apart,states,counted,words,no_tag_slot,subset,
        actual_rows,original,unique,captured,coverage,covered_member,roles,slot_unique,clear_spot,
        clear_end,targets,desk_node,bag_node,desk_thing,bag_thing,desk_spot,bag_spot,two,room,space,good,base_tags)
