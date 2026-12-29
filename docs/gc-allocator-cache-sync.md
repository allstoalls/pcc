# GC allocator span-cache synchronization

The shared direct-mapped span cache had ordinary loads and stores on
paths used by lock-free GC readers as well as the allocator's locked
raw-slab paths. The radix tree already used release publication and
acquire lookup; a cache hit previously bypassed that synchronization.
The raw-retirement load/compare/store also allowed an intervening
unrelated object fill to be overwritten. These are source-level
synchronization defects, not a measured natural crash rate.

* Cache descriptor reads acquire, fills release. Descriptor creation
  initializes the kind, stride, base and cell count before release
  publication to a radix leaf. An acquire radix lookup followed by a
  release fill transfers that initialization to an acquire cache hit.
* Object slabs and span descriptor arenas have permanent identity.
  Unlocked hits are accepted only for kind-1 descriptors covering the
  queried address. A raw descriptor may survive its slab's retirement:
  unlocked readers must consult the authoritative radix leaf instead.
  Raw cache hits remain available under the allocator's exclusive lock.
* Retirement zeros all sixteen radix leaves before release of payload
  mapping, then compare-exchanges each corresponding cache slot from
  that exact raw descriptor to zero. An unrelated object fill is not
  erased by this retirement. No unlocked reader can reinsert a raw
  descriptor. Raw fill and retirement serialize on the allocator lock.
* The fill toggle and its reset stores are atomic. Exact on/off timing
  is a **quiescent measurement control**, not a concurrent flush barrier.

The checked projection binds all seven cache access functions, the storage
declarations, and existing radix publication/walk and locked flat-table
retirement. It proves raw-cache rejection even for a stale descriptor at
the same page, exact compare-exchange clearing, preservation of a distinct
object fill in either order around retirement, exclusion of a delayed raw
fill, and inclusion of each covered page's slot in the retirement loop.
This is a local linearization proof, with documented acquire/release
semantics and the completed-slab registration/immutable descriptor
premises. It does not claim that a lookup during partial registration
observes an atomic sixteen-page transaction, that a raw payload stays
mapped after retirement, or that arbitrary extension code may dereference
unowned addresses. Those are distinct obligations.

Linux x86-64 owned runtime archive SHA-256:
`2db60e23ef8504547495fffd43d6728f8cff24a0c2a3d9faa303d217c1a22ddc`.
The runtime manifest verified against the actual source. The proof kernel
checked 462 declarations, independent recheck 493. The combined source /
proof tests passed 44 cases; a separate AArch64 actual object-generation
check passed for acquire loads, release stores, and retirement
compare-exchange. Five Linux integration witnesses passed. In particular
479 actual freed raw-cell addresses had retired radix bindings and no
stale cache word; a deliberate quiescent injection of their old descriptors
was rejected by both unlocked lookup entry points. This injection tests
the stale-observation boundary; it is not presented as a naturally
reproduced race. The original retirement witness again observed 80 retired
and 80 surviving live keys, and the live-slab/side-slot cases passed.
