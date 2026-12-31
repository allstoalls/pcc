"""Compose scan admission routes and the existing stopped-resume theorem."""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat, rewrite
from pcc.proof.prelude import Eq, Refl, And, Both, Cons, Nil, List
from pcc.proof.gc_scan_boundary_source import route, visits, takes_stripe, releases, opaque_fallback, routes
from pcc.proof.gc_private_scan_source import requires_stop, request_projection
from pcc.proof.gc_cext_stop_resume_source import next_index, next_ordinal, gray_after
from pcc.proof.gc_cext_stop_resume import same_cursor_on_request
from pcc.proof.gc_worker_admission import barred_after_inflight

def no_object(tag:Nat,frame:Bool,cext:Bool,concurrent:Bool,held:Nat)->Eq[
        route(tag,frame,cext,concurrent,False,held),0]:
    return Refl()

def no_hold(tag:Nat,frame:Bool,cext:Bool)->Eq[route(tag,frame,cext,True,True,0),0]:
    return Refl()

def stopped(tag:Nat,frame:Bool,cext:Bool,held:Nat)->And[
        Eq[route(tag,frame,cext,False,True,held),4],
        Eq[releases(route(tag,frame,cext,False,True,held),held),0]]:
    return Both(Refl(),Refl())

def stop_request(tag:Nat,frame:Bool,cext:Bool,
        needs:Eq[requires_stop(tag,frame,cext),True])->And[
        Eq[route(tag,frame,cext,True,True,1),1],
        And[Eq[visits(route(tag,frame,cext,True,True,1)),False],
            Eq[releases(route(tag,frame,cext,True,True,1),1),1]]]:
    return rewrite(needs,Both(Refl(),Both(Refl(),Refl())))

def immortal_stop_request(tag:Nat,frame:Bool,cext:Bool,
        needs:Eq[requires_stop(tag,frame,cext),True])->And[
        Eq[route(tag,frame,cext,True,True,2),1],
        Eq[releases(route(tag,frame,cext,True,True,2),2),0]]:
    return rewrite(needs,Both(Refl(),Refl()))

def stopped_families()->Eq[routes(
        Cons(7,Cons(9,Cons(10,Cons(12,Cons(13,Cons(14,Cons(15,Cons(20,
        Cons(27,Cons(28,Cons(29,Cons(30,Cons(31,Nil[Nat]()))))))))))))),
        False,False,1),True]:
    return Refl()

def stripe_families()->Eq[routes(
        Cons(5,Cons(6,Cons(8,Cons(11,Cons(19,Cons(101,Cons(102,Cons(103,
        Cons(104,Cons(200,Cons(35,Nil[Nat]()))))))))))),
        False,False,3),True]:
    return Refl()

def graph_only_families()->Eq[routes(
        Cons(0,Cons(1,Cons(2,Cons(3,Cons(4,Cons(16,Cons(17,Cons(18,
        Cons(21,Cons(22,Cons(23,Cons(24,Cons(25,Cons(26,Cons(32,Cons(33,
        Cons(34,Cons(36,Cons(100,Nil[Nat]()))))))))))))))))))),
        False,False,2),True]:
    return Refl()

def flagged_list()->Eq[route(5,True,False,True,True,1),1]:
    return Refl()

def registered_extension(tag:Nat)->Eq[route(tag,False,True,True,True,1),1]:
    return Refl()

def opaque_only_under_stop()->And[
        Eq[opaque_fallback(2,False),False],
        And[Eq[opaque_fallback(3,False),False],Eq[opaque_fallback(4,False),True]]]:
    return Both(Refl(),Both(Refl(),Refl()))

def counted_hold_released_on_both_visits()->And[
        Eq[releases(2,1),1],Eq[releases(3,1),1]]:
    return Both(Refl(),Refl())

def immortal_hold_never_released()->And[
        Eq[releases(2,2),0],Eq[releases(3,2),0]]:
    return Both(Refl(),Refl())

def request_retains_cursor(tag:Nat,frame:Bool,cext:Bool,index:Nat,ordinal:Nat,gray:Nat,
        needs:Eq[requires_stop(tag,frame,cext),True])->And[
        Eq[next_index(index,request_projection(tag,frame,cext,True,True)),index],
        And[Eq[next_ordinal(ordinal,request_projection(tag,frame,cext,True,True)),ordinal],
            Eq[gray_after(gray,request_projection(tag,frame,cext,True,True)),gray]]]:
    return rewrite(needs,same_cursor_on_request(index,ordinal,gray))

# Version 2 described objects publish ready only after the permanent worker
# barrier and the lifecycle-owned join. The existing worker proof rules out
# reopening after arbitrary subsequent start attempts. This is distinct from
# version 1: published mutable fields use the field transaction and stripe.
from pcc.proof.gc_worker_admission_source import after_join, start_handles, later_starts

def counted_described_worker_bar(old:Nat,pending:Bool,success:Bool,attempts:List[Bool])->Eq[
        later_starts(after_join(start_handles(old,pending,success)),attempts),0]:
    return barred_after_inflight(old,pending,success,attempts)

from pcc.proof.gc_scan_boundary_source import stripe
from pcc.proof.loops import known
from pcc.proof.prelude import Inl, Inr
from pcc.proof.runtime import linear

def successful_concurrent_visit(tag:Nat,frame:Bool,cext:Bool,
        admissible:Eq[requires_stop(tag,frame,cext),False])->And[
        Eq[visits(route(tag,frame,cext,True,True,1)),True],
        And[Eq[takes_stripe(route(tag,frame,cext,True,True,1)),stripe(tag)],
            Eq[releases(route(tag,frame,cext,True,True,1),1),1]]]:
    match known(stripe(tag)):
        case Inl(locked):
            return rewrite(admissible,rewrite(locked,Both(Refl(),Both(Refl(),Refl()))))
        case Inr(unlocked):
            return rewrite(admissible,rewrite(unlocked,Both(Refl(),Both(Refl(),Refl()))))

def concurrent_never_opaque(tag:Nat,frame:Bool,cext:Bool,handled:Bool)->Eq[
        opaque_fallback(route(tag,frame,cext,True,True,1),handled),False]:
    match known(requires_stop(tag,frame,cext)):
        case Inl(needs):
            return rewrite(needs,Refl())
        case Inr(admissible):
            match known(stripe(tag)):
                case Inl(locked):
                    return rewrite(admissible,rewrite(locked,Refl()))
                case Inr(unlocked):
                    return rewrite(admissible,rewrite(unlocked,Refl()))

def user_class_stripe(tag:Nat,within:Eq[104<=tag,True])->Eq[stripe(tag),True]:
    # The dynamic user range is protected, not merely its first tag. The
    # actual extension predicate takes priority before this range test.
    match known(tag == 5 or tag == 6 or tag == 8 or tag == 200 or tag == 11 or tag == 101 or tag == 19 or tag == 102 or tag == 103 or tag == 35):
        case Inl(named):
            return rewrite(named,Refl())
        case Inr(other):
            return rewrite(other,rewrite(within,Refl()))

# The worker has an outer graph/no-park level. An acquired stripe adds
# one low no-park unit and its independent high bit (+32 high words).
# Assuming an unsaturated no-park field and an initially clear stripe
# bit, returning the stripe preserves the exact outer graph state.
from pcc.proof.gc_scan_boundary_source import stripe_enter, stripe_exit
from pcc.proof.graph_lease import packed, Locked, park_count, held_barred
from pcc.proof.graph_lease_source import may_poll, radix
from pcc.proof.runtime import suc

def graph_then_stripe(other:Nat,depth:Nat,high:Nat)->Eq[
        stripe_enter(packed(other,Locked(depth),high)),
        packed(suc(other),Locked(depth),high+32)]:
    return linear()

def return_stripe(other:Nat,depth:Nat,high:Nat)->Eq[
        stripe_exit(packed(suc(other),Locked(depth),high+32)),
        packed(other,Locked(depth),high)]:
    return linear()

def cannot_park_during_stripe(other:Nat,depth:Nat,high:Nat,
        room:Eq[park_count(suc(other),Locked(depth))<radix(),True])->Eq[
        may_poll(packed(suc(other),Locked(depth),high+32)),False]:
    return held_barred(suc(other),depth,high+32,room)

def cannot_park_after_stripe(other:Nat,depth:Nat,high:Nat,
        room:Eq[park_count(other,Locked(depth))<radix(),True])->Eq[
        may_poll(packed(other,Locked(depth),high)),False]:
    return held_barred(other,depth,high,room)

from pcc.proof.collection_overlap_source import may_concurrent_advance, may_stop_advance
from pcc.proof.collection_overlap import guards_closed
from pcc.proof.collector_refinement import and_false

def exact_owner_excludes_both_lanes(active:Bool,materialized:Bool,demote:Bool,awaits:Bool)->And[
        Eq[may_stop_advance(True,materialized,False,active),False],
        Eq[may_concurrent_advance(True,materialized,active,demote,awaits),False]]:
    return guards_closed(True,materialized,False,active,demote,awaits,Refl()).right

def materialized_owner_excludes_both_lanes(active:Bool,collecting:Bool,demote:Bool,awaits:Bool)->And[
        Eq[may_stop_advance(collecting,True,False,active),False],
        Eq[may_concurrent_advance(collecting,True,active,demote,awaits),False]]:
    match collecting:
        case True:
            return exact_owner_excludes_both_lanes(active,True,demote,awaits)
        case False:
            return Both(Refl(),and_false(active))

from pcc.proof.core_slot_slices import combine, two_slices_same_whole
from pcc.proof.core_slot_slices_source import bounded_trace
from pcc.proof.memory import Slot
from pcc.proof.runtime import Fn
from pcc.proof.prelude import Maybe

def stable_resume_preserves_slots(inspect:Fn[Nat,Maybe[Slot]],total:Nat,start:Nat,
        first:Nat,following:Nat,layout:Eq[(start+first)+following,total],
        tag:Nat,frame:Bool,cext:Bool,index:Nat,gray:Nat,
        needs:Eq[requires_stop(tag,frame,cext),True])->And[
        Eq[next_ordinal(start,request_projection(tag,frame,cext,True,True)),start],
        Eq[bounded_trace(inspect,total,start,first+following),
           combine(bounded_trace(inspect,total,start,first),
                   bounded_trace(inspect,total,start+first,following))]]:
    # Retrying does not consume an ordinal. The fixed trace describes one
    # stable physical view; actual layout changes between passes are not
    # assumed absent by this theorem and need the exact young verdict.
    return Both(request_retains_cursor(tag,frame,cext,index,start,gray,needs).right.left,
                two_slices_same_whole(inspect,total,start,first,following,layout))
