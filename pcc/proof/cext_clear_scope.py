"""Scoped callback selection and conservative exact disposal after recheck."""
from __future__ import annotations
from pcc.proof.cext_clear_scope_source import C, Candidate, after_recheck, initial_value_used, may_clear, raw_window_may_run
from pcc.proof.cext_slot_visit import omitted_incoming_keeps
from pcc.proof.candidate_revalidation import counted, retain
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Nat, suc, linear
from pcc.proof.arithmetic import mul_mono_right
from pcc.proof.lists import length


def existing_weak_or_finalizer_fallback(seen: Bool) -> Eq[initial_value_used(seen,False),False]:
    match seen:
        case True:
            return Refl()
        case False:
            return Refl()


def no_current_identity_no_callback(safe: Bool,held: Bool,positive: Bool,clear: Bool,raw: Bool) -> Eq[
        may_clear(C(safe,False,held,positive,False,clear,raw)),False]:
    match safe:
        case True:
            return Refl()
        case False:
            return Refl()


def no_hold_no_callback(safe: Bool,positive: Bool,clear: Bool,raw: Bool) -> Eq[
        may_clear(C(safe,True,False,positive,False,clear,raw)),False]:
    match safe:
        case True:
            return Refl()
        case False:
            return Refl()


def resurrected_no_later_clear() -> Eq[
        may_clear(after_recheck(C(True,True,True,True,False,True,True),True,True,True)),False]:
    return Refl()


def new_weak_or_pending_stops_attempts(c: Candidate) -> Eq[
        may_clear(after_recheck(c,True,False,False)),False]:
    return Refl()


def eligible_has_clear() -> Eq[may_clear(C(True,True,True,True,False,True,True)),True]:
    return Refl()


def incomplete_clear_cannot_authorize_target_disposal(more: Nat,visited: Nat,held: Bool,
        rooted: Bool,selected: Bool,finalized: Bool) -> Eq[
        retain(selected,counted(suc(more),visited,held),visited,held,rooted,finalized),True]:
    return omitted_incoming_keeps(more,visited,held,rooted,selected,finalized)


def raw_clear_attempts(rows: list[Candidate]) -> Nat:
    """Upper-bound each iteration by the actual single callback site."""
    match rows:
        case []:
            return 0
        case [row, *rest]:
            return (1 if may_clear(row) else 0) + raw_clear_attempts(rest)


def raw_attempt_bound(rows: list[Candidate]) -> Eq[
        raw_clear_attempts(rows)<=length(rows),True]:
    # Row predicates may differ, including after each revalidation.
    match rows:
        case []:
            return Refl()
        case [row, *rest]:
            match may_clear(row):
                case True:
                    return linear(raw_attempt_bound(rest))
                case False:
                    return linear(raw_attempt_bound(rest))


def raw_clear_cost_bound(rows: Nat,attempts: Nat,max_recheck: Nat,max_admission_scan: Nat,max_direct_probe: Nat,
        bound: Eq[attempts<=rows,True]) -> Eq[
        attempts*max_recheck+rows*max_admission_scan+rows*max_direct_probe<=
        rows*max_recheck+rows*max_admission_scan+rows*max_direct_probe,True]:
    """Each admitted callback forces a fresh bounded graph cost, not a unit charge."""
    return linear(mul_mono_right(max_recheck,attempts,rows,bound))


def prior_user_window_rules_out_stale_graph(seen:Bool)->Eq[raw_window_may_run(seen,True),False]:
    match seen:
        case True:
            return Refl()
        case False:
            return Refl()
