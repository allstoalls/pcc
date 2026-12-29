"""Scoped callback selection and conservative exact disposal after recheck."""
from __future__ import annotations
from pcc.proof.cext_clear_scope_source import C, Candidate, after_recheck, initial_value_used, may_clear, raw_window_may_run, dispatched, weak_candidate, late_target_after, after_open_clear
from pcc.proof.cext_slot_visit import omitted_incoming_keeps
from pcc.proof.candidate_revalidation import counted, retain
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Nat, suc, linear
from pcc.proof.arithmetic import mul_mono_right
from pcc.proof.lists import length


def initial_value_discovery_includes_reported_edges(seen: Bool) -> Eq[initial_value_used(seen),seen]:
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


def pending_finalizer_stops_attempts(c: Candidate) -> Eq[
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


def raw_clear_cost_bound(rows: Nat,probes: Nat,attempts: Nat,max_recheck: Nat,max_pending_scan: Nat,
        max_late_scan: Nat,max_direct_probe: Nat,
        bounded: Eq[probes<=rows,True],admitted: Eq[attempts<=probes,True]) -> Eq[
        attempts*(max_recheck+max_late_scan)+probes*max_pending_scan+rows*max_direct_probe<=
        probes*(max_recheck+max_late_scan+max_pending_scan)+rows*max_direct_probe,True]:
    """Full pending/late/recheck work occurs only at an actual raw probe."""
    return linear(mul_mono_right(max_recheck+max_late_scan,attempts,probes,admitted))


def prior_user_window_needs_fresh_graph(seen:Bool)->Eq[raw_window_may_run(seen,True,False),False]:
    match seen:
        case True:
            return Refl()
        case False:
            return Refl()


def no_clear_before_late_targets(c: Candidate,fresh:Bool,unlocked:Bool)->Eq[
        dispatched(c,fresh,False,unlocked),False]:
    match may_clear(c),fresh:
        case True,True:
            return Refl()
        case True,False:
            return Refl()
        case False,_:
            return Refl()


def rearm_only_current_dead() -> Eq[weak_candidate(True,False),True]:
    return Refl()


def resurrected_weak_target_kept(target: Nat)->Eq[late_target_after(target,True,True),target]:
    return Refl()


def dropped_weak_target_not_cleared(target: Nat,reachable:Bool)->Eq[late_target_after(target,False,reachable),target]:
    return Refl()


def dead_weak_target_cleared(target: Nat)->Eq[late_target_after(target,True,False),0]:
    return Refl()


def weak_window_remains_open_across_raw_clear()->Eq[after_open_clear(True),True]:
    return Refl()


from pcc.proof.cext_clear_scope_source import (
    Fresh, PendingFree, Rearmed, LatePrepared, Outside, Called, Restored,
    Validated, Bad, advance_raw, source_raw_events, run_raw,
)


def source_raw_window_reestablishes_fresh_boundary()->Eq[run_raw(Fresh(),source_raw_events()),Fresh()]:
    return Refl()


def raw_cannot_call_before_weak_clear()->Eq[advance_raw(Rearmed(),4),Bad()]:
    return Refl()


def raw_cannot_call_while_still_stopped()->Eq[advance_raw(LatePrepared(),4),Bad()]:
    return Refl()


def raw_cannot_call_again_without_fresh_verdict()->Eq[advance_raw(Validated(),4),Bad()]:
    return Refl()


def raw_no_recheck_before_identity_validation()->Eq[advance_raw(Restored(),7),Bad()]:
    return Refl()


def extra_raw_work(rows:Nat,probes:Nat,attempts:Nat,recheck:Nat,pending_scan:Nat,
                   late_scan:Nat,direct_probe:Nat)->Nat:
    return attempts*(recheck+late_scan)+probes*pending_scan+rows*direct_probe


def no_raw_probe_avoids_repeated_roster_work(rows:Nat,recheck:Nat,pending_scan:Nat,
                                            late_scan:Nat,direct_probe:Nat)->Eq[
        extra_raw_work(rows,0,0,recheck,pending_scan,late_scan,direct_probe),
        rows*direct_probe]:
    return linear()
