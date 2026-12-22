# Request handler comparison with asyncio

[The native handler](../../benchmarks/handler/native_stats.py) and its
[CPython counterpart](../../benchmarks/handler/asyncio_stats.py) each start two
child tasks per request, yield once in each child, join both and check the
encoded JSON response. This measures in-process work. For socket throughput
see the separate [HTTP comparison with aiohttp](https://github.com/allstoalls/pcc-gateway/blob/e232f0898fd992973ae1e9dd696b2c6c03dac914/benchmarks/web-frameworks.md).

On an Apple M2 Max (12 cores, 96 GiB, macOS 27.2.1 arm64), four independent
pcc processes outperformed four CPython 3.15.0 asyncio processes in all
10 pairs. One process with four carrier threads still trailed asyncio.

| pcc configuration | asyncio processes | Median requests/s, pcc vs asyncio, run 1 | Run 2 | Paired pcc/asyncio ratios, runs 1 and 2 |
| --- | ---: | ---: | ---: | ---: |
| 1 process, 1 carrier | 1 | 90,370 vs 93,023 | 90,979 vs 91,393 | 0.979×, 0.992× |
| 4 processes, 1 carrier each | 4 | 341,598 vs 297,138 | 343,801 vs 298,877 | 1.145×, 1.148× |
| 1 process, 4 carriers | 4 | 246,496 vs 297,138 | 255,656 vs 298,877 | 0.834×, 0.854× |

The last column gives the median of five within-pair ratios per run.
The highest measured background CPU was 18.82% in
[run 1](handler-2026-12-15/run-1.json) and 19.76% in
[run 2](handler-2026-12-15/run-2.json). Both used the same
native binary built by host pcc0 with the self backend.

To repeat this measurement, use a quiet machine with Git and uv. Start in
a clean checkout of [the measured pcc revision](https://github.com/allstoalls/pcc/commit/d4a71c45dfb5127e43c03c85980ee7411e38d743).
The build uses the pinned gateway sources for structured concurrency.

```sh
export PCC_PERF_HOME="$(mktemp -d)"
git clone --quiet https://github.com/allstoalls/pcc-gateway.git "$PCC_PERF_HOME/gateway"
git -C "$PCC_PERF_HOME/gateway" checkout --quiet e232f0898fd992973ae1e9dd696b2c6c03dac914
export PCC_GATEWAY_PACKAGE="$PCC_PERF_HOME/gateway/pcc_gateway"
uv run --locked python scripts/pcc_perf.py arm local
for run in 1 2
do
    uv run --locked python scripts/pcc_perf.py topology local --rounds 1500 --pairs 5 \
        --max-background-percent 20 > "$PCC_PERF_HOME/run-$run.json"
done
echo "$PCC_PERF_HOME"
```

Each timed sample processes 150,000 requests in batches of 100 after
two warm-up batches. Four processes split the batch evenly. Four carriers
run in one process and share the same heap. Each CPython process has its
own asyncio loop. The order reverses between pairs.

Check `diagnostic_only` in both files before comparing results. The tool
estimates background CPU from system counters minus driver and worker CPU
time. It checks one second before launch and the average across each run.
A missing reading or a window above 20% of total host capacity flags the
entire series. Keep the files and rerun when the machine is quieter.
Compare the paired ratios and wins in `comparisons` across both runs.
Absolute requests per second depend on the machine.

For a source change, use the [controlled trials](../development-tools.md#compare-and-replay-performance-trials)
to compare a candidate, two independently built copies of the baseline
and asyncio. The driver waits for low background CPU, checks every arm
and saves enough data to repeat the experiment or audit the choice offline.
