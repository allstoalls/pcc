# Ordinary current-carrier tracking count and candidate-log suffix

## Formal scope

The [ordinary FUNC lexical return](2026-12-25-gc-ordinary-func-lexical-return.md)
requires an explicit preserving tracking action at the actual reached
constructor state. The [ordinary tracking count note](2026-12-25-gc-ordinary-tracking-count-note.md)
proves the selected local count update. This separate source-bound proof
extends that update through the actual consecutive post-header source cut:
count note of one, positive young-policy query, and candidate-log append.
It does not yet discharge the whole tracking action or prove that the
earlier full-header update and branch selection have executed. Production
GC, the proof engine and previous theorem premises are unchanged.

- `extract_tracking_young_note` locks the actual ordinary log helper,
  selected caller cut, primitive bindings, TLS/young-word declarations,
  layout constants and positive ordinary young-policy literal. It
  translates the actual existing-chunk in-room read/store/advance/return,
  not an assumed preserving transformation. It rechecks the previous
  count-note source projection exactly, imports its already checked
  `tracked_count_note` definition, and appends two distinct symbol
  bindings to the prior 0–24 map. The selected source helper's other
  paths are outside this projection.
- For one admitted stable carrier with valid existing log storage, a
  natural used count below the actual capacity, and an initialized
  writable candidate word holding a modeled pointer, `actual_log_append`
  proves the actual selected helper completes in the named two-write
  memory `appended(m, chunk, k, owner)`. The old candidate value is not
  assumed empty. The source-computed item place, extent bound, next
  used count and signed count bound are proved; the candidate and used
  count locations are distinct. Existing ordinary stable exclusive
  carrier use and valid source/model cell bindings are premises.
- `appended_candidate`, `appended_used`, `preserves_earlier`,
  `preserves_distinct_block`, `appended_global` and `appended_next`
  establish the exact new candidate, incremented used count, unchanged
  earlier entries, all words of any different storage block, all other
  projected global words, and allocation frontier. This is not whole
  memory equality: the log storage itself changes. The log records a
  candidate, not an owning edge, registered root or materialized node.
- `actual_count_log_suffix` derives the actual consecutive source cut
  result `Done(combined(m,d,chunk,k,owner),Tt())`, starting at the
  named input memory of the already selected newly-tracked branch. It
  uses `actual_count_result` for the existing ordinary local count
  premise `d < 63`, transports the actual log and young-word premises
  across the resulting `noted(m,d)` using that accepted source frame,
  and proves the actual positive query and append. The new count/log
  memory is therefore derived rather than assumed.
- The combined frame lemmas preserve earlier recorded candidates,
  every projected word in any valid distinct managed object block,
  and the allocation frontier. They derive the incremented selected
  local count even after the append (all globals are unchanged by the
  log helper); all other distinct projected global words are unchanged
  by the combined cut. Thus for the valid distinct FUNC and supplied
  tuple, their counts, tag and five owning-role cells are preserved
  across this selected source cut, under the explicit storage-distinction
  premise. No full live-object census or markability is inferred.

The exact source identities were:

| Source | SHA-256 |
| --- | --- |
| Actual runtime tracking source | `3cc38d57021654c6ca588eede002849a255e329efc0ded6463a0613b8c1886f0` |
| Actual runtime state declarations | `507fe31d7d23ed2d33fa42b04c56212ec7813ee61cef0f0ba198a9380e8dfdee` |
| Previous generated capture projection | `80d0e26ff80321d099188eb0bca8f9d745c82efeb8b3f211a703485ab2c8aeba` |
| Previous generated count-note source | `84189bc7231d08e4f9240374672ede02d6ec5f4fc68e7619c0a95b2d33ec9c95` |
| Generated candidate-note / consecutive suffix projection | `c0744eefe3fe67f2805a9e6aa5c7dfc4cd3a2005513226b5dbb6ebbb139667c9` |
| Checked candidate-note / consecutive suffix proof | `06f21dad6f91ce1833eb83cfd85c7cc2e670302013ed6891b7340dfe85c3d95a` |

Complete normalized helper/caller/policy AST hashes are also present in
and locked by the extractor and generated source.

## Verification

Linux x86-64, Python 3.15.3, pytest 9.0.3. The exact source audit of
`c4ddcd000252712b515263e63c04399031443796` covered 27 earlier runtime,
source, proof and fixture files, all byte-identical to their audited
source identities. The two following commits up to
`bdff113ec302cc9e5cf0a63f126da6e183eecbc0` changed eleven Python codegen,
pipeline and associated test files, all disjoint from this proof scope.
The actual proof run used the identical scoped source bytes.

| Check | Result |
| --- | --- |
| Actual source extraction, prior symbol identities and reuse of checked count definition | Exact |
| Default project and complete independent generic proof gate | 1/1 passed |
| Source identity and designated logical controls | 10/10 passed |
| Exact designated rejection of changed formal theorems | 5/5 (wrong candidate, wrong used count, changed earlier candidate, omitted append, wrong local tracked count) |
| Semantics-preserving source syntax variation refusals | 2/2 |

The original generic proof test checks actual equality of the complete
independently accepted declaration count and exact family/function name
sets with the entire project-kernel signature, not just new declarations.
It does not print that numeric count or persist certificate bytes; no
numeric declaration count or exported certificate digest is claimed.

The complete default generic test took 14.45 s. Its original process-tree
guard completed normally with status COMPLETE, return code 0, elapsed
15.974 s and peak tree RSS 191,569,920 B. All ten controls completed in
49.82 s; their guard completed with status COMPLETE, return code 0,
elapsed 50.493 s and peak tree RSS 126,050,304 B. Both used the existing
ordinary 2,400 s / 16 GiB outer limits. The five formal rejection controls
retained their individual 90 s subprocess limits. These are correctness
receipts, not performance comparisons. The original proof's
`count_preserves_at_word` attempted congruence had an underconstrained
function-typed binder. The successful rerun changes only that equality
transport to use the prior checked `note_heap_word` and checked offset
identity. All theorem statements and premises, actual source extraction
and other proof bodies are unchanged.

Repository entrypoints:

- `tests/proof/test_recheck.py::test_exported_proofs_are_accepted[tracking_young_note]`
- `tests/proof/test_tracking_young_note.py`

No native test execution is claimed for this proof-only tranche. Existing
ordinary public constructor/callback/live-ownership evidence remains
separate; it does not establish this private candidate-log substep. A
source-matched normal public runtime count/tracking observation can
corroborate public behavior, but is not proof of every selected branch or
of candidate-log contents.

## Remaining GC proof

`Memory.Flags` is a seven-bit projection. The actual ordinary full signed
flag storage includes the young bit outside that projection; the prior
projected disabled word cannot alone establish the full initialized
header value. The full-word fresh constructor/allocator source
correspondence, actual ordinary policy and selected tracked/young header
transition, and the source control from the exact lexical reached state
to this cut remain to be proved. Only then can the named source state,
actual count/log execution and local heap-model relation discharge the
actual lexical `CompletedTrackAction` witness. A candidate append is not
itself a proof of tracking registration, complete roots, or collector
markability; materialized census/index correspondence, registered/compiler
and virtual-thread root completeness, marking/disposition/sweep, other
ordinary count/log cases, resource failures and concurrent paths remain
separate obligations. The earlier concrete specialized literal whole-memory
corollary remains separately required. This is not a complete end-to-end
GC proof.
