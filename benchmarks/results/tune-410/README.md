# Register allocation on PCC compiler modules

The [protocol](../../../docs/design/pcc-tune-linear-scan.md) and source generator were frozen
at `602d24d9e05f69531559586f87320f61e862bc07` before the first comparison.
Generation 10 used 34.89% less allocator CPU on held-out modules. The
[native self builds](#native-self-builds) both reproduced their compiler
images. Elapsed time fell by 266.494 seconds in one observation per endpoint.
Host load excluded both observations from timing qualification. The default
allocator stays unchanged.

The [selection record](report.json) includes each rejected program, checked
object hashes, raw paired observations and load windows. The host pcc0 used
CPython 3.15.3 on macOS arm64.

## Native self builds

The [self-build results](self-builds.json) cover a cold pcc0 to pcc1 build
and a cold pcc1 to pcc2 build for each elected algorithm. The two local
revisions apply the [generated patches](#the-generated-implementations) to
`602d24d9e0` and both include the deferred export fix `9a0321e4df`. Every
other frozen file matched. The self backend used six workers, disabled IR
passes and program caches, and the same threaded, atomic runtime archive.
The table excludes runtime construction. Stage times include execution checks
where indicated.

| Measurement | G1 (`9b4030e003`) | G10 (`78627d8e69`) | Change |
| --- | ---: | ---: | ---: |
| Stage1 including checks | 672.557 s | 694.756 s | +3.30% |
| Stage2 including checks | 893.896 s | 627.402 s | −29.81% |
| Stage2 compilation only | 865.601 s | 596.247 s | −31.12% |
| Stage2 compilation CPU | 2,949.209 s | 2,430.835 s | −17.58% |
| Stage2 peak compiler tree RSS | 3,852.48 MiB | 3,882.36 MiB | +0.78% |
| Stage2 background CPU | 64.97% | 31.27% | Both above 20% |

Generation 10 also failed the 180-second quiet preflight. Other phases
moved substantially, including cumulative frontend generation from 967.89 s
to 630.29 s. Those worker clocks overlap. Neither the 500-second target
nor a repeatable native speedup was established. An idle, alternating trial
with an unchanged control is still needed for a performance decision.

Each pair passed execution checks and produced byte-identical pcc1 and
pcc2 images within that generation. All four arm64 executables linked only
libSystem. All 1,407 modules matched in instruction
and block counts with zero text fallback. Across generations 1,158 PIDX
files and 1,158 PCO files differed in raw bytes. Replacing only the two
absolute source prefixes in diagnostic copies left one different module
in both formats, `pcc.backend.self_backend_aarch64_darwin_regalloc`.
The [reader](../../../scripts/research/compare_scan_self_builds.py) checks
the unmodified images before this diagnostic. Stage3 was outside this test.

The initial generation 1 run failed image parity. Its deferred native
link omitted the C API export roots for imports discovered through the
standard library's `_imp`. Relinking all 1,407 retained objects with verified
exports reproduced the first image exactly. Both endpoints then ran from
scratch with the same fix. The failed run does not enter the table.

## Ordinary Python programs

The [program records](programs.json) contain five measured instruction
counts per program after warmup. Host pcc0 compiled all eight scenarios
with each endpoint. All answers matched CPython 3.15.3. Within each program
the linked Mach-O instruction sections matched across generations. Seven
counts stayed within noise. The `objects` count was unresolved. Four
separate native deferred-link checks passed per pcc1.

The historical instruction check flagged `floats` (+243.83% for G10),
`typed_loop` (+18.99%) and `closure_heavy` (+7.38%). Both endpoints flagged
the same three. No historical baseline was reset. For attribution, the
compiler rejected the later archive at the pre-study revision due to its
compiler fingerprint. The comparison therefore stops before linking for
that revision. For each source path we used `compile_python` with the self
backend and `emit_llvm_only=True`, then `emit_owned_object` for
`arm64-apple-darwin`. All eight objects matched across pre-study
`e52e798053`, G1 and G10. The three flagged objects also matched the
earlier reference `6f6ee4d66f`. These checks isolate the allocator change.
They leave the historical runtime cost differences unresolved.

## Generation 10 against generation 1

The numbers below are medians across five rotating triples after warmup.
Both endpoints and an independently compiled copy of generation 1 process
the same 16 modules. Negative changes favor generation 10. The scan timer
covers only the real interval lists and register table accesses. The backend
timer starts with PIDX decoding and ends with PCO encoding. It excludes
parsing Python, frontend lowering, linking and compiler execution checks.

| Observation | G1 ms | G10 ms | Change | Max noise | Pairs won |
| --- | ---: | ---: | ---: | ---: | ---: |
| Allocator CPU | 132.67 | 86.38 | -34.89% | 2.27% | 5/5 |
| Backend CPU | 34,242.42 | 38,072.12 | +11.18% | 9.22% | 2/5 |
| Backend wall | 34,335.32 | 38,606.44 | +12.44% | 9.65% | 2/5 |

The allocator comparison passed five of five pairs. These 246,776 intervals consumed
132.673 ms of allocator CPU for generation 1 and 86.381 ms for generation 10. The
isolated scan is about 0.39% of generation 1 backend CPU. Saving 46.292 ms suggests
only about 0.14% of backend CPU even if the entire saving carries over.

The backend comparison is inconclusive. Generation 10 won only two pairs. Background
CPU peaked at 91.81%, exceeding the 20% load limit. The observed increase in the
median does not establish a regression or a speedup.

Sixty distinct alternatives were evaluated in addition to the original. The 36 modules
contributed 685,242 intervals. Every blind and endpoint comparison preserved the
original PCO hash, with zero assembler fallback. A failure while acquiring the first
module exposed an export bug fixed in 1476617ec7. The synthetic class annotations
mapping had added a fifth field to the imported four-integer CompilerInt4 payload.
A complete new capture provided all inputs for the study.

## Ten selections

Each blind module was excluded from the input used to select its challenger.
The last columns refer to CPU in the allocator alone. An unfavorable training
result is binding even if the challenger wins on the blind module.

| Round | Blind module | Intervals | Decision | Scan change | Max noise | Wins |
| ---: | --- | ---: | --- | ---: | ---: | ---: |
| 1 | `self_backend_aarch64_darwin_memory` | 15,539 | promote | -31.65% | 3.71% | 5/5 |
| 2 | `call_expression_lowering` | 25,702 | retain (blind scan) | -16.26% | 31.97% | 5/5 |
| 3 | `exception_lowering` | 19,843 | promote | -22.99% | 14.23% | 5/5 |
| 4 | `control_flow_lowering` | 8,555 | promote | -10.06% | 0.77% | 5/5 |
| 5 | `class_gen` | 88,718 | promote | -3.77% | 1.90% | 5/5 |
| 6 | `attr_store_lowering` | 5,855 | retain (training, blind scan) | +10.11% | 0.60% | 0/5 |
| 7 | `assignment_store_lowering` | 6,013 | retain (training, blind scan) | +10.28% | 2.18% | 0/5 |
| 8 | `self_backend_aarch64_darwin_calls` | 48,742 | retain (training, blind scan) | +26.32% | 2.50% | 0/5 |
| 9 | `self_backend_aarch64_darwin_materialize` | 14,945 | retain (training, blind scan) | +25.59% | 4.27% | 0/5 |
| 10 | `attr_load_lowering` | 17,475 | retain (training, blind scan) | +8.85% | 1.46% | 0/5 |

## The generated implementations

These are patches against the study commit. They replace the actual allocator
function. Apply each patch in its own checkout. Neither file is loaded by ordinary
compilation. The module trials installed the generated function in memory.
The native self builds compiled the patched source.

- [Generation 1](generation-01.patch) uses saved=track.
- [Generation 10](generation-10.patch) uses active=ordered, fixed=until, free=mask, order=natural, saved=track.

## Per-module endpoint observations

The module breakdown is diagnostic. The predeclared comparison is over the entire cohort.

| Input | Intervals | Scan CPU | Backend CPU | Backend wall |
| --- | ---: | ---: | ---: | ---: |
| `pcc.backend.self_backend_aarch64_darwin_abi` | 3,727 | -33.59% | -2.82% | -2.87% |
| `pcc.backend.self_backend_precise_stackmaps` | 59,541 | -35.48% | +4.99% | +5.68% |
| `pcc.backend.self_backend_aarch64_darwin_terminators` | 6,897 | -36.58% | +13.72% | +14.28% |
| `pcc.backend.self_backend_indexed_codec` | 14,651 | -39.59% | +15.63% | +15.78% |
| `pcc.frontends.python.codegen.compare_membership_lowering` | 20,225 | -35.94% | +7.34% | +7.83% |
| `pcc.backend.self_backend_aarch64_darwin_regalloc` | 22,612 | -35.82% | +16.35% | +16.55% |
| `pcc.backend.self_backend_aarch64_darwin_returns` | 1,632 | -43.88% | +6.77% | +6.94% |
| `pcc.frontends.python.codegen.expr_dispatch_lowering` | 5,234 | -28.90% | +15.46% | +16.55% |
| `pcc.frontends.python.codegen.closure_cell_lowering` | 1,909 | -39.52% | +8.86% | +8.89% |
| `pcc.frontends.python.codegen.coercion_lowering` | 4,053 | -30.96% | +18.02% | +18.49% |
| `pcc.ir.direct_indexed_kernel` | 21,759 | -35.25% | +9.12% | +9.51% |
| `pcc.backend.self_backend_aarch64_darwin_data` | 6,386 | -48.24% | +8.29% | +9.03% |
| `pcc.ir.ir` | 43,071 | -26.17% | +6.64% | +7.66% |
| `pcc.backend.self_backend_aarch64_darwin_symbols` | 628 | -29.21% | +11.33% | +12.69% |
| `pcc.backend.self_backend_analysis` | 5,249 | -37.59% | +4.74% | +3.74% |
| `pcc.backend.self_backend_aarch64_darwin_compute` | 29,202 | -41.71% | +2.28% | +2.47% |

## Recheck the recorded decisions

From the recorded checkout, set REPORT to the path of the downloaded report.

```sh
uv run --frozen --python 3.15.3 python -m scripts.pcc_tune audit-registers \
  "$REPORT" --seal 5bdf47e66e80055af053c05ce64f59cba791e786b0266d3930f6fe56ae69cc59
```

The original inputs used the following modules in the host context capture.
The compiler root was the same as the experiment root. The original capture
used passes off, the owned runtime, four jobs and zero direct text fallback.
A fresh capture constitutes a new experiment.

- `pcc.backend.self_backend_aarch64_darwin_abi`
- `pcc.backend.self_backend_aarch64_darwin_calls`
- `pcc.backend.self_backend_aarch64_darwin_compute`
- `pcc.backend.self_backend_aarch64_darwin_data`
- `pcc.backend.self_backend_aarch64_darwin_memory`
- `pcc.backend.self_backend_aarch64_darwin_flow`
- `pcc.backend.self_backend_aarch64_darwin_materialize`
- `pcc.backend.self_backend_aarch64_darwin_ops`
- `pcc.backend.self_backend_aarch64_darwin_prologue`
- `pcc.backend.self_backend_aarch64_darwin_returns`
- `pcc.backend.self_backend_aarch64_darwin_slots`
- `pcc.backend.self_backend_aarch64_darwin_symbols`
- `pcc.backend.self_backend_aarch64_darwin_terminators`
- `pcc.backend.self_backend_aarch64_darwin_regalloc`
- `pcc.frontends.python.codegen.class_gen`
- `pcc.frontends.python.codegen.attr_load_lowering`
- `pcc.frontends.python.codegen.attr_store_lowering`
- `pcc.frontends.python.codegen.assignment_store_lowering`
- `pcc.frontends.python.codegen.call_expression_lowering`
- `pcc.frontends.python.codegen.closure_cell_lowering`
- `pcc.frontends.python.codegen.binary_op_lowering`
- `pcc.frontends.python.codegen.compare_membership_lowering`
- `pcc.frontends.python.codegen.control_flow_lowering`
- `pcc.frontends.python.codegen.coercion_lowering`
- `pcc.frontends.python.codegen.dict_lowering`
- `pcc.frontends.python.codegen.exception_lowering`
- `pcc.frontends.python.codegen.method_call_expression_lowering`
- `pcc.frontends.python.codegen.expr_dispatch_lowering`
- `pcc.backend.self_backend_analysis`
- `pcc.backend.self_backend_kernel`
- `pcc.backend.self_backend_verify`
- `pcc.backend.self_backend_indexed_codec`
- `pcc.backend.self_backend_parse`
- `pcc.backend.self_backend_precise_stackmaps`
- `pcc.ir.direct_indexed_kernel`
- `pcc.ir.ir`
