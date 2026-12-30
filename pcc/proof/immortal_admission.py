"""No stable tracked reference-count census membership after immortalization."""
from __future__ import annotations
from pcc.proof.immortal_admission_source import Flags,F,A,compare_track,node_track,immortal,untrack,tracked_debit,complete_immortal,poll_suppressed
from pcc.proof.runtime import Bool, Nat, linear, suc
from pcc.proof.prelude import Eq, Refl, And, Both, Just
from pcc.proof.no_park_lexical import replay, ordinary_preserves_caller

# Immortalization may win between the flag-only observation and the CAS.
# The stale expected word differs even when every other flag is unchanged.
def publication_defeats_stale_cas(t: Bool, u: Bool, other: Bool) -> Eq[
        compare_track(F(False,t),F(True,u),other),A(F(True,u),False,True)]:
    return Refl()

# This is the retry after the failed CAS, including a still-tracked
# intermediate header that the immortalizer is about to remove.
def retry_refuses_immortal(t: Bool, u: Bool, other: Bool) -> Eq[
        compare_track(F(True,t),F(True,u),other),A(F(True,u),False,False)]:
    return Refl()

def successful_fresh_track() -> Eq[
        compare_track(F(False,False),F(False,False),True),A(F(False,True),True,False)]:
    return Refl()

def concurrent_repeat_owns_no_increment() -> Eq[
        compare_track(F(False,True),F(False,True),True),A(F(False,True),False,False)]:
    return Refl()

def changed_nontracking_flags_retry(t: Bool) -> Eq[
        compare_track(F(False,False),F(False,False),False),A(F(False,False),False,True)]:
    return Refl()

def complete_never_tracked(i: Bool,t: Bool) -> Eq[
        complete_immortal(F(i,t)),F(True,False)]:
    return Refl()

def flag_only_cannot_reenter(t: Bool) -> Eq[
        compare_track(F(True,t),complete_immortal(F(False,t)),True),A(F(True,False),False,False)]:
    return Refl()

def node_cannot_reenter(t: Bool) -> Eq[
        node_track(complete_immortal(F(False,t))),A(F(True,False),False,False)]:
    return Refl()

def node_fresh_track_and_later_immortalization() -> And[
        Eq[node_track(F(False,False)),A(F(False,True),True,False)],
        And[Eq[tracked_debit(immortal(F(False,True))),True],
            Eq[complete_immortal(F(False,True)),F(True,False)]]]:
    return Both(Refl(),Both(Refl(),Refl()))

def no_spurious_debit_if_already_untracked(i: Bool) -> Eq[
        tracked_debit(immortal(F(i,False))),False]:
    return Refl()

def pending_stop_poll_suppressed_inside_publication(outer: Nat) -> Eq[
        poll_suppressed(suc(outer)),True]:
    return linear()

def publication_preserves_outer_no_park_depth(outer: Nat) -> Eq[
        replay(outer,[True,False]),Just(outer)]:
    return ordinary_preserves_caller(outer,[True,False],Refl())
