"""Quiet actual retirement consumes its fresh census verdict and physical selection.

The same source marker and the observed selector output determine the
candidate identities, source mark verdict and exact membership. The
prior physically observed post-hold frame, root protection, and
allocation-layout contracts remain actual witnesses.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Int,nonneg,suc
from pcc.proof.prelude import Eq,Refl,List,Maybe,subst,trans,sym,cong
from pcc.proof.memory import At,Count,State,Link,Flags,Memory,Ptr,Out,Done,Cell
from pcc.proof.collection import Edge,Ref,Member
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.collector_refinement import Reads,covered,Indexed,no_flags
from pcc.proof.collector_ground import Ground,Parted
from pcc.proof.collector_disposal_kind import deferred_kind
from pcc.proof.collector_select import Row,Picked,unmarked,picked
from pcc.proof.collector_settle import Once
from pcc.proof.collector_batch import length,Whole,turned
from pcc.proof.collector_dispose import Deal,Retired,after,before,run_of,nothing
from pcc.proof.collector_free import Room
from pcc.proof.collector_progress import seen
from pcc.proof.collector_safety import Marked
from pcc.proof.collector_hold import raised,Answered,armed,held,over,asked
from pcc.proof.collector_verdict import listed,graph
from pcc.proof.collection import into
from pcc.proof.materialized_census import as_batch,View
from pcc.proof.gc_deal_observed_owners import snapshot_edges
from pcc.proof.gc_snapshot_owner_agreement import run_agreement_sound
from pcc.proof.gc_disposal_fresh_prepared import fresh_job,fresh_deal,fresh_prepared
from pcc.proof.gc_disposal_clear_inventory import FreshRows
from pcc.proof.gc_disposal_physical_slot_freshness import AddressesOnce,present,finish_words
from pcc.proof.gc_disposal_global_slot_freshness import addresses_for,fresh_rows_from_global_addresses
from pcc.proof.gc_disposal_closing_from_reads import PhysicalRoles,closing_from_reads
from pcc.proof.gc_disposal_quiet_hold_exact import quiet_from_actual_raised_counts

from pcc.proof.gc_selected_footprints import Selection,selected_address_freshness
from pcc.proof.gc_single_backing_global_freshness import Footprint,Footprints
from pcc.proof.gc_source_mutator_history import SourceHistory,source_sound
from pcc.proof.gc_snapshot_root_refresh import observed_roots_snapshot
from pcc.proof.gc_actual_root_roster_live import roster_live
from pcc.proof.gc_root_owner_witnesses import RootSlots,RootGroups,RootFrames,protected_slots,protected_groups,protected_frames
from pcc.proof.collector_runtime import Roots,is_root



from pcc.proof.collector_recheck import Judged,finalizer_ran
from pcc.proof.collector_source import recompute_reachability
from pcc.proof.collector_selection_hold import flag_hold_source
from pcc.proof.gc_quiet_hold_observed_bridge import from_hold_result
from pcc.proof.gc_quiet_history_roster import quiet_from_history_and_roster


from pcc.proof.collector_disposal_source import collect_select_loop2
from pcc.proof.collector_whole_hold import row_ground
from pcc.proof.collector_quiet_disposal import quiet_items
from pcc.proof.gc_quiet_hold_as_batch import actual_as_batch_hold
from pcc.proof.gc_quiet_actual_mark_hold import quiet_from_actual_mark_and_hold


from pcc.proof.collector_selection import tests
from pcc.proof.gc_census_disposal_verdict import census_graph
from pcc.proof.gc_fresh_exact_disposal import ExactCensus
from pcc.proof.gc_exact_observed_disposal_verdict import actual_observed_verdict
from pcc.proof.gc_quiet_actual_selection_hold import quiet_from_actual_selection_and_hold
from pcc.proof.gc_ordinary_physical_history import Observation,PhysicalHistory,observed_history
from pcc.proof.gc_snapshot_physical_agreement import physical_counts,graph_incoming,graph_membership

def membership_motive(roster:Fn[Nat,Bool],v:Nat)->Fn[Fn[Nat,Bool],Bool]:
    return lambda mark:roster(v) and not mark(v)


def quiet_from_exact_census(d:Deal,census:View,external:List[Edge],old_counts:Fn[Nat,Nat],
        marker_initial:Memory,marker_fuel:Nat,
        exact:ExactCensus[d.j.s.k,marker_initial,census,d.refs,external,old_counts,d.rooted,
            recompute_reachability(marker_fuel,d.j.s.w,marker_initial)],us:List[Nat],
        reads:Pi[Nat,lambda u:Reads[d.j.s.k,d.j.s.base,d.j.s.w.slots_of(At(u,0)),d.refs(u)]],
        apart:Parted[d.j.s],
        states:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],Eq[d.j.s.base.heap(d.j.s.k.node(v))(16),State(d.g(v))]]],
        counted:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[d.j.s.base.heap(v)(0),Count(nonneg(d.counts(v)))]]],
        words:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[d.j.s.base.heap(v)(8),Count(d.j.kind(v))]]],
        no_tag_slot:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[d.j.s.spot(v)(8),False]]],
        subset:Eq[d.j.s.base.globals(0),State(d.active)],
        row:Row[d.j.s.k,d.j.s.base,d.j.desk,d.j.start,0,us],
        known:Pi[Nat,lambda v:Fn[Eq[listed(v,as_batch(us)),True],Eq[d.j.s.k.tracked(v),True]]],
        owners:Pi[Nat,lambda v:Fn[Eq[listed(v,as_batch(us)),True],Eq[d.j.s.base.heap(d.j.s.k.node(v))(0),Link(At(v,0))]]],
        coverage:Pi[Nat,lambda v:Fn[Eq[listed(v,as_batch(us)),True],Eq[covered(d.j.s.k,d.active,d.g,v),True]]],
        roles:Pi[Nat,lambda v:Fn[Eq[listed(v,as_batch(us)),True],Eq[fresh_job(d,reads).freed(v),True],
            PhysicalRoles[fresh_job(d,reads),v,d.j.s.w.slots_of(At(v,0))]]],
        roster:List[Footprint],raw_owner:Fn[Nat,Maybe[Nat]],
        selected_footprints:Selection[d.j.s.w,lambda v:unmarked(d.g(v)),as_batch(us),roster],
        footprints:Footprints[d.j.s.thing,raw_owner,roster],
        clear_spot:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[
            Eq[present(b,o,addresses_for(d.j.s.w,lambda v:unmarked(d.g(v)),as_batch(us))),True],Eq[d.j.s.spot(b)(o),True]]]],
        clear_end:Eq[finish_words(lambda b:lambda o:nothing(b,o),addresses_for(d.j.s.w,lambda v:unmarked(d.g(v)),as_batch(us))),d.j.cleared],
        targets:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[v,d.refs(u)],Eq[d.j.s.thing(v),True]]]],
        tracked_roster:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],Eq[listed(v,as_batch(census.items)),True]]],
        desk_node:Eq[d.j.s.k.is_node(d.j.desk),False],bag_node:Eq[d.j.s.k.is_node(d.j.bag),False],
        desk_thing:Eq[d.j.s.thing(d.j.desk),False],bag_thing:Eq[d.j.s.thing(d.j.bag),False],
        desk_spot:Pi[Nat,lambda o:Eq[d.j.s.spot(d.j.desk)(o),False]],
        bag_spot:Pi[Nat,lambda o:Eq[d.j.s.spot(d.j.bag)(o),False]],
        two:Eq[d.j.desk==d.j.bag,False],
        room:Room(d.j.desk,d.j.start,length(as_batch(us)),d.j.s.base),
        space:Room(d.j.bag,0,length(as_batch(us)),d.j.s.base),
        start:Heap,h:Heap,initial_memory:Memory,initial_edges:List[Edge],
        initial_observation:Observation[start,initial_memory,initial_edges],
        physical_history:PhysicalHistory[start,initial_memory,initial_edges,h,d.j.s.base,
            snapshot_edges(fresh_deal(d,us,census_graph(census,d.refs,external),reads))],
        root_roster:Roots,root_flags:Fn[Nat,Flags],
        pins:RootSlots[h,root_roster.pins],stack:RootFrames[h,root_roster.stack],
        frames:RootGroups[h,root_roster.frames],waiting:RootGroups[h,root_roster.waiting],
        handles:RootSlots[h,root_roster.handles],
        same_lives:Pi[Nat,lambda v:Eq[d.live(v),h.live(v)]],
        thing_live:Pi[Nat,lambda v:Eq[d.j.s.thing(v),d.live(v)]],
        same_holds:Pi[Nat,lambda v:Eq[listed(v,as_batch(us)),h.held(v)]],
        same_roots:Pi[Nat,lambda v:Eq[d.rooted(v),is_root(root_roster,root_flags,v)]],
        base_tags:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[v,fresh_job(d,reads).bases(u)],Eq[deferred_kind(d.j.kind(v)),True]]]],
        same_marks:Eq[lambda v:seen(exact.original.g(v)),lambda v:seen(d.g(v))],
        selection_head:Ptr,selection_fuel:Nat,
        chosen:Picked[d.j.s.k,exact.original.after,d.j.desk,d.j.start,0,us,
            collect_select_loop2(selection_fuel,d.j.s.w,exact.original.after,At(d.j.desk,d.j.start),nonneg(0),selection_head)],
        actual:Picked[d.j.s.k,exact.original.after,d.j.desk,d.j.start,0,picked(tests(Whole()),exact.original.g,old_counts,as_batch(census.items)),
            collect_select_loop2(selection_fuel,d.j.s.w,exact.original.after,At(d.j.desk,d.j.start),nonneg(0),selection_head)],
        index:Indexed[d.j.s.w,d.j.s.k],
        census_known:Pi[Nat,lambda q:Fn[Eq[listed(q,as_batch(census.items)),True],Eq[d.j.s.k.tracked(q),True]]],
        hold_spare:Nat,
        hold_apart:Parted[row_ground(d.j.s.w,d.j.s.k,d.j.s.thing,chosen.after)],
        hold_states:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],Eq[chosen.after.heap(d.j.s.k.node(v))(16),State(exact.original.g(v))]]],
        hold_counts:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[chosen.after.heap(v)(0),Count(nonneg(old_counts(v)))]]],
        hold_known:Pi[Nat,lambda v:Fn[Member[v,us],Eq[d.j.s.k.tracked(v),True]]],
        hold_owners:Pi[Nat,lambda v:Fn[Member[v,us],Eq[chosen.after.heap(d.j.s.k.node(v))(0),Link(At(v,0))]]],
        quiet_asked:Eq[asked(d.j.s.w,nonneg(0),quiet_items(us)),nonneg(0)],
        post_hold:Memory,
        actual_hold_end:Eq[flag_hold_source(row_ground(d.j.s.w,d.j.s.k,d.j.s.thing,chosen.after),chosen.after,
            d.j.desk,d.j.start,length(as_batch(us)),hold_spare+suc(length(as_batch(us)))),Done(post_hold,nonneg(0))],
        physical_count_frame:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[d.j.s.base.heap(v)(0),post_hold.heap(v)(0)]]],
        absent_old:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),False],Eq[old_counts(v),0]]],
        absent_new:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),False],Eq[d.counts(v),0]]],
        absent_batch:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),False],Eq[listed(v,as_batch(us)),False]]])->Retired[
            fresh_job(d,reads),d.g,as_batch(us),after(fresh_deal(d,us,census_graph(census,d.refs,external),reads)),run_of(fresh_deal(d,us,census_graph(census,d.refs,external),reads))]:
    whole=census_graph(census,d.refs,external)
    physical=fresh_deal(d,us,whole,reads)
    observations=observed_history(start,initial_memory,initial_edges,h,d.j.s.base,snapshot_edges(physical),initial_observation,physical_history)
    same_counts:Pi[Nat,lambda v:Eq[d.counts(v),h.counts(v)]]=lambda v:physical_counts(
        d,h,observations.left.good,observations.left.words,same_lives,
        lambda q:lambda live:counted(q)(trans(thing_live(q),live)),
        lambda q:lambda dead:absent_new(q)(trans(thing_live(q),dead)),v)
    same_incoming:Pi[Nat,lambda v:Eq[into(snapshot_edges(physical),v),into(h.edges,v)]]=lambda v:graph_incoming(physical,h,observations.left.graph,v)
    edge_map:Pi[Nat,lambda a:Pi[Nat,lambda b:Fn[Member[Ref(a,b),snapshot_edges(physical)],Member[Ref(a,b),h.edges]]]]=lambda a:lambda b:lambda here:graph_membership(physical,h,observations.left.graph,a,b,here)
    whole_roster:Fn[Nat,Bool]=lambda v:listed(v,as_batch(census.items))
    observed=actual_observed_verdict(d.j.s.w,d.j.s.k,marker_initial,census,d.refs,external,old_counts,d.rooted,
        recompute_reachability(marker_fuel,d.j.s.w,marker_initial),exact,d.j.desk,d.j.start,0,us,
        collect_select_loop2(selection_fuel,d.j.s.w,exact.original.after,At(d.j.desk,d.j.start),nonneg(0),selection_head),
        chosen,actual,index,hold_known,census_known)
    selected_exact:Pi[Nat,lambda v:Eq[listed(v,as_batch(us)),whole_roster(v) and not seen(d.g(v))]]=lambda v:trans(
        observed.right.right(v),cong(membership_motive(whole_roster,v),same_marks))
    return quiet_from_actual_selection_and_hold(d,us,whole,reads,apart,states,counted,words,no_tag_slot,subset,row,
        observed.right.left,known,owners,coverage,roles,roster,raw_owner,selected_footprints,footprints,clear_spot,clear_end,
        targets,whole_roster,tracked_roster,selected_exact,desk_node,bag_node,desk_thing,bag_thing,desk_spot,bag_spot,two,
        room,space,start,h,observations.right,initial_observation.good,root_roster,root_flags,pins,stack,frames,waiting,handles,same_counts,same_lives,
        same_incoming,same_holds,same_roots,edge_map,base_tags,old_counts,lambda q:finalizer_ran(no_flags()),marker_initial,
        marker_fuel,lambda q:turned(Whole(),no_flags()),observed.left,same_marks,selection_head,selection_fuel,chosen,hold_spare,
        hold_apart,hold_states,hold_counts,hold_known,hold_owners,quiet_asked,post_hold,actual_hold_end,physical_count_frame,
        absent_old,absent_new,absent_batch)
