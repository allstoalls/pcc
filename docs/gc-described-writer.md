# Mutable version-1 described slots and concurrent scan exclusion

The immutable descriptor and private publication proof establishes the
object's lifetime and slot geometry, not exclusion of writes. The actual
v1 native clients use `pcc_gc_store_field_ptr` (and the conditional
`pcc_gc_store_field_ptr_if_empty`) after publication. In the frozen
container-mode configuration these commits acquire the owner's stripe,
but the concurrent incremental scanner previously treated described
objects as graph-only. Consequently it could read a reference slot
during the owner's field transaction.

The scan dispatcher now takes the same stripe for the described-layout
tag as for ordinary mutable instances. The stopped scan is unchanged.
The v2 compiler-counted layout remains outside concurrent worker
admission: that publication permanently bars the worker and waits for
its join. The change does not add a stop-the-world classification.
The v1 geometry header documents the actual mutable owning-slot
contract. A raw pointer store after publication is not an admitted
writer; immutable private construction is a separate source boundary.

The source-bound writer projection binds both actual retaining-store
paths, the counts-alone gate and platform thread publication, frozen
field mode, and background-worker entry. In an admitted concurrent
worker the atomic and container modes are enabled. The existing
counts-word invariant, specialized to a live second thread, rules
out the plain sole-thread store. Both field transaction variants take
the same owner stripe, and the actual described scan does so as well.
The existing concurrent scan theorem proves paired visit and counted
hold release; the writer theorem composes its route with the actual
writer gate. The descriptor publication proof continues to establish
immutable valid offsets and initial owner transfer. These are
conditional on an admitted v1 descriptor, valid caller-held objects
and an owning reference slot, the platform lock contract, and actual
root/heap correspondence. It is not an assertion that arbitrary raw
C mutations are safe or that the whole GC has been proved.

## Original Linux x86-64 baseline

Exact parent `f5fe1cb059b98d140f3f5da411a64c9878bca5eb`,
threaded atomic archive SHA-256
`a5f277f8becd21e45a9be2c2305be425b4e5b048be81c155640cc819f2238845`.

The native control allocates a legitimately published v1 object with
one mutable owned slot. A second real thread executes the production
incremental scan under the graph lease while the first holds that
object's exact field stripe. It deliberately does not write the field
while the baseline scanner executes, so no stale value is accessed.
In all five old runs the scan completed before the stripe was released,
while both the normal retaining writer and conditional retaining writer
waited on the very same stripe in their separate controls. This is
direct evidence of a synchronization mismatch, not an assertion that
a use-after-free or other invalid access was reproduced.

## Candidate verification

The original Linux x86-64 threaded atomic archive rebuilt from the
same parent has SHA-256
`e5216453635beb7b18ef78a3ea7eb1f8ce6cdca68321f4e36ab014332a479c4f`.
The original exact fixture was linked with baseline ELF SHA-256
`34a68773dd56b5f42bb83549b831ac25650a2484bddb4a9a4102f6e58dffca68`;
the candidate ELF has SHA-256
`b7502184a16bdd6a0859f9a35ce9767222aee9556d4027f072be38597b56b085`.
All ten candidate runs waited until release of the same stripe in the
scan, normal writer and conditional writer controls; the field identity
and full collection checks passed. The pre-existing described lifecycle host/model cases and native
lifecycle, raw mapping and byte-view regressions also passed in the
selected Linux suite
(9 tests passed, 7 other-target/integration cases deselected in total).

The combined project checker accepted 1,293 declarations in 49 modules,
and the independent checker accepted 1,317. Certificate SHA-256:
`617d9f644cc93510ab402f8b70fcf6214769a5505719361c607178921e991ebc`.
62 related source proof/regression tests passed. All ten affected source
projections reproduce their checked output (the scan route intentionally
changes tag 35 from graph-only to stripe). No pcc1, cross-platform,
latency or throughput claim follows.
