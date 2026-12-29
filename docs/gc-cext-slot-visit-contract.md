# C-extension GC visitor contract, original gap, and scoped repair

## What is proved and what is not

The current supported address-bearing traversal is the PCC
`Py_VISIT(field)` route: it supplies the real owning field address to
the sentinel-aware adapter, which dispatches the original slot
visitor with role 1 and its original context. The actual two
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


## Scoped value-only clear implementation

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
