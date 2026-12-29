# C-extension GC visitor contract and a confirmed completeness gap

## What is proved and what is not

The current supported address-bearing traversal is the PCC
`Py_VISIT(field)` route: it supplies the real owning field address to
the sentinel-aware adapter, which dispatches the original slot
visitor with role 1 and its original context. The actual two
`Py_VISIT` macro definitions, bridge ABI, registry/visitor functions,
and generic clear visitor are source-bound.

A direct value-only `visit(child, arg)` calls the sentinel itself.
That function currently returns zero without visiting anything.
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

## Reproduced on the real runtime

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
cycle acceptable. This remains an open production compatibility issue.
The project kernel checked 148 declarations and the independent
checker rechecked 150; six source/negative/certificate tests passed.

## Required repair boundary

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
native reentrancy/resurrection controls before deployment; this
document does not claim it is implemented.

The existing owned-runtime extension terminal-callback/resurrection
integration witness also passed on this archive, confirming the
address-bearing path is working independently of this value-only gap.
