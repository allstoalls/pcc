# Ordinary current-carrier tracking count note

## Formal scope

The [ordinary FUNC lexical return](2026-12-25-gc-ordinary-func-lexical-return.md)
ends with an explicitly conditional tracking action. This separate
source-bound proof closes the selected local count-note substep, not that
whole action. Production GC, the proof engine and earlier theorem premises
are unchanged.

- `extract_tracking_count_note` binds the actual signed thread-local and
  shared count declarations, primitive bindings, complete helper and caller
  AST identities, and the selected ordinary caller's count-one call site.
  It translates the real in-range local read/add/guard/store/return, not an
  assumed count transformation. The other path is outside the source
  projection. The caller's reachability and its other actions are not proved.
- The existing capture projection's global symbol map 0–22 is unchanged.
  Two distinct modeled words are appended for the selected carrier's local
  count and the shared count. These are stable valid source/model binding
  premises for one admitted carrier, not a claim that every carrier shares
  the same TLS word.
- `ordinary_range` derives the actual signed range guard from a valid
  nonnegative pending count `d < 63`. The increment is then 1–63 and
  fits the source's signed count storage. `actual_count_result` derives
  the actual projected helper's completed execution for an increment of one
  and the exact named reached memory `noted(m, d)`, from the prior local
  word and the proved range, without a free after-state assumption.
- `note_heap`, `note_heap_word`, `note_next`, `note_local_count`,
  `note_other_global` and `note_shared_count` derive the projected frame
  from that exact poststate: every projected object word and the allocation
  frontier are unchanged, the local count increases by one, and every
  other distinct modeled global (including the shared count) is unchanged.
  Other valid carrier states, other tracking steps and other thread
  contributions are outside the selected source/model scope.
- `old_contribution` and `reached_contribution` derive the two-word numeric
  observations before and after this actual substep using the existing
  memory primitives. For a known shared word, the selected carrier's
  contribution plus that shared value increases by one. This is not an
  assertion about the shared value alone or the complete process census.

The source identities checked on Linux were:

| Source | SHA-256 |
| --- | --- |
| Runtime tracking source (`freestanding_gc_tracking.py`) | `3cc38d57021654c6ca588eede002849a255e329efc0ded6463a0613b8c1886f0` |
| Runtime state declarations (`freestanding_gc_state.py`) | `507fe31d7d23ed2d33fa42b04c56212ec7813ee61cef0f0ba198a9380e8dfdee` |
| Unchanged prior capture source projection | `80d0e26ff80321d099188eb0bca8f9d745c82efeb8b3f211a703485ab2c8aeba` |
| Generated count-note source projection | `84189bc7231d08e4f9240374672ede02d6ec5f4fc68e7619c0a95b2d33ec9c95` |
| Checked count-note proof | `b5be408e23de8065fa28ffd29394dee7f997135fc6059cf24b2b32726ec9d63c` |

The exact complete normalized helper and caller AST hashes are also present
in the generated source and locked by the extractor.

## Verification

Linux x86-64, source parent `6823c26d7537b4473e99b4a74ef357525e2e6bfd`,
Python 3.15.3, pytest 9.0.3. All sixteen audited earlier source, model and
fixture files matched the bytes of that source parent. The later
`f8d4d9159792b4f2cd574fcfd45eac4fd0c7ddc8` change was confined to marker
progress workflow, scripts and tests, disjoint from this proof scope.

| Check | Result |
| --- | --- |
| Actual generated source and old-plus-appended symbol identities | Exact |
| Default project and complete independent generic proof gate | 1/1 passed |
| Source identity and logical rejection controls | 8/8 passed |
| Exact designated rejection of changed formal theorems | 4/4 (no update, wrong increment, changed unrelated word, wrong contribution) |
| Semantics-preserving source syntax variation refusals | 2/2 |

The original generic test checks the actual accepted declaration count and
exact independent family/function signature sets against the entire
project-kernel signature. It invokes the unchanged independent checker on
all certificate lines, not only the new declarations. It does not print the
numeric declaration count or persist the certificate bytes; no numeric
count or exported certificate digest is claimed for that run.

The complete generic proof test took 13.36 s; its existing process-tree
guard terminated normally with status COMPLETE, return code 0, elapsed
14.960 s and peak tree RSS 186,097,664 B. The eight controls completed in
39.05 s; their guard terminated normally with status COMPLETE, return code
0, elapsed 39.569 s and peak tree RSS 123,228,160 B. Both used the existing
ordinary 2,400 s / 16 GiB outer limits. The four logical controls retained
their existing 90 s individual subprocess bounds. These are correctness
receipts, not performance comparisons. In the initial check the final
contribution proof's redundant local-read equality rewrite was rejected;
removing only that already-normalized proof step preserved all theorem
signatures, premises and actual generated source before the complete
successful rerun above.

Repository entrypoints:

- `tests/proof/test_recheck.py::test_exported_proofs_are_accepted[tracking_count_note]`
- `tests/proof/test_tracking_count_note.py`

No native execution is claimed for this proof-only count-note tranche.
The existing ordinary public constructor/callback/live-ownership witness
is unchanged and does not prove this count substep in the runtime. A
source-matched normal public tracked-count observation remains a separate
runtime evidence obligation.

## Remaining GC proof

This count-helper leaf imports existing memory/refinement definitions,
not the earlier lexical result theorem. Its projected execution and
whole-object-heap frame are a substep for a future actual composition at
the named lexical reached state. It does not yet construct the actual
`CompletedTrackAction` or discharge that action's whole preserving witness.
The actual full tracked/young header transition, ordinary carrier log
contribution, completed tracking publication and materialized census/index
correspondence remain separate formal source obligations. The complete
root/virtual-thread correspondence, actual marking and collector
disposition/sweep, other carrier count states, resource failures and
concurrent paths are not proved here. The prior concrete specialized
literal whole-memory corollary remains separately required. This is not a
complete end-to-end GC verification.
