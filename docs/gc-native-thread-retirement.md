# Native Thread cycle membership and counted post-resume retirement

A native Python Thread owns the callable, args and result at offsets
24/32/40. Its constructor used to omit tracked membership. The owned
baseline creates an unstarted Thread whose args tuple owns a list which
owns the Thread; explicit collection after all three external owners are
dropped reclaimed zero and left the Thread managed. The object can also
publish its result on a different OS thread without holding the incremental
scanner's graph lease.

The successful constructor now calls the existing tracked registration
after both raw primitives and the counted fields are initialized.
Allocation/primitive failure does not register or return a partial object.
The concurrent scanner requests a stopped visit for Thread; it retains the
same node/cursor rules as the other mutable slot families.

Tracking alone would be wrong: the collector's direct disposal fallback
would forcibly free the wrapper without retiring its raw primitive
resources. Calling Thread's ordinary deallocator with the table and world
held is also not justified: detachment can acquire the OS handle state
mutex. Thread now joins the existing deferred-counted disposition predicate.
Cleared incoming edges to a deferred Thread are really decremented rather
than skipped; its actual positive collection hold remains. A still-dead
Thread uses the same private survivor marker as a C extension, but the
release arm dispatches to its own typed termination watch. The actual
survivor tail drops all inherited table/world levels first.

The normal start handoff retains the wrapper before invoking the OS start
and either returns that reference on failure or transfers it to the
callback. A running callback also roots its arguments/result. The callback
returns the handoff only after its runtime body marks finished. The OS
trampoline may still be publishing its handle result or completing TLS
teardown at that point. Its existing locked final transition allocates raw
handle ownership to exactly one of the detacher or child; it does not need
the wrapper after the callback. By using the existing ordinary Thread
destruction **after resume**, the collector never enters that handle
lock while holding its stopped world.

The Thread-specific TLS-local stack watch accounts only for completion of
the selected hold's typed deallocator, after conditional detachment and
condition/mutex retirement and before managed storage retirement. It is
restored to the prior watch after the drop. A nonmatching deallocator does
not change it. Another legitimate retained owner prevents last-decrement
destruction, producing zero completion; address reuse is not checked by
dereferencing a retired pointer. The terminal note identifies resource
retirement through the ordinary typed path, not a guarantee about
arbitrary OS error, scheduler progress or raw allocator failure.

The source-bound registration proof calls the actual generic ordinary
tracking child with its stable exclusive carrier, fresh flag word and
in-room positive young policy log premises. The composed disposal proof
rechecks the new shared deferred-kind predicate, counted clear, selected
survivor and release model. The independent Thread projection binds actual
constructor/start/handoff, worker, terminal watch and OS handle retirement
source, actual stopped scan, counted deferred-disposal and full stop/table
tail. These are scoped proofs; the complete GC/runtime refinement and
hard wall-clock pause bound remain open.

## Linux native verification

Before/after archives and witness were produced on the original Linux
x86-64 host at exact base `2499f98f0afa2b435cdecadb3cae98190ae60785` with
threaded atomic counts and owned compiler/emitter. Five baseline
repetitions showed the unstarted cycle was retained (tracked=0,
collected=0, managed=1). Thirty repetitions after the change exercised
four branches each: unstarted, started/joined, finished/unjoined, and
external roots dropped while a worker was active. The active branch
first runs exact collection while the worker retains the actual handoff,
requiring the wrapper to remain live; then the worker finishes and the
cycle is collected. All 120 scenarios reclaimed exactly three objects
(the wrapper, tuple and list), repeated collection returned zero, and
the wrapper was no longer managed. Every live-node probe requested a
stopped Thread scan. Selected prior private-frame, channel,
exception/iterator and native Thread regressions also passed.

The composed certificate checked 1,864 kernel declarations and
2,135 independent declarations; the Thread certificate checked 1,356 and
1,494 respectively (overlapping closures, not added). The prior tail,
extension and source-bound scan tests passed. No hosted CI was triggered.

| Artifact | SHA-256 |
|---|---|
| Prior runtime | `03845c4a33cc293430c4cc856eed0348962383267b5be61e01787825f5d477d5` |
| Final runtime at measured base | `1921117866a4449cdf129d9c27648487386b529bc03047c86d72a0601a8b3b47` |
| Witness source | `5c3a032dd0d977c9841d619a2531199463d85b66c1eca980b08d4a47d8e31944` |
| Prior binary | `f4824812e9155bda8874edbdd7d67e0cb1619cc40854ed048ce273a67486fe11` |
| Final binary at measured base | `77b33e79eb949f5d14a1c885936abe12c04af74da96dda68a49cf9d8b2d70b16` |

During verification unrelated compiler commits advanced main to
`548037e43883c156132da6d8f96c117f89f17486`. The changed GC source and proof
files had no overlap. The old runtime archive was correctly rejected
by the current-codegen admission check; a fresh archive was built at the
new parent with the identical GC source. Thirty additional repetitions
of the same four branches passed with that newly admitted archive,
including actual stop admission and exact collection counts.
The paired baseline above remains explicitly tied to the original
compiler/source snapshot; the revalidation below is a separate
current-codegen check, not a performance comparison.

| Revalidation artifact at new parent | SHA-256 |
|---|---|
| Runtime | `b0d490dcf09066b43934cb7ec4a00446cfee926e68b8d06a723af9cb6316c803` |
| Witness binary | `cc7749ee0cf29a11b2727160c031614076c164209e33b55e5c3e31efa98c7e19` |
