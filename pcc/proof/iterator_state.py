"""Tracked iterator state publication and snapshot owner conservation."""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat, linear
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.iterator_state_source import (
    units,before_snapshot,after_snapshot,after_replacement,after_release,
    snapshot_releases,scalar_prepare,scalar_finish,reader_uses_stripe,
)
from pcc.proof.instance_payload_publication import ordinary_instance_same_stripe,dynamic_instance_same_stripe
from pcc.proof.instance_payload_publication_source import writer_route,uses_stripe
from pcc.proof.gc_scan_boundary_source import route,takes_stripe
from pcc.proof.gc_private_scan_source import requires_stop
from pcc.proof.moved_owners import iterator_given_once,fields_apart
from pcc.proof.moved_owners_source import iterator_added,iterator_released

def acquire_snapshot(outside:Nat,present:Bool)->Eq[
    after_snapshot(outside,present),before_snapshot(outside,present)+units(present)]:
    return linear()

def replacement_preserves_snapshot(outside:Nat,present:Bool)->Eq[
    after_snapshot(outside,present),after_replacement(outside,present)+units(present)]:
    return linear()

def live_snapshot(outside:Nat)->Eq[after_replacement(outside,True),outside+1]:
    return Refl()

def drop_snapshot(outside:Nat,present:Bool)->Eq[
    after_replacement(outside,present),after_release(outside)+snapshot_releases(present)]:
    return linear()

def null_snapshot_requires_no_release()->Eq[snapshot_releases(False),0]:
    return Refl()

def retained_snapshot_requires_one_release()->Eq[snapshot_releases(True),1]:
    return Refl()

def scalar_replace_displaced_actual_owner(outside:Nat,old_counted:Bool)->Eq[
    scalar_prepare(outside,old_counted),scalar_finish(outside)+units(old_counted)]:
    return linear()

def caller_owner_transferred_once(counted:Bool)->Eq[iterator_added(counted),iterator_released(counted)]:
    return iterator_given_once(counted)

def ordinary_reader_writer_scan(fast:Bool)->And[
    Eq[reader_uses_stripe(False,False,True),True],And[
        Eq[uses_stripe(writer_route(False,False,True,fast)),True],
        Eq[takes_stripe(route(11,False,False,True,True,1)),True]]]:
    return Both(Refl(),ordinary_instance_same_stripe(False,fast))

def dynamic_reader_writer_scan(tag:Nat,fast:Bool,
        within:Eq[104<=tag,True],admissible:Eq[requires_stop(tag,False,False),False])->And[
    Eq[reader_uses_stripe(False,False,True),True],And[
        Eq[uses_stripe(writer_route(False,False,True,fast)),True],
        Eq[takes_stripe(route(tag,False,False,True,True,1)),True]]]:
    return Both(Refl(),dynamic_instance_same_stripe(tag,False,fast,within,admissible))
