"""Descriptor payload transaction and independent reader lifetime."""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat, linear
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.descriptor_payload_source import (
    installs, bound_after, reader_held, reader_after_replacement,
    reader_finished, candidate_after_first_install, candidate_after_lost_install,
    units,
)
from pcc.proof.instance_payload_publication import ordinary_instance_same_stripe, dynamic_instance_same_stripe
from pcc.proof.instance_payload_publication_source import uses_stripe, writer_route
from pcc.proof.gc_scan_boundary_source import takes_stripe, route
from pcc.proof.gc_private_scan_source import requires_stop

def initialized_payload_never_overwritten_by_lazy(valid:Bool)->And[
    Eq[installs(True,valid),False], Eq[bound_after(True,valid),True]]:
    return Both(Refl(),Refl())

def first_valid_install_excludes_second(valid:Bool)->And[
    Eq[installs(False,True),True],Eq[installs(bound_after(False,True),valid),False]]:
    return Both(Refl(),Refl())

def failed_install_preserves_empty()->And[
    Eq[installs(False,False),False],Eq[bound_after(False,False),False]]:
    return Both(Refl(),Refl())

def reader_retain_not_displaced(outside:Nat,present:Bool)->Eq[
    reader_held(outside,present),reader_after_replacement(outside,present)+units(present)]:
    return linear()

def live_reader_during_replace(outside:Nat)->Eq[
    reader_after_replacement(outside,True),outside+1]:
    return Refl()

def reader_finishes_once(outside:Nat)->Eq[
    reader_after_replacement(outside,True),reader_finished(outside)+1]:
    return Refl()

def first_install_returns_local_owner(outside:Nat)->Eq[
    candidate_after_first_install(outside),outside+1+1]:
    return linear()

def failed_candidate_released_without_publication(outside:Nat)->Eq[
    candidate_after_lost_install(outside),outside]:
    return Refl()

def descriptor_writer_and_instance_scan(fast:Bool)->And[
    Eq[uses_stripe(writer_route(False,False,True,fast)),True],
    Eq[takes_stripe(route(11,False,False,True,True,1)),True]]:
    return ordinary_instance_same_stripe(False,fast)

def descriptor_writer_and_dynamic_scan(tag:Nat,fast:Bool,
        within:Eq[104<=tag,True],admissible:Eq[requires_stop(tag,False,False),False])->And[
    Eq[uses_stripe(writer_route(False,False,True,fast)),True],
    Eq[takes_stripe(route(tag,False,False,True,True,1)),True]]:
    return dynamic_instance_same_stripe(tag,False,fast,within,admissible)
