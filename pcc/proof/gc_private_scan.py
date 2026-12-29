"""Private frame synchronization cut and stable stopped-request work."""
from __future__ import annotations
from pcc.proof.gc_private_scan_source import private_list, requires_stop, stopped_request, request_projection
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
