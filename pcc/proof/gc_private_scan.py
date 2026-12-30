"""Private frame synchronization cut and stable stopped-request work."""
from __future__ import annotations
from pcc.proof.gc_private_scan_source import (private_list, requires_stop, stopped_request, request_projection,
    payload_edges,publish_ring,retire_waiter,descriptor_stripe,write_needs_field_transaction)
from pcc.proof.gc_cext_stop_resume_source import NeedStop, next_index, next_ordinal, gray_after
from pcc.proof.gc_cext_stop_resume import same_cursor_on_request
from pcc.proof.gc_incremental_cost import stable_scan_call_bound, regular_scan
from pcc.proof.runtime import Nat, Bool, linear
from pcc.proof.prelude import Eq, Refl, And, Both

def flagged_list_requests_stop()->Eq[stopped_request(5,True,False,True,True),True]:
    return Refl()

def ordinary_list_not_redirected()->Eq[stopped_request(5,False,False,True,True),False]:
    return Refl()

def private_types_request_stop(flag:Bool)->And[
    Eq[stopped_request(15,flag,False,True,True),True],
    And[Eq[stopped_request(20,flag,False,True,True),True],
        And[Eq[stopped_request(28,flag,False,True,True),True],
            Eq[stopped_request(29,flag,False,True,True),True]]]]:
    return Both(Refl(),Both(Refl(),Both(Refl(),Refl())))

def scheduler_types_request_stop(flag:Bool)->And[
    Eq[stopped_request(30,flag,False,True,True),True],
    Eq[stopped_request(31,flag,False,True,True),True]]:
    return Both(Refl(),Refl())

def channel_cursor_preserved(index:Nat,ordinal:Nat,gray:Nat)->And[
    Eq[next_index(index,request_projection(31,False,False,True,True)),index],
    And[Eq[next_ordinal(ordinal,request_projection(31,False,False,True,True)),ordinal],
        Eq[gray_after(gray,request_projection(31,False,False,True,True)),gray]]]:
    return same_cursor_on_request(index,ordinal,gray)

def stopped_no_request(tag:Nat,flag:Bool,cext:Bool,live:Bool)->Eq[
    stopped_request(tag,flag,cext,False,live),False]:
    return Refl()

def private_list_cursor_preserved(index:Nat,ordinal:Nat,gray:Nat)->And[
    Eq[next_index(index,request_projection(5,True,False,True,True)),index],
    And[Eq[next_ordinal(ordinal,request_projection(5,True,False,True,True)),ordinal],
        Eq[gray_after(gray,request_projection(5,True,False,True,True)),gray]]]:
    return same_cursor_on_request(index,ordinal,gray)

# At most three scanning passes. Under a stable layout and successful
# stopped turns, every request is followed by a consuming physical scan
# or a competing stopped turn has already consumed it. Its charged unit
# is separate from that scan. Non-resumable extension visits retain their
# existing one-request-per-pass bound.
def bounded_private_request_units(slots:Nat,fuel:Nat,requests:Nat,
        room:Eq[slots+1<=fuel,True],
        matched:Eq[requests<=3*(regular_scan(slots,fuel).partials+regular_scan(slots,fuel).finals),True]
        )->Eq[128*requests<=3*(128+slots),True]:
    return linear(stable_scan_call_bound(slots,fuel,room),matched)


def bounded_channel_request_units(capacity:Nat,fuel:Nat,requests:Nat,
        room:Eq[capacity+1<=fuel,True],
        matched:Eq[requests<=3*(regular_scan(capacity,fuel).partials+
                                regular_scan(capacity,fuel).finals),True]
        )->Eq[128*requests<=3*(128+capacity),True]:
    # Each physical ring position is visited, including unoccupied slots.
    return bounded_private_request_units(capacity,fuel,requests,room,matched)


def buffered_sender_handoff(outside:Nat)->And[
        Eq[payload_edges(outside,True,False),outside+1],
        And[Eq[publish_ring(outside,True),outside+2],
            Eq[retire_waiter(outside,True),outside+1]]]:
    # Empty ring target and distinct live sender slot are required. A
    # successful _channel_wake_sender_arm publishes before clearing 168.
    return Both(linear(),Both(linear(),linear()))

def closed_sender_retirement(outside:Nat)->And[
        Eq[publish_ring(outside,False),outside+1],
        Eq[retire_waiter(outside,False),outside]]:
    # The rejection branch does not publish a ring edge.
    return Both(linear(),linear())


def fixed_mutable_types_request_stop(flag:Bool)->And[
        Eq[stopped_request(12,flag,False,True,True),True],
        Eq[stopped_request(14,flag,False,True,True),True]]:
    return Both(Refl(),Refl())


def files_request_stop(flag:Bool)->Eq[stopped_request(13,flag,False,True,True),True]:
    # A file gets, replaces and gives away its lower layer after it is tracked.
    return Refl()


def publication_families_request_stop(flag:Bool)->And[
        Eq[stopped_request(7,flag,False,True,True),True],
        And[Eq[stopped_request(9,flag,False,True,True),True],
            Eq[stopped_request(10,flag,False,True,True),True]]]:
    return Both(Refl(),Both(Refl(),Refl()))



def descriptors_take_stripe()->And[Eq[descriptor_stripe(101),True],
        And[Eq[descriptor_stripe(102),True],Eq[descriptor_stripe(103),True]]]:
    return Both(Refl(),Both(Refl(),Refl()))

def descriptors_not_stopped(flag:Bool)->And[
        Eq[stopped_request(101,flag,False,True,True),False],
        And[Eq[stopped_request(102,flag,False,True,True),False],
            Eq[stopped_request(103,flag,False,True,True),False]]]:
    return Both(Refl(),Both(Refl(),Refl()))

def constructor_private_write_cut()->And[Eq[write_needs_field_transaction(False),False],
        Eq[write_needs_field_transaction(True),True]]:
    return Both(Refl(),Refl())

# In multi-thread container mode the actual scan and field update choose
# the same stripe for a retained descriptor identity. The CAS token admits
# no second reader/writer until the first has released. No fairness premise.
from pcc.proof.lock_handoff import Word, Inside, owns, cas_take, owner_blocks_cas, unique_owner

def descriptor_scan_excludes_writer(reader:Nat,writer:Nat)->Eq[
        cas_take(Inside(reader),writer),Inside(reader)]:
    return owner_blocks_cas(reader,writer)

def descriptor_stripe_unique(w:Word,reader:Nat,writer:Nat,
        read_owner:Eq[owns(w,reader),True],write_owner:Eq[owns(w,writer),True])->Eq[reader,writer]:
    return unique_owner(w,reader,writer,read_owner,write_owner)
