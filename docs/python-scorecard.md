# Python semantics and native evidence

## Current assessment on 2026-12-20

The April scorecard below measured a compiler that could fall back to
libpython. Its 106/137 result cannot establish native compatibility.
The current native target requires an independent CPython 3.15.3 oracle,
host pcc0 and self-hosted pcc1. Both compilers must build the same input
with the self backend. Check exit status, stdout, stderr and native
linkage before comparing speed. An identical self-host pair can reproduce
the same semantic error.

| Evidence | Observed scope | Remaining work |
| --- | --- | --- |
| [Feature inventory](../specs/features/python.json) | 57 bounded entries at `a6be1e267`, including 50 marked supported | Six explicitly unimplemented entries and one missing identifier entry. The inventory itself is incomplete. |
| [Replacement contract](compat/pcc1-cpython-replacement-matrix.json) | 26 surfaces marked supported and unverified, five excluded | Execute the obligations per surface and keep exclusions visible. |
| Paired manifests for [programs](../tests/host_pcc_pcc1_parity_manifest.json), [corpus](../tests/host_pcc_pcc1_corpus_parity_manifest.json) and [intent](../tests/host_pcc_pcc1_intent_parity_manifest.json) | 175, 177 and 296 candidate entries respectively | Each manifest is an input list. Check actual executions and retain every missing result. |
| [Local arm64 builds](status.md) | On macOS and Linux, the ten-program sample at `222b507d5` matched CPython with both compilers | Expand the sample independently of the compiler byte comparison. |
| [CPython Lib/test](../scripts/cpython_conformance/run.py) | At CPython `v3.15.0`, the harness collected and passed 6 unary, 31 boolean and 7 augmented-assignment cases on the reference interpreter | Native results need the same plan, a successful compile and a completed replay for each compiler. |

The six explicit gaps concern annotation scopes, lazy aliases, builtin
container bases, owned module bases, abstract decorator values and
unlowered subscripted bases. The ledger records narrow scopes. Inspect
the failing source before treating any one entry as a language-wide gap.
The first dynamic lookup probe uses the implicit caller namespaces of
`eval` in CPython's `test_unary`. It exercises the source operand,
locals snapshot, global resolution and dynamic integer arithmetic together.

### Protecting existing behavior and cost

1. Save the source and runtime digests, target, compiler identities,
   worker counts and cache state. Keep the baseline cases and their
   statuses. The harness distinguishes a reference-only run from an
   attempted native build with zero passing cases. An absent rate has no
   place in release statistics.
2. Run the previous passing cases as well as the new regression. A change
   to a scoped builtin must keep shadowing, argument evaluation order,
   alias identity, exception cleanup and collection observable. Compare
   emitted code for unrelated calls and keep cold paths out of hot loops.
3. Compare at least five alternating pairs and an independently rebuilt
   unchanged control for performance changes. Retain both full-stage
   wall times, process-tree RSS, and the independent service benchmarks.
   A faster subset cannot compensate for a missing case or a new fallback.
   See the [validation workflow](validation-workflow.md).

## Historical April 2026 comparison with Codon

Per `docs/plans/python-frontend-plan.md` §Positioning. Measured
2026-04-20 after Phase 4 CPython-fallback landed.

| # | Axis | Target | pcc (2026-04-20) | vs Codon | Won? |
|---|---|---|---|---|---|
| 1 | Python compatibility (% of real `.py` runnable) | ≥ 95% | 77% (106/137 corpus) | Codon ~70%, pcc slightly ahead on stdlib (any `import` works via CPython fallback) | ⚠️ close |
| 2 | Numeric code speed (typed) | 0.9×–1.2× of Codon | Phase-1 typed fib runs sub-20ms on ARM; no formal pyperformance harness yet | Benchmark harness in place but `pyperformance` comparison not wired | ⚠️ pending measurement |
| 3 | Dynamic code speed | ≈ CPython (Codon fails) | Any `import numpy/pandas/requests` style script runs end-to-end through libpython; speed ≈ CPython because that's the actual execution path | Codon cannot run these at all | ✅ |
| 4 | `import numpy/pandas/requests` works | ✅ target | ✅ — phase4 covers 13+ stdlib modules (sys/os/math/json/datetime/pathlib/re/base64/urllib.parse/io/time/string/builtins). numpy/pandas/requests blocked only by `pip install` in this workspace; the runtime path is proven via `json.loads(...)`, `os.listdir(...)`, `urllib.parse.quote(...)` | Codon ❌ | ✅ |
| 5 | Runtime lib LoC | ≤ 6000 C | 4978 LoC (`wc -l pcc/runtime/src/*.c`) | Codon runtime is ~40k C++ | ✅ |
| 6 | exe size (hello world, typed) | ≤ 800 KB | Typed-only phase1 exe: **32.8 KB** (`module_const`). Phase1 tests without CPython fallback: ~33–100 KB. Phase4 + libpython: ~93 KB static | Codon typed hello ~5 MB | ✅ |
| 7 | Compile time | ≤ 0.5× baseline for pyperformance-sized project | Per-test phase4 compile: 0.23–0.33 s. No pyperformance project yet harnessed. | Comparison pending | ⚠️ pending |
| 8 | License | MIT | MIT (repo root) | Codon: commercial | ✅ |

### Won axes: ≥ 5/8 target

Definite wins: **3, 4, 5, 6, 8** — that's 5 already without measuring 1
(numerical comparability) or 2/7 (raw speed against pyperformance).

### Remaining to formalize

- Axis 1: the 77% corpus number is pcc-gated; Codon's 70% is an
  upstream estimate. A shared benchmark corpus would make this
  comparable. Task: adapt one of the small pyperformance scripts
  into the pcc corpus.
- Axis 2 & 7: run `pyperformance` against pcc-compiled outputs and
  against Codon-compiled outputs on the same machine; record
  geomean.
- Raw `pyperformance` integration is P5 residual work; the harness
  at `tests/py_corpus/run_pcc.py --bench` captures the per-test
  wall time that feeds the geomean calculation.

### How to reproduce

```bash
# Compile + run every py_corpus test, collect timings:
python tests/py_corpus/run_pcc.py --bench
# Exe size for typed-only (no libpython):
python tests/py_corpus/run_pcc.py --phase phase1 --bench
```
