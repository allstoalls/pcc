# Ordinary FUNC: ownership at the full-header lexical cut

This composes the [full-word lexical prefix](2026-12-25-gc-full-func-lexical-prefix.md) with the existing local ownership proof for the same successful, supplied-tuple constructor path. It stops **before tracking**.

- `actual_full_supplied_lexical_owned` has the exact 33 arguments of `actual_supplied_lexical_owned`. It constructs both checked input witnesses; it takes no post-state or prior proof of their agreement as a premise. The full-word prefix uses `heap.counts(tuple_)` as the source tuple count.
- Both projected executions are the same source computation. Equality of their successful results identifies their *projected* post-states; the full-word and projected memories are related by `HeaderPair`, not equated. This ties the full source result to the original `Allocate`-then-`Link` model and its `Sound` witness.
- The two full-view count words agree with that model. The function has one modeled owner; the captured tuple's count increases by one but its external owner count is unchanged. The full-view capture slot, actual role-one visitor field and counted model edge name the same target. A `Reach` path through the function's owner and this edge proves the tuple is live **in this local model**.

## Verification

On Linux x86-64 at base `80a3ce0b36453e70a30071605f81ca9c502a4406` (tree `2501e460944f3d250b9dfac5ae0cb842d81938ff`), CPython 3.15.3, pytest 9.0.3:

| Scope | Result |
| --- | --- |
| `tests/proof/test_recheck.py::test_exported_proofs_are_accepted[full_func_lexical_ownership]` | 1/1, 64.97 s. Existing project checker plus complete independent certificate recheck, with declarations and signature coverage checked by the existing gate. |
| `tests/proof/test_full_func_lexical_ownership.py` source-input contracts | 2/2, 0.06 s. Exact original binders and actual call arguments. |
| Same file, four false-theorem controls | 4/4 rejected at the designated declaration by the unchanged checker in separate processes (55.78, 54.39, 55.62, 57.25 s). These change only propositions; no mutated runtime is executed. |

This is a proof/test addition, not a production change or a new native run. The ordinary native count/callback witness at `77ed9ba` is separate behavioral evidence, not a proof of this internal relation. The prior model and stable successful allocation/publication premises remain explicit. Actual tracking registration, root handoff after tracking, complete census, collection and other supported paths remain separate obligations for issue #231.
