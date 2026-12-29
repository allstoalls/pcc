# Exact collector admission and incremental handover

## Changes to the runtime

The exact collector's `py_gc_collecting` control word was read before
acquiring a world stop and by other mutators, yet used plain loads and
stores. Some consumers of the already atomically published
`pcc_gc_tracking_materialized` and `pcc_gc_full_marking` flags also
used plain loads. All these observations now acquire and writes release.
No speculative read authorizes collection: the exact path takes the world
stop and rechecks the ownership flag; the concurrent incremental path
takes the graph/no-park lease and rechecks both the collecting and
materialized flags. Clearing the exact flag occurs while stopped, before
dematerialization and world resume. Callback windows retain the flag.
This fixes a source-level synchronization issue; no natural prior
data-race crash was claimed.

## Source proof

`extract_gc_handover_sync.py` pins the exact consumers, writers, global
declarations and matching packed-block layout. It composes with the
collection-entry parser's exclusive admission and callback protocol,
and the existing overlap and current-graph reachability proofs.
The word-level projection treats an acquire/read in an exclusive exact
snapshot as the same value projection as its former plain read.

The new proof covers the completed transitions of the two block owners.
A completed block moves from the state's pending head to the handed head,
preserving the successor and every block identity's total owner count;
discard/lost-log removes precisely the consumed owner. An active piece is
hidden even if its first completed block has already been linked.
A young reset preserves the in-flight handed chain, and a completed piece
can be read and detached exactly once. The concurrent lane cannot
enter demotion; an exact collection excludes both incremental lanes.
After age publication, a lost-log exact flag census is allowed to see a
partial prefix. Such a subset is a selection, never proof of garbage.

Entries in handed blocks are raw unowned addresses, not historical
identities. The actual stopped collector filters them by current exact
object membership and required flags. The new composition establishes
that an arbitrary admitted selection, including a recycled address,
does not dispose a current borrowed-root path or external-owner path,
given the same exact snapshot of references, counts, roots and traversal.
The existing end-to-end disposal theorem still takes valid heap/layout,
visitor completeness and current-view construction premises; this
document is not a claim of full GC proof. In particular, the pure block
projection presupposes valid disjoint block lists and the platform's
world/graph exclusivity, rather than supplying a hardware memory model.

## Verification

The source-current Linux x86-64 runtime archive manifest verified.
SHA-256: `9fdc0ba20ea2f755460da391bdb0cda9e35515dac20eedaa464e0b5f9c8a9793`.
The project kernel checked 804 declarations and the independent checker
rechecked 846. The new source/negative-control/AArch64 actual codegen
suite passed 8 cases, and the final expanded certificate was independently
rechecked. The AArch64 disassembly contains acquire loads and exact
collector release stores. This is code-generation evidence, not hosted
ARM execution.

Linux native six-case handover tests passed, including a 20,001-object
connected graph with an already linked incomplete piece; a real young
collection could neither reclaim the partial graph nor detach its
handed blocks. Resume completed it and the next exact young verdict
reclaimed all 20,001 with zero remaining; a separate abort test reclaimed
the same graph exactly once. Existing real overlap/late-finalizer cases
also passed. A dedicated native test confirmed that a freed handover
address was reused immediately by a new list (zero filler allocations);
a current owning reference and its child survived the exact young verdict.
The later drop and full collection released the child once.

The unchanged sequential source oracle was updated to execute the actual
direct-disposal predicate and to accept acquire/release operations only at
its exclusive-snapshot model boundary; all 24 verdict/disposal/worklist
oracle cases then passed. The deferred-drop source binding now also
pins the late-finalizer loop's close/reopen transition; the corresponding
negative mutation is rejected. The 53 collection-entry/overlap/control/
full-view/cost proof tests passed in a bounded rerun. Two ancillary
strict-object tests require the external `clang` assembler, which is not
installed on this Linux executor. They are not reported as passed; the
source-current owned archive and AArch64 owned object-generation checks
are independent evidence.
