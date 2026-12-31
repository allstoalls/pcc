# Deferred GC close of a linked native FILE text wrapper

The native FILE recode path can replace the old native text layer with the
project's linked TextIOWrapper. The native parent then owns its close right.
Previously GC-driven native close propagated its mode into a native lower,
but invoked the linked wrapper's ordinary close directly. Its flush and
close could therefore bypass the native lower's active-operation count.
In an exact-source host model the old parent called the ordinary close
hook with a real lower descriptor and an active count of one. The model
intercepted physical close; no unsafe old native concurrent I/O was run.

## Admission and ownership

A native FILE now occupies 96 bytes. The existing lower and dictionary
owner slots (56 and 64) are retained. Slot 72 is a third traced owning
reference, to the private linked wrapper while deferred. Words 80 and
84 contain the active count and close mode; word 88 records the logical
close execution identity. All constructors initialize these fields.
The fixed owner direct/sliced walkers and disposal cover the three
owning slots, not the scalar words.

GC close of a native parent with a published linked lower calls the
project's private TextIOWrapper._native_gc_close, not ordinary close.
The wrapper passes its actual native buffer and itself to the reservation
function. With the graph lease held, it snapshots and roots at most three
native layers and reserves the same counted wrapper on each. If any
layer has admitted I/O, the reservation is pending; new admissions and
native layer changes cannot bypass it. The collector returns without
waiting. A root on just the active raw layer therefore keeps the linked
wrapper live even after its native parent has disappeared.

The final guard release revisits pending wrappers from retained fields;
only when every layer is idle can it claim exclusive close. The claim
permits guarded flush/write only on the logical closing execution
(native thread or virtual thread identity, not just carrier identity).
The ordinary wrapper close runs outside the graph lease. The callback
can flush remaining encoded bytes and retire the stream. Cleanup
transfers the retained wrapper edges out of the layers under the lease,
then drops them with the registered wrapper hold still live. A competing
request for the same in-flight wrapper cannot claim a second close.

This is a private single-wrapper/group contract for the native parent's
published recode result. It is not a claim for arbitrary independently
created wrappers, competing foreign wrappers on the same native lower,
external mutation of private buffer attributes, or whole linked Python
operations between native lower calls. Explicit concurrent
close/reconfigure/detach and foreign callback semantics are not generally
proved. The prior inactive FILE retirement and native recode proofs are
still distinct. The bounded layer walks have at most three admissions,
not a wall-clock limit for close or the callback.

## Proof and execution evidence

The source extractor binds the native parent GC dispatch, the linked
maker and private close entry, the native guard/reservation/cleanup,
the fixed owner slots, the counted reference and registered frame
primitives, graph lease and logical thread identities. The project
proof checks pending admission refusal, the no-busy claim, exclusive
logical identity and reference-owner balance. Induction checks one
logical close right across arbitrary modeled request/finish histories.
The registered/count-owner composition uses the actual collector
reclamation verdict and the slot-72 edge. Exact ownership, legal source
identities, synchronization and stable graph premises stay explicit.
This is neither a proof of external system-call completion nor global
GC correctness.

Original Linux x86-64, exact parent:
`0f20492808eb35da1e9da7b90db97e02db7aa105`.
Threaded atomic parent archive SHA-256:
`e5216453635beb7b18ef78a3ea7eb1f8ce6cdca68321f4e36ab014332a479c4f`.
Rebuilt candidate archive SHA-256:
`b7635c8656362601cf4f21a2a4ad2074d718cff5cb8cfcc815871719c14f254d`.
The official runtime builder reused verified build steps from this
checkout; stale source-dependent steps were rebuilt and the resulting
archive admitted by the native test harness.

The final pcc0 native program (ELF SHA-256
`fd5f274c05bf7346d1510a0c067f79fa96334e3a3ea6077cfe2fb63806fa209c`)
uses os.fdopen/open and reconfigure to cp1252, not a synthetic
linked close. An unreachable cyclic native parent has no program owner,
and a real blocked pipe reader holds only the raw lower. Three collections
return while the reader remains blocked; the lower descriptor stays valid.
After supplying two bytes, the caller receives the exact bytes, and
the descriptor has been retired. The idle control writes and buffers
non-ASCII data, then verifies the encoded bytes after GC-driven close.
Three processes at each provenance probe 0 and 2 complete ten blocked
and ten idle cases each (60 blocked + 60 idle). Earlier native linked,
active-native and recode-custody tests passed together (three pcc0 tests).
No pcc1 variants ran.

The combined project checker accepted 1,478 declarations in 44 modules;
the independent checker accepted 1,582. Certificate SHA-256:
`df197f0005a78a092802018e1e713bb04563be7a8bb26ecb17ddd711109ca4b4`.
The source-model suite passed 49 checks, including reserved-wrapper
ownership, close-owner identity, deferred/idle physical close and the
updated three-slot ownership matrix.
All 82 selected proof/source controls passed: 81 passed together, and
the remaining numeric mutation passed when corrected to preserve the
three-call source grammar (rather than deleting a call and testing the
unsupported-control-flow path). The six additional checker tests are excluded from this 82-test count.
The combined kernel/export/recheck above includes linked I/O, native I/O
lease, inactive FILE retirement, recode custody, and their dependencies.
The linked-I/O standalone independent-certificate regression also
passed in 172.20 seconds on this Linux environment.

The subsequent [direct native-open fallback proof](gc-file-open-linked.md)
covers the private TextIOWrapper returned directly from linked open/fdopen,
including deferred finalization from both cyclic and last-reference
paths. Arbitrary independently created wrappers over native FILEs remain
a separate ownership question.
