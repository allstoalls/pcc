"""Stable callback retirement from the maintained source ownership history.

As in the quiet path, actual allocation footprints and the stopped root
roster derive global slot uniqueness and current heap Sound. Physical
records, source recheck, and observed late preparation remain witnesses.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,suc,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Just,Nothing,And,Both,subst,sym,trans
from pcc.proof.arithmetic import band_left,band_right,both
from pcc.proof.memory import At,Count,State,Link
from pcc.proof.collection import Edge,Ref,Member,into
from pcc.proof.heap_safety import Heap,Sound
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

from pcc.proof.runtime import Int
from pcc.proof.prelude import Unit,Tt
from pcc.proof.memory import World,Memory,Flags,Out,Done,bind
from pcc.proof.collector_runtime import Roots
from pcc.proof.collector_dispose import Retired,after,fuel_of
from pcc.proof.collector_end_to_end import RecheckInput,source_recheck,actual_recheck,rearm_then_late,subsequent
from pcc.proof.collector_disposal_source import collect_rearm
from pcc.proof.late_weakref import WeakCells,late_program
from pcc.proof.late_weakref_source import late_scan
from pcc.proof.gc_disposal_callback_geometry import callback_deal,prepare_with_sound
from pcc.proof.gc_rearm_after_recheck import recheck_ready,early_job
from pcc.proof.gc_rearm_observed_end_v2 import observed_rearm_retire



from pcc.proof.gc_selected_footprints import Selection,selected_address_freshness
from pcc.proof.gc_single_backing_global_freshness import Footprint,Footprints
from pcc.proof.gc_source_mutator_history import SourceHistory
from pcc.proof.gc_snapshot_root_refresh import observed_roots_snapshot
from pcc.proof.gc_actual_root_roster_live import SlotsLive,GroupsLive,FramesLive,roster_live
from pcc.proof.collector_runtime import is_root

def callback_from_history_and_roster(d:Deal,records:List[Record],whole:List[Edge],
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
        roster:List[Footprint],raw_owner:Fn[Nat,Maybe[Nat]],
        selected_footprints:Selection[d.j.s.w,lambda v:unmarked(d.g(v)),revalidated_objects(records),roster],
        footprints:Footprints[d.j.s.thing,raw_owner,roster],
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
        start:Heap,h:Heap,history:SourceHistory[start,h],starting:Sound[start],
        root_roster:Roots,root_flags:Fn[Nat,Flags],
        pins:SlotsLive(h.live,root_roster.pins),stack:FramesLive(h.live,root_roster.stack),
        frames:GroupsLive(h.live,root_roster.frames),waiting:GroupsLive(h.live,root_roster.waiting),
        handles:SlotsLive(h.live,root_roster.handles),
        same_counts:Pi[Nat,lambda v:Eq[d.counts(v),h.counts(v)]],
        same_lives:Pi[Nat,lambda v:Eq[d.live(v),h.live(v)]],
        same_incoming:Pi[Nat,lambda v:Eq[into(snapshot_edges(callback_deal(d,records,whole,reads)),v),into(h.edges,v)]],
        same_holds:Pi[Nat,lambda v:Eq[listed(v,revalidated_objects(records)),h.held(v)]],
        same_roots:Pi[Nat,lambda v:Eq[d.rooted(v),is_root(root_roster,root_flags,v)]],
        edge_map:Pi[Nat,lambda s:Pi[Nat,lambda v:Fn[Member[Ref(s,v),snapshot_edges(callback_deal(d,records,whole,reads))],Member[Ref(s,v),h.edges]]]],
        base_tags:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[v,fresh_job(d,reads).bases(u)],Eq[deferred_kind(d.j.kind(v)),True]]]] ,
        initial:Memory,flags:Fn[Nat,Flags],own:Fn[Nat,Flags],roots:Roots,left:Fn[Nat,Int],every:List[Nat],
        snapshot:RecheckInput[callback_deal(d,records,whole,reads),initial,flags,own,roots,left,every],
        early_records:RecordsWords[early_job(callback_deal(d,records,whole,reads),initial),0,records],
        desk_bound:Eq[d.j.desk<initial.next,True],
        node_bound:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],Eq[d.j.s.k.node(v)<initial.next,True]]],
        object_bound:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[v<initial.next,True]]],
        object_not_node:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[d.j.s.k.is_node(v),False]]],
        early_counts:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[initial.heap(v)(0),Count(nonneg(d.counts(v)))]]],
        early:Memory,
        actual_end:Eq[collect_rearm(fuel_of(callback_deal(d,records,whole,reads)),d.j.s.w,
            source_recheck(callback_deal(d,records,whole,reads),initial,flags,own,roots,left,every,snapshot).after,
            nonneg(length(revalidated_objects(records))),At(d.j.desk,d.j.start)),Done(early,Tt())],
        rows:list[Nat],hit:Fn[Nat,Bool],weak:WeakCells[d.j.s.k,rows],aux:Fn[Memory,Out[Unit]],
        auxiliary_ends:Eq[aux(late_scan(early,rows,hit)),Done(d.j.s.base,Tt())],
        auxiliary_frame:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[d.j.s.k.is_node(b),True],
            Eq[d.j.s.base.heap(b)(o),late_scan(early,rows,hit).heap(b)(o)]]]])->Retired[
        callback_deal(d,records,whole,reads).j,d.g,revalidated_objects(records),after(callback_deal(d,records,whole,reads)),
        bind(actual_recheck(callback_deal(d,records,whole,reads),fuel_of(callback_deal(d,records,whole,reads)),initial),lambda m:lambda _:bind(
            rearm_then_late(callback_deal(d,records,whole,reads),m,lambda next:late_program(next,rows,hit,aux)),
            lambda next:lambda _:subsequent(callback_deal(d,records,whole,reads),next)))]:
    f=callback_deal(d,records,whole,reads)
    items=revalidated_objects(records)
    one=transferred_once(records,original,items,captured,Refl(),unique)
    dead:Fn[Nat,Bool]=lambda v:unmarked(d.g(v))
    slots=selected_address_freshness(d.j.s.w,dead,items,roster,selected_footprints,one,
        d.j.s.thing,raw_owner,footprints)
    good=observed_roots_snapshot(start,h,f,history,starting,
        lambda v:lambda here:roster_live(h,root_roster,root_flags,pins,stack,frames,waiting,handles,v,trans(sym(same_roots(v)),here)),
        same_counts,same_lives,same_incoming,same_holds,edge_map)
    prepared=prepare_with_sound(d,records,whole,reads,apart,states,counted,words,
        no_tag_slot,subset,actual_rows,original,unique,captured,coverage,covered_member,
        roles,slots,clear_spot,clear_end,targets,desk_node,bag_node,desk_thing,bag_thing,
        desk_spot,bag_spot,two,room,space,good,base_tags)
    early_ready=recheck_ready(f,initial,flags,own,roots,left,every,snapshot,records,early_records,Refl(),
        desk_bound,node_bound,object_bound,object_not_node,early_counts)
    return observed_rearm_retire(f,initial,flags,own,roots,left,every,snapshot,prepared.left,
        early_ready.left,early_ready.right,early,actual_end,rows,hit,weak,aux,auxiliary_ends,auxiliary_frame)
