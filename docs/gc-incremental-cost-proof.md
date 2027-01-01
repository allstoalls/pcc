# GC0 incremental work, generation cost and soft pause budget

## What this establishes

The source-bound ledger in `pcc/proof/gc_incremental_cost.py` and
`extract_gc_incremental_cost.py` distinguishes structural work, the actual
pacer counter, elapsed stopped-world time and a mutator's observed gate delay.
It checks the actual loop constants, cursor progression, sampled deadline
locations, bounded retry fuel and generation log limits. It is **not** a claim
that every execution is linear in the number of live edges or that a configured
slice duration is a hard real-time bound. The underlying valid object/slot
geometry, atomic linearization, existing graph/ownership invariants and
platform stop/lock contracts are premises. Arbitrary third-party C traversal
and finalizer termination, OS scheduling and complete end-to-end concurrent
heap refinement are not established by this cost ledger.

The associated correctness work includes the all-depth release of borrowed
world/table locks, the last counted owner FIFO, dynamic finalizer retry and
conservative retention, the incremental release stack, and the direct table
caller census. A proof that a specific cost boundary is conditional is not a
proof of an unconditionally bounded wall-clock pause.

## 1. Structural work of a full incremental cycle

Use separate quantities:

- `N`: distinct nodes admitted into the full view; `A`: actual allocator
  cell/index positions examined, counting abandoned prefixes after rehash
  restarts. `F`: addresses returned by all build batches, including repeated
  addresses; `B`: number of those batches.
- `P_s,P_m,P_g`: actual physical slot positions examined by subtract, mark,
  and group. A dict's deleted entries and set capacity positions still cost
  work; an edge count alone does not measure this cost. `R`: runtime root
  scan work, including work outside the ordinary bounded slot walker.
- `G`: grouping edges processed; `H`: lookup/probe and CAS retry work.
  `X`: non-resumable traversal / user callback / allocator and lock cost,
  which cannot be inferred from the number of nodes.

The ordinary slot walker advances an ordinal and examined count together.
It visits at most **128 physical positions** per call. For a stable layout,
an unfinished call consumes 128 positions, and at most one terminal call is
needed per object in each pass (including an empty object). The checked
recursive trace proves completion and conservation; if `S` is the number of
ordinary scan calls over a pass, `N_f` the number of final calls, and `P`
the positions examined, then

    128 * (S - N_f) <= P ; N_f <= N.

The build slice returns at most 64 addresses. The allocator's outer slot
increment follows the inner cell loop, so the bounded number of examined
positions is **513**, not 512. Rehash starts a new census prefix: work is
charged to `A`, not just the final table size. Strictly doubled table
capacities have a geometric sum strictly below twice the last capacity
(for a positive initial capacity); concurrent cell churn is additional.

For a successful stable (not discarded) cycle the metered counter is

    F + 8*B + U_subtract + U_mark + U_group + U_sweep + U_pack.

It charges loop units, not all slots. From the source roster and one-time
gray/ring publication contracts, the corresponding conservative bound is

    A + 8*B + 7*N + partial_sub + partial_mark + partial_group
      + extra_mark_checks + pack_block_transitions.

The proof also bounds partial calls by physical positions and verifies that
repeated attempts to reach an already-marked node do not publish another
gray node. Under a stable heap, the ordinary scan and roster work is therefore
linear in the charged physical inventory, not necessarily the number of
logical edges alone. Include the real lookup cost and root scan cost.

The group forest uses path halving, but **not union by rank or size**. Each
root traversal is bounded by its actual parent depth, at most `N` under the
forest invariant. Two finds per grouping edge give a conservative
`2*G*N` parent-iteration bound. It would be incorrect to claim an inverse
Ackermann bound for the existing source without a stronger algorithmic
argument. A conditional count of actual parent hops is a tighter cost
parameter than this worst-case bound.

The full cycle also allocates node blocks (40-byte records, 1020 per
40816-byte block), packed candidate blocks (1024 eight-byte entries,
8216 bytes per block), and releases them. The work counter does not meter
the whole startup, cleanup, demotion or exact young verdict. Deferred
terminal release records have 16 bytes of payload per transferred owner,
plus allocator overhead; drain has one discharge per record, preserving
a physical counted owner until then. CAS contention and callback body time
are separate. Dynamic finalizer retries are capped at `N`, but each retry
can require another whole-batch recheck; the rare worst-case recheck cost
is at most `N` times the per-recheck bound, not one pass.

## 2. Generation cost and log loss

With a complete young log, the input cost is the number `L` of **logged
hints**, not the number of distinct live young objects. Include handover
addresses `Q`, and middle generation hints `M` when rejoining the middle.
The source scans these addresses, verifies live tracking, and deduplicates
during admission. The sieve gathers, subtracts, rescues and restores
or materializes the remaining view; its reference scan charge is separate
from the subsequent exact verdict. For fixed layouts and a valid complete
log, a conditional structural cost is

    O(L + Q + M + Y + P_y + lookup/probe work + exact-verdict work),

where `Y` is the admitted population, `P_y` its scanned physical slots.
The source-bound sieve ledger charges up to six per-node structural passes
and two physical-slot passes, with the nonconstant exact verdict cost
separate. It does not have to enumerate all old nodes just because they are
live. Incomplete or lost log causes whole allocator/index census
(count and fill); this is a different cost route.

The young log is capped at 128 chunks x 1018 entries = **130304 hints**,
or 128 x 8192 = **1048576 bytes** of chunk allocation (plus middle and
handover storage), while fewer than 521,216 objects are tracked. Above
that the cap is one chunk more than the tracked population divided by
4072 (section 8). The allocation CAS may increment only below the cap.
For successful single-carrier log compaction, the actual criterion is
`2*kept <= examined`; the proof derives `examined <= 2*(examined-kept)`.
Thus a successful entry sweep is paid for by the removed hints. A failed
sweep sets log lost; it is not a free amortized operation. Neither middle
blocks nor complete handover groups are capped by the young log chunk limit.

## 3. What a pause budget does and does not prove

The ordinary sampled deadline polls after 32 loop units or after an
unfinished slot slice; demotion polls after 64 units or block boundaries.
For bounded regular unit cost `c`, the checked cost-sum theorem bounds an
ordinary poll interval by `32*c`. A build slice can be charged no more than
`513*c_position + 64*c_admission + wait` for those operations.

Let `b` be the configured duration, `u` a bound on the actual interval
between deadline checks (including lock waits and uninterruptible work
in that interval), and `t` the tail after the last poll. The conditional
deadline theorem is

    stopped duration <= b + u + t

provided the previous poll was on time and the interval bound is valid.
This is not an unconditional bound in terms of `b` alone:

- In `_stop`, the timestamp is taken **after** the world rendezvous;
  the actual caller also waits and resumes. The external observer can
  see scheduling delays and consecutive stops.
- Runtime roots can be scanned in a single stopped operation; unsupported
  C-extension traversal is nonresumable in the current ABI.
- Full startup and abort/finish cleanup, and the exact young verdict, are
  not subdivided by the full-cycle time budget.
- `_PIECE_ITEMS=1024` is tested only **after a complete group**. If a group
  contains `G` addresses, a pre-group prefix below 1024 permits up to
  `1023+G` addresses. One connected island can exceed the target by an
  arbitrary amount; splitting it without a different marking/recheck
  model would change reclamation behavior.
- An application gate can take up to nine full-cycle turns in an active
  handover and judge up to four pieces, so a gate's elapsed time is not
  a single slice duration.

The formal ledger contains an explicit counterexample to an unconditional
hard deadline: with an admitted uninterruptible interval of `b+1`, the
duration is greater than `b`. There is no fixed finite real-time bound
for arbitrary callback execution or OS scheduling. Achieving a hard
latency objective requires changing the runtime, not just lowering
`pcc_gc_full_slice_us`.

## 4. Original Linux x86-64 measurements

Source `d546e978d0d4f0e5e394c6baf0f9e6515f28ebff`, runtime code
`d4116438e914a9272caff4da5a7fe8e0bcbf24be`, owned archive SHA256
`b7f7b2bb8e2447512c6471afda2d5d3a10c8e9654a149f7938f580b252666e5e`.
Manifest verified current. Nine available logical CPUs/affinity; Linux 6.18.64.
Each case ran in a fresh process for five alternating forward/reverse
rounds, 105 full-cycle and 55 young/middle runs, with expected retired counts
and retained graph identity checked. CPU is process getrusage inside the
measured cycle, not compilation or setup time. Independent observer timing
wraps a cooperating thread's actual safepoint call and includes scheduling.
Concurrent lanes have a busy polling main and observer, so process CPU
includes both; the results are not application throughput comparisons.

Raw records, source/binary hashes and host description:
[benchmarks/results/gc-cost-linux-x86_64-d546e978.json](../benchmarks/results/gc-cost-linux-x86_64-d546e978.json).
Reproduce with an explicitly verified source-current owned runtime:

    python benchmarks/run_gc_cost.py --archive /path/to/libpy_runtime_pcc_py.a --out /tmp/pcc-gc-cost --repetitions 5

Times below are medians of five runs, in milliseconds unless marked µs.
Raw rows preserve the range.

### Full stable pair graph, slice 100 µs, no observer

| Pairs | Work counter | Cycle CPU ms | Max internal STW ms |
|--:|--:|--:|--:|
| 2,000 | 28,815 | 0.888 | 0.151 |
| 4,000 | 57,359 | 1.869 | 0.219 |
| 8,000 | 114,437 | 5.585 | 0.530 |
| 16,000 | 228,585 | 9.750 | 1.100 |

The work meter nearly scales with node count (7.93x for 8x pairs). CPU is
not demonstrated linear: it grows 10.98x in these medians, with substantial
range, locality/probe and VM scheduling effects.

### Same 2,000 pairs, varying physical slots per node

| Slots per node | Work counter | Cycle CPU ms | Max internal STW ms |
|--:|--:|--:|--:|
| 2 | 28,815 | 0.765 | 0.132 |
| 16 | 28,831 | 2.500 | 0.526 |
| 128 | 28,855 | 13.875 | 2.216 |
| 256 | 36,919 | 29.756 | 4.480 |

Increasing degree from 2 to 128 raises the work counter only 0.14% but
raises measured CPU 18.1x. This confirms that the counter is a pacing proxy,
not physical work. The 128-slot boundary and larger exact young verdict
explain why even equal budgets produce quite different costs.

### Budget and actual observed gate delay (16,000 pairs; observer enabled)

| Configured µs | Cycle wall ms | Full slice calls | Max STW ms | Observer max ms |
|--:|--:|--:|--:|--:|
| 0 | 147.067 | 7,085 | 1.276 | 83.359 |
| 50 | 16.476 | 134 | 1.129 | 12.628 |
| 100 | 12.222 | 75 | 0.868 | 8.539 |
| 500 | 12.841 | 24 | 1.302 | 8.774 |
| 1000 | 10.450 | 21 | 1.515 | 6.519 |

Zero is not zero work or zero stop time: minimum batches incur huge extra
rendezvous overhead. The observer can encounter consecutive stops and OS
scheduler effects; it does not measure only the interval counted by the
internal telemetry.

### One giant unreachable ring, budget 100 µs

| Ring nodes | Pieces actually handed over | Max STW ms | Observer max ms |
|--:|--:|--:|--:|
| 2,000 | 1 | 0.243 | 0.829 |
| 4,000 | 1 | 0.474 | 1.433 |
| 8,000 | 1 | 1.187 | 2.697 |
| 16,000 | 1 | 2.698 | 7.228 |

All five 16,000-node ring runs exceeded 100 µs. The giant group is kept
intact, so the exact young verdict scales with the group and the
full-cycle slice limit cannot limit this pause.

### Concurrent worker tradeoff (same 16,000 pairs, observer enabled)

| Budget µs | Mode | Worker batches | Process CPU ms | Wall ms | Max STW ms | Observer max ms |
|--:|---|--:|--:|--:|--:|--:|--:|
| 100 | stopped | 0 | 9.454 | 9.898 | 0.835 | 6.171 |
| 100 | background | 85 | 35.416 | 17.178 | 0.249 | 0.791 |
| 1000 | stopped | 0 | 8.885 | 8.718 | 1.342 | 5.241 |
| 1000 | background | 22 | 22.947 | 15.238 | 1.503 | 1.552 |

At 100 µs the background worker reduces the median external observer maximum
by about 87%, but increases process CPU and elapsed cycle duration in this
busy-poll harness. This is a latency/CPU tradeoff, not a general throughput win.

### Young and middle cost

Fixed 2,000 young pairs, 4,001 logged hints, complete log:

| Old live nodes | Cycle CPU ms | Max STW ms |
|--:|--:|--:|
| 2,000 | 0.419 | 0.393 |
| 16,000 | 0.481 | 0.448 |
| 64,000 | 0.433 | 0.401 |

32x more old nodes do not induce a proportional young scan: the difference
is within measurement variability. At fixed 16,000 old nodes, 1,000 /
4,000 / 16,000 young pairs use 0.204 / 1.013 / 10.842ms CPU. In the middle
tests with 2,000 fresh hints and 1,001 / 4,001 / 16,001 remembered hints,
CPU is 0.561 / 1.345 / 6.046ms. The work route depends on the hints and
edges that are actually revisited.

At 70,000 young pairs the 128-chunk cap is reached and the log lost flag
is set in all ten runs; whole-inventory fallback is observed. With 2,000 /
64,000 old nodes, median one-stop internal STW is **73.514 / 77.202ms**.
This is a genuine generation fallback cost, not the incremental full slice
budget.

## 5. Engineering implications

Use a physical-work metric for the pacer (positions examined, table probes
and root work), not just the existing node/slice tick count. Preserve the
separate meanings of wall-clock cycle time, process CPU, internal STW and
mutator gate delay. A hard latency target would require resumable root/young
verdict work and a strategy for large groups rather than fewer microseconds
per background slice. Any group union-by-size improvement or pacing change
should be verified across the actual source proofs and matched same-host
runs, not inferred from these measurements alone.

## Revalidation after synchronization fixes

The same 32 scenarios, five alternating forward/reverse rounds (160 fresh
processes: 105 full, 55 generational) were executed with the subsequently
verified allocator-cache synchronization source `c5063235b74c39a48a690c73cd7ed7565cd3d2e5`,
including all preceding incremental release, full-view, and phase-control
fixes. The archive manifest verified; archive SHA-256
`2db60e23ef8504547495fffd43d6728f8cff24a0c2a3d9faa303d217c1a22ddc`.
Raw observations and binary/source hashes are in
[gc-cost-linux-x86_64-cache-sync.json](../benchmarks/results/gc-cost-linux-x86_64-cache-sync.json).

| Workload (median of five) | Observation |
| --- | --- |
| Full, degree 2, 2k → 16k pairs | CPU 812 → 7,242 µs; meter 28,823 → 228,593 |
| Fixed 2k pairs, degree 2 → 128 | CPU 1,046 → 14,083 µs (13.46×); meter 28,815 → 28,855 (+0.14%) |
| 16k ring, 100 µs requested budget | One indivisible candidate piece; largest observed-in-run STW median 2,811 µs (28.11× budget) |
| Young, fixed 2k pairs, old nodes 2k → 64k | CPU 459 → 487 µs; exactly four log chunks, no loss |
| Young, 70k pairs, old nodes 2k / 64k | 128 chunks, lost log; STW median 54,065 / 51,919 µs |
| Full 16k degree-2, 100 µs budget, concurrent off → on | Observer maximum median 8,236 → 2,520 µs; total process CPU 12,100 → 83,167 µs |

These results repeat the **qualitative** conclusions: the work meter
is not proportional to arbitrary edge work; generational enumeration is
mostly decoupled from the old heap only with a complete log; oversized
connected pieces and log loss are not bounded by the slice budget.
The observer polls actively, so the concurrent CPU comparison includes
observer/scheduling work and is not an application throughput metric.
The two archive matrices were not paired AB/BA runs; their numbers cannot
establish a performance improvement or regression from the synchronization
changes. The repeated measurements do not turn the conditional pause
bound into a real-time guarantee.

## 6. Corrected exact-collector interval accounting

The previous `_collect` clock token spanned the complete call, including
unlocked weak/finalizer/extension-clear callback windows. This was an
actual measurement defect, not a failure of the configured soft deadline.
A direct-value C extension cycle with a real unlocked 50 ms clear
reproduced it: one sample reported 50,173 µs of STW despite the callback
observing a resumed world and no no-park lease.

The source now records the preceding stopped interval immediately before
each all-depth world release, and replaces its timestamp immediately after
reacquisition. Both bounded settlement helpers return the latest timestamp,
including early raw-clear/late-finalizer returns. Final exits record the
current interval once. The legacy inclusive call metric is unchanged.
The [source-bound interval proof](../pcc/proof/gc_stw_intervals.py) proves
measured sample count = user windows + 1, stopped/gap partition, sum
and maximum accounting, at most one microsecond of zero-duration clamp
per sample, and invariance of the measured samples under any change
to an unlocked gap. Successful stop rendezvous and release-boundary
latency are excluded exactly as before; this is not a hard real-time bound.
The independent checker verified 195 declarations. If every measured
stop has the separately established soft bound b+u+t, the maximum
recorded sample is at most b+u+t+1 (the one-tick clamp). This is a
composition of conditional bounds, not a guarantee those premises hold.

Same source and original/corrected owned binaries, six alternating
process pairs, median microseconds:

| Metric | Original | Corrected |
|--|--:|--:|
| Complete collection elapsed | 50,249 | 50,175.5 |
| Unlocked callback | 50,000 | 50,000 |
| STW sample count | 1 | 2 |
| STW sample sum | 50,233.5 | 161.5 |
| Max STW sample | 50,233.5 | 145 |

This is a correction of **measurement**, not a 346× compiler/runtime
performance improvement. Each run reclaimed its cycle. The test asserts
the measured sum fits inside the measured complete call *minus the actual
unlocked callback*, with only the per-sample clamp allowance, not an
arbitrary machine-dependent time threshold. Native control also covers
ordinary C-extension finalizer, quiet collection, and a nonbreaking
clear that retains its object.

[Original/corrected callback reproducer](reproducers/gc_stw_callback_metric.c);
[raw paired observations](evidence/gc/gc-stw-interval-ab.json).
Original archive `ddd415fff6b6f52915f5eb18a9b22dc3e8dc65f6dcb05fc9559b8cdb360efb99`;
corrected source-current owned archive
`97d0b7235e6ad4d12a64004d4480f183cb94161b6fc1380a18cbb24ce64dd4be`.
Source SHA-256 `2d8c8bd25fe80bc049cae17f2fb06ac92c3a6b0cb737cbe1fd6753176705edd5`;
original binary `bcf844463fb619ddac3ea500e19659adb9b38a5227165b5763f326c4ee082f0a`;
corrected binary `2b2af79a9c77632350ebfbafce8c218f170ec819d0fd1144d759c0e4f0e0e242`;
raw JSON `9df77a1666dd1cc6a3dbeab14e71d6e46f8677ead7da9bcb4527b5376abefb0e`.

### Rechecked incremental/generational cost matrix

The full original corpus of 160 runs (105 full, 55 young/middle) was
re-executed on the corrected source-current archive, with five alternating
fresh-process repetitions per case, retaining the original expected
reclamation and live-graph checks. See the
[raw matrix and provenance](../benchmarks/results/gc-cost-linux-x86_64-stw-intervals.json).
Selected current medians:

- 2,000 → 16,000 pairs, degree 2: meter 28,815 → 228,585 (7.93× for
  8× population); CPU 0.922 → 7.348 ms, max STW 0.147 → 0.969 ms.
- Fixed 2,000 pairs, degree 2 → 128: meter 28,815 → 28,855
  (+0.139%), CPU 0.805 → 14.787 ms, max STW 0.127 → 2.347 ms.
  The meter is not an accurate physical slot-cost proxy.
- A connected 16,000-node giant at 100 µs budget: max STW median
  2.850 ms (28.5× configured budget), observer gate median 6.647 ms.
- Complete young log, 2,000 young pairs, old population 2,000 → 64,000:
  4,001 hints in both cases, CPU 0.566 → 0.661 ms. Lost log (128 chunks)
  changes cost domain: 70,000 young pairs, old population 2,000 or 64,000,
  max STW medians 89.147 and 73.507 ms respectively.
- Concurrent full pass at 100 µs, 16,000 pairs: max STW median
  1.122 → 0.258 ms, observer maximum median 7.014 → 2.220 ms,
  aggregate cycle CPU 10.840 → 32.770 ms. This is a cost tradeoff, not
  application QPS. The matrix was not an isolated before/after speed test.

These observations match the existing conditional structural bounds and
show why physical slots, connected-piece shape, root scans, lost log,
rechecks and scheduling must remain separate cost parameters. The timing
repair measures the actual supported stop segments; it does not enforce
the 100 µs target.

### Automatic extension stop-request cost

The stopped-only extension scan has a distinct request outcome. In a
stable, successful full view with C extension nodes and at most three
scanning passes per node (subtract, mark, group), each concurrent
extension encounter requests a stopped turn before consuming the scan.
The source-bound stop/resume theorem retains its identity and cursor;
the incremental counter charges the request as one additional unit.
Thus, if the ordinary bound is B and the extension-only stable request count is Q,

    Q <= 3*C ; actual_meter <= B + Q <= B + 3*C.

For cycles including stopped-only private generator/coroutine frame
scans, add their separate bounded-slice request count; see
[private frame synchronization](gc-private-frame-sync.md). The displayed
formula describes the extension-only addition, not the combined bound.

The bound is for meter units, not elapsed time. In-flight graph changes,
restarts, repeated external mutations, opaque traversal costs and OS
stop/lock delay stay explicit premises/parameters. In particular a
non-resumable C traversal is not constrained by the 128-slot slice size
or the configured soft time budget. Young collection still charges its
actual candidate inventory and traversal; the direct-value callback
does not add another roster loop.

On the same Linux x86-64 environment we ran five fresh-process alternating
AB/BA pairs per case (21 full and 11 generation shapes, 320 observations)
against the exact prior source-current archive
`0b6d94da4fb2e54debfd94c03d54dd8dfedad887bab36d089171c610a584c9fc`
(A) and new archive
`60ec5996c86647b6b87b1219f2df3277864b12d6f63b449c2f58a57b38892b82`
(B). Every process completed and the number retired agreed in every pair.
A further six alternating A/A pairs per six representative shapes
(72 observations) measured same-binary variability. Raw records:
[AB](evidence/gc/gc-cext-auto-ab.jsonl),
[AA](evidence/gc/gc-cext-auto-aa.jsonl); A/A arm labels both use A.
The corpus is the original [full](../benchmarks/c/gc_incremental_cost.c)
and [generational](../benchmarks/c/gc_generational_cost.c) benchmarks,
SHA-256 respectively
`787acabb3f4997e4dd6e65757fd62ca9078ef4651f2f5c5144e819004b3d9219`,
`51e1512eb144798a33ebbabf35cb18fc2c7d849ea5c588bbfd5f8b3255152478`.

Selected medians of paired B/A ratios (not ratio of medians), with A/A
median absolute deviation from unity:

| Shape | CPU B/A | CPU A/A variation | max STW B/A | max STW A/A variation |
|---|---:|---:|---:|---:|
| Full 2k pairs, degree 2, 100 us | 0.728 | 29.8% | 0.809 | 62.7% |
| Full 16k pairs, degree 2, 100 us | 1.067 | 7.8% | 1.185 | 42.2% |
| Full 2k pairs, degree 128, 100 us | 1.029 | 8.3% | 1.005 | 10.6% |
| Concurrent 16k, observer present, 100 us | 0.965 | 29.9% | 1.252 | 64.2% |
| Young 4k, old 16k | 1.013 | 6.2% | 1.010 | 6.8% |
| Lost log 70k young, 64k old | 0.879 | 9.9% | 0.870 | 10.1% |

All 21 full shapes had median paired work ratio 1.000 (small differences
from scheduling are possible). These controls do not establish a reliable
general speed gain or regression. One small young shape (1k young, 16k old)
had CPU paired ratio 1.401 without a matching same-shape A/A control; it
cannot establish performance neutrality either. The measurements retain
the lost-log and large-object pause limitations and do not turn the
configured budget into a hard wall-clock guarantee.

Binary SHA-256 (A full, A young, B full, B young):
`79cc7e928eadbad8ae3f7dfd42cb3bce5f3754a68eb4aca5c739db49c4d0064b`,
`166da14c245460060d670a240884d0b3b8ad0899f0c445f4c5b6531b0aa874fc`,
`709ce354df39e5bf5c973fc65a61705c9e7a15cfadeb6e9eaeffa468b0c2910f`,
`fefedd034e4724d32c80cbff57029ee962b7657974fd624408b7e6edd3ab2298`.

## 7. What the full collections meet over a run

Sections 1 to 3 bound the work of one cycle by what it meets. They do not say
how much the cycles of a run meet together. `pcc/proof/gc_pacing_cost.py` does,
for the automatic full collections, from the rule by which one becomes due:
`due` and `pended` of `generations_source.py`, the translation of
`_gc_generation_due` and `_gc_full_pending`.

- `met_is_paid`: the tracked population when a full collection becomes due is
  at most `5 * pending + 3`, where `pending` is what has come to the tracked
  population since the last full collection.
- `come_is_tracked`: `pending` is at most the number of objects tracked since
  then, whatever died or was untracked in between.
- `all_paid`: over any run, the populations read when full collections become due sum
  to at most `5 * T + 3 * C`, for `T` objects tracked and `C` full collections.
- `made_young_again`: the middle collections take in no more addresses than were
  remembered and the young collections kept, each of them once.

Five is reached: after a collection that left `4 q + 3` objects, `q` more and no
death make the next one due at `5 q + 3`. Without the quarter in the rule the
module is not accepted (`tests/proof/test_gc_pacing_cost.py` checks it against a
translation with the quarter removed).

A model of the counters with the runtime's thresholds (2000, 10, 10), on five
million objects that all live: ten full collections meet 17,648,000 objects,
3.53 for each. Without the quarter eighteen meet 9.1 for each, and on twenty
million 37.9 against 4.71. CPython 3.15.3, whose rule this is, was run on the
same program on 2027-01-01 (macOS arm64, a loaded machine, so the times are
rough and the counts exact):

| Generation | Collections | Candidates | Seconds |
|---|--:|--:|--:|
| young | 2,281 | 4,564,281 | 0.06 |
| middle | 207 | 4,970,484 | 0.08 to 0.09 |
| full | 10 | 18,336,179 | 0.64 to 0.70 |

The run took 1.18 to 1.29 s, and 0.41 to 0.45 s with collection disabled: CPython
itself spends about two thirds of this program in automatic collection, and most
of that in ten full collections. Its candidates are within the bound, and the
model has the same ten collections and 4% fewer candidates. pcc was not run: the
same table for pcc on the same host is what a comparison needs.

Premises for the population-reading theorem: the readings are those of
`_gc_maybe_auto_collect`, and `quarter` is `after_full // 4`. To turn this into
a bound on full-view admissions, the original argument additionally assumed
that a full collection examines only what was tracked when it began. That
additional assumption does not hold for the current incremental build.

### 7.1 Track epochs during an active full build

A newly tracked object is young and initially excluded by the full build's
old-object filter. A young collection's examined survivor can lose the
young bit even while the full cycle is active: the middle-generation flag
only selects whether it is remembered. Consequently it may be admitted to
the still-active full build. The actual source cuts are bound by
`extract_gc_admission_age.py`.

On Linux x86-64, on runtime source `4d3cee5146fd73b8535a790ba7e009201a29d067`,
`benchmarks/c/gc_full_admission_age.c` started a full cycle at 4,097 tracked
objects, created a new rooted self-referential list after the start, and ran
a young collection before the full build completed. In ten independent
processes (five direct runs and five via the reproducible runner) the new object was initially young and absent from the full
index, then became old and was admitted while the same build was still in
phase 1. No full cycle completed in this interval, and the young collection
reclaimed zero objects. There is no timing claim in this observation.

| Observed field | All ten runs |
|--|--:|
| Tracked population at start | 4097 |
| New object young before/after | 1 / 0 |
| Index membership before/after | 0 / 1 |
| Full phase after young and at admission | 1 / 1 |
| Completed full cycles delta | 0 |

Owned runtime SHA-256:
`4db5c8ce7ba24bcc2fad458224e675dc71cb9f11c9a87a838c61836c62dace15`.
Benchmark source SHA-256:
`dd6db767b4869eeb6e76c023ac50e5552b74ae53ca9eb137f52a61e18d4c0463`.
Native executable SHA-256:
`a1990cf8e0399572a9cb85788c3664208a2949ff39e69b1fd5dcd8032227a09c`.

The corrected conditional ledger in `pcc/proof/gc_admission_age.py`
charges one available credit to each tracked epoch at the start and to
each successful subsequent tracked epoch. An admission consumes a credit,
and an untracking can expire an unused credit. The checked conservation
law gives

    admissions <= start population + tracking events during the build.

Combining this with the population-reading theorem for one due cycle
gives

    admissions <= 5 * (tracking events before + during the build) + 3.

This still requires the actual source trace to witness the initial
population and one credit per logical track epoch (not a raw reused
address); it is not yet an unconditional amortized bound for concurrent
production full cycles. It counts admission events, not physical slot
scans, repeated allocator/cursor/probe work, or elapsed pauses. The
separate pause and lost-log limits in the earlier sections still apply.

## 8. The young log's limit follows the tracked population (2027-01-01)

Before this change the log had 128 chunks whatever the size of the heap. Once
130,304 hints were logged between two young collections the log was lost, and
the next young collection counted and filled from every allocator cell, twice,
in its stop, and gave a node to every young object instead of asking the sieve.
The hints that bring that walk about stayed 130,304 while the walk grew with
the heap: on a heap of five million tracked objects, one walk of all of them
for every 130,304 hints. This happens with a first threshold above that number,
with collection disabled for a while, and when several threads log and none may
sweep.

`_young_log_allocate` now allows `max(128, tracked // 4072 + 1)` chunks, where
`tracked` is `py_gc_tracked_count` as the allocating thread reads it and 4072 is
four chunks of hints. Checked in `pcc/proof/gc_incremental_cost.py`, with
`quotient` for that division:

- `finite_complete_young_log`: while `quotient + 1 <= 128` the capacity is
  130,304 hints and 1,048,576 bytes, as before. A heap of fewer than 521,216
  tracked objects behaves as it did.
- `full_log_pays_for_census`: `tracked < 4 * young_log_capacity(quotient)`. A
  log at its limit has room for more than a quarter as many hints as objects
  are tracked, so the walk that follows a full log meets fewer than four
  tracked objects for each hint the log held.
- `young_log_follows_population`: four times the capacity is at most
  `4 * 130304 + 4072 + tracked`, and the bytes are at most the megabyte, a
  chunk, and 8192 bytes for every 4072 tracked objects, about two each. They
  are allocated only as hints are logged and given back at the next reset.

What this gives and what it does not. The capacity theorem is about the
population sampled at allocation, not necessarily the population at collection.
The additional checked ledger in `pcc/proof/gc_young_log_slack.py` gives:

    chunk capacity * allocated chunks = actual hints + unused hint slots
    tracked at cap rejection < 4 * (actual hints + unused hint slots)
    admitted chunk count <= limit at the historical peak sampled quotient

The second line is conditional on cap rejection (not allocation failure), and
only pays for tracked objects with occupied hints alone when the slack is
zero. Partial chunks, cached unused chunks and concurrent carrier histories
must not be omitted. The third line accounts for chunks allocated before a
subsequent decrease in tracked population. Neither line bounds untracked cells,
lock wait, physical slot scans, reclamation or a single elapsed pause.

Native verification on the original Linux x86-64: rebuilt complete runtime at
`5ec29c3c6` and compared with `4d3cee514` using the same
`benchmarks/c/gc_generational_cost.c` harness. Five alternating AB/BA pairs
at each old population, 70,000 young pairs; five additional large A/A pairs.
All 30 fresh processes reclaimed exactly 70,000 objects as expected.
At 600,000 old objects, all five old runs lost their log (128 chunks,
129,821 hints), while all five updated runs retained 140,001 hints in 138
chunks. At 64,000 old objects both versions still lost the log in every run.

Median large-case cycle CPU was 777,994 vs 392,229 microseconds and maximum
stop 768,292 vs 387,584 microseconds. Small-case CPU was 389,157 vs 455,598
microseconds. The A/A median second/first CPU ratio was 1.295, and the full
source revisions differ in more than log capacity. These times are therefore
observations, not a reliable isolated speedup claim. In particular the
remaining large-case stop is hundreds of milliseconds, not a hard budget.
Exact build and executable hashes and all observations:
`benchmarks/results/gc-young-log-dynamic-linux-x86_64.json`.
