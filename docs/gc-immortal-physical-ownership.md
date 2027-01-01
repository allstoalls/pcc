# Static and dynamically immortal objects: counted graph and physical words

A strong physical pointer does not imply a change to the target's native
reference-count word. In particular the runtime initializes the five static
singleton headers with `PY_FLAG_IMMORTAL` and count 1. After a complete
immortalization cut the object is untracked; the ordinary retain/release
paths no longer change that count. A field containing such a pointer still
has to be cleared, and an immortal owner can still own a mortal child.

This is an important boundary of the old counted-memory theorem:
`memory.retain` and `memory.release` explicitly model counted objects.
Using the actual immortal header as the exact number of incoming references
would be an invalid application of that theorem. Two compatible views are now
checked:

* `gc_counted_target_projection.py` filters only references *to* excluded
  targets. For every counted batch member, the incoming internal multiplicity
  is exactly unchanged; the actual mark verdict transports to that graph.
  `gc_counted_target_physical_safety.py` proves physical closure for the
  original, unfiltered references to retired storage and that an excluded
  target cannot be retired. `gc_immortal_counted_admission.py` connects this
  premise to the stable tracked/immortal header bits. The source must still
  witness a complete stopped census and complete tracking transitions.
* `gc_immortal_header_shadow.py` and `gc_immortal_initial_shadow.py` let the
  existing counted proof keep its full ownership ledger with mathematical
  ghost counts for immortal headers. This representation agrees on every
  physical pointer word, mortal count, global word and allocation top.
  The actual header count is unchanged when only the ghost count changes.
  The initial representation is constructed from the observed memory and
  ledger, rather than assumed at each step.

`gc_immortal_shadow_storage.py` proves that paired physical and ghost
retirement of a mortal block preserves the representation and that
previously present immortal storage is not lost. The actual physical
retirement requires the mortal block to have been present.
`gc_immortal_real_clear.py` relates the actual role-1 clear of a stable
immortal child outside the batch to the old counted clear theorem. The
actual slot value is derived from the representation; its real clearing
does not change the child's physical header. The abstract clear spends a
positive ghost credit, preserving the representation. This is not a
shortcut that treats the physical pointer as null.

The source gate `extract_gc_immortal_shadow.py` pins the actual singleton
initializers, header offsets/flag, retain/drop paths and owned-slot clear
function. It rejects changes to the relevant branches. The separate
immortal-admission gate covers the no-park flag/untrack ordering. These
are admitted heap-word projections; diagnostics and arbitrary C callback
effects are not modeled by the singleton projection.

On the original Linux x86-64 runtime from `5ec29c3c6`, the native regression
`test_gc_immortal_refcounts_native.py` and CPython reference both passed:
64 self-cyclic instances have references to each singleton, are reclaimed,
and leave all five singleton counts unchanged. This is one concrete
validation, not the proof of every lifecycle path.

Remaining work: compose the physical/ghost representation with the entire
mutator and allocation event history, all callback boundaries (including
changes to immortality), the actual stopped marker and full physical
disposal. The old proof must not be applied to a real immortal count
without this representation. Neither the projected closure nor the single
physical clear theorem alone is a complete end-to-end GC proof.

The next refinement covers arbitrary-length admitted ordinary count and
field-write histories with a fixed immortal roster:
`gc_immortal_shadow_mutator.py` maps each logical retain/drop to either
the actual no-op immortal path or the ordinary header write. Pointer
publication is the same in both memories. The replay preserves the
representation and the existing observed ownership and graph history
together. The `gc_immortal_physical_survivors.py` theorem then transfers
the final `Retired.sound` result to physical storage, including each
physical owned reference, counted owner and borrowed root, when the
post-retirement representation, allocated identity and permanent
immortal-storage witnesses have been established. These bridges were
independently rechecked; constructing those witnesses for all production
allocation, changing-immortality, callback and disposal traces remains.
