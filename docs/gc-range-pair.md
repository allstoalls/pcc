# A single transaction for immediate range iteration

The earlier iterator-state correctness repair changed both small integer
updates into ordinary instance field stores. This ensured that a concurrent
marker could not observe unprotected writes and that a displaced counted
field was released correctly. The cost measurement in
[Iterator state ownership](gc-iterator-state.md) isolated a considerable
range-step regression, especially after a thread had run.

This change retains the same GC synchronization and combines the immediate
range position and remaining-count transition. A live range iterator has
sealed native fields. Its existing sole-counts guard admits the lock-free
interval only when no other thread or concurrent collector can run. In
the other case it chooses the same field mode fixed during allocation:
the owner's container stripe or the graph lease. All three words
(position, stride, remaining) are read inside that interval.

A successful step checks that all three current words are tagged, the
remaining count is positive, and the sum is representable as a tagged
integer before writing either field. Thus neither actual displaced value
nor either replacement owns a heap reference. The two signed tagged
operands have sum within signed i64 even in the extreme case; the
remaining count minus one is representable and nonnegative. The returned
value is the original immediate. No callback, allocation, retain, release,
or additional lock occurs between the observations and writes. Release
the one admitted lease on either outcome before using the ordinary
fallback. If the gate declines, neither field changes.

The existing heap-int fallback is not optimized by this patch, and no
claim of general linearizable concurrent next() for heap-int or arbitrary
iterator operations follows. The small-int path has one field lease,
not two, and commits the position/remaining pair while holding it.
Tagged-immediate updates have no counted edge changes; this is not
a proof of all diagnostic event counts or total wall-clock pauses.

The extractor checks the actual field offsets, the exact arithmetic gate,
the actual sole-counts word and mode rules, the lock/unlock implementation,
the callback-free transaction prefix, and its field/scan dependencies.
The formal proof establishes the byte/owner-preserving decline, the
bounded signed addition and decrement, the tag guard, the paired
successful projection, lock-balance, and correspondence to the ordinary
and dynamic instance scan. Other collector state/heap correspondence
premises remain unchanged.

## Verified on original Linux x86-64

Both threaded atomic runtimes were rebuilt from
`6c6edf88ab725ae19d27c9a8cfe6f43913554066` with three build workers:
baseline SHA-256
`32212232446748d89a579cbcbe620b8c5b0776bd82fa7cd8aa5eeaa6578cc466`
(byte-identical to the prior verified iterator safety archive);
candidate
`5049fbac81192dd917197d7ea2d8b77479d6a2c1f6a20f495f151c7bc2dde05d`.

The project checker accepted 1,095 declarations including dependencies;
the independent checker accepted 1,151. Certificate SHA-256:
`4d9fbc9ef52d3f1a926917337ff82fa5fabeb8f6e51966774ce07dd7157b57df`.
48 range-pair source/proof/model checks and 15 iterator ownership
regressions passed. The actual-body tests cover all three lease modes,
positive and negative strides, boundary transitions, overflow decline,
exhausted and non-immediate inputs, and balanced acquire/release before
fallback.

Three native tests passed. A controlled valid iterator waited on the
actual selected lease in all five container-mode and all five graph-mode
runs (graph mode selected with refcount provenance probe 2). After
the first step, four real threads each took 1,000 immediate elements
from the same iterator; every value 0–4,000 was seen exactly once,
with exhaustion before and after full GC in every run. The earlier
range/zip stripe control passed five repetitions and the pcc0 program
passed the tagged-to-heap boundary, zip, enumerate and reversed
regressions. No pcc1 or hosted CI ran.

Mode fixture source SHA-256:
`28cd250812d23e74ea2677be5d4c8e47a22ad9dcb51dbd5355a6aa801662e1f7`.
Native ELF hashes: mode witness
`788c8e50925f0dffa1b1e89dbebd007d40bc47bfc8b0dfd7e395685b0f2`,
prior stripe witness
`e99ed3928db01ee8a780ba4e3c3356f89597e0c977981cae041220d9f5e27aa7`,
pcc0 boundary program
`458bc893884ef419bdc2a41484343791ac6410d6a3073919bf0d2e0f64cae9a3`.

## Same-host cost

The previous `gc_iterator_state_cost.c` fixture (200,000 validated
immediate steps, same checksum) was used unchanged. All runs pinned
to Linux CPU 4, after both runtime builds and native tests completed.
Three warmups per variant, then 15 alternating safe-baseline/pair
and pair/safe-baseline pairs per mode, followed by five A/A pairs
per variant and mode. Values are elapsed microseconds.

| Mode | Safe prior median | One-lease median | reduction | median paired new/old |
|---|---:|---:|---:|---:|
| sole-counts | 3177 | 1979 | 37.7% | 0.689 |
| after thread start/join | 8841 | 4945 | 44.1% | 0.540 |

Sole pairs (old/new): 2834/1673, 2391/1647, 3177/1939, 2409/2990,
3325/2363, 2167/1678, 2414/2006, 2997/2504, 2756/2304, 5075/1979,
6263/1465, 5850/3481, 3383/1473, 3589/3469, 3992/1389.
After-thread pairs: 16185/4305, 6042/6866, 10869/6652, 7886/4253,
7008/5411, 8336/5152, 11684/6332, 10634/4945, 7127/3545,
11313/11424, 7700/5001, 8841/4512, 8819/4765, 10639/3319, 10498/4193.
A/A timings were noisy (sole old 2258–5146, new 1400–3430;
after-thread old 8230–15469, new 3245–12615). Direction is supported
by the paired data, but no whole-program throughput or GC pause
guarantee follows.

A second balanced three-way control compared the original unsynchronized
archive (`c921e802f` baseline from the previous iterator proof,
SHA-256 `80ba2e8660b29a65e7df9d5ad735bbb8f94060d92d7463138c4372b74d67c4ef`),
the safe two-store runtime, and the one-lease runtime. Each of the six
orders was repeated twice, with the same pinned CPU, checksum and
200,000 steps.

| Mode | Unsynchronized | Safe two-store | One lease |
|---|---:|---:|---:|
| sole-counts median (µs) | 1419.5 | 2955 | 1851 |
| after-thread median (µs) | 1338 | 8670 | 3555 |

Thus the original unsafe baseline is not recovered for concurrent-capable
execution; the remaining synchronization is not removed. The absolute
medians vary with host load. This optimization removes one of the two
field transactions on the immediate path while keeping the proved GC
boundary; it does not justify reverting to unsynchronized writes.

Cost fixture source remains
`6dd1d3193420d5461ebedeae4ce3326b87038527ea5b5b88456299bada2ba4b1`.
Cost ELF hashes: safe baseline
`67549df9ab4cf61d95e6bae26033122492fde37de3b1db7783f3e288bb952cdc`,
paired candidate
`e90f1dc85e8632b0b1a75098c966465dd4acb07d778eff42c91c8a6b066c6d6b`,
original unsynchronized
`c1202b13592b6e4c2e52adf75f288c059da7fa1e39ac571ef7770dd85d247deb`.
