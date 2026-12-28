// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "support/common.h"

namespace Ftl {

struct UnsupportedFeature {
    const char* feature;
    bool plural;
    const char* use = nullptr;
};

//@names-reported
namespace Unsupported {
inline constexpr UnsupportedFeature decimal{"C23 decimal floating point (_Decimal32/64/128)", false},
    ibm128{"IBM double-double (__ibm128)", false},
    annex_k{"Annex K (the bounds-checking *_s functions)", false},
    wide_regex{"wide-character regular expressions (std::wregex)", true},
    tzdb{"a time-zone database (time zones other than UTC)", false},
    money{"the money facets (moneypunct, money_get, money_put, get_money, put_money)", true},
    amx{"AMX tile intrinsics", true}, keylocker{"Key Locker intrinsics", true},
    fp16{"AVX-512FP16 (half-precision vector) intrinsics", true}, neconvert{"AVX-NE-CONVERT intrinsics", true},
    sha512{"SHA512, SM3 and SM4 intrinsics", true}, cmpccxadd{"CMPCCXADD intrinsics", true},
    usermsr{"the user-MSR intrinsics (_urdmsr/_uwrmsr)", true}, hreset{"the HRESET intrinsic", false},
    modules{"C++ modules other than `import std;`", true},
    named_escapes{"named universal character escapes (\\N{...})", true},
    intel_syntax{"`.intel_syntax` in inline assembly", false},
    named_locales{"named locales", true},
    builtin_setjmp{"GCC's internal nonlocal-goto builtins `__builtin_setjmp`/`__builtin_longjmp`", true,
                   "setjmp and longjmp"},
    builtin_apply{"GCC's `__builtin_apply`, `__builtin_apply_args` and `__builtin_return`", true},
    clear_padding{"`__builtin_clear_padding`", false},
    va_arg_pack{"`__builtin_va_arg_pack` and `__builtin_va_arg_pack_len`", true},
    stack_save{"`__builtin_stack_save` and `__builtin_stack_restore`", true},
    memcmp_eq{"`__builtin_memcmp_eq`", false, "memcmp"}, cexpi{"`__builtin_cexpi`", false, "cexp"},
    isinf_fl{"`__builtin_isinff` and `__builtin_isinfl`", true, "isinf"},
    unwind_init{"`__builtin_unwind_init`", false}, coro_suspended{"`__builtin_coro_suspended`", false},
    unwind{"GCC's unwinder interface (<unwind.h>: `_Unwind_Backtrace`, `_Unwind_Context`, ...)", false},
    ia32_builtins{"GCC's internal x86 builtins `__builtin_ia32_*`", true, "the <immintrin.h> intrinsics"},
    float80{"`__float80`", false, "long double"},
    cxx_bessel{"the C++17 Bessel functions (std::cyl_bessel_i, cyl_bessel_j, cyl_bessel_k, cyl_neumann, sph_bessel, sph_neumann)", true},
    gnu_math{"GCC-only math builtins (`__builtin_dremf`, `__builtin_significandf`, `__builtin_pow10`, "
             "`__builtin_gamma`, `__builtin_j0`, `__builtin_lceil` and others)",
             true},
    hardbool{"the `hardbool` attribute", false},
    scalar_storage_order{"the `scalar_storage_order` attribute", false},
    strub{"stack scrubbing (the `strub` attribute, -fstrub)", false},
    ms_abi{"the Microsoft x64 calling convention (the `ms_abi` attribute, `__builtin_ms_va_list`)", false},
    nested_functions{"GNU nested functions (a function defined inside another's body)", true},
    shufflevector_lengths{"`__builtin_shufflevector` with operands of different lengths", false},
    startup_sections{"variables in the startup sections (.init_array, .fini_array, .preinit_array, .ctors, .dtors)", true,
                     "the `constructor` and `destructor` attributes"};
}
//@end

[[noreturn]] void fatal_unsupported(SrcLoc loc, const UnsupportedFeature& n);
const UnsupportedFeature* unsupported_name(StringView n);
const UnsupportedFeature* unsupported_suffix(StringView sfx);
struct AbsentFacility {
    bool present;
    const char* cause;
    const char* what;
    const char* names;
};
const AbsentFacility* absent_facility(StringView fn);
[[noreturn]] void fatal_absent(SrcLoc loc, StringView fn, const AbsentFacility& a, const char* via);
}
