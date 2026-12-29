# Incremental collection of scheduler-owned slots

The scheduler's mutex protects channel ring writes and the pending sender
value, but the incremental scanner's graph lease is not that mutex.
`pcc_gc_store_ptr` retains and replaces a plain slot; retaining its owner
cannot synchronize the slot's read with the writer. Scheduler lock regions
enter no-park mode, release the mutex before leaving no-park, and ordinary
scheduler-owned completion paths also change virtual-thread slots. Acquiring
the scheduler mutex from the incremental scanner under its graph lease is
not a justified lock ordering.

Virtual-thread and virtual-channel tags are now admitted only to stopped
scan turns. This applies to a channel core and both endpoints, conservatively.
The existing retained-live-node check, temporary reference release,
`_SLOT_NEEDS_STOP`, and subtract/mark/group cursor preservation remain
unchanged. The successful stopped turn uses the bounded physical-slot
visitor. Ordinary lists remain eligible for concurrent scanning.

The source-bound certificate extends the existing private-slot proof and
checks the actual scheduler mutex/no-park, construction, ring operations,
parked sender, raw group/queue, result and closure paths, ABI offsets,
slot visitor and stop admission. The existing core-slot and scheduler-scope
proofs are rechecked alongside it. For a valid parked sender with a distinct
empty ring slot, buffered acceptance contributes one waiting edge, two
edges after retaining publication, and one after clearing the waiting
slot. Rejection by close contributes one then zero; this is the contribution
of these two slots, not a claim about all references to the payload.
A raw waiter arm is not a payload edge: its group owns a registered
scheduler root to the virtual thread, whose offset 168 owns the pending
value. The raw links are excluded from the core's pointer-slot visitor.

For a stable ring of physical capacity S, including empty positions,
the bounded stopped-request theorem is `128*requests <= 3*(128+S)`
under the existing successful consuming-stop matching premise. Virtual
threads contribute seven physical positions and endpoints one. Capacity
128 needs one consuming slice; 129 needs two. This is extra charged
request work on top of the ordinary physical scans, not a wall-clock
latency guarantee. A changing heap may invalidate the stable-view
premise; exact collection still decides reclamation. Scheduler rendezvous,
callback latency, group lifecycle refinement and other mutable families
remain separate obligations. This does not close full GC verification.

## Actual Linux verification

Exact base `08dd7e48ddf3d7c487d2077c63ce1e886992c9e6`. Both archives were
built by the owned runtime compiler on the same Linux x86-64 host. A
single unchanged C witness constructs real channels and typed
continuations using public runtime entry points, fills the rings, parks
one sender with a cyclic list payload, verifies actual owner and queue
slots and full/empty physical visitor positions, and probes the live
incremental nodes under the graph lease. In the old binary, all 12
runs permitted concurrent scans of the core, two endpoints and
virtual thread; core capacity 128 finished in one call and 129 yielded
ordinal 128. This is observed unsafe admission, not an observed crash.

The final binary ran 40 additional repetitions (10 per capacity and
receive/close branch), with every scheduler tag requesting a stopped
scan and the ordinary list remaining concurrent. A real GC worker cycle
completed while the pending sender was delivered or rejected via close,
the actual delivery matched payload identity and contents, and both
queue and pending-value slots cleared. In 34 runs the young verdict
reclaimed the independent payload cycle; in six, all in the delivery
branch, the young verdict left the object managed and the explicit full
verdict reclaimed it. The combined count was exactly one, both repeat
verdicts were zero, and the actual free-watch note confirmed destruction.
The latter schedule is allowed because a concurrently reached old
object may become unreachable after its mark; requiring immediate young
reclamation would be an invalid test.

The project kernel checked 507 declarations; its independent checker
rechecked 524. Sixty distinct related formal/source tests and three
native tests passed (including the former private-frame witness and
bounded MPSC/oneshot/select2 runtime program). No hosted CI was triggered.

| Artifact | SHA-256 |
|---|---|
| Prior runtime | `a69fbeaa8cce412048185248bd572bdea0cf1982d4816368b971dd21299bba27` |
| Final runtime | `ab77f3f07ba243e1b29b00d5e76af860ad35c50043f3756a95f87a4deb2c3ab4` |
| Witness source | `0cbf02c135ffe3d452cd8a12eaf4fbefa730707b1227bde8a6f0f72b36c2c1af` |
| Prior binary | `e930b238f4a65c28c108437df6e71e098eba9545d62aa3ad80f21d6d666018ea` |
| Final binary | `06a067a25a61f4d738ea3dbdbe0c2588acbd135ffd75b5cc160bc77959608285` |
