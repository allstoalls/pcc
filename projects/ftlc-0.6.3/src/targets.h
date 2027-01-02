// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "support/containers.h"

#if defined(FTL_ARCH_WASM32) || defined(FTL_ARCH_WASM64)
#define FTL_ARCH_WASM 1
#endif
#if !defined(FTL_ARCH_X64) && !defined(FTL_ARCH_A64) && !defined(FTL_ARCH_WASM)
#define FTL_ARCH_X64 1
#endif
#if !defined(FTL_OS_LINUX) && !defined(FTL_OS_WASI) && !defined(FTL_OS_MACOS) && !defined(FTL_OS_WINDOWS)
#define FTL_OS_LINUX 1
#endif
#if !defined(FTLC_CUDA)
#define FTLC_CUDA 0
#elif FTLC_CUDA && !(defined(FTL_ARCH_X64) && defined(FTL_OS_LINUX))
#error "FTLC_CUDA needs x86-64 Linux"
#endif

namespace Ftl {

enum class Arch : u8 { X64, A64, Wasm };
enum class LongDouble : u8 { X87, Double };

struct ArchInfo {
    StringView name;
    Arch arch;
    u8 ptr_size;
    bool char_signed;
    bool wchar_signed;
    LongDouble long_double;
    u16 elf_machine;
};

struct OsInfo {
    StringView name;
    u32 max_page;
};

#if defined(FTL_ARCH_X64)
inline constexpr ArchInfo arch_info{"x64", Arch::X64, 8, true, true, LongDouble::X87, 62};
#elif defined(FTL_ARCH_A64) && defined(FTL_OS_MACOS)
inline constexpr ArchInfo arch_info{"a64", Arch::A64, 8, true, true, LongDouble::Double, 0};
#elif defined(FTL_ARCH_A64)
inline constexpr ArchInfo arch_info{"a64", Arch::A64, 8, false, false, LongDouble::Double, 183};
#elif defined(FTL_ARCH_WASM64)
inline constexpr ArchInfo arch_info{"wasm64", Arch::Wasm, 8, true, true, LongDouble::Double, 0};
#elif defined(FTL_ARCH_WASM32)
inline constexpr ArchInfo arch_info{"wasm32", Arch::Wasm, 4, true, true, LongDouble::Double, 0};
#endif

#if defined(FTL_OS_LINUX)
inline constexpr OsInfo os_info{"linux", arch_info.arch == Arch::A64 ? 0x10000u : 0x1000u};
#elif defined(FTL_OS_WINDOWS)
inline constexpr OsInfo os_info{"windows", 0x1000u};
#elif defined(FTL_OS_WASI)
inline constexpr OsInfo os_info{"wasi", 0x10000u};
#elif defined(FTL_OS_MACOS)
inline constexpr OsInfo os_info{"macos", 0x4000u};
#endif

struct HostPrefix {
    StringView prefix, module;
};
#if defined(FTL_OS_WINDOWS)
//@names-reported
inline constexpr HostPrefix target_host_prefixes[] = {
    {"__k32_", "KERNEL32.dll"},
    {"__nt_", "ntdll.dll"},
    {"__sync_", "api-ms-win-core-synch-l1-2-0.dll"},
    {"__ws2_", "WS2_32.dll"},
    {"__adv_", "ADVAPI32.dll"}
};
//@end
inline constexpr StringView target_start_hook = "__ftl_host_init";
#elif defined(FTL_OS_WASI)
//@names-reported
inline constexpr HostPrefix target_host_prefixes[] = {{"__wasi_", "wasi_snapshot_preview1"}, {"__ftl_wasm_", ""}};
//@end
inline constexpr StringView target_start_hook = "__ftl_wasi_init";
#elif defined(FTL_OS_MACOS)
//@names-reported
inline constexpr HostPrefix target_host_prefixes[] = {{"__darwin_", "/usr/lib/libSystem.B.dylib"}
};
//@end
inline constexpr StringView target_start_hook = "__ftl_host_init";
#else
inline constexpr bool target_host_function(StringView) { return false; }
inline constexpr StringView target_start_hook = "";
#endif
#if !defined(FTL_OS_LINUX)
inline bool target_host_function(StringView name) {
    return std::ranges::any_of(target_host_prefixes, [&](const HostPrefix& h) { return name.starts_with(h.prefix); });
}
#endif

inline bool plain_char_signed = arch_info.char_signed;
inline constexpr LongDouble target_long_double = arch_info.long_double;
inline constexpr bool target_is_x64 = arch_info.arch == Arch::X64;

template <class T>
constexpr T per_arch(T x64, T a64, T wasm) {
    return arch_info.arch == Arch::X64 ? x64 : arch_info.arch == Arch::A64 ? a64 : wasm;
}
inline constexpr bool target_os_linux = os_info.name == "linux", target_os_macos = os_info.name == "macos",
                      target_os_windows = os_info.name == "windows";
inline constexpr bool target_os_unix = target_os_linux || target_os_macos || target_os_windows;
inline constexpr bool host_is_experimental = !(target_is_x64 && target_os_linux);
inline constexpr const char* experimental_host_name = !host_is_experimental ? ""
                                                      : target_os_macos     ? "macOS (Apple silicon)"
                                                      : target_os_windows   ? "Windows x64"
                                                      : target_os_linux     ? "arm64 Linux"
                                                                            : "WebAssembly";
#if defined(__APPLE__)
inline constexpr bool target_runs_here = target_os_macos;
#elif defined(__ftl_windows__)
inline constexpr bool target_runs_here = target_os_windows;
#else
inline constexpr bool target_runs_here = target_os_linux;
#endif

inline constexpr bool target_has_x86_vector_ops = per_arch(true, false, false);
inline constexpr bool target_has_neon = per_arch(false, true, false);
inline constexpr bool target_has_vec128_int = per_arch(true, true, false);
inline constexpr int target_vector_bits = per_arch(512, 128, 128);
inline constexpr bool target_has_mulh = per_arch(true, true, false);
inline constexpr bool target_has_base_index_disp = per_arch(true, false, false);
inline bool a64_lse = target_os_macos;
inline constexpr bool target_has_fma = per_arch(true, true, false);
inline constexpr bool target_fma_is_baseline = per_arch(false, true, false);
inline constexpr bool target_popcnt_is_baseline = per_arch(false, true, true);
inline constexpr bool target_has_jump_tables = per_arch(false, false, true);
inline constexpr bool target_unrolls_nests = per_arch(true, true, true);
inline constexpr bool target_fills_any_counter_loop = per_arch(false, true, true);
inline constexpr bool target_min_is_x86 = per_arch(true, true, false);
inline constexpr bool target_has_fp_to_u64 = per_arch(false, false, true);
inline constexpr bool target_carries_loop_values = per_arch(false, true, false);
inline constexpr bool target_fp_to_int_saturates = per_arch(false, true, false);
inline constexpr bool target_has_overflow_flags = per_arch(true, true, false);
inline constexpr bool target_floats_in_own_registers = per_arch(false, true, false);
inline constexpr bool target_has_two_word_return = per_arch(true, true, true);
inline constexpr bool target_bitfields_aapcs = per_arch(false, true, false);
inline constexpr bool target_aggregates_word_aligned = per_arch(false, true, false);
inline constexpr bool target_has_stack_protector = per_arch(true, false, false);
inline constexpr bool target_clear_cache_is_noop = per_arch(true, false, true);
inline constexpr bool target_fp_to_unsigned_negative_zero = per_arch(false, true, false);
inline constexpr bool target_default_nan_negative = per_arch(true, false, true);
inline constexpr bool target_can_pie = target_os_linux;
inline constexpr bool target_has_glibc_bridge = target_os_linux;
inline constexpr bool target_loads_libraries = target_os_macos || target_os_windows;
inline constexpr bool target_has_threads = target_os_unix;
inline constexpr bool target_has_signals = target_os_unix;
inline constexpr bool target_has_processes = target_os_unix;
inline constexpr bool target_has_sockets = target_os_unix;
inline constexpr bool target_has_ipc = target_os_unix;
inline constexpr bool target_has_dup = target_os_unix;
inline constexpr bool target_has_users = target_os_unix;
inline constexpr bool target_has_host_names = !target_os_linux;

struct TargetOps {
    bool mulh = target_has_mulh;
    bool fma = target_has_fma;
    bool min_x86 = target_min_is_x86;
    bool overflow_flags = target_has_overflow_flags;
    [[nodiscard]] constexpr bool all() const { return mulh && fma && min_x86 && overflow_flags; }
};
#ifdef FTL_CHECKED
inline const TargetOps& target_ops() {
    static const TargetOps ops = [] {
        const char* v = std::getenv("FTLC_TARGET_OPS");
        return v && std::strcmp(v, "none") == 0 ? TargetOps{false, false, false, false} : TargetOps{};
    }();
    return ops;
}
#else
constexpr TargetOps target_ops() { return {}; }
#endif
inline constexpr bool target_args_right_to_left = per_arch(true, false, true);
inline constexpr u32 target_function_align = per_arch(1u, 4u, 1u);
inline constexpr i64 target_pthread_stack_min = per_arch<i64>(16384, target_os_macos ? 16384 : 131072, 16384);
inline constexpr u32 target_long_double_size = target_os_macos ? 8 : 16;
inline constexpr int target_int_arg_regs = per_arch(6, 8, 6);
inline constexpr int target_fp_arg_regs = 8;
inline constexpr u32 target_ptr_size = arch_info.ptr_size;
inline constexpr u32 target_long_size = 8;
inline constexpr bool target_lp64 = target_ptr_size == 8;
inline i64 target_char_min() { return plain_char_signed ? -128 : 0; }
inline i64 target_char_max() { return plain_char_signed ? 127 : 255; }
inline constexpr i64 target_wchar_min = arch_info.wchar_signed ? -2147483647LL - 1 : 0;
inline constexpr i64 target_wchar_max = arch_info.wchar_signed ? 2147483647LL : 0xffffffffLL;

inline String target_name() { return String(arch_info.name) + "-" + String(os_info.name); }

inline u32 shift_count(i64 n, u32 bits) { return u32(n) & (bits <= 32 ? 31 : bits <= 64 ? 63 : 127); }
#if FTLC_CUDA
inline bool fp_to_int_saturates = false;
inline i64 fp_to_int_saturated(f64 x, bool wide, bool is_unsigned) {
    if (x != x) return wide ? INT64_MIN : 0;
    if (is_unsigned) return x >= (wide ? 0x1p64 : 0x1p32) ? (wide ? -1 : 0xffffffffll) : x > 0 ? static_cast<i64>(static_cast<u64>(x)) : 0;
    if (x > (wide ? -0x1p63 : -0x1p31 - 1) && x < (wide ? 0x1p63 : 0x1p31)) return static_cast<i64>(x);
    return x < 0 ? (wide ? INT64_MIN : INT32_MIN) : (wide ? INT64_MAX : INT32_MAX);
}
#endif
inline i64 fp_to_int_insn(f64 x, bool wide) {
#if FTLC_CUDA
    if (fp_to_int_saturates) [[unlikely]] return fp_to_int_saturated(x, wide, false);
#endif
    f64 lim = wide ? 0x1p63 : 0x1p31;
    i64 min = wide ? INT64_MIN : INT32_MIN;
    return (wide ? x >= -lim : x > -lim - 1) && x < lim ? i64(x) : min;
}
inline i64 fp_to_int(f64 x, u32 size, bool is_unsigned) {
#if FTLC_CUDA
    if (fp_to_int_saturates && is_unsigned) [[unlikely]] return fp_to_int_saturated(x, size == 8, true);
#endif
    if (size < 4 || (size == 4 && !is_unsigned)) return fp_to_int_insn(x, false);
    i64 i = fp_to_int_insn(x, true), hi = size == 8 && is_unsigned ? fp_to_int_insn(x - 0x1p63, true) : 0;
    return target_fp_to_unsigned_negative_zero && is_unsigned && x < 0 ? 0 : i | (hi & (i >> 63));
}
inline bool fp_fits_int(f64 x, u32 bits, bool is_unsigned) {
    f64 hi = std::ldexp(1.0, int(bits - !is_unsigned));
    f64 lo = is_unsigned ? 0.0 : -hi;
    return (x >= lo || x > lo - 1) && x < hi;
}

}
