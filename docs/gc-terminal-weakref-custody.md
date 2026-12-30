# Terminal weak-reference callback custody

The terminal invalidation path is different from cyclic weak-reference
callback preparation. A terminal queue first prepares all rows and
retains the exposed weakref (or its wrapper). Within the graph transaction
it clears target links and transfers each non-null callback from the
owning weakref field to its previously empty private queue cell. This
transfer is a take, not a retaining copy. It leaves the physical callback
count unchanged. The terminal invocation branch borrows the detached
callback from that queue; all terminal rows stay owned until their calls
finish, then retirement releases each callback and its weakref hold.

The full concurrent batch holds the same graph lock across its
subtract/mark/group slot visitor. The weak target is role 3 (not a
counted edge); the callback is role 1. The plain callback pointer load
is therefore protected from the terminal transfer by the graph lock,
not by the weakref's own lifetime alone. The public callback accessor
also reads and acquires its new reference under that lock.

The new source-bound certificate connects the actual queue and batch
bodies, bindings and layout to the physical graph-lock exclusion theorem,
the arbitrary finite queue transfer/call/retirement count theorem and
the existing exact marked-graph verdict. In particular, the moved
callback's private counted owner is an outside reference for a nested
exact collection: under that actual owner-count correspondence the
callback cannot be reclaimed while the terminal row owns it. The
callback field is empty in every prepared row before the first
invocation, all callback and weakref holds remain throughout the
invocation phase, and all original callback tickets and holds are
debited once at retirement.

Scope: this is a proof of the successful terminal queue path under
distinct live weakref identities, a complete/disjoint directory and
late-list selection, fresh private records, valid physical reference
counts and actual graph admission. It does not prove those directory
premises, arbitrary user effects, all allocation failures, cyclic
callback scheduling, or the full GC synchronization boundary. It
does not introduce a runtime change or make a performance claim.

## Original Linux x86-64 evidence

Runtime/compiler sources built on `7d7a41b66d479fb035ece17a0a5d97402a3a45cf`
with threads and atomic counts. The publication parent
`90f139f8a871792538140b7a3f4a87577ae752f8` changed only a separate
benchmark JSON file. Runtime archive matched the previous independently
rebuilt archive byte for byte.

The new native pcc0 fixture observed a running background full cycle,
64 terminal target lifetimes, two callback invocations per target in
newest-first order, cleared weak target and callback attributes, and
all 12,000 independently anchored self-cycles intact after collection.
All 33 executions of the final binary passed (4,224 callback
invocations). Earlier fixture versions could miss the full cycle
because their workload or polling allowed it to finish before the
observation; this is not a runtime assertion failure in the final
fixture. The final workload anchors genuine cycles and retries active
cycle admission without assuming a scheduling or pause bound.

Two additional existing native tests passed (terminal sibling mutation
including reentrant GC, and a cyclic weakref/finalizer). The composed
certificate checked 863 declarations and independently rechecked 876.
All 52 final focused proof and actual weakref body tests passed.
The larger attempted sweep is not a completed test run: a worker exited
and the sweep was interrupted. Six isolated slot/LLVM tests could not
run without clang on this Linux host. Neither is counted as a success.

| Artifact | SHA-256 |
| --- | --- |
| Owned runtime archive | `b1cd25d89838f553e2080dd59fda2e3e25eb34337a5a510ab875f7e2eff002cb` |
| Composed certificate | `ddb7fd6e479c0460a5a898f2848d12ab26c0675b5292273a5004cf6d29789cc2` |
| Native fixture program | `2f0b43456264ffb7ac5fa00ec6a0c0a2a34cdc64f1d153009bd7c45aa7589063` |
| Native binary | `a269d901c057cc304e06d77e88157f0f0aefe978ba3f60aed85c97f22aa65b3d` |

No hosted CI was triggered.
