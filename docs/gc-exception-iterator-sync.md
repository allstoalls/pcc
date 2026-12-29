# Exception cycle admission and mutable iterator/exception scanning

## Missing exception registration

The ordinary exception constructor finish called
`pcc_gc_publish_initialized`, which is a no-op in the one-collector runtime.
It did not register the completed exception in the cycle collector.
A subsequently assigned cause or context can close a reference cycle even
when the original exception's arguments were scalar. An initialized object
in the allocator's exact provenance index is not necessarily in the
collector's tracked census.

The owned Linux baseline confirmed the missing registration: two ordinarily
constructed exceptions retaining one another through cause/context reported
both untracked. Dropping both external owners and running exact full
collection twice reclaimed zero; both remained managed. Explicitly
registering the same live objects (without changing their edges) made exact
collection reclaim both, followed by zero. Thus this is a reproduced
reclamation defect, not only a static suspicion.

The common successful finish now invokes `py_gc_track` after class/message
initialization and publication, while the result is still rooted and before
the owned-result handoff. All four ordinary constructor routes use this
finish. The failure path still discards the unreturned object without
registering it.

The source-bound exception registration certificate checks all four callers,
the initialization and success/failure branch order and the actual
registration call before root leave and take. It calls the previously
checked, tag-independent ordinary tracking operation and derives the
registered header word, count/log transition under the same stable-carrier,
fresh-header, positive-young and in-room existing-log premises. It does
not pretend to model all surrounding diagnostics or arbitrary allocation
failure/concurrent tracking interleavings. The existing constructor model
now also checks a single registration event on success, rooted initialized
input, and no registration on allocation/string failure.

## Mutable slots after initialization

The exception cause/context/dict stores and iterator exhaustion stores do
not all take the collector's graph lease or a common owner lock. In
particular an exception setter's old-owner decref may invoke a finalizer,
so blindly holding a collector lock around the retaining store is not
a justified replacement. A retained owner protects object identity but
does not synchronize these slots. The old scan admitted both object
families to the worker. Both tags now request the same stopped bounded
scan as the already-proved private frame and scheduler families. Ordinary
list and dict scans retain their concurrent route.

The source-bound admission certificate binds actual constructor and
mutable slot paths, the tag dispatch, stop request, and existing cursor
preservation. Each exception has seven physical pointer positions; native
iterator shapes have one or two (depending on watching flags). These are
bounded positions, not a guarantee of wall-clock pause duration.
Other ownership and synchronization obligations remain, including the
ordinary native Thread's constructor tracking and OS-handle retirement.
Do not infer whole GC correctness from these cuts.

## Verification on original Linux x86-64

Exact baseline commit: `f92237466b7a3dfa4cc477882cc21d2a9e9773ad`. Both
runtime archives were compiled by the owned backend on that host,
threaded, with atomic reference counts. The same C source exercised the
real constructors, owning stores, tracked census and live incremental node
entry. Ten baseline repetitions confirmed the two-member leak and
manual-registration recovery, and concurrent admission of exception,
iterator, dict and list. Exception membership for that route probe was
explicitly installed in the baseline so its live node was available.

Thirty final repetitions reclaimed both ordinary cyclic exceptions, with
a zero repeated verdict; the actual exception and iterator node requested
a stopped scan, while dict/list stayed concurrent. A real worker completed
a cycle concurrently with iterator exhaustion and cause/context changes.
The live causes and dict remained correct, and two other exceptions
constructed through the alternate ordinary routes were reclaimed exactly
once each after their roots were dropped. In 23 cases the young verdict
reclaimed both, in seven the exact full verdict reclaimed both. Both repeat
verdicts were zero in every run. This appropriately permits an old object
that became unreachable after marking to survive a young-only verdict.

The registration certificate checked 1,330 declarations and the
independent checker rechecked 1,470; the updated scan certificate checked
508 and independently rechecked 525. These closures overlap and their
counts are not added. 112 selected formal/source/model/emitter/native tests
passed (including the constructor failure controls, original native
exception-state/dict/uncaught-chain and dictionary/set iterator controls,
and previous private-frame/channel tests). No hosted CI was used.

| Artifact | SHA-256 |
|---|---|
| Prior runtime | `ee1e20986892fba3b704930d6911410c8dcd7f6c45d097ccde41f5fa4d08c53a` |
| Final runtime | `513dd5ff222ab476596346f61bbc7ce266ff4003000920a84cc1d31d725092e9` |
| Witness source | `63d3ebd537552a8934b692d6592ee4e3f2f50b5a380009e58ef0db9ea018f917` |
| Prior binary | `f359966e7142b6f8098e3b7e0e540237928a4b46bf77e6c3489ae6541b70a930` |
| Final binary | `fed0da06b2d1ddb6374294ea911ca1e622516ad8d0cf019dec40b065a58f33d1` |
