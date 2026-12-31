# Internal versus external leases of a forwarded memoryview

A C exporter can forward a request to an existing memoryview. The returned
Py_buffer then owns that inner view and also holds its export count. Treating
every positive export count as an external GC root retained a dead cycle
through its own internal lease, even after the last real external lease
had been returned.

An acquired runtime buffer record has one private lease-list node. Only
after publishing its managed owner's counted edge does the managed-buffer
constructor authenticate a returned memoryview lease: the raw internal
address must match a current list node and that node must name the exact
returned owner. Foreign opaque internal addresses are never dereferenced.
The marker is set under the graph lease. The managed buffer remembers the
authenticated record so detach can turn it back into an external lease
before removing the counted graph field. The same intact record is then
released in the existing unlocked resource window.

The initial collector admission marks external lease nodes during one
stopped list walk. Internal ones are protected instead by the actual
managed-buffer graph edge. After callbacks, the verdict and external
lease admission are recomputed. A selected resource whose view still has
a positive export count cannot be released ahead of its dependent outer
resource; the scan advances through blocked rows and restarts after a
successful resource return. It consumes at most the batch count of
callbacks. Any unresolved resource graph is kept rather than clearing
active storage. Ordinary release still refuses all positive export counts,
not just external ones. Final preparation still conservatively retains
views with any outstanding lease.

This is a scoped proof of the authenticated lease transition and the
dependency search measure, conditional on valid C buffer acquisitions,
complete graph reachability, actual owner counts and the existing batch
and lock proofs. No new stop-only object classification was introduced.
The external lease list walk and resource search add actual work;
neither the proof nor the tests establish a wall-clock pause guarantee
or full GC correctness.

## Native evidence

Exact common parent `197eb54e1cfdc42333b3e243d861efb08bdca749`.
Both archives were built with the same owned compiler on original Linux
x86-64, with threads enabled and atomic reference counts. The identical
fixture constructs three forwarded acquisitions, two sharing one inner
view and another forming a nested dependency. Two external leases protect
the bytes until returned. A separate arm runs the actual C tp_clear
callback in its unlocked window, acquiring a new external lease on a
candidate before the collector's fresh verdict.

- Old: 20/20 runs (ten per arm) retained all eight objects after the final
  external lease returned.
- New: 60/60 runs (thirty per arm) collected all eight, preserved both live
  external controls and the newly acquired callback lease, and performed
  no spurious forwarder release.
- 213 project-kernel declarations and 213 independent declarations passed;
  eight original-Linux native regression nodes passed on the candidate.

SHA-256:
- Parent archive: `309c5b6fb0c8077a6d4d102bdc73daf3fbf821855ea7dd885fb0434ca15ed400`
- Candidate archive: `563e7693f256b00b1c633a5ce4a772999136b46807c409ef6507e4ff1e9eb3e5`
- Fixture: `34393d8897765e6984471a31a4abf77898db46725a21448f7a3e9738c4c34f91`
- Parent executable: `3b38ff91beed415bc5c54fb9d0507d81cd235c2dddc5e8d4b583f4ff5e3a382b`
- Candidate executable: `e5fff49169b21b26d96b0f87b79f2297748a7b234d5c45780e47bd4f2ff599b6`

The integration parent `5d93824e9` changes only an unrelated Mach-O link
replay JSON relative to the measured parent. The final source/strict owner
checks passed, including self-emitted object and archive symbol ownership.
The LLVM object variant was not run: clang is absent on this Linux host.

The follow-up [production lease roster and fresh verdict composition](gc-buffer-lease-roster.md)
connects physical row identity, conservative export-decrement transfer,
and actual source mark steps to the augmented-root disposal theorem.
It includes native stopped-world roster observations.
