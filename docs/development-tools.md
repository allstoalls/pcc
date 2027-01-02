# Development tools

Search this index and `scripts/` for the operation you need; inspect the
script's current argument parser before running it. This is an on-demand
locator, not a startup reading list or proof that a tool's claim is qualified.
Do not assume every script supports `--help`.

Prefer an existing tool. Extend it with a regression when it cannot observe
the needed boundary. Reusable probes belong in `scripts/` with focused tests;
keep one-run scratch out of the repository root and source collection paths.
Performance/build runs follow [validation-workflow.md](validation-workflow.md).
The [PCC Tune guide (M1–M7)](design/pcc-self-optimization.md) connects
observed decisions, cost estimates, candidate search, replay and selection.

## Cross-platform runtime optimization parity

Run `python scripts/pcc_runtime_report.py --format json` (or `--format text`)
to inspect the current source-policy matrix for Linux x64, Linux ARM64,
macOS ARM64 and Windows x64. The source report intentionally records artifact
emission as unknown, native correctness and benchmarks as not run. It reports
one current collector; retired labels are not selectors.

For an existing pinned ordinary atomic threaded archive, opt in with
`python scripts/pcc_runtime_report.py --format json --archive-evidence PATH`.
PATH is a JSON object with schema `pcc.diagnostics.runtime_archive_evidence.v1`,
`target`, `archive`, `source_root`, `source_codegen_identity`,
`archive_sha256`, `manifest_sha256`, and `capi_sha256`. File paths may
be absolute or relative to PATH's parent. Use independently obtained pins
from the artifact's official receipt, not a manually asserted success.
The existing verifier streams the exact archive bytes and checks its adjacent
provenance/C-API inventory, per-member source, codegen, configuration and
ordered module inventory. Historical source is never current emission.
Even verified current archive presence leaves all per-optimization emission,
native correctness and benchmark statuses unknown/not-run. The report never
builds, executes, or qualifies binaries.

For every optimization, maintain an evidence chain before calling a target
qualified:

1. Identify the actual target selector, default and source owner (including
   `pcc/frontends/python/owned_runtime_build.py` and the relevant backend or
   runtime implementation). Record target and source codegen checksum; a
   common source owner is not proof of identical machine code.
2. Build with the normal owned target path and record compiler identity,
   archive provenance, exact candidate/baseline inputs, artifact hash and
   emitted instruction/ABI proof. Refusal or missing receipt remains unknown,
   not a successful emission. Never substitute a foreign-host execution.
3. Run native semantics and negative controls on that target using the admitted
   artifacts and no-libpython/ownership gates. Preserve failures and unrun
   coverage; cross-target object emission is not native execution.
4. Measure same-input, same-target, same-machine alternating baseline/candidate
   pairs (at least five, with duplicate-baseline controls). Record CPU, wall,
   RSS, and workload-specific throughput/tail latency; compare only matched
   configurations. A diagnostic sampler or foreign compiler is separate from
   production benchmark evidence. Follow [validation-workflow.md](validation-workflow.md).
5. Record missed/disabled reason explicitly. A platform ABI difference
   (register names, kernel event layout, clock API) need not be eliminated;
   an unsupported optimization or missing evidence is a separate parity gap.
   Update the existing report's source selectors when they change, and retain
   actual receipts separately. Do not infer a speedup from source presence.

| Tool | Use it for |
|---|---|
| `scripts/bootstrap.py` | The three-stage self-host build (`pcc0 -> pcc1 -> pcc2 -> pcc3`): pure Python, no shell. Owned `self` backend only: the LLVM oracle route was removed with the llvmlite dependency, so `--backend llvm` fails closed. Runs each stage under the process-tree guard (Job-object supervisor on Windows), executes the freshly built compiler natively (gate + refcount-provenance smoke), and requires byte identity on every format -- there is no metadata-normalized acceptance path. The chain ends after Stage2 when `pcc2` equals `pcc1`, the compiler that built it; otherwise Stage3 must give `pcc3` equal to `pcc2`. `--require-stage3` runs Stage3 anyway. Any drift is reported with its first differing offset and differing page count. |
| `scripts/run_test_gates.py --gate NAME` | Closure/gate runners that used to be one shell script each: `b1-b6`, `d2-d6`, `final-language`, `coroutine-scheduler-roots`, `goal-closure-bundle`, `gc-production-contract`, `gc-longrun`. `--list` prints the names. |
| `scripts/research/measure_bootstrap_pair.py` | [Measure the ordinary self build](#measure-the-ordinary-self-build) from one frozen source with six workers per stage. |
| `scripts/research/compare_scan_self_builds.py` | [Compare two self builds](design/pcc-tune-linear-scan.md#whole-stage-observations) against the frozen first and tenth allocator bodies. |
| `scripts/verify_nolibpython.py` | No-libpython ratchet: rebuild the runtime archive, link a C smoke, then inspect the artifact's own load commands/imports (ELF dynamic section, Mach-O dylibs, PE import table) for libpython — no `ldd`/`readelf`/`nm`. |
| `python -m scripts.numpy_census_parity BUILD RUNTIME CYTHON_REFERENCE HOST NATIVE` | Check both complete [NumPy scalar builds](developer-reference.md#source-compilation-and-linking) on macOS arm64. Supply the configured Meson directory, common runtime archive, independent Cython reference directory and the two census directories in pcc0, pcc1 order. Recheck header generation, Cython jobs, compile commands, object and extension bytes against local files. Run import and behavior tests separately. |
| `python -m scripts.numpy_install_site OUT` | Install a [fresh NumPy source build](developer-reference.md#source-compilation-and-linking) through the building compiler's offline pip command. Set `PCC_RUNTIME_ARCHIVE` and, for native installation, `PCC1_BINARY`. Use `OUT/installed` as the only package site. |
| `scripts/file_lock.py` | Advisory lock that works on POSIX and Windows (the bootstrap, pytest provisioning and qualification drivers share it). |
| `scripts/build_runtime_archive.py --out DIR [--target TRIPLE]` | Build this checkout's runtime archive for the host or another target when it is not current: checks the host's vnodes, waits for the shared performance lock and runs the owned build under the process-tree watchdog, with logs and samples in `DIR` outside the repository. The last line is the path for `PCC_RUNTIME_ARCHIVE`. Use it instead of writing another lock wrapper. |
| `scripts/compare_with_cpython.py FILE [N ...]` | Compile small programs with this checkout's host compiler and the owned backend and compare output and exit status with CPython. Lines starting with `#---` split `FILE` into separate programs, so one failure hides no other. Needs a current archive or `--archive`; never builds one. `--work-dir DIR` reuses compiled objects between runs. |
| `scripts/try_runtime_modules.py DIR [-- COMMAND ...]` | Try edited runtime modules without building a runtime archive. Copies the checkout's last archive to `DIR`, compiles only the modules whose source changed and runs `COMMAND` with the result, for example the comparison above or the per-operation cost table. For looking only: it says nothing about a compiler change that reaches other modules. |
| `scripts/install_pcc1_toolchain.py` | Bootstrap the initial stable `~/.local/bin/pcc1` from a matching successful Stage1/Stage2 receipt, copied source/runtime and an isolated host-helper environment. Runs an installed native canary before creating the entry; refuses to replace an existing command. `--from-source CHECKOUT --stage-only` then `--activate CANDIDATE` makes that verified baseline the default command, journaled and reversible with `--rollback`. This is baseline installation, not release qualification. |
| `scripts/ci_native_wheel_gate.py WHEEL_DIRECTORY` | CI gate for one already built platform wheel: verify bundled `pcc1` and runtime, install with the local platform's wheel-tag check, then compile and execute a function-bearing program through the installed `pcc1`. It does not turn a Stage1 artifact into a fixed-point claim. |
| `scripts/ci_validation_cpp_reference.py --compiler DRIVER --identity JSON --out DIR -- COMMAND` | Strictly qualify one explicit external C++17 platform comparator (CWG2394 positive and negative controls, tool identity, raw receipts) before executing the unchanged reference suite within its process-tree guard. The optional `--diagnostic-driver` records an independent compiler observation, never a fallback or PCC acceptance. |
| `scripts/pytest_live_report.py` | Opt-in pytest plugin (`-p scripts.pytest_live_report --pcc-live-report PATH`) that writes incremental JSONL node reports and failure tracebacks, including xdist controller reports, before the final summary. Refuses to overwrite prior evidence. |
| `scripts/run_test_gates.py --gate async-gateway` | Mandatory async/gateway execution gate. Requires immutable source inventories and an explicit matching runtime/configuration. Executes every original async-await node and all collected gateway test files with durable per-node reports, preserving skips, failures and unrun nodes. Collection is never execution evidence; automatic compiler/runtime provisioning stays disabled. |
| `benchmarks/webserver.py --output DIR ...` | Web Frameworks Benchmark entry for a prebuilt native gateway versus upstream aiohttp. Delegates HTTP contracts and load generation to the adjacent `pcc-gateway` runner under the core performance lock, process-tree watchdog and RSS cap. Defaults to same-Mac execution on Darwin; `--platform linux-docker` selects the separate guest lane. No compiler/runtime provisioning or framework implementation lives in this entry. |
| `scripts/pcc_profile.py <pid> [secs]` | Sample a live pcc/pcc1 and rank **self** time by function. Reads the symbol table from the sampled process's own executable, derives the slide from the image `sample` reports, and counts only frames in that image. `--binary` is a *check*: a mismatch is an error, not an override. Follows the pid down to the busiest leaf, so passing a `gtimeout`/`sh` wrapper's pid still profiles the compiler. The denominator counts samples over all thread trees. Frames with multiple possible symbols keep a single combined weight. All three native profilers use PCC's reader for thin 64-bit Mach-O images. Each code section has its own bounds, so anonymous branch islands and stubs are separate from the functions next to them. |
| `scripts/linux_program.py count\|sample\|fold` | What `/usr/bin/time -lp` and `sample(1)` do on macOS, for one Linux program and without `perf`. `count -o FILE -- PROGRAM ARGS` writes times, peak RSS and, where the processor counts them, retired instructions. `sample -o FILE -- PROGRAM ARGS` records the call stack of every millisecond of CPU time of the program and its threads. Child processes are only counted. `fold FILE PROGRAM` names the functions for `pcc_flamegraph.py report --input-folded`. The names come from `PROGRAM.functions.jsonl`, which pcc writes on x86-64 when `PCC_OWNED_ELF_FUNCTION_MAP_FOR` holds the absolute path of the executable it is about to build, and a bootstrap writes for Stage 1 with `PCC_BOOTSTRAP_STAGE1_FUNCTION_MAP=1`. The executable stays byte-identical. Sampling needs Linux 6.0 and `kernel.perf_event_paranoid` at 2 or lower. |
| `benchmarks.bench_pcc_user.profile_launches` | After `compare_programs` on Darwin, pass the absolute image, a fresh output directory and the measured `program_sha256` and `answer_sha256` under the same outer guard. Each child stops briefly to attach the sampler. Use its in-image self samples for attribution only. Read startup times from the unsampled comparison. |
| `benchmarks.bench_pcc_user.profile_cached` | After `compare_cached` on Darwin, pass the same compiler, source root, archive, measured absolute script path, fresh output directory and arm under the process tree guard. This profiles compiler startup on cache hits. It checks the script, image, inputs and answer and excludes frames from the program that replaces the compiler. Use the unsampled comparison for timing. |
| `scripts/pcc_inprocess_sampler.c`, `scripts/pcc_inprocess_profile.py` | macOS ARM64 fallback when `sample(1)` cannot inspect a process. Build the C file as a **diagnostic-only** host-clang dylib, inject it with `DYLD_INSERT_LIBRARIES` into one native worker, set `PCC_THREAD_SAMPLE_FILE` to a fresh path, then symbolize with the Python reporter and the exact sampled binary hash. A separate sampler thread reads the main thread's Mach PC/LR and CPU totals; it does not use biased timer-signal return PCs. Keep the worker under the normal performance lock, timeout and RSS guard. This external profiler does not qualify pcc1 ownership or supply throughput timings. |
| `scripts/profile_compile_phases.py --compiler PCC --out DIR -- ARGS` | Profile one native compile by phase under the gate's guard: samples the busiest frontend/emit worker once workers run, then the compiler process itself once none remain (the link). Finds the compiler by its executable path, never by command-line text, which the guard's own argv also contains. Writes folded stacks, inclusive-by-function summaries and `/usr/bin/time` CPU totals. |
| `scripts/pcc_flamegraph.py <mode>` | Flame graph with **caller** attribution, self-contained SVG + folded stacks. `cpu`/`heap`/`peak <pid>` profile a native pcc1/pcc2 out-of-process (`sample`, `malloc_history`; heap/peak need the target launched with `MallocStackLogging=1`). Native modes normally follow the busiest child; use `--exact-pid` to retain an explicitly selected coordinator, with the same executable-identity checks. `host --argv <pcc cmdline>` profiles host CPython by injecting a `sitecustomize.py` sampler, so the coordinator **and every worker** self-profile with the build's parallelism untouched; add `--memory` for `tracemalloc` bytes-by-traceback. Blocked frames are excluded on both sides so the two graphs share one estimator and can actually be compared. |
| `scripts/pcc_tachyon_aggregate.py <dir>` | Aggregate CPython 3.15 `profiling.sampling` flamegraph HTML across coordinator and worker processes. Reports cross-process self samples by Python file/line/function, frame opcode counts, per-process sample quality, and an optional JSON receipt. Use after a Tachyon `--subprocesses --mode=cpu --opcodes --flamegraph` Stage1 run. |
| `scripts/run_pcc_stage1_build.py` | Build one isolated stage1 arm and emit source-manifest/runtime/compiler receipts consumed by the A/B runner. Use it for both arms so “single variable” is machine-checked rather than asserted after the build. |
| `python -m benchmarks.python.feature_costs` | [Compare Python features](../benchmarks/python/README.md) at n, 4n and 16n. Use `--inventory` for case coverage. Run timing under the process-tree guard with `--source-root DIR --archive FILE --pcc1 FILE --out DIR`. |
| `python -m benchmarks.python.feature_report` | [Show execution and compilation separately](../benchmarks/python/README.md#execution-report) from one or more disjoint ordinary group reports with identical inputs. |
| `python -m benchmarks.python.self_hosted` | [Compare programs or feature groups](../benchmarks/python/README.md#use-the-compiler-from-a-measured-self-build) with CPython and both drivers from one frozen self build. Run under the shared performance lock and process-tree guard. |
| `python -m benchmarks.python.feature_trials` | [Paired feature trials](../benchmarks/python/README.md#paired-feature-trials) use the same application source, a second base build and CPython checks at all three sizes. Run under the process-tree guard with `--no-performance-lock`. |
| `benchmarks/bench_pcc_user.py` | On macOS or Linux, run `python -m benchmarks.bench_pcc_user --pcc1 FILE --source-root DIR --archive FILE --out DIR PROGRAM.py ...` inside the shared process-tree guard. Checks output and linkage, then reports CPython, script invocation, pcc0/pcc1 compilation, the first launch of each new image and repeat launches of one image. Keep first and repeat times separate. For a paired cache-hit trial, call `compare_cached(script, builds, out)` in that module under the guard with `--no-performance-lock`. It takes the lock for each group and waits for a quiet host without it. Map `base`, `control` and `trial` to `(compiler, sealed_root, archive)` paths. Use a second, byte-identical base build for the control. For two already compiled programs, `compare_programs(python, runs, out, dependencies=images)` rotates both applications and CPython after a warmup. Map `pcc0` and `pcc1` to their (script, executable) paths and supply the loaded extension files for identity checks. For a runtime change, call `compare_runtime(python, runs, out, dependencies=images)` in the same way. Supply `base`, `control` and `trial` triples of (script, executable, runtime archive). Rebuild the control archive independently from the sealed base source. For compiler scheduling, call `compare_compilers(script, compilers, root, archive, reference, out, factor=..., idea=...)` with a read-only application directory, three independent compiler binaries, a common sealed source and runtime, and a pcc0 reference image. Its trial runner acquires the shared lock per triple and monitors each compilation, leaving default worker selection in effect. Only the sampled peak across the compiler and its children can veto a faster build on memory grounds. The largest individual process stays in the report. Each run must match the reference image and the CPython output. Where a Linux processor counts no instructions for us, all of these leave that metric out and decide on the others. |
| `scripts/run_pcc_stage_ab.py` | Run adjacent alternating source-frozen Stage1 or Stage1+Stage2 pairs under one performance lock. Each arm gets an initially empty writable private pycache; receipts treat user+sys as timed-tree CPU, wall as a paired observation, and coordinator hardware counters as diagnostic only. |
| `scripts/run_pcc_stage2_from_receipt.py` | Run one source-frozen Stage2 from an existing successful Stage1 receipt without rebuilding A/B arms. It verifies the pcc1/runtime/source identities, reuses the Stage A/B process-tree sampler and linkage checks, holds the performance lock, and writes a terminal single-arm receipt. |
| `scripts/run_pcc_compile_ab.py` | Darwin receipt-bound pcc1 compile A/B runner for an **optimization slice**: private compiler/input/runtime snapshots, a common frozen baseline host-helper control, balanced unmeasured warmups, alternating matched inputs, process-group watchdogs, `/usr/bin/time -lp` CPU/RSS/instruction counters, byte/output/linkage checks, and an incremental JSON manifest. Use it instead of hand-running candidate/control pairs. `ACCEPT` exits 0; a valid measured `DENY` exits 2. Its result does **not** prove host→pcc1 versus pcc1→pcc2 bootstrap parity, or fixed point. |
| `scripts/run_process_tree_sample.py` | Run one long command under the shared performance lock with a process-group watchdog, durable stdout/stderr, 250ms synchronized descendant RSS samples, live progress, optional Darwin launch preflight, and a hard aggregate-RSS circuit breaker. Safety-capped runs fail closed on a one-second process-table deadline; receipts retain full argv and worker-manifest paths for the largest process. Use it when `/usr/bin/time -lp` process-local counters are insufficient for aggregate compiler-worker memory. |
| `scripts/run_pcc_native_deferred.py` | Bootstrap's native transition: check the compiler's `--pcc-native-deferred-worker` capability, run the frontend coordinator, then resume its plan in a fresh process of the same compiler. `pcc/frontends/python/native_deferred.py` uses the native process pool for frontend/indexed-PCO workers and the owned linker for publication. Missing capability stops the build before compilation. On macOS the launcher waits for the native continuation to preserve the CPU usage of the reaped coordinator across the transition. The process-tree guard includes this launcher. |
| `scripts/run_pcc_link_ab.py` | Receipt-bound A/B for the owned Darwin linker. Assembles one frozen `.s` set once, reuses identical `.pco` and archives in balanced control/candidate links, holds the performance lock, records `/usr/bin/time -lp` counters incrementally, runs every output with `--help`, and requires byte-identical images plus source/archive stability. It isolates assembler/linker work; it does not measure self-backend IR-to-assembly emit or prove a bootstrap fixed point. |
| `scripts/pcc_root_elision_sizing.py <module.ll>` | Read-only sizing for allocation-point root elision on the REAL parsed IR/CFG (`parse_self_backend_module`). Knows the three window facts that each produced a wrong number once: readers are `pcc_gc_load_ptr` calls (never plain loads), a re-store ends the window (slots are reused), one dirty path kills. Contract: `tests/python/test_root_elision_sizing_tool.py`. |
| `scripts/pcc_record_inventory.py <module.ll>` | Read-only parse-to-emit inventory for compiler-internal record/container and indexed-kernel projections. Its fail-closed class contract AST-discovers every top-level `self_backend*.py` class, rejects unclassified/stale families, and keeps every concrete class visible to the stage graph. Acquires the performance lock and emits a source-hashed JSON receipt for before/after native-data-plane gates. |
| `scripts/pcc_sample_aggregate.py` | Aggregate/categorize an **already captured** `sample(1)` text file by symbol name. Complements `pcc_profile.py`, which does the capture and address resolution. |
| `scripts/pcc_emit_rank.py` | Rank frozen LLVM-text or `--input-format indexed-pco` inputs by native worker wall time, CPU, instructions and peak RSS. It checks output hashes and records the single collector as integer zero in v1 receipts. Use `--no-performance-lock` only inside an existing locked tree watchdog. |
| `scripts/pcc_structured_instruction_inventory.py` | Decode frozen indexed-module sidecars and count every AArch64 instruction still using the text assembler. Holds the performance lock and persists source-hashed per-module progress, so packed-instruction migrations can require zero normal-path fallback without a Stage2 run. |
| `scripts/replay_pcc_codegen_worker.py` | `--capture-context --host-source-root ROOT --module NAME --output-dir DIR` (repeat `--module`; optional `--entry`, `--jobs`) captures genuine source-closure shared exports, selected ASTs and singleton manifests under host CPython, stopping before codegen/link/runtime build. The `capture.json` records identities and the worker environment and can be supplied as the replay stage receipt; this is context only, not Stage1 or native qualification. Replay one retained `codegen_worker.v4` Stage2 manifest with a chosen pcc1. It rewrites only result/artifact paths, reconstructs the native child worker's effective pass/direct-indexed environment from the outer Stage2 receipt, records those values and identities in `replay.json`, and records the exact worker argv and timing owner. Darwin retains `/usr/bin/time -lp`; Linux uses a fresh host wait4 wrapper and writes `timing.json` with wall, user/system CPU (child and waited descendants), exit status and byte-normalized maximum RSS (not aggregate tree RSS). No instruction/cycle metrics are inferred. Wrap capture or replay in `run_process_tree_sample.py` for the performance lock, timeout and independent aggregate tree-RSS guard; only a successful guard and worker qualify the timing. Compare the emitted PIDX hash with the original before accepting a timing. With a native compiler and `--native-object 1`, `--direct-pco` runs the existing direct emitter in the same worker. Check its object against the separately emitted PCO from the same inputs. Include both child lifetimes for a split route. A worker replay cannot qualify a whole bootstrap. |
| `scripts/pcc_scaffold_decisions.py` | `signatures --output NEW.json` checks real provider definitions against scaffold call adapters. `worker --manifest FILE --stage-receipt PROCESS.json --output-dir NEW_DIR` observes retained host codegen replays under the shared lock/watchdog; repeat `--manifest` for a closure census. Records actual calls, caller/callee ABI types, class-object loads and unproved receiver facts. `--baseline AUDIT.json` fails on unexplained differences or unknown proofs. Run from frozen sources; this is host observation, not native performance evidence. The initial observer deliberately does not treat old type/name hints as validated contracts. |
| `scripts/run_pcc_deferred_link.py` | Consume a frontend/codegen plan after the native coordinator exits. `--codegen-plan PLAN --native-linker BINARY PLAN` selects a separately qualified native owned linker and records its hash; the default linker runs under host Python. The script remains host orchestration, so its success alone does not qualify a host-free public compiler command. |
| `scripts/bootstrap_profile_report.py` | Turn `PCC_BOOTSTRAP_PROFILE_DIR` per-stage JSON into phase totals. Use before profiling to learn *which phase* to profile. |
| `scripts/pcc_optimization_opportunities.py` | [Rank observed Stage1 and Stage2 costs](#rank-bootstrap-costs-offline) and estimate how much a shorter window could contribute to a wall-time target. |
| `python -m scripts.pcc_tune evolve` | [Learn a checked factor order](design/pcc-tune-evolution.md) and judge it on independently generated Python inputs. |
| `python -m scripts.pcc_tune evolve generations` | [Run and reconstruct ten independent generations](design/pcc-tune-generations.md) and compare the first and tenth incumbents. |
| `python -m scripts.pcc_tune scan-registers` | [Evolve executable linear scans](design/pcc-tune-linear-scan.md) and check the actual self-backend object files. |
| `python -m scripts.pcc_tune stages` | [Rank the phases of a self build](#rank-the-phases-of-a-self-build) where native Stage2 loses to Stage1 under CPython, and measure what the worker processes spend outside them. |
| `python -m benchmarks.bench_pcc_tune_policy` | [Profile the compiler cost](design/pcc-tune-evolution.md#compiler-overhead) of producing the same measured executables. |
| `scripts/pcc_optimization_calibration.py` | [Check an emit cost estimate](#check-an-emit-cost-estimate) against held-out modules using existing fixed-input replay receipts. |
| `scripts/pcc_optimization_schedule.py` | [Model a Stage2 priority order](#model-a-stage2-priority-order) and check it against a separate chain without launching workers. |
| `scripts/pcc_optimization_plan.py` | [Search and replay a mem2reg size plan](#search-and-replay-a-mem2reg-size-plan) or [refine a pass sequence](#refine-a-compiler-policy-over-several-rounds) on trusted Darwin arm64 input. |
| `scripts/pcc_tune.py` | [Find and revisit Python bottlenecks](#find-and-revisit-python-bottlenecks), track shared costs and regressions, seal feature arms and recheck paired results. |
| `scripts/paired_verdict.py` | The [noise floor and pair count](performance-workflow.md#what-a-number-of-pairs-can-show) that every paired comparison shares. |
| `scripts/pcc_optimization_trials.py` | [Compare and replay performance trials](#compare-and-replay-performance-trials) for sealed handlers, HTTP servers and indexed emission. Check the full cold pair separately. |
| `scripts/pcc_explain_cache.py` | Why a cache entry missed. First stop for "it rebuilt everything again". |
| `scripts/pcc_explain_fallback.py` | Why a module needed the libpython fallback. |
| `scripts/pcc_ir_diff.py` | Structural IR diff — use instead of `diff` when asking "did my change alter codegen?" |
| `scripts/pcc_ir_metamorph.py` | Seeded meaning-preserving IR mutations (`pcc/diagnostics/ir_metamorph.py`). `mutate` writes a variant to compile and run against the original (an optimizer or backend bug that depends on spelling, order or constant shape changes the result); `recover` lists what an owned pass list does not fold back after a mutation; `idempotence` lists functions a pass list still changes on its own output. Names, phi order and literal spelling are normalized before comparing. |
| `scripts/pcc_passes_explain.py --telemetry PATH` | Read [observed pass and mem2reg decisions](#query-mem2reg-decisions) as text or JSON. |
| `scripts/pcc_gc_viewer.py`, `scripts/pcc_trace_viewer.py` | GC state / runtime trace inspection. |
| `scripts/probe_stage1_closure.py` | Is a module inside the no-libpython stage1 closure. |
| `scripts/probe_stage1_closure_on_mode.py --module NAME --mode off\|on\|both --emit-ir-dir DIR` | Select exact tightened-closure modules for standalone fallback attribution. Writes source-hashed IR/error receipts with the existing action/plumbing/target classification; this is frontend IR evidence, not contextual or native execution proof. |
| `scripts/pcc_link_macho.py`, `scripts/pcc_link_elf.py` | Assemble/link a self-backend `.s` with pcc's own toolchain. |
| `scripts/check_layer1_ownership.py` | Enforce that `layer1.py` stays a facade. |
| `scripts/clean_build_artifacts.py [--scope root\|runtime\|build]` | List ignored compiler outputs. `--apply` removes only the listed files under the shared build lock; source, environments, frozen inputs and marked run evidence are preserved. |
| `scripts/regen_investigations_index.py` | Mandatory after editing `docs/investigations/*.md`. |
| `scripts/pcc_per_op_cost_table.py --out-dir DIR` | Per-operation cost table, pcc-compiled runtime vs CPython: one operation per counted loop, `/usr/bin/time -lp` instructions and wall at N and 2N, `(2N-N)/N` cancels startup, outputs must match. The compass for the per-op runtime gap behind Stage2/Stage1; add a benchmark to `BENCHMARKS` rather than writing a one-off probe. `--statements language\|builtins\|library` measures about 500 single statements from `scripts/per_op_statements.py` in one program per group, ranked by cycles against CPython. It also compares the answers and shows retained bytes. `--image` reuses a compiled program. |
| `python3 scripts/step_instructions.py PROGRAM SYMBOL [--listing FILE]` | Count the instructions of one round of a loop in a native program, by function, from one call of SYMBOL to the next. Exact on a busy machine, and `--listing` has them in the order in which they ran. Counts only, no times; macOS on arm64. |
| `scripts/datasketches_bench.py --out DIR [--n N] [--rounds R] [--arms A,B]` | Cross-language comparison on the pinned Apache DataSketches (C++, Rust, Go, Java, Python package): one workload (`benchmarks/datasketches/workload.*`: HLL_8 and Theta lg_k 12, KLL<double> k 200 over keys 0..N-1, update loop timed in-process) per reference arm (each language's own toolchain) and PCC arm (owned frontends). Holds the performance lock, rotates arm order for R rounds (five or more for a result), reports medians and pair wins against the first arm, checks maximum RSS, and lists arms that cannot build as UNRUN with the reason. |
| `scripts/datasketches_reference_toolchains.py [--home DIR]` | Installs the reference baselines for `scripts/datasketches_bench.py` outside the repository (default `~/.cache/pcc/reference-toolchains`): the official Go and Temurin JDK archives checked against their publisher-listed SHA-256, and a Python environment with exact CMake, nanobind, numpy, setuptools and wheel versions; writes `receipt.json`. Reference tools only: PCC arms never use them. |
| `scripts/llama2c_models.py [--home DIR]` in `pcc-llm` | The separate model project fetches pinned `stories15M.bin` and `tokenizer.bin` into `$PCC_LLAMA2C_MODELS` and checks their sizes and SHA-256 digests for the E6 tests. |
| `scripts/release_stats/run.py STAGES --out DIR` | Per-release statistics behind the README section "Compatibility and speed, measured": CPython `Lib/test` (through `scripts/cpython_conformance`), pyperformance (pinned release, unchanged programs, `pyperf_shim.py` on both sides), pcc's benchmark programs, the top 100 PyPI projects (wheels-only install, `import` compiled and run natively, native languages of each source distribution), the official C suites by pcc alone and the C++/Go/Java/Rust test suites; `report --update-readme` renders the section and its SVG charts. Method and pass rules: `scripts/release_stats/README.md`. |
| `scripts/cpython_conformance/run.py --cpython-src DIR --out DIR` | CPython `Lib/test` conformance rate. Each top-level `test_*.py` runs under CPython (the baseline, with the minimal `test.support` of `scripts/cpython_conformance/support/`) and compiled natively by pcc from a driver that replays the baseline's case plan; rate = cases succeeding natively / cases succeeding under CPython. Per-module results are written as they finish, outside the repository, keyed by a source/compiler/runtime/harness identity (`--resume` continues, `--baseline-only` checks the shim); `summary.md` groups compile and case failures by cause. Test packages count as their `__init__` plus each `test_*` module inside (`test.test_json.test_decode`); doctest-only modules (`load_tests`) are not run. |
| `scripts/distill_investigations.py` | Regenerate `docs/knowledge/` from `docs/investigations/`; `--check` fails when stale. |
| `scripts/gen_codec_names.py [--check]` | Regenerate the runtime's table of CPython codec names (`py_str_accessors.py`) from the host interpreter's `encodings` package. It decides between "unknown encoding", "not a text encoding" and a CPython text codec the runtime does not implement; `--check` fails when the table is stale (`tests/python/test_native_codec_lookup_errors.py`). |
| `scripts/gen_builtin_docs.py [--check]` | Regenerate `pcc/runtime/py/py_builtin_docs.py`, the docstrings and signatures of the built-in functions, classes and their members, from the host interpreter. `--check` fails when stale. |
| `scripts/gen_stdlib_bindings.py [--check]` | Generate or verify the literal Python math externs and C and C++ math declarations from the shared PCC Python provider catalog. |
| `scripts/extract_c_parser_actions.py [--check]` | Regenerate `pcc/frontends/c/parse/c_parser_actions.py`, the grammar actions that the native C parser runs, from `c_parser.py`. `--check` fails when stale (`tests/c/test_parser_tables.py`). |
| `scripts/gen_opcode_tables.py [--check]` | Regenerate `pcc/stdlib/_opcode.py`, the stack effects and properties of the bytecode instructions that `opcode` and `dis` read, from the host interpreter. `--check` fails when stale. |
| `scripts/gen_library_facts.py [--check]` | Regenerate `pcc/frontends/python/library_facts.py`: the names that library modules assign in each other, the fields that library subclasses move, and the library sources whose enums need `enum`. `--check` fails when stale (`tests/python/test_library_facts.py`). |
| `scripts/check_proof_sources.py [--install]` | Compare every translation in `pcc/proof` with the compiler or runtime source that its `extract_*.py` reads, and name the stale ones. `--install` writes the `pre-push` hook of this clone and all its worktrees: it looks at the commit that is pushed, runs the translators that the pushed commits reach, stops a push that makes a translation stale, and only names what was stale on the remote before. On four cores the whole comparison takes about a minute, as does one after a change in `pcc/runtime/py`, whose whole folder 42 translators read; otherwise it takes a few seconds. It says whether a theorem still speaks of the code, not whether its proof checks: that is `python -m pcc.proof check FILE` (`tests/test_check_proof_sources.py`). |
| `scripts/build_library_objects.py [MODULE ...]` | Compile the standard library once into `pcc/runtime/library/TARGET.pcl`, which programs link instead of compiling its modules ([how it is used](compiler-cache-retention.md#the-compiled-standard-library)). |
| `scripts/ci_library_objects.py --out DIR` | In a CI job that built Stage1, compile that library once for the wheel and for the test jobs of the platform. |

For the documentation migration itself,
[`check_agent_guide_migration.py`](../scripts/check_agent_guide_migration.py)
checks the pinned old guide, exact contract moves, section accounting and
local link paths. Its semantic-review boundary is recorded in
[`agents-migration-audit.md`](agents-migration-audit.md).

## Compare export batches

Run `python -m scripts.research.compare_export_batches --source-root ROOT --native PCC1 --out DIR`
under the same performance lock and process-tree guard. The tool uses one frozen native
compiler, plans three sizes from the same package, and checks every lifted tree and the
merged export graph against an independently executed control before reporting serial cost.

## Measure the ordinary self build

Obtain bootstrap approval before running this in your session. Start from a clean
commit and an external, unused `OUT` directory. Set `PAIR` to a new path
under it. Check the [resource rules](validation-workflow.md#heavy-builds-timing-and-bootstrap)
before each launch.

```sh
export PCC_THREADS=1 PCC_REFCOUNT_KIND=atomic PCC_RUNTIME_BUILD_JOBS=6 PCC_NO_AUTO_PCC1=1
uv run --frozen python scripts/build_runtime_archive.py --out "$OUT/archive"
uv run --frozen python -m scripts.research.measure_bootstrap_pair "$PAIR"
```

The driver runs `scripts/bootstrap.py --stage 2 --backend self` under the
shared lock and process-tree watchdog. It leaves host emission unsplit,
uses the normal deferred native continuation and keeps the Python IR tier
off in both stages. Each stage has a 1,800 s compile deadline. The full
chain has a 3,600 s deadline and a 12 GiB tree cap.

The guard asks Darwin for the cap plus an 8 GiB reserve of reclaimable
memory before the launch. A host with less than 40 GiB installed cannot offer
those 20 GiB, so there the driver takes a quarter of the installed memory as
the cap and a sixteenth as the reserve: 4 GiB and 1 GiB of 16 GiB. The
[guard](../scripts/run_process_tree_sample.py) derives both from the
installed memory and not from what is free, so two runs on one host share
their limits. `--tree-cap-gib` and `--reserve-gib` name smaller ones. A run
under other limits than the defaults records them in `limits.json` and in
`pair.json`. The cap also bounds how many workers each stage admits, so the
review refuses to mix observations taken under different limits, and such a
pair does not continue a series measured under the defaults.

The 4 GiB of a 16 GiB host do not carry a whole pair at 1,452 modules.
Stage1 compiles, and its link is then refused: the budget model of the host
linker asks for 5.74 GB before it reads the symbols and the cap leaves it
3.76 GB. The default cap admits that link. The smallest cap that does has
not been measured: name a larger one with `--tree-cap-gib` on a host that
can reclaim it, and read the first stage of a refused run
[alone](#rank-the-phases-of-a-self-build).

Read `pair-1/pair.json` with the phase profiles and the two compile guards
under `pair-1/images`. Wall time includes the execution barrier, CPU and
per-stage tree peaks cover compilation, and the outer peak covers both
stages. Record background load and repeat with a new `--sample` number on
the same frozen inputs if needed. A 180 s preflight timeout marks the
observation `no_quiet_preflight` and still runs the compiler and all checks.
The driver checks the background CPU of Stage1 and Stage2 separately as
well as the pair. Each stage window includes its execution checks. A
missing reading or more than 20% background CPU in either stage rules out
the timing even when the pair average is low. Use runs with
`load.timing_eligible=false` for diagnosis only. A single
pair cannot attribute a speedup. This route checks the two compiler images
and per-module IR counts. Use separate split-host evidence below for
individual PIDX and PCO byte comparisons.

Review every numbered run in the same directory without building anything.

```sh
uv run --frozen python -m scripts.research.measure_bootstrap_pair "$PAIR" --review
```

The review checks the frozen source and runtime, reads the stage guards,
recomputes worker totals, hashes both images and rechecks the load windows.
It rejects an incomplete or changed run. It lists busy and retried runs
but excludes them from the median paired difference and all three counts.
`not_slower` counts Stage2 times at or below Stage1. `within_500s` counts
pairs where both times meet 500 seconds. `peak_not_higher` compares the
compile tree peaks. `all_three` requires the same pair to meet all three
targets. A series on one revision cannot attribute a gain to a change.

### Rank the phases of a self build

```sh
uv run --frozen python -m scripts.pcc_tune stages "$PAIR"
uv run --frozen python -m scripts.pcc_tune stages --log "$PAIR/pair-1/images/stage1.compile-process/target.stderr"
```

The first form reviews the pair and compares every timed phase of each
module between the stages. A phase where the native compiler takes longer
than CPython comes first, by the time it loses. The others follow by their
distance from the best ratio of the same build. Each
[candidate record](../benchmarks/candidates) that names a phase as
`stage2.<phase>` appears beside it, and a measured one halves its weight.
Below the phases it lists the receipts inside them, such as each peephole
pass, over the modules that both stages timed. These overlap their parents.

Both forms say what the worker processes spent outside every timed phase:
the time between the admission events of a worker less its phases. Where
one process compiles one module, the tenth percentile is the floor that
each process pays to start and end. The second form reads one stage without
a partner, for a first stage whose second did not run. What a stopped
worker reported before the coordinator started its module again is left
out, and its time still counts as time the workers ran. Worker times
overlap, so no row is a share of elapsed time and none decides a trial.

### Select frontend workers for a profile

Use the two completed compile logs of the ordinary pair. Set `COUNT` to
the verified module count. The selection joins definitions by name,
occurrence count, route and symbol where present. It ranks generation
delays separately from export-view shares. Each list splits by a stable
hash of the module name, with a disjoint additional sample.

```sh
uv run --frozen python -m scripts.research.rank_bootstrap_frontend \
    "$RUN/images/stage1.compile-process/target.stderr" \
    "$RUN/images/stage2.compile-process/target.stderr" \
    --modules "$COUNT" --output "$OUT/choices.json"
```

Pass `--replay "$OUT/choices.json"` with a new output to recompute the
choices. Read `definitions.hottest` as the functions **being compiled**.
Use the [worker sampling procedure](knowledge/profiling-hotspots.md) to
identify the compiler functions doing that work. Class times include
method times. For the export screen, add the reported input, inference
and code generation times for that module. Add decode and backend times
only for a separate emitter. A direct worker includes emission in its
code generation clock. Omit incomplete records and totals under 200 ms
from that screen. Do not sum those times to estimate elapsed stage time.

### Reproduce the export input screen

Start from an original dependency-indexed v3 export file before projection.
Use the same revision of the wire reader that recorded the choice. The
source label identifies the capture and the digest binds the actual file.

```sh
uv run --frozen python -m scripts.research.plan_export_inputs "$EXPORTS" \
    --source "$REV" --output "$OUT/plan.json"
uv run --frozen python -m scripts.research.plan_export_inputs "$EXPORTS" \
    --source "$REV" --replay "$OUT/plan.json" --output "$OUT/replay.json"
cmp "$OUT/plan.json" "$OUT/replay.json"
```

The reader verifies dependency slices, decoded defaults and reference order.
The objective counts projected bytes across singleton views, including the
extra index. The estimate leaves out read boundary checks and CPU costs.
Confirm the result with real worker timings before choosing a change.

## Rank bootstrap costs offline

Run the reader on two completed [bootstrap](../scripts/bootstrap.py) stages.
It reads the existing evidence in place. No compiler, process sampler or
performance lock is needed.

```sh
uv run python scripts/pcc_optimization_opportunities.py \
    --stage1 "$RUN/stage1" --stage2 "$RUN/stage2" \
    --target-seconds 500 --top 5 --format json
```

For a combined run with separate compiler logs, check that the two
`multi_files` profile counters agree. Use that count to compare cumulative
worker times. Singleton worker records separate reading the manifest,
building the module's export view and reading its AST. A batch shares
the first two costs, so its records leave those fields absent. The
comparison also joins deferred native backend records to their source
modules. Missing timing fields stay unknown. Inclusive durations overlap.
Read wall time and CPU from the stage results separately.

```sh
uv run python -m scripts.research.compare_bootstrap_workers \
    "$OUT/stage1.compile-process/target.stderr" "$OUT/stage2.compile-process/target.stderr" \
    --modules "$COUNT"
```

For singleton pools with the same known concurrency limit, add `--width 6`
(or the recorded width). The ordinary pair driver supplies six. Each
`worker_window.capacity` counts unused worker milliseconds before the first
width launches, between that boundary and the last launch, and after the
last launch. Cancellations occupy slots until they finish. Missing events
leave the window absent. Dividing unused worker time by width estimates
the gap to perfect occupancy at the same task durations. Memory limits,
dependencies and process overhead can prevent filling those slots. This
calculation cannot establish an elapsed time gain.

Each stage directory contains `profile/stageN.result.json` and normally
`profile/stageN.json`. Passing the profile directory itself also works.
Keep the following optional files beside the profile directory.

- `stdout` for one stage supplies the effective IR policy and job settings.
  Its result must match the stage number, output and elapsed time.
- A matching Stage1 sampler `result.json` records whether the launcher
  disables Python bytecode writes or directs them to another cache.
  Match these settings across host runs and check existing bytecode
  separately. The guard cannot establish which modules hit that cache.
- `stderr` with `PCC_PY_FRONTEND_WORKER_TIMING=1` supplies per-module data,
  the coordinator clock and admission events. The reader joins indexed rows
  by module. A deferred window extends from the first start to the last
  terminal event and includes waits. Only a window anchored after the
  coordinator profile can account for additional compile wall time.
- `samples.tsv` from the process-tree sampler can identify some deferred
  emit tasks by PID, coordinator, output stem and matching PIDX/PCO module
  index. `longest_in_tail` ranks only the overlap after the last frontend
  retirement. `tail_with_sampled_emit_task_ms` counts concurrent intervals
  once. The largest-RSS sampling policy can miss short and small tasks.
- A qualification `$RUN/manifest.json` supplies `source`, `compiler_commit`,
  `host`, `backend`, `runtime_sha256` and `stages` with `stage`, `image`,
  `seconds` and `sha256`. Missing identity suppresses paired deltas.
  Different job settings, routes or output hashes suppress module deltas.
  Use independent source and artifact checks before drawing conclusions.

For a split host Stage1, preserve `worker_0.manifest.indexed-stages.tsv`
from the worker manifest directory and the `module_*.direct.pidx.request.json`,
`module_*.direct.pco.receipt.json` and `module_*.direct.pco.rss` records
from the object folder in a single directory before temporary file cleanup.
Supply it with `--stage1-handoffs`. The reader checks request hashes, worker
tokens, process identities, task dependencies and time bounds. The
`host_handoffs` rows compare each backend's initial memory reservation
with the recorded peak. They include artifact digests from the receipts.
With both stages present, `matching_artifacts` counts matching input and
output hashes by module. This does not require retaining retired host PIDX
bytes. A partial pool, cancelled task or reused backend PID prevents a join.
`matched_backend_tasks` ranks differences only where both artifacts match.
The sums describe worker lifetimes at each stage's actual concurrency.

For a single chained Stage2 pool with retained artifacts, pass
`--stage2-compiler-dir "$RUN/compiler"` and `--format json`. The directory
must contain pcc1, pcc2, the v2 plan, its worker state and link manifest,
and the PIDX and PCO files. The reader checks the admissions against the
chain trace, results, dependency order and PIDX lengths. It reads only
the supplied tree, even when the plan records a different absolute path.
The `chained_emission.modules` rows include task lifetimes, separate
backend timers, artifact hashes, section sizes and relocation counts.
A cancelled worker can retry only for the same task, phase and module or
input length, with a distinct process after cancellation. The full window
includes every attempt. Each module reports cancelled time and counts
separately from its one completed frontend and backend. The cold gate and
input freezer still reject a chain with cancellations.
An unobserved pass has no recorded execution. A missing pass row alone
cannot establish that a pass was disabled. The PCO reader checks framing
only. A complete top-level `artifact_link` timer after all retirements
supplies the link window and any process-wide allocation count. Never
charge those allocations to an individual module.

For a one-module compiler experiment on Darwin arm64, use
`scripts.research.deferred_module_costs.trial_link_manifest`. Pass the original
compiler directory, the Stage2 row, the runtime archive, the selected module
name, an independently replayed baseline PCO with its PIDX, and the candidate
PCO and digest. It returns the ordered linker input text. Write it outside
the original directory and check it again after the owned link. Check source
and ABI changes separately before linking, then run the emitted program.
A diagnostic link does not qualify a bootstrap stage.

With both directories, add `--replay-host-prior` for Darwin arm64 split
builds using the v3 backend prior. Each host PIDX digest must match the
corresponding native file. The reader reconstructs the kernel dimensions
from the v1 header and updates each pass group's history at retirement.
It requires the v3 estimate to reproduce every initial backend reservation
before showing the v4 estimate on that same event order. A reservation
below the padded peak misses the requested margin. It need not imply an
RSS limit breach. The replay cannot predict a new task order or wall time.

Read `ranked_windows` first. The export remainder excludes the summary
timer. The outer parallel timer already includes exports.
Each ceiling assumes that one entire window disappears and everything
else stays fixed. The half-duration scenario keeps execution checks
and all unassigned time. A large `unranked_compile_ms` calls for more
timing evidence. Never treat concurrent worker seconds, samples or the
unprofiled remainder as additive speedups. Confirm any candidate with
same-input paired measurements and an unchanged control.

## Check an emit cost estimate

Start with a cold, zero-fallback Stage2 fixed point and the JSON report
above including the chained module rows. Choose training and held-out
module indices before recording a replay. Run `scripts/pcc_emit_rank.py`
with `--input-format indexed-pco` and the same PIDX manifest and job count
for each arm. Include `target`, `module_name`, `index`, `size_bytes`,
`path`, `sha256` and `expected_artifact_sha256` in each manifest item.
Use the Stage2 worker compiler as base, an independently built unchanged
copy with the same digest as control, and a different candidate as trial.
Keep warmups outside the series. Follow the shared performance lock,
process guard and frozen-input rules for measurement.

Number the output directories in execution order. For example, use
`000-base`, `001-control`, `002-trial`, `003-trial`, `004-base`,
`005-control` and continue for at least five triples. Alternate the
base and trial order in each triple. Keep only these directories in
`$RUNS`. The offline reader leaves them unchanged.

```sh
uv run python scripts/pcc_optimization_calibration.py \
    --opportunities "$RUN/costs.json" --runs "$RUNS" \
    --holdout-index 4 --holdout-index 7 \
    --hypothesis "Reusing operand records reduces emit time" > "$RUN/experiment.json"
uv run python scripts/pcc_optimization_calibration.py \
    --history "$RUN/experiment.json" --target arm64-apple-darwin
```

The model multiplies the held-out baseline median by the trial to base
ratio on the training modules. Inspect the signed prediction error and
the actual held-out result. Control noise and the pairs that have to agree
follow [the rule of every paired trial](performance-workflow.md#what-a-number-of-pairs-can-show).
The paired error range describes the recorded samples only. Query one or
more saved JSON records by target or `--module` to review earlier trials,
including inconclusive results. Repeated copies of the same evidence and
holdout appear once. Results from different machines or inputs stay separate.
The optional estimate applies the training reduction only to the sampled
modules' share of the worker window at unchanged occupancy. It requires
lower worker time in both groups, the combined set and lower batch elapsed
time. Each phase's CPU, instruction and per-process RSS results remain
separate. Compare full cold stages independently.

## Model a Stage2 priority order

Use two [independently captured cost reports](#rank-bootstrap-costs-offline)
with both `--stage1-handoffs` and `--stage2-compiler-dir`. Each report must
pair matching compiler images and per-module artifacts. Use a common target,
pass setting, Stage2 worker count and module set across the reports. The
chain digests must differ. Pick the holdout before searching.

```sh
uv run --frozen python scripts/pcc_optimization_schedule.py "$TRAIN" --holdout "$HOLDOUT" \
    --rounds 8 --output "$OUT/order.json"
uv run --frozen python scripts/pcc_optimization_schedule.py "$TRAIN" --holdout "$HOLDOUT" \
    --rounds 8 --replay "$OUT/order.json" --output "$OUT/rechecked.json"
cmp "$OUT/order.json" "$OUT/rechecked.json"
```

The reference starts ready tasks in task-number order. Each proposal adds
one late module to a priority list for both halves of the chain. A backend
can start only after its frontend finishes. Read `model_priority` for the
final choice. An empty list retains the reference. Compare `reference_ms`
with `lower_bound_ms` in `holdout` before investigating a live change.
Their difference bounds the time that reordering alone could save **in
this model**. Pending PIDX bytes count completed frontend outputs whose
backends have yet to finish. Live RSS, worker admission, contention, retries
and launch costs require separate measurements.

## Search and replay a mem2reg size plan

This bounded experiment executes the supplied IR as a native program.
Only use trusted, deterministic Darwin arm64 input with a self-checking
`main` that returns zero, no undefined symbols and no external side effects.
Run under the shared guard for large workloads. The following small case
checks every exit of a 76-way funnel and the successful path.

```sh
uv run python -c 'from tests.python.test_pcc_optimization_plan import funnel; print(funnel())' > "$OUT/check.ll"
uv run python scripts/pcc_optimization_plan.py "$OUT/check.ll" --output "$OUT/search"
uv run python scripts/pcc_optimization_plan.py "$OUT/check.ll" \
    --replay "$OUT/search/plan.json" --output "$OUT/verified"
cmp "$OUT/search/program" "$OUT/verified/program"
```

The planner loads the owned text pass in a private namespace. It changes
only the fixed PHI operand allowance. Use `--slack 0`, `64` or `128` to
test a single alternative against the default. Automatic search tries
all three. The regular dominance, escape, placement and rewrite checks
still apply. A rejected function or slot retains the pass's own reason.

PCC verifies each module and produces the executable through its own
assembler and linker. The original and default must pass before comparing
alternatives. Every candidate must exit successfully and match the original
stdout and stderr. Only a smaller `__TEXT,__text` can replace the default.
Replay checks the compiler and input digests and repeats the entire search,
including legality, execution, decision and image comparisons. A mismatch
prevents publication to the fresh output directory. The result measures
text size for that program. It provides no proof for untested inputs,
runtime speed, bootstrap throughput or an indexed production policy change.

## Refine a compiler policy over several rounds

Use the same trusted, self-checking IR and a fresh output directory for
each run. These experiments execute every program they generate. The
first example starts two independently checked functions at the default
mem2reg budget. A winner changes one function per round. The second starts
at the owned Python text tier and extends the winning pass sequence.

```sh
uv run --frozen python -c 'from tests.python.test_pcc_optimization_plan import paired_funnels; print(paired_funnels(), end="")' > "$OUT/pair.ll"
uv run --frozen python scripts/pcc_optimization_plan.py "$OUT/pair.ll" --rounds 4 --output "$OUT/budgets"
uv run --frozen python scripts/pcc_optimization_plan.py "$OUT/pair.ll" --rounds 4 \
    --replay "$OUT/budgets/plan.json" --output "$OUT/rechecked"
cmp "$OUT/budgets/program" "$OUT/rechecked/program"
uv run --frozen python -c 'from tests.python.test_pcc_optimization_plan import PASS_INPUT; print(PASS_INPUT, end="")' > "$OUT/passes.ll"
uv run --frozen python scripts/pcc_optimization_plan.py "$OUT/passes.ll" --pass-rounds 3 --output "$OUT/pipeline"
```

Keep the same option and round limit during replay. Read `history` in
`plan.json` from the top. Each `parent`, candidate index and `selected`
refers to a row in `trials`. Row zero is the reference. Only a strictly
smaller code section with matching program behavior can replace it.
Omitting both round options keeps the original single-budget experiment.

## Find and revisit Python bottlenecks

Start [PCC Tune](../scripts/pcc_tune.py) with a fresh campaign directory.
The first survey needs no proposed changes. Run `advance`, `scan`, `freeze`
and feature comparisons under the [shared process-tree guard](validation-workflow.md#heavy-builds-timing-and-bootstrap).
Run measurements in your session. Use a clean checkout, a matching
runtime archive and a separate output directory on each invocation.

```sh
uv run --frozen python -m scripts.pcc_tune advance --campaign "$CAMPAIGN" --archive "$ARCHIVE"
uv run --frozen python -m scripts.pcc_tune review "$CAMPAIGN/$REVISION"
```

The default panel covers containers, numbers, object protocols, operations
and library calls. Use repeated `--group` arguments to set the panel at the
start. Keep the same workload sources, interpreter, machine and settings.
`scan --out DIR` produces a standalone survey. `advance` records each new
HEAD in `history.json` only after checking answers, build identities and
profiles. A repeat of the same HEAD reads the existing observation. A failed
attempt leaves its files in place. The next attempt uses a fresh directory.

- `costs.json` contains the raw feature observations at 64, 256 and 1,024.
  `survey.json` ranks excess ns per operation at the largest size among
  cases slower than CPython at two or more sizes. Its `next` heads that queue.
  An earlier idea never takes an operation out of it. Each idea that was
  measured on the operation halves its weight. `resume` marks an open idea
  with a next step to finish. `profile` asks for a new one. Review the linked
  `history` first. A rejected idea stays closed until its own condition holds.
  Search by mechanism and path as well. Similar work can have other names.
- The top three operations of the queue get an exact-process sample, on macOS
  and on Linux x86-64. The survey checks that it may sample before it starts.
  Set `--profiles N` to change the number, or use zero for timing diagnostics
  alone. On Linux, time in the kernel shows as `[kernel]`.
  `shared.families` classifies each self sample once by leaf name.
  `shared.symbols` shows the same weights by function. Inspect caller paths
  in the folded stacks and verify the cause in source. Never sum the views.
  The ceilings assume all the sampled work could be removed, with equal
  iteration counts for each feature. They cannot predict application speed.
- `previous` and `cumulative` compare with the preceding revision and the
  first revision. A rise in both native time and time relative to CPython
  above 5% and the combined sample spreads flags a possible regression.
  The report lists commits, files and related ideas. The highest ranked
  flagged operation also gets a sample when profiling is enabled.
  `sampled_edits` matches edited function names to observed frames.
  The paths suggest checks. Confirm causality with a separate paired trial.

Before you change anything, turn the sampled share of the function or family
you want to change into a ceiling for its [candidate record](#record-a-performance-idea).

```sh
uv run --frozen python -m scripts.pcc_tune ceiling "$CAMPAIGN/$REVISION" --feature "$FEATURE" \
    --owner "mapping" --removable 60 --evidence "$LINK"
```

It prints the `ceiling` block and returns 2 when even the whole saving stays
below the 10% that a feature trial asks for. A trial with `--target` needs
`--idea` with the name of that record and refuses one whose ceiling is missing
or too low, before it builds anything.

For a paired test set `PCC_PERF_HOME` outside the checkout. Run the first
two commands at the baseline commit, then the third at the candidate commit
after its checks. Omit `--archive` to build a runtime in the sealed source.
The control needs its own build. Build both baseline arms under the same
PCC_PERF_HOME. Tune uses one staging pathname for the independent builds
because program objects contain source filenames, and never takes runtime
modules from the store that checkouts share. Use unique arm names.
For another round, `freeze trial2 --reuse-steps trial1` copies only the
previous IR, objects and step records. The archive builder checks input
and output hashes, rebuilds stale steps and writes a new archive. Keep two
independent histories by seeding each control from the preceding control.
The comparison refuses a base and control with a common step origin.
Leave the compiler checkout unchanged until the freeze finishes.

```sh
uv run --frozen python -m scripts.pcc_tune freeze base
uv run --frozen python -m scripts.pcc_tune freeze control
uv run --frozen python -m scripts.pcc_tune freeze trial --archive "$TRIAL_ARCHIVE"
arms="$PCC_PERF_HOME/arms"
# Under the process-tree guard with --no-performance-lock
uv run --frozen python -m benchmarks.python.feature_trials \
    --base "$arms/base" --control "$arms/control" --trial "$arms/trial" \
    --out "$RUN" --group "$GROUP" --feature "$FEATURE" --target "$FEATURE" --idea "$IDEA" --pairs 5
uv run --frozen python -m scripts.pcc_tune verify "$RUN/report.json" --target "$FEATURE"
```

`verify` recalculates the order, eligible samples, wins, control noise and
results from the report. It executes no recorded commands. It returns 0 for
a reduction of at least 10% in median elapsed time on the target at the
largest size, with a resolved gain and no resolved losses at any size, and
2 for a completed comparison below that bar. Invalid evidence raises an error.
The printed `attempt` fits the [candidate record](#record-a-performance-idea).
Review semantics, proof, instruction checks and input identities separately.
Keep partial results out of selection.

A loss on another operation or size blocks the candidate. With many
comparisons some losses are luck, so measure the suspects again before
you look for a cause or give the candidate up.

```sh
uv run --frozen python -m benchmarks.python.feature_trials \
    --base "$arms/base" --control "$arms/control" --trial "$arms/trial" \
    --out "$AGAIN" --group "$GROUP" --recheck "$RUN/report.json"
uv run --frozen python -m scripts.pcc_tune verify "$RUN/report.json" --target "$FEATURE" \
    --recheck "$AGAIN/report.json"
```

The recheck takes the suspected operations from the report and measures them
on at least twice the pairs, without an early stop. A loss that does not repeat
is cleared and named in the printed `attempt`. It stands when it repeats, or
when the floor of the recheck is too wide to see a loss of that size.

To verify the cumulative effect,
repeat with the original base and independent control against the latest
arm, using the same workload. Give all the resulting `report.json` paths to
`uv run --frozen python -m scripts.pcc_tune cumulative FILE ...`, each recheck with `--recheck`.
It checks each series and requires common end points, compiler and runtime
identities. It reports per-operation regressions and unresolved cases.
The sum prices one iteration of each operation. It is a descriptive total
for that mix. Do not add percentage changes across rounds.

## Record a performance idea

```sh
uv run --frozen python -m scripts.pcc_candidates find dictionary keyword
uv run --frozen python -m scripts.pcc_candidates find --path pcc/runtime --status rejected
uv run --frozen python -m scripts.pcc_candidates check
```

[pcc_candidates.py](../scripts/pcc_candidates.py) reads one JSON file per idea from
[benchmarks/candidates](../benchmarks/candidates). The file name is the id. A search by words also lists the older
source packets in `docs/research/unapplied-candidates`. Start a new file from
[an open one](../benchmarks/candidates/guarded-container-binary.json) and run `check`.

| Field | Meaning |
| --- | --- |
| `hypothesis` | What costs time now and why the change removes it |
| `mechanism` | Every open idea names its `metric`, expected `direction` (`increase` or `decrease`) and smallest discriminating `probe`. |
| `ceiling` | The most the idea can save on its `workload`: the `share_pct` its code costs now, the `removable_pct` of that and the `evidence`. Experiments need it. An open idea below 3% has to be combined or closed. |
| `issue`, `paths`, `commits` | The owning issue, the files that change and full commit ids. Local commits are fine while the idea is open. |
| `attempts` | One row per measured quantity. Every quantity is a cost, so `after` below `before` is better. `evidence` is a link or a repository path. |
| `verdict` | `gain`, `loss` or `inconclusive`. Use `ineligible` when the host was too busy or a check failed. |
| `status` | `open` needs `next`. `rejected` needs `reason` and `reopen_when`. `adopted` needs an eligible gain and commits that landed. |

## Check ordinary programs for a slowdown

Use a source root and the runtime archive built from it. A frozen self build has both. Pass `--revision` with the
full commit id when the result may become the new baseline. The tool compares the compiler sources with that commit.

```sh
uv run --frozen python -m scripts.pcc_instruction_ratchet measure --source-root "$ROOT" \
    --archive "$ARCHIVE" --revision "$COMMIT" --out "$OUT"
uv run --frozen python -m scripts.pcc_instruction_ratchet check "$OUT/report.json"
uv run --frozen python -m scripts.pcc_instruction_ratchet accept "$OUT/report.json"
```

[pcc_instruction_ratchet.py](../scripts/pcc_instruction_ratchet.py) compiles the eight programs in
`benchmarks/python/scenarios` with host pcc, checks each answer against CPython and counts instructions. `check` exits
with 1 on a regression. Exit code 2 means that nothing could be measured or compared.

| Host | Counter | Launches | Baseline in `benchmarks/baselines` |
| --- | --- | --- | --- |
| macOS | `/usr/bin/time -l` | 5, after one that does not count | `programs-darwin-arm64.json` |
| Linux, where the processor counts instructions for us | kernel performance events | the same | `programs-linux-x86_64.json` |
| Any other Linux, like most virtual machines | Cachegrind, which needs `valgrind` | 2 | `programs-linux-x86_64-cachegrind.json` |

Each counter has its own baseline, and a comparison across two of them is refused. The simulator never sees the kernel,
so its baseline names the version of Cachegrind in place of the kernel's. It runs a program 30 to 45 times slower. Two
counts of one image differed by 0.013% for `objects` and by nothing for the other seven programs.

The Cachegrind baseline of January 2, 2027 is the first one for Linux. In it every program takes fewer instructions than
CPython, from 0.04 times for `startup` to 0.87 times for `strings`. A Linux host with a counter still needs its own.

| Verdict | Meaning |
| --- | --- |
| `gain`, `regression` | The median moved by more than the floor: 1%, or twice the spread of both sides when that is larger |
| `same` | The change is inside a floor of at most 5% |
| `unresolved` | The program's own count varies too much. Use [paired trials](#compare-and-replay-performance-trials). |

The baseline in [benchmarks/baselines](../benchmarks/baselines) holds the best accepted result of each program. A
change inside the floor never moves it, so several small losses add up until the check reports them. `accept` refuses
a regression without `--because`, and the reason stays in the file. After a system update or an edited program, measure
the accepted revision again and pass `--rebase` with the reason. No other revision can be used for that.

On the M2 Max two revisions measured under a load average of 65 to 95 agreed within 0.12% on the six stable programs.
`objects` and `startup` were unresolved. The collector starts at a different moment in each run of `objects`, so its
count moved by 17% between a quiet and an overloaded machine. Instructions also hide cache misses, waiting and
parallelism. Claim a speedup only from paired trials.

## Compare and replay performance trials

Use trusted binaries. Each trial tests one named change against a base
and a separate unchanged control. `--idea` names its
[candidate record](#record-a-performance-idea), which has to show a ceiling of
at least 3% first. The driver writes the plan before it
runs any arm. Programs, inputs and compiler paths come from the live
command. Saved JSON supplies no commands. Use a fresh output directory.

Read `progress.json` after each qualified pair. The driver stops when even
winning all remaining pairs would miss the [required wins](performance-workflow.md#what-a-number-of-pairs-can-show). Ties
consume an opportunity. Busy attempts and warmups do not. A median change
in the wrong direction exceeding both 10% and twice the control noise
also pauses the trial for diagnosis. Neither condition establishes a loss.
The cumulative wait for idle is limited to 30 minutes. The caller's shorter
deadline still applies. Three consecutive exclusions for the same reason
emit a warning. Warnings and stops go to standard error and `alerts.jsonl`.
Keep the partial evidence in `stopped.json`. A host-load stop pauses
the queue. [Resume the interrupted comparison](../benchmarks/python/README.md#resume-a-feature-comparison)
when the host is available. Only a candidate-specific stop releases the next item.
Only a completed `report.json` can qualify a candidate.

For a runtime experiment, build all three arms with the same gateway
package following the [handler setup](performance/handler-asyncio-comparison.md).
This example assumes HEAD contains the base, the working tree contains
the change and `PCC_PERF_HOME` points to a new directory. Replace the path
and factor with the change being tested. Check the recorded changed files.

```sh
uv run python scripts/pcc_perf.py arm base
uv run python scripts/pcc_perf.py arm control
uv run python scripts/pcc_perf.py arm trial --with pcc/runtime/py/py_dict.py

run_guarded_trial() {
    out=$1
    shift
    mkdir "$out" || return 1
    uv run python scripts/run_process_tree_sample.py --no-performance-lock \
        --cwd "$PWD" --timeout 2400 --auto-tree-rss-ceiling-bytes 17179869184 \
        --stdout "$out/stdout" --stderr "$out/stderr" --result "$out/guard.json" \
        --samples "$out/samples.tsv" -- "$PWD/.venv/bin/python" \
        scripts/pcc_optimization_trials.py "$@" --output "$out/study"
}
run_guarded_trial "$PCC_PERF_HOME/shared" handler --workers 4 --rounds 1500 \
    --base base --trial trial --control control --factor "Reuse dictionary entries" --idea "$IDEA"
```

The outer watchdog bounds time and tree RSS. The trial driver acquires the
checkout performance lock around each complete group. It waits outside
the lock for three consecutive one-second windows below 15% background
CPU. Missing or greater than 20% background CPU during an arm discards the
whole group. A retry repeats the same order. Any correctness failure stops
the experiment, even in a busy group. An expired admission deadline leaves
the plan and attempted samples without a selection.

Run `handler --workers 1` and `processes --workers 4` separately. The latter
uses four independent native processes. All three modes check 100 requests
per round and include the matching CPython asyncio process count. The
gateway adapter uses the same protocol for live HTTP. Each route and
process count has its own report.

For a Darwin arm64 frontend change, use
[`scripts.pcc_frontend_trials.compare`](../scripts/pcc_frontend_trials.py)
under the outer guard with `--no-performance-lock`. Supply a mapping of
`base`, `control` and `trial` to native compiler paths, the sealed source
root, runtime archive, retained base `pcc2.pcc-codegen-plan`, a fresh
output directory, a named `factor` and the `idea` it belongs to. One invocation stops after preparing
the deferred plan. Each arm must match every lifted tree, the export bytes,
the replacement mapping and all ordered task assignments. The measurements
exclude code generation and linking. Qualify emitted programs separately.

To test code generation on actual deferred workers, choose Stage2 singleton
manifests before measuring the candidate. A worker number can differ from
the module index. Recompute the cohorts from the logs and join the plan,
assignment, result and retained artifacts in the original pair directory.

```sh
uv run --frozen python -m scripts.research.index_bootstrap_workers \
    "$PAIR/pair-1" --output "$OUT/workers.json"
jq -r '. as $run | .groups.export_views.train[:4][] |
    $run.root + "/manifests/" + $run.by_name[.][1]' "$OUT/workers.json"
```

Each `by_name` row records the module index, manifest file name, PIDX bytes
and PCO bytes. Add `--replay "$OUT/workers.json"` and a new output path
to check this mapping again. The live trials separately seal file content.
Pass the selected manifests in the printed order. Use the original compile guard
as `RECEIPT`. Run the following command inside the same outer watchdog with
`--no-performance-lock`. The driver takes the checkout lock for each
rotating triple. Use distinct, byte-identical base builds for the first
two compilers. A successful cold pair can supply them as pcc1 and pcc2.

```sh
uv run --frozen python -m scripts.research.compare_codegen_routes \
    --compiler "$BASE/pcc1" --control "$BASE/pcc2" --trial "$NEW/pcc1" \
    --stage-receipt "$RECEIPT" --factor "$CHANGE" --idea "$IDEA" --output "$OUT" "$@"
```

Pass the manifests as positional arguments. Each serial replay must
reproduce both the original PIDX and packed object. The warmup is
excluded. Read the five alternating comparisons in `study/report.json`.
Use `--replay PREVIOUS/study/report.json` with a new output path to
repeat the measurement on the sealed inputs. Check a separate set of
modules and the ordinary cold build before applying the change.

To isolate the cost of launching a second worker per module, use the
same outer guard and original manifests with two byte-identical compilers.

```sh
uv run --frozen python -m scripts.research.compare_codegen_pools \
    --compiler "$BASE/pcc1" --control "$BASE/pcc2" --stage-receipt "$RECEIPT" \
    --output "$OUT" --width 6 "$@"
```

This screen runs the CPython admission controller with native workers.
Both split arms reproduce PIDX and PCO. The default trial uses pcc1 to emit
the same PCO directly. To check a compiler that produces both artifacts in
one process, add `--trial "$NEW/pcc1"`. That trial must also reproduce the
original PIDX. Both trials reserve the combined frontend and emission floors
using the retained PIDX size. The measured command includes scheduling
and waited workers. Check elapsed time, peak memory, checked artifacts
and launches in `study/report.json`. This experiment excludes the actual
native coordinator and linking. Confirm any choice on an ordinary build.

For the packed worker start with four modules from the
[training cohort](#select-frontend-workers-for-a-profile). Before waiting for
idle the driver compares unused worker milliseconds on both controls and
the trial. It checks both outputs and records launches and peak concurrency
in `study/probe.json`. More idle time than both controls sends the change
back for diagnosis. A single module cannot test parallelism. Pass those
same four training paths with repeated `--probe-manifest` options for the
one-module check and both 16-module studies. The holdout stays out of the probe.
Use a different directory for each study. Supply completed reports to the
reader in training order 1, 4, 16 and then the 16-module holdout. Use `generation` or
`export_views`, the same factor and the same compiler builds throughout.

```sh
uv run --frozen python -m scripts.research.screen_codegen_trials \
    --baseline "$PAIR/pair-1" --cohort export_views --output "$OUT/screen.json" \
    "$ONE" "$FOUR" "$SIXTEEN" "$HOLDOUT"
```

The reader recomputes the cohort from the original logs, checks the base
compiler and guard, and audits each study. Only the retained-PIDX pool
and serial codegen trials are eligible. The `tree-rss-v1` trial policy
keeps `max_rss_bytes` as a diagnostic. A regression in `tree_rss_bytes`,
time, CPU or instructions at any scale vetoes the change. Serial runs
without a tree sample still need a guarded stage for memory acceptance.
Remeasure every group if the earlier plan lacks this policy. Both
16-module sets must independently beat the control noise.
The signed holdout error compares the observed percentage change with
the large training change. `cold_trial` recommends a separate self-build.
It predicts neither the complete time nor the peak memory of that build.
Add `--replay "$OUT/screen.json"` with a new output path to repeat the
decision without launching any compiler.

For a Stage2 experiment, freeze the input set before measuring the
candidate. Use a verified cold pair with both sets of handoffs. Set
`OBJECTS` to its retained `pcc2.pcc-pco.PID` directory. The default six
modules have the longest individual backend tasks. Use `--indices`
instead of `--top` to repeat a prespecified module set. The tool checks
the original PIDX and PCO hashes against M2. It copies PIDX bytes intact,
including paths embedded in tracebacks. It also binds the manifest to
the baseline compiler digest. The two baseline compiler files must be
byte-identical.

```sh
uv run python scripts/pcc_optimization_trials.py freeze --costs "$OUT/costs.json" \
    --objects "$OBJECTS" --top 6 --output "$OUT/inputs"
INPUTS="$OUT/inputs/inputs.json"
uv run python scripts/run_process_tree_sample.py --performance-lock --cwd "$PWD" \
    --timeout 1200 --auto-tree-rss-ceiling-bytes 17179869184 \
    --stdout "$OUT/verify.stdout" --stderr "$OUT/verify.stderr" \
    --result "$OUT/verify.json" --samples "$OUT/verify.tsv" -- \
    "$PWD/.venv/bin/python" scripts/pcc_emit_rank.py --verify-only --no-performance-lock \
    --compiler "$NEW/pcc1" --input-manifest "$INPUTS" --output-dir "$OUT/check" \
    --input-format indexed-pco --lane all --jobs 2
```

The byte comparison can run before a quiet timing window is available.
It uses the normal indexed worker without a timer and requires an expected
digest for every object in the frozen set. Its separate verification schema
cannot enter calibration. The outer watchdog owns the lock for this check.
Stop on any mismatch. Timed trials check the same hashes again.

```sh
run_guarded_trial "$OUT/backend" emit --inputs "$INPUTS" --workers 6 \
    --base "$OLD/pcc1" --control "$OLD/pcc2" --trial "$NEW/pcc1" \
    --factor "Reuse instruction classifications within each fragment" --idea "$IDEA"
```

The first clean emit group warms caches. The remaining accepted manifests
appear in `study/runs` in calibration order. Each run starts from post-pass
PIDX and checks every PCO. Elapsed seconds cover one batch. CPU and instruction
counts sum over workers. RSS is the maximum for a single worker.

After at least five alternating groups, selection requires a
[resolved gain](performance-workflow.md#what-a-number-of-pairs-can-show) in the primary
metric (higher QPS or lower batch time). A confirmed regression on another listed metric vetoes
the change. The independent reference ratio is reported separately.

```sh
uv run python scripts/pcc_optimization_trials.py audit "$FIRST/report.json"
uv run python scripts/pcc_optimization_trials.py choose "$FIRST/report.json" "$SECOND/report.json"
uv run python scripts/pcc_optimization_trials.py cold "$OUT/costs.json" \
    "$OUT/stage1-host.json" "$OUT/chain-host.json"
```

`audit` recalculates the choice from the recorded attempts. The digest
detects accidental changes. To measure again, repeat the original live
command with a fresh directory and `--replay "$FIRST/report.json"`. Replay
checks input and policy identity first and reports whether the new choice
agrees. `choose` ranks comparable alternatives by improvement beyond control
noise. Ties keep the baseline. A local win never changes production defaults.

`cold` checks a complete M2 report with both handoff sets and two
`perf_host_load.HostLoad.report()` files. For each stage record `before`
and the entire guarded invocation (`stage1` or `chain`). Add the three
`preflight` CPU percentages and `process_guard_sha256` of that stage's
guard result. Keep each single-stage `bootstrap.py` launch under the outer
process-tree sampler through the native smoke. Retain its `result.json` and
`samples.tsv` in that stage's directory. The recorded peak must equal the
largest aggregate tree RSS sample and any peak in the manifest. Use the same
worker settings, sampling interval and RSS cap for both stages.

The goal requires Stage2 ≤ Stage1 ≤ 500 seconds including native execution
and Stage2 peak tree RSS ≤ Stage1 peak tree RSS. Both images and all module
inputs and outputs must match. Missing samples, mismatched settings and busy
measurements are ineligible. A PIDX replay alone cannot establish this.

## Choosing a compiler measurement

For [IR analysis costs](design/pcc-self-optimization.md#measure-ir-analysis-work),
run `python -m scripts.pcc_verifier_edges` under the process-tree guard with
the performance lock. With no arguments it checks three switch widths with
and without PHIs. Pass one or more frozen `.direct.pidx` paths to inspect
compiler modules. Each JSON line counts reads inside verification separately
from the graph walk that measures the input. Use uninstrumented runs for timing.

Record the entry point along with the printed pass policy, target, module
counts, cache hits and fallback counts. These entry points exercise different
parts of the compiler.

| Entry point | Python IR policy without overrides | What it measures |
| --- | --- | --- |
| Ordinary Python compilation | `default` (`mem2reg,sroa`) | Optimized application compilation, including the direct host executable route |
| `scripts/run_self_backend_bootstrap_gate.py` | `default` | Self-hosting with the application tier requested. The gate prints `bootstrap_python_ir_passes`. |
| `scripts/bootstrap.py` | `off` | Direct indexed self-hosting without slot promotion |
| `scripts/bootstrap_platform.py` | Fixed `off` in the build identity and stage environment | Controlled cross-platform qualification with frontend and object caches disabled |

The first two bootstrap scripts honor `PCC_BOOTSTRAP_PYTHON_IR_PASSES`
before `PCC_PYTHON_IR_PASSES`. The gate's explicit `--python-ir-passes`
takes precedence over both. For a matched comparison select the same pass
list at both entry points. The owned runtime build selects its
own sequence from `PCC_RUNTIME_IR_PASSES` in the runtime Makefile.

The [direct worker](../pcc/frontends/python/pipeline_frontend_worker_execution.py)
runs `mem2reg`, `sroa` and the ordered pair `mem2reg,sroa` on
[indexed operands](../pcc/ir/optimization/indexed_slots.py). The builder
publishes the transformed instructions before freezing use facts. Function
bodies avoid text serialization and parsing. Global initializers and named
type declarations still use the module prelude parser. Other pass sequences,
text output and explicit text comparisons retain their text owners.

The two paths share SSA renaming, pruned dominance frontiers and the PHI
cost limit. Indexed SROA groups constant field addresses of a two-to-four
scalar literal struct. It keeps the aggregate if a field address escapes.
Inline error handlers can run before the end of the source block. Slots
accessed by a handler or its successors stay in memory. Decisions can differ
from those on a text graph that uses explicit error blocks.

Check `pcc direct owned passes` for `representation=indexed` with
`PCC_PY_FRONTEND_WORKER_TIMING=1`. The reported pass time is included in
frontend generation. The count includes promoted fields. With
`PCC_PYTHON_IR_PASS_TELEMETRY_PATH`, the indexed events report their
representation without rendering an IR string to count its bytes.
Debug information and the [module exclusions](../pcc/frontends/python/pipeline_pass_config.py)
can skip the tier. Missing decision rows alone cannot establish rejection.

The Python pass switch leaves backend optimization independent. For example,
the default [AArch64 allocator](../pcc/backend/self_backend_aarch64_darwin_regalloc.py)
on eligible indexed functions uses callee-saved registers, whole-function
intervals and call results together. The separate interval and call-result
switches control the alternative allocator when this mode is inactive.

## Query mem2reg decisions

Use a new JSONL path for each run. For example, given a text IR module in
`input.ll` with a function `@choose` and an entry slot `%slot`, run the
owned optimizer under the host interpreter and query the observed decisions.

```sh
out=$(mktemp -d)
PCC_PYTHON_IR_PASS_TELEMETRY_PATH="$out/passes.jsonl" \
    uv run python -m pcc.frontends.python.ir_pass_pipeline demo default input.ll > "$out/optimized.ll"
uv run python scripts/pcc_passes_explain.py --telemetry "$out/passes.jsonl" \
    --module demo --function choose --candidate slot --format json
```

Omit filters to discover IR names. The same opt-in path works for serial
Python frontend passes and direct object workers when they run owned passes.
The separate file-pair pool has no module names and emits no slot decisions.
Missing observations yield `UNKNOWN`. A pipeline duration covers the whole
group. Text pass records list their `steps` in execution order. Each step has
its name, duration and whether it changed the module. A repeated pass has one
step per run. `mem2reg` directly followed by `sroa` is one step, and
`fused-protocol` appears only when it changed the module. An error record keeps
the steps that finished. Only individual pass events populate `ran` and `skipped`.

Each `pcc.optimization_decision.v1` row describes the CFG phase of mem2reg.
It reports the first disqualifying use of a candidate or the estimated PHI
operands and budget when placement was reached. Function-wide analysis
failures have a null candidate. A promotion requires the final rewrite check
to pass. Later textual cleanup and SROA can still change the resulting IR.
The [budget regression](../tests/python/test_owned_mem2reg_phi_budget.py)
checks the inclusive limit of 76 operands for three accesses.

## Profiling checks

### Matched Stage1/Stage2 compile windows

`run_pcc_stage_ab.py --measure-compile-window` opts into separate compile-only
wall and sampled process-tree RSS evidence. It reuses the existing process-tree
sampler around each actual compile command, including compile wrappers and
native deferred work, after source/runtime preparation and before publication
or functional smoke checks. The unchanged outer guards still cover the whole
stage. The nested sampler retains the outer worker-admission observations and
original recovery deadline rather than narrowing the scheduler's budget view.
The standalone Stage1 measurement flag requires a matching enclosing sampler;
the Stage A/B harness supplies it. It never replaces an absent outer guard.

New compile-window evidence is separate from legacy outer elapsed/RSS and
compiler diagnostic metrics. Raw sample and result artifacts, command/root
identity, cap, sample interval/count, cleanup status and producer hashes must
validate before a same-source Stage2/Stage1 ratio is available. Sampled RSS is
not an exact peak, and observed-exit timing includes sampling/liveness detection
latency. Missing observations, unsuccessful stages, mismatched resources or
tools, and historical snapshots lacking the measurement contract cannot become
valid comparisons. Existing source/runtime leases, native auto-worker policy,
and fixed-point requirements remain independent and mandatory.

Fewer than five adjacent alternating pairs are screening only. Even a complete
measurement does not automatically accept a source change, certify correctness
or establish fixed-point qualification. Adding measurement support is
not a performance result; execution and performance claims require recorded
runs.

### Optional process RSS history

`run_process_tree_sample.py --process-rss-history` streams the already sampled
owned-process rows to `<result>.process-rss.jsonl`. Bootstrap enables it only
when its existing `PCC_BOOTSTRAP_KEEP_PROCESS_SAMPLES` setting requests retention.
The live `worker-rss.tsv` mailbox, aggregate `samples.tsv`, admission events,
memory-limit policy and per-iteration guard decision order are unchanged.
Synchronous encoding, writing and flushing add overhead and can delay later
sampling and guard enforcement. No additional process, identity, argv or
worker-report reads are performed.

Each `pcc.process-rss-history.v1` JSONL frame contains its zero-based
`sample_index`, the mailbox's `sampled_at_monotonic_s`, the aggregate sample's
`elapsed_s`, platform, aggregate RSS/count, and process rows. A row retains PID,
the sampled table's PPID/RSS, and the already obtained kernel session ID, parent
PID and `process_start_time`. Birth identity is `(Linux start ticks, 0)` or
`(Darwin calendar-derived start seconds, microseconds)`. Use the platform-specific
pair with PID as a birth identifier, not as the sample timestamp.
The sample timestamp uses the same host-monotonic clock as admission events,
not the elapsed timestamp or UTC. Group PIDs by birth identity, and join tasks
only within their existing launch/terminal intervals. Missing or ambiguous
samples are unknown, not zero RSS. The history is neither exact peak RSS nor
proof that admission consumed a particular snapshot.

Retained output stops before exceeding 32 MiB or 32,768 complete frames. A frame
is encoded before the byte check, so 32 MiB is not a transient-allocation cap.
The guard's optional `process_rss_history` receipt records the bounds, samples
seen/written, fully flushed `complete_bytes`, status and reason. At close,
`samples_produced` records the aggregate sample count, and `samples_missed`
counts produced samples that never reached the history recorder; both are null
until close. `recording` is live; `complete` means all produced samples were
retained and capture closed, not that the command or Stage1 succeeded.
`truncated` identifies the first
byte/sample bound; `write_failed` identifies the failed operation. Otherwise,
`incomplete` with reason `unrecorded_produced_samples` identifies a sampling-loop
failure that bypassed history recording. Existing `truncated` or `write_failed`
statuses take precedence, with any missed samples still counted. These statuses
warn without replacing the original command exit or guard failure result; they
do not promise unchanged timing. After an I/O failure, read only the reported
complete frames/bytes; an incomplete tail may remain.
Existing files are never overwritten. A created file is linked under the
guard receipt's optional `artifacts.process_rss_history`; the narrow macOS
bootstrap artifact export includes this exact sidecar.

For executable commands, report interpretation, failure preservation and bounded
worker replay, use [Profiling and hotspot diagnosis](knowledge/profiling-hotspots.md).
`pcc_flamegraph.py report --input-folded PATH --focus SYMBOL --report-json NEW.json`
reuses captured stacks without rerunning the workload. Capture modes accept
`--evidence-dir NEW_DIR` and preserve raw samples/child stderr even on failure.

Resolve samples against the sampled executable's own symbols and image slide.
When Darwin shortens both lists in a function group with an ellipsis, the
flat profile and flame graph count the group once only if at least two distinct
visible addresses agree with one symbol entry, the printed function name and
every printed offset. Otherwise the group's full weight remains unresolved.
Never apportion a shortened group to individual instructions.
Follow the working child process, not a shell/watchdog wrapper. Separate leaf
self time from cumulative call trees and exclude blocked samples consistently
between arms. Count only the call graph, not its repeated flat summary.
CPython 3.15 sampling must include subprocesses without reducing baseline
parallelism. Track aggregate descendant RSS and platform footprint; pcc's own
allocator means libmalloc history usually shows arena refills, not individual
Python objects. Use source, lowered IR and a controlled experiment to test the
mechanism suggested by the profile.
