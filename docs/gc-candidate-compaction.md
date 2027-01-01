# Initial buffer-root filter preserves the physical candidate array

The initial filter may root additional memoryview graphs after mark,
before any callback-hold records are captured. When the external
buffer visitor reports no change, the candidate array is not read
or written by the filter. Otherwise the real loop reads at index
`i` and writes the same node at index `kept` exactly when its
reachability bit remains clear, then advances `i`.

The in-place array theorem uses the unread suffix as its physical
input witness. The invariant `kept <= i` means a write cannot
overwrite a remaining input row. In the kept branch the recursive
result preserves the previously written prefix; the completed
array contains exactly the stable filter in original order. The
output is no longer than the initial array and inherits its unique
object identities. The modeled loop visits each input row once,
and at most one write follows each visit. The additional graph
marking pass has its own cost and is not included in this loop
bound or a wall-clock bound.

The source-body projection checks the actual filter and both
outcomes, including the actual write positions. The native
regression uses a valid external buffer lease and the real
materialized nodes: three newly reachable nodes are removed, the
remaining dead node moves to the first position, and without the
lease the original four rows remain. No object identity is
reconstructed or re-used by this operation. The exact initial
candidate/mark correspondence and the actual lease admission
proof provide the physical premises.

The physical-row bridge reads node addresses from the previously
proved `Picked.Row` words, relates that order to object identities
via the exact index mapping, and transfers uniqueness to the
filtered object batch. The changed and unchanged branches both feed
the existing capture/revalidation uniqueness theorem. Given the
verified premise that additional marks can only retain objects,
the filtered membership equals the new unreachable verdict, not
merely a subset of previous rows.

The explicit row-cost theorem counts exactly N candidate-pointer
reads and N mark-bit checks, with L writes for the L retained rows
in the changed branch (at most 3N such operations). The unchanged
branch has no compaction loop. The preceding external-buffer root
walk, graph marking, allocation/touch behavior, and wall-clock time
are excluded from this bound.
