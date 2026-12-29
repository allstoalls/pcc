"""Reclaim admission composes the world protocol with the leaf-reader cut.

The source-bound gate selects either the held registration mutex (one
registered mutator) or the already admitted stopped-world owner. No other
registered active reader can be present in either state. The relation between
a live probe and an acting thread is the explicit no-park premise; emitted
reader IR is independently checked. This is not a proof of unregistered
foreign readers or of all collector memory lifetimes.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Nat, Fn, rewrite, impossible
from pcc.proof.prelude import Eq, Refl, Inl, Inr, Both, And, absurd, cong, trans, sym
from pcc.proof.collector_refinement import look, true_is_false
from pcc.proof.world_stop import (
    World, Fair, Counts, Status, Away, Running, Stopping, Asleep, Outside,
    alive, acts, registered, total, two_of,
)
from pcc.proof.world_runs import Run, nobody, unseen, nobody_else
from pcc.proof.world_sight import Sight, held
from pcc.proof.managed_pointer_reclaim_source import (
    admit_reclaim, frees_retired, Denied, SoleLock, StoppedOwner,
)


def denied_cannot_free() -> Eq[frees_retired(admit_reclaim(False, False)), False]:
    return Refl()


def only_registered_path(owner: Bool) -> Eq[admit_reclaim(True, owner), SoleLock()]:
    return Refl()


def stopped_owner_path() -> Eq[admit_reclaim(False, True), StoppedOwner()]:
    return Refl()


def active_is_registered(s: Status, active: Eq[acts(s), True]) -> Eq[alive(s), 1]:
    match s:
        case Running():
            return Refl()
        case Stopping():
            return Refl()
        case Away():
            return impossible(active)
        case Asleep(_):
            return impossible(active)
        case Outside():
            return impossible(active)


def no_other_registered_active(w: World, fair: Fair[w], caller: Nat, other: Nat,
        caller_known: Eq[caller < w.next, True], other_known: Eq[other < w.next, True],
        distinct: Eq[caller == other, False],
        caller_registered: Eq[alive(w.status(caller)), 1], sole: Eq[w.live, 1]) -> Eq[
        acts(w.status(other)), False]:
    match look(acts(w.status(other))):
        case Inr(quiet):
            return quiet
        case Inl(active):
            match fair:
                case Counts(live, _, _, _, _, _, _, _, _, _):
                    both: Eq[registered(w)(caller)+registered(w)(other) <= total(w.next, registered(w)), True] = two_of(
                        w.next, registered(w), caller, other, caller_known, other_known, distinct)
                    shares: Eq[registered(w)(caller)+registered(w)(other), 2] = trans(
                        cong(lambda n: n+registered(w)(other), caller_registered),
                        cong(lambda n: 1+n, active_is_registered(w.status(other), active)))
                    count: Eq[total(w.next, registered(w)), 1] = trans(sym(live), sole)
                    shifted: Eq[registered(w)(caller)+registered(w)(other) <= total(w.next, registered(w)), 2 <= 1] = trans(
                        cong(lambda n: n <= total(w.next, registered(w)), shares),
                        cong(lambda n: 2 <= n, count))
                    contradiction: Eq[2 <= 1, True] = trans(sym(shifted), both)
                    return impossible(contradiction)


def probe_quiet_when_not_acting(s: Status, probing: Bool,
        probe_acts: Fn[Eq[probing, True], Eq[acts(s), True]],
        quiet: Eq[acts(s), False]) -> Eq[probing, False]:
    match probing:
        case False:
            return Refl()
        case True:
            return absurd(true_is_false(acts(s), probe_acts(Refl()), quiet))


def sole_reclaims_without_other_probe(w: World, fair: Fair[w], caller: Nat, other: Nat,
        caller_known: Eq[caller < w.next, True], other_known: Eq[other < w.next, True],
        distinct: Eq[caller == other, False],
        caller_registered: Eq[alive(w.status(caller)), 1], sole: Eq[w.live, 1],
        probing: Bool, probe_acts: Fn[Eq[probing, True], Eq[acts(w.status(other)), True]]) -> And[
        Eq[frees_retired(admit_reclaim(True, False)), True], Eq[probing, False]]:
    return Both(Refl(), probe_quiet_when_not_acting(w.status(other), probing, probe_acts,
        no_other_registered_active(w, fair, caller, other, caller_known, other_known,
                                   distinct, caller_registered, sole)))


def stopped_reclaims_without_other_probe(w: World, sight: Sight,
        run: Run[nobody(), unseen(), w, sight], owned: Eq[held(w), True],
        other: Nat, distinct: Eq[other == w.owner, False],
        probing: Bool, probe_acts: Fn[Eq[probing, True], Eq[acts(w.status(other)), True]]) -> And[
        Eq[frees_retired(admit_reclaim(False, True)), True], Eq[probing, False]]:
    return Both(Refl(), probe_quiet_when_not_acting(w.status(other), probing, probe_acts,
        nobody_else(w, sight, run, owned, other, distinct)))
