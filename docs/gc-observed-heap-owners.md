# Observed header counts and disposal ownership

The stopped whole-view recomputation copies the object header count,
minus its collector hold, into the node scratch counter. Each admitted
strong edge subtracts one; role-three borrowed metadata does not
subtract. Recheck performs the same initialization on the revalidated
array, with edges outside the batch remaining counted owners.

The abstract disposal heap previously accepted its external count
function independently. The new `observed_deal` constructor derives
that function from the snapshot's full edge roster, header count and
actual collector hold. For an object with total count C, counted
incoming edges I and collector hold H (zero or one), its residual
external credit is C − I − H. If I + H ≤ C, the reconstructed count
equation is exact. If the actual external owners E also satisfy
E + I + H ≤ C, residual credit is at least E. This latter property
protects outstanding external owners even if some credits are
conservatively left in the count.

Under the explicit liveness witnesses for all edge endpoints, nonzero
counts, roots and holds, the constructor supplies `Sound[before(d)]`,
the heap-safety component used by disposal. The source projection checks
both actual header loads and the subtract visitor, including the
borrowed-role exclusion. A native test checks real headers and scratch
counts on three and five repeated self edges; the separate external
root distinguishes the two verdicts.

This is a count-equation bridge, not a conclusion that every runtime
count or visitor is correct. The full stopped snapshot still needs a
proof that the physical ownership protocol supplies the lower bounds
and all of the liveness and complete graph witnesses. No performance
result or count of complete GC proofs is inferred from this bridge.
