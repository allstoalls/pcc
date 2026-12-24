"""Source-bound postconditions of the nonmoving private-root move.

The expression is generated over PCC's existing Memory operations. Registered
valid private slots, stable config/log words, and no concurrent observation
of the intermediate stores are premises. The completed operation is proved;
compiler polls, registry visitation, raw-address leases, and copy success are
outside this proof. Same-root identity and occupied destination failures
leave the entire memory unchanged.
"""
from __future__ import annotations
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collector_refinement import reads_flags, reads_ptr, stored
from pcc.proof.candidate_revalidation import retain
from pcc.proof.collection import tally
from pcc.proof.heap_safety import Heap
from pcc.proof.root_slots import current_root
from pcc.proof.memory import (
    At, Bits, Cell, Count, Done, Fault, Flags, Global, Link, Memory, Null,
    Ptr, State, World, cell, put, same_ptr, store,
)
from pcc.proof.prelude import Eq, Refl, Tt, Unit, cong, decided, sym, trans
from pcc.proof.runtime import Bool, Nat, impossible, nonneg, rewrite
from pcc.proof.root_transfer_source import root_copy_failure, root_move_fast


def enabled() -> Flags:
    return Bits(True, False, False, False, False, False, False)


def disabled() -> Flags:
    return Bits(False, False, False, False, False, False, False)


def stores_link(m: Memory, p: Ptr, before: Ptr, after: Ptr,
                present: Eq[cell(m, p, 0), Link(before)]) -> Eq[store(m, p, 0, Link(after)), Done(put(m, p, 0, Link(after)), Tt())]:
    return cong(lambda c: stored(m, p, 0, Link(after), c), present)


def moved(m: Memory, destination: Ptr, source: Ptr, value: Ptr) -> Memory:
    return put(put(m, destination, 0, Link(value)), source, 0, Link(Null()))


def put_here(m: Memory, b: Nat, o: Nat, new: Cell) -> Eq[cell(put(m, At(b, o), 0, new), At(b, o), 0), new]:
    return rewrite(nat_eq_refl(o), rewrite(nat_eq_refl(b), Refl()))


def other_cell(offset: Bool, block: Bool, new: Cell, old: Cell, separate: Eq[offset and block, False]) -> Eq[(new if block else old) if offset else old, old]:
    match offset, block:
        case (True, True):
            return impossible(separate)
        case (True, False):
            return Refl()
        case (False, _):
            return Refl()


def put_away(m: Memory, b: Nat, o: Nat, new: Cell, other_b: Nat, other_o: Nat,
             separate: Eq[same_ptr(At(other_b, other_o), At(b, o)), False]) -> Eq[cell(put(m, At(b, o), 0, new), At(other_b, other_o), 0), cell(m, At(other_b, other_o), 0)]:
    return other_cell(other_o == o, other_b == b, new, cell(m, At(other_b, other_o), 0), separate)


def move_result(w: World, m: Memory, db: Nat, do: Nat, sb: Nat, so: Nat, owner: Nat,
                forward: Eq[same_ptr(At(db, do), At(sb, so)), False],
                backward: Eq[same_ptr(At(sb, so), At(db, do)), False],
                configured: Eq[cell(m, Global(0), 0), State(enabled())],
                no_log: Eq[cell(m, Global(1), 0), State(disabled())],
                empty_destination: Eq[cell(m, At(db, do), 0), Link(Null())],
                owns_source: Eq[cell(m, At(sb, so), 0), Link(At(owner, 0))]) -> Eq[
                    root_move_fast(w, m, At(db, do), At(sb, so)),
                    Done(moved(m, At(db, do), At(sb, so), At(owner, 0)), nonneg(0))]:
    return rewrite(forward, rewrite(reads_flags(m, Global(0), 0, enabled(), configured),
        rewrite(reads_flags(m, Global(1), 0, disabled(), no_log),
        rewrite(reads_ptr(m, At(db, do), 0, Null(), empty_destination),
        rewrite(reads_ptr(m, At(sb, so), 0, At(owner, 0), owns_source),
        rewrite(stores_link(m, At(db, do), Null(), At(owner, 0), empty_destination),
        rewrite(stores_link(put(m, At(db, do), 0, Link(At(owner, 0))), At(sb, so), At(owner, 0), Null(),
            trans(put_away(m, db, do, Link(At(owner, 0)), sb, so, backward), owns_source)), Refl())))))))


def published(m: Memory, db: Nat, do: Nat, sb: Nat, so: Nat, owner: Nat,
              separate: Eq[same_ptr(At(db, do), At(sb, so)), False]) -> Eq[
                  cell(moved(m, At(db, do), At(sb, so), At(owner, 0)), At(db, do), 0), Link(At(owner, 0))]:
    return trans(put_away(put(m, At(db, do), 0, Link(At(owner, 0))), sb, so, Link(Null()), db, do, separate),
                 put_here(m, db, do, Link(At(owner, 0))))


def cleared_source(m: Memory, db: Nat, do: Nat, sb: Nat, so: Nat, owner: Nat) -> Eq[
        cell(moved(m, At(db, do), At(sb, so), At(owner, 0)), At(sb, so), 0), Link(Null())]:
    return put_here(put(m, At(db, do), 0, Link(At(owner, 0))), sb, so, Link(Null()))


def unchanged_header(m: Memory, db: Nat, do: Nat, sb: Nat, so: Nat, owner: Nat,
                     apart_from_destination: Eq[same_ptr(At(owner, 0), At(db, do)), False],
                     apart_from_source: Eq[same_ptr(At(owner, 0), At(sb, so)), False]) -> Eq[
                         cell(moved(m, At(db, do), At(sb, so), At(owner, 0)), At(owner, 0), 0), cell(m, At(owner, 0), 0)]:
    return trans(put_away(put(m, At(db, do), 0, Link(At(owner, 0))), sb, so, Link(Null()), owner, 0, apart_from_source),
                 put_away(m, db, do, Link(At(owner, 0)), owner, 0, apart_from_destination))


def move_occupied(w: World, m: Memory, db: Nat, do: Nat, sb: Nat, so: Nat, old: Nat,
                  separate: Eq[same_ptr(At(db, do), At(sb, so)), False],
                  configured: Eq[cell(m, Global(0), 0), State(enabled())], no_log: Eq[cell(m, Global(1), 0), State(disabled())],
                  occupied: Eq[cell(m, At(db, do), 0), Link(At(old, 0))]) -> Eq[
                      root_move_fast(w, m, At(db, do), At(sb, so)), Done(m, nonneg(0) - nonneg(4))]:
    return rewrite(separate, rewrite(reads_flags(m, Global(0), 0, enabled(), configured),
        rewrite(reads_flags(m, Global(1), 0, disabled(), no_log), rewrite(reads_ptr(m, At(db, do), 0, At(old, 0), occupied), Refl()))))


def move_same(w: World, m: Memory, b: Nat, o: Nat) -> Eq[root_move_fast(w, m, At(b, o), At(b, o)), Done(m, nonneg(0) - nonneg(1))]:
    return rewrite(nat_eq_refl(o), rewrite(nat_eq_refl(b), Refl()))


def move_null(w: World, m: Memory, source: Ptr) -> Eq[root_move_fast(w, m, Null(), source), Done(m, nonneg(0) - nonneg(1))]:
    return Refl()


def move_null_source(w: World, m: Memory, b: Nat, o: Nat) -> Eq[root_move_fast(w, m, At(b, o), Null()), Done(m, nonneg(0) - nonneg(1))]:
    return Refl()


def move_unconfigured_unproved(w: World, m: Memory, db: Nat, do: Nat, sb: Nat, so: Nat,
                             separate: Eq[same_ptr(At(db, do), At(sb, so)), False],
                             not_configured: Eq[cell(m, Global(0), 0), State(disabled())]) -> Eq[
                                 root_move_fast(w, m, At(db, do), At(sb, so)), Fault()]:
    return rewrite(separate, rewrite(reads_flags(m, Global(0), 0, disabled(), not_configured), Refl()))


def copy_occupied(w: World, m: Memory, db: Nat, do: Nat, sb: Nat, so: Nat, old: Nat,
                  separate: Eq[same_ptr(At(db, do), At(sb, so)), False],
                  configured: Eq[cell(m, Global(0), 0), State(enabled())], no_log: Eq[cell(m, Global(1), 0), State(disabled())],
                  occupied: Eq[cell(m, At(db, do), 0), Link(At(old, 0))]) -> Eq[
                      root_copy_failure(w, m, At(db, do), At(sb, so), nonneg(0)), Done(m, nonneg(0) - nonneg(4))]:
    return rewrite(separate, rewrite(reads_flags(m, Global(0), 0, enabled(), configured),
        rewrite(reads_flags(m, Global(1), 0, disabled(), no_log), rewrite(reads_ptr(m, At(db, do), 0, At(old, 0), occupied), Refl()))))


def copy_invalid_borrow(w: World, m: Memory, db: Nat, do: Nat, sb: Nat, so: Nat,
                        separate: Eq[same_ptr(At(db, do), At(sb, so)), False]) -> Eq[
                            root_copy_failure(w, m, At(db, do), At(sb, so), nonneg(2)), Done(m, nonneg(0) - nonneg(1))]:
    return rewrite(separate, Refl())


def copy_empty_unproved(w: World, m: Memory, db: Nat, do: Nat, sb: Nat, so: Nat,
                        separate: Eq[same_ptr(At(db, do), At(sb, so)), False],
                        configured: Eq[cell(m, Global(0), 0), State(enabled())], no_log: Eq[cell(m, Global(1), 0), State(disabled())],
                        empty_destination: Eq[cell(m, At(db, do), 0), Link(Null())]) -> Eq[
                            root_copy_failure(w, m, At(db, do), At(sb, so), nonneg(0)), Fault()]:
    return rewrite(separate, rewrite(reads_flags(m, Global(0), 0, enabled(), configured),
        rewrite(reads_flags(m, Global(1), 0, disabled(), no_log), rewrite(reads_ptr(m, At(db, do), 0, Null(), empty_destination), Refl()))))


# Relate the exact post-memory to the existing counted-owner model.
# The other counted owners are unchanged by a private two-slot handoff.
def names_base(c: Cell, x: Nat) -> Bool:
    match c:
        case Link(p):
            return same_ptr(p, At(x, 0))
        case _:
            return False


def slot_count(first: Cell, second: Cell, x: Nat) -> Nat:
    return tally(names_base(first, x), tally(names_base(second, x), 0))


def swapped_count(owner: Nat, x: Nat) -> Eq[slot_count(Link(At(owner, 0)), Link(Null()), x), slot_count(Link(Null()), Link(At(owner, 0)), x)]:
    return decided(owner == x, lambda yes: rewrite(yes, Refl()), lambda no: rewrite(no, Refl()))


def conserved_slots(m: Memory, db: Nat, do: Nat, sb: Nat, so: Nat, owner: Nat, x: Nat,
                    separate: Eq[same_ptr(At(db, do), At(sb, so)), False],
                    empty_destination: Eq[cell(m, At(db, do), 0), Link(Null())],
                    owns_source: Eq[cell(m, At(sb, so), 0), Link(At(owner, 0))]) -> Eq[
                        slot_count(cell(moved(m, At(db, do), At(sb, so), At(owner, 0)), At(db, do), 0),
                                   cell(moved(m, At(db, do), At(sb, so), At(owner, 0)), At(sb, so), 0), x),
                        slot_count(cell(m, At(db, do), 0), cell(m, At(sb, so), 0), x)]:
    return rewrite(published(m, db, do, sb, so, owner, separate),
        rewrite(cleared_source(m, db, do, sb, so, owner),
        rewrite(empty_destination, rewrite(owns_source, swapped_count(owner, x)))))


def abstract_owners_preserved(h: Heap, m: Memory, db: Nat, do: Nat, sb: Nat, so: Nat, owner: Nat, x: Nat, other: Nat,
                              separate: Eq[same_ptr(At(db, do), At(sb, so)), False],
                              empty_destination: Eq[cell(m, At(db, do), 0), Link(Null())],
                              owns_source: Eq[cell(m, At(sb, so), 0), Link(At(owner, 0))],
                              matches_heap: Eq[h.owners(x), other + slot_count(cell(m, At(db, do), 0), cell(m, At(sb, so), 0), x)]) -> Eq[
                                  h.owners(x), other + slot_count(cell(moved(m, At(db, do), At(sb, so), At(owner, 0)), At(db, do), 0),
                                  cell(moved(m, At(db, do), At(sb, so), At(owner, 0)), At(sb, so), 0), x)]:
    return trans(matches_heap, cong(lambda count: other + count,
        sym(conserved_slots(m, db, do, sb, so, owner, x, separate, empty_destination, owns_source))))


def abstract_count_preserved(h: Heap, m: Memory, db: Nat, do: Nat, sb: Nat, so: Nat, owner: Nat,
                             apart_from_destination: Eq[same_ptr(At(owner, 0), At(db, do)), False],
                             apart_from_source: Eq[same_ptr(At(owner, 0), At(sb, so)), False],
                             matches_heap: Eq[cell(m, At(owner, 0), 0), Count(nonneg(h.counts(owner)))]) -> Eq[
                                 cell(moved(m, At(db, do), At(sb, so), At(owner, 0)), At(owner, 0), 0), Count(nonneg(h.counts(owner)))]:
    return trans(unchanged_header(m, db, do, sb, so, owner, apart_from_destination, apart_from_source), matches_heap)


def published_root_kept(m: Memory, db: Nat, do: Nat, sb: Nat, so: Nat, owner: Nat, selected: Bool,
                        total: Nat, internal: Nat, held: Bool, finalized: Bool,
                        separate: Eq[same_ptr(At(db, do), At(sb, so)), False]) -> Eq[
                            retain(selected, total, internal, held,
                                names_base(cell(moved(m, At(db, do), At(sb, so), At(owner, 0)), At(db, do), 0), owner), finalized), True]:
    # Once the registered-root snapshot represents this published name, the
    # existing root_slots retention theorem applies. Registry traversal and
    # stop publication themselves are still outside the correspondence.
    return current_root(selected, total, internal, held, finalized,
        names_base(cell(moved(m, At(db, do), At(sb, so), At(owner, 0)), At(db, do), 0), owner),
        rewrite(published(m, db, do, sb, so, owner, separate), nat_eq_refl(owner)))
