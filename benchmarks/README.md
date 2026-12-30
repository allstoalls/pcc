# PCC benchmarks

Start with [individual Python features](python/README.md). Each case
checks the same Python result on CPython and on programs built with the
self backend by pcc0 and pcc1. Compile time, process time and time per
operation are separate measurements.

| Question | Entry point |
| --- | --- |
| Which operations have a case? | `uv run --frozen python -m benchmarks.python.feature_costs --inventory` |
| Which syntax forms occur in workload source? | `uv run --frozen python -m benchmarks.python.feature_costs --syntax` |
| Which features cost the most? | [Case groups](python/features/) and [feature_costs](python/feature_costs.py) |
| Does a change improve a feature beyond normal variation? | [Paired trials](python/feature_trials.py) |
| Does a C extension really load and run? | [Extension probes](python/capi_features.py) |
| Did an ordinary program get slower? | [Instruction check](../docs/development-tools.md#check-ordinary-programs-for-a-slowdown) against the [accepted baseline](baselines/) |
| Was this idea tried before? | [Candidate records](candidates/), searched with [pcc_candidates](../scripts/pcc_candidates.py) |
| How long does a user program take to compile and run? | [User program comparison](bench_pcc_user.py) |
| Where does bootstrap spend its time? | [Stage comparison](../scripts/pcc_optimization_opportunities.py) |
| How does the runtime behave under load? | [Primitive and service workloads](../scripts/pcc_perf.py) |

Use the [shared measurement guard](../docs/validation-workflow.md#heavy-builds-timing-and-bootstrap)
and keep raw traces in the run directory. The
[performance workflow](../docs/performance-workflow.md) explains when
a difference is large enough to report. A failing checksum is a correctness
failure and cannot supply a speed result.
