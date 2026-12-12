# Investigation: transfer mold's packed and frozen-pass linker design into pcc's owned Mach-O path

## Status

active

## Problem Description

The cold No.75 Stage2 takes 977.866 seconds.  The final owned assembler/linker
driver records 118.087 seconds, about 12.1% of Stage2.  The separately named
`link_self_emit_objects_native` phase records 583.303 seconds, but source
inspection proves that under `internal_link` it is self-backend IR-to-assembly
generation: each worker writes a `.s` path and the later driver assembles it to
`.pco`.  It must not be counted as linker time.  Link work is therefore a real
secondary bottleneck, while the 583-second native emitter is the primary
bottleneck and the 118-second final link alone cannot close the full
Stage2-to-Stage1 gap.

The user requested four concrete design transfers after a complete reading of
`rui314/mold`, without using mold itself:

1. keep `.pco`, relocation and symbol-table state in a packed arena or
   read-only codec view instead of decoding millions of Python dataclasses;
2. freeze archive selection, duplicate resolution and section ordering before
   parallel relocation scanning, payload copying and fixup application;
3. intern symbol strings to integer IDs for downstream passes;
4. stream native objects so the coordinator does not retain decoded objects,
   relocations and duplicate output payloads simultaneously.

The design reference is mold commit
`e633272dc92c83c6c56c4d8449279da468701193`.  Relevant mechanisms are the
serial semantic pass pipeline in `src/main.cc`/`src/passes.cc`, input-backed
spans and compact indexed entities in `src/mold.h`/`src/input-files.cc`,
sharded symbol registration followed by deterministic gather, layout freeze
before disjoint output writes, and relocation application while copying input
payloads.  Mold is an ELF linker and is not introduced as a binary, library,
runtime owner, or Mach-O fallback.

Predecessor evidence:

- `pcc1-stage2-emit-throughput-and-memory.md` Update No.70 measured 464 input
  decodes at 47.313 profiled seconds and hundreds of millions of coordinator
  calls.  A private trusted same-worker transport was removed after missing
  its preregistered CPU threshold.  That proposal skipped a repeated
  validation through provenance; it is not the proposal here.
- `stage1-cold-build-speedup-2026-08-15.md` records earlier raw stack-map
  scanning wins and the retained rule that a structural byte scan may replace
  materialization only when it enforces the same fail-closed boundary.

## Repro

Frozen No.75 evidence:

```text
build/bootstrap-no75-v1/profile/stage2.json
stage wall                                      977.866 s
link_self_emit_objects_native                   583.303 s
link_self_pcc_driver                            118.087 s
assembly inputs                                 464 .s files
assembly bytes                                  1,024,085,177
assembly-cache hits/misses                      0 / 464
```

The deterministic direct-link replay uses the exact 464 assembly inputs under
`build/bootstrap-no75-v1/cache-cold`, the source-matched pcc-Python runtime
archive, a unique output/cache directory, and the shared
`build/.pcc-performance.lock`.  Every candidate/control pair must execute the
produced compiler with `--help` and compare the complete executable bytes.

## Test [CONFIRMED]

The performance failure is confirmed by the completed No.75 Stage2 profile and
the predecessor coordinator cProfile.  Correctness gates for Proposal No.1:

```bash
gtimeout 120s env -u LC_ALL uv run pytest -q -x -n0 \
  tests/python/test_native_object_fastpath.py \
  tests/python/test_macho_link_relocatable.py \
  tests/python/test_macho_exec_link.py \
  tests/python/test_macho_incremental_link.py
```

The new codec-view tests must prove malformed/truncated/trailing payload
rejection parity, indexed relocation parity, standard Mach-O external-boundary
parity, and that the link route does not construct one Python object per packed
relocation.  A direct frozen-input A/B is required before any Stage2 rebuild.

## Proposals

- No.1 Consume validated indexed `NativeObject` directly [CONFIRMED]
- No.2 Fully validated read-only `.pco` codec view [CONFIRMED]
- No.3 Global symbol-name interning and integer-only downstream identity [DENIED]
- No.4 Frozen semantic plan with parallel relocation/copy/fixup shards [pending]
- No.5 Read-only mmap input lifetime [DENIED — incomplete]
- No.6 Reuse packed validation summaries and avoid ordinary special-table materialization [CONFIRMED]
- No.7 Thread-parallel per-section relocation work, input loading and object-free runtime stack-map tables [CONFIRMED]
- No.8 Row kernels for final-link packing and packed relocation reads [CONFIRMED: CPU; wall inconclusive]
- No.9 Row windows for the dominant merged section and weighted link-pool partitions [DENIED]

## No.1 Consume validated indexed `NativeObject` directly

### Code Change

Keep the existing public/disk `decode_native_object` and its full validation.
After that boundary, make `_coerce_link_object` retain `NativeObject` instead
of constructing `NativeObjectView`, and teach relocatable merge to consume its
indexed sections, symbols and relocations directly.  Copy a section payload
only when section-target normalization actually needs mutation; ordinary
immutable section bytes flow directly into the merged region.  External
Mach-O input behavior and the final prepared-object validator are unchanged.

This is a safe prerequisite to the raw codec view: it first removes the eager
second representation (payload copies plus Mach-O-shaped symbol/relocation
dictionaries) without changing the validation boundary.  No.2 can then replace
the remaining input dataclass decode behind this indexed linker protocol.

### CONFIRMED

Focused native-object, relocatable, executable, incremental, archive,
parallel, external-Mach-O and driver-argument gates pass 113 tests.  The new
regression monkeypatches `NativeObject.link_view` to fail and proves that the
relocatable core consumes indexed inputs without entering the expansion.

`scripts/run_pcc_link_ab.py` assembled the frozen 464 No.75 `.s` inputs once,
then ran one warmup per arm and three alternating pairs over identical `.pco`
and runtime-archive bytes.  All eight complete 174,301,592-byte executables
had SHA-256
`d4694dc75cf4495388ceffcc37341944079a02f1209c1a581853eedd3c86fe20`,
all eight `--help` outputs matched, and source/archive receipts were unchanged.

```text
pair   control/candidate wall   wall speedup   user speedup   candidate/control instructions   RSS   footprint
1      61.20 / 59.21 s          1.0336x        1.0379x        0.9615                           0.8856 0.8837
2      61.80 / 59.32 s          1.0418x        1.0405x        0.9590                           0.8807 0.8784
3      61.00 / 58.44 s          1.0438x        1.0429x        0.9619                           0.8824 0.8802
```

This is accepted despite being below 1.05: all three wall and CPU pairs move
in the same direction, instructions fall about 3.9%, memory falls about 11.8%,
and the change removes a known duplicate representation without adding a
policy branch.  The temporary A/B selector was removed after the verdict.

## No.2 Fully validated read-only `.pco` codec view

### Code Change

Add a version-pinned read-only view over encoded native-object bytes.  Parse
and validate framing, canonical symbol/section order, relocation bounds and
section semantics directly from the codec.  Retain compact offsets/counts and
iterate relocation records from their packed spans; do not create one
`NativeRelocation` per input relocation or copy every section payload.  Keep
`decode_native_object` as the public materializing API for callers that
explicitly need semantic objects.

Teach the driver/cache seam and the direct indexed linker protocol to accept
this explicit validated type while leaving raw `.pco` bytes rejected at the
Mach-O boundary.  External `.o`/`.a` parsing and final Mach-O validation remain
unchanged.  This is not the denied trusted-provenance shortcut: disk/cache
bytes remain fully validated.

### CONFIRMED

The raw decoder retains symbol/section descriptors and fixed relocation spans.
It validates canonical partitions, section layout, symbol bounds, data-in-code,
every proven relocation shape/index/bound, special unwind/mod-init/stack-map
contracts, framing and trailing bytes without creating input relocation
dataclasses.  The driver and assembly cache now return this packed type by
default; callers that need a semantic object retain `decode_native_object`.

Evidence before the expensive run:

- 122 focused codec/link/incremental/archive/parallel/external-boundary tests
  passed;
- 2,000 deterministic single-byte mutations had zero accept/reject mismatches
  between materialized and packed decoders;
- 590 existing cache objects (358,392,697 encoded bytes, 3,775,914
  relocations) all validated through the raw view in 5.438 seconds.  The
  earlier materializing pass over that same set took about 18.3 seconds; this
  is sizing evidence, not the acceptance measurement.

The frozen 464-input A/B used accepted No.1 as control.  All eight complete
executables and `--help` outputs matched the same No.1 SHA and source/archive
receipts remained stable:

```text
pair   control/candidate wall   wall speedup   user speedup   candidate/control instructions   RSS   footprint
1      56.62 / 47.65 s          1.1882x        1.1878x        0.8491                           0.8793 0.8765
2      57.39 / 48.98 s          1.1717x        1.1926x        0.8497                           0.8797 0.8784
3      57.24 / 47.89 s          1.1952x        1.2001x        0.8484                           0.8791 0.8775
```

No.2 is accepted: wall improves 17.2-19.5%, user CPU 18.8-20.0%, instructions
about 15.1%, and memory about 12.1%, with full validation and no output change.
The temporary driver selector was removed; packed `.pco` input is the one
production driver route.

## No.3 Global symbol-name interning and integer-only downstream identity

### Code Change

Prototype a deterministic interner after local-symbol rename.  Pre-map every
input symbol-table index to either its existing string (control) or a global
integer ID (candidate), then carry that key through relocation/reference/
definition/stack-map/rebase state and materialize strings only when building
the final `NativeObject`.  Both arms use the same new merged-record structure,
so the A/B isolates key type rather than comparing unrelated algorithms.

### DENIED

Both key modes passed 54 focused tests; integer IDs passed the complete 121
test adjacent boundary.  All frozen images, `--help` outputs and receipts
matched, but three pairs were noise/slower:

```text
pair   control/candidate wall   wall speedup   user speedup   candidate/control instructions   RSS   footprint
1      53.05 / 53.39 s          0.9936x        0.9959x        1.0023                           0.9980 0.9975
2      53.31 / 53.04 s          1.0051x        1.0081x        1.0001                           0.9968 0.9974
3      52.98 / 53.43 s          0.9916x        1.0004x        1.0008                           0.9977 0.9979
```

The shared merged-record projection also raised the approximately 48-second
accepted No.2 shape into the approximately 53-second range in this run.
Integer IDs did not recover that cost and did not reduce instructions.  The
entire prototype and selector were removed by forward patch; No.1+No.2 remain.
This does not prove integer IDs are universally bad in a native/C++ linker. It
proves that adding a second ID projection to this Python merge architecture is
not an optimization.  Reconsider only if a future frozen-plan representation
uses IDs natively rather than wrapping existing Python objects.

## No.5 Read-only mmap input lifetime

### Code Change

Prototype read-only mmap for explicit `.pco` paths so the coordinator does not
first copy all 343,526,026 encoded input bytes into Python `bytes`.  The packed
validator reads the mapping directly and the driver closes every mapping after
the image is complete.  The ordinary `read()` arm remains the control.

### DENIED — incomplete

The candidate passed 126 focused tests, including mapping cleanup and full
packed/incremental/link boundaries.  It never obtained an uncontaminated
three-pair measurement: four sequential external `/tmp/pcc-no71-profile`
`gc3probe{,2,3,4}_pcc2` jobs started without taking the repository performance
lock.  The improved A/B runner detected each one before or after a sample and
aborted instead of reporting contaminated numbers.  The only clean warmup in
the final attempt was control 47.54 seconds versus mmap 48.16 seconds, which
is not acceptance evidence.

With no proven speed or memory win, the mmap selector, buffer widening and
tests were removed.  This denies that implementation, not the broader
streaming goal: assembly-worker results and final regions can still be
streamed without changing the packed input's access locality.

## No.6 Reuse packed validation summaries and avoid ordinary special-table materialization

### Code Change

During packed semantic validation, retain the set of input symbol indices
targeted by relocations.  Reuse it in `_inspect_link_input` instead of walking
every relocation again.  In the special-section validator, return immediately
for ordinary sections instead of first converting every raw relocation record
to a giant tuple that is only needed by mod-init, unwind and stack-map tables.

### CONFIRMED

After explicit authorization, the remaining `/tmp/pcc-no71-profile` probe5
process groups were terminated without deleting their outputs.  The clean v2
A/B then completed.  Control and candidate focused gates passed 95 each, the
candidate adjacent boundary passed 124, every executable and `--help` output
matched, and source/archive receipts stayed equal.

```text
pair   control/candidate wall   wall speedup   user speedup   candidate/control instructions   cycles   RSS
1      50.85 / 48.58 s          1.0467x        1.0485x        0.9556                           0.9534   0.9975
2      58.98 / 49.53 s          1.1908x        1.0642x        0.9575                           0.9452   0.9971
3      50.75 / 79.67 s          0.6370x        0.9164x        0.9713                           1.1424   0.8318
```

Wall/cycles contain a severe third-pair system outlier, so no stable wall
speedup is claimed.  The load-independent result is directional in every
pair: instructions fall 4.44%, 4.25% and 2.87%.  The change removes an actual
ordinary-section relocation tuple materialization plus a redundant inspection
scan, adds no policy or semantic bypass, and keeps special-section validation.
It is accepted narrowly as an approximately 3-4% instruction reduction.  The
selector was removed and the summary route is the sole packed path.

Linker-local optimization stops here.  Frozen-plan process parallelism and
further streaming are not implemented in this round because No.75 attributes
583.303 seconds to IR-to-assembly native emit and only 118.087 seconds to the
owned assembler/linker.  The next optimization owner is the emit phase, not
another linker micro-candidate.

## No.7 Thread-parallel per-section relocation work, input loading and object-free runtime stack-map tables

### Code Change

A sampled mid-size pcc1 link (the `pcc.backend.macho_link`/`macho_exec`
closure, 2026-12-04) spent its main thread as follows: runtime stack-map
transcoding 29%, `OwnedMergedSourceView` construction 21%, input relocation
reads 11%, runtime-table validation 7%, input `.pco` decoding 6%.  Each of
these is either independent per section/input or a per-row Python-object
walk:

1. `OwnedMergedSourceView` validates, normalizes and packs each merged
   section's relocations, and `link_relocatable_native` reads each placed
   input section's relocations, on the ordered link pool
   (`macho_parallel.ordered_parallel_map`), replaying results in serial
   order (5ddd478b2).
2. `macho_internal_inputs.load_ordered_link_inputs` reads and decodes the
   ordered `.pco`/assembly inputs on the same pool for both the in-process
   owner and `owned_link_driver`.
3. `transcode_runtime_table` checks the frame, deduplicates live sets under
   one integer key, allocates the output once at its exact size and writes
   rows with native stores; malformed input defers to the unchanged
   record-at-a-time reference for its first error.  `validate_runtime_table`
   reduces each live set to its deepest slot and merges rare rows into the
   record walk instead of building tuples and a dictionary.

`macho_parallel.cpu_bound_link_jobs` keeps all of this inline on a GIL-bound
CPython host, so the Stage1 host link gains only the object-free table work.

### Validation

Serial/parallel byte and diagnostic equality with forced workers
(`tests/python/test_macho_section_parallel_link.py`); transcoder equality
with the reference on random tables and on 20 malformed shapes; validator
equality with the materializing walk on 7,200 random corruptions covering
every error (`tests/python/test_precise_stackmap_runtime_table.py`).  On the
captured 197-input link of the linker closure, CPython links before and after
the change wrote the same executable (sha256 `7a8861113f3d838d...`).

### Result

Commits 5ddd478b2, 86086bc2d and b0caeb25a.  The A/B input is one captured
deferred link: host pcc compiled a `linker_main.py` entry for
`pcc.backend.owned_link_driver` at control 81a6b8097 and kept its 197 `.pco`
inputs, internal-input manifest and runtime archive.  Each arm is that entry
compiled by host pcc from a snapshot (control 81a6b8097; candidate with the
three commits), run as `linker --internal-input-manifest ... --archive ...`
with `PCC_MACHO_LINK_JOBS=8`, under the shared performance lock, in rotating
order ctl/candidate/ctl over five pairs (local Mac, 2026-12-04):

```text
arm         runs   wall median (range)       user median   max RSS median
control     10     60.39 s (59.05-64.71)     62.91 s       957 MiB
candidate   5      37.88 s (33.91-41.58)     76.47 s       1043 MiB
```

Every pair favors the candidate (control/candidate wall 1.517, 1.750,
1.590, 1.553, 1.696); same-pair control/control spread is 0.6% median and
2.8% maximum.  All 15 executables are byte-identical to each other and to
both CPython links (sha256 `7a8861113f3d838d...`).  Wall falls 37%; CPU rises
22% and peak RSS 9% because more work runs concurrently.  The frozen No.75
464-input Stage2 link (`scripts/run_pcc_link_ab.py`) was not rerun for this
round.

The candidate's own sampled link (main thread 33,353 samples) leaves the
largest owners in single-section work: one merged section dominates the
relocation count, so its `OwnedMergedSourceView` item (8,589), final-link
row packing (6,446, of which arena `get_unchecked` method calls 4,796),
serial `_prepare_executable_image` (6,428) and the main thread's share of
relocation reads (5,368) remain on the critical path.

## No.8 Row kernels for final-link packing and packed relocation reads

### Code Change

Two per-row loops from the No.7 candidate's sample, each rewritten without
per-row method calls, attribute lookups or field tuples:

1. Final-link rows (5e73ec2cb).  `_pack_final_link_relocation_rows` and
   `OwnedMergedSourceView._section_relocation_index_list` read the
   `CompilerIntArena` words through `native_address()` and integer loads,
   write the 12-byte rows into one exact allocation, and build radix order
   keys in raw storage, instead of one generic `get_unchecked`/`append`
   method call per word.
2. Packed relocation reads.  `macho_link._packed_relocation_records` reads
   each 44-byte `.pco` relocation record in place, shares one key per
   target section and constructs only the `Relocation`, in the reference
   link order.  A row it does not prove (missing symbol, an index outside
   the name or section table) returns None before its record is built, and
   `_read_relocations` replays the section through the unchanged reference
   loop and its diagnostics.

The No.7 candidate's main thread spent 8,009 samples in `_read_relocations`;
5,208 of them were waits in `pcc_thread_safepoint`.  Young collections are
scheduled every `py_gc_threshold0` (2,000) tracked allocations and stop
every link worker.  Each relocation allocated a nine-field tuple and, for
section targets, a fresh section-key tuple beside its `Relocation`; the
whole sampled link spent 7,032 samples in `collect_impl`, 3,578 of them
reached from `Relocation` construction.

### Validation

Row kernels: IR checks without generic arithmetic or method calls, a native
execution against `struct.pack` and the radix order on 3,004 rows
(`tests/python/test_native_object_fastpath.py`).  Relocation reads: equality
with the reference loop for all three storage orders, the four deferral
diagnostics, an IR check without generic arithmetic, attribute lookup or
tuple construction, and a native execution on 2,004 rows with a u64 offset,
negative addends and absent target offsets
(`tests/python/test_macho_packed_relocation_call.py`).  On the 197 captured
inputs CPython gives identical records for 576 sections and 1,148,087
relocations, none deferred.  The 80 `test_macho_*`, `test_native_object*`,
`test_owned_link*` and `test_precise_stackmap*` files pass (2,718 tests)
except `test_precise_stackmap_table_policy.py`, whose three failures
(default executables still carry `__pcc_stackmaps`) predate this round.
That sweep also found that No.7's object-free runtime-table validator no
longer read function rows through `_take`, which
`test_macho_runtime_validation.py` pins for wire instrumentation; the
function loop reads through `_take` again.

### Result

Same protocol as No.7 (captured 197-input link, `PCC_MACHO_LINK_JOBS=8`,
rotating ctl/candidate/ctl over five pairs, shared performance lock, local
Mac, 2026-12-04).  Every executable is byte-identical
(sha256 `7a8861113f3d838d...`).

```text
round            arm        runs  wall median (range)     user median  max RSS median
row kernels      control    10    38.52 s (36.37-46.37)   77.25 s      1013 MiB
                 candidate  5     35.19 s (30.79-36.65)   70.71 s      1049 MiB
relocation read  control    10    32.55 s (30.83-35.13)   69.11 s      1020 MiB
                 candidate  5     33.34 s (29.61-34.66)   63.03 s      1101 MiB
```

Row kernels: the candidate wins every pair on wall (8.6% median) and user
time (8.5%), but same-pair control/control wall noise is 8.1% median and
12.2% maximum, so the wall gain is inconclusive; user-time noise is 4.7%
median.  The main thread's `_packed_final_link_section_rows` falls from
6,446 to 1,738 samples.

Relocation reads: wall is unchanged within noise (3 of 5 pairs, control
noise 4.8% median).  User time falls 8.8% and the candidate is below both
controls in every pair, against 3.1% median user-time noise.  The read
runs on the link pool, so it was not the wall-clock critical path; the
remaining serial owners (the dominant merged section's
`OwnedMergedSourceView` item and `_prepare_executable_image`) set the wall.
Collector policy (young collections that stop all workers every 2,000
tracked allocations) was not changed in this round.

## No.9 Row windows for the dominant merged section and weighted link-pool partitions

### Code Change

After No.8 the main thread of the captured link waited 5,300 samples in
`thread_join` inside `link_relocatable_native`'s relocation-read map, and
spent about 3,600 samples alone on one `OwnedMergedSourceView` item: the
merged `__TEXT,__text` holds 1,129,113 of the 1,148,087 relocations (98.3%),
so its validation (1,863) and packing (1,695) were one pool item.  The read
map split 576 input sections into equal item counts; per-worker loads ranged
from 109,659 to 200,240 relocations.

The candidate (not committed):

1. `ordered_parallel_map(..., weights=...)`, a contiguous partition by
   cumulative weight with the same result order and lowest-failure
   diagnostic;
2. sections with at least 65,536 records validated and packed as row
   windows, one per worker.  Each validation window claimed its offsets in
   its own bitmap; disjoint claimed spans excluded duplicates across
   windows, and any failure replayed the section serially.  Packing windows
   concatenated to the serial rows;
3. the relocation-read map weighted by relocation count.

Focused tests (weighted bounds, windowed view equality with addends,
SUBTRACTOR pairs, section targets and a proven prefix, cross-window
duplicate and cross-section diagnostics) and the 80 link-subsystem test
files (2,726 tests) passed.

### DENIED

Same protocol as No.7 and No.8 (local Mac, 2026-12-04), against the No.8
candidate; all 15 executables are byte-identical (sha256
`7a8861113f3d838d...`):

```text
arm        runs  wall median (range)     user median  max RSS median
control    10    29.66 s (28.23-31.74)   61.00 s      959 MiB
candidate  5     32.85 s (30.47-36.30)   75.58 s      930 MiB
```

Wall rises 10.8% (the candidate wins 1 of 5 pairs; control noise 2.8%
median) and user time 23.9% (above both controls in every pair; noise 2.5%).
One sampled run of each explains it: safepoint samples over all threads rose
from 12,302 to 65,696 and `collect_impl` from 2,849 to 8,536.  The validation
windows took 9,788 samples over all threads, against 1,863 for the serial
item, and top-of-stack `_dict_get_gc0_locked` grew by 1,646: eight threads
reading the shared name and section dictionaries take their locks, and every
young collection one of them triggers stops all eight.  The read map's join
wait did not move (5,300 to 5,104).

Under the current runtime, splitting allocation- and dictionary-heavy
per-row Python work over more threads multiplies stopped-world pauses and
lock traffic instead of dividing the work.  Row parallelism for this owner
waits on that runtime cost (young collections that stop every thread,
locked reads of shared dictionaries), or on per-row work that neither
allocates tracked objects nor reads shared dictionaries.
