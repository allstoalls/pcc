# PCC validation

`.github/workflows/pcc1-package-parity.yml` is the single validation entrypoint.
The existing release-only publication behavior in `workflow.yml` is separate
and unchanged. This document describes execution policy, not a passing receipt.

## Purposeful publication

Intermediate commits use `[skip ci]`. A deliberately selected validation push
omits it and starts this one workflow. The planner compares the exact checked-out
SHA to the most recent successful same-workflow `main` run whose SHA is an
ancestor. It does **not** mistake `push.before` for the unvalidated batch base:
skipped intermediate source commits remain in the changed-path union. Missing
history, API access, ancestry, or a qualifying baseline selects a full run with
the original legacy gates. The plan artifact records the
actual base/run identity, event tip and each selection reason.

Frontend-only batches select the complete affected C++, Rust, Java-source or
Go test corpus. Shared/backend/runtime, unknown, renamed or deleted paths retain
legacy bootstrap, wheel and complete-marker qualification. Workflow/harness
changes retain the original legacy gates. Manual scopes only add obligations to a reviewed exact base range.

A full run executes the complete pytest on all four platforms. Beside it only the
source lanes in `REFERENCE_LANES` of `scripts/ci_validation_plan.py` run: they
install Go, a JDK or rustc, and their tests pass nowhere else. The other source
lanes would repeat tests of the complete pytest and serve the frontend-only
batches.

GitHub starts only a few macOS jobs at a time and cancels a job that has waited
six hours. The complete pytest therefore has fewer and longer jobs on macOS
(`PLATFORM_SHARD_COUNTS` in `scripts/ci_pytest_shards.py`), and no macOS job
repeats tests that those jobs already run.

## Bounded source evidence

The source runner collects the current revision, partitions every raw node into
ordinary, integration or explicitly reviewed external-reference activity, then
executes module/xdist-group-preserving batches. Unknown reference classification
never removes a test. Conditional Rust certification stays with its original
ordinary/integration test. The checked-in shared scope is a module inventory,
refreshed for ELF, Mach-O and ODR tests; historical counts/outcomes are not reused.

Collection uses a frozen, disjoint plan of at most ten complete modules per
single-process shard. Each shard has the 10-minute/1-GiB guard of a batch.
Every requested module, including empty
modules, must have an actual successful collector report. Missing, duplicate,
failed/skipped nested collection, malformed terminal evidence, or contradictory
selection/count/exit evidence stops the job before any test body. Exit 5 is valid
only for zero selected nodes; a globally empty raw inventory remains an error.
Completed shard receipts and modules still awaiting complete inventory survive
a later collection failure. Collection alone is never execution PASS.

All guards of a job share one bytecode cache beside its evidence directory, so
workers do not compile pcc from source again. The source check before and after
each guard reads a file again only when its inode state, which includes the
change time, differs. The checks at the start and end of a job read every file.

Only the exact complete canonical-node union feeds the existing global batch
planner, so undeclared xdist groups spanning collection shards still execute
together, including transitive module/group components above the target size.
The explicit `[tool.pcc-ci.group_policy.<domain>]` tables in `pyproject.toml`
may declare a group `resource-exclusion-only`: it needs mutual exclusion, but has no
cross-module Python session or fixture lifetime requirement. Only those groups
may span multiple **serial** guarded batches. Modules remain indivisible, the
original xdist marker stays unchanged, and combining an opted-in group with
any other xdist marker is rejected because xdist combines their exclusion keys.
Default groups never acquire this permission implicitly. The policy is saved
in the campaign receipt and bound by the existing frozen source manifest.
Invalid domains, modes, empty names, duplicate TOML keys, unreadable policy,
or declared names absent from that domain's complete raw inventory fail closed.

The Rust campaign serializes `rust-native-reference` calls within and across
guarded batches. The reference tools use independent test directories and
the campaign's verified toolchain. The
[Linux ordinary lane](https://github.com/allstoalls/pcc/actions/runs/50549810992/job/155976435631)
previously joined 4,035 cases under one guard. Module boundaries,
the separate `rust-owned-cargo-script` group and the Darwin platform
assignments remain intact.

In the C++ source campaign, `cpp-darwin-native` serializes reference
compiler calls that use separate test directories. The runner may place
different modules in successive guarded batches. The grouped Mach-O cases
share the `cpp-darwin-owned` group with the Apple arm64 alignment check
that requires the platform headers. They are resource-exclusion groups, so
the runner also places their modules in successive batches. Keep the
original xdist group for local runs. Assign each new Darwin-only node,
including parameter IDs, in `scripts/data/ci_validation_owners.json`. The floating-point exception
and TargetConditionals checks run in the macOS integration lane with the
audited `clang++`. The Linux integration lane retains the cases that use
the Linux runtime archive.
Linux x86_64 ordinary C++ targets 450 cases per batch to amortize worker
startup. The ten-module packing limit and per-process-tree guards are unchanged.
That job selects Clang 20 before capturing tool identities. The Linux
non-integration marker jobs use the same C++ reference for template tests.
Clang 18 accepts a missing template argument list after the `template`
disambiguator. [Clang 19 implements CWG 96](https://releases.llvm.org/19.1.0/tools/clang/docs/ReleaseNotes.html).
Clang 19 still accepts a template template argument whose non-type parameter
narrows the parameter's type, and a parameter pack before the last parameter.
Clang 20 rejects both.

`go-reference` opts in because its oracle calls use separate test-owned outputs
and an explicit shared on-disk `PCC_GO_REFERENCE_CACHE`, not cross-module session
fixtures. Every batch inherits the same cache and tool environment. The runner
waits for each process-tree guard, validates its terminal evidence and records
outcomes before admitting the next batch; an anomalous batch stops admission.
In particular, a guard receipt with nonempty `post_exit_cleanup_pids` stops
admission even when its status is `COMPLETE` and its root returned zero: sending
termination to observed descendants does not prove they have finished exiting.
The unchanged guard's normal receipt omits this field when no cleanup was needed;
an empty list is also accepted. This remains the existing observed-process-tree
boundary, not a claim to detect every possible escaped process.
This is a scheduling contract, not a relaxed time budget or a passing result.
New cross-module session dependencies require withdrawing the declaration.

Independent compiler resource pools in a source batch also share one
advisory admission slot. The runner binds it to that batch's exact
`PCC_WORKER_TREE_STATE_PATH`, not the repository or another measurement.
The state file itself is atomically replaced; the sibling lock file is
stable for the guard's lifetime. A pool waits only until the original
guard deadline, then uses a fresh synchronized sample and the unchanged
per-task admission, fixed RSS headroom, and watchdog. Its actual spawned
workers retain the guard state, budget and deadline but do not re-acquire
their admitting owner's lease; nested pools remain accounted in their
parent subtree. File close/process exit releases the lease. This serializes
independent resource-pool owners, not the six pytest workers, and can trade
memory pressure for waiting; complete body/guard receipts must still pass.
A standalone native compiler subtree that exceeds the full budget is not
made valid by this policy.
Worker inventories must match the frozen raw metadata for every file in their
body batch, including other lanes and unmet prerequisites, ignoring only xdist's
final node-ID decoration. Partition-dependent gate, group or identity drift is
an evidence error, never an automatic omission or a new qualification claim.

Every source-lane test-body process retains six workers, `loadgroup`, a
10-minute/1-GiB aggregate process-tree guard and 1-GiB free-disk floor, except
the modules declared in `[tool.pcc-ci.compile_worker_batches]` of `pyproject.toml`.
Their tests start compiler workers, which admit work against the whole guarded
tree; beside six pytest workers no compile worker fits (WorkerMemoryError). Their
module/group components are planned in batches of their own after the ordinary
batches and run with the declared smaller worker count (`-n`, at least one and
fewer than six) under the same guard, timeout and disk floor; nothing else is
raised. The runner passes that count to the inventory plugin as
`PCC_VALIDATION_WORKERS`; the plugin refuses any other controller schedule,
the batch summary requires exactly that many identical worker inventories, and
the receipt records the policy and each batch's `workers`. The coverage join
replays the same plan. A listed file that is renamed or removed fails the CI
contract test instead of silently returning to six workers. Collection
alone uses one process. A job has 45 minutes. A batch that reaches its limit
stops the job and leaves its later batches unrun, so the limit bounds a hanging
batch; it is no speed test. Resource,
source-identity or infrastructure anomalies stop that job. Source batches do not
inject fail-fast: ordinary assertion failures retain later nodes and independent
batches. Interrupted/internal-error sessions stop, but their valid reports are
saved first. Full setup/call/teardown PASS is distinct from call-only evidence;
unfinished and later unattempted nodes remain UNRUN. Durable raw inventory,
per-worker selection, node reports, commands,
stdout/stderr, RSS history and source hashes are uploaded even after failure.
Pytest's explicit subtest reports retain their parent-relative identity and
outcomes without adding selected nodes. A parent passes only with complete
phases and passing, non-xfailed subtests; ordinary duplicate phases remain invalid.
The source runner explicitly enables `--pcc-live-subtests`. Other live-report
consumers retain the original raw-report stream and their existing fail-closed
duplicate-phase checks; this does not silently widen legacy qualification.

Missing prerequisites remain `UNRUN_PREREQUISITE`; skipped/unfinished nodes
cannot make a source job green. Actual runner tool identities are recorded.
Rust/shared lanes install official rustc 1.91.1 through rustup with actual
Linux x86_64 and Darwin arm64 standard-library payloads. Installation failure
fails the job, never grants a substitute tool or target. Rust receipts pin the direct executable and actual target core/std files only;
`check_rust_source` still checks each original input, target and options before
minting a source token. A Linux receipt cannot authorize an absent Darwin sysroot.
No tool is silently substituted and no trust flag authorizes reference lowering.

The existing C++ platform corpus retains separate cross-object, actual owned
native execution and external C++17 reference observations on Ubuntu x86_64 and
macOS arm64, with real `uname` checks. These are host-PCC results, not native
pcc1 or user-device evidence. Known reference disagreements remain failures.

Original legacy jobs retain their own time/RSS budgets, Stage1 artifact leases,
platform-local later-stage owners, five-GC checks, prerequisites and publication
boundaries. A source-only lane neither replaces nor claims those guarantees.

The bounded source checkout excludes only `projects/nginx-1.28.3/`, preventing
an unrelated root-conftest configuration warmup. All other original projects and
frontend fixtures remain present. Sparse omissions are named in the source
manifest, not mistaken for deleted source. Original legacy checkouts are intact.

## Exact source-platform coverage

`scripts/data/ci_validation_owners.json` assigns exact canonical source nodes to
host platforms independently of the reference classification. Linux x86_64 is
the default. Explicit platform lists require every listed owner, never an
alternative fallback. The first override assigns the unchanged Darwin errno SDK
reference node to macOS arm64 (`macos-15`). Its real PATH `clang` invocation and
bytes are attested alongside the existing C++ `g++` oracle. This is external
reference evidence, not owned native execution or evidence from a user's Mac.
Unknown prerequisite skips do not create owners or waive tests.
The Java tenth-float Darwin ABI integration node also belongs to macOS arm64.
It uses host-PCC object emission plus real clang caller/control execution, not
a Stage1 compiler. Its explicit clang override is bound to the audited tool
before collection; ordinary cross-object tests and all Linux lanes remain.

The planner adds only the required nondefault platform campaigns to the planned
lanes and keeps the native Stage1 producer. A C++ change
therefore includes its complete three Linux lanes plus the exact macOS reference
obligation; a Go-only change does not invent a macOS campaign. Both the plan and
receipts bind the tracked ownership-manifest digest and exact repository, source
SHA, workflow run and attempt. Source producers attest their actual host and
preserve the existing frozen source/tool checks, six workers, guarded batches,
10-minute/1-GiB limits and 45-minute jobs. The macOS SDK reference needs
no native wheel or runtime build. Its inventory retains complete original module
metadata before selecting only the explicitly owned nodes.

Nonlocal obligations remain `TRANSFER_PENDING`. A locally complete campaign
with such transfers is `PLATFORM_COVERAGE_PENDING`, not aggregate PASS. The
required `source-platform-coverage` job runs after all planned source producers,
including when planning or producers fail, skip or cancel. It downloads the exact plan and
unmerged compact `coverage-*` producer artifacts, reconstructs complete phase/subtest outcomes and
joins every required node/platform obligation. Missing downloads still reach the
reconciler and produce failing aggregate evidence. Only download steps may
continue after errors; reconciliation itself may not. Absent, stale, duplicate,
wrong-host, skipped or failed evidence remains incomplete or failing. A passing
wheel/bootstrap cannot satisfy missing source execution. The aggregate receipt
is retained on failure as well as success. These are CI execution contracts;
source review alone does not establish that the campaigns passed.

Full `source-*` artifacts retain original logs and raw diagnostics. The compact
coverage artifacts contain only campaign JSON, collection and batch selection,
process-tree result JSON, live node reports, outcomes and worker inventories.
They omit test binaries and reference caches, so the final join does not need to
download those potentially large outputs. Compact files retain their original
relative paths; evidence is not rewritten to manufacture aggregate success.
Required tool version streams also retain their original bytes in base64 inside
the tool receipt; reconciliation verifies the raw hashes and displayed text.
Node completeness is attested by successful complete-module collection and six
matching execution inventories, not inferred independently from Python syntax.
Native input admission remains the source producer's before/after validation of
the actual Stage1 bundle, runtime provenance and same-run lease. The aggregate
checks those frozen admission receipts without reopening another runner's files.
