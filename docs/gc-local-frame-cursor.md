# Local activation-root arena cursor lifetime

A stopped local-frame visit takes the following descriptor before calling
its visitor. The owning thread can remove a later descriptor during a
nested operation; the saved cursor must not name a recycled entry.

The actual leave path clears its active bit, slot and signed count, but
leaves its next link intact. When visitor depth is positive, the entry
joins the retired list at arena offset 40, not the reusable list at
offset 8. The allocation path takes only the reusable head or a fresh
entry in a chunk. Nested exits preserve the retired list; the outermost
exit drains it to reusable entries after all its cursors have returned.
The chunk geometry places each 80-byte descriptor in its own cell within
the 20,512-byte allocation. Owned and borrowed passes use the sign of
the count; a withdrawn descriptor is skipped by both.

The source projection binds the actual enter/take/leave/visit/destroy
bodies, the per-thread native root walk and its marking visitor.
The checked list theorems preserve the absence of a retired cursor from
the reusable list, show that it can be reclaimed by the free list only
at outermost exit, and prove descriptor non-overlap. They assume a
well-formed active/free/retired partition, valid thread-owned entries,
fresh allocation, and a valid nonwrapping nested visit depth. They do
not assert a newly registered root during an arbitrary callback is
already included in the original marking snapshot.

The actual source-body regression removes the next descriptor during
the outer visitor, allocates another local root, performs a nested
walk, and verifies that only the outermost return releases the removed
entry for reuse. The native stopped-world regression exercises the
same sequence through the real runtime on Linux. This closes the
cursor reuse cut, not the global root-set/count correspondence.
