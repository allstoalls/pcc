# Constructing the fresh quiet disposal contract

Instead of passing an independent disposal plan, reference list,
type-tag frame and cleared-child list, the fresh whole-view branch
constructs them from a single physical snapshot. The canonical deal
uses the observed memory, roots and header counts, the owned/base
partition of its physical Reads, exact `frees`, exterior-source edges
and a computed final membership set.

The candidate rows have a `Row` witness; matching owner and tracking
observations yield Spread. Uniqueness proves that each plan prefix
has not disposed of a later member. Initial memory preservation
is reflexive and there are no prior cleared slots. The same physical
Reads supplies Cuts: a separate FreshCover supplies the ordered
clearable addresses and their non-repetition, but not their counted
children. FreshRows feeds this construction through the candidate
array. Exact current filtered membership proves that any directly
freed object appears in the actual batch, rather than assuming the
corresponding condition again.

This assembles a Prepared witness for the no-hole fresh branch from
the source-bound components. It is still conditional on the
production snapshot/allocator agreement, full real slot and edge
enumeration, actual slot freshness and closing observations, raw
array room and the maintained heap's soundness. In particular the
complete caller proof must supply these physical witnesses across
the flag/hold and quiet weak-reference phases. A revalidated callback
array with holes has a different plan. Do not treat this theorem as
the complete GC, a proof of every mutation, or a wall-clock pause bound.
