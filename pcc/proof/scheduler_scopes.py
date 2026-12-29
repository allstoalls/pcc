"""Source-extracted scheduler and raw-lock ownership scopes including IO."""
from __future__ import annotations
from pcc.proof.graph_lease_source import may_suspend, may_poll
from pcc.proof.collector_refinement import and_false
from pcc.proof.no_park_lexical import all_safe
from pcc.proof.scheduler_scopes_source import physical_paths, scheduler_paths, may_enter_exited
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Nat, suc


def source_leases_balance() -> Eq[all_safe(scheduler_paths()),True]:
    return Refl()


def physical_leases_balance() -> Eq[all_safe(physical_paths()),True]:
    return Refl()


def no_recursive_physical(depth: Nat,events: list[Bool]) -> Bool:
    match events:
        case []:
            return depth<=1
        case [True,*rest]:
            return depth==0 and no_recursive_physical(1,rest)
        case [False,*rest]:
            return depth==1 and no_recursive_physical(0,rest)


def all_nonrecursive(paths: list[tuple[list[Bool],Nat]]) -> Bool:
    match paths:
        case []:
            return True
        case [(events,_),*rest]:
            return no_recursive_physical(0,events) and all_nonrecursive(rest)


def actual_physical_mutex_not_nested() -> Eq[all_nonrecursive(physical_paths()),True]:
    return Refl()


def scheduler_marker_prevents_suspend(word: Nat,blocking: Bool) -> Eq[
        may_suspend(word,True,blocking),False]:
    return and_false(may_poll(word))


def timed_wait_does_not_exit(registered: Bool,other: Nat) -> Eq[
        may_enter_exited(registered,suc(other)),False]:
    match registered:
        case True:
            return Refl()
        case False:
            return Refl()
