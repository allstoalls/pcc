# Ordinary FUNC lexical return with a conditional tracking action

## Formal scope

This extends the [ordinary reached FUNC capture and ownership prefix](2026-12-25-gc-ordinary-func-reached-prefix.md)
without changing production GC, the proof engine, or its existing source
proofs.

- `extract_func_lexical_return` locks the actual ordinary constructor
  wrappers, entry/allocation guards, selected local capture dataflow,
  self/temporary-owner guards, one explicit tracking call and same-owner
  return. The actual supplied capture and locally-created temporary flag
  are retained in the generated source cut. Nonselected paths are not
  admitted.
- `actual_supplied_lexical_owned` constructs the exact reached lexical
  prefix from the prior 33 source and local ownership premises. It derives
  the selected supplied capture, no temporary object and same allocated
  owner from actual source execution. The whole extended source result
  projects to the already checked actual prefix result, not merely a
  pointwise cell model.
- `ordinary_suffix_once`, `conditional_named_return` and
  `conditional_ordinary_return` derive exact ordinary return control:
  the public wrappers provide no self, the actual no-temporary local
  selects the ordinary suffix, the explicit tracking action is called
  once and **if** it completes, the same allocated owner is returned.
- The conditional local model/count/role lemmas preserve the prior Sound,
  live owner and caller ownership **only under**
  `CompletedTrackAction`: an explicit execution witness at the actual
  reached state plus a preserving local counted-model and source-frame
  relation. This module does not construct or discharge that action
  witness. It does not prove actual tracking correctness, successful
  tracking registration or markability.

The generated source SHA-256 is
`d04fc175931fc39daf0b99eb0a7d5871c0e5d29b95cc4bf1bfcfb8fc8ba340a0`.
The preceding capture source and proof definitions are unchanged.

## Verification

Linux x86-64, exact source parent `08286f95cb7c14f737f3617c3a560b56979a487b`,
Python 3.15.3. The default project checker and unchanged independent
checker ran under the existing complete standalone whole-group partition
gate; there is no trusted imported-certificate rule.

| Check | Result |
| --- | --- |
| Actual source extraction and original binder identity | Exact; all 33 prior premises retained |
| Complete independent declarations / declaration groups | 1,231 / 1,228 |
| Prior complete canonical groups retained | 1,172 / 1,172, exact canonical identities |
| Independent standalone partition declaration counts (overlap intentional) | 544 / 544 / 544 / 544 / 94 |
| Full certificate SHA-256 | `e6c34f8cf91ff6228571baea151c11bfdbcc4708ca46321c7556458fd8224f84` |
| Exact source and benign logical controls | 7/7, including exact designated rejection of 3 changed logical theorems and source-order refusal |

The actual default complete source/independent check took 57.283 s
wall time (134,586,368 B peak process-tree RSS); the seven controls completed
in 128.895 s (166,440,960 B peak process-tree RSS). These are correctness
receipts, not a performance benchmark or an engine optimization.
The unchanged full-signature helper verifies the exact group coverage,
individual certificate verdicts, and signature union. The prior capture
declarations are still included and the new source names are checked;
no existing independent coverage is removed.

The integrated repository leaf rerun took 54.269 s
(181,264,384 B peak process-tree RSS), with the entire manifest and
verified independent union identical to the checked result above.
Four focused source, premise, action-count and source-order controls
were rerun on that integration and passed. The three logical rejection
controls above used identical theorem bodies/signatures and test
definitions before integration; the proof-only docstring update did not
change their accepted full certificate.

Repository entrypoints:

- `tests/proof/test_recheck.py::test_exported_proofs_are_accepted[func_lexical_return]`
- `tests/proof/test_func_lexical_return.py`

The established ordinary public supplied-capture constructor/callback
and live ownership witness
`tests/python/test_gc_func_capture_ownership_native.py::test_actual_ordinary_supplied_capture_owner`
is unchanged. No new native run is claimed for this proof-only
conditional source-control theorem.

## Remaining GC proof

Real ordinary tracking action source correspondence remains open,
including the complete tracked/young state, actual carrier local count
and log contribution, and preservation of the local model at the actual
selected step. Actual constructor completion under that source action,
materialized census/index correspondence, complete roots and virtual
thread evidence, mark/disposition/sweep, failure and concurrent paths
are separate obligations. The earlier concrete specialized literal
whole-memory corollary remains separately required. Neither the
conditional action nor successful public constructor behavior discharges
those proof gates, and this is not a complete end-to-end GC proof.
