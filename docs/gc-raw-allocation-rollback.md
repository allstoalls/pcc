# Ordinary GC allocation: private raw rollback

The ordinary allocator initializes a fresh allocation before exact
provenance publication. A zero result from
`pcc_allocator_object_publish_fresh` selects a non-object-cell allocation.
Its caller still owns the allocation; the ordinary registration operation
does not transfer an initial reference into a caller's registered root.

The managed-pointer index may fail either to create its first table or to
grow an existing one. In both cases the actual insertion returns before
writing the new key or count. A failed rehash does not publish its
replacement table. This is distinct from a duplicate (nonnegative) result
or failed object-cell publication; neither is permission to free storage
that could already be registered.

On the negative raw registration result, `pcc_gc_alloc` now frees the
private mapping and returns NULL. The diagnostic allocation-size note
follows successful publication. The source projection checks the
allocation's exact control-flow cut, allocator origin/publish/free
functions and managed-key registration/insertion bodies against the
existing managed-pointer insertion extraction. The proof combines
initial-table and growth failure with release of the private block in the
collector memory model. It deliberately leaves physical allocator
realization, the initial exclusive allocation and absence of an existing
key as premises, and does not claim whole-heap equality across arbitrary
callbacks or unrelated allocator-cache changes.

The source-body test executes both failure cuts with a controlled registry
allocation failure and verifies preservation of all old keys, capacity and
count, one release of the private allocation, and no allocation-size
diagnostic. The Linux native regression exercises allocation rollback under
a process-local allocation limit, checks retained requested bytes and
registry counts, restores the limit, then checks ordinary registration and
retirement. Neither test replaces an end-to-end GC lifetime proof.
