# Disposal plan after callback identity revalidation

A callback can untrack, retrack or otherwise invalidate a node that
was saved before releasing the world. The actual revalidation accepts
the row only when fresh index identity, current owner and hold bit
agree; empty/dropped cells are explicitly nulled. A physical
RecordsWords witness carries the observed result of that check.
It produces StableRows, whose only choices are a null row or a
validated tracked object's node/owner words.

The plan is constructed by traversing those rows in their actual
order, using the uniqueness of revalidated identities. A hole
does not change the already-disposed prefix. A retained object gets
its plan entry from the physical row, and prefix freshness follows
from uniqueness; the final retired set is computed, not supplied
independently. The proof has no constructor that silently treats
a stale non-null node as a live row.

The source projection pins the actual check, nulling and ownership
handoff. The previous native mixed validated/dropped callback test
checks release of the real surviving object identities. The physical
RecordsWords observations and actual stable post-callback heap
correspondence remain obligations. This does not certify an
arbitrary callback mutation or the complete GC.
