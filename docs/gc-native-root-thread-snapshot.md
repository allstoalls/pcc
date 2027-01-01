# Native root thread roster into the actual collector root model

The production stopped-world native-root visitor visits each registered
thread's active local arena twice (owned, then borrowed), with the
explicit native frame chain between the two passes. The native frame
visitor then visits every slot in each nonempty range using the
magnitude of the signed count.

The existing collector theorem took `StackFrames` for the complete
native frame list as a witness. The new bridge constructs it from
physical descriptor evidence:

* Each active local arena entry embeds the same native descriptor and
  a one-range table. Its range pointer is the entry plus 40 bytes,
  the used count is one, and actual slots and signed count are read at
  the embedded range. Its owner and next-link come from the held arena.
* The local chain is filtered by the sign test of the actual stopped
  visitor, preserving descriptor order. Each selected entry supplies
  an existing `StackFrame` witness from its actual slot range.
* The explicit frame previous-chain contributes checked descriptors in
  order. The three per-thread passes concatenate, and the actual
  registered thread-record chain concatenates the per-thread lists.
* `rooted_from_native_roster` constructs the native-stack component
  of the collector's `Rooted` witness from that chain, using the
  equalities that relate the observed descriptor list to the abstract
  world's frame list and root groups.

The source checks pin the actual native frame layout, registration,
withdrawal and visitor functions. Source-body regressions cover two
thread records, pass order, and every offset of positive and negative
signed ranges. A Linux native probe observes owned, explicit,
borrowed order through the production stopped-world walker.

This is a stable-snapshot theorem. Exact correspondence between the live
thread set and its published record chain, slot-name identities and
range storage validity, count admissibility, the model-world mapping,
and the non-native frame/continuation/handle roots are still required
premises. The earlier local descriptor cursor proof handles the
nested withdrawal/reuse boundary; it does not make a newly registered
root part of an earlier snapshot.
