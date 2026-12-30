# Weakref reciprocal physical links and queue identity

The weak directory's ordered selection and key/node mapping proofs need
the actual ordinary, late and target-bucket pointer streams to agree
with their logical lists. The source binder now pins the real
insertion, unlink, head reorder, late deferral and restoration bodies;
it also checks the null head initializers and the complete roster of
direct named writes to the two global head pointers.

The physical-word projection distinguishes nonzero record identities
from the two actual head cells. The null backward endpoint has only a
virtual tail witness: no write to a null record occurs. Under the
admitted graph lease, real reciprocal links and valid endpoint identity:

- The two neighbour writes of insertion split the original edge and
  make both links to the inserted node reciprocal. Unlink bypasses the
  selected node, preserves the rest of the list and clears the
  detached weakref links (a removed raw directory record becomes
  inaccessible before free).
- Interior cuts preserve each unaffected prefix and suffix;
  direct head reordering has the same final link map as a bypass
  followed by insertion at the chosen predecessor.
- Late restoration splices the complete late chain to the old ordinary
  head, updates the ordinary and late head cells, and updates the
  previous word of the former ordinary head if present.
- A finite nonzero null-ended deterministic chain cannot revisit a
  row. The proof derives uniqueness from the physical Chain witness,
  not an extra list-distinctness assertion. Two reciprocal lists
  with distinct actual heads cannot share a row that has correct
  backward paths to both heads.

The exact walked identity streams are then connected to the earlier
directory/fallback selection and queue custody theorems. Given the
actual source correspondence for the three streams, the correct bucket
projection and the reciprocal backward-head witnesses, the selected
terminal callback stream contains any particular weakref identity at
most once. The count is tied to the previously proved callback and
weakref hold transfer.

Scope: this proves the physical link-cut transitions and traversal,
not arbitrary raw memory or the entire heap. Actual live record
identity, nonaliasing, graph/STW admission, exact reciprocal initial
chain and the reverse ownership/target directory projection premises
are still required. The direct-global-writer check is not a proof
against arbitrary indirect stores. No production runtime change,
performance or complete GC claim is made.

## Original Linux x86-64 verification

Exact rebuilt runtime source `d9de84c7c56e1ca59172f67be13219de958e9aa5`,
threaded atomic runtime SHA-256
`cd9ee2f3972f792185078b9eab317a05d5d2604321aa3fba36c953a9f60ff27f`
(matches the previous archive). The final source-bound combination checked
1,353 kernel declarations and independently rechecked 1,442. Certificate
SHA-256 `fee14092ca6249aa0105207cb33263c34ead1968c275aaf193a5eb9ae8e90f04`.
All 112 combined directed tests passed, including the original reciprocal
controls. After adding the final initializer control, all 29 focused
reciprocal-link tests passed (113 distinct directed cases overall).

The new native C witness uses two ordinary live function owners and
real weakref objects. Under the actual graph lease, the forward and
backward addresses of the ordinary list and both target buckets are
checked after basic-ref reorder, middle unlink, head unlink and
terminal target cleanup. The reverse row points to exactly the
observed physical directory entry. Both callback invocations occur
once and the final lists and buckets are empty. The final binary
passed 31 executions. Four prior pcc0 finalizer/late/terminal GC
regressions also passed on this archive.

Twenty actual-body model scenarios (ten deterministic order seeds,
each with normal and failed allocation during late restoration)
observe all reciprocal main/late and target-bucket words, disjoint
main/late identities, reverse ownership, finite chains, no duplicate
callback delivery and exact retirement of raw rows. Source mutation
controls reject lost reciprocal writes or a wrong initial head.

| Artifact | SHA-256 |
| --- | --- |
| Native witness source | `7e1170d368f802bdfc148efc0d454686f1dd538b1a91e01a3064dbe2df78a074` |
| Native witness binary | `bb926db78d93730f5f3a5093c669c52e92467ac2c8ef9fa532b38333574262ca` |

No hosted CI was triggered.
