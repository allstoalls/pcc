# Join final positive-export admission to the graph verdict

The actual source's final `_retain_exported_views` pass reads each
candidate row at the memory left by the preceding row. A positive view
can represent an internal or pending-unlinked lease as well as an
external lease. This pass is therefore not the earlier external
lease-list root census.

The `Overlay` proof joins the typed physical array observations to
actual collector mark steps, with the *same* ending memory and mark
fuel for each selected retain event. A retained row's sampled unmarked
flag is obtained from its actual node word and the current scratch
state, not a second unconnected boolean. The candidate node/layout
identity and coverage by the stopped collection are explicit premises.
Skipped/dead rows do not change memory or flags. The sequential
witness proves both the actual source run and the augmented mark
predicate on that same result memory.

We reuse the existing mark-sequence composition by encoding retained
events as logical root tokens. These tokens are not physical lease
records, external lease counts, or distinct raw addresses. The proof
establishes that their predicate is exactly membership in the actual
retained-event sequence. Root soundness follows from tracked identity
and the same heap's tracked-implies-live premise, not from a fabricated
external lease. The combined theorem proves that the abstract retirement
of the resulting unmarked batch is sound, with the actual admission
loop's result. This does not yet instantiate the whole physical late
rearm / scalar selection / disposal program.

A nonnegative result implies there were no retain events. The overlay
then proves equality of both memory and mark function before and after
admission. In that branch the source need not rebuild weak-candidate
bits. The negative branch has a new mark verdict and must use the actual
raw rearm. The next proof must connect this conditional source branch
to the full physical scalar row selection and final disposal. The
global cross-callback heap realization remains an explicit obligation.

## Original Linux verification

Parent `7029b62a1a3c7e9bf2ba59c448a9a77e14eda738`; runtime unchanged.
The same owned threaded runtime archive SHA-256 is
`b7635c8656362601cf4f21a2a4ad2074d718cff5cb8cfcc815871719c14f254d`.

Seven native tests passed in 73.06 seconds, including 55 process trials:
five actual materialized admission runs, fifteen internal-lease/callback
routes, five concurrent lease-roster processes (128 stopped cuts each),
fifteen memoryview retirement/publication/admission runs, and fifteen
managed-buffer callback/retirement routes. These exercise the real
source runtime and ownership/callback ordering; they do not replace
the formal premises of arbitrary heaps.

The project checker accepted 1,396 declarations across 38 modules;
independent certificate recheck accepted 1,538. Certificate SHA-256:
`173394609ed5d25ff36ddf29f8dcb544eace04d7d8361e79bbdb4d7a8b166226`.

Nineteen adjacent source and rejecting-proof controls passed; three
standalone independent-certificate cases were deselected in that
source-test run. The overlay certificate was independently checked
directly as described above.

The [conditional final preparation and disposal proof](gc-final-view-control.md)
connects both no-rearm and raw-rearm branches to the actual selected
scalar loop, fresh post-callback source recheck, late weak cut and
physical disposal with their explicit final-heap premises.
