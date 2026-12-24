"""Completed copy of one live, described, base owner into a private root.

This checks the translated real py_incref, checked tail, pthread RMW and
root-store chain, not an assumed generic retain. The premise is a valid
registered source and empty destination, distinct from the object's header,
with stable no-log GC0 threaded settings, tag 35, zero object flags, and a
positive count whose increment fits signed i64. The relaxed atomic operation
is modeled by its old/new value under no competing mutation/observation.
Registration, scheduling, memory ordering, overflow behavior outside the
proved bound, address leases, other types and copying borrowed roots are
separate obligations. Null *slot arguments* are refused; a valid slot whose
value is null is different and is not a described-object success case.
"""
from __future__ import annotations
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collection import tally
from pcc.proof.collector_refinement import reads_count, reads_flags, reads_ptr, stores_count
from pcc.proof.described_copy_source import (
    pcc_refcount_incref, py_incref, py_incref_checked_tail,
    refcount_provenance_probe_enabled, relaxed_add_old, root_copy_described,
)
from pcc.proof.heap_safety import Acquire, Heap, perform
from pcc.proof.memory import (
    At, Count, Done, Fault, Global, Link, Memory, Null, Ptr, State, World, as_count,
    cell, load_number, put, same_ptr,
)
from pcc.proof.prelude import Eq, Refl, Tt, cong, sym, trans
from pcc.proof.root_transfer import disabled, enabled, put_away, put_here, slot_count, stores_link
from pcc.proof.runtime import Bool, Int, Nat, linear, nonneg, rewrite


def incremented(m: Memory, owner: Nat, n: Nat) -> Memory:
    return put(m, At(owner, 0), 0, Count(nonneg(n) + nonneg(1)))


def copied(m: Memory, destination: Ptr, owner: Nat, n: Nat) -> Memory:
    return put(incremented(m, owner, n), destination, 0, Link(At(owner, 0)))


def reads_number(m: Memory, p: Ptr, offset: Nat, n: Int, present: Eq[cell(m, p, offset), Count(n)]) -> Eq[load_number(m, p, offset), Done(m, n)]:
    return cong(lambda c: as_count(m, c), present)


def add_old_result(m: Memory, owner: Nat, n: Nat,
                   count: Eq[cell(m, At(owner, 0), 0), Count(nonneg(n))],
                   fits: Eq[nonneg(n) + nonneg(1) <= nonneg(9223372036854775807), True]) -> Eq[
                       relaxed_add_old(m, At(owner, 0), 1), Done(incremented(m, owner, n), nonneg(n))]:
    return rewrite(reads_count(m, At(owner, 0), 0, nonneg(n), count),
        rewrite(fits, rewrite(stores_count(m, At(owner, 0), 0, nonneg(n), nonneg(n)+nonneg(1), count), Refl())))


def kernel_increment(w: World, m: Memory, owner: Nat, n: Nat,
                     count: Eq[cell(m, At(owner, 0), 0), Count(nonneg(n))],
                     fits: Eq[nonneg(n) + nonneg(1) <= nonneg(9223372036854775807), True]) -> Eq[
                         pcc_refcount_incref(w, m, At(owner, 0)), Done(incremented(m, owner, n), nonneg(n)+nonneg(1))]:
    return rewrite(add_old_result(m, owner, n, count, fits), Refl())


def probe_off(w: World, m: Memory, probe: Eq[cell(m, Global(0), 0), Count(nonneg(0))]) -> Eq[
        refcount_provenance_probe_enabled(w, m), Done(m, nonneg(0))]:
    return rewrite(reads_number(m, Global(0), 0, nonneg(0), probe), Refl())


def checked_tail_result(w: World, m: Memory, owner: Nat, n: Nat,
                        fast_off: Eq[cell(m, Global(1), 0), State(disabled())],
                        no_log: Eq[cell(m, Global(2), 0), State(disabled())],
                        probe: Eq[cell(m, Global(0), 0), Count(nonneg(0))],
                        tag: Eq[cell(m, At(owner, 0), 8), Count(nonneg(35))],
                        flags: Eq[cell(m, At(owner, 0), 12), State(disabled())],
                        count: Eq[cell(m, At(owner, 0), 0), Count(nonneg(n))],
                        fits: Eq[nonneg(n) + nonneg(1) <= nonneg(9223372036854775807), True]) -> Eq[
                            py_incref_checked_tail(w, m, At(owner, 0)), Done(incremented(m, owner, n), Tt())]:
    return rewrite(reads_flags(m, Global(1), 0, disabled(), fast_off),
        rewrite(probe_off(w, m, probe),
        rewrite(reads_number(m, At(owner, 0), 8, nonneg(35), tag),
        rewrite(reads_flags(m, At(owner, 0), 12, disabled(), flags),
        rewrite(reads_count(m, At(owner, 0), 0, nonneg(n), count),
        rewrite(kernel_increment(w, m, owner, n, count, fits),
        rewrite(reads_flags(incremented(m, owner, n), Global(2), 0, disabled(), no_log), Refl())))))))


def described_incref(w: World, m: Memory, owner: Nat, n: Nat,
                     atomic_on: Eq[cell(m, Global(3), 0), State(enabled())],
                     fast_off: Eq[cell(m, Global(1), 0), State(disabled())],
                     no_log: Eq[cell(m, Global(2), 0), State(disabled())],
                     probe: Eq[cell(m, Global(0), 0), Count(nonneg(0))],
                     tag: Eq[cell(m, At(owner, 0), 8), Count(nonneg(35))],
                     flags: Eq[cell(m, At(owner, 0), 12), State(disabled())],
                     count: Eq[cell(m, At(owner, 0), 0), Count(nonneg(n))],
                     fits: Eq[nonneg(n) + nonneg(1) <= nonneg(9223372036854775807), True]) -> Eq[
                         py_incref(w, m, At(owner, 0)), Done(incremented(m, owner, n), Tt())]:
    return rewrite(reads_flags(m, Global(3), 0, enabled(), atomic_on),
        rewrite(reads_flags(m, Global(2), 0, disabled(), no_log),
        rewrite(reads_number(m, At(owner, 0), 8, nonneg(35), tag),
        rewrite(checked_tail_result(w, m, owner, n, fast_off, no_log, probe, tag, flags, count, fits), Refl()))))


def copy_result(w: World, m: Memory, db: Nat, do: Nat, sb: Nat, so: Nat, owner: Nat, n: Nat,
                separate: Eq[same_ptr(At(db, do), At(sb, so)), False],
                destination_not_header: Eq[same_ptr(At(db, do), At(owner, 0)), False],
                configured: Eq[cell(m, Global(4), 0), State(enabled())],
                atomic_on: Eq[cell(m, Global(3), 0), State(enabled())],
                fast_off: Eq[cell(m, Global(1), 0), State(disabled())],
                no_log: Eq[cell(m, Global(2), 0), State(disabled())],
                probe: Eq[cell(m, Global(0), 0), Count(nonneg(0))],
                tag: Eq[cell(m, At(owner, 0), 8), Count(nonneg(35))],
                flags: Eq[cell(m, At(owner, 0), 12), State(disabled())],
                count: Eq[cell(m, At(owner, 0), 0), Count(nonneg(n))],
                live_count: Eq[0<n, True],
                fits: Eq[nonneg(n) + nonneg(1) <= nonneg(9223372036854775807), True],
                empty_destination: Eq[cell(m, At(db, do), 0), Link(Null())],
                owns_source: Eq[cell(m, At(sb, so), 0), Link(At(owner, 0))]) -> Eq[
                    root_copy_described(w, m, At(db, do), At(sb, so), nonneg(0)), Done(copied(m, At(db, do), owner, n), nonneg(0))]:
    return rewrite(separate, rewrite(reads_flags(m, Global(4), 0, enabled(), configured),
        rewrite(reads_flags(m, Global(2), 0, disabled(), no_log),
        rewrite(reads_ptr(m, At(db, do), 0, Null(), empty_destination),
        rewrite(reads_ptr(m, At(sb, so), 0, At(owner, 0), owns_source),
        rewrite(described_incref(w, m, owner, n, atomic_on, fast_off, no_log, probe, tag, flags, count, fits),
        rewrite(stores_link(incremented(m, owner, n), At(db, do), Null(), At(owner, 0),
            trans(put_away(m, owner, 0, Count(nonneg(n)+nonneg(1)), db, do, destination_not_header), empty_destination)), Refl())))))))


def copy_null_destination(w: World, m: Memory, source: Ptr) -> Eq[root_copy_described(w, m, Null(), source, nonneg(0)), Done(m, nonneg(0)-nonneg(1))]:
    return Refl()


def copy_null_source(w: World, m: Memory, b: Nat, o: Nat) -> Eq[root_copy_described(w, m, At(b, o), Null(), nonneg(0)), Done(m, nonneg(0)-nonneg(1))]:
    return Refl()


def copy_self(w: World, m: Memory, b: Nat, o: Nat) -> Eq[root_copy_described(w, m, At(b, o), At(b, o), nonneg(0)), Done(m, nonneg(0)-nonneg(1))]:
    return rewrite(nat_eq_refl(o), rewrite(nat_eq_refl(b), Refl()))


def copy_occupied(w: World, m: Memory, db: Nat, do: Nat, sb: Nat, so: Nat, old: Nat,
                  separate: Eq[same_ptr(At(db, do), At(sb, so)), False],
                  configured: Eq[cell(m, Global(4), 0), State(enabled())],
                  no_log: Eq[cell(m, Global(2), 0), State(disabled())],
                  occupied: Eq[cell(m, At(db, do), 0), Link(At(old, 0))]) -> Eq[
                      root_copy_described(w, m, At(db, do), At(sb, so), nonneg(0)), Done(m, nonneg(0)-nonneg(4))]:
    return rewrite(separate, rewrite(reads_flags(m, Global(4), 0, enabled(), configured),
        rewrite(reads_flags(m, Global(2), 0, disabled(), no_log), rewrite(reads_ptr(m, At(db, do), 0, At(old, 0), occupied), Refl()))))


def new_destination(m: Memory, db: Nat, do: Nat, owner: Nat, n: Nat) -> Eq[cell(copied(m, At(db, do), owner, n), At(db, do), 0), Link(At(owner, 0))]:
    return put_here(incremented(m, owner, n), db, do, Link(At(owner, 0)))


def unchanged_source(m: Memory, db: Nat, do: Nat, sb: Nat, so: Nat, owner: Nat, n: Nat,
                     source_not_destination: Eq[same_ptr(At(sb, so), At(db, do)), False],
                     source_not_header: Eq[same_ptr(At(sb, so), At(owner, 0)), False]) -> Eq[
                         cell(copied(m, At(db, do), owner, n), At(sb, so), 0), cell(m, At(sb, so), 0)]:
    return trans(put_away(incremented(m, owner, n), db, do, Link(At(owner, 0)), sb, so, source_not_destination),
                 put_away(m, owner, 0, Count(nonneg(n)+nonneg(1)), sb, so, source_not_header))


def count_after(m: Memory, db: Nat, do: Nat, owner: Nat, n: Nat,
                header_not_destination: Eq[same_ptr(At(owner, 0), At(db, do)), False]) -> Eq[
                    cell(copied(m, At(db, do), owner, n), At(owner, 0), 0), Count(nonneg(n)+nonneg(1))]:
    return trans(put_away(incremented(m, owner, n), db, do, Link(At(owner, 0)), owner, 0, header_not_destination),
                 put_here(m, owner, 0, Count(nonneg(n)+nonneg(1))))


# Completed copy implements exactly one abstract Acquire: the two owning slot
# names add one counted owner, and the same object's header increments once.
def slots_acquired(m: Memory, db: Nat, do: Nat, sb: Nat, so: Nat, owner: Nat, n: Nat, x: Nat,
                   source_not_destination: Eq[same_ptr(At(sb, so), At(db, do)), False],
                   source_not_header: Eq[same_ptr(At(sb, so), At(owner, 0)), False],
                   empty_destination: Eq[cell(m, At(db, do), 0), Link(Null())],
                   owns_source: Eq[cell(m, At(sb, so), 0), Link(At(owner, 0))]) -> Eq[
                       slot_count(cell(copied(m, At(db, do), owner, n), At(db, do), 0),
                                  cell(copied(m, At(db, do), owner, n), At(sb, so), 0), x),
                       tally(owner == x, slot_count(cell(m, At(db, do), 0), cell(m, At(sb, so), 0), x))]:
    return rewrite(new_destination(m, db, do, owner, n),
        rewrite(unchanged_source(m, db, do, sb, so, owner, n, source_not_destination, source_not_header),
        rewrite(empty_destination, rewrite(owns_source, Refl()))))


def tally_other(hit: Bool, other: Nat, count: Nat) -> Eq[tally(hit, other+count), other+tally(hit, count)]:
    match hit:
        case True:
            return linear()
        case False:
            return Refl()


def abstract_owners_acquired(h: Heap, m: Memory, db: Nat, do: Nat, sb: Nat, so: Nat, owner: Nat, n: Nat, x: Nat, other: Nat,
                             source_not_destination: Eq[same_ptr(At(sb, so), At(db, do)), False],
                             source_not_header: Eq[same_ptr(At(sb, so), At(owner, 0)), False],
                             empty_destination: Eq[cell(m, At(db, do), 0), Link(Null())],
                             owns_source: Eq[cell(m, At(sb, so), 0), Link(At(owner, 0))],
                             matches_heap: Eq[h.owners(x), other+slot_count(cell(m, At(db, do), 0), cell(m, At(sb, so), 0), x)]) -> Eq[
                                 perform(h, Acquire(owner)).owners(x), other+slot_count(cell(copied(m, At(db, do), owner, n), At(db, do), 0),
                                 cell(copied(m, At(db, do), owner, n), At(sb, so), 0), x)]:
    return trans(cong(lambda count: tally(owner == x, count), matches_heap),
        trans(tally_other(owner == x, other, slot_count(cell(m, At(db, do), 0), cell(m, At(sb, so), 0), x)),
        cong(lambda count: other+count, sym(slots_acquired(m, db, do, sb, so, owner, n, x,
            source_not_destination, source_not_header, empty_destination, owns_source)))))


def abstract_count_increment(h: Heap, owner: Nat, n: Nat, matches_heap: Eq[n, h.counts(owner)]) -> Eq[
        nonneg(n)+nonneg(1), nonneg(perform(h, Acquire(owner)).counts(owner))]:
    return rewrite(nat_eq_refl(owner), rewrite(matches_heap, Refl()))


def abstract_header_acquired(h: Heap, m: Memory, db: Nat, do: Nat, owner: Nat, n: Nat,
                             header_not_destination: Eq[same_ptr(At(owner, 0), At(db, do)), False],
                             matches_heap: Eq[n, h.counts(owner)]) -> Eq[
                                 cell(copied(m, At(db, do), owner, n), At(owner, 0), 0), Count(nonneg(perform(h, Acquire(owner)).counts(owner)))]:
    return trans(count_after(m, db, do, owner, n, header_not_destination), cong(lambda count: Count(count), abstract_count_increment(h, owner, n, matches_heap)))
