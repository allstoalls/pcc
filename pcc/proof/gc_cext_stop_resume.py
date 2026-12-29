"""Checked cursor and gray identity across stopped-only extension handoff."""
from __future__ import annotations
from pcc.proof.gc_cext_stop_resume_source import NeedStop,Done,extension_scan,next_index,next_ordinal,gray_after,stable_requests
from pcc.proof.prelude import Eq,Refl,And,Both
from pcc.proof.runtime import Nat,Bool,linear
from pcc.proof.arithmetic import mul_mono_right

def concurrent_extension_request()->Eq[extension_scan(True,True),NeedStop()]:
    return Refl()

def same_cursor_on_request(index:Nat,ordinal:Nat,gray:Nat)->And[
        Eq[next_index(index,NeedStop()),index],
        And[Eq[next_ordinal(ordinal,NeedStop()),ordinal],Eq[gray_after(gray,NeedStop()),gray]]]:
    return Both(Refl(),Both(Refl(),Refl()))

def stopped_extension_consumes_once(index:Nat,ordinal:Nat,gray:Nat,live:Bool)->And[
        Eq[next_index(index,extension_scan(False,live)),index+1],
        And[Eq[next_ordinal(ordinal,extension_scan(False,live)),0],Eq[gray_after(gray,extension_scan(False,live)),0]]]:
    match live:
        case True:
            return Both(Refl(),Both(Refl(),Refl()))
        case False:
            return Both(Refl(),Both(Refl(),Refl()))

def stable_request_bound(extensions:Nat,phases:Nat,cap:Eq[phases<=3,True])->Eq[
        stable_requests(extensions,phases)<=extensions*3,True]:
    return mul_mono_right(extensions,phases,3,cap)
