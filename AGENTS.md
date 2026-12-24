# PCC project instructions

## Project intent

PCC exists to give Python a native, auditable execution path that can reproduce its own compiler.
The self backend must run real programs and packages without libpython or hidden fallbacks. Preserve ordinary
Python semantics and object identity. Opt-in value layouts and performance improvements must preserve those
guarantees. If a benchmark, test or bootstrap would pass only by weakening one, stop and raise the tradeoff.

[Project Intent](docs/project-intent.md) is the full design contract. Later maintainer decisions take precedence.
Python comes first. The other source languages are a [closed list](docs/project-intent.md#the-source-languages-are-a-closed-list).
In particular, the 2026-11-24 decision selects one collector for production. The [work order](docs/status.md#work-order)
sets current priorities, including the source frontends.

## Start with current code

- For cross-project requests, read the coordinating workspace's `AGENTS.md` when available,
  including when starting in a linked worktree.
- Check `git status --short`. Trace the selected entrypoint, effective configuration, implementation and
  tests. To certify a change, execute the changed case and read its output. Check the revision, flags and
  artifacts before reusing an earlier result.
- Follow the user's active task. A named single action defines its scope. Resume parent work after a subtask
  unless the user stops or replaces it. Attribute decisions in the user's own words and label recommendations
  separately.
- Track the fix, acceptance test and blocker in the owning GitHub issue. Update
  [current status](docs/status.md) when priority, acceptance or a shared blocker changes. Keep one link to the
  failing job or test. Leave logs and checksums with their producer.

## Architecture evolution — “推进架构演进”

“推进架构演进” selects one implementation round on the shared IR architecture.
Use the [architecture guide](docs/design/pcc-ir-optimization.md) and the
[executable cases](tests/ir_evolution.py) in the current checkout. Start at
the repository root with Git and uv. The baseline uses the checked-in Python
version and lockfile and needs no previous conversation, saved build or local
package site. Report in Chinese and write repository changes in English.

```sh
git status --short --branch
BASE=$(git rev-parse HEAD)
echo "$BASE"
uv run --frozen python -c "import sys, pcc; print(sys.executable, pcc.__file__)"
uv run --frozen python -m tests.ir_evolution --next
```

1. Verify the import path. Keep the starting SHA. Take the single `NEXT`
   case or the first `REPAIR`. For example, `NEXT python-input` means
   `CASE=python-input`. Check issue ownership separately. If the next case
   is claimed, record the conflict and take the first free `READY` alternative.
   For `BLOCKED` or `COMPLETE` inspect `--list` and report.
2. Run the named case before editing. Implement one missing capability at
   its owner or reproduce and repair a broken architecture contract. Keep
   pass tuning and default changes separate. Bind real behavior in `CASES`,
   keep the rejection tests and exercise the [actual consumer](docs/design/pcc-ir-optimization.md#validation).
3. Stage new implementation files. Run the following from the same checkout.
   A successful round requires `READY -> PASS` or a reproduced `FAIL -> PASS`
   and the focused tests. Unchanged checks, placeholders and speedups alone
   cannot complete it. Follow the ownership, approval and blocker rules below.

```sh
uv run --frozen python -m tests.ir_evolution "$CASE"
uv run --frozen python -m tests.ir_evolution --check-round "$BASE" "$CASE"
uv run --frozen python -m tests.ir_evolution --next
```

Report the starting and final revisions, selected case, transition, tested
consumer, unverified boundaries and next action. Distinguish opt-in IR,
production use, Stage2 timings, device execution and [package compatibility](docs/design/pcc-ir-optimization.md#package-acceptance).

## Continuing on "推进"

A bare "推进", "continue" or "proceed" authorizes one round from the
[work order](docs/status.md#work-order), including issue assignment and
publication of the result to `origin/main` (allstoalls/pcc) under the collaboration rules
below. A named item, issue or project selects that target. If the target has
no executable unit, report its blocker and stop. Parallel agents use separate
worktrees and choose issues with disjoint files. Heavy jobs share the existing
performance lock.

Choose one issue with an observable acceptance outcome. Use its GitHub
assignee to claim it. Check ownership before work and publication, and release
your assignment when the fix lands or the blocker is recorded. Claim, renewal
and release require zero Git commits. For sessions sharing a GitHub login,
the launcher gives each session a distinct issue before it starts.

A round delivers a code change toward that outcome with the applicable
validation, or records one concrete blocker, what would unblock it, and the
next executable step on the issue. Diagnosis or evidence collection belongs
to the fix it enables. Reuse the existing job or test link. A receipt audit,
priority shuffle, renewed claim or handoff alone does not count as a round.
An explicit maintainer request for documentation or diagnosis keeps its
requested scope.

Report and stop after one round. A continuous agent may take its next issue
after release. After two rounds blocked on the same cause, leave that issue
for the needed decision or changed prerequisite. After three consecutive
blocked rounds, stop. The checkpoint dispatch in the work order retains its
existing approval. Full-suite and bootstrap runs, deletions and changes to
these rules still require explicit maintainer direction.

This mechanism is provisional. It was set up while pcc changes every round.
Once the self-host fixed point meets its completion bar (Stage2 and Stage3
pass and Stage2 wall time does not exceed Stage1; see the work order), pcc has
a stable kernel and the maintainer reviews this section and the work order
again. The trigger is that bar alone, not the rest of the last work-order
item. From then on "推进" does not start new work: report that the review is
due and wait for the maintainer.

## Project contracts

- Host pcc uses only CPython and its stdlib. Native pcc1 owns the toolchain from preprocessing through
  installation, including runtime construction, linking, archiving, signing and cache checks. Its default is
  the self backend. C is first-class. No external LLVM, C toolchain, host Python or third-party fallback,
  including via subprocesses or bundled tools. [Compiler contract](docs/compiler-contract.md)
- `pcc`, `python -m pcc` and `pcc1` share public command semantics. Script and `-m` execution compile and run
  native code. Public `import pcc` APIs must execute their capabilities. Preserve Python/C semantics,
  including arbitrary-precision Python integers, identity, exceptions, finalizers, weakrefs and resurrection.
  Make machine widths and value layouts explicit.
- PCC has one reference-counting collector with generational cycle collection. Keep one
  allocator/header/type-descriptor design for managed Go and Java objects, reuse existing scheduling owners
  and the shared unwinding design. The runtime uses pcc-Python, owned intrinsics and the platform ABI. Do not
  reintroduce a collector selector or read `PCC_GC_BACKEND`.
- Qualify self-hosting through host pcc0 → pcc1 → pcc2 → pcc3. Record host/native, self-backed/LLVM-backed,
  no-libpython/libpython and pcc-native/cpython-compat separately. Classify drift as semantic, IR-text,
  class-layout, object-model, backend nondeterminism, link metadata, perf-only or diagnostic. Label external
  LLVM/cc oracles as references. Device execution, interop and distributed execution each need a real
  boundary check.
- Take priorities from the [work order](docs/status.md#work-order). Drive C++, Rust, Java and Go source
  frontend work from unchanged upstream projects in `projects/` and their own tests. Fix the first observed
  blocker using owned parsing, semantic analysis and PCC IR. Java class-file/JAR work is frozen. The owned
  NumPy extension chain is second priority, Linux first, subject to the work order. Python interop proceeds
  from same-executable `pcc.extern` scalar calls to buffers, GC handles and extensions.
  [Implementation status](docs/multilanguage-status.md) · [Acceptance roadmap](docs/multilanguage-roadmap.md)

## Shared work and changes

- Commit and push only with current-session authorization. Stage only the task's files, use `[skip ci]`, pull
  `origin/main` with rebase, integrate both sides of conflicts and push normally. Repeat if the remote
  advances. Trust peers' conflict-free validation and verify actual resolutions. Preserve local changes and
  published history. No force-push, destructive restore/reset/revert/stash/clean or branch switch that
  discards work.
- Author and committer are `jiamo` with the email of the existing commits on `main`, on every machine. Before
  each push read `git log --format='%h %an <%ae> | %cn <%ce>' origin/main..HEAD` and stop if a line differs.
- Default to one commit per independently verifiable outcome. Group related small fixes, regression
  tests and documentation for the same goal, including fixes found in one CI run. Split changes
  when they need independent review or rollback. Keep unrelated work separate.
- One designated publisher integrates batches with exact file contents and modes. The current CI-only
  instruction supersedes local pre-push testing. Save authorized source-reviewed batches promptly, run
  affected-language checks in CI and label unrun gates. Keep ordinary, integration and reference results
  separate. Leave CI/workflows and legacy cleanup outside frontend work.
- Limit searches to the workspace and session scratch directory. Report missing artifacts or build them when
  authorized. Avoid browsing other user folders or attributing work to other sessions from timestamps or
  processes. Cloud agents must not access the user's Mac. After a shared runtime/backend batch they wait for
  the user's relayed Mac QPS assessment. Label local Mac measurements and user-reported results separately.
- Re-read files before editing. Fix repeated shapes at their common owner and check enclosing counts. Keep
  multiline imports readable and name scratch-frame layouts and slots. Check each semantic change with
  `git diff --check` and its focused validation.
- Preserve unrelated tests, projects, evidence and release metadata. Deleting documents, plans, tests or
  project directories requires the user to name them. For authorized build cleanup, list with
  `scripts/clean_build_artifacts.py` before `--apply`. Remove only owned finished runs by literal path. Keep
  active and status-cited outputs. Put new one-off outputs outside the repository.
- Read back cited artifacts, identify skipped gates and open fallbacks, and report concrete progress or
  blockers within 60 seconds during ongoing work.

## Compiler performance: prove the selected pipeline first

- Trace entry, effective passes and skips, cache, emitter and linked runtime. Check changes to hot IR
  (promotion, loads/stores, PHIs). Verify ownership, transport and pass coverage separately. Match pre-pass IR
  and emitter across optimizers, post-pass IR and options across backends. Hash inputs, toolchains and
  outputs.
- Profile the slow binary and an existing good binary by caller. Verify the mechanism in source and IR, then
  inspect its history with `git log -S`. Do not bisect. For a gap of at least 1.5×, reassess the owner after
  three candidates each showing less than 5% gain or less than 10% Amdahl ceiling.
- Fix known correctness failures before tuning. Use generic call, allocation and ownership improvements. Guard
  hot queries against new common-path calls and heap-proportional work. Measure at n, 4n and 16n. Commit the
  change with its tests and execute emitted programs. Before publishing a performance change, complete the
  same-input A/B protocol below.

## Runtime performance: measure with `scripts/pcc_perf.py`, and keep it current

- Use sealed arms under `PCC_PERF_HOME`. Require CPython parity for every primitive. Start with `prim` to
  localize time, allocations and scalability. For commands and output interpretation see
  [pcc_perf.py](scripts/pcc_perf.py).
- Estimate the gain on the target workload (owner share × removable fraction) before implementing. Skip
  candidates below host noise (typically 3%), combine related changes or stop when the profile is flat.
  Microbenchmark uncertain mechanisms first.
- Compare sealed same-input arms with at least five alternating pairs and an unchanged control
  (`--control-arm`, a second base build). Report medians, pair wins and control noise. Claim a gain or loss
  only outside the noise floor. A difference within a floor of 5% or more is inconclusive. Revert a merged
  candidate with no gain unless it independently improves correctness or simplicity. Use `table` to compare
  matching one- and four-worker asyncio baselines. Four workers slower than one is a defect.
  [Collector stopping rules](docs/status.md#collector-measurement-rules)
- Extend the existing tools for new findings. Add hot primitives with their CPython sum to
  `tests/python/test_pcc_perf.py`, shared words to `scripts/pcc_hot_layout.py`, and new measurement commands
  with tests. Fix slow measurement steps in the tool.

## Validation

- For authorized local execution, use `uv run`, the checked-in `.python-version` and timeouts. Keep `LC_ALL`
  unless diagnosing a locale problem. Full suites and bootstrap require explicit approval. Heavy jobs share
  [one lock in the main checkout](docs/validation-workflow.md#heavy-builds-timing-and-bootstrap).
  Use frozen inputs, isolated outputs, a process-tree RSS cap and a watchdog.
  Preserve the measured input closure and terminate only your own children.
- Host vnode exhaustion is a hard stop. On macOS the binding limit is `kern.maxvnodes`, not `kern.maxfiles`
  or `ulimit -n`. `ENFILE` ("Too many open files in system") and the kernel log line `vnode: table is full`
  both mean no vnode is free. Before a heavy job, linked worktree, archive build or compiling pytest run,
  read `sysctl kern.num_vnodes kern.free_vnodes kern.maxvnodes` and start only when vnodes in use
  (`num_vnodes - free_vnodes`) stay below three quarters of `maxvnodes`. When either symptom appears, stop
  every heavy job you own and report to the maintainer with the largest holder (for example a container
  VM). Never retry, create a worktree or checkout, rebuild an archive or scan the host (`find /`, `lsof`
  without `-p`) to work around it. A full table stops launchd from paging in mapped files and panics the
  host. Resume only after the maintainer confirms recovery.
- Run pytest with `-x`. Only complete bounded whole-language enumeration may use `-x --maxfail=0`. Keep the
  default six workers and 90-second/1-GiB language-gate guards. For long runs log each completed node with
  `-v`, retain failures and compare node IDs without xdist's `@group`. Compile each edited runtime module
  with `pcc --python-library --emit-llvm` before archive-dependent suites. For a HEAD snapshot use
  `UV_NO_SYNC=1 PYTHONPATH=<snapshot>`.
- Start with the smallest regression, then the original integration scenario and sensitive subsystem checks.
  A feature needs specification-linked unit tests, an executed program, a reference comparison and a ledger
  update. Use `supported`, `explicitly_unimplemented` or `missing`, and map each unimplemented diagnostic to a
  feature. Record missing tools and unrun cases.
- **Fix every failure you meet.** A failing test, crash or wrong output found during a round is part of that
  round, even when it also fails on HEAD or predates your change. "Pre-existing" describes a failure; it is
  never a reason to leave it. Diagnose it, fix it at its owner with a regression test, and rerun the check
  that found it. Do not deselect, skip, weaken or relabel it. Rework a test of a removed subsystem onto the
  current code, or delete it when nothing it checks remains. Stop only when the fix needs a maintainer
  decision or another project's owner; then record that blocker on the owning issue and in the report.
- Run whole affected-language validation before publication, subject to the CI-only rule. For pcc1, compile
  the changed case with a function and `-o`, then execute it. Critical compiler/runtime changes require their
  native/bootstrap gates for qualification. Run dependent stages in order and stop at the first failure. Check
  bootstrap/fallback receipts for release qualification. An ordinary requested commit may precede
  qualification. When a full GC gate is authorized, select its integration marker explicitly.

  ```bash
  gtimeout 1800s uv run pytest -x -vv -m integration tests/python/gc/test_pcc_bootstrap_full_gc0.py
  ```

  [Validation workflow](docs/validation-workflow.md)

## Source and documentation routing

- The [repository map](docs/repository-map.md) names every tracked area and what reads it. Upstream sources
  live unchanged in `projects/` (NumPy, OpenJDK, PostgreSQL, SQLite, nginx and others); frontend, integration
  and package tests compile them there. Before calling a source or artifact missing, list its directory and
  check that the search command itself ran.
- For CLI behaviour, start at `pcc/__main__.py` and `pcc/driver/`. For language changes, follow the relevant
  `pcc/frontends/` path through `pcc/ir/`, `pcc/backend/` and `pcc/runtime/` to the executing test.
- Search by symbol or symptom in the [investigation index](docs/investigations/INDEX.md) or
  [knowledge base](docs/knowledge/README.md). Check the [tool index](docs/development-tools.md) before
  writing another probe. Use the [debugging playbook](docs/debugging-playbook.md) and [glossary](CONTEXT.md)
  as needed.
- Record experiment commands, identities, observations and corrections with the investigation. Regenerate its
  index and distillation after editing. [Investigation workflow](docs/investigation-workflow.md)

Keep standing rules here, implementation details in code and tests, and run histories with their experiments.
