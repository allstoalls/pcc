# Lazy iterator state field ownership

The built-in lazy adapters and range objects are ordinary tracked instances.
Their state words live in the declared instance fields. The instance
allocator registers the object before the maker fills those words, so a
fresh object is not necessarily invisible to the concurrent collector.

Previously `_state_give` performed an unprotected ownership transfer into
the instance, and `_state_set_int` used a plain pointer-sized store.
The latter was based on an earlier observation of a tagged immediate,
not a transaction around the actual displaced field. Both operations now
use the existing instance field transaction. A successful state transfer
retains the incoming field owner and releases the caller's owner after
unlocking, for no net counted-owner change. A scalar update publishes a
tagged immediate and releases the actual displaced owner (if any), not
the earlier observed word. The same-stripe contract applies to both
tracked construction and subsequent updates.

The direct state-word observations are now aligned atomic word loads
used only for tag tests and integer decoding, never to dereference a
heap pointer after an observation. Zip, zip-unpack and enumerate take an
owned source snapshot with the same field-load/retain transaction and
release it after each use. The zip tuple remains owned across the
iterator callbacks and the cleanup of partially collected items. The
list-reverse shortcut now obtains the ordinary owned sequence before
using the single-thread list optimization or the ordinary list access;
it reads the index word only once for its immediate test/decode.
It no longer dereferences a previously borrowed source which exhaustion
could have replaced.

The moved-owners extractor now explicitly checks the retain-then-release
sequence and the generated theorem proves their counts balance. Its
distinct-field projection is unchanged. The unpack-roots extractor
also checks that the source snapshot is released after the existing
partial-item cleanup; its item/root position projection is unchanged.

The new iterator-state proof composes the source-bound writer and reader
paths with the ordinary/dynamic instance scan correspondence, field
geometry and the moved-owner/unpack proofs. It distinguishes an external
snapshot owner from the displaced field owner, including scalar
replacement of a counted field. The pin inventory rejects unaccounted
direct state access.

This is a scoped GC ownership and synchronization proof: the receiver,
physical field layout and values are valid; locks exclude other
operations according to their actual platform contract; tuple elements
are the stable internal iterator tuple. It does not claim that two
threads stepping the same iterator have a linearizable sequence (the
small range position and remaining-count updates are two transactions),
that arbitrary malformed state has been admitted, or that all iterator
families and private runtime fields are now globally verified.

## Verification on original Linux x86-64

Both threaded atomic archives were rebuilt with three build workers from
parent `c921e802f73dde3fbae235d61350e40004327923`. Baseline SHA-256:
`80ba2e8660b29a65e7df9d5ad735bbb8f94060d92d7463138c4372b74d67c4ef`.
Candidate SHA-256:
`32212232446748d89a579cbcbe620b8c5b0776bd82fa7cd8aa5eeaa6578cc466`.

The normal checker accepted 1,220 declarations, including dependencies;
the independent checker accepted 1,277 (certificate
`dccc4f290032b32963677d8905509c2b4ca1547af75ccf8c1b98ae830b71586c`).
15 new, 74 moved-owner/unpack, and 79 existing iterator root/source
regressions passed. The safe native stripe observation used the same
C fixture with `PCC_GC_ITER_BASELINE` for the baseline. An ordinary
range writer and zip reader completed while their stripe was held in
5/5 baseline runs; both waited until release in all 5 candidate runs.
No competing mutation or dereference of a displaced borrow occurs.
Subsequent values and a full GC were correct in both. The pcc0 program
also passed zip(strict), enumerate crossing the small-int boundary,
reverse and range crossing that boundary, with GC in between. Two
candidate native tests passed. pcc1 and hosted CI were not run.

Stripe fixture SHA-256:
`059de843c80ca281dae66e86a12a25c13126e505162268858ac8d9510e8552f9`.
Baseline ELF:
`daefdc1767a3a06333b99f387989484093ec815ddde5f3bb7ae03cf637f269aa`.
Candidate ELF:
`00556a70332fdcd1c370acbd63c24206565788ffd4817358840d0374473bd6a4`.
pcc0 program ELF:
`c9e02aac56e2b6166389008c235f1aae69c30202fc709cc9af071801573536a0`.

### Cost of closing this edge

This correctness change is **not a speedup**. The bounded C range-step
fixture makes 200,000 immediate steps, checks their sum, and reports
elapsed microseconds. The same original Linux host ran five alternating
old/new and new/old pairs per mode. With the sole-thread counts guard
true, old/new times in microseconds by matched pair were
3145/4038, 2494/6866, 2402/12330, 6083/3263, 3084/5430
(medians 3084/5430). After creating and joining a thread, the guard
remains false: 2736/11490, 2305/22044, 2443/18017, 1993/8539,
2942/26902 (medians 2443/18017). Same checksums in every run. These
short measurements have substantial timing noise, but the after-thread
case is consistently slower with the previously missing synchronization.
This isolates a real cost for a hot immediate range path; it says nothing
about whole-program performance or hard GC pause bounds. A next step is
to combine the two scalar updates into one correctly admitted transaction
with a sole-thread fast route, prove the actual update, and measure again.

Cost fixture SHA-256:
`6dd1d3193420d5461ebedeae4ce3326b87038527ea5b5b88456299bada2ba4b1`.
Baseline cost ELF:
`c1202b13592b6e4c2e52adf75f288c059da7fa1e39ac571ef7770dd85d247deb`.
Candidate cost ELF:
`67549df9ab4cf61d95e6bae26033122492fde37de3b1db7783f3e288bb952cdc`.

Main advanced during validation to
`71bf04354529af4e04deb578b515f502f1bd386a` with contextlib/functools,
documentation, benchmarks and tests; no production runtime source or
Python compiler changed. The source projection was rechecked on this
integration parent. The actual artifacts were built from the stated
parent, not a newer untested full standard-library build.
