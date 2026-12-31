# Actual final view preparation and physical GC disposal

The preceding positive-export admission overlay proved the real mark
verdict, and its nonnegative result's unchanged-memory and unchanged-
flags frame. The final source helper has three different branches:
zero returns immediately, positive runs the scalar preparation loop
without raw weak-candidate rearm, and negative executes the actual
raw rearm before running that loop. The exact source translator now
extracts both the conditional entry and the final candidate-array
selection loop, with the scalar source call explicitly parameterized.

Each final row is classified by the actual array/owner/flag/tag words.
The source loop only calls preparation for a live, unmarked memoryview.
Typed row selection uses the prior physical observations, one exact
array index at a time. A selected row has its actual view identity,
resolved scalar row and source-call equality in the same memory.
The loop proof threads every result memory to the next position and
produces the already-proved scalar preparation frame as an output.
Skipped rows perform no scalar write.

The actual scalar source call is also translated: it tests stopped
epoch sign and acquire export count, reads the actual base word,
dispatches storage according to the actual base tag, reads/decrements
the positive storage export count, and invalidates the start pointer.
The source load and class payload layout dependencies are pinned.
A same-memory resolution witness for the subclass payload is still
explicit. The actual scalar call's exact ending memory equals the
existing proved scalar preparation projection; no arbitrary callback
writes are assumed to preserve ownership. A direct bytearray base
and ordinary bytes/null dispatch use the actual type tests.

The conditional composed theorem transports the original counted/
weak-candidate witnesses through the proven unchanged frame on the
zero and positive branches, rather than asking for a new unrelated
verdict. The negative branch uses the physical raw rearm result and
its exact weak-candidate rule. All branches supply the node mark
frame to the real late weak-target and physical disposal proof. The
end-to-end tail starts with the actual fresh post-callback recheck,
then executes the physical external lease-roster marking and final
positive-export admission, conditional rearm, actual selected scalar
loop, late weak cut and physical disposal. The augmented root set,
same final `Prepared` heap and hold/layout witness, real payload
resolution and late auxiliary footprint remain explicit premises.
In particular this does not realize arbitrary callback-state heaps
or prove every resource path in the GC.

## Original Linux actual runtime verification

Parent `1227a7c0378fb5e439e2af6b0c810316a95f6d49`; runtime unchanged.
Owned threaded archive SHA-256:
`b7635c8656362601cf4f21a2a4ad2074d718cff5cb8cfcc815871719c14f254d`.

The real final helper is exercised on actual materialized subset nodes
with a unique candidate array. With no selected view, it does not
change either start or the shared payload's count. With a real active
buffer, the negative branch re-arms weak candidates and prepares only
the independent unexported view, decreasing the count by one. After
the real buffer return, the positive branch prepares both views,
decreasing by two without rearm. The actual base words stay intact.
The diagnostic subset and scalar words are restored before resuming
ordinary execution; the test does not expose a manually partially
cleared object to mutators.

A separate full-collector native route exercises the early weakref
callback retaining a graph in the same batch as an independent dead
bytearray-subclass/list/view cycle. The first real collection retires
exactly the callback owner plus the three disjoint objects; it returns
the independent payload's exclusion to zero, nulls that view's weakref
and permits its payload to grow. The callback-retained graph and basic
weakrefs survive. After the real external buffer returns the remaining
eight graph members are collected. The full collection was not
instrumented to assert that the *final* admission result was negative:
earlier external-roster marking can already retain the graph.

Two source-bound native tests passed in 18.34 seconds: five direct
conditional helper processes, and fifteen complete collection processes
(five each of no callback, late callback, mixed early callback).
Final ELF SHA-256:
`8f94b6e9676eb7ec0508fdac621d6846d2eb177749dfe1e72a7d44320398c390`
and
`b6716ee9563b6fd664d4d48c63077ac61003d17c6e65ab61b2e5e4cfd8d7a400`.

Ten exact-source and mutation controls passed, including wrong branch,
removed rearm/preparation, changed selection, changed owner pointer
load/type dispatch and wrong scalar decrement.

The project checker accepted 2,133 declarations in 66 modules; the
independent checker verified 2,388. Certificate SHA-256:
`6b14541d8958e00219715d22035871220c6147a990f7619c9bbfec065a2a7bff`.
The independent-certificate pytest case was not counted among the ten
source controls. The certificate was checked directly, and the
post-roster candidate coverage is derived from the proved growth
of its physical marks, not from a second unrelated coverage premise.

The [native payload resolution proof](gc-view-payload-resolution.md)
derives the scalar subclass storage identity from validated native
instance classification and actual sealed class geometry. The
managed-pointer registry read and final same-heap realization remain
explicit premises.
