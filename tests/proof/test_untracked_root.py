"""A root whose object the collector does not track changes no collection: the names a program looks up are none."""

from __future__ import annotations

from pcc.proof.session import Session

CLAIMS = """
from __future__ import annotations

from pcc.proof.collector_refinement import no_flags
from pcc.proof.collector_source import pcc_gc_backend0_mark_reachable, visit_scheduler_root_slots_loop1
from pcc.proof.memory import At, Done, Link, Memory, Null, Ptr, State, World, cell
from pcc.proof.prelude import Eq, Tt
from pcc.proof.runtime import Int, Nat, nonneg, suc
from pcc.proof.untracked_root import passed_over, untracked


def nothing_happens(
    fuel: Nat, w: World, m: Memory, x: Nat, young: Eq[m.globals(1), State(no_flags())], absent: Eq[w.node_of(At(x, 0)), Null()],
) -> Eq[pcc_gc_backend0_mark_reachable(fuel, w, m, At(x, 0)), Done(m, Tt())]:
    return untracked(fuel, w, m, x, young, absent)


def same_as_without_the_entry(
    fuel: Nat, w: World, m: Memory, visited: Int, n: Nat, s: Nat, at: Nat, x: Nat, after: Ptr,
    young: Eq[m.globals(1), State(no_flags())], slot: Eq[cell(m, At(n, 0), 0), Link(At(s, at))],
    has: Eq[cell(m, At(s, at), 0), Link(At(x, 0))], absent: Eq[w.node_of(At(x, 0)), Null()],
    link: Eq[cell(m, At(n, 0), 8), Link(after)],
) -> Eq[
    visit_scheduler_root_slots_loop1(suc(fuel), w, m, visited, At(n, 0)),
    visit_scheduler_root_slots_loop1(fuel, w, m, visited + nonneg(1), after),
]:
    return passed_over(fuel, w, m, visited, n, s, at, x, after, young, slot, has, absent, link)
"""


def test_the_theorems_say_that_the_walk_leaves_the_memory_as_it_is():
    Session()._check_source("<claims>", "claims", CLAIMS)
