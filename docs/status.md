# PCC current status

## Work order

Choose an acceptance target here. Track assignment, blocker and next step in its issue.
Update this page when priorities change and keep it within 200 lines. All hosts follow the [round procedure](../AGENTS.md#continuing-on-推进).

**P0 is replacing CPython.** Prioritize [Python performance](https://github.com/allstoalls/pcc/issues/334), [Stage2](https://github.com/allstoalls/pcc/issues/200) and building and running NumPy with both compilers (item 5).
Keep every frontend in Stage1. Installed `python3`, packages and services must run without host Python or libpython.
Fix wrong [feature results](../benchmarks/python/README.md) first and measure changes with paired controls.
For architecture work use the [outcome order](design/pcc-ir-optimization.md#independent-work-and-integration-order).
Track [PCC Tune (M1–M7)](design/pcc-self-optimization.md) in [#392](https://github.com/allstoalls/pcc/issues/392). Check IR and scheduling choices on real builds.
The CI owner reduces the failing baseline at its producer. Keep target numbers stable for “推进 3” and “推进 Go”.

### Release candidate

The pending candidate for workspace and release requests is **`python-cc 0.1.8`**
([#186](https://github.com/allstoalls/pcc/issues/186)). Check the version in
[pyproject.toml](../pyproject.toml) and look for a [wheel run](https://github.com/allstoalls/pcc/actions/workflows/workflow.yml)
at the candidate SHA. Start with the first missing or failing platform check.

Require an sdist and tested wheels for macOS arm64, Linux x86_64, Linux arm64
and Windows x86_64 from that revision. Check the [installed pcc1 test](../scripts/ci_native_wheel_gate.py)
on each platform and downstream dependencies with local overrides disabled.
The [release workflow](../.github/workflows/workflow.yml) checks the complete
set before upload. Verify [PyPI files](https://pypi.org/project/python-cc/#files) and
hashes separately. Keep the other qualification requirements in #186.

Publication is blocked. The maintainer confirmed on 2026-12-23 that 0.1.8 keeps
every requirement here and in #186; none moves to a later version. The
[validation at `b3eb80c0f`](https://github.com/allstoalls/pcc/actions/runs/50995554003)
installed and ran the wheel on all four platforms without Stage2 or Stage3. The
complete pytest selection and the shared, C++, Go, Java and Rust lanes failed.
At `d15db3988`, the [four-platform build](https://github.com/allstoalls/pcc/actions/runs/49009133085)
passed the installed Stage1 checks and the [300 MiB per-file limit](https://github.com/pypi/support/issues/12429#issuecomment-6637093273).
The [validation at `5c2884209`](https://github.com/allstoalls/pcc/actions/runs/49109097974)
built Stage1 on all four platforms. All four timed out during Stage2. Keep
one shared limit per platform for Stage2, Stage3 and the remaining integration
tests. The maintainer raised it from 1,800 s to 3,600 s on 2026-12-23.
Across nine modules completed on all four targets, direct emission used
66–73% of cumulative codegen time on Linux and Windows. macOS deferred emission.

The [local arm64 audit at a32b8b81b](research/reconstructed-runtime-research-directions.md#9-per-stage-hostpcc1-oracle-with-first-divergence-attribution) passed native smoke, CLI, import, C and cross-target IR checks.
Each target matched 834 ASTs and objects, ten pcc0/pcc1 programs against CPython and both compiler images byte for byte.

| Whole stage including the driver | Stage1 | Stage2 | Stage1 peak tree RSS | Stage2 peak tree RSS |
| --- | ---: | ---: | ---: | ---: |
| macOS arm64 | 484.775 s | 843.837 s | 6.75 GiB | 5.16 GiB |
| Linux arm64 container | 427.062 s | 881.366 s | 4.96 GiB | 6.12 GiB |

On the maintainer's M2 Max, both Stage1 runs met 500 s. Stage2 exceeded Stage1 time on both and RSS on Linux.
Keep all gates. Qualify Stage3 separately once both stages beat 500 s on that machine.
[Earlier measurements and checks](https://github.com/allstoalls/pcc/blob/d676382165342194c64619bb54d6ce165df96815/docs/status.md#release-candidate)
include the traceback and two-root ownership probes. Recheck both zero-fallback
modes, import closure, Windows execution, linked object receipts and installed
GUI and Gateway probes at one four-platform candidate revision.
Update this section when the candidate changes or mark it inactive when complete.

### CI and guard blockers

**2026-12-03 checkpoint:** [#697](https://github.com/ikshengmin/pcc/actions/runs/47195318221) terminal failure; all five repository queue filters returned zero before this cumulative checkpoint. Actual cold Mac ARM64 Stage1 3916.497s/1.718GB (prior 4394.901s, observational, not paired); Stage2 inner timeout 600.156s/1.878GB. Linux x64/ARM64 Stage2 timeout 1800s, peak 6.487/8.205GB; fixed point still unqualified. Exact [native class_gen allocation census](https://github.com/ikshengmin/pcc/actions/runs/47195318221/artifacts/15772473176) control/diagnostic generated identical 93,791,535-byte PIDX; total 43,503,919 allocations (prior 72,360,273), canonical tuples 14,469,997 (prior 41,269,842), empty tuples zero, strings 13,828,873; cumulative observation not a controlled CPU/RSS comparison. Managed32 43,503,118 physical allocation returns, direct mapping 801, legacy48 zero. Attribute dictionary raw-name lookup candidate not accepted; same-hash custom equality needs the existing rooted path. ARM64 sparse CFG native correctness witness passed, but both real 94MB IR runs hit the same local 1.5GiB cap; no timing claim. [NumPy private config frontier](https://github.com/ikshengmin/pcc/actions/runs/47195318221/artifacts/15776623465) built unchanged alloc.c via owned host-PCC self backend with proved stock config, 103384-byte object, not native pcc1 or NumPy build/import acceptance. Rust ordinary exact stale diagnostic advanced and was repaired in 847bc732. ARM strict closure binding lookup failure requires precise ownership evidence, not a weaker oracle. Retain all existing correctness/resource gates and one fused GC; evaluate both asyncio and aiohttp.

| Target | Observable outcome |
| --- | --- |
| Native self-hosting on all four targets | The local macOS fixed point still needs confirmation under CI limits. Verify Stage2 and Stage3 on every target and compare speed and peak memory with Stage1. |
| Source-language CI | Fix the first failing assertion or compiler diagnostic on the unchanged input. Java reference failures include single-static-import method selection. The complete Go math/bits test still fails on the owned path. |
| Stage1 RSS observation | A temporarily late snapshot pauses new worker launches. Active work survives and scheduling resumes after a valid fresh sample. The tree cap, process identity checks and overall deadline still apply. |
| Performance-arm memory preflight | Size the default reserve for the host. A 16 GiB machine with sufficient headroom can admit the capped arm. Swap left from an earlier peak is not pressure. Insufficient memory, disk space or current swap pressure still prevents launch. The [self-build pair](development-tools.md#measure-the-ordinary-self-build) now takes its cap and reserve from the installed memory. The arms of `pcc_perf.py` still ask for 8 GiB. |

Examples of original failures are in the [Stage1 producer](https://github.com/ikshengmin/pcc/actions/runs/46812309723/job/143225450559),
[Java reference](https://github.com/ikshengmin/pcc/actions/runs/46812309723/job/143225450703)
and [Go integration](https://github.com/ikshengmin/pcc/actions/runs/46812309723/job/143225450833)
jobs. Use the [live validation workflow](https://github.com/allstoalls/pcc/actions/workflows/pcc1-package-parity.yml)
to check whether the same failure persists before taking it. The Stage2
emit-width correction landed in `fc416c4a2`. Its end-to-end target is item 8.

### Acceptance targets

1. **GC correctness.** Preserve finalizers, weak references, resurrection and
   boxed-value ownership on the one collector. Use a failing native witness
   for the [boxed-int return issue](https://github.com/ikshengmin/pcc/issues/7).
2. **Stabilize the collector interface.** Complete the generated ownership
   protocol and remaining single-collector test migration. Remove obsolete
   runtime entries after their callers migrate. Prove the described-layout
   tag for Go/Java using pointer-free and reference-bearing objects under
   young, full and explicit collection. Resume pause optimization after the
   interface gate passes. The [managed-storage issue](https://github.com/ikshengmin/pcc/issues/13)
   and the [maintainer's original acceptance criteria](status-archive/2026-12.md#work-order)
   retain the contract. The original instruction is also linked [at its exact lines](https://github.com/ikshengmin/pcc/blob/c1832fe30fabb8ba754fcf34acf6cfdc3adb5fa1/docs/status.md#L2103-L2126).
3. **Gateway throughput.** Reach twice asyncio throughput on the handler and beat unchanged aiohttp
   on the real server at one and four workers. Four workers must scale beyond one. On macOS arm64,
   [terminal joins](../tests/python/test_vthread_join_ready.py) and zero-delay yields improved
   ten-worker handler throughput by 30.5%. One and four workers stayed within control noise.
4. **Source frontends, in parallel with item 2.** Compile and run unchanged
   TinyXML2, Go math/bits, uv and Apache Spark with their own tests. The user
   chose uv for Rust and Spark for Java and Scala on 2026-12-24. Commons Numbers
   Primes and fallible-streaming-iterator remain smaller steps toward them. Fix the first blocker in the selected project and
   exercise the public CLI, including native pcc1. Coordinate shared Go/Java
   storage with item 2. See the [source targets](multilanguage-status.md)
   and [acceptance roadmap](multilanguage-roadmap.md). Across the twelve frontends,
   [shared standard library bindings](multilanguage-roadmap.md#shared-standard-library-bindings)
   use PCC Python providers. [Byte and text operations](multilanguage-roadmap.md#byte-and-text-operations)
   exercise the same code through Python, its C API and other languages.
   [Buffers, slices and containers](multilanguage-roadmap.md#buffers-slices-and-containers)
   require separate checks for overlapping writes, live views and reference ownership.
   [Growth and replacement](multilanguage-roadmap.md#growth-concatenation-splitting-and-replacement)
   also check resize guards, Go managed results and Rust move and drop behavior.
   Qualify Go and Rust without upstream library sources
   separately from the original-source comparison programs.
5. **P0, NumPy and the value model.** Both pcc0 and pcc1 must independently build and link unmodified
   NumPy from source, [import it](https://github.com/allstoalls/pcc/issues/155) and pass its own tests.
   No Clang, prebuilt extensions or libpython. Only the pcc0 host and separate reference may use CPython.
   Both [macOS arm64 builds](developer-reference.md#configured-scalar-builds-of-numpy-244) generated the [private header](https://github.com/allstoalls/pcc/issues/278).
   The [source plan](https://github.com/allstoalls/pcc/issues/305) matches all 19 extensions and 177 objects.
   Build from [generator rules](https://github.com/allstoalls/pcc/issues/308) and [Darwin options](https://github.com/allstoalls/pcc/issues/310) derived from source. Test [isolated installs](https://github.com/allstoalls/pcc/issues/315).
   Linux needs native [halffloat.cpp](https://github.com/allstoalls/pcc/issues/217),
   [generator](https://github.com/allstoalls/pcc/issues/216) and [shared library](https://github.com/allstoalls/pcc/issues/210) checks.
   Preserve [explicit layouts and arbitrary-precision integers](https://github.com/allstoalls/pcc/issues/182),
   exception identity, Unicode properties for strings and ASCII predicates for bytes and bytearrays.
   **PyTorch has the same acceptance as NumPy.** pcc1 must build the unmodified 2.16.0 sources, link, import
   `torch` and pass PyTorch's CPU tests. On macOS arm64, host pcc0 compiles
   [86 of 90 c10 core sources](reports/pytorch-claim-policy.md#strict-native-c10-census). The others need submodules.
   With stand-ins for these, all 56 of [c10's test programs](reports/pytorch-claim-policy.md#c10s-own-tests) pass.
   Next are pcc1 and Linux on the same sources, the submodules themselves, and then ATen.
   For [Python extension projects](repository-map.md#python-extension-project-priorities),
   pcc0 and Stage1 pcc1 each built all 73 C units and imported
   [protobuf's upb extension](https://github.com/allstoalls/pcc/issues/391) on macOS arm64.
   Host pcc0 also built the three extensions of [asyncpg 0.32.0](https://github.com/allstoalls/pcc/issues/393)
   on macOS arm64. The package then ran queries with 20 data types, transactions, cursors, COPY, errors,
   timeouts and a pool against PostgreSQL 18 with CPython's output. No pcc1 has run it yet.
   The Rust extensions through pydantic-core and then grpcio follow asyncpg.
6. **Maintainer-selected branches.** The [local model and GPU](design/pcc-local-model-architecture.md)
   completed M4 and the engine half of M5 with host pcc0. Before extraction,
   stories15M tokens and logits on Metal matched the CPU oracle bit for bit
   ([#22](https://github.com/ikshengmin/pcc/issues/22), E1–E6).
   `pcc-llm` now owns the engine and the external package's Metal checks.
   PCC owns kernel compilation and device execution. The Harness half follows
   M3. Native execution (M2) waits for a current pcc1. The [proof checker](research/agda-class-proof-checker-exploration.md)
   meets the P2 exit and proves linear goals on naturals and Python integers
   automatically, with universe levels as parameters
   ([study](research/proof-capability-study.md)). For P3, host pcc compiles it
   to a native program with CPython's verdicts; the build by pcc1 remains. Take a named branch when requested. For “推进架构演进”
   use the [architecture order](design/pcc-ir-optimization.md#independent-work-and-integration-order).
   Repair semantic failures, then verify shared calls, equivalent IR and the ordinary compiler path before pass tuning.
7. **CPython replacement and standard library.** Retain issues 157–170. Run the [CPython 3.15.3 matrix](../tests/python/test_pcc1_cpython_language_matrix.py) with both compilers.
   Check installed pcc1 in the [python3 role](../tests/integration/test_pcc1_python3_dropin_replacement.py). Compare pcc1 compilation with pcc0 and scripts and executables with CPython.
   Report cold and repeat costs, peak memory and slower cases. Track [whole programs](../benchmarks/bench_pcc_user.py) separately from feature trials.
   At [03c316f61](https://github.com/allstoalls/pcc/issues/334#issuecomment-8205253916), `objects` took 1.90× CPython's wall time and 3.38× its peak RSS on macOS arm64.
   The other seven matched answers but missed the load check. Repeat with [one frozen self build](../benchmarks/python/README.md#use-the-compiler-from-a-measured-self-build).
   The [guarded list and set operators](../benchmarks/candidates/guarded-container-binary.json)
   cut elapsed time by 29.03% at 1,024 iterations on macOS arm64 with pcc0/self.
   A separate comparison with the same runtime and search disabled measured 28.36%.
   Both won nine of nine pairs. Of the [sixteen feature trials](../benchmarks/candidates)
   against `f2bc6bb32`, fifteen cleared the original 20% target at that size.
   The [subscripted base change](../benchmarks/candidates/alias-construction-slots.json)
   saved 12.42% and passed when replayed against [PCC Tune's 10% default](performance-workflow.md).
   All sixteen changes have landed. The earlier check at `b6daef501` covered
   the first fifteen changes. There, pcc0/self compiled ten
   groups. All 51 answers across 17 operations at 64, 256 and 1,024 iterations
   matched CPython 3.15.3. The executables linked only libSystem.
   Measure the combined revision separately with a matching pcc1 before
   updating the full ranking or whole-program costs.
8. **Self-host and public CLI parity.** Deliver owned [Stage2 and Stage3](https://github.com/allstoalls/pcc/issues/200) and [matching behavior](https://github.com/allstoalls/pcc/issues/199) across pcc, python -m pcc and pcc1.
   Compare Stage2 time and peak RSS against Stage1 with identical sources, workers, cache state and host.
   Keep the shared 3,600-second integration budget and 500 s per stage on M2 Max including execution checks.
   GPU M2 and the proof checker's P3 need current pcc1. One [cold pair at 3a7ae0a7e](https://github.com/allstoalls/pcc/issues/392#issuecomment-8206156483) passed the macOS arm64 load check.
   Stage1 took 594.807 s and Stage2 took 586.762 s. Linking accounted for the difference. Stage2 peaked 337.8 MiB higher.
   The [private symbol change](https://github.com/allstoalls/pcc/issues/392#issuecomment-8223032248) landed at 7473aa771 after
   byte-identical images and Stage2 peak tree RSS of 3.629 GB against Stage1 at 3.813 GB.
   The final link alone passed the 3.48 GB cap. The whole Stage2 still exceeded it.
   Host load excluded this pair from timing. The [worker merge](https://github.com/allstoalls/pcc/issues/392#issuecomment-8223092335)
   is parked as inconclusive.
9. **Review the continuation mechanism.** Once Stage2 and Stage3 pass and Stage2 wall time is at most Stage1,
   a bare “推进” reports that the maintainer review is due and stops. This trigger is still open.

### Assignment and transition

Use the existing issue in [allstoalls/pcc](https://github.com/allstoalls/pcc/issues)
or the owning public sibling project. Links to the former mirror preserve
historical evidence only. Open an issue only for a distinct actionable fix. Choose an
unassigned issue, assign yourself and confirm sole ownership. If assignments
race, the first assignment event takes the unit and the other agent releases
its own assignment. Shared-login sessions take distinct issues. If a unit is
already assigned, an untargeted round takes the next available unit.

At cutover, agents already working on a unit keep it and move their own claim
to its issue before new work overlaps. The old claim lines can be found in
the [frozen work order](status-archive/2026-12.md#work-order). Questions that
need a maintainer decision stay on the corresponding issue. Outstanding
decisions cover the disposition of old GC issues 4, 8 and 9, Darwin TLS
access, the rejected empty-root simplification and bundled performance
evidence. They confer no approval for those changes.

### Checkpoints

The existing ordinary checkpoint is due after ten compiler/runtime commits
since the previous checkpoint or when an item 2 result lands. The designated
publisher uses the previous validation's source SHA from Actions as the base
and current main as the expected SHA. Check the workflow queue before
dispatch. A queued or active validation serves the batch it covers. Publish
further fixes with `[skip ci]` and wait for the queue to drain before another
dispatch. Full-chain and performance A/B dispatches need separate approval.

Use Actions for run state and test results. After a checkpoint, compare failing
nodes with the previous comparable run when selecting a fix. A newly failing
node, lost pcc1 artifact or Stage1 wall regression over 25% takes priority in
its area. Keep affected changes focused on the fix until it lands. Cancelled
or missing results remain unverified. Put the original failure link and
acceptance condition on the fix's issue. A checkpoint requires no status
commit and creates no standalone reconciliation round.

## Collector measurement rules

Use `scripts/pcc_perf.py`, five alternating pairs and a duplicate base arm.
Apply the control noise floor and the stopping criteria in
the [performance workflow](performance-workflow.md#runtime-performance-measure-with-scriptspcc_perfpy-and-keep-it-current).
Freeze optimization after three consecutive conclusive candidates below 5%
gain or 10% ceiling. Keep unmeasured slices inert. Collector and allocator
changes also need the existing local Mac focused native checks, arm, A/B and
table. Object relocation and qualifying biased reference counting require the
existing maintainer design review before implementation.

## Evidence and recovery

History through this migration is in the [December archive](status-archive/2026-12.md).
Earlier material is in the [November](status-archive/2026-11.md) and
[October](status-archive/2026-10.md) archives. Search by symbol or failing
test when a fix needs prior evidence.
