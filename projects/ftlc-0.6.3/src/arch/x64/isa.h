// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "arch/x64/isa_bits.h"

namespace {

struct IsaFlag { const char* name; u64 set, unset; };
struct IsaArch { const char* name; u64 bits; };
const IsaFlag isa_flags[] = {
    {"sse2",         0x1,            0x3c0d400007bf}, {"sse3",            0x3,            0x3c0d400007be},
    {"ssse3",        0x7,            0x3c0d000007bc}, {"sse4.1",          0xf,            0x3c0d000007b8},
    {"sse4.2",       0x7f,           0x3c0d000007b0}, {"crc32",           0x21,           0x20},
    {"popcnt",       0x41,           0x40},           {"avx",             0x2000ff,       0x3c0d00000780},
    {"avx2",         0x2001ff,       0x3c0800000100}, {"fma",             0x2002ff,       0x200},
    {"f16c",         0x2004ff,       0x400},          {"bmi",             0x801,          0x800},
    {"bmi2",         0x1001,         0x1000},         {"lzcnt",           0x2001,         0x2000},
    {"movbe",        0x4001,         0x4000},         {"pclmul",          0x8001,         0x100008000},
    {"aes",          0x10001,        0x10000},        {"sha",             0x20001,        0x20000},
    {"adx",          0x40001,        0x40000},        {"rdrnd",           0x80001,        0x80000},
    {"rdseed",       0x100001,       0x100000},       {"xsave",           0x200001,       0x3c0901e00780},
    {"xsaveopt",     0x600001,       0x400000},       {"xsavec",          0xa00001,       0x800000},
    {"xsaves",       0x1200001,      0x1000000},      {"fsgsbase",        0x2000001,      0x2000000},
    {"prfchw",       0x4000001,      0x4000000},      {"sahf",            0x8000001,      0x8000000},
    {"clflushopt",   0x10000001,     0x10000000},     {"clwb",            0x20000001,     0x20000000},
    {"sse4a",        0x40000003,     0x40000000},     {"abm",             0x80002041,     0x80000000},
    {"vpclmulqdq",   0x1002080ff,    0x100000000},    {"gfni",            0x200000001,    0x200000000},
    {"vaes",         0x4002000ff,    0x400000000},    {"avxvnni",         0x8002001ff,    0x800000000},
    {"rdpid",        0x1000000001,   0x1000000000},   {"pku",             0x2000000001,   0x2000000000},
    {"movdiri",      0x4000000001,   0x4000000000},   {"movdir64b",       0x8000000001,   0x8000000000},
    {"serialize",    0x10000000001,  0x10000000000},  {"waitpkg",         0x20000000001,  0x20000000000},
    {"avx512f",      0x400002001ff,  0x3c0000000000}, {"avx512vbmi",      0xc00002001ff,  0x80000000000},
    {"sse",          0x1,            0x3c0d400007bf}, {"sse4",            0x7f,           0x3c0d000007b8},
    {"avx512bw",     0x400002001ff,  0x3c0000000000}, {"avx512cd",        0x400002001ff,  0x340000000000},
    {"avx512dq",     0x400002001ff,  0x340000000000}, {"avx512vl",        0x400002001ff,  0x340000000000},
    {"avx512vbmi2",  0xc00002001ff,  0x80000000000},  {"avx512vpopcntdq", 0xc00002001ff,  0x80000000000},
    {"avx512bitalg", 0xc00002001ff,  0x80000000000},  {"avx512ifma",      0xc00002001ff,  0x80000000000},
    {"avx512vnni",   0x1400002001ff, 0x100000000000}, {"avx512bf16",      0x2400002001ff, 0x200000000000},
    {"mmx",          0x1,            0x0},            {"fxsr",            0x1,            0x0},
};
const IsaArch isa_arches[] = {
    {"x86-64",         0x1},            {"x86-64-v2",        0x800007f},      {"x86-64-v3",      0x8207fff},
    {"x86-64-v4",      0x40008207fff},  {"nocona",           0x3},            {"core2",          0x8000007},
    {"nehalem",        0x800007f},      {"corei7",           0x800007f},      {"westmere",       0x800807f},
    {"sandybridge",    0x86080ff},      {"corei7-avx",       0x86080ff},      {"ivybridge",      0xa6884ff},
    {"core-avx-i",     0xa6884ff},      {"haswell",          0xa68ffff},      {"core-avx2",      0xa68ffff},
    {"broadwell",      0xe7cffff},      {"skylake",          0x1ffdffff},     {"skylake-avx512", 0x4203ffdffff},
    {"cannonlake",     0x4201fffffff},  {"icelake-client",   0x1c371fffffff}, {"rocketlake",     0x1c371fffffff},
    {"icelake-server", 0x1c373fffffff}, {"cascadelake",      0x14203ffdffff}, {"tigerlake",      0x1cf73fffffff},
    {"cooperlake",     0x34203ffdffff}, {"sapphirerapids",   0x3fff3fffffff}, {"emeraldrapids",  0x3fff3fffffff},
    {"alderlake",      0x3ff3fffffff},  {"raptorlake",       0x3ff3fffffff},  {"meteorlake",     0x3ff3fffffff},
    {"graniterapids",  0x3fff3fffffff}, {"graniterapids-d",  0x3fff3fffffff}, {"arrowlake",      0x3ff3fffffff},
    {"arrowlake-s",    0x3ff3fffffff},  {"lunarlake",        0x3ff3fffffff},  {"pantherlake",    0x3ff3fffffff},
    {"bonnell",        0x8004007},      {"atom",             0x8004007},      {"silvermont",     0xc08c07f},
    {"slm",            0xc08c07f},      {"goldmont",         0x1ffbc07f},     {"goldmont-plus",  0x101ffbc07f},
    {"tremont",        0x2d23ffbc07f},  {"gracemont",        0x3ff3fffffff},  {"sierraforest",   0x3ff3fffffff},
    {"grandridge",     0x3ff3fffffff},  {"clearwaterforest", 0x3ff3fffffff},  {"knl",            0xe7cffff},
    {"knm",            0xe7cffff},      {"k8",               0x1},            {"k8-sse3",        0x3},
    {"opteron",        0x1},            {"opteron-sse3",     0x3},            {"athlon64",       0x1},
    {"athlon64-sse3",  0x3},            {"athlon-fx",        0x1},            {"amdfam10",       0xcc002043},
    {"barcelona",      0xcc002043},     {"bdver1",           0xcc21a0ff},     {"bdver2",         0xcc21aeff},
    {"bdver3",         0xce61aeff},     {"bdver4",           0xce69ffff},     {"znver1",         0xdfffffff},
    {"znver2",         0x10ffffffff},   {"znver3",           0x35ffffffff},   {"znver4",         0x3c37ffffffff},
    {"znver5",         0x3cffffffffff}, {"btver1",           0xcc202047},     {"btver2",         0xcc61ecff},
    {"lujiazui",       0x8e7df87f},     {"yongfeng",         0x8e7fffff},     {"eden-x2",        0x8000003},
    {"nano",           0x8000007},      {"nano-1000",        0x8000007},      {"nano-2000",      0x8000007},
    {"nano-3000",      0x800000f},      {"nano-x2",          0x800000f},      {"eden-x4",        0x800000f},
    {"nano-x4",        0x800000f},
};
struct IsaExtra { const char* name; const char* own; const char* implies; };
const IsaExtra isa_extras[] = {
    {"3dnow",    "__3dNOW__",                 ""},      {"3dnowa",      "__3dNOW_A__ __3dNOW__",        ""},
    {"amx-bf16", "__AMX_BF16__ __AMX_TILE__", ""},      {"amx-complex", "__AMX_COMPLEX__ __AMX_TILE__", ""},
    {"amx-fp16", "__AMX_FP16__ __AMX_TILE__", ""},      {"amx-int8",    "__AMX_INT8__ __AMX_TILE__",    ""},
    {"amx-tile", "__AMX_TILE__",              "xsave"}, {"apxf",        "__APX_F__",                    ""},
    {"avx10.1", "__AVX10_1_256__ __AVX10_1__ __AVX512BF16__ __AVX512FP16__ __AVX512VNNI__", "avx512vbmi avx512cd avx512dq avx512vl avx512vbmi2 avx512vpopcntdq avx512bitalg avx512ifma"},
    {"avx10.1-256", "__AVX10_1_256__ __AVX10_1__ __AVX512BF16__ __AVX512FP16__ __AVX512VNNI__", "avx512vbmi avx512cd avx512dq avx512vl avx512vbmi2 avx512vpopcntdq avx512bitalg avx512ifma"},
    {"avx10.1-512", "__AVX10_1_256__ __AVX10_1_512__ __AVX10_1__ __AVX512BF16__ __AVX512FP16__ __AVX512VNNI__", "avx512vbmi avx512cd avx512dq avx512vl avx512vbmi2 avx512vpopcntdq avx512bitalg avx512ifma"},
    {"avx5124fmaps", "__AVX5124FMAPS__", "avx512f"},   {"avx5124vnniw",       "__AVX5124VNNIW__",       "avx512f"},
    {"avx512er",     "__AVX512ER__",     "avx512f"},   {"avx512fp16",         "__AVX512FP16__",         "avx512bw"},
    {"avx512pf",     "__AVX512PF__",     "avx512f"},   {"avx512vp2intersect", "__AVX512VP2INTERSECT__", "avx512dq"},
    {"avxifma",      "__AVXIFMA__",      "avx2"},      {"avxneconvert",       "__AVXNECONVERT__",       "avx2"},
    {"avxvnniint16", "__AVXVNNIINT16__", "avx2"},      {"avxvnniint8",        "__AVXVNNIINT8__",        "avx2"},
    {"cldemote",     "__CLDEMOTE__",     ""},          {"clzero",             "__CLZERO__",             ""},
    {"cmpccxadd",    "__CMPCCXADD__",    ""},          {"cx16",               "",                       ""},
    {"enqcmd",       "__ENQCMD__",       ""},          {"evex512",            "",                       ""},
    {"fma4",         "__FMA4__",         "avx sse4a"}, {"hle",                "",                       ""},
    {"hreset",       "__HRESET__",       ""},          {"kl",                 "__KL__",                 ""},
    {"lwp",          "__LWP__",          ""},          {"mwait",              "",                       ""},
    {"mwaitx",       "__MWAITX__",       ""},          {"pconfig",            "__PCONFIG__",            ""},
    {"prefetchi",    "__PREFETCHI__",    ""},          {"prefetchwt1",        "__PREFETCHWT1__",        ""},
    {"ptwrite",      "__PTWRITE__",      ""},          {"raoint",             "__RAOINT__",             ""},
    {"rtm",          "__RTM__",          ""},          {"sgx",                "__SGX__",                ""},
    {"sha512",       "__SHA512__",       "avx"},       {"shstk",              "__SHSTK__",              ""},
    {"sm3",          "__SM3__",          "avx"},       {"sm4",                "__SM4__",                "avx"},
    {"tbm",          "__TBM__",          ""},          {"tsxldtrk",           "__TSXLDTRK__",           ""},
    {"uintr",        "__UINTR__",        ""},          {"usermsr",            "__USER_MSR__",           ""},
    {"wbnoinvd",     "__WBNOINVD__",     ""},          {"widekl",             "__KL__ __WIDEKL__",      ""},
    {"xop",          "__FMA4__ __XOP__", "avx sse4a"},
};
static_assert(sizeof isa_extras / sizeof isa_extras[0] <= 64, "IsaState::extra: one bit per extra extension");
constexpr u64 isa_default = isa_haswell;

const IsaFlag* isa_find_flag(StringView ext) {
    for (const IsaFlag& f : isa_flags)
        if (ext == f.name) return &f;
    return nullptr;
}

u64 isa_native() {
#if defined(__x86_64__)
    auto cpuid = [](u32 leaf, u32 sub, u32* r) {
        __asm__ volatile("cpuid" : "=a"(r[0]), "=b"(r[1]), "=c"(r[2]), "=d"(r[3]) : "a"(leaf), "c"(sub));
    };
    u32 l0[4], l1[4], l7[4] = {}, l71[4] = {}, ld1[4] = {}, e0[4], e1[4] = {}, e8[4] = {};
    cpuid(0, 0, l0);
    cpuid(1, 0, l1);
    if (l0[0] >= 7) cpuid(7, 0, l7), cpuid(7, 1, l71);
    if (l0[0] >= 13) cpuid(13, 1, ld1);
    cpuid(0x80000000u, 0, e0);
    if (e0[0] >= 0x80000001u) cpuid(0x80000001u, 0, e1);
    if (e0[0] >= 0x80000008u) cpuid(0x80000008u, 0, e8);
    u64 xcr0 = 0;
    if (l1[2] >> 27 & 1) {
        u32 lo, hi;
        __asm__ volatile("xgetbv" : "=a"(lo), "=d"(hi) : "c"(0));
        xcr0 = u64(hi) << 32 | lo;
    }
    const u32 w[10] = {l1[3], l1[2], l7[1], e1[2], l7[2], l7[3], e1[3], e8[1], ld1[0], l71[0]};
    u64 isa = 0, gone = 0;
    for (const IsaCpuid& b : isa_cpuid)
        (w[b.word] >> b.bit & 1 ? isa : gone) |= b.ext;
    isa &= ~gone;
    if ((xcr0 & 6) != 6) isa &= ~(isa_ymm_state | isa_zmm_state);
    if ((xcr0 & 0xE6) != 0xE6 || !(isa & Avx512)) isa &= ~isa_zmm_state;
    return isa;
#else
    return isa_default;
#endif
}

struct IsaState {
    u64 base = isa_default, on = 0, off = 0;
    u64 bits() const { return (base & ~off) | on; }
    void enable(u64 s) { on |= s, off &= ~s; }
    void disable(u64 u) { off |= u, on &= ~u; }
    bool apply(StringView a) {
        if (a.starts_with("-mtune=")) return true;
        if (a.starts_with("-march=")) {
            StringView m = a.substr(7);
            if (m == "native") return base = isa_native(), true;
            for (const IsaArch& c : isa_arches)
                if (m == c.name) return base = c.bits, true;
            return false;
        }
        if (!a.starts_with("-m")) return false;
        bool no = a.starts_with("-mno-");
        StringView name = a.substr(no ? 5 : 2);
        if (const IsaFlag* f = isa_find_flag(name)) {
            if (!no) return enable(f->set), true;
            disable(f->unset);
            for (usize k = 0; k < extras(); ++k)
                if (implied(k) & f->unset) extra &= ~(u64{1} << k);
            return true;
        }
        for (usize k = 0; k < extras(); ++k) {
            if (name != isa_extras[k].name) continue;
            if (!no) {
                extra |= u64{1} << k;
                enable(implied(k));
                return true;
            }
            for (usize j = 0; j < extras(); ++j)
                if (j == k || shares_macro(isa_extras[j].own, isa_extras[k].own)) extra &= ~(u64{1} << j);
            return true;
        }
        return false;
    }
    u64 extra = 0;
    static usize extras() { return sizeof isa_extras / sizeof isa_extras[0]; }
    static u64 implied(usize k) {
        u64 r = 0;
        for (StringView n : Ftl::split(isa_extras[k].implies, ' '))
            if (const IsaFlag* f = isa_find_flag(n)) r |= f->set;
        return r;
    }
    static bool shares_macro(StringView a, StringView b) {
        for (StringView m : Ftl::split(b, ' '))
            for (StringView x : Ftl::split(a, ' '))
                if (!m.empty() && x == m) return true;
        return false;
    }
    String extra_predefs() const {
        String out;
        for (usize k = 0; k < extras(); ++k) {
            if (!(extra >> k & 1) || !*isa_extras[k].own) continue;
            for (StringView n : Ftl::split(isa_extras[k].own, ' ')) {
                String d = "#define " + String(n) + " 1\n";
                if (out.find(d) == String::npos) out += d;
            }
        }
        return out;
    }
};

String isa_predefs(u64 isa) {
    static const Pair<u64, const char*> macros[] = {
        {Sse2, "#define __MMX__ 1\n"
               "#define __SSE__ 1\n"
               "#define __SSE2__ 1\n"
               "#define __FXSR__ 1\n"
               "#define __SSE_MATH__ 1\n"
               "#define __SSE2_MATH__ 1\n"
               "#define __MMX_WITH_SSE__ 1\n"},
        {Sse3, "#define __SSE3__ 1\n"},                      {Ssse3, "#define __SSSE3__ 1\n"},
        {Sse41, "#define __SSE4_1__ 1\n"},                   {Sse42, "#define __SSE4_2__ 1\n"},
        {Crc32, "#define __CRC32__ 1\n"},                    {Popcnt, "#define __POPCNT__ 1\n"},
        {Avx, "#define __AVX__ 1\n"},                        {Avx2, "#define __AVX2__ 1\n"},
        {Fma, "#define __FMA__ 1\n"},                        {F16c, "#define __F16C__ 1\n"},
        {Bmi, "#define __BMI__ 1\n"},                        {Bmi2, "#define __BMI2__ 1\n"},
        {Lzcnt, "#define __LZCNT__ 1\n"},                    {Movbe, "#define __MOVBE__ 1\n"},
        {Pclmul, "#define __PCLMUL__ 1\n"},                  {Aes, "#define __AES__ 1\n"},
        {Sha, "#define __SHA__ 1\n"},                        {Adx, "#define __ADX__ 1\n"},
        {Rdrnd, "#define __RDRND__ 1\n"},                    {Rdseed, "#define __RDSEED__ 1\n"},
        {Xsave, "#define __XSAVE__ 1\n"},                    {Xsaveopt, "#define __XSAVEOPT__ 1\n"},
        {Xsavec, "#define __XSAVEC__ 1\n"},                  {Xsaves, "#define __XSAVES__ 1\n"},
        {Fsgsbase, "#define __FSGSBASE__ 1\n"},              {Prfchw, "#define __PRFCHW__ 1\n"},
        {Sahf, "#define __LAHF_SAHF__ 1\n"},                 {Clflushopt, "#define __CLFLUSHOPT__ 1\n"},
        {Clwb, "#define __CLWB__ 1\n"},                      {Sse4a, "#define __SSE4A__ 1\n"},
        {Abm, "#define __ABM__ 1\n"},                        {Vpclmulqdq, "#define __VPCLMULQDQ__ 1\n"},
        {Gfni, "#define __GFNI__ 1\n"},                      {Vaes, "#define __VAES__ 1\n"},
        {AvxVnni, "#define __AVXVNNI__ 1\n"},                {Rdpid, "#define __RDPID__ 1\n"},
        {Pku, "#define __PKU__ 1\n"},                        {Movdiri, "#define __MOVDIRI__ 1\n"},
        {Movdir64b, "#define __MOVDIR64B__ 1\n"},            {Serialize, "#define __SERIALIZE__ 1\n"},
        {Waitpkg, "#define __WAITPKG__ 1\n"},
        {Avx512, "#define __AVX512F__ 1\n"
                 "#define __AVX512BW__ 1\n"
                 "#define __AVX512CD__ 1\n"
                 "#define __AVX512DQ__ 1\n"
                 "#define __AVX512VL__ 1\n"
                 "#define __EVEX256__ 1\n"},
        {Avx512Icl, "#define __AVX512VBMI__ 1\n"
                    "#define __AVX512VBMI2__ 1\n"
                    "#define __AVX512VPOPCNTDQ__ 1\n"
                    "#define __AVX512BITALG__ 1\n"
                    "#define __AVX512IFMA__ 1\n"},
        {Avx512Vnni, "#define __AVX512VNNI__ 1\n"},          {Avx512Bf16, "#define __AVX512BF16__ 1\n"},
    };
    String out;
    for (auto& [bit, lines] : macros)
        if (isa & bit) out += lines;
    return out;
}

u64 pragma_target_isa(StringView src, u64 isa, const Vec<usize>& pragmas) {
    if constexpr (Ftl::arch_info.arch != Ftl::Arch::X64) return isa;
    int pushed = 0;
    for (usize p : pragmas) {
        StringView word = src.substr(p + 12, 12);
        if (word.starts_with("push_options")) ++pushed;
        if (word.starts_with("pop_options") && pushed) --pushed;
        if (!word.starts_with("target")) continue;
        usize a = src.find('"', p), e = src.find('\n', p);
        if (a == StringView::npos || a > e) continue;
        usize b = src.find('"', a + 1);
        if (b == StringView::npos || b > e) continue;
        for (StringView item : Ftl::split(src.substr(a + 1, b - a - 1), ',')) {
            if (pushed && !item.starts_with("no-")) continue;
            IsaState s{isa};
            if (item.starts_with("arch=")) {
                if (s.apply("-m" + String(item))) isa |= s.base;
            } else if (s.apply("-m" + String(item))) {
                isa = s.bits();
            }
        }
    }
    return isa;
}

u64 pragma_program_isa(StringView src, u64 isa, const Vec<usize>& pragmas) {
    return isa & pragma_target_isa(src, isa, pragmas);
}

}
