# Quiet collection from geometry to physical retirement

The global clear-address roster is the concatenation of the actual
unmarked candidates' owned-slot addresses. Per-object uniqueness
alone is not used as a substitute for global uniqueness. A globally
distinct roster gives both local freshness and the absence of a
later slot from the earlier objects' prefix; the final clear set is
computed by folding those addresses. This supplies FreshRows rather
than taking a separate sequential clear-plan assumption.

The no-callback whole-view composition
`quiet_geometry_retire` assembles the actual reference lists,
terminal closing, physical clear rows, exact count equation and
Prepared witness. It uses the inductively verified ownership Run
and the snapshot agreement to derive Sound. The exact held counts
supply the original count equation; the existing source-bound
disposal theorem then returns Retired. Prepared, Sound, Closing
and FreshRows are constructed outputs, not additional assumptions.

The theorem still requires the actual physical witnesses: real
owner and node words, maintained ownership-history correspondence,
global distinct slot geometry, complete counted and borrowed-edge
observations, role/type facts, clear-set correspondence, current
marked/selected verdict, hold counts and raw array room. These
must be established for all production paths before claiming
end-to-end GC correctness. It is the fresh no-callback branch;
callback revalidation and other collection modes require their own
compositions. It makes no unconditional performance claim.
