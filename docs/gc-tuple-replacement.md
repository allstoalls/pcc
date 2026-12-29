# GC0 tuple slot replacement and C-API stolen ownership

The retaining runtime tuple setter previously treated a populated slot as if
it were still empty. A second public `PyTuple_SetItem` retained the new item
and consumed the new caller reference, but never dropped the displaced item.
The unique tuple's destruction consequently left the old object's count above
zero, outside the collector's graph.

The corrected GC0 path acquires the incoming count, publishes the slot,
registers an eligible tuple before dropping the displaced owner, and releases
that old owner once. An empty slot takes the same initialization path without
an old release; tagged/NULL incoming values do not acquire a counted owner.
The C-API entry requires an exact, uniquely counted tuple and consumes the
incoming reference on rejection as well as success. The macro surface remains
as before; this does not certify arbitrary shared mutation or a replacement
through a raw addressable tuple items pointer.

`gc_tuple_replacement` proves count conservation for distinct, aliased,
empty, and rejected writes, composes the publication with the shared `Sound`
heap model, and proves the old count is still owned at the publication boundary
before release. The source extractor rejects changes to the actual setter,
C-API adapter, type/count guards, or stop-scan admission. The model's premises
are ordinary counted objects with identity conversion, initialized GC0, a
private live tuple, exact slot ownership, and the existing world-stop scan
protocol. Reentrant callback execution remains subject to the separately
verified callback boundary and is exercised by the native witness. It is not
a full GC end-to-end, raw C memory, or arbitrary extension proof.

Validation on Linux x86-64, owned threaded atomic runtime, base
`22d43245e6fcdcfa9a5b2d408c2c2aa819b0279f`: identical C fixture failed 10/10
before (old owner still managed), then passed 30/30 after, including aliased
replacement, index/type/shared rejection, one reclaimed displaced cycle and
reentrant GC from an actual C extension deallocator observing the new slot.
The project kernel checked 431 declarations; the independent checker checked
430. The related tuple/class/function stop-admission native witness and source
mutation rejection tests also passed. No cross-platform or complexity claim.

- Baseline runtime SHA-256: `e638e7d7f0c43a3f4b2efe44564d5e0932d7f78b96053f457a14dcfea8cc6046`
- Candidate runtime SHA-256: `458085f0afe06dd4f3a91894c6988cc043ee69d5e9cab7a34091d9929620ff10`
- C fixture SHA-256: `0b27beb0b3bc15eb0204bc9c0d5ba00866314517ade7a29850002379398816ff`
