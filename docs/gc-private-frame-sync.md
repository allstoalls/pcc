# Incremental scan admission for private frame slots

The old incremental worker could scan generator state, coroutine, task,
continuation and compiler-private list-frame slots while their owning
mutator used ordinary pointer stores not paired with the worker's graph
or container lock. Holding the object alive protects storage identity,
not a private slot against a concurrent write. The old Linux source
and owned binary confirmed the actual admission of all five families
to a concurrent scan, not an observed crash or incorrect reclamation.

The incremental read of these five families now takes the existing
stop-required route after acquiring a live node hold and giving back
the temporary reference. The existing subtract, mark and group loops
preserve the identity and ordinal when requesting the stopped turn.
A stopped turn uses the same bounded core slot visitor, not the
opaque C-extension visitor. Exact young collection still decides
reclamation from the revalidated current graph.

The LIST tag has a type-specific private generator-frame flag at
construction. Its C header, imported static ABI exports and generated
freestanding ABI agree. The raw list-frame read, move/take, retaining
store and bulk-save paths are only admitted for this tagged layout;
ordinary lists use the synchronized list entry or decline the bulk
save. The type-specific flag survives the ordinary tracking and age
operations. This avoids adding a lock to every private-frame mutation
and does not divert ordinary list scanning to stopped turns.

The source-bound `gc_private_scan` certificate binds the actual
allocation, frame mutations, ordinary-list fallback, classification,
hold/stop/cursor routes and core slot dispatch. It establishes the
classification and exact cursor preservation for admitted private
frames, conditional on valid object/flag identity, the existing
world-stop and ownership contracts and no unaccounted alias of the
compiler-private frame. It does not establish every runtime mutation
or the full GC heap refinement; typetag families outside this cut
(including virtual-thread and channel slots, function and class
publication) still require their own source-bound synchronization
and ownership reasoning.

For a stable full-cycle view and successful consuming stopped turns,
a private node with S physical positions has at most
`128*requests <= 3*(128+S)` over the three scanning passes. The
certificate composes the established physical-slice bound with the
matching-request premise; each request has one charged extra unit.
The extension-specific `3*C` bound remains unchanged; a whole cycle
with private frames adds their request units. A failed admission,
callback overlap, abort/restart, changing layout or scheduling latency
is not constrained by this bound. No wall-clock or overall speed
claim follows; this is a correctness restriction.

## Native and formal verification

Exact base: `fa2ea211028af8e92e28b61f0805e02ef54ca8cb` (Linux x86-64).

The same [witness source](../tests/python/fixtures/gc_private_scan_admission.c)
was linked with source-current before and after owned runtime archives.
The old route returned no stopped request for all five private owners
and an ordinary list. On the final new archive all three repetitions
requested stopped visits for all five private owners, and kept the
ordinary list concurrent. A real subsequent worker cycle completed
while the mutator changed private frame/continuation cells; the
anchored graph stayed live and the independent unreachable cycle was
reclaimed once, with zero repeated reclamation. A plain list was also
rejected from the private bulk-save path.

The 159 source/certificate, ABI regeneration and generator factory
tests passed. The project kernel checked 499 declarations and the
independent checker rechecked 516. Thirteen selected native
regressions passed, including the three-run admission witness,
ordinary and counted fork, C-extension auto traversal, handover,
bulk save, grouped frame transfer, clear, initialization and
diagnostic fallback. No hosted CI was used.

Exact SHA-256:

| Artifact | SHA-256 |
|---|---|
| Prior runtime | `418182a5fee5dd78c4feb6ef9568346bb019a33de510c3dfdf660d5fc953a3b2` |
| Final runtime | `fe51d3deb8d1765c70fb2a36cbeeb25a85386892540ad326ef887d99d1fcacd2` |
| Witness source | `92057ab04fc3f19b7ace180d2f67977c51a74963ee99fe8dda4c7b42568ced26` |
| Prior binary | `8077b61c265e7525af2177f5fa5cb080a7126dd9b7a9227652437d385f77665b` |
| Final binary | `7024f985f89d28fae0d6500d2a7021ed1b3704adace226b11d2ff11bb394258b` |
