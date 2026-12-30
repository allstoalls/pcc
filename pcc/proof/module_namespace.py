"""Same-stripe module namespace publication and rooted snapshot ownership."""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat, linear
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.module_namespace_source import (
    units, old_before, old_after_snapshot, old_after_swap, old_after_drop,
    alias_after_swap, alias_after_drop, new_prepared, new_published, reader_uses_stripe,
)
from pcc.proof.instance_payload_publication import ordinary_instance_same_stripe, dynamic_instance_same_stripe
from pcc.proof.instance_payload_publication_source import writer_route, uses_stripe
from pcc.proof.gc_scan_boundary_source import route, takes_stripe
from pcc.proof.gc_private_scan_source import requires_stop

def snapshot_retain(outside:Nat,present:Bool)->Eq[
    old_after_snapshot(outside,present),old_before(outside,present)+units(present)]:
    return linear()

def swap_displaces_only_field(outside:Nat,present:Bool)->Eq[
    old_after_snapshot(outside,present),old_after_swap(outside,present)+units(present)]:
    return linear()

def old_snapshot_keeps_owner(outside:Nat)->Eq[old_after_swap(outside,True),outside+1]:
    return Refl()

def snapshot_drop_once(outside:Nat,present:Bool)->Eq[
    old_after_swap(outside,present),old_after_drop(outside)+units(present)]:
    return linear()

def failed_swap_drops_snapshot_but_keeps_field(outside:Nat,present:Bool)->Eq[
    old_after_snapshot(outside,present),old_before(outside,present)+units(present)]:
    return snapshot_retain(outside,present)

def alias_retains_single_field_after_cleanup(outside:Nat)->And[
    Eq[alias_after_swap(outside),alias_after_drop(outside)+1],
    Eq[alias_after_drop(outside),old_before(outside,True)]]:
    return Both(linear(),Refl())

def transferred_registry_reference(outside:Nat)->Eq[new_prepared(outside),new_published(outside)]:
    return linear()

def concurrent_module_field_reader_writer_scan(fast:Bool)->And[
    Eq[reader_uses_stripe(False,False,True),True],
    And[Eq[uses_stripe(writer_route(False,False,True,fast)),True],
        Eq[takes_stripe(route(11,False,False,True,True,1)),True]]]:
    return Both(Refl(),ordinary_instance_same_stripe(False,fast))

def concurrent_dynamic_module_field_reader_writer_scan(tag:Nat,fast:Bool,
        within:Eq[104<=tag,True],admissible:Eq[requires_stop(tag,False,False),False])->And[
    Eq[reader_uses_stripe(False,False,True),True],And[
        Eq[uses_stripe(writer_route(False,False,True,fast)),True],
        Eq[takes_stripe(route(tag,False,False,True,True,1)),True]]]:
    return Both(Refl(),dynamic_instance_same_stripe(tag,False,fast,within,admissible))
