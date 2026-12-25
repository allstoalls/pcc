# Complete pytest groups in unified native CI

`.github/workflows/pcc1-package-parity.yml` owns Stage1, the existing native
checks, and **both complete pytest marker groups on all four native platforms**:

| Platform | Runner | Compiler format |
| --- | --- | --- |
| macOS ARM64 | `macos-15` | Mach-O ARM64 |
| Linux x86-64 | `ubuntu-24.04` | ELF64 x86-64 |
| Linux ARM64 | `ubuntu-24.04-arm` | ELF64 AArch64 |
| Windows x86-64 | `windows-2022` | PE32+ AMD64 |

On push and pull request, each platform runs `-m 'not integration' tests` in
24 jobs, `-m integration tests` in 16 file jobs and two GCC torture program
jobs, and the GC pressure tests in one, so `pytest-markers` has 172 jobs. All are actual pytest execution, using the
unchanged `pyproject.toml` default `-n 6 --dist=loadgroup`, except that a macOS
shard starts three workers, one per core of the runner. There is no separate
`workflow_run` consumer, no second dispatch, and no latest-master condition that
discards an older run when a peer advances the branch. Changes anywhere under
`tests/` also trigger this unified workflow.

## How the tests are divided

The whole tree has about 84,000 ordinary and 13,800 integration tests.
Collecting it takes about 800 MiB in each of the six workers, which alone
exceeds the 4 GiB macOS limit, and neither group fits one job's time limit.
`scripts/ci_pytest_shards.py` therefore assigns the ordinary files to 24 jobs.
The 16 numbered integration jobs balance every file except the oversized
`tests/c/test_gcc_torture_self.py`, excluding its historical weight before
assignment so no numbered job reserves capacity for separately owned work.
Two additional integration jobs
collect that file and divide its exact original xdist program groups by a
stable hash of the group name, keeping all cases of a program in one job and
their original order. Both independent complete collections must agree, and
their owned expected and selected nodes must together contain the full
inventory exactly once. The division depends only on the checkout. Measured times of the slowest
files (`scripts/data/ci_pytest_seconds.json`) balance the jobs; a stale time
cannot drop a test. A job collects only its own files (or the one split torture file), keeps
running after a failure, and has its unchanged time limit to itself. These
jobs compile with pcc's default IR passes and caches; only the Stage gates turn
them off.

`scripts/ci_bootstrap_partition.py` names two sets of integration tests that
have a job of their own on every platform:

* The bootstrap owner builds Stage2 and Stage3 in the producer job. The two
  stages share the whole 3,600 s limit.
* The pressure owner builds a runtime archive that collects at every third
  allocation, and runs six programs with it, one per collector configuration.

No host can run every test. A job passes when all tests that its host can run
pass, and it records the others. The `pytest-coverage` job then reads the raw
reports of all these jobs and of the source lanes. It requires every test to
pass on at least one platform or in one source lane, and both owners to pass on
every platform. A test that passed nowhere fails the check unless
`NOT_RUN_IN_CI` in `scripts/ci_pytest_coverage.py` names it with a reason, such
as a physical Metal GPU. Skips and expected failures do not count as passes.

## One Stage1 build, source-bound artifacts

The original producers remain `other-platform-native-wheel` (Linux x86-64,
Linux ARM64, Windows x86-64) and `pcc1-package-parity` (macOS ARM64). Their
Stage1 commands, 7200-second allowance, thread/atomic runtime configuration,
five-collector canaries, resource limits and later native/wheel checks remain.
The independent preflight is not added to the Stage1 critical path.

Each producer exports its successful Stage1 **before** later native checks can
fail. The dependent pytest matrix waits for the existing producer jobs, then
downloads only its own platform's artifact from the same workflow run. Names
and manifest admission bind repository, workflow, run ID, attempt, source SHA,
source digest, target ABI, exact compiler/runtime bytes and original receipts.
A later prior/wheel failure remains a failure; it does not suppress an already
admitted Stage1 input. Missing exports fail the dependent download/admission,
not a silent skip or test pass.

Import rejects wrong platform/binary ABI, stale source or attempt, non-threaded
runtime configuration, changed hashes, duplicate/unexpected tar members,
links, traversal and existing destinations. Runtime provenance is checked
against the current checkout. No exporter/importer builds or provisions native
inputs; the consumer installs the project in editable form, which builds no
runtime and no compiler, so that `uv run pcc` in a test is the installed
command. Original receipt bytes and absolute producer paths are preserved; a
different checkout path is not silently rebased.

The tests' temporary files are outside the checkout (`scripts/ci_test_temp.py`).
A program inside it has the checkout's `pcc` package beside it, and
`import pcc` then compiles about 35 modules with every such program.

Linux/Windows integration gets a byte-identical copy of the original shared
Stage1 receipt, without a symlink or another compiler copy. macOS's
`shared_stage1_pcc1` fixture explicitly rechecks the CI lease/source/hashes and
uses the imported compiler. Both routes fail closed on absent/stale admission
instead of falling back to a hidden Stage1 rebuild.

## Fixed-point ownership and manual selections

The default is `full_chain=false`, `pytest_selection=both`. In this mode:

* Producer jobs build Stage1 once. Linux/Windows retain their five-GC native
  canaries; macOS retains its original native publish barrier.
* Each producer job then runs the bootstrap owner,
  `test_pcc_bootstrap_full_gc0.py`. It owns the real Stage2/Stage3 builds,
  native checks and raw-byte fixed-point assertions.
  Reusing Stage1 is not fixed-point evidence. An interrupted or timed-out chain
  is not a pass.

The existing manual producer-owned full-chain route remains available, but
requires the explicit combination `full_chain=true`, `pytest_selection=not
integration`. That mode runs the existing Linux/Windows producer `--full-chain`
five-GC Stage2/Stage3 validation, the non-integration pytest jobs of all
platforms, and the macOS integration jobs. The macOS producer builds only Stage1
and then runs macOS's sole Stage2/Stage3 fixed-point owner. The configuration
log and input descriptions explicitly identify this exception to the
non-integration subset, so no platform silently loses its fixed-point owner.
This mode does not claim complete Linux/Windows integration pytest coverage.
Combining `full_chain=true` with `both` or `integration` fails the configuration
job before any heavy job starts, rather than executing the Linux/Windows
Stage2/Stage3 chains twice or silently dropping tests.

A normal manual unified run can choose `both` (default), `integration`, or
`not integration` while leaving `full_chain=false`. For example, the explicit
legacy mode is:

```sh
gh workflow run pcc1-package-parity.yml --ref master \
  -f full_chain=true -f pytest_selection='not integration'
```

This is a documented operator command, not an instruction to duplicate an
active CI run.

## Limits and honest results

The integration group also runs the unchanged WeakSet regression programs
with explicit host pcc0 and admitted native pcc1 owners. A fresh CPython process
owns pcc0 so pytest's native API routing cannot relabel it. Both owners use the
admitted threaded runtime, default Python IR passes, all five collectors and
the original semantic expectations; a read-only collector query verifies the
selected backend. The original peer tests remain selected, and the ordinary
marker enables their CPython 3.15 reference opt-in. Owner receipts, compile
logs and host implementation identity are retained under `weakset-owners/`.
This supplemental coverage is execution-pending until CI runs it; source
review and harness unit tests are not native semantic acceptance.

Each job has its own watchdog allowance: 2400 seconds for an ordinary job and
3600 seconds for an integration job. Linux/Windows retain the
16 GiB tree ceiling. macOS uses the existing observed-memory admission with a
4 GiB ceiling, 2 GiB floor and 512 MiB reserve, never rounding a low observation
up. Windows uses the real Job Object watchdog; POSIX uses the existing sampled
process-tree watchdog. The outer guard does not take the performance lock that
selected bootstrap tests own. No cap or deadline is increased to fit the suite.

These budgets are **not** evidence that every complete group currently fits.
Unsupported OS-specific tests, unavailable dependencies and resource failures
must be diagnosed as actual results; this integration adds no blanket skips,
file allowlists, `-k`, `--ignore`, `-n0`, collection-only substitute or IR/model
replacement for native execution. Original hardware/opt-in gates are recorded
as explicit inventory gaps, not universal coverage.

All workers record their full matching inventory and actual selection.
Live phase reports, JUnit, guard logs and terminal receipts distinguish actual
passes, failures, unexecuted fail-fast tails, deselections, skips and xfails.
`PASS_WITH_GAPS` is not a whole-suite or all-hardware pass; `pytest-coverage`
decides whether the gaps are covered. A local contract test
or miniature six-worker test is not native four-platform qualification.

The frozen `85b0e08c` research comparison source remains checked out separately
and hash-validated; current source never substitutes for that immutable baseline.
The PyPI release workflow is separate and unchanged.
