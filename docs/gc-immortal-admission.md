# Immortal objects and tracked-census admission

An immortal object's incoming references are no longer represented by its
reference count. It must stay outside the counted cycle census. Previously
both flag-only tracking and the materialized node path could register an
already immortal object again. The tuple construction setter and extension
`PyObject_GC_Track` can both reach that admission path.

Flag-only tracking now conditionally publishes TRACKED using a strong CAS
of the complete header word. If a competing immortalization or other header
update changes the word, it retries with the observed previous word. A
previous word with IMMORTAL will not admit the object, and neither rejected
nor already-tracked admissions own a new count/log credit. In the node path
the same shard serializes node publication and untrack; the guard acquires
the actual atomic header word. Immortalization publishes IMMORTAL and
completes untrack in one no-park interval. Thus a materialized exact stop
cannot observe the incomplete transition from another live mutator.

The proof binds these source events to the actual header masks, count
transition, no-park depth and shard lock; it also updates the prior fresh
FUNC count/log proof to the conditional CAS. It assumes valid live caller
ownership, registered mutators, the existing shard/view identity and
no-park contracts, and the target's atomic semantics. It does not infer
complete graph correctness, concurrent finalizer correctness, or a
wait-free retry/time bound from this local cut. CAS failures are additional
work; no throughput improvement is claimed.

## Linux x86-64 native evidence

Runtime/compiler source from `5c806fbae3cb619c731e5d2a2710dd9fbb48022c`.
Same original Linux host, PCC-owned compiler, threads enabled and atomic
counts, same C fixture. The fixture checks both flag-only and materialized
node admission of two immortal objects (one via tuple setter, one via
extension tracking API). It also starts two registered threads racing
tracking against immortalizing 32 objects. After joining, it checks exact
tracked count deltas and restores old-implementation controls before any
collection. Then an ordinary unrooted list cycle must be collected once.

- Parent, 10/10: flag re-tracked 2 and node re-tracked 2. Raced objects:
  9/10 rounds left all 32 tracked; 1/10 left none. Ordinary cycle: 1.
- Candidate, 30/30: flag 0, node 0, raced 0, ordinary cycle 1; all actual
  count-delta checks passed. The final acquire-load source rebuild emits
  the byte-identical runtime archive on this target.
- Local proof: 202 kernel declarations, 210 independent declarations;
  final focused regression selection 147 passed, two LLVM/environment
  variants deselected. Other affected source projections rechecked current.

SHA-256:
- Parent archive: `563e7693f256b00b1c633a5ce4a772999136b46807c409ef6507e4ff1e9eb3e5`
- Candidate archive: `0f9c8b003e4bfbbe80c614f67b89d721b0afa92a92c53bdd2bc2166e040df648`
- Fixture: `e9ef24f44706422f82cc60f8aabffe3448633210eddcfbff84c2ade594db7ded`
- Parent executable: `421f06da44d3a793f110a85dab00c203eb7c6973053156104ec6fa174b672ee4`
- Candidate executable: `361e4d91ab85eabc4d038dfc02f4716e317614b4b00dd9586c1eec29a167d8bb`

Combined admission/worker/shard/graph-lease/private-scan/retirement proof:
1,479 project-kernel declarations in 59 modules, independently rechecked
1,502 declarations. The actual runtime/compiler identity is unchanged by the
integration parent `402e41d47`, which changes only the Go CLI and its tests;
codegen digest `11cb1f30f9d3d2c51ab4614b593b9ff153faa77bc23b28834661801e01438e49`.
