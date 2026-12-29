"""Completed nonterminal drop of one registered private V1 base owner.

The actual source-extracted root-store, checked decref, pthread RMW and
clear-before-release source ordering are used. A live valid described owner,
stable count n>1, stable no-log/no-probe/no-debug threaded mode, distinct
registered private roots, zero flags and immutable metadata are premises.
The modeled RMW is its exact completed old/new word change, not an atomicity
or concurrent-collector proof. Terminal decref, leases, compiler root
registration, frame/metadata lowering and other configuration paths are
outside this proof; reaching a projected unsupported branch is Fault.
"""
from __future__ import annotations
from pcc.proof.arithmetic import monus_back, nat_eq_refl, nat_eq_true
from pcc.proof.collector_refinement import look, reads_count, reads_flags, reads_ptr, stores_count
from pcc.proof.described_copy import reads_number
from pcc.proof.described_drop_source import (
    acq_rel_sub_one_old, clear_position, gc0_owner_fast_path,
    pcc_gc_store_root, pcc_refcount_decref, py_decref,
    py_decref_checked_tail, refcount_provenance_probe_enabled, release_position,
)
from pcc.proof.heap_safety import Heap, Release, perform
from pcc.proof.memory import (
    At, Cell, Count, Done, Fault, Global, Link, Memory, Null, Ptr, State, World,
    cell, put, same_ptr,
)
from pcc.proof.prelude import Eq, Inl, Inr, Refl, Tt, absurd, trans
from pcc.proof.root_transfer import disabled, enabled, put_away, put_here, slot_count, stores_link
from pcc.proof.runtime import Nat, linear, nonneg, rewrite


def clear_precedes_release() -> Eq[clear_position() < release_position(), True]:
    return Refl()


def decremented(m: Memory, owner: Nat, n: Nat) -> Memory:
    return put(m, At(owner, 0), 0, Count(nonneg(n) - nonneg(1)))


def cleared(m: Memory, root: Nat, offset: Nat) -> Memory:
    return put(m, At(root, offset), 0, Link(Null()))


def dropped(m: Memory, root: Nat, offset: Nat, owner: Nat, n: Nat) -> Memory:
    return decremented(cleared(m, root, offset), owner, n)


def decrement_admitted(n: Nat, live: Eq[nonneg(1) < nonneg(n), True]) -> Eq[
        nonneg(1) <= nonneg(n), True]:
    return linear(live)


def nonterminal_input(n: Nat, live: Eq[nonneg(1) < nonneg(n), True]) -> Eq[
        nonneg(n) <= nonneg(0), False]:
    return linear(live)


def not_last_owner(n: Nat, live: Eq[nonneg(1) < nonneg(n), True]) -> Eq[
        nonneg(n) == nonneg(1), False]:
    match look(n == 1):
        case Inl(same):
            return absurd(linear(live, nat_eq_true(n, 1, same)))
        case Inr(other):
            return other


def nonterminal_result(n: Nat, live: Eq[nonneg(1) < nonneg(n), True]) -> Eq[
        nonneg(0) < nonneg(n) - nonneg(1), True]:
    return linear(live)


def subtract_old_result(m: Memory, owner: Nat, n: Nat,
                        count: Eq[cell(m, At(owner, 0), 0), Count(nonneg(n))],
                        enough: Eq[nonneg(1) <= nonneg(n), True],
                        fits: Eq[nonneg(n) <= nonneg(9223372036854775807), True]) -> Eq[
        acq_rel_sub_one_old(m, At(owner, 0)), Done(decremented(m, owner, n), nonneg(n))]:
    return rewrite(reads_count(m, At(owner, 0), 0, nonneg(n), count),
        rewrite(stores_count(m, At(owner, 0), 0, nonneg(n), nonneg(n)-nonneg(1), count),
        rewrite(enough, rewrite(fits, Refl()))))


def kernel_decrement(w: World, m: Memory, owner: Nat, n: Nat,
                     count: Eq[cell(m, At(owner, 0), 0), Count(nonneg(n))],
                     enough: Eq[nonneg(1) <= nonneg(n), True],
                     fits: Eq[nonneg(n) <= nonneg(9223372036854775807), True]) -> Eq[
        pcc_refcount_decref(w, m, At(owner, 0)), Done(decremented(m, owner, n), nonneg(n)-nonneg(1))]:
    return rewrite(subtract_old_result(m, owner, n, count, enough, fits), Refl())


def probe_off(w: World, m: Memory, probe: Eq[cell(m, Global(0), 0), Count(nonneg(0))]) -> Eq[
        refcount_provenance_probe_enabled(w, m), Done(m, nonneg(0))]:
    return rewrite(reads_number(m, Global(0), 0, nonneg(0), probe), Refl())


def checked_drop_tail(w: World, m: Memory, owner: Nat, n: Nat,
                      fast_off: Eq[cell(m, Global(1), 0), State(disabled())],
                      no_log: Eq[cell(m, Global(2), 0), State(disabled())],
                      probe: Eq[cell(m, Global(0), 0), Count(nonneg(0))],
                      tag: Eq[cell(m, At(owner, 0), 8), Count(nonneg(35))],
                      flags: Eq[cell(m, At(owner, 0), 12), State(disabled())],
                      count: Eq[cell(m, At(owner, 0), 0), Count(nonneg(n))],
                      live: Eq[nonneg(1) < nonneg(n), True],
                      fits: Eq[nonneg(n) <= nonneg(9223372036854775807), True]) -> Eq[
        py_decref_checked_tail(w, m, At(owner, 0)), Done(decremented(m, owner, n), Tt())]:
    return rewrite(reads_flags(m, Global(1), 0, disabled(), fast_off),
        rewrite(probe_off(w, m, probe),
        rewrite(reads_number(m, At(owner, 0), 8, nonneg(35), tag),
        rewrite(reads_flags(m, At(owner, 0), 12, disabled(), flags),
        rewrite(reads_count(m, At(owner, 0), 0, nonneg(n), count),
        rewrite(nonterminal_input(n, live),
        rewrite(not_last_owner(n, live),
        rewrite(kernel_decrement(w, m, owner, n, count, decrement_admitted(n, live), fits),
        rewrite(nonterminal_result(n, live),
        rewrite(reads_flags(decremented(m, owner, n), Global(2), 0, disabled(), no_log), Refl()))))))))))


def actual_nonterminal_decref(w: World, m: Memory, owner: Nat, n: Nat,
                              atomic_on: Eq[cell(m, Global(3), 0), State(enabled())],
                              fast_off: Eq[cell(m, Global(1), 0), State(disabled())],
                              no_log: Eq[cell(m, Global(2), 0), State(disabled())],
                              probe: Eq[cell(m, Global(0), 0), Count(nonneg(0))],
                              tag: Eq[cell(m, At(owner, 0), 8), Count(nonneg(35))],
                              flags: Eq[cell(m, At(owner, 0), 12), State(disabled())],
                              count: Eq[cell(m, At(owner, 0), 0), Count(nonneg(n))],
                              live: Eq[nonneg(1) < nonneg(n), True],
                              fits: Eq[nonneg(n) <= nonneg(9223372036854775807), True]) -> Eq[
        py_decref(w, m, At(owner, 0)), Done(decremented(m, owner, n), Tt())]:
    return rewrite(reads_flags(m, Global(3), 0, enabled(), atomic_on),
        rewrite(reads_flags(m, Global(2), 0, disabled(), no_log),
        rewrite(reads_number(m, At(owner, 0), 8, nonneg(35), tag),
        rewrite(checked_drop_tail(w, m, owner, n, fast_off, no_log, probe, tag, flags, count, live, fits), Refl()))))


def actual_fast_gate(w: World, m: Memory,
                     atomic_on: Eq[cell(m, Global(3), 0), State(enabled())],
                     no_log: Eq[cell(m, Global(2), 0), State(disabled())],
                     debug_off: Eq[cell(m, Global(4), 0), State(disabled())]) -> Eq[
        gc0_owner_fast_path(w, m), Done(m, nonneg(1))]:
    return rewrite(reads_flags(m, Global(3), 0, enabled(), atomic_on),
        rewrite(reads_flags(m, Global(2), 0, disabled(), no_log),
        rewrite(reads_flags(m, Global(4), 0, disabled(), debug_off), Refl())))


def root_drop_result(w: World, m: Memory, root: Nat, offset: Nat, owner: Nat, n: Nat,
                     atomic_on: Eq[cell(m, Global(3), 0), State(enabled())],
                     fast_off: Eq[cell(m, Global(1), 0), State(disabled())],
                     no_log: Eq[cell(m, Global(2), 0), State(disabled())],
                     debug_off: Eq[cell(m, Global(4), 0), State(disabled())],
                     probe: Eq[cell(m, Global(0), 0), Count(nonneg(0))],
                     owned: Eq[cell(m, At(root, offset), 0), Link(At(owner, 0))],
                     tag: Eq[cell(m, At(owner, 0), 8), Count(nonneg(35))],
                     flags: Eq[cell(m, At(owner, 0), 12), State(disabled())],
                     count: Eq[cell(m, At(owner, 0), 0), Count(nonneg(n))],
                     away_count: Eq[same_ptr(At(owner, 0), At(root, offset)), False],
                     away_tag: Eq[same_ptr(At(owner, 8), At(root, offset)), False],
                     away_flags: Eq[same_ptr(At(owner, 12), At(root, offset)), False],
                     live: Eq[nonneg(1) < nonneg(n), True],
                     fits: Eq[nonneg(n) <= nonneg(9223372036854775807), True]) -> Eq[
        pcc_gc_store_root(w, m, At(root, offset), Null()), Done(dropped(m, root, offset, owner, n), Tt())]:
    after = cleared(m, root, offset)
    tag_after = trans(put_away(m, root, offset, Link(Null()), owner, 8, away_tag), tag)
    flags_after = trans(put_away(m, root, offset, Link(Null()), owner, 12, away_flags), flags)
    count_after = trans(put_away(m, root, offset, Link(Null()), owner, 0, away_count), count)
    return rewrite(actual_fast_gate(w, m, atomic_on, no_log, debug_off),
        rewrite(reads_ptr(m, At(root, offset), 0, At(owner, 0), owned),
        rewrite(stores_link(m, At(root, offset), At(owner, 0), Null(), owned),
        rewrite(reads_number(after, At(owner, 0), 8, nonneg(35), tag_after),
        rewrite(actual_nonterminal_decref(w, after, owner, n, atomic_on, fast_off,
            no_log, probe, tag_after, flags_after, count_after, live, fits), Refl())))))


# Consequences of the exact completed post-memory: one cleared root, one
# decrement, no mutation of the other root or immutable backing fields.
def dropped_root_is_null(m: Memory, root: Nat, offset: Nat, owner: Nat, n: Nat,
                         apart: Eq[same_ptr(At(root, offset), At(owner, 0)), False]) -> Eq[
        cell(dropped(m, root, offset, owner, n), At(root, offset), 0), Link(Null())]:
    return trans(put_away(cleared(m, root, offset), owner, 0,
                           Count(nonneg(n)-nonneg(1)), root, offset, apart),
                 put_here(m, root, offset, Link(Null())))


def count_after_drop(m: Memory, root: Nat, offset: Nat, owner: Nat, n: Nat) -> Eq[
        cell(dropped(m, root, offset, owner, n), At(owner, 0), 0), Count(nonneg(n)-nonneg(1))]:
    return put_here(cleared(m, root, offset), owner, 0, Count(nonneg(n)-nonneg(1)))


def untouched_by_drop(m: Memory, root: Nat, offset: Nat, owner: Nat, n: Nat,
                      other: Nat, other_offset: Nat,
                      away_root: Eq[same_ptr(At(other, other_offset), At(root, offset)), False],
                      away_count: Eq[same_ptr(At(other, other_offset), At(owner, 0)), False]) -> Eq[
        cell(dropped(m, root, offset, owner, n), At(other, other_offset), 0),
        cell(m, At(other, other_offset), 0)]:
    return trans(put_away(cleared(m, root, offset), owner, 0,
                           Count(nonneg(n)-nonneg(1)), other, other_offset, away_count),
                 put_away(m, root, offset, Link(Null()), other, other_offset, away_root))


def preserved_alias(m: Memory, root: Nat, offset: Nat, owner: Nat, n: Nat,
                    alias: Nat, alias_offset: Nat,
                    away_root: Eq[same_ptr(At(alias, alias_offset), At(root, offset)), False],
                    away_count: Eq[same_ptr(At(alias, alias_offset), At(owner, 0)), False],
                    owned: Eq[cell(m, At(alias, alias_offset), 0), Link(At(owner, 0))]) -> Eq[
        cell(dropped(m, root, offset, owner, n), At(alias, alias_offset), 0), Link(At(owner, 0))]:
    return trans(untouched_by_drop(m, root, offset, owner, n, alias, alias_offset, away_root, away_count), owned)


def owner_slots_after_drop(m: Memory, root: Nat, offset: Nat, owner: Nat, n: Nat,
                           alias: Nat, alias_offset: Nat,
                           root_apart: Eq[same_ptr(At(root, offset), At(owner, 0)), False],
                           away_root: Eq[same_ptr(At(alias, alias_offset), At(root, offset)), False],
                           away_count: Eq[same_ptr(At(alias, alias_offset), At(owner, 0)), False],
                           alias_owned: Eq[cell(m, At(alias, alias_offset), 0), Link(At(owner, 0))]) -> Eq[
        slot_count(cell(dropped(m, root, offset, owner, n), At(root, offset), 0),
                   cell(dropped(m, root, offset, owner, n), At(alias, alias_offset), 0), owner), 1]:
    return rewrite(dropped_root_is_null(m, root, offset, owner, n, root_apart),
        rewrite(preserved_alias(m, root, offset, owner, n, alias, alias_offset,
                away_root, away_count, alias_owned), rewrite(nat_eq_refl(owner), Refl())))


def preserved_descriptor(m: Memory, root: Nat, offset: Nat, owner: Nat, n: Nat, descriptor: Ptr,
                         present: Eq[cell(m, At(owner, 16), 0), Link(descriptor)],
                         away_root: Eq[same_ptr(At(owner, 16), At(root, offset)), False],
                         away_count: Eq[same_ptr(At(owner, 16), At(owner, 0)), False]) -> Eq[
        cell(dropped(m, root, offset, owner, n), At(owner, 16), 0), Link(descriptor)]:
    return trans(untouched_by_drop(m, root, offset, owner, n, owner, 16, away_root, away_count), present)


def preserved_repeat_count(m: Memory, root: Nat, offset: Nat, owner: Nat, n: Nat, repeats: Nat,
                           present: Eq[cell(m, At(owner, 24), 0), Count(nonneg(repeats))],
                           away_root: Eq[same_ptr(At(owner, 24), At(root, offset)), False],
                           away_count: Eq[same_ptr(At(owner, 24), At(owner, 0)), False]) -> Eq[
        cell(dropped(m, root, offset, owner, n), At(owner, 24), 0), Count(nonneg(repeats))]:
    return trans(untouched_by_drop(m, root, offset, owner, n, owner, 24, away_root, away_count), present)


# The completed two-root memory update agrees with the pre-existing abstract
# Release move, when the supplied heap counts include exactly these roots.
# The source theorem above is still conditional on the registered roster,
# rather than claiming a compiler generated that roster.
def owner_slots_before_drop(m: Memory, root: Nat, offset: Nat, owner: Nat,
                            alias: Nat, alias_offset: Nat,
                            owned: Eq[cell(m, At(root, offset), 0), Link(At(owner, 0))],
                            alias_owned: Eq[cell(m, At(alias, alias_offset), 0), Link(At(owner, 0))]) -> Eq[
        slot_count(cell(m, At(root, offset), 0), cell(m, At(alias, alias_offset), 0), owner), 2]:
    return rewrite(owned, rewrite(alias_owned, rewrite(nat_eq_refl(owner), Refl())))


def abstract_counts_match_drop(h: Heap, m: Memory, root: Nat, offset: Nat, owner: Nat,
                              sufficient: Eq[1 <= h.counts(owner), True]) -> Eq[
        cell(dropped(m, root, offset, owner, h.counts(owner)), At(owner, 0), 0),
        Count(nonneg(perform(h, Release(owner)).counts(owner))) ]:
    return rewrite(count_after_drop(m, root, offset, owner, h.counts(owner)),
        rewrite(sufficient, rewrite(nat_eq_refl(owner), Refl())))


def abstract_owners_match_drop(h: Heap, m: Memory, root: Nat, offset: Nat, owner: Nat, n: Nat,
                               alias: Nat, alias_offset: Nat, other: Nat,
                               root_apart: Eq[same_ptr(At(root, offset), At(owner, 0)), False],
                               away_root: Eq[same_ptr(At(alias, alias_offset), At(root, offset)), False],
                               away_count: Eq[same_ptr(At(alias, alias_offset), At(owner, 0)), False],
                               owned: Eq[cell(m, At(root, offset), 0), Link(At(owner, 0))],
                               alias_owned: Eq[cell(m, At(alias, alias_offset), 0), Link(At(owner, 0))],
                               matched: Eq[h.owners(owner), other + slot_count(
                                    cell(m, At(root, offset), 0), cell(m, At(alias, alias_offset), 0), owner)]) -> Eq[
        perform(h, Release(owner)).owners(owner), other + slot_count(
            cell(dropped(m, root, offset, owner, n), At(root, offset), 0),
            cell(dropped(m, root, offset, owner, n), At(alias, alias_offset), 0), owner)]:
    before = owner_slots_before_drop(m, root, offset, owner, alias, alias_offset, owned, alias_owned)
    after = owner_slots_after_drop(m, root, offset, owner, n, alias, alias_offset,
                                   root_apart, away_root, away_count, alias_owned)
    some: Eq[1 <= h.owners(owner), True] = linear(matched, before)
    return rewrite(nat_eq_refl(owner), linear(matched, before, after, monus_back(h.owners(owner), 1, some)))


# Deliberately exclude the terminal runtime branch. Its actual mark,
# deallocator/finalizer/weakref behavior is a different proof obligation.
def terminal_tail_unproved(w: World, m: Memory, owner: Nat,
                           fast_off: Eq[cell(m, Global(1), 0), State(disabled())],
                           probe: Eq[cell(m, Global(0), 0), Count(nonneg(0))],
                           tag: Eq[cell(m, At(owner, 0), 8), Count(nonneg(35))],
                           flags: Eq[cell(m, At(owner, 0), 12), State(disabled())],
                           count: Eq[cell(m, At(owner, 0), 0), Count(nonneg(1))]) -> Eq[
        py_decref_checked_tail(w, m, At(owner, 0)), Fault()]:
    return rewrite(reads_flags(m, Global(1), 0, disabled(), fast_off),
        rewrite(probe_off(w, m, probe),
        rewrite(reads_number(m, At(owner, 0), 8, nonneg(35), tag),
        rewrite(reads_flags(m, At(owner, 0), 12, disabled(), flags),
        rewrite(reads_count(m, At(owner, 0), 0, nonneg(1), count), Refl())))))


def debug_mode_unproved(w: World, m: Memory, root: Nat, offset: Nat,
                        atomic_on: Eq[cell(m, Global(3), 0), State(enabled())],
                        no_log: Eq[cell(m, Global(2), 0), State(disabled())],
                        debug_on: Eq[cell(m, Global(4), 0), State(enabled())]) -> Eq[
        pcc_gc_store_root(w, m, At(root, offset), Null()), Fault()]:
    return rewrite(reads_flags(m, Global(3), 0, enabled(), atomic_on),
        rewrite(reads_flags(m, Global(2), 0, disabled(), no_log),
        rewrite(reads_flags(m, Global(4), 0, enabled(), debug_on), Refl())))
