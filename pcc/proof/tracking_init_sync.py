"""Only the first all-shard owner may perform initialization."""
from __future__ import annotations
from pcc.proof.tracking_init_sync_source import M, Mode, admit, flag_only
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Nat

def first_publishes(materialized: Bool,retirements: Nat) -> Eq[
        admit(False,M(False,0,materialized,retirements)),M(True,131072,False,retirements+1)]:
    return Refl()

def waiting_contender_leaves_current_state(young: Nat,materialized: Bool,retirements: Nat) -> Eq[
        admit(False,M(True,young,materialized,retirements)),M(True,young,materialized,retirements)]:
    return Refl()

def already_observed_leaves_current_state(s: Mode) -> Eq[admit(True,s),s]:
    return Refl()

def two_initial_zero_observations(materialized: Bool,retirements: Nat) -> Eq[
        admit(False,admit(False,M(False,0,materialized,retirements))),
        M(True,131072,False,retirements+1)]:
    return Refl()


def young_bit_alone_cannot_admit(materialized: Bool,retirements: Nat) -> Eq[
        flag_only(M(False,131072,materialized,retirements)),False]:
    return Refl()


def initialized_is_flag_only(materialized: Bool,retirements: Nat) -> Eq[
        flag_only(admit(False,M(False,0,materialized,retirements))),True]:
    return Refl()


def materialized_view_not_flag_only(young: Nat,retirements: Nat) -> Eq[
        flag_only(M(True,young,True,retirements)),False]:
    return Refl()
