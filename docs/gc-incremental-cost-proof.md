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
handover storage). The allocation CAS may increment only below the cap.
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
