# C-extension GC visitor contract, original gap, and scoped repair

## What is proved and what is not

The current supported address-bearing traversal is the PCC
`Py_VISIT(field)` route: it supplies the real owning field address to
the sentinel-aware adapter, which dispatches the original slot
visitor with role 1 and its original context. The address of the
object's own type, which `tp_traverse` of a heap type visits, goes out
with role 2 like the class of an ordinary instance: the collector
follows it and leaves it to `tp_dealloc`. The actual two
`Py_VISIT` macro definitions, bridge ABI, registry/visitor functions,
and generic clear visitor are source-bound.

A direct value-only `visit(child, arg)` calls the sentinel itself.
In the original writable-slot mode, that function returns zero without visiting anything.
The trial-deletion proof establishes the following conservative
behavior under valid counted ownership and no duplicate or invented
edges:

* for a target with E external owners, V visited internal owners,
  O omitted internal owners and an optional collector hold, actual
  count is E+V+O+hold; subtracting the hold and V leaves E+O;
* any positive omitted counted owner is therefore a seed for keeping
  the target. Missing this edge does not prove garbage; it can retain
  garbage. A self-cycle with one exact visit can be selected, whereas
  the same self-cycle with its edge omitted cannot;
* a temporary pointer variable is **not** an owning field. Clearing
  such a temporary and decrementing its value while the real field
  still holds the reference violates counted ownership.

The scope assumes valid synchronous extension traversal and ordinary
counted edges, not arbitrary faulty C code, duplicate reporting, or
a complete native extension heap-graph refinement. This is a
counterexample to unqualified C-extension GC completeness.

## Original defect reproduced on the real runtime (before repair)

Diagnostic [gc_cext_visit_contract.c](reproducers/gc_cext_visit_contract.c)
compares the same self-cycle with a real `tp_clear` and two traversal
forms. Built on Linux x86-64 using the PCC owned compiler/runtime, with
source-current verified runtime archive SHA-256
`f7101e8b7a3a0e887b59225489b118c5af9a08f91763c28d61fe6812fc91cb55`
(from the exact runtime source in commit `78016f67`).
Input SHA-256 `a199c0f5cbacf0fc60f07e4c081500cda84a7a49b3d5b27dcb6b517b21a343e1`;
binary SHA-256 `1dd3df2539f103486db0a278b784a127acbbc005e2da35c6124d1dae70709a12`.

| Traversal | Collected | Terminal deallocations | Still live |
| --- | ---: | ---: | ---: |
| PCC Py_VISIT (actual slot) | 1 | 1 | no |
| Direct visit(child,arg) | 0 | 0 | yes |

The diagnostic (not part of the default benchmark matrix) exits 1 on the mismatch and cleans up the intentionally
retained example afterwards. It is not a test that considers a leaked
cycle acceptable. This was the original production compatibility issue.
The project kernel checked 148 declarations and the independent
checker rechecked 150; six source/negative/certificate tests passed.

## Required repair boundary identified by the original diagnostic

Addressless value observations can safely be used by read-only
count/mark visitors, but they cannot be redirected to the writable
slot-clear visitor. A valid direct-value cycle needs a real
`tp_clear` protocol (or equivalent actual owning-slot information).
In this runtime user callbacks cannot execute under the stopped world
or graph/table/no-park leases. Consequently an unlocked clear would
need a counted owner, correct weakref/finalizer ordering, restoration
of all borrowed leases, revalidation of the current identities and
a fresh exact verdict. Any remaining opaque edges must conservatively
retain their targets. This protocol needs its own source proof and
native reentrancy/resurrection controls before deployment; the original diagnostic did not yet implement that protocol.

The existing owned-runtime extension terminal-callback/resurrection
integration witness also passed on this archive, confirming the
address-bearing path is working independently of this value-only gap.


## Initial scoped value-only clear implementation (04c387a0)

Read-only subtraction and marking may now count direct child values without
ever giving the writable visitor a fabricated field address. For a batch
without existing unreachable weak-reference or pending-finalizer work, the
exact collector acquires a counted owner for each selected object. A
value-only C extension with an actual `tp_clear` can then be cleared using
the held object; all deferred-drop, table and world leases are released
before the callback, and restored in order. The original object identities
are revalidated and a fresh read-only graph is computed after each attempted
callback. The final disposal verdict is always slot-only; omitted counted
edges retain their targets, including a successful-but-nonbreaking clear.
Existing weakref/finalizer work selects the conservative fallback before
batch selection, and newly detected pending work stops further raw clear
attempts. This does not establish general weakref/finalizer ordering for
direct-value extensions, nor whole-collector completeness.

Native candidate archive (Linux x86-64):
`ddd415fff6b6f52915f5eb18a9b22dc3e8dc65f6dcb05fc9559b8cdb360efb99`.
The original diagnostic passed (both traversal forms reclaim one object).
The new native test covers a direct self-cycle, mixed extension/list cycle,
actual unlocked callback/reentrant collection exclusion, resurrection,
unsuccessful clear, self-untrack, earlier clear untracking another held
record, successful nonbreaking clear, missing clear callback, pending
finalizer, existing live weak-reference and external owner. The latter
three retention controls do not constitute completion of general
weak-reference/finalizer semantics. The original address-bearing
terminal callback/resurrection witness also passed.

### Cost of this conservative protocol

The loop visits at most N selected records, with at most one callback per
record. Each callback adds a fresh reachability check. Each iteration may
scan the current unreachable roster for the weak/finalizer exclusions.
For bounded current per-pass costs R (recheck), A (admission scan), and
D (opaque extension traversal), extra stopped work is bounded by
N*(R+A+D), plus final slot-only verdict and lease transitions. User callback
time and world-stop admission latency are separate unbounded parameters.
With a graph of N nodes and O(N) edges, repeated full rechecks can produce
quadratic work. This is not a linear-mark or hard-pause claim.

Five alternating traversal pairs per size, same executable and archive,
no allocation time in measured interval; elapsed microseconds for complete
exact collection, not individual STW pauses or CPU times. Both paths
reclaimed every expected object. The raw path has an inherent additional
callback and recheck, so this is a cost characterization, not a claimed
speedup over the formerly leaking implementation.

| Self-cycles | Slot median µs | Direct median µs |
| ---: | ---: | ---: |
| 16 | 57 | 53 |
| 32 | 40 | 87 |
| 64 | 48 | 208 |
| 128 | 59 | 700 |
| 256 | 80 | 2,869 |
| 512 | 170 | 11,865 |

[Reproducer](reproducers/gc_cext_value_cost.c) and
[raw observations](evidence/gc/cext-value-clear-cost-linux-x86_64.csv).
CSV fields are object count, pair index, direct flag, elapsed µs,
collected count, and clear-call count (no header).
`gc_cext_value_cost.c` SHA-256
`050d690305b916f241887f21b53f06fa574b045d53bd13585fab3c2068704123`;
binary SHA-256
`25ca76377e4fe2ca5017e0d3314087d3ab5ed1bfc498d3bc735d01130b846619`;
CSV SHA-256
`afeaa80d69ccfa140ca5cd0996e755e0af284f5f41d9158580e87877a04da862`.

The direct path at 256→512 nodes has 4.14× median elapsed cost, consistent
with the conservative quadratic bound. A performance redesign would need
a sound, source-bound mutation/resurrection invalidation mechanism before
eliminating current graph checks. This result does not alter the existing
soft incremental pause-budget semantics.

A separate before/after control used the original verified 78016f67
runtime, built using a clean source snapshot, versus the candidate
archive, with the same source and 8,192 independent list self-cycles
(no extension registration) or 8,192 address-bearing extension cycles.
Six alternating process pairs, two discarded warm-ups and seven timed
collections per process. The median paired elapsed B/A ratios were
0.965 and 0.967; whole-process CPU ratios 1.000 and 1.004 respectively.
The separate six same-binary A/A pairs had median absolute elapsed
variation 9.60% and 11.91%, CPU variation 11.82% and 35.98%.
**These noisy controls do not establish either a general performance gain
or a no-regression threshold.** The clear-path cost characterization above
only concerns a correction to a previously unreclaimed graph.
[Control source](reproducers/gc_cext_ordinary_cost.c),
[A/A records](evidence/gc/gc-cext-ordinary-aa.json),
[A/B records](evidence/gc/gc-cext-ordinary-ab.json).

The archive was rebuilt after integrating the unrelated collaborator
commit `2a72b1731f996e22052bc684866b7c386b31804d`; all 242 owned
objects produced the byte-identical archive hash above. The fresh
source and codegen provenance verified. The whole-report value-adapter
certificate independently rechecked 195 declarations; the scoped
clear/admission and cost certificate independently rechecked 237.
The related source/proof regression group passed 82 cases, the actual
slot-mode differential and mutation subset 39 cases, and the runtime
source/ordering group 30 cases. These are distinct scoped checks, not
a union of disjoint tests or a claim that every project CI passed.
The former LLVM/Clang assembler-specific fixtures were unavailable
on this Linux machine (clang was absent); the owned-runtime archive
and real native callback witnesses were independently executed.

Ordinary control source SHA-256
`c7cf95a0f919d9a9ea30a8742dca8cb8236087a669f03582f4cdf7a1754d5de4`;
A binary `bad2c22a2f9ce7dec471499f8d3db82f636e53f722c01b873eaa35bd83b08547`;
B binary `b07614358a70d560537b0ca2f9ca041f0bce3ab006be994884b74ee548f05406`.


## Current exact value-only weak/finalizer ordering and redundant-work removal

The earlier fallback retained valid direct-value extension cycles with
weakrefs or finalizers, even when `tp_clear` could break the graph. A fresh
native witness confirmed four such cases all left the object live and
ran neither weak callbacks nor finalizers. This was a completeness gap.

The actual exact collector now admits the full readonly graph into the
existing early weakref and counted finalizer protocol. If an earlier user
window ran it revalidates held identities, rechecks the readonly graph and
settles newly pending finalizers before attempting raw clears. The TLS
value observation mode is disabled before any arbitrary callback.
Each eligible raw clear is preceded by a current pending-finalizer check,
rearming still-dead original identities, and silently clearing current
late weak targets while keeping the late window open. Later raw callbacks
can create weakrefs and they enter the same open late window. After
restoring both leases and rechecking the current readonly graph,
subsequent callbacks get the same fresh boundary. Pending new finalizer
work conservatively halts further raw attempts. The final verdict still
returns to writable slots before disposal; remaining opaque counted
edges retain their targets.

The current scope covers the exact collector under valid synchronous,
complete/unique C-extension ownership reports and existing graph/index/
stop contracts; it does not establish every arbitrary C extension
implementation or fully concurrent incremental direct-value traversal.

Actual Linux native proof tests (source-current owned archive SHA-256
`0b6d94da4fb2e54debfd94c03d54dd8dfedad887bab36d089171c610a584c9fc`):

| Case | Collected | Weak callbacks | Finalizers | Clear calls | Live after |
|---|---:|---:|---:|---:|---|
| Plain weakref | 1 | 0 | 0 | 1 | no |
| Weak callback and finalizer | 1 | 1 | 1 | 1 | no |
| Finalizer resurrects | 0 | 1 | 1 | 0 | yes |
| Finalizer creates a late weakref | 1 | 1 | 1 | 1 | no |
| First clear creates second candidate's weakref | 2 | 0 | 0 | 2 | no |

The witness checks actual weak targets inside callbacks, release of table
and world leases, original identity/retirement, and silent invalidation
of late refs. The prior value-clear native contract, terminal callback,
real interval timing and late finalizer regressions also passed (six
native test entries). The source-bound phase and cost certificate
independently rechecked 260 declarations: pending check, rearm,
silent preparation, unlock, call, restore, identity validation and
readonly recheck form the actual accepted cycle; no clear can happen
before late preparation, while stopped, or from a stale callback view.
The existing pure late weakref frame proof applies to the factored
target-store helper, with the open window retained until final closure.

### Proven removal of repeated scans in a graph with no raw clear candidate

The old scoped path checked the entire object roster on **each batch row**
once any raw-value visit was observed, even when the observed extension
was reachable and all garbage was ordinary list cycles. The current
source tests the actual clear callback and raw report first; then only
a real eligible raw probe scans pending work, followed by one rearm,
late-list scan and fresh graph recheck per admitted callback. Let
`N` be selected rows, `P` genuine raw probes, and `C` admitted
clear callbacks (`C <= P <= N`). With upper bounds `D` per row for
direct probe, `A` per pending scan, and `R+W` per admitted recompute,
rearm and late-list scan, additional work is bounded by

    N*D + P*A + C*(R+W) <= N*D + P*(A+R+W).

Opaque traversal, callback duration, allocator/lock waits and actual graph
size remain explicit parameters. For `P=C=0` the extra roster/recheck
terms vanish, rather than growing quadratically with unrelated garbage.
For a graph with N actual raw clear callbacks, repeated graph checks can
still be quadratic; the earlier direct-self-cycle worst-case remains.

Same original C source, verified owned old archive
`97d0b7235e6ad4d12a64004d4480f183cb94161b6fc1380a18cbb24ce64dd4be`
versus current archive above; six alternating process pairs per size,
one reachable external-owned direct-value extension, N independent
self-list cycles, complete exact collection elapsed medians in µs.
Both versions reclaimed exactly N, the extension remained live, zero
clear callbacks on it.

| List cycles | Old µs | New µs |
|---:|---:|---:|
| 256 | 867 | 222.5 |
| 512 | 2704.5 | 253 |
| 1024 | 10151 | 364 |
| 2048 | 39129 | 973.5 |
| 4096 | 161554.5 | 1081 |
| 8192 | 671886 | 2846.5 |

The 8,192-case reduction is about 236× for this explicitly reproduced
pathological mixed workload. This is not a general throughput claim.
[Source](reproducers/gc_cext_mixed_cost.c),
[raw pairs](evidence/gc/gc-cext-mixed-ab.json).
Source SHA-256 `c8b09cb6188bc1e015a89bb945ba3d526193a5ba3569abb267fbc169edf8db41`;
old binary `a1cf5b3d536aedfc833abe33ba36191300c1d2c58f894efed1faf29e136a6674`;
new binary `4c2b86cfc65e8479695bf856fa89ee08f1dbc7c4f1c8bf1c901d916fab2d9aeb`;
raw JSON `f8590e25fe07f1e5bad456f73b57a0a4b1fe972b5e90bb729cb1acad8c2d501c`.

Additional six A/A control pairs per large shape had median absolute
paired elapsed variation 16.1% (4,096) and 5.1% (8,192). Six new A/B
pairs per shape measured entire subprocess CPU (including allocation
and teardown, not only collection): 190.713→3.210 ms at 4,096 and
769.416→6.526 ms at 8,192, while measured collection elapsed was
188.130→1.046 ms and 769.768→2.606 ms. These repeat independently
the much larger change than the observed A/A variation.
[A/A CPU control](evidence/gc/gc-cext-mixed-aa-cpu.json),
[A/B CPU repeat](evidence/gc/gc-cext-mixed-ab-cpu.json).

The initial four-case failing native witness used source SHA-256
`12a39c4d4cdbfe08ca9da4a562c264fae33432c648218ff42d524ebdf196d60b`,
binary `ed7215ada8d8984bbd3f9a3a6371fc6ceda44874fd95beb42b87db45976893b8`.
The expanded five-case positive witness source SHA-256
`2e989bf4f5640fcd8b887cfc445e47c45f551f054f4bd52150d8fa559f34be4a`,
binary `fb6d9ce47f064ac1ecb38bcb8397dfe0df8bf9b0b9ec0e73fb47b400f54d9c6a`.
The [native regression source](../tests/python/test_gc_cext_weak_finalizer_native.py)
contains the expanded witness, and the independent weak-batch source
tests check that repeated silent passes retain their open-window token
and perform no heap allocation or callback ownership transfer.

### Automatic young and full collection: stopped-only direct-value traversal

The ordinary full collector previously treated an extension encountered by
the concurrent scanner as finished. The stopped fallback and young sieve
also used the writable-slot visitor, which cannot represent an addressless
`tp_traverse` value. This left the automatic collection paths inconsistent
with the manual collector. The full scanner now returns a distinct stop
request, retaining the current block/index/slot ordinal in subtract/group
and retaining the already popped gray node in mark. The worker's existing
stopped turn resumes that same scan; the extension callback reports its
values to the corresponding ordinary graph operation. The young sieve
uses the read-only edge visitor, with the same subtract/rescue value
operations for both report kinds. No writable address is fabricated.

The [source-bound stop/resume certificate](../pcc/proof/gc_cext_stop_resume.py)
checks the cursor preservation, completed-step transition and stable-view
stop-request count. Mutation controls reject treating the request as done,
dropping the gray identity, and omitting the worker stop. The theorem is
conditional on the existing worker ownership/stop contracts, stable view,
and valid terminating extension traversal; it is not a proof of all
third-party callbacks or all heap transitions.

Linux x86-64, parent `44b4027e5a60e95cf54bb59239cd4ad481372c0e`:
53 proof/source regressions, 5 separate sieve controls, 5 stop/resume
controls (some overlap the proof suite), and 10 selected native cases
passed. The stop/resume certificate has 207 independently rechecked
declarations; the updated incremental cost certificate has 496.
The [automatic native witness](../tests/python/test_gc_cext_auto_value_native.py)
was executed three times using the same fresh source-current runtime:
each run collected an otherwise unreachable directly reported self-cycle
in young, stopped old, and concurrent old collection (one clear and one
retirement per case). The concurrent case observes worker activity and
checks that traversal occurs with the world stopped. A separately rooted
extension directly reports a cyclic list: both stay usable with the root
present, then both are collected after dropping it (two objects, one
extension clear/retirement). The clear callback checks that neither a
world stop nor a no-park section covers it. These are positive and
retention controls, not arbitrary-extension coverage.

Source-current runtime archive SHA-256:
`60ec5996c86647b6b87b1219f2df3277864b12d6f63b449c2f58a57b38892b82`.
See [cost matrix](gc-incremental-cost-proof.md#automatic-extension-stop-request-cost).
