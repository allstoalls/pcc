# Fresh whole-view census uniquely selects each disposal candidate

The disposal preparation record `Prepared[d]` previously required
`Once(d.items)`: a node can occur in the batch at most once. This is
necessary for the actual per-member hold and retirement accounting. For
the successful fresh whole-view case, that particular premise can be
derived rather than independently supplied.

The source-bound `Materialized` induction starts with the empty view.
A duplicate census row preserves the current roster. A successful new
row requires an absent object key, and the existing registry exactness
theorem then excludes that object from the prior roster. Induction
therefore derives `Once(as_batch(result.items))`. The actual
`picked` filter cannot introduce duplicates: membership in its output
requires membership in its input. The `Picked` witness from the
actual selection loop identifies the physical array, and the equality
between its selected items and the disposal batch transports the
derived uniqueness to `Once(d.items)`.

This closes a same-view fresh whole-heap batch premise only. Other
`Prepared[d]` premises, subset/borrowed-view roster formation,
callback revalidation across changed heaps and full root/count
ownership remain obligations. The existing source projectors must
continue to match the actual census and disposal loops. The native
regression strengthens the existing census/collection fixture to
require exactly one isolated cycle retired and no further retirement
on the next collection, retaining a separately rooted cycle.

The callback revalidation branch has a second preservation step.
The source records the original held object, never trusts a stale
node, and validates the fresh current lookup against that identity.
A validated row names the original object and a rejected row is
replaced by a blank. Thus a revalidated batch can only lose objects;
the original uniqueness theorem transfers to `Once(current)` through
the actual capture and revalidation correspondences. The records'
exact relation to the physical arrays across callback windows and the
separate dropped-hold release suffix are still explicit runtime
premises.

The combined `callback_preparation_once` theorem takes the successful
fresh materialization, its selected roster, the observed original
callback capture and actual revalidated roster equality, and produces
the particular `Once(d.items)` consumed by disposal preparation. One
independent certificate covers the three composition modules. Neither
new proof manufactures the rest of `Prepared[d]` from that uniqueness.
