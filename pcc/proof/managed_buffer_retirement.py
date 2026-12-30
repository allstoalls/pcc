"""Local GC managed-buffer ownership and late callback safety.

The actual source binds one private owner, its single returned exporter
slot, the intact raw record and the ordered clear/revalidation window.
The resource proof composes with the general collector's held-batch
and graph completeness invariants. It does not prove the exporter
implementation, arbitrary unregistered aliases, or full GC.
"""
from __future__ import annotations
from pcc.proof.managed_buffer_retirement_source import source_steps, eligible, closed_count, slot_owner, detached_owner, resource_release
from pcc.proof.runtime import Nat, Bool, linear
from pcc.proof.prelude import List, Cons, Nil, Eq, Refl, And, Both

def advance(stage:Nat,event:Nat)->Nat:
    return stage+1 if stage==event and stage<14 else 99

def run(stage:Nat,events:List[Nat])->Nat:
    match events:
        case Nil():
            return stage
        case Cons(e,rest):
            return run(advance(stage,e),rest)

def source_resource_schedule()->Eq[run(0,source_steps()),14]:
    return Refl()

def release_before_world_fails()->Eq[advance(5,6),99]:
    return Refl()

def detach_before_closing_views_fails()->Eq[advance(1,2),99]:
    return Refl()

def recheck_before_restore_fails()->Eq[advance(8,11),99]:
    return Refl()

def outsider_excludes_cut(n:Nat)->Eq[eligible(True,n+1,0,0),False]:
    return linear()

def active_export_excludes_cut(n:Nat)->Eq[eligible(True,0,n+1,0),False]:
    return linear()

def graph_lease_excludes_callback(n:Nat)->Eq[eligible(True,0,0,n+1),False]:
    return linear()

def shared_view_drops_keep_collector_hold(views:Nat,others:Nat)->Eq[
        closed_count(views,others+1+views),others+1]:
    match views:
        case 0:
            return Refl()
        case _:
            return shared_view_drops_keep_collector_hold(views-1,others)

def owner_moves_once()->And[Eq[slot_owner(True),1],
       Eq[slot_owner(False)+detached_owner(True,True),1]]:
    return Both(Refl(),Refl())

def record_returns_owner_once()->Eq[resource_release(detached_owner(True,True)),0]:
    return Refl()
