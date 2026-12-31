# Production C buffer roster, conservative counts and the fresh GC verdict

The earlier [internal/external lease proof](gc-internal-buffer-lease.md)
establishes the local marker transfer and the dependency retry measure.
This follow-up composes the actual list of lease identities, the counted
owner and export exclusion, the mark worklist and the exact recheck
verdict. It changes no runtime or compiler source.

## Physical row identities and count transfer

The private PccBufferMeta list links the actual allocated raw record
address, with stable returned-owner identity at offset 24, next at 32,
and manager marker at 40. The count proof distinguishes memoryview
owners from other legitimate buffer owners. A manager marker is an
authenticated internal lease only when its address is present, the
returned owner matches, and the old marker is zero. The managed buffer
contains one counted graph edge to that owner and raw-record/row aliases,
not another independent count.

The identity proof reuses the deterministic null-ended physical chain
theorem: distinct live nonzero rows cannot repeat. Prepending a fresh
allocator identity, reclassification without changing the address, and
unlinking the selected row preserve distinctness. The raw allocator's
fresh-live-address contract and the actual stable, null-ended source
roster remain premises. The source graph lease bars parking during list
publication/removal under the existing graph-lease/no-park proof and
platform rendezvous contract; the stopped scan is not an unlocked list
walk. An opaque foreign internal pointer is not a
runtime row unless the actual membership/owner authentication succeeds.

For a given memoryview the checked list count partitions into external
and internal records. At a stable stopped/graph-locked cut an admitted
view's export count is its listed count plus its still-pending decrements.
The actual acquire publishes/increments under the graph lease; release
unlinks while holding that lease and then decrements the view export
count after leaving it. A stopped view between the unlink and decrement
sees a conservative positive count, not a missing exclusion. The proof
accounts for that transfer even for a selected record in the middle of
a list. The per-view ledger composes publication, acquisition-owner handoff,
marker reclassification, unlink, export debit and owner drop for arbitrary
finite legal histories. The invariant counts pending acquisitions separately
from pending release debits/drops; counted credits plus acquiring rows
equal the listed rows plus both release obligations. It proves export
count cannot be below the listed count and the actual credit total covers
unlinked release obligations.

The decrement does not itself drop the intact Py_buffer.obj
ownership: a second obligation persists until the actual owner debit.
The collector cannot reclaim an object while that real counted owner
remains. Adoption/detach changes classification, not this count.

An external row's returned object is live by one of the concrete
ownership reasons: real counted owner, registered borrowed root during
acquisition, or already-published graph edge while changing the marker.
The augmented-root heap soundness theorem consumes these explicit
witnesses. It does not invent a counted owner for a raw borrowed pointer.

## Fresh verdict and source marking trace

The external roster's seed predicate is quantified over arbitrary finite
lists. The physical trace uses the existing verified actual
`pcc_gc_cycle_mark_reachable` result for the exact stopped batch,
with the incremental full-marker route excluded by collector admission: its ending memory, scratch/frame,
monotone flags and settled newly marked references. Consecutive source
steps transport that exact memory and flag state. A non-external row
does not mark; an external row outside the current batch or already
marked takes the source guard's no-op path. Any admitted external
owner in the chosen batch is marked after the complete roster trace.

The augmented-verdict theorem carries old seeds forward and maintains
closure: previously marked sources use the original exact verdict and
newly marked sources use the actual mark worklist's settled references.
The actual batch graph-to-reported-reference theorem handles the
correspondence of graph edges to source slots. The mathematical disposal
theorem uses the augmented root roster and counts from that same
stopped snapshot. In particular the adapter takes the exact source
`recheck_batch` judgment and begins its trace at that judgment's
ending memory and flags, not a previous callback snapshot.

These theorems are conditional on the actual stable roster, root/count,
batch/refinement, worklist and valid C acquisition contracts. The actual
collection source invokes the external scan before capturing initial
callback holds, and again on the managed-buffer path after resource
callbacks and fresh revalidation. A full physical composition of all
resource callback, late finalizer, ordinary disposal and concurrent
heap transitions is still separate. The proof does not establish
arbitrary foreign exporter behavior or any hard wall-clock pause bound.

## Original Linux x86-64 evidence

Exact main parent `8751d3fec09ecfbb45cf22e1b255f0b761e423ba`.
The existing source-current threaded atomic owned runtime archive
SHA-256 is
`b7635c8656362601cf4f21a2a4ad2074d718cff5cb8cfcc815871719c14f254d`.
No runtime modifications are needed for this proof.

The expanded C harness traverses real stopped lease rows: three
forwarded internal acquisitions, two external acquisitions, releases in
sequence, and the callback-created external acquisition. It checks each
actual row identity, returned owner, manager marker, the manager's
counted graph slot, and the raw record's object/internal aliases;
view export counts match the roster in each stable cut. All ten chain
cases (five with and five without the late callback acquisition) passed
and the final roster was empty. Native ELF SHA-256:
`0bd123e7522a9b8c0a4050da5e71dd608daf95bf69ad47ff46df969a02c061f3`.

A second native harness uses two registered runtime threads continuously
acquiring/releasing a real view. The main thread takes 128 real stopped
world snapshots per process. Under these two workers the count must
never be smaller than the listed rows or greater than two, and each
row must retain the correct external owner identity. All five pytest
process trials passed (640 cuts). Ten extra recorded process trials
passed (1,280 cuts, 1,099 with listed rows and 429 with an export count
strictly greater than the listed count). The latter directly observes
the conservative unlink-before-decrement window. After both workers
join, the list and export count are zero. Native ELF SHA-256:
`4c884258d585858f5d7d10c61a660b3d53d50e01f0441222643f283e16b9fbe0`.
These data are synchronization observations, not throughput benchmarks.

Four additional native regression entry points passed in 92.41 seconds:
managed-buffer mixed cycles and callback resurrection, memoryview
retirement and concurrent scan, strided publication, and the contested
GetBuffer/release admission scenarios.

The final combined project checker accepted 1,498 declarations in
47 modules, including the physical trace, row identity and finite
ledger proofs. The independent certificate checker accepted 1,670
declarations. Certificate SHA-256:
`20dc0bdf363d9935003c345f661124d34dae10d3e03f9f684f89ac77515dc292`.
36 selected source/proof regressions passed; their three separate
independent-certificate pytest cases were deselected because the above
combined export/recheck was run directly. Negative kernel controls
reject a wrong row address, an early debit of an outstanding export,
and treating an internal row as an external root.

The follow-up [fresh lease-mark to physical disposal](gc-buffer-lease-disposal.md)
connects the actual mark-call trace to the separately translated raw
rearm helper, late weak clear and physical disposal proof. Its exact
scalar preparation frame and final Prepared heap remain explicit
source-to-runtime witnesses.
