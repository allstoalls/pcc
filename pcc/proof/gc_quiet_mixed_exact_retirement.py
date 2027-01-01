"""Quiet retirement from the exact census and maintained mixed heap.

The source selected array and its actual hold result are connected to
the maintained raw/cell/ordinary history, exact object identities and
counted root inventory. The final heap Sound certificate used by physical
retirement is derived by observed_input, not an independent precondition.
Actual roster and geometry/phase witnesses remain explicit.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg
from pcc.proof.prelude import Eq,Refl,List,Maybe,subst,trans,sym,cong
from pcc.proof.memory import At,Count,State,Link,Memory,Ptr,Cell
from pcc.proof.collection import Edge,Member
from pcc.proof.heap_safety import Sound
from pcc.proof.collector_refinement import Reads,covered,Indexed,no_flags
from pcc.proof.collector_ground import Parted
from pcc.proof.collector_disposal_kind import deferred_kind
from pcc.proof.collector_select import Row,Picked,unmarked,picked

from pcc.proof.collector_batch import length,Whole
from pcc.proof.collector_dispose import Deal,Retired,after,before,run_of,nothing
from pcc.proof.collector_free import Room
from pcc.proof.collector_progress import seen
from pcc.proof.collector_safety import Marked
from pcc.proof.collector_hold import raised,armed,held,over
from pcc.proof.collector_verdict import listed

from pcc.proof.materialized_census import as_batch,View
from pcc.proof.gc_deal_observed_owners import snapshot_edges

from pcc.proof.gc_disposal_fresh_prepared import fresh_job,fresh_deal,fresh_prepared
from pcc.proof.gc_disposal_clear_inventory import FreshRows
from pcc.proof.gc_disposal_physical_slot_freshness import present,finish_words
from pcc.proof.gc_disposal_global_slot_freshness import addresses_for,fresh_rows_from_global_addresses
from pcc.proof.gc_disposal_closing_from_reads import PhysicalRoles,closing_from_reads
from pcc.proof.gc_disposal_quiet_hold_exact import quiet_from_actual_raised_counts

from pcc.proof.gc_selected_footprints import Selection,selected_address_freshness
from pcc.proof.gc_single_backing_global_freshness import Footprint,Footprints


from pcc.proof.collector_recheck import finalizer_ran
from pcc.proof.collector_source import recompute_reachability
from pcc.proof.collector_selection_hold import flag_hold_source
from pcc.proof.gc_quiet_hold_observed_bridge import from_hold_result


from pcc.proof.collector_disposal_source import collect_select_loop2
from pcc.proof.collector_whole_hold import row_ground


from pcc.proof.collector_selection import tests
from pcc.proof.gc_census_disposal_verdict import census_graph
from pcc.proof.gc_fresh_exact_disposal import ExactCensus
from pcc.proof.gc_exact_observed_disposal_verdict import actual_observed_verdict


from pcc.proof.gc_mixed_hold_input import MixedHoldInput,observed_input


def header_motive(q:Nat)->Fn[Memory,Cell]:
    return lambda m:m.heap(q)(0)


def membership_motive(roster:Fn[Nat,Bool],v:Nat)->Fn[Fn[Nat,Bool],Bool]:
    return lambda mark:roster(v) and not mark(v)


def quiet_mixed_retired(d:Deal,census:View,external:List[Edge],us:List[Nat],
        reads:Pi[Nat,lambda u:Reads[d.j.s.k,d.j.s.base,d.j.s.w.slots_of(At(u,0)),d.refs(u)]],
        data:MixedHoldInput[fresh_deal(d,us,census_graph(census,d.refs,external),reads)],
        marker_initial:Memory,marker_fuel:Nat,
        exact:ExactCensus[d.j.s.k,marker_initial,census,d.refs,external,data.h.counts,d.rooted,
            recompute_reachability(marker_fuel,d.j.s.w,marker_initial)],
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
        thing_same:Pi[Nat,lambda v:Eq[d.j.s.thing(v),data.h.live(v)]],
        base_tags:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[v,fresh_job(d,reads).bases(u)],Eq[deferred_kind(d.j.kind(v)),True]]]],
        same_marks:Eq[lambda v:seen(exact.original.g(v)),lambda v:seen(d.g(v))],
        selection_head:Ptr,selection_fuel:Nat,
        chosen:Picked[d.j.s.k,exact.original.after,d.j.desk,d.j.start,0,us,
            collect_select_loop2(selection_fuel,d.j.s.w,exact.original.after,At(d.j.desk,d.j.start),nonneg(0),selection_head)],
        actual:Picked[d.j.s.k,exact.original.after,d.j.desk,d.j.start,0,picked(tests(Whole()),exact.original.g,data.h.counts,as_batch(census.items)),
            collect_select_loop2(selection_fuel,d.j.s.w,exact.original.after,At(d.j.desk,d.j.start),nonneg(0),selection_head)],
        index:Indexed[d.j.s.w,d.j.s.k],
        census_known:Pi[Nat,lambda q:Fn[Eq[listed(q,as_batch(census.items)),True],Eq[d.j.s.k.tracked(q),True]]],
        hold_known:Pi[Nat,lambda v:Fn[Member[v,us],Eq[d.j.s.k.tracked(v),True]]],
        selected_memory:Eq[data.r.memory,chosen.after],
        held_flags:Eq[data.flags,over(lambda f:held(f),over(lambda f:armed(f),exact.original.g,as_batch(us)),as_batch(us))],
        absent_old:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),False],Eq[data.h.counts(v),0]]],
        absent_new:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),False],Eq[d.counts(v),0]]],
        absent_batch:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),False],Eq[listed(v,as_batch(us)),False]]])->Retired[
            fresh_job(d,reads),d.g,as_batch(us),after(fresh_deal(d,us,census_graph(census,d.refs,external),reads)),run_of(fresh_deal(d,us,census_graph(census,d.refs,external),reads))]:
    whole=census_graph(census,d.refs,external)
    f=fresh_deal(d,us,whole,reads)
    observed=actual_observed_verdict(d.j.s.w,d.j.s.k,marker_initial,census,d.refs,external,data.h.counts,d.rooted,
        recompute_reachability(marker_fuel,d.j.s.w,marker_initial),exact,d.j.desk,d.j.start,0,us,
        collect_select_loop2(selection_fuel,d.j.s.w,exact.original.after,At(d.j.desk,d.j.start),nonneg(0),selection_head),
        chosen,actual,index,hold_known,census_known)
    whole_roster:Fn[Nat,Bool]=lambda v:listed(v,as_batch(census.items))
    selected_exact:Pi[Nat,lambda v:Eq[listed(v,as_batch(us)),whole_roster(v) and not seen(d.g(v))]]=lambda v:trans(
        observed.right.right(v),cong(membership_motive(whole_roster,v),same_marks))
    unique=observed.right.left
    dead:Fn[Nat,Bool]=lambda v:unmarked(d.g(v))
    done:Fn[Nat,Nat,Bool]=lambda b:lambda o:nothing(b,o)
    slots=selected_address_freshness(d.j.s.w,dead,as_batch(us),roster,selected_footprints,unique,
        d.j.s.thing,raw_owner,footprints)
    rows=subst(lambda end:FreshRows[d.j.s,dead,done,as_batch(us),end],clear_end,
        fresh_rows_from_global_addresses(d.j.s,dead,done,as_batch(us),d.refs,reads,slots,lambda b:lambda o:lambda _:Refl(),clear_spot))
    good:Sound[before(f)]=observed_input(f,data).right.right.right
    prepared=fresh_prepared(d,us,whole,reads,apart,states,counted,words,no_tag_slot,subset,row,unique,known,owners,coverage,
        lambda v:lambda here:lambda freed:closing_from_reads(fresh_job(d,reads),v,d.j.s.w.slots_of(At(v,0)),d.refs(v),reads(v),roles(v)(here)(freed)),
        rows,targets,whole_roster,tracked_roster,selected_exact,desk_node,bag_node,desk_thing,bag_thing,desk_spot,bag_spot,two,room,space,good,base_tags)
    marked=subst(lambda g:Marked[whole_roster,snapshot_edges(f),data.h.counts,lambda _:False,d.rooted,lambda q:finalizer_ran(no_flags()),g],
        same_marks,observed.left.done)
    site=row_ground(d.j.s.w,d.j.s.k,data.h.live,data.r.memory)
    actual_counts:Pi[Nat,lambda v:Eq[d.counts(v),raised(data.h.counts,as_batch(us))(v)]]=(lambda v:
        from_hold_result(f,site,data.flags,data.h.counts,nonneg(0),
            flag_hold_source(site,data.r.memory,d.j.desk,d.j.start,length(as_batch(us)),data.fuel),data.answer,unique,
            thing_same,counted,lambda q:lambda alive:cong(header_motive(q),sym(data.same_memory)),
            absent_old,absent_new,absent_batch,v))
    return quiet_from_actual_raised_counts(f,whole_roster,data.h.counts,lambda v:seen(d.g(v)),lambda q:finalizer_ran(no_flags()),
        marked,selected_exact,lambda v:lambda _:Refl(),actual_counts,prepared)
