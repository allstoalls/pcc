# Stable managed-pointer provenance and registry lookup

The managed-pointer predicate is a value-only decision over the actual
allocator cell state, exact pointer indexes, immortal singleton
identities and registered type identities. The fast index probes are
positive-only; an unknown result must not exclude a pointer. Null and
tagged integers return zero immediately.

The source translator binds the actual complete locked and fast control
flow and the granule, index, and type dispatch source bodies. It specializes
the reads to their actual values in a stable stopped-world snapshot.
The graph lock/unlock boundaries are a heap frame in this projection,
not permission to use the same snapshot while mutation is active.
The proof establishes that the real fast decision equals the complete
exact union, even when either fast index gives an unknown result.

The stable index composition uses the resident finite key-probe
sequence for both the published and authoritative table. A missing
publication gives no positive result and does not imply that the
authoritative fallback is empty. The object-index side record has the
same exact-key test in both paths. For a published key/node table, a
positive key probe must refer to a nonnull node at that slot. The
nonnull node and stable publication/row identity are explicit source
premises, distinct from the proof of table replacement/retirement
lifetime. They establish the positive-only implications needed by
the actual provenance query.

A physical source-membership witness now establishes the actual
managed-read result used by the native payload classifier. Conversely,
a positive result entails one of the exact provenance sources. The
combined liveness theorem uses the respective real live-storage
membership facts; it does not infer reachable ownership or the right
to dereference an arbitrary stale pointer from a numeric address.
It is scoped to the registered thread's stable view. The registration,
constructor cleanup and unregister lifetime correspondence of all
sources, the actual final `Prepared` heap and cross-callback root
ownership remain separate obligations.

## Original Linux verification

Parent `0ad1f959bd69153c3818ad3270fcbffaa3a8e8ad`; runtime unchanged.
Owned threaded archive SHA-256:
`b7635c8656362601cf4f21a2a4ad2074d718cff5cb8cfcc815871719c14f254d`.

The new native fixture compares the actual public provenance result
with the actual complete query and the positive-only index implications
under four real stopped cuts. It observes a valid initialized static
image before, during and after exact registration (not a fake node),
ordinary managed objects and their retirement, actual singleton and
type tokens, null/tagged and raw allocations. Five process trials
passed 280 actual stopped queries in total; every positive index
observation was consistent with the corresponding exact result.
This does not assert that the legacy object index supplied a positive
hit in these executions.

The existing native pointer-provenance fixture also passed on the
same archive, including an unreadable guard mapping, foreign pointers,
managed objects and retired addresses. Together with the existing
source checks, four tests passed in 13.24 seconds. Final native
ELF SHA-256:
`b15ca7b048b00c473a15bf512198accb4a546d61665be41366c9f6135bfad303`
and
`923ac9f48297071ed2e565e9a05cc64ffcec1d4934646bc1f5575760331f4bfa`.

Eight exact-source/mutation controls passed; the project checker
accepted 804 declarations in 45 modules and the independent checker
verified 887. Certificate SHA-256:
`a87ca155ad607d4d7818ebec13e722325e8047c0fbbc83f23d5004c61361cc1a`.
The standalone independent-certificate pytest case was deselected
from the source controls; the proof steps were run directly.
