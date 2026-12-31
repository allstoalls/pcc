# Incremental GC scan boundary and remaining heap obligations

This certificate composes the previously separate worker-admission,
graph-lease, stop/resume, exact-owner exclusion and bounded-slot proofs at
the actual production scan dispatcher. It changes no runtime code.
It does **not** certify all writes to the production heap.

## Entry and lifetime

The only direct internal callers of `_scan` are subtract, mark and group.
Their caller `_advance` is reached through the stopped entry or the
graph-locked concurrent batch. Both entries recheck collecting and
materialized ownership after acquiring the respective lease. Neither may
advance while an exact collection owns the graph, even during the
finalizer callback interval with the world resumed. An incremental age
handover cannot advance in the concurrent lane.

On a concurrent invocation an acquire read obtains the node identity.
The shard-locked `_hold` rechecks that identity: zero means do not visit;
one is a counted reference; two is immortal. A stopped request returns
the counted hold before consuming any ordinal. It preserves the index,
ordinal and gray state for the matching stopped visit. A concurrent visit
unconditionally exits the acquired container stripe before giving back
the counted hold. The ordinary release implementation queues an owned
last reference rather than running its finalizer under the graph lease.
An opaque visitor is attempted only by the stopped lane after the core
visitor declines the layout. This is a statement about the internal
entry contract, not arbitrary calls of exported internal C symbols.

The actual container enter/exit arithmetic adds and removes one no-park
unit and the independent stripe bit, retaining the outer graph level.
The derived equality represents the 53rd bit as 32 high 48-bit words.
Under valid registered-thread, clear-stripe-bit, and unsaturated-depth
premises neither visiting nor returning the inner stripe authorizes
parking. A successful graph acquisition, physical exclusion by the same
stripe, and correct platform stop/registration are separate premises.

## Exhaustive ABI dispatch inventory

The extractor checks the entire 44-name tag roster against the C header,
runtime constants, and generated compiler ABI, rejecting undisclosed
new named tags. It derives the stripe predicate from the production
lock guard. The C-extension range test is the current published count,
not the assumption that every integer above the base is registered.

| Admitted family | Production route | Remaining source-to-heap binding |
| --- | --- | --- |
| tuple, func, class, exc, file, iter, gen, coroutine, thread, task, continuation, vthread, channel | stopped | actual registration, roots and retained fields across all writes and resource callbacks |
| compiler-private list frame | stopped | private frame flag/alias and registration contract |
| ordinary list, dict, set, instance, memoryview, property, classmethod, staticmethod, valuebox, native user-class range | graph + same-object stripe | all readers and writers must acquire the same stripe; allocation extent and stable class geometry |
| weakref | graph only | reciprocal-list/index and callback-ownership proofs cover the linked operations; global live-node/address correspondence remains |
| managed buffer | graph only | currently immutable admitted exporter field until stopped resource cut or untracked terminal retirement; internal forwarded leases remain separate |
| described layout | graph only in this historical certificate; see [v1 writer follow-up](gc-described-writer.md) | v1 mutable slot writer now shares the collector stripe; v2 counted objects permanently bar and join the worker before publication |
| none, bool, int, float, str, complex, bytes, bytearray, CPython handle, thread lock/rlock/event/condition/semaphore | graph-only entry, pointer-free core predicate | valid concrete layouts/foreign-handle semantics, not arbitrary raw words |
| Ellipsis, NotImplemented | graph-only entry, no core family | immortal singleton contract |
| user base marker (100), unassigned/reserved tags | dispatcher observation only | no claim of valid allocated object |
| registered C-extension type | stopped | third-party traverse and clear callback/ownership contracts, including resource aliases |

The stopped and stripe lists are finite, but the dynamic user range is
proved parametrically; the registered-extension branch takes priority over
the range. The exact slice trace theorem composes a preserved ordinal
with a partition of the same stable physical view. It does not equate
two changing heap snapshots or assume that incremental candidates are
safe to dispose without the exact reread.

In particular, class instance geometry must not be inferred immutable just
from the scan stripe: `_class_reserve_payload` can update the class's
instance-size metadata during builtin-subclass/proxy initialization.
The published-class and all instance allocation/mutation routes require
a separate correspondence check. The FILE proof that a blocked reader
roots its lower chain also does not by itself exclude GC retirement of an
unreachable *ancestor* wrapper sharing a lower resource. These are open
obligations, not reproduced failures or a claim of complete GC.

## Validation

Source revision: `9f57da423af62ad65d28ac6d19f402e3dfc8107d`.
A fresh original Linux x86-64 owned runtime build with three build workers,
threads enabled and atomic counts produced the unchanged archive SHA-256
`cd9ee2f3972f792185078b9eab317a05d5d2604321aa3fba36c953a9f60ff27f`.
The source and compiler inputs match the previously verified runtime
archive byte for byte. The new certificate has 946 kernel declarations
and 999 independently rechecked declarations (including imports), SHA-256
`f7519e9c4ca7189a440f9d488bff8455c2da4eaf3441f78473754d49c68f321f`.

The host regression executes the real scan body for 7,056 route cases
(49 tags/range samples, private flag, presence, stopped/concurrent lane,
three hold results, visitor success/decline, three pass roles), including
order of acquire, visit, unlock, counted release, and opaque fallback.
It separately executes real stopped and concurrent entry guards for
24 combinations of phase, collecting, materialized and verdict status.
The physical memory and lock calls in these host scenarios are model
doubles; they do not simulate actual thread scheduling. Source controls
reject changes to the lock balance, slot dispatch, tag registry boundary,
and direct admission roster.

Ten native tests on the rebuilt Linux archive passed: private frames,
property/descriptor stripes, scheduler families, exception/iterator,
tuple/class/func, counted-worker join/fork, and managed-buffer retirement.
These native regressions exercise actual collector/worker threads and
managed objects. No hosted CI was started; no new speed or hard pause
claim follows from this verification.

The publication parent advanced to
`62037013ca96200134753a73587acef2ba59aac5`, changing only a research
census script and unrelated infrastructure test. Runtime/compiler
sources are identical, and the source-bound validation passed again.

Subsequent source-bound work sealed ordinary class geometry before instance
allocation and synchronized the builtin construction/copy payload writers.
The descriptor subclass replacement and snapshot contract is documented
separately in [Descriptor subclass payload ownership](gc-descriptor-payload.md).
These scoped results do not discharge the full remaining source-to-heap
binding column.

The [native FILE active I/O retirement cut](gc-file-active-io.md) and the
[v1 described writer/scan exclusion](gc-described-writer.md) discharge those
local synchronization cases; the linked FILE callback and global
source-to-heap composition remain separate.

### Local closure follow-ups

The initial inventory above is historical. Subsequent source-bound
proofs and native Linux regressions address the following particular
writes and resource paths:

- [Class geometry seal](gc-class-layout-seal.md), [instance payload
  publication](gc-instance-payload-publication.md), and [descriptor
  payload ownership](gc-descriptor-payload.md).
- [Iterator state](gc-iterator-state.md), [module namespace](gc-module-namespace.md),
  [module registry](gc-module-registry.md), and [module class cache](gc-module-class-cache.md).
- [Native FILE retirement](gc-file-active-io.md), [native-parent linked
  wrapper retirement](gc-file-linked-active-io.md), and [direct native-open
  linked wrapper retirement](gc-file-open-linked.md).
- [Managed C-buffer retirement](gc-managed-buffer-retirement.md) and
  [authenticated internal/external leases](gc-internal-buffer-lease.md).

These address specific source-to-heap and synchronization obligations.
The general ownership of independently constructed layered wrappers,
complete composition of C-buffer ownership and final revalidation,
and any remaining source writer/resource rows still require a coverage
argument at the latest revision. The global collector refinement and
cost/measurement acceptance are separate; the number of accepted local
declarations is not a percentage of that global proof.

[Production C buffer lease roster composition](gc-buffer-lease-roster.md)
now adds the physical row and count transfer proof, the actual marking
trace from a fresh recheck, and the augmented-root disposal theorem.
The full cross-callback resource/heap refinement and overall GC
acceptance still require their same-snapshot premises to be joined.
