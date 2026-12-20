# Runtime and compiler research directions

Sections 1–4 reconstruct the October 9 discussion. Sections 5–12 collect
ideas from October 18. Dated measurements in sections 6, 9 and 10 describe
the current evidence separately from the original proposals.

Sections 1-4 preserve four technical directions and the safety contracts needed
to resume them. The original research artifacts, candidate patches, and test
evidence were unavailable during reconstruction. This document does not restore
their exact contents or establish the status of the current implementation.
Unverifiable historical pass counts and performance figures are omitted.
The gates below are proposed future work, not completed checks.

## 1. Internal lifetime verification inspired by Mojo

Use function-local dataflow and explicit call contracts inside PCC without
changing ordinary Python syntax or observable semantics. Start with a shadow
verifier that diagnoses ownership errors without changing generated code.

Safety contracts:

- Track owners, borrows, roots, leases, and moves across normal and exceptional
  control flow. Detect missing and duplicate cleanup, including at joins.
- Prove object liveness, address validity, and container-slot validity
  separately. An owned strong reference does not prove uniqueness or exclusive
  mutation rights.
- Before removing retain/root operations, describe whether a call captures a
  reference, returns a borrow, re-enters user code, changes an address, or
  suspends. Include closures and values that cross `await` or `yield`.
- Preserve aliases, late-bound closure cells, weak references, finalizers, and
  resurrection. Insufficient proof keeps the existing managed path; it must
  not reject otherwise valid Python.

Next gates: recover or explicitly reimplement the verifier in isolation; review
its state transitions; test positive cases and deliberately invalid generated
IR for normal, exceptional, and suspension paths. Establish native semantic
coverage across all five GC backends before enabling any resulting optimization.

## 2. Scope-owned buffers inspired by Confined Pools

Prioritize a waitset-owned event buffer that can be reused across waits.
Short-lived string scratch storage and temporary big-integer output slots are
separate later candidates, each requiring its own escape analysis.

Safety contracts:

- Reuse storage only after the wait or cancellation has completed and the
  backend no longer retains a pointer into it.
- Define ownership through unlock, re-entry, allocation failure, cancellation,
  and destruction. No concurrent borrower may observe recycled storage.
- Do not assume that virtual-thread pinning proves stable carrier affinity.
  Keep the proposed ownership tied to the waitset or call scope.
- Results that outlive a scratch scope need independent storage. A temporary
  output slot is stack-eligible only when the callee does not retain its address.

Next gates: review buffer lifetime and backend pointer retention; exercise
re-entry, cancellation, exceptions, concurrent waits, and thread migration in
native tests. Measure allocation counts, end-to-end throughput, tail latency,
and peak memory on frozen inputs. A simulation or external allocator
microbenchmark cannot establish PCC runtime gains.

## 3. Gateway cleanup and suspension paths

Investigate repeated exit-path root cleanup and function-construction error
handling as sources of excessive generated IR. Consider shared or bulk cleanup
only where it preserves the original ownership operations and their order.

Safety contracts:

- Preserve root coverage and the required cleanup order on normal, exceptional,
  cancellation, and generator-close exits.
- Keep values needed after suspension alive in persistent state. Do not treat
  suspension as final function exit or release a value needed on resumption.
- Preserve exception propagation and observable finalizer behavior; smaller IR
  alone cannot demonstrate equivalence.

Next gates: review the combined cleanup/suspension changes against one exact
baseline; check generated control flow and ownership balance; execute native
normal, error, cancellation, and resume paths across the five GC backends.
Then compile, link, and run the representative gateway application. Report IR
size, compile time, and runtime behavior separately, including any timeout.

## 4. Warm cache checks and runtime build usability

Investigate unnecessary directory scanning before program-cache lookup.
The proposed direction is to validate actual dependencies and import-resolution
context together with compiler and runtime identities, rather than recursively
scanning unrelated files beside the entry script.

Safety contracts:

- Reject cached results when changes to dependencies, import resolution,
  compiler options, or the matching runtime invalidate them. Avoiding work must
  not weaken invalidation.
- Keep cold-build and cache-hit paths distinguishable. Attribute startup,
  validation, compilation, linking, and execution costs separately.
- Provide concise runtime-build progress and an explicit preparation entry;
  reserve internal pass timing for requested diagnostics.
- Distinguish source-development instructions from installed-package usage.
  Discover the matching runtime archive automatically in the normal workflow
  and report missing or incompatible artifacts clearly.

Next gates: restore or reimplement the candidate with dependency and
import-resolution invalidation tests; verify cold builds and repeated cache
hits using the actual supported entry points and packaging layouts. Measure
the full path on each target platform instead of transferring timing claims
between machines.

## Evidence required to resume

Freeze the baseline, candidate, inputs, effective options, compiler, runtime,
and cache identities. Keep host-model tests, IR/object checks, native execution,
and performance measurements distinct. Preserve raw outcomes and explicitly
record failures, skipped gates, and timeouts. No production-readiness or
performance claim follows from this reconstruction alone.


## Concepts from other ahead-of-time compilers (sections 5-12)

Only concepts are taken, restated in Python and pcc terms; pcc keeps ordinary
Python semantics and adopts no other language's rules or idioms. Sources, read
2026-10-18: `vercel-labs/tsc-ts` at `9ab9e28` with its compiler's contract
packages, and the draft `oven-sh/bun#45631` at `2217cacf7`. Neither publishes
evidence that transfers to pcc's speed; every gain below has to be measured in
pcc.

Shared rule: a contract is opt-in. The compiler proves it or rejects the
annotated code with a diagnostic that names the violating path. Unannotated
code keeps the current managed path, so insufficient proof never rejects
otherwise valid Python (section 1's rule). Under CPython the markers are inert
`typing.Annotated` metadata or no-op decorators.

Measured owner (`docs/status.md`, Stage2 throughput): in a pcc1 export replay,
self time was 46% GC roots/barriers, 18% allocator, 13% refcount and 6% TLS.
An imported-name constructor call with keywords cost 17 s per million calls,
5 s positional and 1 s for a same-module call (CPython about 1 s).

## 5. Program-lifetime classes

Concept: instances of a marked class live until the process exits, so the
compiler emits no reference counting, no cycle tracking and no root
registration for values statically known to be such instances. pcc already has
the runtime half: an immortal bit in the object `flags` word
(`pcc/runtime/include/py_runtime.h`) and `pcc_gc_immortalize`. Codegen still
emits refcount and root operations for these values. Immortal values need no
stack-map slot and no registered-slot protocol, which shrinks stack-map steps
1 and 4. Candidates are the compiler's own long-lived objects (AST nodes, IR
values, type and symbol records).

Safety contracts:

- No `__del__` in the class or any subclass; executable builds only; inert
  under CPython and for `import pcc` library use.
- Weak references to instances stay valid because the object stays alive;
  finalizer and resurrection behavior is unchanged because there is no
  `__del__`.
- A relocating backend allocates these objects in a non-moving space; all five
  backends treat them as permanently live and their outputs stay equal.
- Memory is never reclaimed: bound per-worker peak RSS and give any
  long-lived process a restart policy.

Next gates: measure in a pcc1 profile the refcount and root-protocol share
attributable to the candidate classes, and the RSS growth. Prototype one class
family behind an option; check IR for absent refcount and root operations on
typed values; execute natively under GC0-GC4; compare Stage1 time and peak RSS
on frozen inputs.

## 6. Interprocedural may-raise and may-allocate summaries

Concept: compute bottom-up over the call graph which functions can raise and
which can allocate; a caller of a cannot-raise function drops the exception
check, and a call to a cannot-allocate function is not a GC safepoint. pcc has
only the local `_expr_cannot_raise`
(`pcc/frontends/python/codegen/cpy_call_lowering.py`) and `may_raise` on low IR
values. Codegen has 382 `_emit_post_call_err_check` call sites; each check is a
`py_err_occurred` call plus a branch and possibly a cleanup block
(`exception_lowering.py`). One summary serves both exception-edge removal and
stack-map step 2 (safepoint pruning).

Safety contracts:

- Cannot-raise needs no `raise`, no allocation (MemoryError), no fallible
  operation (division, indexing, attribute miss, bignum promotion, user
  `__hash__`/`__eq__`) and no re-entry into user code.
- A decref can run `__del__`, which can allocate and collect; a function that
  may release a finalizable object is may-allocate.
- Recursive call-graph components are may-raise (RecursionError).
- A call that delivers pending signals (KeyboardInterrupt) is may-raise.
- Dynamic dispatch, live imports and cpython-compat calls are may-raise and
  may-allocate.

Next gates: compute the summaries in a shadow pass and report, on the real
closure, the share of call sites proven non-raising and non-allocating before
changing codegen. Then drop checks behind an option, add native tests for each
excluded case (MemoryError injection, `__del__` during decref, recursion,
signals), run GC0-GC4, and measure dynamic `py_err_occurred` calls and Stage2
phase time.

### Static call sites on macOS arm64, 2026-12-20

On the local snapshot `9105229b6406fb350bba4e0416a45c8733d7bed4`, the
[read-only census](../../scripts/research/runtime_effect_census.py) found
7,772,599 BL and 76 BLR instructions in the 833 pre-link objects. The runtime
receipt verified all 184 IR inputs. Of 15,290 definitions, 412 unique external
functions met the acyclic scalar read-only filter, including one transitive
case. Only 15 of those functions were unambiguous targets of compiler calls.
They account for 71,804 static sites (0.924%), mostly `py_obj_type_tag`
(50,991), `py_func_slot_has_native_entry` (10,615) and `py_tuple_len` (8,759).

Run this on each retained set with the matching runtime archive receipt.

```sh
uv run python -m scripts.research.runtime_effect_census \
  "$STAGE/objects" "$RUNTIME.a.provenance.json" --modules 833
```

The two reports had identical SHA-256
`5a9c2e703ac46605f075d0fdf39eafd8b1dfe95a9dfbfbd41660a1ccbe1c410d`.
The filter rejects writes, atomics, indirect calls, unknown definitions,
back edges and recursive components. It assumes valid emitted IR and excludes
weak references and program overrides from attribution. Static counts give
no dynamic time estimate. Keep every exception check and stack map until
independent proofs cover pending errors, implicit polls, instrumentation
and liveness. The historical multi-collector proposal above predates the
single-collector contract.

## 7. Closed-world write-escape proof for module and builtins bindings

Concept: a binding that no code in the closed world can write after module
initialization behaves as a constant, so reading it can bind statically; a
construct the analysis cannot see through turns the optimization off for the
affected modules or the whole program.

In pcc, imported names in managed modules are live bindings (`_emit_name`
checks `live_import_name_slot` first), and
`tests/python/test_live_import_namespace_rebinding.py` requires live semantics
for `globals()` writes, module attribute assignment, deletion through the
namespace, `global` deletion and definition rebinding.
The [layer1 constants regression](../../tests/python/test_fallback_baseline.py)
passed alongside the live-rebinding checks on the current local source.

A (module, name) binding is write-free when the closed world has:

- no module-level rebinding after the first definition and no `global` write
  or delete in any function;
- no `mod.name = ...`, `del mod.name`, `setattr`/`delattr` whose target can be
  the module;
- no `globals()`, `vars()`, `__dict__`, `exec`, `eval`, `importlib.reload` or
  `sys.modules` write that can reach the namespace;
- no escape of the module object to libpython, cpython-compat or unknown
  callees.

Any future direct call must prove both the original callable identity and
the absence of a write on every path to the call. Builtin lookup also
depends on the module's builtins dictionary. A stable binding alone says
nothing about the mutability or lifetime of its referent.

Safety contracts:

- Every shape in the live-rebinding test still takes the live path and
  produces the same output.
- Import cycles: a name read before its defining module finishes initializing
  keeps the live path.
- Identity is preserved: the bound object is the module attribute itself.

### Import census on 2026-12-20

The [source census](../../scripts/research/import_binding_census.py) reads
the module paths from an actual compiler worker manifest. Run it from the
checkout while the original frozen input files are available.

```sh
uv run python -m scripts.research.import_binding_census "$MANIFEST" --modules 834
uv run pytest -x tests/python/test_import_binding_census.py
```

For the retained 834 modules at `222b507d5` the ordered source digest was
`6b25611063bbff861ffe8e45dfb3ad91b418ca14b6ee9c922ad054d98c7a62a0`.
There were 17,006 calls spelled with the name of an unconditional top-level
from-import. The scan counts syntax, including shadowed or unreachable
calls. Of those, 3,083 lacked a local blocker in this model.

| Provider declaration | Sites without a local blocker | Of those, calls with keywords |
| --- | ---: | ---: |
| Function | 2,300 | 421 |
| Class | 783 | 18 |

The conservative graph put 328 modules in cycles. Sixteen module objects
escaped through observed aliases. The scan also found registry access in
27 modules, namespace access in 35 and nested imports in 343. These
categories overlap. Aliases through containers, callbacks, dynamic imports
and extension code can hide further writes. **All calls retain live lookup.**

Before changing code generation, follow escaping objects across calls and
model initialization order. Challenge the result with writes through an
alias, deletion, replacement of a registry entry and cyclic import. Compare
identity, exceptions and cleanup with CPython using both compilers. Measure
the affected calls and the full stages only after those checks pass.

## 8. Opt-in checked contracts with located diagnostics

Concept: a promise the programmer writes is either proven or rejected at the
line, with the path that breaks it. In pcc, degradation to dynamic lowering is
silent, and the fallback ratchet (`tests/fallback_baseline.json`) counts it per
module after the fact. Recent cases: a module-level set lost its type under
pcc1, mixin attributes aliased host slots, and a `-> None` export degraded to
`("dyn",)`.

Proposal: `typing.Annotated` markers on compiler hot code: native-only
function (no py_cpy, dyn or live-call fallback), fixed-width field (i64),
cannot-raise (section 6) and program-lifetime class (section 5). A violation is
a compile error naming the operation that falls back. Only annotated code can
be rejected, and host pcc0 and pcc1 must report the same result.

Next gates: the native-only marker on a few functions that profiles name as
hot; diagnostics checked on deliberately broken examples; a ratchet that the
marked functions stay clean in host and pcc1 builds.

## 9. Per-stage host/pcc1 oracle with first-divergence attribution

Concept: compare every compiler stage against an oracle on a large corpus, and
count a unit whose earlier stage already differs apart from later-stage
differences. pcc's oracle pair is host pcc0 and pcc1 compiling the same source.
Today's comparisons are ad hoc (the assembly shape diff that found pcc1
emitting no managed reloads), and many tests pin IR text.

Proposal: dump drivers for AST, typed IR, post-pass IR, assembly and stack
maps; run host pcc0 and pcc1 on a frozen corpus; attribute each drift to the
first differing stage and classify it with the AGENTS.md drift categories.
Limits: a same-source oracle catches self-host miscompiles, not frontend logic
errors, and every dump must be deterministic.

The [artifact reader](../../scripts/research/compare_bootstrap_artifacts.py)
now compares retained indexed builds without executing the compilers. Supply
two independent runs of the host compiler for a determinism control. Freeze
the same source location, runtime, target, cache policy and module order.

```sh
uv run python scripts/research/compare_bootstrap_artifacts.py \
  --host "$STAGE1" --control "$REBUILT_STAGE1" --native "$STAGE2" \
  --modules "$MODULE_COUNT" --programs "$LANGUAGE_CASES"
```

Each capture has `fe/ast/module_N.json` and `objects/module_N.direct.pco`.
Nonempty intermediate dumps under `objects` use the same prefix and
`.pre.ll`, `.ll`, `.pidx` or `.s`. A capture on just one side is incomplete.
The first differing file per unit is reported with hashes and byte offset.
Absent optional dumps and empty LLVM placeholders have no comparison credit.
An object difference may originate in an earlier unobserved pass.

Program directories use `N-CASE/program.py`, `pcc0.out` and `pcc1.out` with
the process-tree sampler's `result.json`, `stdout` and `stderr` under each
of `cpython`, `pcc0`, `pcc1`, `pcc0-exec` and `pcc1-exec`. Record one JSON
object per line in `observations.jsonl` with `case`, `status` (reference exit
code) and SHA-256 digests under `source`, `pcc0` and `pcc1`. Comparing both
executions with CPython catches identical binaries with a shared error.

On macOS arm64 at local snapshot `95d68cd51`, all 833 retained AST and object pairs matched
and the ten language cases agreed with CPython. The retained pair had no
second host capture or intermediate IR evidence. Complete-image identity,
native linkage, memory and elapsed time remain separate bootstrap gates.

### Retained arm64 builds on 2026-12-20

The local snapshot at `9105229b6` used CPython 3.15.0 for the host and
the native Stage1 compiler for Stage2. Both used the self backend and
disabled frontend and object caches. On macOS all 833 ASTs and 833 target
objects matched. The final 491,719,960-byte compilers shared SHA-256
`8afa862ccda01e3d94e096ce61c9c795985981e9c983418f1b547eed8cac191e`.
Linux retained only the second stage's intermediate files. Its final
316,816,140-byte compilers shared SHA-256
`da329509b05e91a2c124fdcc427e53e444c43de7b3ac950a9dd1170adfc03512`.
Both target pairs passed a full byte comparison. In the separate ten-program
corpus, each compiler produced identical executables on its own target, and
the exit codes and both output streams matched CPython.

This run had no second host capture and no nonempty pre- or post-pass IR
captures. The per-module comparison covers only the observed representations.
See the [stage table](../status.md) for the remaining performance gaps.

The follow-up at `222b507d591ba91abe0b0eb0d12a9705a88c1e5c` retained the
Stage1 and Stage2 representations on **both** targets. In each comparison
834 of 834 ASTs, 834 of 834 target objects and all ten program results
matched. Native smoke and the separate compiler byte comparisons passed.
The reader had no second host control or intermediate IR in this capture.
The corpus bounds the public behavior comparison. A deterministic compiler
can still reproduce the same erroneous program twice.

| Target | Bytes per compiler | Shared SHA-256 within the target |
| --- | ---: | --- |
| macOS arm64 | 492,933,608 | `eb6219f66843ce49605f0ec098fd032e5d921ff4859c1647af6a7653108ed441` |
| Linux arm64 | 317,700,132 | `f43e4bd6d94eb1be36d5ae29c7102bb8785eb919f75390596469182b47ab159d` |

### Local arm64 audit on 2026-12-20

The next complete capture for [#200](https://github.com/allstoalls/pcc/issues/200)
used `a32b8b81b0dd555bf25a04e7234288d8fce691f2` with compiler tree
`7ddb74c66bd6134fead2127ab8a259d9387b3ab4`. Both stages used the self backend,
the same frozen sources and configuration, disabled frontend and object caches,
ten worker slots and a 16 GiB process-tree limit. Each produced 834 direct
native objects with zero assembly fallbacks. The macOS binaries linked only
libSystem. The Linux binaries were static ELF files.

| Target | Stage1 inside driver | Stage2 inside driver | Stage1 whole process tree | Stage2 whole process tree | Bytes per compiler |
| --- | ---: | ---: | ---: | ---: | ---: |
| macOS arm64 | 484.507 s | 815.833 s | 484.775 s | 843.837 s | 492,954,504 |
| Linux arm64 container | 426.865 s | 863.188 s | 427.062 s | 881.366 s | 317,725,604 |

Both clocks include smoke and parity. Whole-stage time also includes driver
startup and the existing Stage1 revalidation on a resumed Stage2. The
process-tree RSS sampler sums resident pages, including shared executable
mappings in each process. macOS peaked at 7,251,869,696 and 5,539,135,488
bytes. Linux peaked at 5,321,682,944 and 6,574,899,200 bytes. Both time
comparisons and the Linux RSS comparison failed.

| Target | Shared SHA-256 of pcc1 and pcc2 |
| --- | --- |
| macOS arm64 | `d0b1890b304e1c1a26a89bdb6689d9617342a8471dfcf0902b02ef9ea614db7b` |
| Linux arm64 | `679d03eba6539621d0ff48d4a0a21d8d668d80b18f007bc1da98bb9b91c982cb` |

On each target the byte comparison, all 834 ASTs, all 834 target objects
and the ten program comparisons passed. The capture contains no second host
control or intermediate IR. These checks cover the observed inputs only.
A later integration snapshot at `d56c8e54d` retained the original modules
and added `pcc.frontends.python.intenum_classes` and
`pcc.package.configure_header`. Stage1 passed smoke and emitted 836 direct
objects on each target in 489.999 s on macOS and 460.495 s on Linux,
including the driver. The earlier Stage2 evidence applies only to its own
834-module snapshot.

## 10. Test infrastructure concepts

These gate stack-map steps 3 and 4 and address the brittle IR-text pins:

- Collector stress over a program corpus: run every program as it is and with
  a collection at every Nth slow-path allocation, overwriting every freed
  object; a young-generation-only variant finds missing write barriers. It
  finds values compiled code still uses but the collector cannot see, which is
  the risk of removing the registered-slot protocol. pcc has collector knobs
  (`PCC_GC_DEBT_THRESHOLD`, `PCC_GC_MINOR_HEAP_SIZE`, `PCC_GC_PAUSE`) and
  allocator free-list poison, but no dedicated mode or corpus lane; whether the
  knobs can force a collection per allocation is unverified.
- Optimization expectations stated in the test program ("must not call
  `py_cpy_*`", "at most N calls to X", "code size below N") instead of exact
  IR text.
- Analysis scaling budgets: for each input shape that once blew up, the
  compile cost at size N minus the cost at size 0 must stay under noise plus N
  times a per-item budget, in instructions and peak bytes. pcc's history
  supplies the first shapes: dominator OOM on a 72k-block module, 27-minute
  stack-map scans, quadratic text-key recovery, dictionary lookups during
  filling.
- Variant equality: the same corpus under IR passes on/off, stack-map tables
  on/off, inline error edges versus the text oracle, GC0-GC4 and the self
  backend versus the LLVM oracle must print the same output.
- A verdict ledger for known failures that fails when a verdict changes for
  better or worse, which keeps known-broken cases executed in line with the
  no-skip doctrine.
- Seeded Python program generators and mutants of existing programs, compared
  with CPython; fixed seeds guard what worked, fresh per-commit seeds look for
  new failures.
- An audit run under CPython that checks the assumptions the compiler made
  (for example section 7's write-free bindings) while the test suite executes.
- Instruction counts of common operations snapshotted and only allowed to fall.

### Repeated stack-map ranges on macOS arm64, 2026-12-20

The [host source index](../../pcc/backend/macho_host_stackmap_index.py)
reuses the integer mix of the preceding range. Each lookup still reads the
current buffer, applies the current capacity mask and charges the probes.
The [regression tests](../../tests/python/test_macho_stackmap_source_probe.py)
compare collisions, growth, callback replacement and work-limit failures.

On CPython 3.15.0, the host merged the largest 1, 4 and 16 stack-map
payloads by byte size from the 833 local Stage1 objects at `9105229b6`.
The timing covers `merge_staged_stack_map_payloads` with one output buffer
and the runtime table enabled. Each size used five alternating comparisons
and an independent copy of the unchanged source. The output bytes matched
at each size across all three arms.

| Objects | Records | Base median | New median | Control median | Wins | Control noise |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 168,833 | 0.465 s | 0.388 s | 0.464 s | 5/5 | 0.69% |
| 4 | 605,845 | 1.667 s | 1.372 s | 1.660 s | 5/5 | 0.55% |
| 16 | 1,585,630 | 4.257 s | 3.510 s | 4.245 s | 5/5 | 0.52% |

The largest output was 21,699,052 bytes with SHA-256
`f60a49d5b5ecb5e8bff02b35bf00fa669f148d5ffa89ac67787d5bf4ecb2b2cd`.
The 17.53% reduction is specific to this host merge. Whole-link time,
native compiler time and peak memory require separate measurements.

## 11. Further compiler concepts

- Entry-guarded specialization: when a function's arguments are known at most
  call sites, compile a specialized clone and check the arguments once at
  entry; any other argument takes the generic body. Annotations stay
  non-enforcing, as in Python.
- Budgeted per-site attribute caches for untyped code, keyed by class identity
  and the class-attribute epoch, placed at the sites the static call graph
  ranks hottest. Check what pcc already caches per site first.
- Feature-level runtime trimming: find which runtime features a closed-world
  program can reach and leave the rest out of the executable, with a
  trimmed-versus-whole differential as the gate. Measure first how much of a
  typical pcc executable is unreachable runtime.
- Compile constant regular-expression patterns at build time (low priority).

## 12. Lower-priority candidates

Measure before starting any of these:

- Build shared worker state once instead of rebuilding it in every worker.
  pcc frontend and preload workers each rebuild state from JSON wires
  (`preload_delta_worker.py`). Options: fork after the coordinator builds the
  closed world, with immortal objects so refcount writes keep copy-on-write
  pages shared (not available on Windows), or an mmap-able offset-based image.
- Acyclic classes (provably never on a reference cycle) need no cycle-collector
  bookkeeping: helps only backends with cycle-candidate tracking; the five-GC
  contract is unchanged.
- Exit without teardown: check whether pcc1 spends time freeing at exit;
  `atexit` handlers and stream flushes must still run.
- Compiler object layout: rarely set fields in a lazily allocated side object.
  Measure pcc IR object sizes first (a Stage2 emit once peaked at 54 GB).
- Scheduling: costliest units first and units sharing an expensive dependency
  on one worker. pcc already has size priors and RSS caps; grouping is new.
- Output independent of host CPU count: check pcc's sharding against
  fixed-point determinism.

Not adopted: compressed 32-bit object references (pcc keeps CPython's
`PyObject *` ABI for extensions and five collector layouts); enforcing
annotations or freezing built-ins by changing language behavior (pcc proves
instead); typed forks of third-party packages, which is ecosystem work that
must not displace the P0 goals.

## Related algorithm applicability review

The [ETH exact-counting assessment](eth-exact-counting-applicability.md)
(2026-10-27) records a source-pinned negative fit for current Stage1 scheduling,
native linking and stack maps; it adds no production algorithm or priority change.

## Order and current state

Recommended order: 7 (removes a measured 5-17x call gap and a red test); from
section 10, collector stress, in-program expectations and scaling budgets
(gating stack-map steps 3 and 4); 6 (feeds step 2); 5 (feeds steps 1 and 4;
measure first); 9 (replaces IR-text pins over time); 8; then sections 11 and
12 after measurement.

State at `shenming/master` `58fe18cc0` (2026-10-18): none of sections 1-12 is
in production source. The only "confined" or "Mojo" mentions under `pcc/` are
unrelated comments; model or simulation results for sections 1-2 are not
repository gains. Related work that did land: `393d7c83d` (GC4 store-buffer
membership retirement, real GC4 witness), `50b8b0979` (AArch64 packed plans
retired when stack-map tables are off), `fae9228d8` (callable publication skips
unrelated FuncDef checks) and `b00d7e918` (parallel runtime archive build).

