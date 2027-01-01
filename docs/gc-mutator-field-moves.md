# Ordinary mutator stores are allowed heap-ownership moves

A retaining write to an actual counted pointer slot first acquires
the new reference. At publication, taking out the old strong edge
transfers its count to the displaced-owner obligation; giving the
new retained reference to the slot transfers its count back to the
strong edge graph. Take and Give do not change header counts.
Finishing drops the displaced credit, or that credit stays live
while a deferred release is outstanding. These are allowed Run
moves, so the completed operation preserves Sound. The proof also
covers new-only and old-only counted edges and the shared same-object
retain/drop case; the private same-value fast path leaves state
unchanged.

The source check binds the private retaining store and the shared
fast path: retain, lock/read/store/unlock, then release of the
displaced value. The real original Linux test replaces and clears
an instance field in single-thread and active-peer modes, including
self replacement, and checks both exact object-header counts before
and after each store. Both isolated child cycles subsequently retire
once.

This constructs an ownership-history segment for ordinary valid
counted field stores. The graph-lock StorePlan path, root-without-
count paths, caller validity, immortal or tagged non-counted
values, all allocation/foreign protocols and the physical snapshot
agreement still have to be composed with their own contracts.
It is not a complete proof of all mutator code.
