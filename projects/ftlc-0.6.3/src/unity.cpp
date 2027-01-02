// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "targets.h"
#include "support/support.cpp"
#include "plugin/plugin.cpp"
#include "plugin/explain.cpp"
#include "front/predef.cpp"
#include "front/lexer_raw.cpp"
#include "front/preprocess.cpp"
#include "front/lexer.cpp"
#include "front/libimage.cpp"
#include "front/types.cpp"
#if FTLC_CUDA
#if FTLC_CUDA
#include "cuda/front/cuda.cpp"
#endif
#include "cuda/front/cuda.h"
#include "front/openmp.cpp"
#endif
#include "arch/x64/att_asm.cpp"
#include "plugin/derive.cpp"
#include "front/parser_state.cpp"
#include "front/sema_exprs.cpp"
#include "front/sema_arith_ext.cpp"
#include "front/sema_library.cpp"
#include "front/sema_owning.cpp"
#include "front/parse_exprs.cpp"
#include "front/parse_init.cpp"
#include "front/parser.cpp"
#include "front/parse_decls.cpp"
#include "front/parse_stmts.cpp"
#include "front/sema_overload.cpp"
#include "front/sema_classes.cpp"
#include "front/sema_deduce.cpp"
#include "front/sema_templates.cpp"
#include "front/sema_partial_order.cpp"
#include "front/sema_lambdas.cpp"
#include "front/sema_funcptr.cpp"
#include "front/sema_exceptions.cpp"
#include "front/sema_contracts.cpp"
#include "front/sema_consteval.cpp"
#include "front/sema_coroutines.cpp"
#if FTLC_CUDA
#if FTLC_CUDA
#include "cuda/front/all.cpp"
#else
#include "cuda/front/off.cpp"
#endif
#endif
#include "plugin/view.cpp"
#include "plugin/collect.cpp"
#include "plugin/load.cpp"
#include "plugin/emit.cpp"
#if defined(FTLC_PLUGINS)
#include "ftlc_plugins.inc"
#endif
#include "front/explain_std.cpp"
#include "front/diagnose.cpp"
#include "front/type_display.cpp"
#include "front/recover.cpp"
#include "front/explain_overload.cpp"
#include "front/warnings.cpp"
#include "front/lint.cpp"
#include "front/lifetime.cpp"
#include "ir/print.cpp"
#include "ir/cfg.cpp"
#if !defined(FTL_OS_LINUX)
#include "ir/host_names.cpp"
#endif
#include "ir/lower.cpp"
#include "ir/alias.cpp"
#include "ir/mem2reg.cpp"
#include "ir/simplify.cpp"
#include "ir/lvn.cpp"
#include "ir/licm.cpp"
#if defined(FTL_ARCH_A64)
#include "arch/a64/loopcarry.cpp"
#endif
#include "ir/memory.cpp"
#include "ir/builtins.cpp"
#include "ir/branches.cpp"
#include "ir/ranges.cpp"
#include "ir/constants.cpp"
#include "ir/state_threads.cpp"
#include "ir/value_tables.cpp"
#include "ir/register_args.cpp"
#include "ir/prepare_codegen.cpp"
#include "ir/pipeline.cpp"
#include "ir/inline.cpp"
#include "ir/coroutines.cpp"
#include "ir/tailrec.cpp"
#include "ir/ifconvert.cpp"
#include "ir/condchain.cpp"
#include "ir/switch.cpp"
#include "ir/jumpthread.cpp"
#include "ir/exception_flag.cpp"
#include "ir/bitloop.cpp"
#include "ir/unroll_jam.cpp"
#include "ir/widen.cpp"
#include "ir/vectorize_lanes.cpp"
#include "ir/vectorize.cpp"
#include "ir/vectorize_permute.cpp"
#include "ir/promote.cpp"
#include "ir/loadpromote.cpp"
#include "ir/vector_buffers.cpp"
#include "ir/unroll.cpp"
#include "ir/slp.cpp"
#include "ir/narrow.cpp"
#include "ir/storemerge.cpp"
#include "ir/dse.cpp"
#include "ir/extend.cpp"
#include "ir/reassoc.cpp"
#include "ir/unswitch.cpp"
#include "ir/profile.cpp"
#if FTL_STRUCTURE
#include "backend/flowgraph.cpp"
#include "arch/wasm/structure.cpp"
#endif
#if !defined(FTL_ARCH_X64) || defined(FTL_CHECKED)
#include "ir/target_ops.cpp"
#endif
#if defined(FTL_ARCH_X64) || defined(FTL_ARCH_A64)
#include "backend/regalloc.cpp"
#endif
#if defined(FTL_ARCH_X64)
#include "ir/carries.cpp"
#include "arch/x64/codegen.cpp"
#if FTLC_CUDA
#if FTLC_CUDA
#include "cuda/ptx/all.cpp"
#endif
#endif
#elif defined(FTL_ARCH_A64)
#include "arch/a64/codegen.cpp"
#elif defined(FTL_ARCH_WASM)
#include "arch/wasm/locals.cpp"
#include "arch/wasm/codegen.cpp"
#endif
#if defined(FTL_OS_LINUX) || defined(FTL_OS_WINDOWS)
#include "os/dwarf.cpp"
#include "os/linux/elf.cpp"
#if FTLC_CUDA
#if FTLC_CUDA
#include "cuda/os/exchange_last.cpp"
#endif
#endif
#elif defined(FTL_OS_WASI)
#include "os/wasi/wasm.cpp"
#elif defined(FTL_OS_MACOS)
#include "os/dwarf.cpp"
#include "os/macos/macho.cpp"
#endif
#include "driver/cache.cpp"
#include "driver/include_report.cpp"
#include "driver/facts.cpp"
#include "front/include_expand.cpp"
#include "front/intrinsic_macros.cpp"
#include "driver/asm_listing.cpp"
#include "front/preprocessed_text.cpp"
#include "driver/vscode.cpp"
#include "driver/upgrade.cpp"
#if FTLC_CUDA
#if FTLC_CUDA
#include "cuda/ir/machine.h"
#include "cuda/driver/nvcc.cpp"
#include "cuda/driver/body_text.cpp"
#endif
#endif
#include "driver/main.cpp"
#include "runtime_embed.cpp"
#if !FTLC_CUDA
#include "libimage_embed.cpp"
#endif
#if FTLC_CUDA
#include "own_files_embed.cpp"
#if FTLC_CUDA
#include "cuda_embed.cpp"
#endif
#include "libimage_embed.cpp"
#endif
static_assert(Ftl::lib_image_layout == Ftl::layout_hash);
#include "front/unsupported.cpp"
