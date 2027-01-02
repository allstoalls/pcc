# Measuring Python features

Run the same Python operations in CPython, in a program produced by pcc0
and in one produced by native pcc1. The compiler images, source root and
runtime must belong to the same build. Keep the benchmark checkout fixed.
Use a fresh output directory under the shared process-tree guard in
[the validation workflow](../../docs/validation-workflow.md).

```sh
uv run --frozen python -m benchmarks.python.feature_costs --inventory
uv run --frozen python -m benchmarks.python.feature_costs --builtins
uv run --frozen python -m benchmarks.python.feature_costs --syntax
uv run --frozen python -m benchmarks.python.feature_costs \
  --source-root "$ROOT" --archive "$PCC_RUNTIME_ARCHIVE" --pcc1 "$PCC1" \
  --out "$OUT" --group operations --group iteration
```

Omit `--group` to run every registered group. Each worker imports a copy of
the selected module and its local dependencies. A group compiles once per
driver. The controller checks the executable's native linkage and records
the compiler command, tool and input digests, elapsed compilation time,
and each process launch including imports and shutdown. It rotates launch
order after each round.

The time inside the loop is separate. Each case checks a fixed answer
for 64 iterations before starting the clock. The controller discards the
first launch of each program and compares every checksum,
including the warmup launch's checksums, against CPython. A mismatch fails
the group. The report retains the raw times, median nanoseconds per
iteration, and the ratio of native time to CPython time at n, 4n and 16n.
A ratio above one means PCC took longer for that operation. Increase the
batch count for short cases. These comparisons identify work to investigate.
Use the [paired performance workflow](../../docs/performance-workflow.md)
to accept any optimization.

A `python.*` key exercises a specific behavior of the corresponding
[feature](../../specs/features/python.json). A `core.*` key adds an ordinary
operation outside that inventory. The primitives reuse the handler's actual
Python functions. Neither a case nor a timing certifies the whole feature.
The inventory distinguishes runtime cases, unsupported syntax, C extensions,
and integration requirements. A feature without a case remains visible.

The builtin index maps each of the 73 [Python 3.15 builtin functions and
types](https://docs.python.org/3.15/builtins/functions.html) to an operation
that calls it. This includes frozendict and sentinel. The site group runs
the reference with site enabled for help, with the user site disabled. Stream
cases use a fixed input buffer or read their own source. The breakpoint
case installs and restores a local hook. No interactive input is required.
Use the per-group times to interpret construction, iteration and result use
together. A single call shape cannot certify every accepted argument.

The syntax index reads the running [CPython AST](https://docs.python.org/3.15/library/ast.html)
and names the files with examples of each statement, expression, operator,
pattern and type parameter. It excludes the launcher and result registry.
This checks for missing source forms. A type declaration may execute at
import time. Its case measures the subsequent access, not the cost of
parsing it. A syntax entry alone proves neither full behavior from the
[language reference](https://docs.python.org/3.15/reference/) nor speed.
Compare each reported answer and measurement with the reference process.

To add a group, define `CASES` in a module under `features/`. Use a literal
mapping from each unique key to a function and its expected integer answer
for 64 iterations. A function takes the operation count and returns a
deterministic sum. Keep setup outside the loop unless it is the operation
being measured. Test the result independently and include the relevant
normal and exceptional behavior.

The `data_model` group includes three calls to the same base implementation.
`super-explicit` requests a new `super` on each iteration. `super-proxy` keeps
the proxy and looks up the method each time. `super-bound` keeps the bound
method. All three pass the same integers to `Base.score`. Compare their
timings within each engine. An optimizer can fuse a lookup and call, so a
difference alone cannot establish how many objects were allocated.

## Use the compiler from a measured self build

Under the same lock and process-tree guard, point to a completed
[two-stage observation](../../docs/development-tools.md#measure-the-ordinary-self-build).
Use a new output directory for each command.

```sh
uv run --frozen python -m benchmarks.python.self_hosted --pair "$PAIR/pair-1" \
  --out "$OUT/programs" --program objects --program strings
uv run --frozen python -m benchmarks.python.self_hosted --pair "$PAIR/pair-1" \
  --out "$OUT/features" --group primitives --group classes
```

The reader verifies the frozen source and runtime, the native compiler
hash and linkage, matching IR counts and zero fallback. It checks inputs
again before marking `comparison.json` complete. Each program must compile
to identical bytes with both drivers and match CPython on every launch.
Wall time and CPU time use the median of five launches after warmup.
Maximum RSS includes all five measured launches. Compare process CPU
only when the reference clock resolves a positive duration.

The group option runs the ordinary feature harness with 16 batches.
Keep the group reports for the execution report below. The background
CPU observation covers program launches or the entire group including
compilation. Busy observations can locate gaps. They cannot establish
that a compiler or runtime change improved performance.

## Execution report

Use one frozen suite and compiler for all ordinary groups. Render the full
table from one report or several disjoint groups from that same run.

```sh
uv run --frozen python -m benchmarks.python.feature_report "$OUT/report.json"
```

Each row shows the reference nanoseconds at the largest size and the native
ratios at all three sizes. The table includes failed and unmeasured groups
in the denominator. A lower median at every size is a screening result.
It does not establish a causal improvement. The separate compilation table
measures building the executables. Keep the original receipts for individual
launch times, paths, samples, diagnostics and hashes. The compact table
excludes local paths and checks the compiler, runtime and workload identities,
all answers including warmup, and the recorded medians. Extension experiments
use separate inputs and reports.

## Extension calls

The extension cases use the original C source, required ABI symbols and
Python probes. Keep the CPython C compiler in the explicit reference step.
The owned step builds the shared library with pcc0 and the self backend.
`--pcc1` selects the compiler of the Python application. Each functional
check writes a receipt only after confirming the expected answer. Under
the same resource guard, run the three commands in order.

```sh
feature=python.capi-matrix-slots
uv run --frozen python -m benchmarks.python.capi_features "$feature" \
  --reference --out "$OUT/reference"
uv run --frozen python -m benchmarks.python.capi_features "$feature" \
  --pcc1 "$PCC1" --out "$OUT/owned"
uv run --frozen python -m benchmarks.python.feature_costs \
  --source-root "$ROOT" --archive "$PCC_RUNTIME_ARCHIVE" --pcc1 "$PCC1" \
  --extension "$feature" --reference "$OUT/reference" --owned "$OUT/owned" \
  --out "$OUT/timing"
```

The timing command verifies both images against the receipts, checks the
loaded file in every process and exercises the same Python operation.
Compilation and linking contracts, initialization-only symbols and deliberate
sleeps have separate checks. They never enter the operation ranking.

## Paired feature trials

Run under the same guard with `--no-performance-lock`. The driver takes the
shared lock for the three builds, for the warmup and for each pair. It holds
nothing while it waits for a quiet host, so other sessions can build in
between. It refuses a guard that holds the lock.

Use separate frozen directories for the base, a fresh independent build of that revision, and the candidate. Each must
contain a `revision` file, its compiler sources at `source/pcc`, and its
verified runtime archive and provenance at `runtime/libpy_runtime_pcc_py.a`
and `runtime/libpy_runtime_pcc_py.a.provenance.json`. Add `--native` to use
the corresponding `images/pcc1` in each directory. The default uses pcc0.

```sh
uv run --frozen python -m benchmarks.python.feature_trials \
  --base "$BASE" --control "$CONTROL" --trial "$TRIAL" \
  --out "$OUT" --group operations --pairs 5 --batches 128
```

Use `--feature python.calls.keyword-only-methods` with `--group classes` to
time one case at all three sizes. Repeat the option for more cases in the
group. The complete source is still compiled for every arm. Selection happens
at launch and the report records the requested names. A focused run only
qualifies the selected cases. Omit the option to measure the whole group.

When one feature is the objective and the others are controls, name it
with `--target` and give its [candidate record](../../docs/development-tools.md#record-a-performance-idea)
with `--idea`. The record has to show that the change can save at least 10%
of this operation. Tune checks each complete pair against the warmup answers
and uses the largest size for the remaining win count. A clear adverse
trend at a smaller size also returns the target for diagnosis. Without
a target it waits until every selected feature has a stop reason. The
first launch and busy pairs cannot earn wins. A trial waits at most 30
minutes in total, or `--wait-limit` seconds. It stops after five minutes
without a quiet window if nobody was building in that time. Read individual observations in
`attempt-*.json`, the latest decision in `progress.json` and early exits in
`stopped.json`. A stopped trial has no selectable timing report.

On Darwin, add `--time-builds` to measure compilation separately. The
three initial builds warm up the host and produce the programs used for
execution. Each later round rotates the independent control and alternates
which compiler goes first. Every invocation has a fresh directory and
disabled compilation caches. A timed image must match its initial image
byte for byte. The report's `compile_trials` records the build order,
per-process timings, user plus system CPU seconds and elapsed nanoseconds.
These measurements cover the complete group even when `--feature` limits
which cases the programs run. They do not measure self-hosting.

The programs share one input directory. The two base builds must have
identical source, archive and executable bytes. Every launch checks each
answer against CPython. The first launch warms up the programs. Later
launches alternate the base and trial and rotate the control and CPython.
The [shared scoring rule](../../docs/performance-workflow.md#what-a-number-of-pairs-can-show)
compares each operation at each size with the no-change control. Keep
the compiler identity with the report. A pcc0 result qualifies only the
output of that driver.

### Resume a feature comparison

One trial of a queue runs at a time. The CLI exits with status 3 on a load
timeout or repeated exclusion. It writes `.pcc-feature-timing-paused.json`
in the main checkout's build directory. Use the same directory throughout
a campaign if setting `--queue DIR`. Further comparisons in this queue
must resume the interrupted trial. Inspect the preflight minimum, median
and longest quiet streak in `stopped.json` before retrying. Pause competing
builds and keep disposable outputs out of indexed directories on macOS.

Repeat the live command with the same roots and measurement settings,
adding `--resume OLD_OUT` and changing `--out` to a fresh directory.
The driver checks the input set and copies the three verified programs.
It runs a fresh warmup, checks prior answers against CPython and continues
the original order at the first missing pair. Accepted losses and ties
stay in the series. Load exclusions and warmups never count. The original
evidence remains intact. A further load stop points to the new directory.
Timed builds and stops due to candidate performance cannot be resumed.
A changed driver can only continue a trial that has no accepted pair yet.
