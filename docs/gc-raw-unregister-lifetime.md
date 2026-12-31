# Raw managed-pointer terminal lifetime cut

The terminal path must not confuse a numeric address with an allocation
identity. Under an exclusive terminal owner, stable exact registry geometry
and a witness linking the selected registry key to the actual storage
block, the ordinary raw unregister path removes the key under the graph
lock and the later guarded release ends the storage. The actual backshift
proof guarantees no resident table word equals the released key. Failure
of retirement returns without freeing; non-LIVE cells can have an auxiliary
exact key that must be removed separately.

The source projector binds the actual unregister, terminal free and note
functions, allocator retirement/free implementations, and exact managed
table removal projection. It does not assert that arbitrary external C-API
pointers are allocator-owned, nor that an unlocked pre-retirement lease
lookup proves lifetime across callbacks or address reuse. Those are
separate source-to-heap and synchronization obligations.

The source model checks raw successful and absent-key routes, LIVE and
non-LIVE cell branches, and rejected retirement. The Linux witness allocates
two separate large raw managed objects, observes both exact keys, then
retires the first and verifies exactly one physical release and absence
of its key while the second key remains. It retires the second exactly once.
Retired addresses are only queried as numeric index keys, not dereferenced.
