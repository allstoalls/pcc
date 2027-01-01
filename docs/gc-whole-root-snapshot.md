# Assemble the fresh whole-view marker's complete root witness

For a successful whole-heap census, the observed node roster supplies
the physical next and object links. The object's header flag word
determines whether it is pinned. Registry exactness and disjoint
object/node identity allow these observations to construct the actual
`Chain` used by the pin visitor and the `Listed.ByNodes` witness,
instead of assuming that witness independently.

The whole-view setting is the one used by the actual recomputation
proof. Its `Rooted` witness is constructed from the materialized pin
chain, the stopped native thread roster, the observed legacy frame
chain, the continuation roster (which includes dormant linked cache
nodes), and the existing physical handle chain. The resulting root
groups share the same heap snapshot and the same layout, and every
native thread descriptor is represented through the previously proved
physical-roster bridge.

This closes the assembly of the root witness for a fresh, stable
whole-view collection. It still requires the actual physical
observations (including the registered legacy/handle chains), exact
ownership flags and valid slot names, model-world correspondence, and
a completed whole-census view. It does not manufacture the exact
counted edge graph or every `Prepared` disposal condition, nor cover
mutated/rechecked or subset views automatically. The existing proof
of the marker consumes this `Rooted` witness; its physical root
visitor and the source projections must continue to agree.

The combined `full_census_recompute_from_rosters` theorem supplies
that constructed witness to the existing source-bound
`full_census_recompute` theorem, rather than accepting an independent
`Rooted` argument. Its conclusion is the ordinary whole-heap
reachability verdict on the actual translated recomputation. The
remaining arguments include exact slot reads, initial scratch and
count words, no foreign internal edges, real index lookup, marker
fuel, and the stable physical root observations; this is not a
global proof of every runtime execution.
