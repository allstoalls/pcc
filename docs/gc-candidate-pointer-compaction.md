# Candidate compaction preserves physical pointer words

The earlier filter model accounts for node identities and their order.
This proof additionally preserves the exact `Link(At(node,0))` cells in
the memory model. Each retained word is copied to the write offset.
The invariant write <= read preserves the unread physical Row, and
each later write preserves the already compacted prefix. The output
is a physical Row, not merely an enumeration of numeric node IDs.

The actual filter's source binding and complete-pointer model controls
check 0, 1, 32, and 128 rows. The theorem covers the in-place
compaction itself after the retain-mark scan, not the marking scan
or physical allocator frame across other phases. The later proof must
still connect its resulting row to live owner words and the hold loop.
