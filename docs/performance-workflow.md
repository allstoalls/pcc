# Performance workflow

This is the [PCC Tune](design/pcc-self-optimization.md) workflow for
compiler and runtime performance changes. The
[standing decisions](../AGENTS.md#standing-decisions) say which session measures.
The [development tools](development-tools.md#compare-and-replay-performance-trials)
show the commands.
Start with a [real workload and a reference](design/pcc-self-optimization.md#find-the-next-bottleneck).
Use size and scheduling experiments to choose a hypothesis. Check the
actual consumer and measure it before claiming a performance change.

When the Python queue is empty, [start a survey](development-tools.md#find-and-revisit-python-bottlenecks).
After each decision, advance the same campaign on the updated main branch.
Check the first and previous observations, look into regression alerts and
select the head of the queue. An operation that was improved and is still slow
stays in it. Confirm cumulative gains on sealed programs.
A framework change, profiling run or wait for the host counts as no optimization round.

PCC Tune's default acceptance threshold for Python feature trials is a
**10% reduction in median elapsed time** on the declared target at the
largest size. An exact 10% qualifies. Require a [resolved gain](#what-a-number-of-pairs-can-show)
and no confirmed loss on any measured operation or size.
Use [verify](development-tools.md#find-and-revisit-python-bottlenecks)
to replay the evidence. Correctness and host-load checks still apply.

## What a number of pairs can show

[One rule](../scripts/paired_verdict.py) decides every paired comparison.
A change counts when it lies outside the noise floor and enough pairs agree.

- The floor is the largest change that the pairs of the unchanged control
  still allow. Five pairs use the worst one. The chance that this misses the
  control's true shift is 1/32 on each side. More pairs keep that risk and
  read the interval from further inside the sorted pairs, so the floor narrows.
- Four of five pairs have to agree, 7 of 10, 13 of 20 or 24 of 40. Each is as
  unlikely by luck as four of five.

In a simulation where each launch varies by 2%, a true gain of 5% is found
in 62% of the trials with five pairs, 93% with ten and nearly all with twenty.
Unchanged code is called faster in less than 1% of them at any number of pairs.
Until January 2027 the floor was the worst pair of the whole series and four
fifths had to agree. That found the same gain in 45% of the trials with ten
pairs and 6% with forty. If a change is smaller than the floor, measure more
pairs. A new report names its rule in `verdict_policy`. A report without the
name is replayed by the old one, which decides the same at five pairs.

A group of 29 operations at three sizes makes 87 comparisons. By luck alone
about every second harmless change shows a loss somewhere. A suspected loss
blocks the change until [fresh pairs](development-tools.md#find-and-revisit-python-bottlenecks)
have looked at it again.

## Decide whether an idea is worth an experiment

Before you write the change, estimate the most it can save. That ceiling is
the share of the workload that the changed code costs, times the part of that
cost the change removes. Put both into the [candidate record](development-tools.md#record-a-performance-idea)
with a link to the profile. No controlled trial starts without them.

| What is measured | Smallest gain that counts | Used by |
| --- | ---: | --- |
| Time of one operation or one algorithm alone | 10% | Python feature trials, the register scan study |
| Time of a whole program, worker or build | 3% | Every other controlled trial, as the ceiling its idea needs |
| Retired instructions of whole programs | 1% | Policy evolution, the [instruction check](development-tools.md#check-ordinary-programs-for-a-slowdown) |

[One table](../scripts/worthwhile.py) holds these numbers. A count of instructions
resolves a change of a few hundredths of a percent, and enough pairs resolve almost
anything. A resolved gain below its line is recorded and not adopted.
An idea whose ceiling lies below the line is combined with related work, or closed
with the condition that would make it larger. The evolving experiments measure
their own ceiling first and stop before the first round, or before the first blind
input, when it is too low.

## Decide whether to measure

- Start with the smallest case that can contradict the proposed mechanism.
  Declare the expected direction and check the count before waiting for idle.
  Return a reversed mechanism for investigation. Keep the idea open.
- For a set of slow features, combine disjoint sample weights across workloads.
  Rank shared costs before choosing a fix. If a path accounts for fraction
  `f` of PCC time at a PCC/CPython ratio of `r`, removing it completely
  would leave `r * (1 - f)`. Choose a broader change if that limit is too small.
- On the shared development Mac, use daytime for implementation and correctness.
  Coordinate the early-morning timing window with the other sessions so they
  pause heavy work. A trial takes the performance lock for each group of launches and
  never while it waits for a quiet host. A daytime trial cannot block a build. Check each new pair. Stop for a clear reversal or an
  unreachable win count. A load failure affects every candidate on the host.
  Pause the queue on an admission timeout or repeated load exclusion. Stop
  preparing new candidates, identify competing work and resume the same
  frozen experiment in a quiet window. Do not spend another candidate's
  wait budget on the same host condition. See the
  [stop receipts](development-tools.md#compare-and-replay-performance-trials).

## Keep what was learned and what was gained

Agents change from one session to the next. The repository has to remember for them.

- **Before you start an idea**, search the [candidate records](../benchmarks/candidates) by word and by path:
  `uv run --frozen python -m scripts.pcc_candidates find WORDS`. A rejected idea names the condition that reopens
  it. Leave it alone until that condition holds.
- **Before starting another candidate**, finish the current measurement and
  integrate a qualifying result. A blocked host suspends the performance
  queue across sessions. A correctness failure or a failed hypothesis is
  specific to the candidate. Record that result before moving on.
- **After every measurement**, add the attempt to the candidate's file, also when it was inconclusive or the host
  was too busy. Close the candidate as `adopted` or `rejected`, or write its next step. The
  [field guide](development-tools.md#record-a-performance-idea) has an example.
- **Before a change to the Python frontend, the IR, the backend or the runtime reaches `main`**, the session that
  integrates it runs the [instruction check](development-tools.md#check-ordinary-programs-for-a-slowdown). It takes
  about a minute and needs neither a quiet machine nor the performance lock. Fix a reported regression, or accept
  it with a written reason. Accept a gain in the same commit, so that later work cannot lose it again.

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
- For compiler trials, judge memory by the sampled peak of the entire stage
  process tree (`tree_rss_bytes`). Keep `max_rss_bytes` in the report for
  diagnosis only. A serial probe without tree samples cannot establish a
  memory result. Confirm it on the complete guarded stage. Keep the hard
  process-tree cap in force. Remeasure any compiler trial from before the
  `tree-rss-v1` policy before using it for selection.

## Runtime performance: measure with `scripts/pcc_perf.py`, and keep it current

- Use sealed arms under `PCC_PERF_HOME`. Require CPython parity for every primitive. Start with `prim` to
  localize time, allocations and scalability. For commands and output interpretation see
  [pcc_perf.py](../scripts/pcc_perf.py).
- Estimate the [ceiling](#decide-whether-an-idea-is-worth-an-experiment) on the target workload before
  implementing. Skip candidates below 3%, combine related changes or stop when the profile is flat.
  Microbenchmark uncertain mechanisms first.
- Compare sealed same-input arms with at least five alternating pairs and an unchanged control
  (`--control-arm`, a second base build). Report medians, pair wins and control noise. Claim a gain or loss
  only when it is [resolved](#what-a-number-of-pairs-can-show). A difference within a floor of 5% or more is
  inconclusive. Take more pairs when the floor is wider than the change. Revert a merged
  candidate with no gain unless it independently improves correctness or simplicity. Use `table` to compare
  matching one- and four-worker asyncio baselines. Four workers slower than one is a defect.
  [Collector stopping rules](status.md#collector-measurement-rules)
- Extend the existing tools for new findings. Add hot primitives with their CPython sum to
  `tests/python/test_pcc_perf.py`, shared words to `scripts/pcc_hot_layout.py`, and new measurement commands
  with tests. Fix slow measurement steps in the tool.
