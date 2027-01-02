// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include "device_functions.h"

#define __FTL_ATOM(R, NAME, OP) \
  __FTL_PTX(R, NAME, (volatile void* p, R v), "atom." OP " %0, [%1], %2;") \
  __FTL_PTX(R, NAME##_sys, (volatile void* p, R v), "atom.sys." OP " %0, [%1], %2;")
__FTL_ATOM(int, __ftl_atom_add_s32, "add.u32")
__FTL_ATOM(unsigned, __ftl_atom_add_u32, "add.u32")
__FTL_ATOM(long long, __ftl_atom_add_s64, "add.u64")
__FTL_ATOM(unsigned long long, __ftl_atom_add_u64, "add.u64")
__FTL_ATOM(float, __ftl_atom_add_f32, "add.f32")
__FTL_ATOM(double, __ftl_atom_add_f64, "add.f64")
__FTL_ATOM(unsigned, __ftl_atom_exch_b32, "exch.b32")
__FTL_ATOM(unsigned long long, __ftl_atom_exch_b64, "exch.b64")
__FTL_ATOM(int, __ftl_atom_min_s32, "min.s32")
__FTL_ATOM(unsigned, __ftl_atom_min_u32, "min.u32")
__FTL_ATOM(long long, __ftl_atom_min_s64, "min.s64")
__FTL_ATOM(unsigned long long, __ftl_atom_min_u64, "min.u64")
__FTL_ATOM(int, __ftl_atom_max_s32, "max.s32")
__FTL_ATOM(unsigned, __ftl_atom_max_u32, "max.u32")
__FTL_ATOM(long long, __ftl_atom_max_s64, "max.s64")
__FTL_ATOM(unsigned long long, __ftl_atom_max_u64, "max.u64")
__FTL_ATOM(unsigned, __ftl_atom_inc_u32, "inc.u32")
__FTL_ATOM(unsigned, __ftl_atom_dec_u32, "dec.u32")
__FTL_ATOM(unsigned, __ftl_atom_and_b32, "and.b32")
__FTL_ATOM(unsigned, __ftl_atom_or_b32, "or.b32")
__FTL_ATOM(unsigned, __ftl_atom_xor_b32, "xor.b32")
__FTL_ATOM(unsigned long long, __ftl_atom_and_b64, "and.b64")
__FTL_ATOM(unsigned long long, __ftl_atom_or_b64, "or.b64")
__FTL_ATOM(unsigned long long, __ftl_atom_xor_b64, "xor.b64")
#undef __FTL_ATOM
#define __FTL_CAS(NAME, SCOPE) \
  __FTL_PTX(unsigned, __ftl_atom_cas_b32##NAME, (volatile void* p, unsigned c, unsigned v), \
            "atom" SCOPE ".cas.b32 %0, [%1], %2, %3;") \
  __FTL_PTX(unsigned long long, __ftl_atom_cas_b64##NAME, \
            (volatile void* p, unsigned long long c, unsigned long long v), \
            "atom" SCOPE ".cas.b64 %0, [%1], %2, %3;") \
  __FTL_PTX(unsigned, __ftl_atom_cas_b16##NAME, (volatile void* p, unsigned c, unsigned v), \
            "{ .reg .b16 c, v, r; mov.b32 {c, _}, %2; mov.b32 {v, _}, %3; " \
            "atom" SCOPE ".cas.b16 r, [%1], c, v; mov.b32 %0, {r, 0}; }")
__FTL_CAS(, "")
__FTL_CAS(_sys, ".sys")
#undef __FTL_CAS

#define __FTL_A2(NAME, T, OP, U) \
  __ftl_d T NAME(volatile T* p, T v) { return __builtin_bit_cast(T, __ftl_atom_##OP(p, __builtin_bit_cast(U, v))); } \
  __ftl_d T NAME##_block(volatile T* p, T v) { return NAME(p, v); } \
  __ftl_d T NAME##_system(volatile T* p, T v) { \
    return __builtin_bit_cast(T, __ftl_atom_##OP##_sys(p, __builtin_bit_cast(U, v))); \
  }
#define __FTL_A3(NAME, T, OP, U) \
  __ftl_d T NAME(volatile T* p, T c, T v) { \
    return __builtin_bit_cast(T, __ftl_atom_##OP(p, __builtin_bit_cast(U, c), __builtin_bit_cast(U, v))); \
  } \
  __ftl_d T NAME##_block(volatile T* p, T c, T v) { return NAME(p, c, v); } \
  __ftl_d T NAME##_system(volatile T* p, T c, T v) { \
    return __builtin_bit_cast(T, __ftl_atom_##OP##_sys(p, __builtin_bit_cast(U, c), __builtin_bit_cast(U, v))); \
  }
#define __FTL_ASUB(T, U) \
  __ftl_d T atomicSub(volatile T* p, T v) { return (T)atomicAdd((volatile U*)p, (U)-(U)v); } \
  __ftl_d T atomicSub_block(volatile T* p, T v) { return atomicSub(p, v); } \
  __ftl_d T atomicSub_system(volatile T* p, T v) { return (T)atomicAdd_system((volatile U*)p, (U)-(U)v); }
typedef unsigned long long __ftl_ull;
__FTL_A2(atomicAdd, int, add_s32, int)
__FTL_A2(atomicAdd, unsigned, add_u32, unsigned)
__FTL_A2(atomicAdd, long, add_s64, long long)
__FTL_A2(atomicAdd, unsigned long, add_u64, __ftl_ull)
__FTL_A2(atomicAdd, long long, add_s64, long long)
__FTL_A2(atomicAdd, unsigned long long, add_u64, __ftl_ull)
__FTL_A2(atomicAdd, float, add_f32, float)
__FTL_A2(atomicAdd, double, add_f64, double)
__FTL_ASUB(int, unsigned)
__FTL_ASUB(unsigned, unsigned)
__FTL_ASUB(long, __ftl_ull)
__FTL_ASUB(unsigned long, __ftl_ull)
__FTL_ASUB(long long, __ftl_ull)
__FTL_ASUB(unsigned long long, __ftl_ull)
__FTL_ASUB(float, float)
__FTL_ASUB(double, double)
#undef __FTL_ASUB
__FTL_A2(atomicExch, int, exch_b32, unsigned)
__FTL_A2(atomicExch, unsigned, exch_b32, unsigned)
__FTL_A2(atomicExch, long, exch_b64, __ftl_ull)
__FTL_A2(atomicExch, unsigned long, exch_b64, __ftl_ull)
__FTL_A2(atomicExch, long long, exch_b64, __ftl_ull)
__FTL_A2(atomicExch, unsigned long long, exch_b64, __ftl_ull)
__FTL_A2(atomicExch, float, exch_b32, unsigned)
__FTL_A2(atomicExch, double, exch_b64, __ftl_ull)
#define __FTL_AMM(NAME, OP) \
  __FTL_A2(NAME, int, OP##_s32, int) \
  __FTL_A2(NAME, unsigned, OP##_u32, unsigned) \
  __FTL_A2(NAME, long, OP##_s64, long long) \
  __FTL_A2(NAME, unsigned long, OP##_u64, __ftl_ull) \
  __FTL_A2(NAME, long long, OP##_s64, long long) \
  __FTL_A2(NAME, unsigned long long, OP##_u64, __ftl_ull)
__FTL_AMM(atomicMin, min)
__FTL_AMM(atomicMax, max)
#undef __FTL_AMM
__FTL_A2(atomicInc, unsigned, inc_u32, unsigned)
__FTL_A2(atomicDec, unsigned, dec_u32, unsigned)
#define __FTL_ABIT(NAME, OP) \
  __FTL_A2(NAME, int, OP##_b32, unsigned) \
  __FTL_A2(NAME, unsigned, OP##_b32, unsigned) \
  __FTL_A2(NAME, long, OP##_b64, __ftl_ull) \
  __FTL_A2(NAME, unsigned long, OP##_b64, __ftl_ull) \
  __FTL_A2(NAME, long long, OP##_b64, __ftl_ull) \
  __FTL_A2(NAME, unsigned long long, OP##_b64, __ftl_ull)
__FTL_ABIT(atomicAnd, and)
__FTL_ABIT(atomicOr, or)
__FTL_ABIT(atomicXor, xor)
#undef __FTL_ABIT
__FTL_A3(atomicCAS, int, cas_b32, unsigned)
__FTL_A3(atomicCAS, unsigned, cas_b32, unsigned)
__ftl_d unsigned short atomicCAS(volatile unsigned short* p, unsigned short c, unsigned short v) {
  return (unsigned short)__ftl_atom_cas_b16(p, c, v);
}
__ftl_d unsigned short atomicCAS_block(volatile unsigned short* p, unsigned short c, unsigned short v) {
  return atomicCAS(p, c, v);
}
__ftl_d unsigned short atomicCAS_system(volatile unsigned short* p, unsigned short c, unsigned short v) {
  return (unsigned short)__ftl_atom_cas_b16_sys(p, c, v);
}
__FTL_A3(atomicCAS, long, cas_b64, __ftl_ull)
__FTL_A3(atomicCAS, unsigned long, cas_b64, __ftl_ull)
__FTL_A3(atomicCAS, long long, cas_b64, __ftl_ull)
__FTL_A3(atomicCAS, unsigned long long, cas_b64, __ftl_ull)
__FTL_A3(atomicCAS, float, cas_b32, unsigned)
__FTL_A3(atomicCAS, double, cas_b64, __ftl_ull)
#undef __FTL_A2
#if __CUDA_ARCH__ >= 900
#define __FTL_VECTOR_ADD(SUFFIX, SCOPE) \
  __ftl_d float2 atomicAdd##SUFFIX(float2* p, float2 v) { \
    float2 r; \
    asm volatile("atom%S2" SCOPE ".add.v2.f32 {%0, %1}, [%R2], {%3, %4};" \
                 : "=f"(r.x), "=f"(r.y) : "l"(p), "f"(v.x), "f"(v.y) : "memory"); \
    return r; \
  } \
  __ftl_d float4 atomicAdd##SUFFIX(float4* p, float4 v) { \
    float4 r; \
    asm volatile("atom%S4" SCOPE ".add.v4.f32 {%0, %1, %2, %3}, [%R4], {%5, %6, %7, %8};" \
                 : "=f"(r.x), "=f"(r.y), "=f"(r.z), "=f"(r.w) \
                 : "l"(p), "f"(v.x), "f"(v.y), "f"(v.z), "f"(v.w) \
                 : "memory"); \
    return r; \
  }
__FTL_VECTOR_ADD(, "")
__FTL_VECTOR_ADD(_block, ".cta")
__FTL_VECTOR_ADD(_system, ".sys")
#undef __FTL_VECTOR_ADD
#endif
#undef __FTL_A3
template <bool> struct __ftl_is16 {};
template <> struct __ftl_is16<true> { using t = void; };
#if defined(__CUDA_ARCH__) && __CUDA_ARCH__ < 900
#define __FTL_A16(NAME) static_assert(sizeof(T) != 16, #NAME " on 128 bits needs -arch=sm_90 or newer");
#else
#define __FTL_A16(NAME)
#endif
#define __FTL_WIDE(SUFFIX, SCOPE) \
  template <class T, class = typename __ftl_is16<sizeof(T) == 16 && alignof(T) == 16>::t> \
  __ftl_d T atomicCAS##SUFFIX(T* p, T c, T v) { \
    __FTL_A16(atomicCAS##SUFFIX) \
    unsigned __int128 r, x = __builtin_bit_cast(unsigned __int128, c), y = __builtin_bit_cast(unsigned __int128, v); \
    asm volatile("atom%S1" SCOPE ".cas.b128 %0, [%R1], %2, %3;" : "=q"(r) : "l"(p), "q"(x), "q"(y) : "memory"); \
    return __builtin_bit_cast(T, r); \
  } \
  template <class T, class = typename __ftl_is16<sizeof(T) == 16 && alignof(T) == 16>::t> \
  __ftl_d T atomicExch##SUFFIX(T* p, T v) { \
    __FTL_A16(atomicExch##SUFFIX) \
    unsigned __int128 r, x = __builtin_bit_cast(unsigned __int128, v); \
    asm volatile("atom%S1" SCOPE ".exch.b128 %0, [%R1], %2;" : "=q"(r) : "l"(p), "q"(x) : "memory"); \
    return __builtin_bit_cast(T, r); \
  }
__FTL_WIDE(, "")
__FTL_WIDE(_block, ".cta")
__FTL_WIDE(_system, ".sys")
#undef __FTL_WIDE
#undef __FTL_A16

#include "nv_atomic.h"
