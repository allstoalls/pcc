// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once

namespace {

enum IsaBit : u64 {
    Sse2       = 1ull <<  0, Sse3       = 1ull <<  1, Ssse3    = 1ull <<  2, Sse41     = 1ull <<  3,
    Sse42      = 1ull <<  4, Crc32      = 1ull <<  5, Popcnt   = 1ull <<  6, Avx       = 1ull <<  7,
    Avx2       = 1ull <<  8, Fma        = 1ull <<  9, F16c     = 1ull << 10, Bmi       = 1ull << 11,
    Bmi2       = 1ull << 12, Lzcnt      = 1ull << 13, Movbe    = 1ull << 14, Pclmul    = 1ull << 15,
    Aes        = 1ull << 16, Sha        = 1ull << 17, Adx      = 1ull << 18, Rdrnd     = 1ull << 19,
    Rdseed     = 1ull << 20, Xsave      = 1ull << 21, Xsaveopt = 1ull << 22, Xsavec    = 1ull << 23,
    Xsaves     = 1ull << 24, Fsgsbase   = 1ull << 25, Prfchw   = 1ull << 26, Sahf      = 1ull << 27,
    Clflushopt = 1ull << 28, Clwb       = 1ull << 29, Sse4a    = 1ull << 30, Abm       = 1ull << 31,
    Vpclmulqdq = 1ull << 32, Gfni       = 1ull << 33, Vaes     = 1ull << 34, AvxVnni   = 1ull << 35,
    Rdpid      = 1ull << 36, Pku        = 1ull << 37, Movdiri  = 1ull << 38, Movdir64b = 1ull << 39,
    Serialize  = 1ull << 40, Waitpkg    = 1ull << 41, Avx512   = 1ull << 42, Avx512Icl = 1ull << 43,
    Avx512Vnni = 1ull << 44, Avx512Bf16 = 1ull << 45
};
struct IsaCpuid { u64 ext; u8 word, bit; };
constexpr IsaCpuid isa_cpuid[] = {
    {Sse2, 0, 26}, {Sse3, 1, 0}, {Pclmul, 1, 1}, {Ssse3, 1, 9}, {Sse41, 1, 19}, {Sse42, 1, 20}, {Crc32, 1, 20},
    {Movbe, 1, 22}, {Popcnt, 1, 23}, {Aes, 1, 25}, {Xsave, 1, 26}, {Rdrnd, 1, 30}, {Fsgsbase, 2, 0}, {Bmi, 2, 3},
    {Bmi2, 2, 8}, {Rdseed, 2, 18}, {Adx, 2, 19}, {Clflushopt, 2, 23}, {Clwb, 2, 24}, {Sha, 2, 29}, {Pku, 4, 3},
    {Waitpkg, 4, 5}, {Gfni, 4, 8}, {Rdpid, 4, 22}, {Movdiri, 4, 27}, {Movdir64b, 4, 28}, {Serialize, 5, 14},
    {Xsaveopt, 8, 0}, {Xsavec, 8, 1}, {Xsaves, 8, 3}, {Sahf, 3, 0}, {Lzcnt, 3, 5}, {Abm, 3, 5}, {Sse4a, 3, 6},
    {Prfchw, 3, 8}, {Avx, 1, 28}, {Fma, 1, 12}, {F16c, 1, 29}, {Avx2, 2, 5}, {Vaes, 4, 9}, {Vpclmulqdq, 4, 10},
    {AvxVnni, 9, 4},
    {Avx512, 2, 16}, {Avx512, 2, 17}, {Avx512, 2, 28}, {Avx512, 2, 30}, {Avx512, 2, 31}, {Avx512Icl, 2, 21},
    {Avx512Icl, 4, 1}, {Avx512Icl, 4, 6}, {Avx512Icl, 4, 12}, {Avx512Icl, 4, 14}, {Avx512Vnni, 4, 11},
    {Avx512Bf16, 9, 5},
};
constexpr u64 isa_ymm_state = Avx | Fma | F16c | Avx2 | Vaes | Vpclmulqdq | AvxVnni;
constexpr u64 isa_zmm_state = Avx512 | Avx512Icl | Avx512Vnni | Avx512Bf16;
constexpr u64 isa_unchecked = Rdrnd | Rdseed | Xsave | Xsaveopt | Xsavec | Xsaves | Fsgsbase | Clflushopt | Clwb | Pku
                              | Waitpkg | Movdiri | Movdir64b | Serialize | Rdpid | Prfchw;
constexpr u64 isa_haswell = 0xa68ffff;

}
