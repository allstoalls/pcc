# Normalize list storage before proving slot separation

A list's payload can be a raw allocation or the 32-byte inline tail
of a newly allocated 72-byte object. In the latter case the visitor's
items pointer is an interior address, not an independent allocation
identity. The canonical slot is At(owner,40+i*8); the external one
is At(raw,i*8). This matches the source constructor and its pointer
visitor.

Under a live managed-object inventory and a unique raw-allocation
owner map, two distinct list owners cannot share the same containing
block, including the mixed inline/external case. The proof constructs
the replacement backing after successful allocation and publication,
retires an old external allocation's ownership entry (but not an
inline tail), and proves all other backings are still valid. An
allocator-fresh raw address and the source's guarded transition
are explicit prerequisites; the theorem does not assume that
different child pointer values imply different physical slots.

The source test checks both list growth routes: copy before pointer
publication, clear the old inline storage and free only the retired
external buffer. Eight source-model cases and the original Linux
native inline/external growth, slicing, sorting and collection
witness pass. This closes the local ownership-map transition under
its allocator and lock contracts, not the global allocation
correspondence for every runtime object family.
