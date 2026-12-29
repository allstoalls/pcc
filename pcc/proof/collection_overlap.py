"""Explicit callback collections exclude both actual incremental lanes."""

from __future__ import annotations

from pcc.proof.collection_entry import Good, Kept, Process
from pcc.proof.collection_overlap_source import may_concurrent_advance, may_start, may_stop_advance
from pcc.proof.collector_refinement import and_false, true_is_false
from pcc.proof.prelude import And, Both, Empty, Eq, Refl, trans
from pcc.proof.runtime import Bool, Nat, rewrite
from pcc.proof.world_stop import Fair, World, acts, waits


def guards_closed(collecting: Bool,materialized: Bool,begin: Bool,active: Bool,demote: Bool,awaits: Bool,
        owned: Eq[collecting,True]) -> And[
        Eq[may_start(collecting,materialized,begin,active),False],
        And[Eq[may_stop_advance(collecting,materialized,begin,active),False],
            Eq[may_concurrent_advance(collecting,materialized,active,demote,awaits),False]]]:
    return Both(rewrite(owned,Refl()),Both(rewrite(owned,Refl()),rewrite(owned,and_false(active))))


def while_finalizing(s: Process,good: Good[s],t: Nat,handoff: Eq[s.finalizes(t),True],
        materialized: Bool,begin: Bool,active: Bool,demote: Bool,awaits: Bool) -> And[
        Eq[may_start(s.collecting,materialized,begin,active),False],
        And[Eq[may_stop_advance(s.collecting,materialized,begin,active),False],
            Eq[may_concurrent_advance(s.collecting,materialized,active,demote,awaits),False]]]:
    match good:
        case Kept(_,finalized):
            return guards_closed(s.collecting,materialized,begin,active,demote,awaits,finalized(t)(handoff).left.left)


def while_judging(s: Process,good: Good[s],t: Nat,judging: Eq[s.judges(t),True],
        materialized: Bool,begin: Bool,active: Bool,demote: Bool,awaits: Bool) -> And[
        Eq[may_start(s.collecting,materialized,begin,active),False],
        And[Eq[may_stop_advance(s.collecting,materialized,begin,active),False],
            Eq[may_concurrent_advance(s.collecting,materialized,active,demote,awaits),False]]]:
    match good:
        case Kept(judged,_):
            return guards_closed(s.collecting,materialized,begin,active,demote,awaits,judged(t)(judging).left.left)


def no_prior_worker_during_stop(w: World,fair: Fair[w],stopped: Eq[w.stop,True],
        ready: Eq[waits(w.status(w.owner)),False],worker: Nat,other: Eq[worker==w.owner,False],
        executing: Eq[acts(w.status(worker)),True]) -> Empty:
    """A registered running worker cannot coexist with an admitted stop."""
    return true_is_false(acts(w.status(worker)),executing,fair.alone(stopped)(ready)(worker)(other))
