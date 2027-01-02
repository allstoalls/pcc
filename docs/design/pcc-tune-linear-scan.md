# Source-level register allocation experiments

[Issue 410](https://github.com/allstoalls/pcc/issues/410) moves beyond scoring
arithmetic factors. The compiler's Darwin arm64 emitter uses a function-wide
linear scan even when the Python IR tier is off. The research target is the
time PCC spends compiling PCC. Keep allocator, backend and whole-stage
observations separate.

## What changes

The [allocator](../../pcc/backend/self_backend_aarch64_darwin_regalloc.py)
already computes live intervals, handles calls and can coalesce copies.
The two-pool scan rebuilds the active list and sorts both free lists at
each interval. It searches for the fixed x0 assignment and rescans the
mapping to report used callee-saved registers. The caller computes a second
saved set after publishing coalesced groups.

The [generator](../../scripts/tune_scan/algorithms.py) produces complete
Python function bodies. It can compact a live list, keep it ordered by
expiration, cache an early expiry bound, use a free register mask, track
the fixed register's deadline or track the saved set during assignment.
The alternatives preserve the first active interval on tied spills, respect
the call barrier and never borrow a callee-saved register from an empty
pool. Expiration preserves the value's assignment. Eviction transfers its
register directly to the new value, so the set of assigned callee-saved
registers can grow monotonically.

For comparison see [LLVM live intervals](https://llvm.org/docs/CodeGenerator.html)
and [Graal's linear scan](https://github.com/oracle/graal/blob/master/compiler/src/jdk.graal.compiler/src/jdk/graal/compiler/lir/alloc/lsra/LinearScanWalker.java).
This test does not implement arbitrary interval splitting, change the spill
heuristic or move GC roots. The direct emitter uses the generated body
inside the actual allocator call for the duration of a trial. Ordinary
compiler settings and installed binaries stay unchanged.

## Protocol frozen before selection

* Collect 36 singleton worker inputs from the closure of `pcc/__main__.py`
  using `scripts/replay_pcc_codegen_worker.py --capture-context` on the host,
  Python IR passes off, direct indexed capture, zero fallback. Preserve the
  exact frontend, source, export, AST and PIDX identities. Sort module names
  by their schema-bound digest. The first 20 alternate training and blind
  roles. Reserve the final 16 for a direct comparison of the policies held
  after rounds one and ten.
* Each round proposes six previously untried programs near the incumbent.
  Record the opportunities on the training module. Validate each candidate
  on the ABI edge cases and every allocator input captured during reference
  emission. Use three rotating process CPU observations after warmup.
  Freeze the lowest median challenger before touching its blind module.
* On the blind module verify all assignments again. Rotate the parent, its
  independently compiled control and the challenger. Require a training
  gain, a blind CPU gain above the maximum control noise in at least four
  of five pairs, and exact object bytes. Veto a challenger if the diagnostic
  emission CPU time exceeds the slower parent observation by more than 10%.
  Retain the exact incumbent on rejection. Save all source programs by
  construction recipe and each actual challenger and winner as Python.
* On the final 16 inputs compare both retained bodies against the original
  mapping and object. Report allocator CPU and elapsed and CPU time from
  PIDX decoding to the encoded PCO separately. Discard warmup, retain all
  five rotating triples and check load windows. This serial backend result
  excludes frontend work, linking, the runtime build and execution checks.
  A busy observation cannot qualify elapsed speed. Deploying a winner
  requires a distinct review and qualification on the native compiler.

A study started after January 2, 2027 prices the scan first. It adds up the scan
and the backend CPU on the ten training modules and runs no round when the
whole scan costs less than 3%. It writes the two sums to `stopped.json`. A
promotion also needs a blind gain of at least
[10%](../performance-workflow.md#decide-whether-an-idea-is-worth-an-experiment).
The recorded study had neither rule. Its scan cost 0.24% to 0.61% of the
backend CPU on the blind module of each round, so today it would stop before
the first one. Audit still checks its receipt by the rules it ran with.

The study times and runs the arm64 emitter's own code, so it does not run on
Linux and says nothing about the x86-64 backend.
Use CPython 3.15.3, Darwin arm64 and the coordinator's process-tree guard
with `--no-performance-lock`. The study takes the shared lock itself.
Use an unused output directory.

```sh
uv run --frozen --python 3.15.3 python -m scripts.pcc_tune scan-registers \
  --context "$CONTEXT" --output "$OUT"
uv run --frozen --python 3.15.3 python -m scripts.pcc_tune audit-registers \
  "$OUT/report.json" --seal "$SEAL"
```

Audit reconstructs candidate identities from the recorded decisions, checks
the generation chain and recomputes all scores. It never executes saved
source or repeats timing.

## Whole-stage observations

The [recorded experiment](../../benchmarks/results/tune-410/README.md)
includes two patches against the same study revision. Apply each to an
independent checkout and commit the exact change locally. Include the
same deferred C API export fix (`9a0321e4df`) in both checkouts. With explicit
bootstrap approval and matching runtime archives, collect one
[ordinary self build](../development-tools.md#measure-the-ordinary-self-build)
in each checkout. Keep the runtime build time separate. Run the comparison
from a checkout containing this reader and the original study definitions,
with the recorded report and its SHA-256.

```sh
uv run --frozen --python 3.15.3 python -m scripts.research.compare_scan_self_builds \
  "$REPORT" --seal "$SEAL" --first "$FIRST" --tenth "$TENTH" --compare-modules
```

The reader verifies the ten selections and both Stage1 to Stage2 pairs.
It reconstructs the selected allocator source, compares every other source
file, and checks the target, worker routes, module counts, images and
fallback counters. Images must match within each generation. The report
also records the runtime archive hashes and the eligibility of each
observation. A positive change means the tenth value was larger. Use
Stage2 wall time including execution checks to describe native self-build
cost. Even two admitted single observations cannot establish a speedup.

With retained Stage2 artifacts, `--compare-modules` also checks both
worker inventories and hashes the raw PIDX and PCO files by module name.
For diagnostics it compares separate copies with just the absolute source
directory prefix replaced in plain and escaped string literals. The
diagnostic never changes the inputs, image check or timing eligibility.
