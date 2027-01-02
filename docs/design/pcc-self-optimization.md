# PCC Tune

**PCC Tune**, or **Tune** for short, is the framework for optimizing PCC
and the programs it compiles. Its seven milestones cover observation,
candidate search, verification and replay. The working session chooses
the target, makes changes and reports the evidence.

## Asking for an optimization

“Use Tune to reduce peak memory in the final Darwin link” names a target
and metric. “Use Tune to optimize list and set subclasses against CPython”
names a workload and reference. These are requests to the working session.

“Use Tune” on its own continues the agreed goal and queue. When both are
empty, the session starts from the [work order](../status.md#work-order).
It runs a representative workload, identifies one bottleneck and reports
the evidence for choosing it. Existing [build and test approvals](../../AGENTS.md#standing-decisions)
still apply.

Any PCC-owned implementation can be a target, including frontends, IR
passes, code generation, linkers, runtimes, collectors and library modules.
The [candidate records](../../benchmarks/candidates) preserve previous
experiments. A new profile can expose work nobody has proposed changing.
Equality saturation, a data structure change and a different worker
schedule are all possible ways to address it.

## Find the next bottleneck

1. Pick a real input and a reference. Verify the program's answer or the
   compiler's output before comparing costs. Record the revision, platform,
   runtime, workload size and relevant resource limit.
2. Run the input and locate the cost. Attribute CPU samples to callers.
   For memory, locate the phase at the peak of the process tree. For idle
   time, inspect the outstanding work and the order in which it can run.
3. Rank by avoidable cost to the whole workload, how often it occurs and
   the strength of the evidence. A large ratio on a rare operation can
   matter less than a small cost repeated throughout a build. For a path
   the workload missed, find a test or application that exercises it and
   confirm it actually ran. Record any remaining coverage gap.
4. Check the ledger by keyword and source path, including reopening
   conditions. Select one change and record the most it can save, the
   [ceiling](../performance-workflow.md#decide-whether-an-idea-is-worth-an-experiment)
   without which no controlled trial starts. Repeat the original workload.

| Target | Run and inspect | What decides the outcome |
| --- | --- | --- |
| Python execution | [Whole programs and feature groups](../../benchmarks/python/README.md) with CPython, then [caller profiles](../../scripts/pcc_flamegraph.py) | Matching output and paired execution costs at representative sizes |
| Compiler throughput | [Bootstrap phases and workers](../development-tools.md#rank-bootstrap-costs-offline) | Cold wall time with compile, final link and checks reported separately |
| A memory failure | [Guard the process tree](../../scripts/run_process_tree_sample.py) at the original byte limit | The affected operation completes within the limit and reproduces the required output |

An isolated link can confirm that a representation fits a budget on the
retained objects. A bootstrap failure still needs the full compiler and
launcher under the same limit. A terminated run only tells us where the
guard first observed the overrun.

Follow the [performance workflow](../performance-workflow.md) for one
measured change per round. Report the reference, candidate, correctness
checks, observed costs and uncertainty. Record adoption, rejection with
a reopening condition, or the next check. A busy run can establish output
parity but cannot establish a speedup.

## Compiler self-optimization (M1–M7)

Can PCC use evidence from compiling itself to make the next build better,
while preserving the behavior of every program it compiles? The first
workload is `pcc1` building `pcc2`. Track the research in
[#392](https://github.com/allstoalls/pcc/issues/392) and cold self-host
performance in [#200](https://github.com/allstoalls/pcc/issues/200).

Saman Amarasinghe's [The Future of Compilers in the Intelligence Age](https://zenodo.org/records/25021528)
(figure 3 and sections 5–6) inspired the project. M1–M7 are PCC's milestones.
They describe how to run an experiment. An agent can propose changes, but
the compiler owns legality and the experiment must be reproducible without
the agent. The same process can compare algorithms, representations, pass
sequences, backend decisions and work scheduling.

## What works today

| Milestone | Implementation and evidence | Limit |
| --- | --- | --- |
| M1 Observe | [Pass telemetry](../development-tools.md#query-mem2reg-decisions) records promotions, costs and the first reason a slot was rejected ([#203](https://github.com/allstoalls/pcc/issues/203)). [Worker timings](../development-tools.md#select-frontend-workers-for-a-profile) separate singleton manifest, export view, parse and inference costs. | Rejection reasons cover CFG mem2reg. Shared reads in a batch have no individual owner. |
| M2 Query | [Bootstrap costs](../development-tools.md#rank-bootstrap-costs-offline) join module identities, worker lifetimes, handoffs and artifact hashes ([#204](https://github.com/allstoalls/pcc/issues/204)). | Missing evidence stays missing. Overlapping timers cannot be added to get elapsed time. |
| M3 Predict | [Calibration](../development-tools.md#check-an-emit-cost-estimate) checks estimates on held-out modules. The scheduler computes a lower bound on modeled time. The [worker screen](../../scripts/research/screen_codegen_trials.py) compares the relative change on two independent sets. | A transfer between worker sets does not predict the link, checks or full stage. |
| M4 Propose | The [IR planner](../../scripts/pcc_optimization_plan.py) changes a budget or a pass sequence. The [schedule planner](../../scripts/pcc_optimization_schedule.py) changes task priorities. The [export screen](../development-tools.md#reproduce-the-export-input-screen) proposes smaller per-worker inputs. | Each owner defines the legal choices. Input bytes are a size estimate. |
| M5 Verify | Re-run the owned pass, verify the IR, link and execute trusted programs, or independently check a schedule's task coverage, durations, dependencies and width. | A self-check covers the inputs it exercises. A modeled schedule needs live admission checks. |
| M6 Replay | The [feedback search](../../scripts/pcc_optimization_feedback.py) recomputes candidates and decisions from the original inputs. [Performance trials](../development-tools.md#compare-and-replay-performance-trials) distinguish recalculating a verdict from measuring again. [Candidate records](../development-tools.md#record-a-performance-idea) keep every attempt and what would reopen a rejected idea. | Replaying a choice alone cannot qualify a new compiler build. |
| M7 Select and repeat | A strict improvement in verified integer cost can seed another round. For elapsed time the [measured screen](../../scripts/research/screen_codegen_trials.py) can nominate a candidate for a cold trial. The [instruction check](../development-tools.md#check-ordinary-programs-for-a-slowdown) holds each program to its best accepted result. | A session has to run the check, CI does not. A holdout can veto a choice. Selection cannot install a compiler, edit source or change production defaults. |

### How the next round starts

1. Freeze the input and objective. Record the target, active compiler or
   model implementation and input digests. Measure the reference first.
2. Ask the owner for up to eight changes to the **current** policy. Run
   each distinct policy on the **original** input. An invalid candidate
   stops the experiment before a result can be published.
3. Minimize the declared integer cost. An equal cost keeps the incumbent.
   If several strict improvements tie, the first in deterministic proposal
   order wins. Keep the other results in the report.
4. Feed the winning policy and observations back to step 2. Stop when no
   new policy remains, no trial improves the incumbent or the round limit
   is reached (at most 16). Inspect the final choice on independent inputs
   before drawing a conclusion about transfer.
5. Replay from the original inputs and the same search settings. The saved
   report supplies evidence to compare. The live invocation supplies all
   paths, options and executable inputs. A changed identity, losing trial,
   parent or final choice invalidates replay.

## Propose and time an arithmetic rule

Use [the strided grid](../../benchmarks/python/strided_offsets.py) for
[#407](https://github.com/allstoalls/pcc/issues/407). The host observes
calls to typed functions in a trusted Python workload. Multiplying the count
by the target cost ranks opportunities. Only execution measures time.

```sh
uv run --frozen python -m scripts.pcc_optimization_rules observe
uv run --frozen python -m scripts.pcc_optimization_rules check
uv run --frozen python -m scripts.pcc_expression_counts --output "$COUNTS"
uv run --frozen python -m scripts.pcc_expression_counts --replay "$COUNTS/counts.json"
uv run --frozen python -m scripts.pcc_optimization_rules measure --output "$OUT"
uv run --frozen python -m scripts.pcc_optimization_rules replay --report "$OUT/report.json"
```

For a different program, pass `--source FILE --entry NAME` to observe and
`--source FILE --function NAME --rules FILE` to the other actions. Give the
observed SSA, argument order and wrapping width to the proposing agent. Ask
for one to eight [JSON rules](../../benchmarks/python/strided_offsets.rules.json)
in proposal order. Each match and replacement consists of variable names
and binary arrays of the form `["sub", left, right]`, with add, sub or mul.
The first example factors the stride. The second cancels just the common
base. Submit a revised file after a rejection. Ordinary builds never load
the file or contact a model.

The checker first validates the identity for independent variables, then
validates the whole rewritten expression against the original. The matcher
requires a repeated name to refer to the same definition. Failure rejects
the search before native execution. Tune selects a strict improvement in
estimated cost and keeps the first candidate on ties. This isolates a
single rule against the projected input, before the ordinary optimizer.

On Darwin arm64, Tune measures a four-i64-argument function.
The driver passes the row base, column, reference column 37 and byte stride
8 over a repeating 256 by 256 grid. The structured interpreter supplies
the complete wrapping sum for each scale. Each of three separately linked
images per scale checks its sum before exiting. The controls must match
byte for byte. No runtime archive is needed. Use the process-tree guard
with `--no-performance-lock` since Tune locks each pair. A stopped trial
has no winner. Replay rebuilds from the live source and proposals and
recomputes the decision from the recorded pairs. Repeat any custom
`--rounds` and `--pairs` values. A microbenchmark result does not change
compiler defaults or qualify a whole program. The separate instruction
check uses the same images and launch order, discards the warmup and reads
retired instructions from Darwin time. It needs no idle preflight. A lower
count justifies a timing trial and cannot establish an elapsed speedup.

## Learn when to apply a transformation

The [optimizer evolution experiment](pcc-tune-evolution.md) learns an
executable factor-ranking program from alternative decisions on frozen
IR. It holds the transformation and proof checker fixed, compares with a
handwritten ranking, and opens independent Python inputs after selection.
The [ten-generation experiment](pcc-tune-generations.md) instead compares
each challenger to its actual parent, then checks two frozen endpoints on
another cohort. A rejected challenger leaves the parent intact.

## Independent ways to improve the compiler

### Measure IR analysis work

[Issue #415](https://github.com/allstoalls/pcc/issues/415) tracks four open
experiments. Start with [successor reads](../../benchmarks/candidates/verifier-edge-counts.json).
Dominance needs the unique predecessors of each block. A PHI needs the
multiplicity of every incoming edge, including parallel branches. Check
both before sharing any counts between the two consumers.

The [host probe](../../scripts/pcc_verifier_edges.py) ran on macOS arm64
with CPython 3.15.3 at `bdc24854b3`. For switches with 16, 64 and 256
distinct targets, the verifier read 16, 64 and 256 successor IDs without
PHIs. With one PHI in every target it read 272, 4,160 and 65,792.
The second series follows `n + n²`. The counter excludes comparisons
inside the successor list and says nothing about elapsed time.

For a real input, host pcc0 replayed four single-module workers from
[#410](https://github.com/allstoalls/pcc/issues/410) with the Python IR
passes off. The selected sources matched `1476617ec7`. Keeping the original
source paths and recognizing the compiler package root reproduced all four
indexed modules byte for byte with zero direct fallbacks.

| Compiler module | Edges including repeats | Most distinct targets from one block | Successor reads |
| --- | ---: | ---: | ---: |
| `pcc.backend.self_backend_verify` | 12,169 | 55 | 13,315 |
| `pcc.ir.direct_indexed_kernel` | 16,222 | 44 | 17,104 |
| `pcc.backend.self_backend_precise_stackmaps` | 49,679 | 36 | 53,568 |
| `pcc.frontends.python.codegen.class_gen` | 73,343 | 162 | 77,495 |

Across 2,533 functions the verifier read 10,069 more IDs than one pass
over 151,413 edges. Check whether avoiding those reads justifies extra
storage on ordinary branches. Repeat with the application tier and
compare uninstrumented pcc0 and pcc1 separately on matched inputs.
Require identical output and diagnostics, zero fallback, paired timings
and peak process-tree RSS before adopting a change.

The remaining candidates ask how often
[dominator trees go unused](../../benchmarks/candidates/verifier-lazy-dominators.json),
whether [promotion and verification see identical graphs](../../benchmarks/candidates/indexed-cfg-reuse.json)
and which [instruction projections](../../benchmarks/candidates/indexed-instruction-projections.json)
still allocate. Check the [earlier packed verifier experiment](../investigations/pcc1-stage2-emit-throughput-and-memory.md#packed-verifier-cfgdominator-scratch-denied)
before changing containers. Its accessor costs exceeded its savings.

### Reduce generated code

Run the [two IR examples](../development-tools.md#refine-a-compiler-policy-over-several-rounds)
on macOS arm64. Both use the owned assembler and linker. The size objective
is the Mach-O `__TEXT,__text` section in bytes.

- **Slot promotion.** A change to PHI operand slack matters only when a
  slot crosses its cost threshold. Group equivalent changes, prefer the
  default where possible and leave all escape, dominance and rewrite
  checks intact. The [paired example](../../tests/python/test_pcc_optimization_plan.py)
  needs two improvements. The second function can change while the first
  keeps its winning policy.
- **Pass composition.** Start with the owned default text tier. Try
  simplifications, branch and PHI rewrites, dead code elimination and short
  combinations that expose dead work. Record actual changed steps. Run
  the whole winning sequence again from the source IR on every trial.
- **Equality saturation.** [Checked equality saturation](pcc-ir-optimization.md#checked-equality-saturation)
  searches for equivalent expressions and checks selected replacements
  independently ([#390](https://github.com/allstoalls/pcc/issues/390)).
  Its certificates apply to the specified operations. They do not establish
  equivalence for the other passes or a complete compiler build.

The text examples are isolated. Check the [actual pass policy](../development-tools.md#choosing-a-compiler-measurement)
first. Direct indexed bootstrap normally has the Python IR tier off.
For a self-host win, recover a real compiler decision, exercise its actual
consumer, and check the same program with the original and candidate
compilers. Changing the test program to make a pass apply proves nothing
about the consumer.

### Reduce work on the critical path

Use [two complete M2 captures](../development-tools.md#model-a-stage2-priority-order).
Only training data determines the order. For each trial, move one late
module up the queue while retaining the earlier winners. Check the final
order once on the held-out chain. Retain the reference if either run fails
to improve or the modeled peak of pending PIDX bytes increases.

On retained macOS arm64 self builds with 785 modules, ten workers, and the
default Python IR tier, eight allowed rounds produced five successive
improvements and then stopped. The sixth round found no improvement.

| Frozen worker costs | Task-number reference | Selected order | Lower bound |
| --- | ---: | ---: | ---: |
| Training `0a7cefc3c` | 760.628 s | 760.350 s | 760.323 s |
| Holdout `9743c2855` | 588.212 s | 587.908 s | 587.865 s |

The bound is the larger of total work divided by width (rounded up to
milliseconds) and the longest frontend plus backend chain. At most 0.347 s
separates the holdout reference from that bound. To remove seconds on this
input, examine the work itself. The model leaves out live reservation
changes, contention and process overhead. The reported times cover
the modeled worker window only. Production scheduling needs a live run.

## Cold self-build observations

On a macOS arm64 M2 Max, the self backend built both stages with the Python IR
tier off, six frontend jobs, six backend jobs, eight link jobs and no module or
object cache hits. The [two-stage measurement](../development-tools.md#measure-the-ordinary-self-build)
includes the executable checks. The first five observations missed the quiet
preflight. The sixth passed the preflight and the load check. These single
observations cannot establish the effect of a particular change.

| Local source | Public parent | Modules | Stage1 | Stage2 | Stage2 minus Stage1 |
| --- | --- | ---: | ---: | ---: | ---: |
| 03947f599 | 0781f9b12 | 1,352 | 689.740 s | 639.635 s | −50.105 s |
| ccdaeac14 | 375718f2e | 1,368 | 629.999 s | 665.376 s | +35.377 s |
| [8ca012e68](https://github.com/allstoalls/pcc/issues/392#issuecomment-8202550482) | 375718f2e | 1,368 | 886.656 s | 638.886 s | −247.770 s |
| [9ee30f1fc](https://github.com/allstoalls/pcc/issues/392#issuecomment-8203566654) | 375718f2e | 1,368 | 698.257 s | 658.256 s | −40.001 s |
| [03c316f61](https://github.com/allstoalls/pcc/issues/392#issuecomment-8204852004) | main at 03c316f61 | 1,371 | 617.552 s | 615.531 s | −2.021 s |
| [3a7ae0a7e](https://github.com/allstoalls/pcc/issues/392#issuecomment-8206156483) | main at 3a7ae0a7e | 1,371 | 594.807 s | 586.762 s | −8.045 s |

At 3a7ae0a7e the two compiler images matched byte for byte. Neither stage
recorded a fallback. Background CPU was 11.41% during Stage1 and 17.40%
during Stage2. The native link saved 52.691 s. Compilation outside the
link took 45.300 s longer and execution checks took 0.654 s less.
The compile trees peaked at 3.944 and 4.298 GB respectively. Stage1
peaked during code generation and Stage2 during the link. Check each
peak separately. Both stages still exceeded 500 s.

The first run left one native bytecode file in the source tree and failed
the final input check. The second honored the configured bytecode directory.
All 3,638 source files and the runtime matched after the build. Its two compiler
images were byte-identical, linked only to libSystem and had 25,428,227 IR
instructions each with zero fallback records. The compilation trees peaked
at 3,912,450,048 and 4,300,521,472 bytes.

In the second observation the coordinator spent 87.807 s linking Stage1
and 33.782 s linking Stage2. Subtracting that interval leaves 512.358 s
and 604.306 s. Generation cost 669.417 and 856.844 cumulative worker seconds.
The [worker comparison](../development-tools.md#select-frontend-workers-for-a-profile)
separates this from backend work. These sums include parallel work.
Neither stage reached 500 s and the native peak was higher.

At 8ca012e68 the unusually slow first stage dominates the difference.
At 9ee30f1fc the native compiler produced a retained index and packed
object in one worker per module. This cut launches from 2,736 to 1,368.
The compile tree reached 4.590 GB when six workers overlapped. A separate
link peak reached 4.257 GB. The split baseline, independent control and
candidate all reproduced both original artifacts for `class_gen` and
`layer1`. That comparison checked output only.

The public 03c316f61 build still uses separate native workers. The
Stage2 link saved 54.394 s against Stage1 in this observation. Compilation
outside the link cost 52.616 s more. Background CPU reached 25.95% in
Stage1 and 36.90% in Stage2. Both stages compiled the same 1,371 modules
with zero fallback and byte-identical images. The compile trees peaked
at 3.920 and 4.319 GB. The [user program measurement](../../benchmarks/python/README.md#use-the-compiler-from-a-measured-self-build)
reuses this compiler and runtime while keeping its results separate.

[Sampling the first cohort](https://github.com/allstoalls/pcc/issues/392#issuecomment-8199996921)
traced a repeated search for `yield` to three consumers. The host and native
replays reproduced each of the three original objects. Treat fewer
dependency scans, fewer input bytes and fewer queries as separate
hypotheses. Compare the same inputs with an independent second base build
before adopting a change. Then repeat the cold run.

## Techniques read in FTLC

[FTLC 0.6.3](../../projects/ftlc-0.6.3/PCC-README.md) compiles C and C++ far
faster than GCC and Clang. Its published ratios run its own threads against
one thread of the others, and it compiles a whole program at once from its
own library. The techniques below are in its source and need neither. Each
row names where PCC stands and the [candidate record](../../benchmarks/candidates)
that carries the measurement.

| FTLC | Source | PCC today | Record |
| --- | --- | --- | --- |
| One process compiles everything. Threads start once and a work estimate for each loop decides how many run | [`parallel.h`](../../projects/ftlc-0.6.3/src/support/parallel.h), [`support.cpp`](../../projects/ftlc-0.6.3/src/support/support.cpp) | A process for each module, two in Stage2. Workers that are copies of one prepared process exist for the CPython host and for native Linux, and stay off under the memory guard of a bootstrap | `worker-process-floor` |
| The library is lexed ahead into an image. A name the parser misses loads its declarations | [`libimage.cpp`](../../projects/ftlc-0.6.3/src/front/libimage.cpp) | Each worker decodes the exports its module sees. From 32 workers on they share one decoded table | `smaller-export-view-input` |
| A fact from one scan skips a pass. A switch runs every skipped pass and fails if it changes anything. A checked build fails a pass that changed code and reported none | [`pipeline.cpp`](../../projects/ftlc-0.6.3/src/ir/pipeline.cpp) | A mask of necessary opcodes skips four rare peephole windows | `checked-pass-gates` |
| Machine code of library functions is stored under a hash of their IR, and identical functions are compiled once | [`codegen.cpp`](../../projects/ftlc-0.6.3/src/arch/x64/codegen.cpp), [`pipeline.cpp`](../../projects/ftlc-0.6.3/src/ir/pipeline.cpp) | Measured on 60 Stage1 objects: 0.03% of the text repeats with its targets | `identical-function-bodies-once` |
| No text, object file or link between the phases | [`main.cpp`](../../projects/ftlc-0.6.3/src/driver/main.cpp) | Stage2 writes the IR of a module for a second process to decode | `packed-native-worker` |
| The process leaves with `_exit` once the output is written | [`main.cpp`](../../projects/ftlc-0.6.3/src/driver/main.cpp) | A worker started under the guard ends as any program does, which costs 8 to 11 ms under CPython. A copied worker already leaves with `_exit` | `worker-exit-without-teardown` |
| Scratch containers belong to the thread and return to it. A generation stamp replaces clearing | [`common.h`](../../projects/ftlc-0.6.3/src/support/common.h) | Decided for each pass from its profile | none |

Every shortcut in FTLC has a switch that does the full work and compares:
`FTLC_VERIFY_MEMO` for skipped passes and memos, `FTLC_DEMAND_ALL` for the
library image, `FTLC_RTMEMO_VERIFY` and `FTLC_CACHE_VERIFY` for stored code.
Its three-stage self build compares the last two stages byte for byte. A
shortcut taken into PCC brings its switch with it, and the switch runs in a test.

### One stage under CPython

`python -m scripts.pcc_tune stages --log FILE` reads the worker log of one
stage. At 8d69ad995 on a 16 GiB M1 Pro under a 4 GiB tree cap, Stage1
compiled 1,452 modules in 1,452 worker processes, which ran 2,557 s within
492 s. 30 workers were stopped for memory and started again. Stage2 did not
run: the Stage1 link asked for a budget of 5.74 GB and the cap left 3.76 GB.
This is one busy observation and shows where the time is, not a gain.

| Part of the time the workers ran | Seconds | Share |
| --- | ---: | ---: |
| `frontend_generate` | 763.8 | 29.9% |
| Outside every timed phase | 633.4 | 24.8% |
| `function_emit_inclusive` | 448.1 | 17.5% |
| `backend_finalize`, 368.0 s of it in the peephole passes and their publication | 414.9 | 16.2% |
| `prepare_verify` | 115.9 | 4.5% |
| `export_view` | 58.1 | 2.3% |
| `prepare_layout` | 48.7 | 1.9% |

A worker spends 436 ms on average outside the phases. The tenth percentile
is 248 ms: what a process pays to start the interpreter, import the compiler
and end, however small its module. That floor is 360 s, 14.1% of the time
the workers ran. Half of the processes ran under one second, and those spent
47% of it outside the phases.

Three of these workers were replayed alone at d6c87f74f from their captured
inputs, five times as Stage1 starts them and five times leaving with `_exit`
once the exit handlers had run. Both ways wrote the same objects. A worker
imports 557 modules before it ends, which `-X importtime` puts at 194 ms.
The 304 modules of its entry take 113 ms from bytecode when timed alone.
Its first report comes 205 to 322 ms after its start. What follows its last
report takes 10 to 17 ms, and 2 to 6 ms with `_exit`. The floor is the
imports. The end of the interpreter is half a percent of the time a worker
runs, so `worker-exit-without-teardown` is closed for the CPython host.

## What would establish self-improvement

For code generation, rotate the base, a byte-identical independent build
and the candidate on a retained Stage2 worker. Require its original PIDX
and packed object, zero fallback, the original semantic checks and a
rejection case. For [controlled trials](../development-tools.md#compare-and-replay-performance-trials)
replay the first 1, 4 and 16 training modules and 16 disjoint holdout
modules. Recompute the selection from the original worker logs and the
four trial reports. Both large sets must show a
[resolved gain](../performance-workflow.md#what-a-number-of-pairs-can-show). A measured regression in
time, CPU, instructions or peak process-tree RSS at any size keeps the
incumbent. The largest individual process is diagnostic. Combining two
workers can increase that peak even when the whole stage uses less memory.
Use fresh measurements under `tree-rss-v1` for every size and the holdout.
The integer search never consumes raw elapsed times.

For a speed claim, follow the [controlled measurement protocol](../performance-workflow.md).
Compare a candidate with a baseline and its independently built control.
Inspect noise and regressions before selecting. A local win still needs
the [whole cold check](../development-tools.md#compare-and-replay-performance-trials).
At the M2 Max target require Stage2 ≤ Stage1 ≤ 500 s including execution
checks and Stage2 peak tree RSS ≤ Stage1. Track byte identity, Stage3 and
four-platform qualification [separately](../status.md#release-candidate).

The eventual test is whether the improved compiler can produce and
validate another improvement on a fresh workload without hand-selecting
the next change. Keep reports with the experiment. Update the milestone
table and [tracking issue](https://github.com/allstoalls/pcc/issues/392)
when the supported boundary changes.
