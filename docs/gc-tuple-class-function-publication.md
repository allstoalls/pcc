# Tuple membership and class/function/tuple scan publication

Two genuine missed-census cases were reproduced with the owned native
runtime. A Thread owns an args tuple which owns a list; that list owns a
second tuple containing the Thread. The second tuple was untracked even
after the Thread became a tracked owner. Dropping all external owners
and running exact collection reclaimed zero of four objects. Registering
only the omitted tuple made the same graph collect all four.

A chain of 71 one-element tuples around a list, which subsequently retains
the outer tuple, also remained allocated: the eligibility check used a
recursive look-through with an arbitrary depth-64 cutoff. Exact collection
reclaimed zero of 72 objects. Registering the omitted tuples of the same
graph reclaimed all 72. Both failures were observed in actual native
execution, not merely inferred from source.

The tuple-child predicate now includes the remaining supported owner
types (file, native thread, task, continuation, virtual thread, channel
and described layout); a nonempty nested tuple is conservatively an
owner regardless of its contents. This eliminates the recursive depth
cutoff and avoids reading mutable partial nested item slots during the
eligibility decision. The first eligible item registers the containing
tuple by the existing tracking operation. The flat atomic tuple and
canonical empty tuple remain untracked. A nonempty nested tuple of
atomic values may now be tracked too: the runtime does not yet supply
a seal that proves no later construction/C-API store can change it.
The previous native introspection test required nested scalar tuples
to remain untracked; that optimization expectation has been explicitly
updated while preserving the flat and empty controls. This is a
conservative GC policy, not a claim of full CPython tracking-introspection
parity or a measured performance improvement. A verified construction
seal may recover the old optimization later.

There is an independent synchronization cut. Public tuple initialization
can already set the tracked bit after its first graph-bearing item, then
write other slots with ordinary pointer stores. A retained tuple does not
make those slots race-free. Likewise, the function's lazy member dict and
the class's attrs/metaclass are retaining pointer stores not uniformly
covered by the collector graph lease. Actual old live-node scans admitted
all three object types to concurrent scanning. The scanner now uses its
existing stopped-slice request for tuple, function and class, while normal
list/dict remain concurrently scanned. The thread's and class's other
synchronization contracts are unchanged. A stable tuple's physical length,
including currently empty positions, determines its slice budget; class
physical base/MRO/method and counted metadata roles are unchanged.

The actual source-bound registration proof uses the previously checked
generic tracking operation under the fresh header, positive young
policy, in-room log and stable exclusive carrier premises. It derives
the resulting tracked header for the Thread-containing tuple and a
depth-unbounded nested membership theorem; it does not assert arbitrary
alias or concurrent tracking correctness. The scan projection binds the
actual constructors, tuple/C-API setter, lazy function member publication
and class metadata update and checks that all three families request a
stopped scan. Existing stable physical-position/request work bounds apply
under their prior premises; no unconditional wall-clock bound follows.

## Actual Linux verification

Exact paired source/compiler base: `bfe2297815938cd5b4ad1bac1b68e27858867e63`.
Both archives were built with the owned compiler on the original
Linux x86-64 host with threaded atomic reference counts. Ten baseline
repetitions reproduced both missed-census cycles (0 recovered, actual
manual registration recovered exactly 4 and 72) and admitted concurrent
scans of the tracked partial tuple, function and class (capacity 129
tuple returned next ordinal 128). Thirty final repetitions each
recovered exactly 4 and 72 objects with zero repeated collection,
requested a stopped scan for each new family (ordinary list and dict
still concurrent), and completed a real worker cycle while publishing
remaining tuple slots, lazy function member storage and class metaclass/
attribute updates. Contents and object identity were preserved; one
independent unreachable cycle was reclaimed exactly once (4 young
verdicts, 26 explicit full verdicts; all repeats zero).

The tuple certificate checked 1,351 declarations, with 1,489 independently
rechecked. The scan certificate checked 509, with 526 independently
rechecked. The closures overlap. 88 selected formal/source/model/emitter/
native tests passed, including the revised native tracking-policy
control and previous Thread, exception, scheduler and private-frame
witnesses. No hosted CI was triggered. Full GC synchronization,
allocator and callback refinement, C-API slot replacement and resource
retirement, and hard pause/cost qualification are not thereby complete.

| Artifact | SHA-256 |
|---|---|
| Prior runtime | `ebdcc928b85d4e1170b97fea37a4ad2b0f44984ccb01a6b64e3442525c371268` |
| Final runtime | `d15b1a53d25ae71536460a7c6038bc6ca09f3e0857067ef6e9788870adaf46e9` |
| Witness source | `2938cc6c43562d5d82f1728841360c70b30bd9dcc56766f951d4de13c14007cb` |
| Prior binary | `fc6cf4f550f38f86218e0bd58646a45a9c590e2fc7404776df58727e847aec48` |
| Final binary | `e7b83de1154d8a46ed88a23809a321d7dd90a1b94a90f7c23d23912c2e446672` |
