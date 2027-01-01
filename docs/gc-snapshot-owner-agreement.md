# Transferring proved mutator ownership to the collector's snapshot

The counted-program and heap-safety proof already establishes that a
sequence of allowed ownership moves preserves its exact count equation
and reachability. A separate snapshot argument formerly assumed count
coverage and live endpoints again. The new bridge transfers them from
the maintained heap.

For a snapshot to agree, its header count, live identity, incoming
reference multiplicity, collector hold and borrowed-root bit must agree
with the maintained heap. Each observed strong edge must also be an edge
in that heap. The proof derives that every positive header count names a
live object: either a collector hold, an external counted credit or an
incoming strong reference explains the positive count. It derives the
observed disposal count equation and covers each established external
credit without taking these as independent premises.

`run_agreement_sound` composes this with `run_good` starting from the
empty safe heap. This is the proof interface for the actual mutator
history, rather than permission to assume a Sound heap at collection.
The remaining obligation is to establish agreement for every real
production path, including concurrency, externally registered objects,
foreign value traversal and actual allocator identity. The proof
does not claim that the source has supplied that complete agreement
yet. It does not measure performance.
