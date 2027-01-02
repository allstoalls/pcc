// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include "device_launch_parameters.h"

#define __FTL_PURE __attribute__((const))
#define __FTL_PTX(R, NAME, ARGS, TEXT) extern "C" __device__ R NAME ARGS __asm__("ptx:" TEXT);
#define __FTL_PTXC(R, NAME, ARGS, TEXT) extern "C" __device__ R NAME ARGS __asm__("ptx:" TEXT) __FTL_PURE;

#define __FTL_SREG(R, NAME, REG) __FTL_PTXC(R, NAME, (), "mov.u32 %0, %" REG ";")
__FTL_SREG(unsigned, __ftl_laneid, "laneid")
__FTL_SREG(unsigned, __ftl_lanemask_eq, "lanemask_eq")
__FTL_SREG(unsigned, __ftl_lanemask_lt, "lanemask_lt")
#undef __FTL_SREG
__FTL_PTX(unsigned long long, __ftl_clock64, (), "mov.u64 %0, %clock64;")
__ftl_d long long clock64() { return (long long)__ftl_clock64(); }
#ifdef __CUDA_ARCH__
extern "C" __device__ inline long __ftl_dev_clock() { return (long)__ftl_clock64(); }
#endif

__FTL_PTX(void, __syncthreads, (), "bar.sync 0;")
__FTL_PTX(int, __syncthreads_count, (int p), "{ .reg .pred p; setp.ne.b32 p, %1, 0; bar.red.popc.u32 %0, 0, p; }")
__FTL_PTX(int, __syncthreads_and, (int p),
          "{ .reg .pred p, q; setp.ne.b32 p, %1, 0; bar.red.and.pred q, 0, p; selp.b32 %0, 1, 0, q; }")
__FTL_PTX(int, __syncthreads_or, (int p),
          "{ .reg .pred p, q; setp.ne.b32 p, %1, 0; bar.red.or.pred q, 0, p; selp.b32 %0, 1, 0, q; }")
__FTL_PTX(void, __syncwarp, (unsigned mask = 0xffffffffu), "bar.warp.sync %1;")
__FTL_PTX(void, __barrier_sync, (unsigned id), "barrier.sync %1;")
__FTL_PTX(void, __barrier_sync_count, (unsigned id, unsigned count), "barrier.sync %1, %2;")
__FTL_PTX(void, __threadfence_block, (), "membar.cta;")
__FTL_PTX(void, __threadfence, (), "membar.gl;")
__FTL_PTX(void, __threadfence_system, (), "membar.sys;")
__FTL_PTX(void, __trap, (), "trap;")
__FTL_PTX(void, __ftl_brkpt, (), "brkpt;")
__FTL_PTX(void, __nanosleep, (unsigned ns), "nanosleep.u32 %1;")
#define __brkpt(...) __ftl_brkpt()
__ftl_d void* __nv_associate_access_property(const void* p, unsigned long long) { return const_cast<void*>(p); }
#define __debugbreak() __ftl_brkpt()
#ifndef __assume
#define __assume(x) __builtin_assume(x)
#endif

__FTL_PTX(int, __all_sync, (unsigned mask, int p),
          "{ .reg .pred p, q; setp.ne.b32 p, %2, 0; vote.sync.all.pred q, p, %1; selp.b32 %0, 1, 0, q; }")
__FTL_PTX(int, __any_sync, (unsigned mask, int p),
          "{ .reg .pred p, q; setp.ne.b32 p, %2, 0; vote.sync.any.pred q, p, %1; selp.b32 %0, 1, 0, q; }")
__FTL_PTX(int, __uni_sync, (unsigned mask, int p),
          "{ .reg .pred p, q; setp.ne.b32 p, %2, 0; vote.sync.uni.pred q, p, %1; selp.b32 %0, 1, 0, q; }")
__FTL_PTX(unsigned, __ballot_sync, (unsigned mask, int p),
          "{ .reg .pred p; setp.ne.b32 p, %2, 0; vote.sync.ballot.b32 %0, p, %1; }")
__FTL_PTX(unsigned, __activemask, (), "activemask.b32 %0;")
__ftl_d int __all(int p) { return __all_sync(__activemask(), p); }
__ftl_d int __any(int p) { return __any_sync(__activemask(), p); }
__ftl_d unsigned __ballot(int p) { return __ballot_sync(__activemask(), p); }
__FTL_PTXC(unsigned, __fns, (unsigned mask, unsigned base, int offset), "fns.b32 %0, %1, %2, %3;")

#include "warp_functions.h"
#include "atomic_functions.h"

__FTL_PTXC(unsigned, __ftl_popc32, (unsigned x), "popc.b32 %0, %1;")
__FTL_PTXC(unsigned, __ftl_popc64, (unsigned long long x), "popc.b64 %0, %1;")
__FTL_PTXC(unsigned, __ftl_clz32, (unsigned x), "clz.b32 %0, %1;")
__FTL_PTXC(unsigned, __ftl_clz64, (unsigned long long x), "clz.b64 %0, %1;")
__FTL_PTXC(unsigned, __brev, (unsigned x), "brev.b32 %0, %1;")
__FTL_PTXC(unsigned long long, __brevll, (unsigned long long x), "brev.b64 %0, %1;")
__FTL_PTXC(int, __ftl_ffs32, (unsigned x),
           "{ .reg .b32 t; brev.b32 t, %1; bfind.shiftamt.u32 t, t; add.s32 %0, t, 1; }")
__FTL_PTXC(int, __ftl_ffs64, (unsigned long long x),
           "{ .reg .b64 t; .reg .b32 u; brev.b64 t, %1; bfind.shiftamt.u64 u, t; add.s32 %0, u, 1; }")
__ftl_d int __popc(unsigned x) { return (int)__ftl_popc32(x); }
__ftl_d int __popcll(unsigned long long x) { return (int)__ftl_popc64(x); }
__ftl_d int __clz(int x) { return (int)__ftl_clz32((unsigned)x); }
__ftl_d int __clzll(long long x) { return (int)__ftl_clz64((unsigned long long)x); }
__ftl_d int __ffs(int x) { return __ftl_ffs32((unsigned)x); }
__ftl_d int __ffsll(long long x) { return __ftl_ffs64((unsigned long long)x); }
__ftl_d unsigned __bitreverse(unsigned x) { return __brev(x); }
__ftl_hd unsigned short __nv_bswap16(unsigned short x) { return __builtin_bswap16(x); }
__ftl_hd unsigned __nv_bswap32(unsigned x) { return __builtin_bswap32(x); }
__ftl_hd unsigned long long __nv_bswap64(unsigned long long x) { return __builtin_bswap64(x); }
__FTL_PTXC(int, __mulhi, (int a, int b), "mul.hi.s32 %0, %1, %2;")
__FTL_PTXC(unsigned, __umulhi, (unsigned a, unsigned b), "mul.hi.u32 %0, %1, %2;")
__FTL_PTXC(long long, __mul64hi, (long long a, long long b), "mul.hi.s64 %0, %1, %2;")
__FTL_PTXC(unsigned long long, __umul64hi, (unsigned long long a, unsigned long long b), "mul.hi.u64 %0, %1, %2;")
__FTL_PTXC(int, __mul24, (int a, int b), "mul24.lo.s32 %0, %1, %2;")
__FTL_PTXC(unsigned, __umul24, (unsigned a, unsigned b), "mul24.lo.u32 %0, %1, %2;")
__FTL_PTXC(int, __ftl_sad_s32, (int a, int b, int c), "sad.s32 %0, %1, %2, %3;")
__FTL_PTXC(unsigned, __usad, (unsigned a, unsigned b, unsigned c), "sad.u32 %0, %1, %2, %3;")
__ftl_d unsigned __sad(int a, int b, unsigned c) { return (unsigned)__ftl_sad_s32(a, b, (int)c); }
__FTL_PTXC(unsigned, __ftl_prmt, (unsigned a, unsigned b, unsigned s), "prmt.b32 %0, %1, %2, %3;")
__ftl_d unsigned __byte_perm(unsigned a, unsigned b, unsigned s) { return __ftl_prmt(a, b, s & 0x7777u); }
__FTL_PTXC(unsigned, __funnelshift_l, (unsigned lo, unsigned hi, unsigned s), "shf.l.wrap.b32 %0, %1, %2, %3;")
__FTL_PTXC(unsigned, __funnelshift_r, (unsigned lo, unsigned hi, unsigned s), "shf.r.wrap.b32 %0, %1, %2, %3;")
__FTL_PTXC(unsigned, __funnelshift_lc, (unsigned lo, unsigned hi, unsigned s), "shf.l.clamp.b32 %0, %1, %2, %3;")
__FTL_PTXC(unsigned, __funnelshift_rc, (unsigned lo, unsigned hi, unsigned s), "shf.r.clamp.b32 %0, %1, %2, %3;")
__FTL_PTXC(unsigned, __ftl_dp4a_uu, (unsigned a, unsigned b, unsigned c), "dp4a.u32.u32 %0, %1, %2, %3;")
__FTL_PTXC(int, __ftl_dp4a_ss, (int a, int b, int c), "dp4a.s32.s32 %0, %1, %2, %3;")
__FTL_PTXC(int, __ftl_dp4a_us, (unsigned a, int b, int c), "dp4a.u32.s32 %0, %1, %2, %3;")
__FTL_PTXC(int, __ftl_dp4a_su, (int a, unsigned b, int c), "dp4a.s32.u32 %0, %1, %2, %3;")
__ftl_d unsigned __dp4a(unsigned a, unsigned b, unsigned c) { return __ftl_dp4a_uu(a, b, c); }
__ftl_d int __dp4a(int a, int b, int c) { return __ftl_dp4a_ss(a, b, c); }
__ftl_d int __dp4a(unsigned a, int b, int c) { return __ftl_dp4a_us(a, b, c); }
__ftl_d int __dp4a(int a, unsigned b, int c) { return __ftl_dp4a_su(a, b, c); }
#define __FTL_DP2A(HALF) \
  __ftl_d unsigned __dp2a_##HALF(unsigned a, unsigned b, unsigned c) { return __ftl_dp2a_##HALF##_uu(a, b, c); } \
  __ftl_d int __dp2a_##HALF(int a, int b, int c) { return __ftl_dp2a_##HALF##_ss(a, b, c); }
__FTL_PTXC(unsigned, __ftl_dp2a_lo_uu, (unsigned a, unsigned b, unsigned c), "dp2a.lo.u32.u32 %0, %1, %2, %3;")
__FTL_PTXC(int, __ftl_dp2a_lo_ss, (int a, int b, int c), "dp2a.lo.s32.s32 %0, %1, %2, %3;")
__FTL_PTXC(unsigned, __ftl_dp2a_hi_uu, (unsigned a, unsigned b, unsigned c), "dp2a.hi.u32.u32 %0, %1, %2, %3;")
__FTL_PTXC(int, __ftl_dp2a_hi_ss, (int a, int b, int c), "dp2a.hi.s32.s32 %0, %1, %2, %3;")
__FTL_DP2A(lo)
__FTL_DP2A(hi)
#undef __FTL_DP2A
__ftl_d int __rhadd(int a, int b) { return (a | b) - ((a ^ b) >> 1); }
__ftl_d int __hadd(int a, int b) { return (a & b) + ((a ^ b) >> 1); }
__ftl_d unsigned __uhadd(unsigned a, unsigned b) { return (unsigned)(((unsigned long long)a + b) >> 1); }
__ftl_d unsigned __urhadd(unsigned a, unsigned b) { return (unsigned)(((unsigned long long)a + b + 1) >> 1); }

#define __FTL_FLUSH "%{z}"
#define __FTL_MODE_rn "rn"
#define __FTL_MODE_rz "rz"
#define __FTL_MODE_ru "rp"
#define __FTL_MODE_rd "rm"
#define __FTL_FP(M) \
  __FTL_PTXC(float, __fadd_##M, (float a, float b), "add." __FTL_MODE_##M __FTL_FLUSH ".f32 %0, %1, %2;") \
  __FTL_PTXC(float, __fsub_##M, (float a, float b), "sub." __FTL_MODE_##M __FTL_FLUSH ".f32 %0, %1, %2;") \
  __FTL_PTXC(float, __fmul_##M, (float a, float b), "mul." __FTL_MODE_##M __FTL_FLUSH ".f32 %0, %1, %2;") \
  __FTL_PTXC(float, __fdiv_##M, (float a, float b), "div." __FTL_MODE_##M __FTL_FLUSH ".f32 %0, %1, %2;") \
  __FTL_PTXC(float, __fmaf_##M, (float a, float b, float c), "fma." __FTL_MODE_##M __FTL_FLUSH ".f32 %0, %1, %2, %3;") \
  __FTL_PTXC(float, __fsqrt_##M, (float a), "sqrt." __FTL_MODE_##M __FTL_FLUSH ".f32 %0, %1;") \
  __FTL_PTXC(float, __frcp_##M, (float a), "rcp." __FTL_MODE_##M __FTL_FLUSH ".f32 %0, %1;") \
  __FTL_PTXC(double, __dadd_##M, (double a, double b), "add." __FTL_MODE_##M ".f64 %0, %1, %2;") \
  __FTL_PTXC(double, __dsub_##M, (double a, double b), "sub." __FTL_MODE_##M ".f64 %0, %1, %2;") \
  __FTL_PTXC(double, __dmul_##M, (double a, double b), "mul." __FTL_MODE_##M ".f64 %0, %1, %2;") \
  __FTL_PTXC(double, __ddiv_##M, (double a, double b), "div." __FTL_MODE_##M ".f64 %0, %1, %2;") \
  __FTL_PTXC(double, __fma_##M, (double a, double b, double c), "fma." __FTL_MODE_##M ".f64 %0, %1, %2, %3;") \
  __FTL_PTXC(double, __dsqrt_##M, (double a), "sqrt." __FTL_MODE_##M ".f64 %0, %1;") \
  __FTL_PTXC(double, __drcp_##M, (double a), "rcp." __FTL_MODE_##M ".f64 %0, %1;") \
  __FTL_PTXC(float, __int2float_##M, (int a), "cvt." __FTL_MODE_##M ".f32.s32 %0, %1;") \
  __FTL_PTXC(float, __uint2float_##M, (unsigned a), "cvt." __FTL_MODE_##M ".f32.u32 %0, %1;") \
  __FTL_PTXC(float, __ll2float_##M, (long long a), "cvt." __FTL_MODE_##M ".f32.s64 %0, %1;") \
  __FTL_PTXC(float, __ull2float_##M, (unsigned long long a), "cvt." __FTL_MODE_##M ".f32.u64 %0, %1;") \
  __FTL_PTXC(double, __ll2double_##M, (long long a), "cvt." __FTL_MODE_##M ".f64.s64 %0, %1;") \
  __FTL_PTXC(double, __ull2double_##M, (unsigned long long a), "cvt." __FTL_MODE_##M ".f64.u64 %0, %1;") \
  __FTL_PTXC(float, __double2float_##M, (double a), "cvt." __FTL_MODE_##M __FTL_FLUSH ".f32.f64 %0, %1;") \
  __FTL_PTXC(int, __float2int_##M, (float a), "cvt." __FTL_MODE_##M "i" __FTL_FLUSH ".s32.f32 %0, %1;") \
  __FTL_PTXC(unsigned, __float2uint_##M, (float a), "cvt." __FTL_MODE_##M "i" __FTL_FLUSH ".u32.f32 %0, %1;") \
  __FTL_PTXC(long long, __float2ll_##M, (float a), "cvt." __FTL_MODE_##M "i" __FTL_FLUSH ".s64.f32 %0, %1;") \
  __FTL_PTXC(unsigned long long, __float2ull_##M, (float a), "cvt." __FTL_MODE_##M "i" __FTL_FLUSH ".u64.f32 %0, %1;") \
  __FTL_PTXC(int, __double2int_##M, (double a), "cvt." __FTL_MODE_##M "i.s32.f64 %0, %1;") \
  __FTL_PTXC(unsigned, __double2uint_##M, (double a), "cvt." __FTL_MODE_##M "i.u32.f64 %0, %1;") \
  __FTL_PTXC(long long, __double2ll_##M, (double a), "cvt." __FTL_MODE_##M "i.s64.f64 %0, %1;") \
  __FTL_PTXC(unsigned long long, __double2ull_##M, (double a), "cvt." __FTL_MODE_##M "i.u64.f64 %0, %1;")
__FTL_FP(rn) __FTL_FP(rz) __FTL_FP(ru) __FTL_FP(rd)
#undef __FTL_FP
#define __FTL_FMA_IEEE(M) \
  __FTL_PTXC(float, __fmaf_ieee_##M, (float a, float b, float c), "fma." __FTL_MODE_##M ".f32 %0, %1, %2, %3;")
__FTL_FMA_IEEE(rn) __FTL_FMA_IEEE(rz) __FTL_FMA_IEEE(ru) __FTL_FMA_IEEE(rd)
#undef __FTL_FMA_IEEE
__FTL_PTXC(double, __int2double_rn, (int a), "cvt.rn.f64.s32 %0, %1;")
__FTL_PTXC(double, __uint2double_rn, (unsigned a), "cvt.rn.f64.u32 %0, %1;")
__FTL_PTXC(float, __ftl_rsqrt_f32, (float a), "rsqrt.approx" __FTL_FLUSH ".f32 %0, %1;")
__FTL_PTXC(double, __ftl_rsqrt_f64, (double a), "rsqrt.approx.f64 %0, %1;")
__FTL_PTXC(float, __saturatef, (float a), "cvt" __FTL_FLUSH ".sat.f32.f32 %0, %1;")
__FTL_PTXC(float, __ftl_div_approx, (float a, float b), "div.approx" __FTL_FLUSH ".f32 %0, %1, %2;")
__FTL_PTXC(float, __sinf, (float a), "sin.approx" __FTL_FLUSH ".f32 %0, %1;")
__FTL_PTXC(float, __cosf, (float a), "cos.approx" __FTL_FLUSH ".f32 %0, %1;")
__FTL_PTXC(float, __tanhf, (float a), "tanh.approx.f32 %0, %1;")
__FTL_PTXC(float, __log2f, (float a), "lg2.approx" __FTL_FLUSH ".f32 %0, %1;")
__FTL_PTXC(float, __ftl_ex2f, (float a), "ex2.approx" __FTL_FLUSH ".f32 %0, %1;")
__ftl_d float __fdividef(float a, float b) { return __ftl_div_approx(a, b); }
__ftl_d float __expf(float a) { return __ftl_ex2f(a * 1.442695041f); }
__ftl_d float __exp10f(float a) { return __ftl_ex2f(a * 3.321928095f); }
__ftl_d float __exp2f(float a) { return __ftl_ex2f(a); }
__ftl_d float __logf(float a) { return __log2f(a) * 0.6931471806f; }
__ftl_d float __log10f(float a) { return __log2f(a) * 0.3010299957f; }
__ftl_d float __powf(float a, float b) { return __ftl_ex2f(b * __log2f(a)); }
__ftl_d float __tanf(float a) { return __ftl_div_approx(__sinf(a), __cosf(a)); }
__ftl_d void __sincosf(float a, float* s, float* c) { *s = __sinf(a), *c = __cosf(a); }
__ftl_d float __frsqrt_rn(float a) {
  const bool small = a < 0x1p-62f, large = a > 0x1p62f;
  const float x = small ? a * 0x1p64f : large ? a * 0x1p-64f : a, y = __ftl_rsqrt_f32(x);
  const float square = y * y, rest = __builtin_fmaf(y, y, -square);
  const float e = __builtin_fmaf(-rest, x, __builtin_fmaf(-square, x, 1.0f));
  const float r = __builtin_fmaf(__builtin_fmaf(e, 0.375f, 0.5f), y * e, y);
  return (x > 0.0f && x < __builtin_inff() ? r : y) * (small ? 0x1p32f : large ? 0x1p-32f : 1.0f);
}
__ftl_d float __fsqrt_approx(float a) { return __fsqrt_rn(a); }
__ftl_d int __float_as_int(float a) { return __builtin_bit_cast(int, a); }
__ftl_d unsigned __float_as_uint(float a) { return __builtin_bit_cast(unsigned, a); }
__ftl_d float __int_as_float(int a) { return __builtin_bit_cast(float, a); }
__ftl_d float __uint_as_float(unsigned a) { return __builtin_bit_cast(float, a); }
__ftl_d long long __double_as_longlong(double a) { return __builtin_bit_cast(long long, a); }
__ftl_d double __longlong_as_double(long long a) { return __builtin_bit_cast(double, a); }
__ftl_d int __double2hiint(double a) { return (int)(__builtin_bit_cast(unsigned long long, a) >> 32); }
__ftl_d int __double2loint(double a) { return (int)(unsigned)__builtin_bit_cast(unsigned long long, a); }
__ftl_d double __hiloint2double(int hi, int lo) {
  return __builtin_bit_cast(double, (unsigned long long)(unsigned)hi << 32 | (unsigned)lo);
}

#define __FTL_PAIR(M) \
  __FTL_PTXC(unsigned long long, __ftl_add2_##M, (unsigned long long a, unsigned long long b), \
             "add." __FTL_MODE_##M ".f32x2 %0, %{G1}, %{G2};") \
  __FTL_PTXC(unsigned long long, __ftl_mul2_##M, (unsigned long long a, unsigned long long b), \
             "mul." __FTL_MODE_##M ".f32x2 %0, %{G1}, %{G2};") \
  __FTL_PTXC(unsigned long long, __ftl_fma2_##M, (unsigned long long a, unsigned long long b, unsigned long long c), \
             "fma." __FTL_MODE_##M ".f32x2 %0, %{G1}, %{G2}, %{G3};") \
  __ftl_d float2 __fadd2_##M(float2 a, float2 b) { return __ftl_two(__ftl_add2_##M(__ftl_one(a), __ftl_one(b))); } \
  __ftl_d float2 __fmul2_##M(float2 a, float2 b) { return __ftl_two(__ftl_mul2_##M(__ftl_one(a), __ftl_one(b))); } \
  __ftl_d float2 __ffma2_##M(float2 a, float2 b, float2 c) { \
    return __ftl_two(__ftl_fma2_##M(__ftl_one(a), __ftl_one(b), __ftl_one(c))); \
  }
__ftl_d unsigned long long __ftl_one(float2 a) { return __builtin_bit_cast(unsigned long long, a); }
__ftl_d float2 __ftl_two(unsigned long long a) { return __builtin_bit_cast(float2, a); }
__FTL_PAIR(rn) __FTL_PAIR(rz) __FTL_PAIR(ru) __FTL_PAIR(rd)
#undef __FTL_PAIR

__FTL_PTXC(int, __ftl_is_shared, (const void* p), "{ .reg .pred p; isspacep.shared p, %1; selp.b32 %0, 1, 0, p; }")
__FTL_PTXC(int, __ftl_is_local, (const void* p), "{ .reg .pred p; isspacep.local p, %1; selp.b32 %0, 1, 0, p; }")
__FTL_PTXC(int, __ftl_is_global, (const void* p), "{ .reg .pred p; isspacep.global p, %1; selp.b32 %0, 1, 0, p; }")
__FTL_PTXC(int, __ftl_is_const, (const void* p), "{ .reg .pred p; isspacep.const p, %1; selp.b32 %0, 1, 0, p; }")
__FTL_PTXC(int, __ftl_is_param, (const void* p), "{ .reg .pred p; isspacep.param p, %1; selp.b32 %0, 1, 0, p; }")
__FTL_PTXC(int, __ftl_is_shared_cta, (const void* p),
           "{ .reg .pred p; isspacep.shared::cta p, %1; selp.b32 %0, 1, 0, p; }")
__FTL_PTXC(int, __ftl_is_shared_cluster, (const void* p),
           "{ .reg .pred p; isspacep.shared::cluster p, %1; selp.b32 %0, 1, 0, p; }")
__ftl_d int __isShared(const volatile void* p) { return __ftl_is_shared((const void*)p); }
__ftl_d int __isLocal(const volatile void* p) { return __ftl_is_local((const void*)p); }
__ftl_d int __isGlobal(const volatile void* p) { return __ftl_is_global((const void*)p); }
__ftl_d int __isConstant(const volatile void* p) { return __ftl_is_const((const void*)p); }
__ftl_d int __isGridConstant(const volatile void* p) { return __ftl_is_param((const void*)p); }
__ftl_d int __isCtaShared(const volatile void* p) { return __ftl_is_shared_cta((const void*)p); }
__ftl_d int __isClusterShared(const volatile void* p) { return __ftl_is_shared_cluster((const void*)p); }
#ifdef __CUDA_ARCH__
#ifndef alloca
#define alloca(n) __builtin_alloca(n)
#endif
#endif

#define __FTL_CVTA(NAME, SPACE) \
  __FTL_PTXC(unsigned long, __cvta_generic_to_##NAME, (const void*), "cvta.to." SPACE ".u64 %0, %1;") \
  __FTL_PTXC(void*, __cvta_##NAME##_to_generic, (unsigned long), "cvta." SPACE ".u64 %0, %1;")
__FTL_CVTA(shared, "shared")
__FTL_CVTA(global, "global")
__FTL_CVTA(local, "local")
__FTL_CVTA(constant, "const")
__FTL_CVTA(grid_constant, "param")
#undef __FTL_CVTA
extern "C" __ftl_d unsigned __nvvm_get_smem_pointer(void* p) { return (unsigned)__cvta_generic_to_shared(p); }

#define __FTL_CLUSTER3(NAME, REG) \
  __FTL_PTXC(unsigned, NAME##_x, (), "mov.u32 %0, %" REG ".x;") \
  __FTL_PTXC(unsigned, NAME##_y, (), "mov.u32 %0, %" REG ".y;") \
  __FTL_PTXC(unsigned, NAME##_z, (), "mov.u32 %0, %" REG ".z;") \
  __ftl_d dim3 NAME() { return dim3(NAME##_x(), NAME##_y(), NAME##_z()); }
__FTL_CLUSTER3(__clusterDim, "cluster_nctaid")
__FTL_CLUSTER3(__clusterRelativeBlockIdx, "cluster_ctaid")
__FTL_CLUSTER3(__clusterGridDimInClusters, "nclusterid")
__FTL_CLUSTER3(__clusterIdx, "clusterid")
#undef __FTL_CLUSTER3
__FTL_PTXC(unsigned, __clusterRelativeBlockRank, (), "mov.u32 %0, %cluster_ctarank;")
__FTL_PTXC(unsigned, __clusterSizeInBlocks, (), "mov.u32 %0, %cluster_nctarank;")
__FTL_PTXC(int, __clusterDimIsSpecified, (),
           "{ .reg .pred p; mov.pred p, %is_explicit_cluster; selp.b32 %0, 1, 0, p; }")
__FTL_PTX(void, __cluster_barrier_arrive, (), "barrier.cluster.arrive;")
__FTL_PTX(void, __cluster_barrier_arrive_relaxed, (), "barrier.cluster.arrive.relaxed;")
__FTL_PTX(void, __cluster_barrier_wait, (), "barrier.cluster.wait;")
__FTL_PTX(void, __threadfence_cluster, (), "fence.sc.cluster;")
__FTL_PTXC(void*, __cluster_map_shared_rank, (const void* p, int rank), "mapa.u64 %0, %1, %2;")
__FTL_PTXC(int, __cluster_query_shared_rank, (const void* p), "getctarank.u64 %0, %1;")
__ftl_d uint2 __cluster_map_shared_multicast(const void* p, unsigned mask) {
  return uint2{(unsigned)__cvta_generic_to_shared(p), mask};
}

#include "simd_functions.h"
