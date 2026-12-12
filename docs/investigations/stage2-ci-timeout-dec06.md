# Stage2 CI timeout (December 6)

The supported bootstrap path now reaches native frontend and PCO scheduling;
the missing root wiring in allstoalls/pcc#200 is not the current termination
reason. Nevertheless the producer used to check its deferred roots only after
the metadata/export work, so a malformed direct invocation could still waste
that work before refusing. Validate native worker, output, runtime and artifact
roots before export; identify missing roots and reject a nonexistent runtime
archive. The regular plan's singleton ownership and native link remain intact.

CI #700: all platforms exported Stage1, no Stage2 completed. macOS Stage2's
inner sampler reached its 600-second local default while the exact CI owner
had an outer 1800-second integration budget. This is an inconsistent cutoff.
For the exact bootstrap owner only, use 1740 seconds for the nested sampler
with 60 seconds for cleanup. The outer 1800-second shared envelope,
8-GiB local sampler memory cap, ordinary local 600-second timeout, and
Stage3 byte-identical fixed-point acceptance are unchanged. This is a
harness correction, not a speedup or permission for additional CI runs.

The six-worker local controlled baseline is cold Stage1 770.829 s at
2,722,222,080 bytes peak tree RSS. Native Stage2 with the exact same compiler
binary and input halted at 1800.306 s, peak 3,395,698,688 bytes, with 65/766
frontend and 31/766 backend completions and no link. Effective pool width
averaged 3.64, maximum 5. A longer cutoff alone cannot demonstrate Stage2
parity. The earlier 3434-second source-byte prediction from the retained
frontend results is only an indicative frontend completion extrapolation;
it does not establish backend or link completion.

The historical preflight issue is already addressed by
`select_tree_memory_budget`: automatic budgets derive from observed
reclaimable memory, disk reserve, and swap-pressure margin while explicit
or inherited caps remain authoritative. The historical oversized 389-PCO
replay is not the same inventory as the current full 766-module chain;
no link-memory fix is proven by these corrections.

Open acceptance: completed native Stage2 under matched resources/time
measurement, Stage2 wall and RSS no greater than Stage1, and Stage3 raw-byte
fixed point. No outer guard, performance acceptance, memory admission, or coverage is
relaxed to classify a timeout as success.

## Complete Linux fixed-point diagnostic, December 6 UTC

The frozen compiler source corresponds to master `27895d25c3e46322fb20c4ffae19719fac7d6a22`
(tree `6c1b0763ed90e8d4d72204395226d9f7623e53b6`), before subsequent peer
changes. The later local test/script changes did not change PCC source bytes
from the Stage1 build. The Linux host Stage1 used the explicit preloaded
host codegen pool (six-worker ceiling); the native Stage2 and Stage3 used
the existing deferred frontend/PCO plan and the same 6 GiB hard process-tree
cap. Stage2 and Stage3 had an explicit 7200-second diagnostic deadline,
not the CI 1800-second integration acceptance. GC telemetry was enabled;
this is a correctness/attribution receipt, not a paired performance A/B.

| Stage | Guard wall seconds | Peak tree RSS bytes | Return |
| --- | ---: | ---: | ---: |
| Stage1 | 786.704261 | 2657099776 | 0 |
| Stage2 | 4693.156632 | 3421499392 | 0 |
| Stage3 | 4851.156528 | 3203473408 | 0 |

Both native stages completed 766 distinct frontend and 766 distinct
backend objects, with successful executable publish barriers. Stage3
`bootstrap.py` returned 0 after its raw-byte fixed-point comparison.
An independent `cmp` also returned 0. Both executables are 356368276 bytes
and have SHA256
`1c5ef645b14aa5a5b331c45e4520ff01c0748e2db31251e7434e82fd25d9fcaf`.
Each of the 766 Stage3 PIDX and 766 Stage3 PCO files matched its exact
Stage2 counterpart in size and SHA256. The runtime archive SHA256 was
`1356174b1a6334e5194c403404acbd43cef9b53310f56d11270bea4f9a23fb0c`.
No dynamic section was present in the Linux executable.

The Stage1 guard interval decomposes into 94.442 s preparation,
645.470 s worker pool, and 46.793 s final link/terminal tail (45.390 s
profiled link). Equal-active-worker weighting within the pool attributes
169.224 s to frontend, 303.829 s to backend emission, 56.309 s to assembly
and object publication, 116.073 s unclassified, and 0.035 s idle. These
are descriptive allocations of a measured wall interval, not isolated CPU
sums or proven causal speedup estimates. Standalone IR time is not known.

The complete Stage2 guard interval is 286.120 s preparation, 3745.888 s
chained worker pool, and 661.149 s link/terminal tail. Within the measured
pool, equal-active-worker attribution gives 1580.486 s frontend,
2162.649 s PCO/backend including assembly, and 2.752 s idle. Actual
parallelism averaged 4.958 and reached six. The final backend-only tail
after the last frontend retired was 1052.350 s. The longest backend tasks
were type_infer (197.08 s), c_codegen (176.25 s), class_gen (174.88 s)
and the x64 backend (151.78 s); the final retirement was a tiny module,
not a single giant task. Backend emission and assembly have not yet been
independently measured on the native deferred route.

All 766 matched frontend modules spent 678.495 host worker seconds versus
4790.270 native worker seconds in frontend generation. The native counters
recorded 1634025087 allocations, 21459927 emitted IR instructions and
354.871 seconds of recorded STW across these workers. Allocation counts
are not allocation-site or CPU-cost attribution; STW is not total GC/RC
cost. The exact 766 ELF PCO inputs total 808998512 bytes and contain
716317 symbols and 17183980 relocations.

The complete baseline establishes raw fixed-point correctness only for the
frozen source and Linux x86-64. It does not establish the current peer
master's fixed point, four-platform CI, the 300 s Stage1 goal, or Stage2
time/RSS parity. The production CI deadline and memory limits are unchanged.
The candidate acceptance remains complete guarded stage wall time, exact
output/semantic gates and measured memory, not a single module benchmark.
