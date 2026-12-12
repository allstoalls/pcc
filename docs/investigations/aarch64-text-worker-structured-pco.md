# Investigation: AArch64 Darwin emit workers reassemble their own assembly text

## Status

Fixed for AArch64 Darwin (2026-12-05). Emit workers on the text route now
encode `.pco` objects through the structured instruction transport. Object
bytes match the text route on every sampled Stage1 module once the text
trampoline pass applies the typed pass's tbz/tbnz range guard (see "Text and
typed trampoline guards disagreed on tbz"). Linux AArch64 is open (see the
last section). Native Stage2 timing with the change is pending.

## Problem Description

Stage1 (host CPython) and Stage2 (native pcc1) use the text route: the owned
IR passes (mem2reg, sroa) read and write LLVM text, so
`select_direct_indexed_route` keeps the direct indexed route off. Every module
then reaches `run_emit_worker` (`--pcc-self-backend-emit-batch-worker`) with a
`.pco` output.

For AArch64 Darwin that worker:

1. rendered the module's assembly text (`emit_aarch64_darwin_asm`),
2. ran about twenty textual peephole passes over every line,
3. parsed the text again in the owned assembler (`assemble_file`).

`emit_packed_object_in_process` handled only x86-64 Linux. The runtime build
(`emit_owned_object`) and the direct route already used the structured
transport (`emit_aarch64_darwin_indexed_transport(..., structured_instructions=True)`)
for AArch64 Darwin. That transport runs the same verified emitter and keeps
instruction records through assembly. The 2026-10-19 prior-gate investigation
listed this as No.5 (all 56 emit items logged `packed_emit_assemble
outcome=declined`).

The 2026-12-02 local Mac Stage2 emit-worker samples put `_append_line` at
21.9% and `_encode_one` at 9.7% of emit-worker time. Emit took about 7,600 s
of that Stage2.

## Evidence (local Mac, host CPython 3.15, source ecb312cb6)

Input: `pcc/backend/arm64_encode.py` IR (7.2 MB, `pcc --python-library
--emit-llvm`). cProfile of the unchanged worker (`python -m cProfile -m pcc
--pcc-self-backend-emit-worker IR RESULT OUT.pco ""`): 57.5 s inclusive. Of
that, the textual peephole passes were about 21 s and `assemble_file` 10.3 s.
The textual passes include `_thread_trampoline_branches` (2.9 s),
`pair_adjacent_aarch64_64bit_memory_ops` (2.2 s),
`_drop_unreferenced_empty_local_labels` (1.2 s) and about fifteen line folds
of 0.4-1.0 s each. `_measure_owned_text_layout` took 3.5 s. There were
44.9 M `str.startswith` calls.

Without the profiler, the same IR took 20.88 s on the text route and 13.64 s
on the structured route. Assembly and encoding fell from 4.52 s to 0.18 s.
Both produced 7,004,913 bytes with the same SHA-256 (prefix `efde4425d826cc99`).
Under cProfile the structured route ran 118 M calls against 205 M.

Real Stage1 emit inputs: the 44 sampled modules (`ls -S`, the three largest
plus every 80th of 3,303) were copied from the running ecb312cb6 Stage1 emit
directory. Each ran through both worker routes (`run_emit_worker` with the
text emitter, then the production worker), one module per subprocess.
Results: 43 of 44 objects were byte-identical on the first pass. The 44th,
`self_backend_module_1290.ll`, is the tbz guard case below and is identical
after that fix. Worker wall time summed over the 44 modules fell from 738.8 s
to 578.8 s (-21.7%), measured sequentially on host CPython while a baseline
Stage1 build ran on the same Mac. The largest modules: module_94 (33.6 MB IR)
483.5 s to 403.1 s, module_1070 (18.2 MB) 125.6 s to 79.4 s, module_1290
(18.3 MB) 81.8 s to 53.1 s. Six modules under 0.5 s were up to 0.08 s slower;
that was not investigated.

## Text and typed trampoline guards disagreed on tbz

The first corpus pass found one mismatch: `self_backend_module_1290.ll`
(18 MB IR). The structured `__text` was 4 bytes longer. At word 948233 the
text route had `tbz w1, #0, FAR; b NEAR`; the structured route had
`tbz w1, #0, L; b NEAR; L: b FAR`, with everything after it shifted by one
word. FAR was 6,132 words away.

`9e9a0e175` (tbz/tbnz selection) taught both trampoline-threading passes that
tbz/tbnz are conditional branches. The typed pass
(`self_backend_aarch64_typed_cfg.thread_trampoline_branches_records`) gave
them the 6,000-event guard of cbz/cbnz, which share the +/-32 KiB reach. The
text pass (`_thread_trampoline_branches`) only learned to retarget them, so a
tbz was threaded at any distance. The same commit's text
`_fold_cond_branch_to_fallthrough` says "Same guard as the typed pass" for
tbz. Both outputs were correct (the encoder relaxes out-of-range test
branches), but the owners disagreed.

The text pass now applies the 6,000-line limit to tbz/tbnz.
`test_aarch64_typed_cfg.py::test_threading_uses_all_event_distances` compares
both owners and now includes tbz/tbnz; `tbz-5997` was red before the change.
After it, the text route reproduces the structured object of module_1290
(SHA-256 prefix `a863f230fc719cdc`).

## Fix

`emit_packed_object_in_process` routes AArch64 Darwin to
`_emit_aarch64_darwin_structured_object`. It parses the IR, emits through the
structured transport with `optimize=True` (the text route's setting), and
encodes the sections with `encode_native_object_from_sections` (the text
route's encoder). `emit_aarch64_darwin_indexed_transport` gained
`profile_ir_text`, so a `PCC_CODE_PROFILE` function order reads the same IR
text as on the text route.

Tests:
- `tests/python/test_aarch64_text_worker_structured_pco.py` compares text-route
  and production worker bytes with the text emitter and `assemble_file`
  forbidden. It covers a frontend program with exceptions, closures, classes
  and loops, the frozen collector frame, an HFA return, a phi loop with calls
  and a data-only module, with and without precise stack-map tables. It was
  red before the change and green after (11 nodes).
- `test_aarch64_typed_cfg.py::test_threading_uses_all_event_distances`
  gained tbz and tbnz (see the previous section).
- `test_non_x86_linux_pco_keeps_original_emitter[arm64-apple-darwin]` pinned
  the old dispatch. It now requires that Darwin not call the text emitter;
  byte equality with the legacy worker is unchanged.

Failures in the related batches that were red on a HEAD snapshot:
- `test_application_target_optimization.py::test_frontend_worker_routes_use_the_same_optimizer`
  (16 parameters): its stub AST had no `body` (the worker scans module
  statements for source-mode directives since `1222b6417`) and its
  `emit_self_asm` stub lacked the `aarch64_optimize` keyword. Fixed in the
  test model.
- `test_backend_finalize_phase_timing.py::test_worker_prepare_detail_locates_prevalidation_failure`:
  its bare `_NativeAArch64Emission` had no `fragments`, which the CPython
  finish wrapper reads since `53c8af252`; `__init__` always creates it. Fixed
  in the test model.
- `test_pcc_emit_rank_tool.py` (3 tests) took the repository performance lock
  (the tool's default) and failed whenever a measurement run held it or when
  xdist ran two of them at once. The tests now pass `--no-performance-lock`.
- Still red, not addressed here:
  `test_llvm_capi_direct_indexed_kernel.py::test_direct_publication_uses_exact_static_abi_in_stage1_context`
  (in Stage1 context `AArch64ModuleBuilder._define_label` reads `text_error`
  and `text_builder` through `py_obj_getattr`).

## Open: Linux AArch64

The Linux AArch64 text route calls `target.emit_asm(ir_text)`, which is
`emit_aarch64_linux_asm(ir_text, optimize=False)`. The Darwin text route and
both direct routes use `optimize=True`. Linux ARM64 Stage1 and Stage2 objects
therefore skip the AArch64 peephole optimizer. The direct route encodes Linux
objects with `arm64_elf_driver.from_sections` over the same structured
sections. Moving the Linux text worker to that path changes Linux object
bytes, because it also turns the optimizer on. It needs Linux execution
evidence before it lands.
