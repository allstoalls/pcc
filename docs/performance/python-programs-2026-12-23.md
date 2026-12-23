# Python programs compared with CPython, 2026-12-23

Eight small programs compiled by pcc0 and run by CPython 3.15.0. Both sides
printed the same output in every run.

| Program | What it does | pcc CPU | CPython CPU | CPU ratio | pcc wall | CPython wall | Wall ratio |
|---|---|---:|---:|---:|---:|---:|---:|
| `startup` | Print one line and exit | 0.005 s | 0.024 s | 0.22 | 0.010 s | 0.034 s | 0.29 |
| `typed_loop` | 20 million steps of annotated integer arithmetic | 0.650 s | 1.864 s | 0.35 | 0.844 s | 2.680 s | 0.31 |
| `floats` | 20 million steps of annotated float arithmetic | 0.542 s | 1.341 s | 0.40 | 0.851 s | 2.302 s | 0.37 |
| `function_calls` | 30 million recursive calls with annotated integers | 0.861 s | 0.763 s | 1.13 | 1.246 s | 1.074 s | 1.16 |
| `dict_heavy` | 8 million insertions with string keys | 1.658 s | 1.086 s | 1.53 | 3.265 s | 1.707 s | 1.91 |
| `closure_heavy` | 20 million calls of closures from a list | 2.431 s | 1.327 s | 1.83 | 2.560 s | 1.400 s | 1.83 |
| `strings` | Format, split, sort and join text | 1.440 s | 0.656 s | 2.19 | 2.617 s | 1.098 s | 2.38 |
| `objects` | Build and drop linked lists of 5 million objects | 4.980 s | 1.409 s | 3.53 | 5.079 s | 1.482 s | 3.43 |

A ratio below 1 means that pcc was faster. Each number is the median of five
runs. The two programs of a pair alternated, after one discarded pair. CPU time
is user plus system time of the process, startup included.

- Machine: Apple M2 Max, 12 cores, macOS 27.2.1 arm64.
- CPython: the standard build with the GIL and without the JIT enabled, installed
  by uv.
- pcc: the default runtime, threaded with atomic reference counts.
- Load: the run held the repository's performance lock, but other builds were
  active. The load average was between 26 and 91, and lowest for `objects` and
  `closure_heavy`. The wall times of the other six are longer than on an idle
  machine, so compare the CPU ratios.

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

The same programs were measured earlier that day at `99a52827c`, before calls,
short strings and binary operations became faster. The CPU ratio was 1.74 for
`dict_heavy`, 2.57 for `strings`, 3.99 for `objects` and 5.44 for
`closure_heavy`. The two measurements did not alternate, so small differences
between them mean little.

An alternating comparison of the two compilers followed: `5e0166d8c`, before
the change, against `932580023`, after it. Each program ran five pairs, on a
machine that was also busy with other builds.

| Program | Instructions | CPU time | Pairs that agree |
|---|---:|---:|---:|
| `closure_heavy` | -62.8% | -64.4% | 5 of 5 |
| `strings` | -15.6% | -15.6% | 5 of 5 |
| `dict_heavy` | -11.2% | -8.5% | 5 of 5 |
| `objects` | -7.0% | -7.6% | 5 of 5 |

`startup`, `typed_loop`, `floats` and `function_calls` stayed within the noise,
which a second build of the older compiler measured. Of the runtime primitives,
a call of a function held in a variable became 4.4 times as fast. Opening and
closing a virtual-thread scope measured 7% slower in every pair; that machine
was too busy to tell whether it is real. The server comparison was inconclusive
for the same reason.

The [June 2026 comparison](pcc1-vs-cpython.md) used an older, single-threaded
runtime. Its dictionary and closure programs ran for 0.02 to 0.04 seconds on
CPython, so they mostly compared startup time. Do not compare its ratios with
the ones above.
