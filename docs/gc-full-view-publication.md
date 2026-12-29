# Concurrent full-view node publication and invalidation

The full view previously acquired a side word without its shard, while
other paths published/removed it using ordinary pointer stores. It also
used ordinary reads of the concurrently invalidated node identity and
phase bits. This is a memory-order proof gap, not a newly observed
native crash. The changes give these shared words explicit acquire/release
semantics under the existing writer shard protocol. The build also validates
the current LIVE cell before acquiring its header flags and takes an
atomic count snapshot; a young tracking publication sets the young and
tracked flags together, and active full-view untrack takes this shard.
The object-slab enumerator acquires flags after the live-state test.

The source ledger `extract_full_view_publication.py` and
`full_view_publication.py` distinguish the lifetime of the block-owned
node from the referent. The graph lease protects the block during scanning;
an acquired side word does not itself own the object. Taking the shard and
checking the exact current node object before an atomic positive-count hold
is necessary. If retirement wins first, the hold returns zero and never
resurrects a zero-count object. If the hold wins first, its counted owner
persists through untrack, re-track, and any reentrant collection until the
ordinary decrement or incremental release queue consumes it. Phase bits
have one writer in the full view; updates preserve the FULL_VIEW bit
observed by untrack. The old resolved allocator-side/address/lifetime
contracts are necessary premises, including the cache and span-resolution
proof obligations beyond this cut.

Native Linux x86-64 witness: a real full-view node is published, a scan hold
increments its count, a second actual mutator untracks that exact object
while the graph reader retains the block, the reader observes the detached
node's NULL object and refuses a second hold, the mutator re-tracks the
same object as young, then the cycle completes with the object and exact
owners intact. The owned Linux test also exercises concurrent full-cycle
work, worker exit, deferred release and ordinary snapshot/index paths.
The owned AArch64 assembly for the actual index read/publish/remove contains
LDAR and STLR; AArch64 objects were generated, not natively executed here.

## Performance check

The preceding cost evidence remains tied to its stated baseline archive.
This publication change was tested on the same Linux host with the same
C harness sources and source-current candidate archive. Raw paired
records: [benchmarks/results/gc-full-view-publication-ab-linux-x86_64.json](../benchmarks/results/gc-full-view-publication-ab-linux-x86_64.json).

Median paired process-CPU ratios (B/A, 1.00 = same):

| Workload | Baseline A/A (five pairs) | Baseline/candidate A/B (five pairs) |
|---|---:|---:|
| 64,000 pairs, degree 2 | 0.789 | 1.054 |
| 16,000 pairs, degree 128 | 0.995 | 1.045 |
| 64,000 old nodes, 16,000 young pairs | 0.683 | 0.817 |
| concurrent 16,000 pairs, degree 2 | 0.966 | 0.878 |

The large A/A drift makes a speedup or lack of regression claim invalid
for the sparse/young/concurrent cases. In the dense case we additionally
pinned both variants to CPU0 and ran ten alternating pairs per control
and comparison: A/A median 1.013 (range 0.916–1.341), A/B 1.039
(range 0.922–1.142). A small CPU cost is plausible, but the measurement
does not isolate it from run-to-run noise. This is a synchronization
correctness change, not a demonstrated performance optimization.
