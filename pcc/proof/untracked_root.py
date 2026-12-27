"""A registered root whose object the collector does not track changes no collection.

``untracked`` is about ``pcc_gc_backend0_mark_reachable`` and ``passed_over``
about the walk over the list of registered roots, both translated from the
runtime (collector_source.py). ``w.node_of(o)`` is what ``py_gc_index_find``
answers: ``Null()`` for an object of a type that is never tracked, as a str is.
The walk leaves the memory as it is at such an entry and goes on with the next
one, so a list without the entry leaves the same memory. A str that somebody
owns with a reference of their own therefore needs no entry: the names of
``py_module_attrs_runtime._name_entry_new`` have none.
"""
from __future__ import annotations

from pcc.proof.collector_reach import enters
from pcc.proof.collector_refinement import no_flags, reads_ptr, step
from pcc.proof.collector_source import mark_root_slot, pcc_gc_backend0_mark_reachable, visit_scheduler_root_slots_loop1
from pcc.proof.memory import At, Done, Global, Link, Memory, Null, Ptr, State, World, cell
from pcc.proof.prelude import Eq, Refl, Tt
from pcc.proof.runtime import Int, Nat, nonneg, suc


def untracked(
    fuel: Nat, w: World, m: Memory, x: Nat, young: Eq[m.globals(1), State(no_flags())], absent: Eq[w.node_of(At(x, 0)), Null()],
) -> Eq[pcc_gc_backend0_mark_reachable(fuel, w, m, At(x, 0)), Done(m, Tt())]:
    """To mark an object that has no node does nothing."""
    return enters(fuel, w, m, x, Null(), young, absent)


def not_marked(
    fuel: Nat, w: World, m: Memory, s: Nat, at: Nat, x: Nat, young: Eq[m.globals(1), State(no_flags())],
    has: Eq[cell(m, At(s, at), 0), Link(At(x, 0))], absent: Eq[w.node_of(At(x, 0)), Null()],
) -> Eq[mark_root_slot(fuel, w, m, At(s, at), nonneg(0)), Done(m, Tt())]:
    return step(reads_ptr(m, At(s, at), 0, At(x, 0), has), step(untracked(fuel, w, m, x, young, absent), Refl()))


def passed_over(
    fuel: Nat, w: World, m: Memory, visited: Int, n: Nat, s: Nat, at: Nat, x: Nat, after: Ptr,
    young: Eq[m.globals(1), State(no_flags())], slot: Eq[cell(m, At(n, 0), 0), Link(At(s, at))],
    has: Eq[cell(m, At(s, at), 0), Link(At(x, 0))], absent: Eq[w.node_of(At(x, 0)), Null()],
    link: Eq[cell(m, At(n, 0), 8), Link(after)],
) -> Eq[
    visit_scheduler_root_slots_loop1(suc(fuel), w, m, visited, At(n, 0)),
    visit_scheduler_root_slots_loop1(fuel, w, m, visited + nonneg(1), after),
]:
    """The walk goes on with the entry after it, in the same memory."""
    return step(
        reads_ptr(m, At(n, 0), 0, At(s, at), slot),
        step(
            step(not_marked(suc(fuel), w, m, s, at, x, young, has, absent), Refl()),
            step(reads_ptr(m, At(n, 0), 8, after, link), Refl()),
        ),
    )
