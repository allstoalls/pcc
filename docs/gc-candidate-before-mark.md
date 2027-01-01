# Candidate allocation occurs before whole-heap recomputation

The actual collection first obtains the materialized tracked count,
allocates the unreachable-candidate array and only then recomputes
reachability. The earlier selection proof used a sufficient condition
that the array address lies above the marking layout's limit. That
condition cannot be used unchanged when the marking layout includes
the already allocated raw candidate block.

The required property is narrower: the candidate allocation is not
a node of the materialized index. The existing index theorem proves
that each tracked object names a node, so an array known not to be
a node cannot alias any node scratch word. The selection proof now
uses that condition, without changing the actual compiler or runtime.

The new composition models successful allocation of the raw array
in the actual order. It widens the materialized view's bounds across
the fresh allocation, preserves the old live words, derives the
selection walk from the actual materialized line, and obtains the
raw array capacity after marking from the marker's non-scratch-word
preservation. The exact materialized insert count equals the size of
the candidate roster, and the existing physical selection theorem
writes its selected objects inside that capacity.

This proof is for a successful fresh whole-view allocation, and
keeps the actual room/freshness and stable heap observations explicit.
The allocation failure, subset cases, export filtering and later
callback ownership are separate branches. The native regression
uses 32 and 128 isolated cycles with the actual materialized roster
and collector: each batch is retired exactly once and a second
collection retires none; a separately rooted cycle remains live.

The composition `select_fresh_marked_view` uses the output of the
actual whole marking theorem rather than an independently postulated
`Opened` state. It derives the raw array room from the marker's
frame property, the non-node fact from materialization's original
bound, the selection walk from the actual materialized owner links,
and the exact capacity from the materialized count proof. The
physical `Picked` array carries the corresponding uniqueness
conclusion. Export filtering must consume that array before any
callback identities are captured.

For the complete fresh census branch, each admitted input contributes at
most one newly materialized node. The actual count/fill source rejects
negative counts and caps their sum at 2^60-1 before allocating. The
selected roster capacity is therefore bounded by that admitted input
count, and its exact eight-byte-per-node candidate allocation fits a
signed 64-bit word. Borrowed, young-log and subset count paths retain
their own bounds; this is not a claim for those paths.

The entry bridge checks the actual whole-mode flag and node head
to turn the proven physical selection loop result into a theorem
for the source's `collect_select` entry itself. It keeps the
array, selected row count, and frame-preservation witnesses intact.
