# Weak-reference directory selection and terminal custody

The terminal path can scan either the indexed per-target directory or
the original ordinary weakref list. Both scan the late list first.
The indexed bucket may contain records from an earlier cyclic weak
clear: the current target equality test rejects those stale records.
A callback is eligible only when that equality and the actual
`_callback_can_run` predicate hold.

The directory places basic weakrefs and proxies ahead of other
records. The insertion step crosses only the callback-free basic
prefix. The callback selection therefore has the same order as the
ordinary list even when the full entry order differs.

The new source-bound selection certificate projects the real operations
under the same graph admission as the previous terminal custody proof:

- A keyed insertion either prepends an eligible identity or leaves its
  callback projection unchanged. Moving across the silent basic prefix
  preserves the prepended callback identity and order.
- Removing a reference commutes with selecting eligible identities.
  Moving a reference from ordinary to late removes its directory row
  and preserves equality of indexed versus fallback selection.
- Late restoration prepends records oldest first; filtering after that
  restoration yields the same eligible stream as the restored main list.
- When the directory is disabled (including a failed allocation during
  restore), the fallback uses the ordinary list and does not depend on
  any directory correctness assumption.

For a fixed target, a stable eligibility predicate, disjoint/unique
ordinary and late identity streams, and an exact eligible projection of
the old directory bucket, the selected stream is equal in identity and
order to the full-list selection. In particular its multiplicity for
each identity is at most one. That stream's length is connected to the
previous terminal transfer theorem: the corresponding successful
preparation contains one counted callback owner and weakref hold per
selected row, with all selected callback fields empty before invocation.

This is not yet a theorem over arbitrary raw memory. Successful
per-target index lookup, physical reciprocal list links, disjoint live
row identities, valid ownership counts and the source correspondence of
individual edits are premises. The actual generic `pcc_gc_index_py_*`
table's complete refinement and all failure paths require further
work. No production runtime change, performance result, hard pause
bound or full GC claim is made.

## Verification on original Linux x86-64

Runtime and compiler source: `b7a06a1db20b803eaf1657b963d542445ae1193d`.
Threads and atomic counts enabled; the rebuilt archive SHA-256
`b1cd25d89838f553e2080dd59fda2e3e25eb34337a5a510ab875f7e2eff002cb`
matches the previous Linux archive byte for byte.

The combined source-bound certificate checked 893 declarations and
independently rechecked 908. Certificate SHA-256:
`22ee66f1f53799b9b7fd6947f5c7affb846ef7b60e8abe906d9dbf2da9a00e8c`.

All 70 directed proof/source/actual-body tests passed. The new
actual-body tests exercised five deterministic insertion/removal
orders in each of two arms (normal late restoration and directory
retirement on allocation failure). They compared the actual bucket
projection to the complete linked lists throughout the transitions,
checked unique identities, same terminal callback order and no repeated
delivery. Changed-source controls reject missing unlink, reversed
restore, crossing callback records, duplicate late scan, wrong directory
reference and changed field binding.

Four native pcc0 tests passed on the rebuilt runtime, covering
finalizer-created late weakrefs, corresponding resurrection and actual
late-target clearing, plus the previous native terminal custody workload
(with three executions). No hosted CI was triggered.
