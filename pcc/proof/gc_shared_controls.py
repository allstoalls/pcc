"""Atomic cycle-phase admission and budget-exchange linearization."""
from __future__ import annotations
from pcc.proof.gc_shared_controls_source import (
    Cycle,C,can_begin,begin,enter_phase,finish,reader_may_advance,budget_set,threshold_set,
)
from pcc.proof.prelude import And,Both,Eq,Refl
from pcc.proof.runtime import Bool,Nat,nonneg,negsuc,rewrite,impossible


def no_new_cycle_while_worker_lives(phase: Nat,live: Bool) -> Eq[
        can_begin(C(phase,live,True)),False]:
    match phase:
        case 0:
            return Refl()
        case _:
            return Refl()


def successful_begin_publishes_initialized_state() -> Eq[begin(C(0,False,False)),C(1,True,False)]:
    return Refl()


def finish_publishes_no_live_cycle(phase: Nat,live: Bool,worker: Bool) -> Eq[
        finish(C(phase,live,worker)),C(0,False,worker)]:
    return Refl()


def stale_nonzero_hint_cannot_advance_after_finish(observed: Nat,worker: Bool,collecting: Bool,materialized: Bool) -> Eq[
        reader_may_advance(observed,C(0,False,worker),True,collecting,materialized),False]:
    return Refl()


def no_state_access_without_lease(observed: Nat,c: Cycle,collecting: Bool,materialized: Bool) -> Eq[
        reader_may_advance(observed,c,False,collecting,materialized),False]:
    return Refl()


def exact_collection_excludes_incremental_advance(observed: Nat,phase: Nat,live: Bool,worker: Bool) -> And[
        Eq[reader_may_advance(observed,C(phase,live,worker),True,True,False),False],
        Eq[reader_may_advance(observed,C(phase,live,worker),True,False,True),False]]:
    match phase:
        case 0:
            return Both(Refl(),Refl())
        case _:
            return Both(Refl(),Refl())


def two_budget_setters_linearize(old: Nat,first: Nat,second: Nat) -> And[
        Eq[budget_set(old,nonneg(first)).previous,old],
        And[Eq[budget_set(budget_set(old,nonneg(first)).current,nonneg(second)).previous,first],
        Eq[budget_set(budget_set(old,nonneg(first)).current,nonneg(second)).current,second]]]:
    return Both(Refl(),Both(Refl(),Refl()))


def negative_budget_read_is_unchanged(old: Nat,n: Nat) -> And[
        Eq[budget_set(old,negsuc(n)).previous,old],Eq[budget_set(old,negsuc(n)).current,old]]:
    return Both(Refl(),Refl())


def negative_threshold_is_unchanged(old: Nat,n: Nat) -> Eq[threshold_set(old,negsuc(n)),old]:
    return Refl()


from pcc.proof.collector_refinement import look,true_is_false
from pcc.proof.prelude import Inl,Inr,absurd
from pcc.proof.arithmetic import band_left,band_right


def phase_valid(c: Cycle) -> Bool:
    return c.live if c.phase!=0 else not c.live


def published_begin_has_storage() -> Eq[phase_valid(begin(C(0,False,False))),True]:
    return Refl()


def completed_cleanup_has_no_storage(phase: Nat,live: Bool,worker: Bool) -> Eq[
        phase_valid(finish(C(phase,live,worker))),True]:
    return Refl()


def published_nonzero_phase_has_storage(c: Cycle,next: Nat,
        nonzero: Eq[next==0,False]) -> Eq[phase_valid(enter_phase(c,next)),True]:
    return rewrite(nonzero,Refl())


from pcc.proof.prelude import sym,trans


def can_begin_preserves_storage_contract(c: Cycle,valid: Eq[phase_valid(c),True]) -> Eq[
        phase_valid(begin(c)),True]:
    match look(can_begin(c)):
        case Inl(yes):
            return rewrite(yes,Refl())
        case Inr(no):
            return rewrite(no,valid)


def valid_nonzero_phase_names_storage(c: Cycle,valid: Eq[phase_valid(c),True],
        nonzero: Eq[c.phase==0,False]) -> Eq[c.live,True]:
    active: Eq[phase_valid(c),c.live]=rewrite(nonzero,Refl())
    return trans(sym(active),valid)


def admitted_reader_has_state(observed: Nat,c: Cycle,lease: Bool,collecting: Bool,materialized: Bool,
        valid: Eq[phase_valid(c),True],allowed: Eq[reader_may_advance(observed,c,lease,collecting,materialized),True]) -> Eq[c.live,True]:
    match c,lease:
        case _,False:
            return impossible(allowed)
        case C(phase,live,worker),True:
            match phase:
                case 0:
                    return impossible(allowed)
                case _:
                    return valid
