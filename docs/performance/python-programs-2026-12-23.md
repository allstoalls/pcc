# Python programs compared with CPython, 2026-12-23

Eight small programs compiled by pcc0 and run by CPython 3.15.0. Both sides
printed the same output in every run. pcc was measured twice: all eight programs
at `99a52827c`, then the four slowest again after calls, instance disposal and
strings became faster.

## Current ratios

| Program | pcc CPU before | pcc CPU after | CPython CPU | CPU ratio |
|---|---:|---:|---:|---:|
| `dict_heavy` | 1.96 s | 1.75 s | 1.123 s | about 1.6 |
| `closure_heavy` | 8.23 s | 2.74 s | 1.486 s | about 1.8 |
| `strings` | 1.78 s | 1.42 s | 0.669 s | about 2.1 |
| `objects` | 7.02 s | 4.68 s | 1.669 s | about 2.8 |

These ratios are approximate. The pcc times are medians of two or three runs
that alternated with the build before each step of the change. The time for
`dict_heavy` comes from the step before the last one. The CPython times come
from the first measurement below, so the two sides of a ratio did not
alternate. The machine was busy with other builds, and the runs did not hold
the performance lock.

`startup` gave 0.19 when repeated. The three number programs were not measured
again.

## First measurement

| Program | What it does | pcc CPU | CPython CPU | CPU ratio | pcc wall | CPython wall | Wall ratio |
|---|---|---:|---:|---:|---:|---:|---:|
| `startup` | Print one line and exit | 0.004 s | 0.022 s | 0.18 | 0.009 s | 0.031 s | 0.28 |
| `typed_loop` | 20 million steps of annotated integer arithmetic | 0.685 s | 1.962 s | 0.35 | 0.809 s | 2.259 s | 0.36 |
| `floats` | 20 million steps of annotated float arithmetic | 0.564 s | 1.353 s | 0.42 | 1.053 s | 2.905 s | 0.36 |
| `function_calls` | 30 million recursive calls with annotated integers | 0.918 s | 0.805 s | 1.14 | 1.017 s | 0.907 s | 1.12 |
| `dict_heavy` | 8 million insertions with string keys | 1.957 s | 1.123 s | 1.74 | 3.289 s | 1.756 s | 1.87 |
| `strings` | Format, split, sort and join text | 1.719 s | 0.669 s | 2.57 | 2.313 s | 1.009 s | 2.29 |
| `objects` | Build and drop linked lists of 5 million objects | 6.660 s | 1.669 s | 3.99 | 12.303 s | 2.925 s | 4.21 |
| `closure_heavy` | 20 million calls of closures from a list | 8.089 s | 1.486 s | 5.44 | 15.800 s | 2.681 s | 5.89 |

A ratio below 1 means that pcc was faster. Each number in this table is the
median of five runs. The two programs of a pair alternated, after one discarded
pair. CPU time is user plus system time of the process, startup included.

- Machine: Apple M2 Max, 12 cores, macOS 27.2.1 arm64.
- CPython: the standard build with the GIL and without the JIT enabled, installed
  by uv.
- pcc: the default runtime, threaded with atomic reference counts.
- Load: the run held the repository's performance lock, but other builds were
  active and the load average was between 38 and 86. Wall times are therefore
  longer than on an idle machine. The CPU and wall ratios agree.

These programs each stress one thing. They do not predict the speed of an
application, and nothing here was measured on Linux or with pcc1.

## Reproduce

From the source checkout, on Python 3.15.0:

```bash
uv run python benchmarks/bench_runner.py --runs 5 --build-dir build/bench \
  startup typed_loop floats function_calls dict_heavy strings objects closure_heavy
```

The programs are in [`benchmarks/python/scenarios`](../../benchmarks/python/scenarios).

## Earlier results

The [June 2026 comparison](pcc1-vs-cpython.md) used an older, single-threaded
runtime. Its dictionary and closure programs ran for 0.02 to 0.04 seconds on
CPython, so they mostly compared startup time. Do not compare its ratios with
the ones above.
