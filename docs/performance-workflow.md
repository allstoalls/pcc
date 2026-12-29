# Performance workflow

Use this for compiler and runtime performance changes. The
[standing decisions](../AGENTS.md#standing-decisions) say which session measures.
The [development tools](development-tools.md#compare-and-replay-performance-trials)
show the commands.
For [M1–M7 compiler self-optimization](design/pcc-self-optimization.md),
use size and scheduling experiments to choose a hypothesis. Check the
actual consumer and measure it before claiming a performance change.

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
  [pcc_perf.py](../scripts/pcc_perf.py).
- Estimate the gain on the target workload (owner share × removable fraction) before implementing. Skip
  candidates below host noise (typically 3%), combine related changes or stop when the profile is flat.
  Microbenchmark uncertain mechanisms first.
- Compare sealed same-input arms with at least five alternating pairs and an unchanged control
  (`--control-arm`, a second base build). Report medians, pair wins and control noise. Claim a gain or loss
  only outside the noise floor. A difference within a floor of 5% or more is inconclusive. Revert a merged
  candidate with no gain unless it independently improves correctness or simplicity. Use `table` to compare
  matching one- and four-worker asyncio baselines. Four workers slower than one is a defect.
  [Collector stopping rules](status.md#collector-measurement-rules)
- Extend the existing tools for new findings. Add hot primitives with their CPython sum to
  `tests/python/test_pcc_perf.py`, shared words to `scripts/pcc_hot_layout.py`, and new measurement commands
  with tests. Fix slow measurement steps in the tool.
