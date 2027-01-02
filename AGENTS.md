# PCC project instructions

## Project intent

PCC aims to replace CPython for running Python programs and packages, including its own compiler.
The self backend must run real programs and packages without libpython or hidden fallbacks. Preserve ordinary
Python semantics and object identity. Opt-in value layouts and performance improvements must preserve those
guarantees. If a benchmark, test or bootstrap would pass only by weakening one, stop and raise the tradeoff.

[Project Intent](docs/project-intent.md) is the full design contract. Later maintainer decisions take precedence.
Python comes first. The other source languages are a [closed list](docs/project-intent.md#the-source-languages-are-a-closed-list).
In particular, the 2026-11-24 decision selects one collector for production. The [work order](docs/status.md#work-order)
sets current priorities, including the source frontends.

## Standing decisions

These maintainer decisions settle questions that older wording left open. They win over other text here.

- **Push.** Once a finished change is merged into `main`, push it to `origin/main` in the same step, then fix
  what still fails and push each fix. Fetch and integrate what arrived first. An unrun check belongs in the
  report and is no reason to hold the push. Other repositories and release uploads need their own authorization.
- **Speed.** Most of a round goes into writing code. Do not add a build, test run, benchmark or repeated check
  that cannot change the next step. Before one that takes minutes, say what it decides, and go on with other
  work while it runs.
- **Tests.** Choose the test files by the functions that changed, about ten to twenty, run them once on the
  final code and say what was not run. No name patterns over a whole area. Run wider checks in CI or in
  the session responsible for the change. Full suites and bootstrap need explicit approval.
- **Builds.** Each session runs its own authorized archive builds, native test batches and benchmarks
  under the [shared performance lock](#validation). If the lock is busy, wait for it in the same
  session. No handoff to a coordinator is required. Use `scripts/build_runtime_archive.py --out DIR`
  for archives. It takes the lock itself and reuses a matching archive.
- **No build from nothing without approval.** `pcc/runtime/build_owned` keeps a record of every module, and the
  next build compiles only what changed. Keep that folder until the worktree itself goes, also when you clean
  up a round. Analyse with an existing archive first. Collect the edits and build once at the end. Ask before
  a build that compiles every module: without the folder, or after a change of the compiler that reaches them.
- **Stopped stays stopped.** When the maintainer stops a build, test or session, do not start it again, also
  not when a notice about its end arrives. Go on with what does not need it.
- **Keep going.** Work an agreed plan through to its end. Choose the sensible option and say which. Do not ask
  whether to continue. Stop where the maintainer said to stop, or for a decision reserved to the maintainer,
  and carry on with the other items meanwhile. A named single action ends when it is done.
- **No attribution.** Commits, pull requests and releases carry no `Co-Authored-By` or generated-by line.
- **No published work branches.** Finished work lands on `main`. Never push `claude/*`, `codex/*` or another
  work branch to a public remote.
- **`projects/` stays untouched.** It holds unchanged upstream sources. Security alerts and "fix everything" are
  no exception. Only `projects/python-proxy` is the maintainer's own and may be edited.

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

## Continuing on "推进"

A bare "推进", "continue" or "proceed" starts at the [work order](docs/status.md#work-order) and includes issue
assignment and publication to `origin/main`. A named item, issue or project selects that target instead. If the
target has no executable unit, report its blocker. “推进架构演进” follows the
[architecture guide](docs/design/pcc-ir-optimization.md#start-here-for-推进架构演进).
Run `uv run --frozen python -m tests.ir_evolution --next` at the starting commit. Repair a broken
contract first. Select the first unclaimed gap in the [outcome order](docs/design/pcc-ir-optimization.md#independent-work-and-integration-order).
The runner orders host IR checks only. For those require the original witness, a rejection control,
the real consumer and `--check-round BASE CASE`. Exercise the ordinary path without a new switch
and verify the affected workload. Report host, native, bootstrap and device results separately.
An explicit adapter can pass its contract while ordinary use and performance remain unverified.

- Choose one issue with an observable acceptance outcome and claim it through its GitHub assignee. Check
  ownership before work and publication. Release it when the fix lands or the blocker is recorded. Claims need
  no commits. Parallel agents use separate worktrees and issues with disjoint files. Sessions sharing a GitHub
  login take distinct issues.
- Without an agreed plan, the item you took is the plan: carry it to its acceptance outcome or to a blocker. It
  ends with a code change and its validation, or with one concrete blocker, what would unblock it and the next
  executable step on the issue. Diagnosis belongs to the fix it enables. A receipt audit, priority shuffle,
  renewed claim or handoff alone does not count. A request for documentation or diagnosis keeps its requested scope.
- After two attempts blocked on the same cause, leave that issue for the needed decision and take the next one.
  After three consecutive blocked items, stop and report.
- The checkpoint dispatch in the work order retains its existing approval. Full-suite and bootstrap runs,
  deletions and changes to these rules still require explicit maintainer direction.
- Once Stage2 and Stage3 pass and Stage2 wall time does not exceed Stage1, "推进" starts no new work. Report
  that the maintainer's review of this section and the work order is due, and wait.

## Project contracts

- Host pcc uses only CPython and its stdlib. Native pcc1 owns the toolchain from preprocessing through
  installation, including runtime construction, linking, archiving, signing and cache checks. Its default is
  the self backend. C is first-class. No external LLVM, C toolchain, host Python or third-party fallback,
  including via subprocesses or bundled tools. [Compiler contract](docs/compiler-contract.md)
- Standard library resolution is identical in pcc0 and pcc1. Resolve application and explicitly
  installed packages on their own paths. Never borrow CPython sources or ask another interpreter to
  find providers. A missing module must raise the Python exception at the import site. Fix the
  missing capability in PCC. Do not add options to relax correctness or enable required behavior.
  Remove obsolete switches and their propagation from builds, tests and caches.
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
  NumPy chain is P0 for replacing CPython, Linux first. Both pcc0 and pcc1 must independently build
  unchanged NumPy from source, link, import and pass its tests. No Clang, prebuilt extension or libpython may
  supply a missing step. Only the pcc0 host and separate oracle may use CPython. Python interop
  proceeds from same-executable `pcc.extern` scalar calls to buffers, GC handles and extensions.
  [Implementation status](docs/multilanguage-status.md) · [Acceptance roadmap](docs/multilanguage-roadmap.md)

## Shared work and changes

- An implementation request includes local commits. Commit each outcome as soon as it stands. Stage only the
  task's files, use `[skip ci]`, pull `origin/main` with rebase, integrate both sides of conflicts and push
  normally. If the remote advances, read each incoming diff and its tests. Check the actual callers and
  independently exercise affected contracts even when Git reports no conflict. Preserve local changes
  and published history. No force-push, destructive restore/reset/revert/stash/clean or
  branch switch that discards work.
- Author and committer are `jiamo` with the email of the existing commits on `main`, on every machine. Before
  each push read `git log --format='%h %an <%ae> | %cn <%ce>' origin/main..HEAD` and stop if a line differs.
- Every clone compares the proofs with their sources before it pushes. Run
  `uv run python scripts/check_proof_sources.py --install` once per clone, before the first push. When the hook
  stops a push, read what changed in the source and whether the theorem still holds. Correct the source or renew
  the translation and check its proof. Do not renew it unread or push with `--no-verify`.
- Default to one commit per independently verifiable outcome. Group related small fixes, regression
  tests and documentation for the same goal, including fixes found in one CI run. Split changes
  when they need independent review or rollback. Keep unrelated work separate.
- When integrating another session's branch, preserve exact file contents and modes. Run
  affected-language checks in CI and label unrun gates. Keep ordinary, integration and reference results
  separate. Leave CI/workflows and legacy cleanup outside frontend work.
- Limit searches to the workspace and session scratch directory. Report missing artifacts or build them when
  authorized. Avoid browsing other user folders or attributing work to other sessions from timestamps or
  processes. Cloud agents must not access the user's Mac.
  Label local Mac measurements and user-reported results separately.
- Re-read files before editing. Fix repeated shapes at their common owner and check enclosing counts. Keep
  multiline imports readable and name scratch-frame layouts and slots. Check each semantic change with
  `git diff --check` and its focused validation.
- Preserve unrelated tests, projects, evidence and release metadata. Deleting documents, plans, tests or
  project directories requires the user to name them. For authorized build cleanup, list with
  `scripts/clean_build_artifacts.py` before `--apply`. Remove only owned finished runs by literal path. Keep
  active and status-cited outputs. Put new one-off outputs outside the repository.
- Read back cited artifacts, identify skipped gates and open fallbacks, and report concrete progress or
  blockers within 60 seconds during ongoing work.

## Performance changes

[PCC Tune](docs/design/pcc-self-optimization.md), or **Tune**, is the optimization framework.
Use the named target. If none is given, continue the agreed task and queue. If neither exists,
choose a representative workload from the [work order](docs/status.md#work-order).
Run it, verify its answer and profile it to find expensive paths, including ones missing from the
candidate records. State the target, metric and evidence. Proceed within existing approvals.

Read the [performance workflow](docs/performance-workflow.md) before investigating, implementing or publishing a
performance change. Fix known correctness failures first. Claim a gain or loss only from sealed same-input arms
outside the noise floor. Run measurements in your own session. Leave the lock free while Tune waits
for a quiet host.

## Validation

- For authorized local execution, use `uv run`, the checked-in `.python-version` and timeouts. Keep `LC_ALL`
  unless diagnosing a locale problem. Full suites and bootstrap require explicit approval. Heavy jobs share
  [one lock in the main checkout](docs/validation-workflow.md#heavy-builds-timing-and-bootstrap).
  Acquire it once through the driver or the process-tree guard. If the driver takes the lock,
  use `--no-performance-lock` on any outer `scripts/run_process_tree_sample.py` guard. Otherwise
  use `--performance-lock` on the guard. Run the guard from the checkout when testing a snapshot.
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
- Run local pytest with `PCC_NO_AUTO_PCC1=1 PCC_TEST_NO_NATIVE_PROVISIONING=1`. Without them a test session can
  start a Stage1 or archive build by itself. Native tests take their archive from `PCC_RUNTIME_ARCHIVE`.
- Run pytest with `-x`. Only complete bounded whole-language enumeration may use `-x --maxfail=0`. Keep the
  default six workers and 90-second/1-GiB language-gate guards. For long runs log each completed node with
  `-v`, retain failures and compare node IDs without xdist's `@group`. Compile each edited runtime module
  with `pcc --python-library --emit-llvm` before archive-dependent suites. For a HEAD snapshot use
  `UV_NO_SYNC=1 PYTHONPATH=<snapshot>`.
- Start with the smallest regression, then the original scenario. Run sensitive subsystem checks in CI
  or in the session responsible for the change.
  A feature needs specification-linked unit tests, an executed program, a reference comparison and a ledger
  update. Use `supported`, `explicitly_unimplemented` or `missing`, and map each unimplemented diagnostic to a
  feature. Record missing tools and unrun cases.
- **Fix every failure you meet.** A failing test, crash or wrong output found during a round is part of that
  round, even when it also fails on HEAD or predates your change. "Pre-existing" describes a failure; it is
  never a reason to leave it. Diagnose it, fix it at its owner with a regression test, and rerun the check
  that found it. Do not deselect, skip, weaken or relabel it. Rework a test of a removed subsystem onto the
  current code, or delete it when nothing it checks remains. Stop only when the fix needs a maintainer
  decision or another project's owner; then record that blocker on the owning issue and in the report.
- Whole affected-language validation runs in CI and does not hold a push to `main`. For pcc1, compile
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
  writing another probe. `scripts/compare_with_cpython.py` compiles small programs and compares them with
  CPython. A helper needed a second time moves into `scripts/` with a test. Use the
  [debugging playbook](docs/debugging-playbook.md) as needed.
- Send independent lookups together, read a file range once, and cut output that may exceed about 150 lines at its
  source. Wait for the notification of a background command. Never poll it or sleep in the foreground.
- Record experiment commands, identities, observations and corrections with the investigation. Regenerate its
  index and distillation after editing. [Investigation workflow](docs/investigation-workflow.md)

Keep standing rules here, implementation details in code and tests, and run histories with their experiments.
