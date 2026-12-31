# Fresh lease-mark verdict to actual resource-tail disposal

The [buffer roster composition](gc-buffer-lease-roster.md) establishes
root/owner safety at a stable fresh verdict. This proof adds the actual
source mark-call sequence and the subsequent raw weak-candidate rearm,
late-target clearing and physical clear/free/drain/release program.

## The resource-tail rearm is not the inline recheck loop

The native resource-tail helper
`_rearm_raw_weak_candidates` first removes each current node's old
weak-candidate flag, then sets it only if the current node is still
unmarked. This differs from the inline fresh-recheck arm loop, which
can leave an existing weak flag unchanged on a marked row. The latter
is valid at its fresh-cleared input but is not a replacement for the
resource-tail helper.

`extract_raw_weak_rearm.py` uses the project's source translator on
the actual helper with the current flag constants. The proof covers
the blank/gone rows, the actual live node flag store, the final flags
and unchanged counts. It shows marks are conserved and the candidate
bit for each current batch member now agrees with its unmarked bit,
including when an old candidate flag was already set. A marked
member's basic weak target is not cut under this fresh candidate rule.
Once a silent late-target clear has happened, later resurrection
does not recreate the null target field.

The physical lease trace compiles to its ordered calls of the real
`pcc_gc_cycle_mark_reachable` source function. Its actual run equality
threads the ending memory from each step. The final theorem consumes
the actual `recheck_batch` judgment, advances through that physical
trace, then the real raw rearm helper and late-target scan. It passes
the resulting augmented-root mark predicate into the existing
physical clear/free/drain/release proof, with the observed hold bits
rebased to the real owned batch holds.

## Exact scope

The theorem is the stable final tail following all graph-changing
resource callbacks and their fresh rechecks. A remaining resource
preparation interface before the final weak scan must return its exact
memory with the node mark words unchanged. The final Prepared witness
must describe the same heap, actual counts, strong edges, root roster,
live node identities, hold owners and disposal plan. The late scan's
restoration/diagnostic interfaces retain their explicit footprint
premises. No earlier `Marked` result substitutes for the fresh
post-callback verdict; a resource callback changing the graph requires
a new such input. This is not a proof of arbitrary foreign callbacks or
a full source-to-heap realization of every Prepared witness.

## Original Linux native route

Parent `8b743e312f1f555507c5a72670f8feed5b8ffcb6`; runtime archive SHA-256
`b7635c8656362601cf4f21a2a4ad2074d718cff5cb8cfcc815871719c14f254d`.
The archive is unchanged: this work adds proof and regression witnesses,
not a runtime behavior change.

The extended existing native C fixture exercises three routes with actual
external and internal buffer leases and rooted no-callback weakrefs:

- External leases alone keep the whole graph live; after their last
  return, the final collection retires all eight selected objects.
- A raw C-extension tp_clear acquires a new external lease after the
  silent late weak cut. The freshly retained graph and bytes survive,
  but those already-cleared basic weakrefs remain null.
- A real early weakref callback acquires an external lease before the
  silent late weak cut, observing its own cleared callback weakref.
  The fresh verdict retains the graph and its no-callback weakrefs.
  After the lease returns, all eight objects are retired and the
  three basic weakrefs are null.

Five runs of each route passed on the same owned archive. This distinction
is intentional: resurrection from the early callback and a resource
callback after the irreversible weak-target cut are not equivalent.

Final native witness ELF SHA-256:
`4271cd34dcd9887c5d1805db4eaf6099b1de23ac8afa8c2d4fcb598574e15ed3`.
The exact-source fixture passed all 15 cases in 15.22 seconds, including the exact final callback counts.
Three source/kernel controls passed: current actual projections,
rejecting the stale-bit raw-source mutation, and rejecting the incorrect
claim that the inline helper clears a marked node's stale candidate bit.

The final combined project checker accepted 1,975 declarations in
55 modules; the independent certificate checker accepted 2,258.
Certificate SHA-256:
`7b84c494324f7bef8e5f441086c13640d7553c697d972b167c2a7ae20411e14f`.
The certificate includes actual source mark/recheck and raw rearm,
late weak frame, and physical disposal modules. The separate
independent-certificate pytest case was not counted in the three
source/kernel controls; its two checker steps were run directly.

The [scalar memoryview preparation frame](gc-view-prepare-frame.md)
instantiates the preparation run and node-word frame on a sequential
roster of actual resolved storage rows. Source-array selection and the
cross-callback same-heap witness remain separate obligations.
