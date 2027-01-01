# Quiet disposal's pre-hold count equation

The actual flag/hold loop visits the selected array once and increments
each live member's header count. Given the unique candidate roster, the
proved `raised_once` relation says that a selected object receives
exactly one new counted hold, and every other object's count is
unchanged.

In a fresh view with no old collector holds, the exact observed
post-hold count equation can therefore be inverted to recover the
pre-hold count equation. `quiet_from_actual_raised_counts` supplies
this equation to the existing quiet-path direct disposal proof rather
than imposing it as an independent premise.

The inputs include the actual held count observation, the complete
Prepared snapshot and the corresponding current unmarked verdict.
Weak processing and other intervening phases must preserve that
observation. This is a no-callback branch theorem, not a claim that
arbitrary callback mutations preserve the old counts or that every
production witness has already been constructed. The source test
binds hold placement and count increment to the actual collector.

## Maintained mixed-heap input

The `MixedHoldInput` witness in `gc_mixed_hold_input.py` now ties
the stopped deal to an actual source-indexed flag/hold answer, a common
physical registry, a mixed raw/reusable-cell/ordinary count history,
and the counted pin, stack, frame, waiting and handle roster. Its
`observed_input` result constructs source history, registry history,
registry residents and the stopped observed heap's `Sound` proof
together. It does not accept post-hold Sound as a separate premise.

`gc_mixed_roster_bounds.py` proves by induction over the actual admitted
history that allocated logical identities are below the physical memory
top, using the initial roster bound. Count updates do not advance the
top, raw and cell births advance it once, and terminal returns preserve
it. This removes a repeated per-object bound witness from the marker
frame. Separation of the actual scratch allocation from represented
objects and completeness of the initial and production event rosters
still require a source witness.

Both modules were exported and independently rechecked. Neither is
the final physical retirement theorem or a proof of all production
mutator and callback entry points.

The actual marker/selector metadata frame `gc_mixed_marker_path.py`
takes a maintained mixed history to the exact selected memory,
preserving the joint graph/count observation, cell agreement, physical
object roster and source/registry histories. The object, resident and
cell allocation bounds and selected scratch separation are explicit.

An additional native lifetime regression covers the C API's
`PyEval_GetFrameLocals` result from an evaluated function with a
self-cyclic local. On the original Linux x86-64 runtime at `5ec29c3c6`,
both reference CPython and PCC pass: the owned snapshot keeps the cycle
alive after the frame exits, and dropping the snapshot allows its
collection. Ordinary compiled functions currently lack the locals
mapping in `_frame_set_namespaces`; the test does not imply that this
separate reflection feature has been implemented.

The additional `after_marker_hold` theorem in
`gc_marker_to_mixed_hold.py` connects the exact
`recompute_reachability`, selected-array loop and flag/hold source call:
each consumes the preceding physical output. The stopped observation and
root-credit Sound result follow from the earlier mixed allocation and
mutator history plus the selected memory, rather than a separately
assumed selected-memory observation. Its complete source coverage,
exact census/selected rows, and root/geometry witnesses still delimit
the theorem. The later physical retirement and callback composition
remain separate.
