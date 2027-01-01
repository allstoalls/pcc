"""Quiet disposal derives the global slot set and heap soundness.

The actual stopped candidate roster, allocation witnesses, ordinary
source history and current physical root roster are inputs. Neither
global address uniqueness nor a free-standing abstract Run is assumed.
The marked verdict and actual physical snapshot still require their
source witnesses; this is a composition of those already checked cuts.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg
from pcc.proof.prelude import Eq,Refl,List,Maybe,subst,trans,sym
from pcc.proof.memory import At,Count,State,Link,Flags
from pcc.proof.collection import Edge,Ref,Member
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.collector_refinement import Reads,covered
from pcc.proof.collector_ground import Parted
from pcc.proof.collector_disposal_kind import deferred_kind
from pcc.proof.collector_select import Row,unmarked
from pcc.proof.collector_settle import Once
from pcc.proof.collector_batch import length
from pcc.proof.collector_dispose import Deal,Retired,after,before,run_of,nothing
from pcc.proof.collector_free import Room
from pcc.proof.collector_progress import seen
from pcc.proof.collector_safety import Marked
from pcc.proof.collector_hold import raised
from pcc.proof.collector_verdict import listed,graph
from pcc.proof.collection import into
from pcc.proof.materialized_census import as_batch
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
from pcc.proof.gc_source_mutator_history import SourceHistory
from pcc.proof.gc_snapshot_root_refresh import observed_roots_snapshot
from pcc.proof.gc_actual_root_roster_live import SlotsLive,GroupsLive,FramesLive,roster_live
from pcc.proof.collector_runtime import Roots,is_root


def quiet_from_history_and_roster(d:Deal,us:List[Nat],whole:List[Edge],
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
        roles:Pi[Nat,lambda v:Fn[Eq[listed(v,as_batch(us)),True],Eq[fresh_job(d,reads).freed(v),True],
            PhysicalRoles[fresh_job(d,reads),v,d.j.s.w.slots_of(At(v,0))]]],
        roster:List[Footprint],raw_owner:Fn[Nat,Maybe[Nat]],
        selected_footprints:Selection[d.j.s.w,lambda v:unmarked(d.g(v)),as_batch(us),roster],
        footprints:Footprints[d.j.s.thing,raw_owner,roster],
        clear_spot:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[
            Eq[present(b,o,addresses_for(d.j.s.w,lambda v:unmarked(d.g(v)),as_batch(us))),True],Eq[d.j.s.spot(b)(o),True]]]],
        clear_end:Eq[finish_words(lambda b:lambda o:nothing(b,o),addresses_for(d.j.s.w,lambda v:unmarked(d.g(v)),as_batch(us))),d.j.cleared],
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
        start:Heap,h:Heap,history:SourceHistory[start,h],starting:Sound[start],
        root_roster:Roots,root_flags:Fn[Nat,Flags],
        pins:SlotsLive(h.live,root_roster.pins),stack:FramesLive(h.live,root_roster.stack),
        frames:GroupsLive(h.live,root_roster.frames),waiting:GroupsLive(h.live,root_roster.waiting),
        handles:SlotsLive(h.live,root_roster.handles),
        same_counts:Pi[Nat,lambda v:Eq[d.counts(v),h.counts(v)]],
        same_lives:Pi[Nat,lambda v:Eq[d.live(v),h.live(v)]],
        same_incoming:Pi[Nat,lambda v:Eq[into(snapshot_edges(fresh_deal(d,us,whole,reads)),v),into(h.edges,v)]],
        same_holds:Pi[Nat,lambda v:Eq[listed(v,as_batch(us)),h.held(v)]],
        same_roots:Pi[Nat,lambda v:Eq[d.rooted(v),is_root(root_roster,root_flags,v)]],
        edge_map:Pi[Nat,lambda s:Pi[Nat,lambda v:Fn[Member[Ref(s,v),snapshot_edges(fresh_deal(d,us,whole,reads))],Member[Ref(s,v),h.edges]]]],
        base_tags:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[v,fresh_job(d,reads).bases(u)],Eq[deferred_kind(d.j.kind(v)),True]]]],
        old_counts:Fn[Nat,Nat],old_final:Fn[Nat,Bool],
        verdict:Marked[whole_roster,snapshot_edges(fresh_deal(d,us,whole,reads)),old_counts,lambda _:False,d.rooted,old_final,lambda v:seen(d.g(v))],
        observed_hold:Pi[Nat,lambda v:Eq[d.counts(v),raised(old_counts,as_batch(us))(v)]])->Retired[
            fresh_job(d,reads),d.g,as_batch(us),after(fresh_deal(d,us,whole,reads)),run_of(fresh_deal(d,us,whole,reads))]:
    f=fresh_deal(d,us,whole,reads)
    dead:Fn[Nat,Bool]=lambda v:unmarked(d.g(v))
    done:Fn[Nat,Nat,Bool]=lambda b:lambda o:nothing(b,o)
    slot_unique=selected_address_freshness(d.j.s.w,dead,as_batch(us),roster,selected_footprints,unique,
        d.j.s.thing,raw_owner,footprints)
    rows=subst(lambda end:FreshRows[d.j.s,dead,done,as_batch(us),end],clear_end,
        fresh_rows_from_global_addresses(d.j.s,dead,done,as_batch(us),d.refs,reads,slot_unique,lambda b:lambda o:lambda _:Refl(),clear_spot))
    good=observed_roots_snapshot(start,h,f,history,starting,
        lambda v:lambda here:roster_live(h,root_roster,root_flags,pins,stack,frames,waiting,handles,v,trans(sym(same_roots(v)),here)),
        same_counts,same_lives,same_incoming,same_holds,edge_map)
    prepared=fresh_prepared(d,us,whole,reads,apart,states,counted,words,no_tag_slot,subset,row,unique,known,owners,coverage,
        lambda v:lambda here:lambda freed:closing_from_reads(fresh_job(d,reads),v,d.j.s.w.slots_of(At(v,0)),d.refs(v),reads(v),roles(v)(here)(freed)),
        rows,targets,whole_roster,tracked_roster,selected_exact,desk_node,bag_node,desk_thing,bag_thing,desk_spot,bag_spot,two,room,space,good,base_tags)
    return quiet_from_actual_raised_counts(f,whole_roster,old_counts,lambda v:seen(d.g(v)),old_final,
        verdict,selected_exact,lambda v:lambda _:Refl(),observed_hold,prepared)
