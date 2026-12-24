"""Actual described construction/registration caller publication order.

External calls' results are premises, including the allocator's private
origin/reservation and publish result, initialized private descriptor
metadata, raw-index insertion status and graph-lock/no-park semantics.
Existing descriptor proofs cover validation/binding, not allocator or index
internals. Output is a valid pre-registered exclusive root; no concurrent
observation of private construction or mutation of this slot is modeled.
The ordered caller effects are source-derived. We prove when the initial
count/header is written, when the root changes, and which failures never
publish it. Halt denotes the fail-stop abort contract. It is not success.
"""
from __future__ import annotations
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.described_publication_events import (
    Trace, Continue, Returned, Halt, Step, then, Safepoint, NoteAllocation, FixBackend,
    AllocatePrivate, EnterNoPark, ExitNoPark, ZeroPrivate, BindPrivate, HeaderWord,
    CellPublication, RootWrite, FreePrivate, RawRegistration, DebugRoot, TrackRoot,
    GraphLock, GraphUnlock, InsertKey, ReclaimRetired, root_after, header_count_after,
)
from pcc.proof.described_publication_source import constructor_trace, raw_registration_trace, raw_registration_memory
from pcc.proof.memory import At, Count, Done, Link, Memory, Null, Ptr, Tagged, World, cell, put, same_ptr
from pcc.proof.prelude import Eq, Refl, trans
from pcc.proof.collector_refinement import reads_ptr
from pcc.proof.root_transfer import put_away, stores_link
from pcc.proof.runtime import Bool, Int, Nat, nonneg, rewrite


def start(size: Int, obj: Ptr, frozen: Bool, rest: Trace) -> Trace:
    return Step(Safepoint(), Step(NoteAllocation(size), then(Step(FixBackend(), Continue()) if not frozen else Continue(), Step(AllocatePrivate(size, obj), rest))))


def bound(obj: Ptr, size: Int, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, status: Int, rest: Trace) -> Trace:
    return Step(ZeroPrivate(obj, size), Step(BindPrivate(obj, size, descriptor, descriptor_bytes, repeats, status), rest))


def header(obj: Ptr, published: Int, rest: Trace) -> Trace:
    return Step(HeaderWord(obj, 0, 8, nonneg(1)), Step(HeaderWord(obj, 8, 4, nonneg(35)), Step(HeaderWord(obj, 12, 4, nonneg(0)), Step(CellPublication(obj, published), rest))))


def finish(output: Ptr, size: Int, refs: Int, debug: Bool) -> Trace:
    return then(Step(DebugRoot(output, size), Continue()) if debug else Continue(), then(Step(TrackRoot(output), Continue()) if nonneg(0) < refs else Continue(), Returned(nonneg(1))))


def small_success(output: Ptr, obj: Ptr, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int, refs: Int, frozen: Bool, debug: Bool) -> Trace:
    return start(size, obj, frozen, Step(EnterNoPark(), bound(obj, size, descriptor, descriptor_bytes, repeats, nonneg(1),
        header(obj, nonneg(1), Step(RootWrite(output, obj), Step(ExitNoPark(), finish(output, size, refs, debug)))))))


def small_success_order(root: Nat, offset: Nat, owner: Nat, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int, small_class: Int, refs: Int, frozen: Bool, debug: Bool,
                        enough: Eq[size < nonneg(32), False], valid_refs: Eq[refs < nonneg(0), False], small: Eq[small_class == nonneg(0), False]) -> Eq[
                            constructor_trace(At(root, offset), True, descriptor, descriptor_bytes, repeats, size, small_class, refs, frozen, At(owner, 0), nonneg(1), nonneg(1), nonneg(0), debug),
                            small_success(At(root, offset), At(owner, 0), descriptor, descriptor_bytes, repeats, size, refs, frozen, debug)]:
    return rewrite(enough, rewrite(valid_refs, rewrite(small, Refl())))


def raw_success(output: Ptr, obj: Ptr, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int, refs: Int, frozen: Bool, debug: Bool) -> Trace:
    return start(size, obj, frozen, bound(obj, size, descriptor, descriptor_bytes, repeats, nonneg(1),
        header(obj, nonneg(0), Step(RawRegistration(obj, output, nonneg(1)), finish(output, size, refs, debug)))))


def raw_success_order(root: Nat, offset: Nat, owner: Nat, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int, refs: Int, frozen: Bool, debug: Bool,
                      enough: Eq[size < nonneg(32), False], valid_refs: Eq[refs < nonneg(0), False]) -> Eq[
                          constructor_trace(At(root, offset), True, descriptor, descriptor_bytes, repeats, size, nonneg(0), refs, frozen, At(owner, 0), nonneg(1), nonneg(0), nonneg(1), debug),
                          raw_success(At(root, offset), At(owner, 0), descriptor, descriptor_bytes, repeats, size, refs, frozen, debug)]:
    return rewrite(enough, rewrite(valid_refs, Refl()))


def occupied_constructor(root: Nat, offset: Nat, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int, small_class: Int, refs: Int, frozen: Bool, obj: Ptr, initialized: Int, published: Int, registered: Int, debug: Bool) -> Eq[
        constructor_trace(At(root, offset), False, descriptor, descriptor_bytes, repeats, size, small_class, refs, frozen, obj, initialized, published, registered, debug), Returned(nonneg(0))]:
    return Refl()


def insufficient_extent(root: Nat, offset: Nat, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int, small_class: Int, refs: Int, frozen: Bool, obj: Ptr, initialized: Int, published: Int, registered: Int, debug: Bool,
                        bad: Eq[size < nonneg(32), True]) -> Eq[
                            constructor_trace(At(root, offset), True, descriptor, descriptor_bytes, repeats, size, small_class, refs, frozen, obj, initialized, published, registered, debug), Returned(nonneg(0))]:
    return rewrite(bad, Refl())


def invalid_slots(root: Nat, offset: Nat, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int, small_class: Int, refs: Int, frozen: Bool, obj: Ptr, initialized: Int, published: Int, registered: Int, debug: Bool,
                  enough: Eq[size < nonneg(32), False], bad: Eq[refs < nonneg(0), True]) -> Eq[
                      constructor_trace(At(root, offset), True, descriptor, descriptor_bytes, repeats, size, small_class, refs, frozen, obj, initialized, published, registered, debug), Returned(nonneg(0))]:
    return rewrite(enough, rewrite(bad, Refl()))


def allocation_null(root: Nat, offset: Nat, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int, small_class: Int, refs: Int, frozen: Bool, initialized: Int, published: Int, registered: Int, debug: Bool,
                    enough: Eq[size < nonneg(32), False], valid_refs: Eq[refs < nonneg(0), False]) -> Eq[
                        constructor_trace(At(root, offset), True, descriptor, descriptor_bytes, repeats, size, small_class, refs, frozen, Null(), initialized, published, registered, debug), start(size, Null(), frozen, Returned(nonneg(0)))]:
    return rewrite(enough, rewrite(valid_refs, Refl()))


def small_init_failure(root: Nat, offset: Nat, owner: Nat, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int, small_class: Int, refs: Int, frozen: Bool, published: Int, registered: Int, debug: Bool,
                       enough: Eq[size < nonneg(32), False], valid_refs: Eq[refs < nonneg(0), False], small: Eq[small_class == nonneg(0), False]) -> Eq[
                           constructor_trace(At(root, offset), True, descriptor, descriptor_bytes, repeats, size, small_class, refs, frozen, At(owner, 0), nonneg(0), published, registered, debug),
                           start(size, At(owner, 0), frozen, Step(EnterNoPark(), bound(At(owner, 0), size, descriptor, descriptor_bytes, repeats, nonneg(0), Step(ExitNoPark(), Step(FreePrivate(At(owner, 0)), Returned(nonneg(0)))))))]:
    return rewrite(enough, rewrite(valid_refs, rewrite(small, Refl())))


def raw_init_failure(root: Nat, offset: Nat, owner: Nat, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int, refs: Int, frozen: Bool, published: Int, registered: Int, debug: Bool,
                     enough: Eq[size < nonneg(32), False], valid_refs: Eq[refs < nonneg(0), False]) -> Eq[
                         constructor_trace(At(root, offset), True, descriptor, descriptor_bytes, repeats, size, nonneg(0), refs, frozen, At(owner, 0), nonneg(0), published, registered, debug),
                         start(size, At(owner, 0), frozen, bound(At(owner, 0), size, descriptor, descriptor_bytes, repeats, nonneg(0), Step(FreePrivate(At(owner, 0)), Returned(nonneg(0)))))]:
    return rewrite(enough, rewrite(valid_refs, Refl()))


def small_not_cell(root: Nat, offset: Nat, owner: Nat, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int, small_class: Int, refs: Int, frozen: Bool, debug: Bool,
                   enough: Eq[size < nonneg(32), False], valid_refs: Eq[refs < nonneg(0), False], small: Eq[small_class == nonneg(0), False]) -> Eq[
                       constructor_trace(At(root, offset), True, descriptor, descriptor_bytes, repeats, size, small_class, refs, frozen, At(owner, 0), nonneg(1), nonneg(0), nonneg(0), debug),
                       start(size, At(owner, 0), frozen, Step(EnterNoPark(), bound(At(owner, 0), size, descriptor, descriptor_bytes, repeats, nonneg(1), header(At(owner, 0), nonneg(0), Step(ExitNoPark(), Step(FreePrivate(At(owner, 0)), Returned(nonneg(0))))))))]:
    return rewrite(enough, rewrite(valid_refs, rewrite(small, Refl())))


def small_bad_publish_halts(root: Nat, offset: Nat, owner: Nat, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int, small_class: Int, refs: Int, frozen: Bool, debug: Bool,
                             enough: Eq[size < nonneg(32), False], valid_refs: Eq[refs < nonneg(0), False], small: Eq[small_class == nonneg(0), False]) -> Eq[
                                 constructor_trace(At(root, offset), True, descriptor, descriptor_bytes, repeats, size, small_class, refs, frozen, At(owner, 0), nonneg(1), nonneg(0)-nonneg(1), nonneg(0), debug),
                                 start(size, At(owner, 0), frozen, Step(EnterNoPark(), bound(At(owner, 0), size, descriptor, descriptor_bytes, repeats, nonneg(1), header(At(owner, 0), nonneg(0)-nonneg(1), Halt()))))]:
    return rewrite(enough, rewrite(valid_refs, rewrite(small, Refl())))


def raw_insert_failure(root: Nat, offset: Nat, owner: Nat, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int, refs: Int, frozen: Bool, debug: Bool,
                       enough: Eq[size < nonneg(32), False], valid_refs: Eq[refs < nonneg(0), False]) -> Eq[
                           constructor_trace(At(root, offset), True, descriptor, descriptor_bytes, repeats, size, nonneg(0), refs, frozen, At(owner, 0), nonneg(1), nonneg(0), nonneg(0)-nonneg(1), debug),
                           start(size, At(owner, 0), frozen, bound(At(owner, 0), size, descriptor, descriptor_bytes, repeats, nonneg(1), header(At(owner, 0), nonneg(0), Step(RawRegistration(At(owner, 0), At(root, offset), nonneg(0)-nonneg(1)), Step(FreePrivate(At(owner, 0)), Returned(nonneg(0)))))))]:
    return rewrite(enough, rewrite(valid_refs, Refl()))


def raw_duplicate_halts(root: Nat, offset: Nat, owner: Nat, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int, refs: Int, frozen: Bool, debug: Bool,
                        enough: Eq[size < nonneg(32), False], valid_refs: Eq[refs < nonneg(0), False]) -> Eq[
                            constructor_trace(At(root, offset), True, descriptor, descriptor_bytes, repeats, size, nonneg(0), refs, frozen, At(owner, 0), nonneg(1), nonneg(0), nonneg(0), debug),
                            start(size, At(owner, 0), frozen, bound(At(owner, 0), size, descriptor, descriptor_bytes, repeats, nonneg(1), header(At(owner, 0), nonneg(0), Step(RawRegistration(At(owner, 0), At(root, offset), nonneg(0)), Halt()))))]:
    return rewrite(enough, rewrite(valid_refs, Refl()))


# The actual raw helper, under the valid exclusive registered slot and
# index-operation contract. The caller's transfer is before unlock may park.
def raw_registered(root: Nat, offset: Nat, owner: Nat) -> Eq[
        raw_registration_trace(At(owner, 0), At(root, offset), True, nonneg(1)),
        Step(GraphLock(2), Step(InsertKey(At(owner, 0), nonneg(1)), Step(RootWrite(At(root, offset), At(owner, 0)), Step(GraphUnlock(), Step(ReclaimRetired(), Returned(nonneg(1)))))))]:
    return Refl()


def raw_occupied(root: Nat, offset: Nat, owner: Nat, result: Int) -> Eq[
        raw_registration_trace(At(owner, 0), At(root, offset), False, result), Step(GraphLock(2), Step(GraphUnlock(), Returned(nonneg(0)-nonneg(1))))]:
    return Refl()


def raw_refused(root: Nat, offset: Nat, owner: Nat) -> Eq[
        raw_registration_trace(At(owner, 0), At(root, offset), True, nonneg(0)-nonneg(1)), Step(GraphLock(2), Step(InsertKey(At(owner, 0), nonneg(0)-nonneg(1)), Step(GraphUnlock(), Returned(nonneg(0)-nonneg(1)))))]:
    return Refl()


def raw_duplicate(root: Nat, offset: Nat, owner: Nat) -> Eq[
        raw_registration_trace(At(owner, 0), At(root, offset), True, nonneg(0)), Step(GraphLock(2), Step(InsertKey(At(owner, 0), nonneg(0)), Step(GraphUnlock(), Returned(nonneg(0)))))]:
    return Refl()


def raw_root_now_names(root: Nat, offset: Nat, owner: Nat) -> Eq[root_after(raw_registration_trace(At(owner, 0), At(root, offset), True, nonneg(1)), Null()), At(owner, 0)]:
    return Refl()


def raw_failure_keeps_root(root: Nat, offset: Nat, owner: Nat) -> Eq[root_after(raw_registration_trace(At(owner, 0), At(root, offset), True, nonneg(0)-nonneg(1)), Null()), Null()]:
    return Refl()


def raw_duplicate_keeps_root(root: Nat, offset: Nat, owner: Nat) -> Eq[root_after(raw_registration_trace(At(owner, 0), At(root, offset), True, nonneg(0)), Null()), Null()]:
    return Refl()


def occupied_raw_keeps_owner(root: Nat, offset: Nat, owner: Nat, present: Ptr, result: Int) -> Eq[root_after(raw_registration_trace(At(owner, 0), At(root, offset), False, result), present), present]:
    return Refl()


# These two completed small-case observations are from the actual source
# trace, not an assumed successful allocator. The exact trace theorem above
# supplies the additional ordering/geometry-binding boundary.
def small_root_now_names(root: Nat, offset: Nat, owner: Nat, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int, small_class: Int,
                         enough: Eq[size < nonneg(32), False], small: Eq[small_class == nonneg(0), False]) -> Eq[
                             root_after(constructor_trace(At(root, offset), True, descriptor, descriptor_bytes, repeats, size, small_class, nonneg(0), True, At(owner, 0), nonneg(1), nonneg(1), nonneg(0), False), Null()), At(owner, 0)]:
    return rewrite(enough, rewrite(small, Refl()))


def small_initial_count_one(root: Nat, offset: Nat, owner: Nat, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int, small_class: Int,
                            enough: Eq[size < nonneg(32), False], small: Eq[small_class == nonneg(0), False]) -> Eq[
                                header_count_after(constructor_trace(At(root, offset), True, descriptor, descriptor_bytes, repeats, size, small_class, nonneg(0), True, At(owner, 0), nonneg(1), nonneg(1), nonneg(0), False), nonneg(0)), nonneg(1)]:
    return rewrite(enough, rewrite(small, Refl()))


def small_init_failure_root_unchanged(root: Nat, offset: Nat, owner: Nat, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int, small_class: Int,
                                      enough: Eq[size < nonneg(32), False], small: Eq[small_class == nonneg(0), False]) -> Eq[
                                          root_after(constructor_trace(At(root, offset), True, descriptor, descriptor_bytes, repeats, size, small_class, nonneg(0), True, At(owner, 0), nonneg(0), nonneg(1), nonneg(0), False), Null()), Null()]:
    return rewrite(enough, rewrite(small, Refl()))


def raw_null_owner(root: Nat, offset: Nat, result: Int) -> Eq[raw_registration_trace(Null(), At(root, offset), True, result), Returned(nonneg(0)-nonneg(1))]:
    return Refl()


def raw_null_output(owner: Nat, result: Int) -> Eq[raw_registration_trace(At(owner, 0), Null(), True, result), Returned(nonneg(0)-nonneg(1))]:
    return Refl()


def raw_tagged_owner(root: Nat, offset: Nat, value: Nat, result: Int) -> Eq[raw_registration_trace(Tagged(value), At(root, offset), True, result), Returned(nonneg(0)-nonneg(1))]:
    return Refl()


# Independently use the existing checked Memory extractor for the same actual
# raw transaction body. The result of index insertion is a premise; its key
# table writes are outside this slice of root/header memory. The trace retains
# the lock/reclaim/insert events, which the memory projection does not model.
def raw_memory_published(w: World, m: Memory, root: Nat, offset: Nat, owner: Nat,
                         empty: Eq[cell(m, At(root, offset), 0), Link(Null())]) -> Eq[
                             raw_registration_memory(w, m, At(owner, 0), At(root, offset), nonneg(1)), Done(put(m, At(root,offset), 0, Link(At(owner,0))), nonneg(1))]:
    return rewrite(reads_ptr(m, At(root,offset), 0, Null(), empty), rewrite(stores_link(m, At(root,offset), Null(), At(owner,0), empty), Refl()))


def raw_memory_refused(w: World, m: Memory, root: Nat, offset: Nat, owner: Nat,
                        empty: Eq[cell(m, At(root,offset), 0), Link(Null())]) -> Eq[
                            raw_registration_memory(w, m, At(owner,0), At(root,offset), nonneg(0)-nonneg(1)), Done(m, nonneg(0)-nonneg(1))]:
    return rewrite(reads_ptr(m, At(root,offset), 0, Null(), empty), Refl())


def raw_memory_duplicate(w: World, m: Memory, root: Nat, offset: Nat, owner: Nat,
                          empty: Eq[cell(m, At(root,offset), 0), Link(Null())]) -> Eq[
                              raw_registration_memory(w, m, At(owner,0), At(root,offset), nonneg(0)), Done(m, nonneg(0))]:
    return rewrite(reads_ptr(m, At(root,offset), 0, Null(), empty), Refl())


def raw_memory_occupied(w: World, m: Memory, root: Nat, offset: Nat, owner: Nat, old: Nat, status: Int,
                         present: Eq[cell(m, At(root,offset), 0), Link(At(old,0))]) -> Eq[
                             raw_registration_memory(w, m, At(owner,0), At(root,offset), status), Done(m, nonneg(0)-nonneg(1))]:
    return rewrite(reads_ptr(m, At(root,offset), 0, At(old,0), present), Refl())


def raw_header_count_preserved(m: Memory, root: Nat, offset: Nat, owner: Nat,
                               disjoint: Eq[same_ptr(At(owner,0),At(root,offset)),False],
                               initial_count: Eq[cell(m,At(owner,0),0),Count(nonneg(1))]) -> Eq[
                                   cell(put(m,At(root,offset),0,Link(At(owner,0))),At(owner,0),0),Count(nonneg(1))]:
    return trans(put_away(m,root,offset,Link(At(owner,0)),owner,0,disjoint),initial_count)


def raw_caller_initial_count_one(root: Nat, offset: Nat, owner: Nat, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int,
                                 enough: Eq[size < nonneg(32), False]) -> Eq[
                                     header_count_after(constructor_trace(At(root, offset), True, descriptor, descriptor_bytes, repeats, size, nonneg(0), nonneg(0), True, At(owner, 0), nonneg(1), nonneg(0), nonneg(1), False), nonneg(0)), nonneg(1)]:
    return rewrite(enough, Refl())


def raw_unexpected_cell_halts(root: Nat, offset: Nat, owner: Nat, descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int, refs: Int, frozen: Bool, debug: Bool,
                               enough: Eq[size < nonneg(32), False], valid_refs: Eq[refs < nonneg(0), False]) -> Eq[
                                   constructor_trace(At(root, offset), True, descriptor, descriptor_bytes, repeats, size, nonneg(0), refs, frozen, At(owner, 0), nonneg(1), nonneg(1), nonneg(1), debug),
                                   start(size, At(owner, 0), frozen, bound(At(owner, 0), size, descriptor, descriptor_bytes, repeats, nonneg(1), header(At(owner, 0), nonneg(1), Halt())))]:
    return rewrite(enough, rewrite(valid_refs, Refl()))


def null_output_constructor(descriptor: Ptr, descriptor_bytes: Int, repeats: Int, size: Int, small_class: Int, refs: Int, frozen: Bool, obj: Ptr, initialized: Int, published: Int, registered: Int, debug: Bool) -> Eq[
        constructor_trace(Null(), True, descriptor, descriptor_bytes, repeats, size, small_class, refs, frozen, obj, initialized, published, registered, debug), Returned(nonneg(0))]:
    return Refl()
