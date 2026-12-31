# Exact registry and cell physical-storage invariant

A stable provenance answer is not itself an ownership right. This proof
connects actual managed-index lookup to the resident storage witness and
preserves that witness through the exact insertion write, private rehash
copy, and exact removal of a terminal raw allocation. The physical-memory
form ties the selected registry address to the allocation's logical block:
release clears that block while each surviving exact key names different,
still-readable storage. A fresh logical block and inserted key preserve
the resident witness under the fresh identity and nonaliasing premises.

The cell source projection pins the actual allocator publication,
retirement, fast retirement, LIVE structural/cache/radix query, object
allocation, and central/magazine free paths, including the release/acquire
lifecycle word operations. An accepted publish establishes LIVE and
accepted retirement establishes FREE. The storage invariant requires
RESERVED and LIVE cells to retain valid storage for their current allocation;
returning a FREE cell to a freelist removes that allocation's ownership,
not necessarily its virtual-memory mapping. The stable granule lookup
therefore supplies the corresponding LiveReads premise when the exact
geometry, physical state and same allocation identity have been established.

Source tests cover the actual publish/retire bodies with each lifecycle
word and CAS observation at valid layout, including the mutation guard.
The existing Linux fast-path fixture checks actual allocation, idempotent
publish, RESERVED-to-LIVE, terminal retirement, and same-address reuse.
The raw rollback, terminal key removal and stable provenance native tests
also exercise the unchanged runtime.

These theorems deliberately do not make a numeric address an irrevocable
lifetime token. They require the source/physical storage correspondence and
valid owner admission, especially across an unlocked callback or a concurrent
lease, and do not validate arbitrary caller-provided C-API bytes. The remaining
external/static registration and full source-to-heap composition obligations
must be discharged before claiming complete GC correctness. They establish
neither a wall-clock pause bound nor a performance speedup.
