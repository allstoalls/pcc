"""A missing *counted* edge makes the verdict conservative, not exact."""
from __future__ import annotations
from pcc.proof.cext_slot_visit_source import cleared, direct_value_dispatched, dispatched_role, slot_dispatched
from pcc.proof.candidate_revalidation import counted, exact_residue, keep_external, residual, retain
from pcc.proof.prelude import Eq, Refl, monus
from pcc.proof.runtime import Bool, Nat, linear, suc


def supported_field_dispatched() -> Eq[slot_dispatched(True,True,True,True,True),True]:
    return Refl()


def direct_value_omitted() -> Eq[direct_value_dispatched(),False]:
    return Refl()


def owned_field_cleared() -> Eq[cleared(dispatched_role(False)),True]:
    return Refl()


def own_type_kept() -> Eq[cleared(dispatched_role(True)),False]:
    return Refl()


def omitted_count_residue(external: Nat,omitted: Nat,visited: Nat,held: Bool) -> Eq[
        residual(counted(external+omitted,visited,held),visited,held),external+omitted]:
    return exact_residue(external+omitted,visited,held)


def omitted_incoming_keeps(more: Nat,visited: Nat,held: Bool,rooted: Bool,
        selected: Bool,finalized: Bool) -> Eq[
        retain(selected,counted(suc(more),visited,held),visited,held,rooted,finalized),True]:
    # "more" includes any genuine external references and all remaining
    # omitted strong references. No duplicate or invented visits are admitted.
    return keep_external(more,visited,held,rooted,selected,finalized)


def exact_self_cycle_is_candidate() -> Eq[retain(True,1,1,False,False,False),False]:
    return Refl()


def omitted_self_cycle_stays() -> Eq[retain(True,1,0,False,False,False),True]:
    return Refl()


def clearing_temporary_does_not_consume_actual_owner(other: Nat,holds: Nat) -> Eq[
        monus(1+other+holds,1)<1+other+holds,True]:
    """The true field still owns one count; decrementing a fake slot breaks it."""
    return linear()
