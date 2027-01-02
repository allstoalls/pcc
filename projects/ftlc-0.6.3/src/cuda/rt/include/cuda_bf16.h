// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#define __CUDA_BF16_H__
#define __CUDA_BF16_TYPES_EXIST__
#pragma GCC system_header
#include "cuda_fp16.h"
typedef struct __attribute__((aligned(2))) { unsigned short x; } __nv_bfloat16_raw;
typedef struct __attribute__((aligned(4))) { unsigned short x, y; } __nv_bfloat162_raw;
#ifdef __cplusplus
#include "cuda_half_ops.h"
#include "math_functions.h"

__ftl_hd float __ftl_b2f(unsigned short v) { return __builtin_bit_cast(float, (unsigned)v << 16); }
#if __CUDA_ARCH__ >= 800
__FTL_PTXC(unsigned, __ftl_f2b_rn, (float v), "{ .reg .b16 h; cvt.rn.bf16.f32 h, %1; mov.b32 %0, {h, 0}; }")
__FTL_PTXC(unsigned, __ftl_b2_f2b, (float a, float b),
           "{ .reg .f32 a, b; mov.f32 a, %1; mov.f32 b, %2; cvt.rn.bf16x2.f32 %0, b, a; }")
__ftl_hd unsigned short __ftl_f2b(float v) { return (unsigned short)__ftl_f2b_rn(v); }
__FTL_N3(bfma, "fma.rn.bf16") __FTL_N2(bmin, "min.bf16") __FTL_N2(bmax, "max.bf16")
__FTL_N2(bmin_nan, "min.NaN.bf16") __FTL_N2(bmax_nan, "max.NaN.bf16") __FTL_N3(bfma_relu, "fma.rn.relu.bf16")
__FTL_P3(b2fma, "fma.rn.bf16x2") __FTL_P2(b2min, "min.bf16x2") __FTL_P2(b2max, "max.bf16x2")
__FTL_P2(b2min_nan, "min.NaN.bf16x2") __FTL_P2(b2max_nan, "max.NaN.bf16x2") __FTL_P3(b2fma_relu, "fma.rn.relu.bf16x2")
__FTL_NCMADD(b2cmadd, "bf16")
#if __CUDA_ARCH__ >= 900
__FTL_N2(badd, "add.rn.bf16") __FTL_N2(bsub, "sub.rn.bf16") __FTL_N2(bmul, "mul.rn.bf16")
__FTL_P2(b2add, "add.rn.bf16x2") __FTL_P2(b2sub, "sub.rn.bf16x2") __FTL_P2(b2mul, "mul.rn.bf16x2")
__FTL_N1(bfloor, "cvt.rmi.bf16.bf16") __FTL_N1(bceil, "cvt.rpi.bf16.bf16")
__FTL_N1(btrunc, "cvt.rzi.bf16.bf16") __FTL_N1(brint, "cvt.rni.bf16.bf16")
__FTL_NCMPS(b, "bf16")
__FTL_PTXC(unsigned, __ftl_d2b_rn, (double v), "{ .reg .b16 h; cvt.rn.bf16.f64 h, %1; mov.b32 %0, {h, 0}; }")
__FTL_PTXC(unsigned, __ftl_i2b_rn, (int v), "{ .reg .b16 h; cvt.rn.bf16.s32 h, %1; mov.b32 %0, {h, 0}; }")
__FTL_PTXC(unsigned, __ftl_u2b_rn, (unsigned v), "{ .reg .b16 h; cvt.rn.bf16.u32 h, %1; mov.b32 %0, {h, 0}; }")
#else
__FTL_WCMPS(b)
#define __FTL_N2K(N, K, V, OP) \
  __FTL_PTXC(unsigned, __ftl_b##N, (unsigned a, unsigned b), \
             "{ .reg .b16 a, b, " K "; mov.b16 " K ", " V \
             "; mov.b32 {a, _}, %1; mov.b32 {b, _}, %2; fma.rn.bf16 a, " OP "; mov.b32 %0, {a, 0}; }") \
  __FTL_PTXC(unsigned, __ftl_b2##N, (unsigned a, unsigned b), \
             "{ .reg .b16 k; .reg .b32 a, b, " K "; mov.b16 k, " V "; mov.b32 " K \
             ", {k, k}; mov.b32 a, %1; mov.b32 b, %2; fma.rn.bf16x2 %0, " OP "; }")
__FTL_N2K(add, "one", "0x3f80", "a, one, b") __FTL_N2K(sub, "minus", "0xbf80", "b, minus, a")
__FTL_N2K(mul, "zero", "0x8000", "a, b, zero")
#undef __FTL_N2K
#endif
#else
__ftl_hd unsigned short __ftl_f2b(float v) {
  const unsigned u = __builtin_bit_cast(unsigned, v);
  if ((u & 0x7fffffffu) > 0x7f800000u) return 0x7fff;
  return (unsigned short)((u + 0x7fffu + (u >> 16 & 1u)) >> 16);
}
#endif
__ftl_hd float __ftl_make_odd(float f, bool lost) {
  return lost ? __builtin_bit_cast(float, __builtin_bit_cast(unsigned, f) | 1u) : f;
}
#if __CUDA_ARCH__ >= 900
__ftl_hd unsigned short __ftl_d2b(double v) { return (unsigned short)__ftl_d2b_rn(v); }
__ftl_hd unsigned short __ftl_i2b(int v) { return (unsigned short)__ftl_i2b_rn(v); }
__ftl_hd unsigned short __ftl_u2b(unsigned v) { return (unsigned short)__ftl_u2b_rn(v); }
#elif defined __CUDA_ARCH__
__ftl_hd unsigned short __ftl_d2b(double v) {
  const float f = __ftl_d2f_rz(v);
  return __ftl_f2b(__ftl_make_odd(f, (double)f != v));
}
__ftl_hd unsigned short __ftl_i2b(int v) {
  const float f = __ftl_i2f_rz(v);
  return __ftl_f2b(__ftl_make_odd(f, (int)f != v));
}
__ftl_hd unsigned short __ftl_u2b(unsigned v) {
  const float f = __ftl_u2f_rz(v);
  return __ftl_f2b(__ftl_make_odd(f, (unsigned)f != v));
}
#else
__ftl_hd unsigned short __ftl_d2b(double v) {
  float f = (float)v;
  if ((double)f != v && f == f) {
    unsigned u = __builtin_bit_cast(unsigned, f);
    if (fabs((double)f) > fabs(v)) --u;
    f = __builtin_bit_cast(float, u | 1u);
  }
  return __ftl_f2b(f);
}
__ftl_hd unsigned short __ftl_i2b(int v) { return __ftl_d2b((double)v); }
__ftl_hd unsigned short __ftl_u2b(unsigned v) { return __ftl_d2b((double)v); }
#endif
#if __CUDA_ARCH__ < 800
__ftl_hd double __ftl_ll_odd(unsigned long long m, bool neg = false) {
  const double d = m >> 53 ? (double)(long long)(m >> 11 | ((m & 0x7ff) != 0)) * 2048.0 : (double)(long long)m;
  return neg ? -d : d;
}
__ftl_hd double __ftl_ll_odd(long long v) {
  return __ftl_ll_odd(v < 0 ? 0ull - (unsigned long long)v : (unsigned long long)v, v < 0);
}
#endif
#ifdef __CUDA_ARCH__
__FTL_PTXC(float, __ftl_ll2f_rz, (long long v), "cvt.rz.f32.s64 %0, %1;")
__FTL_PTXC(float, __ftl_ull2f_rz, (unsigned long long v), "cvt.rz.f32.u64 %0, %1;")
__ftl_hd float __ftl_odd(long long v) {
  const float f = __ftl_ll2f_rz(v);
  return __ftl_make_odd(f, (long long)f != v);
}
__ftl_hd float __ftl_odd(unsigned long long v) {
  const float f = __ftl_ull2f_rz(v);
  return __ftl_make_odd(f, (unsigned long long)f != v);
}
__ftl_hd unsigned short __ftl_ll2b(long long v) { return __ftl_f2b(__ftl_odd(v)); }
__ftl_hd unsigned short __ftl_ull2b(unsigned long long v) { return __ftl_f2b(__ftl_odd(v)); }
#else
__ftl_hd unsigned short __ftl_ll2b(long long v) { return __ftl_d2b(__ftl_ll_odd(v)); }
__ftl_hd unsigned short __ftl_ull2b(unsigned long long v) { return __ftl_d2b(__ftl_ll_odd(v)); }
#endif
#if __CUDA_ARCH__ < 800
#define __FTL_B_OP(N, OP) \
  __ftl_hd unsigned __ftl_b##N(unsigned a, unsigned b) { \
    return __ftl_f2b(__ftl_b2f((unsigned short)a) OP __ftl_b2f((unsigned short)b)); \
  } \
  __ftl_hd unsigned __ftl_b2##N(unsigned a, unsigned b) { \
    return __ftl_b##N(a, b) | __ftl_b##N(a >> 16, b >> 16) << 16; \
  }
__FTL_B_OP(add, +) __FTL_B_OP(sub, -) __FTL_B_OP(mul, *)
#undef __FTL_B_OP
__ftl_hd unsigned __ftl_bfma(unsigned a, unsigned b, unsigned c) {
  const double p = (double)__ftl_b2f((unsigned short)a) * __ftl_b2f((unsigned short)b),
               z = __ftl_b2f((unsigned short)c), s = p + z, t = s - p;
  const double lost = (p - (s - t)) + (z - t);
  unsigned long long u = __builtin_bit_cast(unsigned long long, s);
  if ((lost > 0 || lost < 0) && !(u & 1)) u += (lost > 0) == (s > 0) ? 1 : -1;
  return __ftl_d2b(__builtin_bit_cast(double, u));
}
__ftl_hd unsigned __ftl_b2fma(unsigned a, unsigned b, unsigned c) {
  return __ftl_bfma(a, b, c) | __ftl_bfma(a >> 16, b >> 16, c >> 16) << 16;
}
#endif
__ftl_hd float __ftl_b_div(float a, float b) {
#ifdef __CUDA_ARCH__
  const float x = __builtin_fabsf(a), y = __builtin_fabsf(b);
  if (((x > 1e-18f) | (x == 0.0f)) & (x < 1e18f) & (y > 1e-18f) & (y < 1e18f)) return a * __ftl_n_rcp_ftz(b);
#endif
  return a / b;
}

struct __attribute__((aligned(2))) __nv_bfloat16 {
  unsigned short __x;
  __nv_bfloat16() = default;
  __host__ __device__ __nv_bfloat16(__nv_bfloat16_raw v) : __x(v.x) {}
  __host__ __device__ operator __nv_bfloat16_raw() const { return {__x}; }
  __host__ __device__ __nv_bfloat16(float v) : __x(__ftl_f2b(v)) {}
  __host__ __device__ __nv_bfloat16(double v) : __x(__ftl_d2b(v)) {}
  __host__ __device__ __nv_bfloat16(int v) : __x(__ftl_i2b(v)) {}
  __host__ __device__ __nv_bfloat16(unsigned v) : __x(__ftl_u2b(v)) {}
  __host__ __device__ __nv_bfloat16(short v) : __x(__ftl_f2b((float)v)) {}
  __host__ __device__ __nv_bfloat16(unsigned short v) : __x(__ftl_f2b((float)v)) {}
  __host__ __device__ __nv_bfloat16(long v) : __x(__ftl_ll2b((long long)v)) {}
  __host__ __device__ __nv_bfloat16(unsigned long v) : __x(__ftl_ull2b((unsigned long long)v)) {}
  __host__ __device__ __nv_bfloat16(long long v) : __x(__ftl_ll2b(v)) {}
  __host__ __device__ __nv_bfloat16(unsigned long long v) : __x(__ftl_ull2b(v)) {}
  __host__ __device__ explicit __nv_bfloat16(__half v) : __x(__ftl_f2b(v.operator float())) {}
  __host__ __device__ operator float() const { return __ftl_b2f(__x); }
  __host__ __device__ explicit operator double() const { return (double)__ftl_b2f(__x); }
  template <class T> requires(__is_integral(T) && !__is_same(T, bool))
  __host__ __device__ explicit(sizeof(T) >= 4 && (T)-1 < (T)0) operator T() const {
    return __ftl_f2int<T>(__ftl_b2f(__x));
  }
  __host__ __device__ explicit operator bool() const { return (__x & 0x7fff) != 0; }
  template <class T> requires(__is_same(T, __nv_bfloat16))
  __host__ __device__ __nv_bfloat16(const volatile T& v) : __x(v.__x) {}
  template <class T> requires(__is_same(T, __nv_bfloat16))
  __host__ __device__ __nv_bfloat16& operator=(const volatile T& v) {
    return __x = v.__x, *this;
  }
  template <class T> requires(__is_same(T, __nv_bfloat16))
  __host__ __device__ volatile __nv_bfloat16& operator=(const volatile T& v) volatile {
    return __x = v.__x, *this;
  }
};
struct __attribute__((aligned(4))) __nv_bfloat162 {
  __nv_bfloat16 x, y;
  __nv_bfloat162() = default;
  __host__ __device__ __nv_bfloat162(__nv_bfloat162_raw v) { x.__x = v.x, y.__x = v.y; }
  __host__ __device__ operator __nv_bfloat162_raw() const { return {x.__x, y.__x}; }
  __host__ __device__ __nv_bfloat162(__nv_bfloat16 a, __nv_bfloat16 b) : x(a), y(b) {}
  __host__ __device__ explicit __nv_bfloat162(__nv_bfloat16 a) : x(a), y(a) {}
  __host__ __device__ explicit __nv_bfloat162(float a) : x(a), y(a) {}
};
__ftl_hd unsigned __ftl_pack(__nv_bfloat162 a) { return (unsigned)a.y.__x << 16 | a.x.__x; }
__ftl_hd __nv_bfloat162 __ftl_unpack_b(unsigned v) {
  __nv_bfloat162 r;
  return r.x.__x = (unsigned short)v, r.y.__x = (unsigned short)(v >> 16), r;
}
__ftl_hd __nv_bfloat16 __ftl_bfloat_bits(unsigned v) {
  __nv_bfloat16 h;
  return h.__x = (unsigned short)v, h;
}
__ftl_hd float __bfloat162float(__nv_bfloat16 h) { return __ftl_b2f(h.__x); }
__ftl_hd __nv_bfloat16 make_bfloat16(__nv_bfloat16 h) { return h; }
__ftl_hd __nv_bfloat162 make_bfloat162(__nv_bfloat16 a, __nv_bfloat16 b) { return {a, b}; }
__ftl_hd __nv_bfloat162 __halves2bfloat162(__nv_bfloat16 a, __nv_bfloat16 b) { return {a, b}; }
__ftl_hd __nv_bfloat16 __low2bfloat16(__nv_bfloat162 v) { return v.x; }
__ftl_hd __nv_bfloat16 __high2bfloat16(__nv_bfloat162 v) { return v.y; }
__ftl_hd float __low2float(__nv_bfloat162 v) { return __bfloat162float(v.x); }
__ftl_hd float __high2float(__nv_bfloat162 v) { return __bfloat162float(v.y); }
__ftl_hd __nv_bfloat162 __low2bfloat162(__nv_bfloat162 a) { return {a.x, a.x}; }
__ftl_hd __nv_bfloat162 __high2bfloat162(__nv_bfloat162 a) { return {a.y, a.y}; }
__ftl_hd __nv_bfloat162 __lows2bfloat162(__nv_bfloat162 a, __nv_bfloat162 b) { return {a.x, b.x}; }
__ftl_hd __nv_bfloat162 __highs2bfloat162(__nv_bfloat162 a, __nv_bfloat162 b) { return {a.y, b.y}; }
__ftl_hd __nv_bfloat162 __lowhigh2highlow(__nv_bfloat162 a) { return {a.y, a.x}; }
__ftl_hd __nv_bfloat162 __bfloat162bfloat162(__nv_bfloat16 a) { return {a, a}; }
#define __FTL_H_BIN(N) \
  __ftl_hd __nv_bfloat16 __h##N(__nv_bfloat16 a, __nv_bfloat16 b) { \
    return a.__x = (unsigned short)__ftl_b##N(a.__x, b.__x), a; \
  } \
  __ftl_hd __nv_bfloat162 __h##N##2(__nv_bfloat162 a, __nv_bfloat162 b) { \
    return __ftl_unpack_b(__ftl_b2##N(__ftl_pack(a), __ftl_pack(b))); \
  }
__FTL_H_BIN(add) __FTL_H_BIN(sub) __FTL_H_BIN(mul)
#undef __FTL_H_BIN
__ftl_hd __nv_bfloat16 __hdiv(__nv_bfloat16 a, __nv_bfloat16 b) {
  return __nv_bfloat16(__ftl_b_div(__ftl_b2f(a.__x), __ftl_b2f(b.__x)));
}
__ftl_hd __nv_bfloat162 __hdiv2(__nv_bfloat162 a, __nv_bfloat162 b) { return {__hdiv(a.x, b.x), __hdiv(a.y, b.y)}; }
#define __FTL_HT __nv_bfloat16
#define __FTL_HT2 __nv_bfloat162
#define __FTL_HF __bfloat162float
#define __FTL_HP(N) __ftl_b##N
#define __FTL_H1 0x3f80u
#define __FTL_HU __ftl_unpack_b
#if __CUDA_ARCH__ >= 800
#define __FTL_HCMP 1
#else
#define __FTL_HCMP 0
#endif
#include "cuda_half_compare.h"
#undef __FTL_HP
#undef __FTL_H1
#undef __FTL_HU
#undef __FTL_HCMP
__ftl_hd __nv_bfloat16 __hneg(__nv_bfloat16 a) {
  a.__x ^= 0x8000;
  return a;
}
__ftl_hd __nv_bfloat162 __hneg2(__nv_bfloat162 a) { return __ftl_unpack_b(__ftl_pack(a) ^ 0x80008000u); }
__ftl_hd __nv_bfloat16 __habs(__nv_bfloat16 a) {
  a.__x &= 0x7fff;
  return a;
}
__ftl_hd __nv_bfloat162 __habs2(__nv_bfloat162 a) { return __ftl_unpack_b(__ftl_pack(a) & 0x7fff7fffu); }
__ftl_hd __nv_bfloat16 __hfma(__nv_bfloat16 a, __nv_bfloat16 b, __nv_bfloat16 c) {
  return __ftl_bfloat_bits(__ftl_bfma(a.__x, b.__x, c.__x));
}
__ftl_hd __nv_bfloat162 __hfma2(__nv_bfloat162 a, __nv_bfloat162 b, __nv_bfloat162 c) {
  return __ftl_unpack_b(__ftl_b2fma(__ftl_pack(a), __ftl_pack(b), __ftl_pack(c)));
}
#if __CUDA_ARCH__ >= 800
__ftl_hd __nv_bfloat16 __hmin(__nv_bfloat16 a, __nv_bfloat16 b) { return __ftl_bfloat_bits(__ftl_bmin(a.__x, b.__x)); }
__ftl_hd __nv_bfloat16 __hmax(__nv_bfloat16 a, __nv_bfloat16 b) { return __ftl_bfloat_bits(__ftl_bmax(a.__x, b.__x)); }
__ftl_hd __nv_bfloat162 __hmin2(__nv_bfloat162 a, __nv_bfloat162 b) {
  return __ftl_unpack_b(__ftl_b2min(__ftl_pack(a), __ftl_pack(b)));
}
__ftl_hd __nv_bfloat162 __hmax2(__nv_bfloat162 a, __nv_bfloat162 b) {
  return __ftl_unpack_b(__ftl_b2max(__ftl_pack(a), __ftl_pack(b)));
}
#else
__ftl_hd __nv_bfloat16 __hmin(__nv_bfloat16 a, __nv_bfloat16 b) {
  return __nv_bfloat16(__ftl_min_ordered(__bfloat162float(a), __bfloat162float(b)));
}
__ftl_hd __nv_bfloat16 __hmax(__nv_bfloat16 a, __nv_bfloat16 b) {
  return __nv_bfloat16(__ftl_max_ordered(__bfloat162float(a), __bfloat162float(b)));
}
__ftl_hd __nv_bfloat162 __hmin2(__nv_bfloat162 a, __nv_bfloat162 b) { return {__hmin(a.x, b.x), __hmin(a.y, b.y)}; }
__ftl_hd __nv_bfloat162 __hmax2(__nv_bfloat162 a, __nv_bfloat162 b) { return {__hmax(a.x, b.x), __hmax(a.y, b.y)}; }
#endif
template <class T> requires __is_same(T, __nv_bfloat16)
__ftl_hd T fma(T a, __nv_bfloat16 b, __nv_bfloat16 c) {
  return __hfma(a, b, c);
}
__ftl_hd int __hisinf(__nv_bfloat16 a) { return a.__x == 0x7f80 ? 1 : a.__x == (0x8000 | 0x7f80) ? -1 : 0; }
template <class T> requires __is_same(T, __nv_bfloat16) __ftl_hd bool isnan(T a) { return __hisnan(a); }
template <class T> requires __is_same(T, __nv_bfloat16) __ftl_hd bool isinf(T a) { return __hisinf(a) != 0; }
template <class T> requires __is_same(T, __nv_bfloat16)
__ftl_hd bool isfinite(T a) {
  return (a.__x & 0x7fff) < 0x7f80;
}
#define __FTL_H_ONE(N, R) \
  __ftl_hd __nv_bfloat16 h##N(__nv_bfloat16 a) { return R; } \
  __ftl_hd __nv_bfloat162 h2##N(__nv_bfloat162 a) { return {h##N(a.x), h##N(a.y)}; }
#define __FTL_H_VAL(N, F) __FTL_H_ONE(N, __nv_bfloat16(F))
#define __FTL_H_FN(N) __FTL_H_VAL(N, N##f(__bfloat162float(a)))
__FTL_H_FN(sin) __FTL_H_FN(cos)
#if __CUDA_ARCH__ >= 750
__FTL_H_VAL(tanh, __ftl_n_tanh(__bfloat162float(a)))
#else
__FTL_H_FN(tanh)
#endif
#if __CUDA_ARCH__ >= 900
#define __FTL_H_BITS(N) __FTL_H_ONE(N, __ftl_bfloat_bits(__ftl_b##N(a.__x)))
__FTL_H_BITS(floor) __FTL_H_BITS(ceil) __FTL_H_BITS(trunc) __FTL_H_BITS(rint)
#undef __FTL_H_BITS
#else
__FTL_H_FN(floor) __FTL_H_FN(ceil) __FTL_H_FN(trunc) __FTL_H_FN(rint)
#endif
#ifdef __CUDA_ARCH__
__FTL_H_VAL(sqrt, __ftl_n_sqrt(__bfloat162float(a)))
__FTL_H_VAL(rsqrt, __ftl_n_rsqrt(__bfloat162float(a)))
__FTL_H_VAL(rcp, __ftl_n_rcp(__bfloat162float(a)))
__FTL_H_VAL(exp, __ftl_n_ex2(__bfloat162float(a) * 1.44269514f))
__FTL_H_VAL(exp2, __ftl_n_ex2(__bfloat162float(a)))
__FTL_H_VAL(exp10, __ftl_n_ex2(__bfloat162float(a) * 3.32192802f))
__FTL_H_VAL(log, __ftl_n_lg2(__bfloat162float(a)) * 0.693147182f)
__FTL_H_VAL(log2, __ftl_n_lg2(__bfloat162float(a)))
__FTL_H_VAL(log10, __ftl_n_lg2(__bfloat162float(a)) * 0.30103001f)
#else
__FTL_H_FN(sqrt) __FTL_H_FN(rsqrt) __FTL_H_FN(exp) __FTL_H_FN(exp2)
__FTL_H_FN(exp10) __FTL_H_FN(log) __FTL_H_FN(log2) __FTL_H_FN(log10)
__FTL_H_VAL(rcp, 1.0f / __bfloat162float(a))
#endif
#undef __FTL_H_VAL
#undef __FTL_H_FN
#undef __FTL_H_ONE
template <class T> requires __is_same(T, __nv_bfloat16) __ftl_hd T abs(T a) { return __habs(a); }
template <class T> requires __is_same(T, __nv_bfloat16) __ftl_hd T fabs(T a) { return __habs(a); }

__ftl_hd __nv_bfloat16 htanh_approx(__nv_bfloat16 a) { return htanh(a); }
__ftl_hd __nv_bfloat162 h2tanh_approx(__nv_bfloat162 a) { return h2tanh(a); }

#define __FTL_HP(N) __ftl_b##N
#define __FTL_HU __ftl_unpack_b
#define __FTL_HB __ftl_bfloat_bits
#define __FTL_HSAT 0
#include "cuda_half_common.h"
#ifndef __CUDA_NO_BFLOAT16_OPERATORS__
#define __FTL_HO __nv_bfloat16
#define __FTL_HN(N) __h##N
#define __FTL_HNB(N) __ftl_cmp_##N
#include "cuda_half_operators.h"
#endif
#ifndef __CUDA_NO_BFLOAT162_OPERATORS__
#define __FTL_HO __nv_bfloat162
#define __FTL_HN(N) __h##N##2
#define __FTL_HNB(N) __ftl_cmpb_##N
#include "cuda_half_operators.h"
#endif
#undef __FTL_HT
#undef __FTL_HT2
#undef __FTL_HF
#undef __FTL_HP
#undef __FTL_HU
#undef __FTL_HB
#undef __FTL_HSAT

typedef __nv_bfloat16 nv_bfloat16;
typedef __nv_bfloat162 nv_bfloat162;

__ftl_hd __nv_bfloat16 __float2bfloat16(float v) { return __nv_bfloat16(v); }
__ftl_hd __nv_bfloat16 __float2bfloat16_rn(float v) { return __nv_bfloat16(v); }
__ftl_hd __nv_bfloat16 __float2bfloat16_rz(float v) {
  __nv_bfloat16 r;
  r.__x = v == v ? (unsigned short)(__builtin_bit_cast(unsigned, v) >> 16) : (unsigned short)0x7fff;
  return r;
}
__ftl_hd __nv_bfloat16 __double2bfloat16(double v) { return __nv_bfloat16(v); }
#if __CUDA_ARCH__ >= 800
__ftl_hd __nv_bfloat162 __floats2bfloat162_rn(float a, float b) { return __ftl_unpack_b(__ftl_b2_f2b(a, b)); }
#else
__ftl_hd __nv_bfloat162 __floats2bfloat162_rn(float a, float b) { return {__nv_bfloat16(a), __nv_bfloat16(b)}; }
#endif
__ftl_hd __nv_bfloat162 __float22bfloat162_rn(float2 v) { return __floats2bfloat162_rn(v.x, v.y); }
__ftl_hd float2 __bfloat1622float2(__nv_bfloat162 v) { return {__bfloat162float(v.x), __bfloat162float(v.y)}; }
__ftl_hd __nv_bfloat162 __float2bfloat162_rn(float v) { return {__nv_bfloat16(v), __nv_bfloat16(v)}; }
__ftl_hd __nv_bfloat16 __ushort_as_bfloat16(unsigned short v) { return __nv_bfloat16(__nv_bfloat16_raw{v}); }
__ftl_hd unsigned short __bfloat16_as_ushort(__nv_bfloat16 h) { return h.__x; }
__ftl_hd __nv_bfloat16 __short_as_bfloat16(short v) { return __ushort_as_bfloat16((unsigned short)v); }
__ftl_hd short __bfloat16_as_short(__nv_bfloat16 h) { return (short)h.__x; }
__ftl_hd __nv_bfloat16 __ftl_round_bfloat(double v, int mode) {
  __nv_bfloat16 r;
  if (mode == 0 || v != v) return r.__x = __ftl_d2b(v), r;
  float f = (float)v;
  if (fabs((double)f) > fabs(v)) f = __builtin_bit_cast(float, __builtin_bit_cast(unsigned, f) - 1u);
  unsigned h = __builtin_bit_cast(unsigned, f) >> 16;
  if ((double)__ftl_b2f((unsigned short)h) != v && ((mode == 2 && v > 0) || (mode == 3 && v < 0))) ++h;
  return r.__x = (unsigned short)h, r;
}
#if __CUDA_ARCH__ >= 800
__ftl_hd float __ftl_odd(int v) {
  const float f = __ftl_i2f_rz(v);
  return __ftl_make_odd(f, (int)f != v);
}
__ftl_hd float __ftl_odd(unsigned v) {
  const float f = __ftl_u2f_rz(v);
  return __ftl_make_odd(f, (unsigned)f != v);
}
#define __FTL_B_INT(M, R) \
  __FTL_PTXC(unsigned, __ftl_f2b_##M##_, (float v), "{ .reg .b16 h; cvt." R ".bf16.f32 h, %1; mov.b32 %0, {h, 0}; }") \
  __ftl_hd int __bfloat162int_##M(__nv_bfloat16 h) { return __ftl_f2i_##M(__bfloat162float(h)); } \
  __ftl_hd unsigned __bfloat162uint_##M(__nv_bfloat16 h) { return __ftl_f2u_##M(__bfloat162float(h)); } \
  __ftl_hd short __bfloat162short_##M(__nv_bfloat16 h) { \
    return (short)__ftl_clamp(__ftl_f2i_##M(__bfloat162float(h)), -32768, 32767); \
  } \
  __ftl_hd unsigned short __bfloat162ushort_##M(__nv_bfloat16 h) { \
    return (unsigned short)__ftl_clamp(__ftl_f2i_##M(__bfloat162float(h)), 0, 65535); \
  } \
  __ftl_hd __nv_bfloat16 __int2bfloat16_##M(int v) { return __ftl_bfloat_bits(__ftl_f2b_##M##_(__ftl_odd(v))); } \
  __ftl_hd __nv_bfloat16 __uint2bfloat16_##M(unsigned v) { return __ftl_bfloat_bits(__ftl_f2b_##M##_(__ftl_odd(v))); } \
  __ftl_hd __nv_bfloat16 __short2bfloat16_##M(short v) { return __ftl_bfloat_bits(__ftl_f2b_##M##_((float)v)); } \
  __ftl_hd __nv_bfloat16 __ushort2bfloat16_##M(unsigned short v) { \
    return __ftl_bfloat_bits(__ftl_f2b_##M##_((float)v)); \
  } \
  __ftl_hd __nv_bfloat16 __ll2bfloat16_##M(long long v) { return __ftl_bfloat_bits(__ftl_f2b_##M##_(__ftl_odd(v))); } \
  __ftl_hd __nv_bfloat16 __ull2bfloat16_##M(unsigned long long v) { \
    return __ftl_bfloat_bits(__ftl_f2b_##M##_(__ftl_odd(v))); \
  }
__FTL_B_INT(rn, "rn") __FTL_B_INT(rz, "rz") __FTL_B_INT(ru, "rp") __FTL_B_INT(rd, "rm")
#undef __FTL_B_INT
#define __FTL_B_INT(M, F, MODE) \
  __ftl_hd long long __bfloat162ll_##M(__nv_bfloat16 h) { return __float2ll_##M(__bfloat162float(h)); } \
  __ftl_hd unsigned long long __bfloat162ull_##M(__nv_bfloat16 h) { return __float2ull_##M(__bfloat162float(h)); }
__ftl_hd __nv_bfloat16 __float2bfloat16_ru(float v) { return __ftl_bfloat_bits(__ftl_f2b_ru_(v)); }
__ftl_hd __nv_bfloat16 __float2bfloat16_rd(float v) { return __ftl_bfloat_bits(__ftl_f2b_rd_(v)); }
__ftl_hd signed char __bfloat162char_rz(__nv_bfloat16 h) {
  return (signed char)__ftl_clamp(__ftl_f2i_rz(__bfloat162float(h)), -128, 127);
}
__ftl_hd unsigned char __bfloat162uchar_rz(__nv_bfloat16 h) {
  return (unsigned char)__ftl_clamp(__ftl_f2i_rz(__bfloat162float(h)), 0, 255);
}
#else
#define __FTL_B_INT(M, F, MODE) \
  __ftl_hd int __bfloat162int_##M(__nv_bfloat16 h) { \
    return (int)__ftl_h_to(F(__bfloat162float(h)), -2147483648.0, 2147483647.0); \
  } \
  __ftl_hd unsigned __bfloat162uint_##M(__nv_bfloat16 h) { \
    return (unsigned)__ftl_h_to(F(__bfloat162float(h)), 0.0, 4294967295.0); \
  } \
  __ftl_hd long long __bfloat162ll_##M(__nv_bfloat16 h) { return __ftl_h_ll(F(__bfloat162float(h))); } \
  __ftl_hd unsigned long long __bfloat162ull_##M(__nv_bfloat16 h) { return __ftl_h_ull(F(__bfloat162float(h))); } \
  __ftl_hd short __bfloat162short_##M(__nv_bfloat16 h) { \
    return (short)__ftl_h_to(F(__bfloat162float(h)), -32768.0, 32767.0); \
  } \
  __ftl_hd unsigned short __bfloat162ushort_##M(__nv_bfloat16 h) { \
    return (unsigned short)__ftl_h_to(F(__bfloat162float(h)), 0.0, 65535.0); \
  } \
  __ftl_hd __nv_bfloat16 __int2bfloat16_##M(int v) { return __ftl_round_bfloat((double)v, MODE); } \
  __ftl_hd __nv_bfloat16 __uint2bfloat16_##M(unsigned v) { return __ftl_round_bfloat((double)v, MODE); } \
  __ftl_hd __nv_bfloat16 __short2bfloat16_##M(short v) { return __ftl_round_bfloat((double)v, MODE); } \
  __ftl_hd __nv_bfloat16 __ushort2bfloat16_##M(unsigned short v) { return __ftl_round_bfloat((double)v, MODE); } \
  __ftl_hd __nv_bfloat16 __ll2bfloat16_##M(long long v) { return __ftl_round_bfloat(__ftl_ll_odd(v), MODE); } \
  __ftl_hd __nv_bfloat16 __ull2bfloat16_##M(unsigned long long v) { return __ftl_round_bfloat(__ftl_ll_odd(v), MODE); }
__ftl_hd __nv_bfloat16 __float2bfloat16_ru(float v) { return __ftl_round_bfloat((double)v, 2); }
__ftl_hd __nv_bfloat16 __float2bfloat16_rd(float v) { return __ftl_round_bfloat((double)v, 3); }
__ftl_hd signed char __bfloat162char_rz(__nv_bfloat16 h) {
  return (signed char)__ftl_h_to(__bfloat162float(h), -128.0, 127.0);
}
__ftl_hd unsigned char __bfloat162uchar_rz(__nv_bfloat16 h) {
  return (unsigned char)__ftl_h_to(__bfloat162float(h), 0.0, 255.0);
}
#endif
__FTL_B_INT(rn, rintf, 0) __FTL_B_INT(rz, truncf, 1) __FTL_B_INT(ru, ceilf, 2) __FTL_B_INT(rd, floorf, 3)
#undef __FTL_B_INT
__ftl_hd int __bfloat162int(__nv_bfloat16 h) { return __bfloat162int_rz(h); }
__FTL_PTX(unsigned, __ftl_atom_add_bf16, (volatile void* p, unsigned v),
          "{ .reg .b16 v, r; mov.b32 {v, _}, %2; atom.add.noftz.bf16 r, [%1], v; mov.b32 %0, {r, 0}; }")
__FTL_PTX(unsigned, __ftl_atom_add_bf16x2, (volatile void* p, unsigned v), "atom.add.noftz.bf16x2 %0, [%1], %{G2};")
#if defined(__CUDA_ARCH__) && __CUDA_ARCH__ < 900
__ftl_d __nv_bfloat162 atomicAdd(__nv_bfloat162* p, __nv_bfloat162 v) {
  unsigned old = *(volatile unsigned*)p;
  for (;;) {
    const unsigned sum = __builtin_bit_cast(unsigned, __hadd2(__builtin_bit_cast(__nv_bfloat162, old), v)),
                   got = atomicCAS((unsigned*)p, old, sum);
    if (got == old) return __builtin_bit_cast(__nv_bfloat162, old);
    old = got;
  }
}
__ftl_d __nv_bfloat16 atomicAdd(__nv_bfloat16* p, __nv_bfloat16 v) {
  unsigned short old = *(volatile unsigned short*)p;
  for (;;) {
    const unsigned short sum = __hadd(__ushort_as_bfloat16(old), v).__x, got = atomicCAS((unsigned short*)p, old, sum);
    if (got == old) return __ushort_as_bfloat16(old);
    old = got;
  }
}
#else
__ftl_d __nv_bfloat16 atomicAdd(__nv_bfloat16* p, __nv_bfloat16 v) {
  return __ushort_as_bfloat16((unsigned short)__ftl_atom_add_bf16(p, v.__x));
}
__ftl_d __nv_bfloat162 atomicAdd(__nv_bfloat162* p, __nv_bfloat162 v) {
  const unsigned r = __ftl_atom_add_bf16x2(p, (unsigned)v.y.__x << 16 | v.x.__x);
  return __nv_bfloat162(__nv_bfloat162_raw{(unsigned short)r, (unsigned short)(r >> 16)});
}
#endif

__ftl_d __nv_bfloat16 __shfl_sync(unsigned m, __nv_bfloat16 v, int a, int w = 32) {
  return __builtin_bit_cast(__nv_bfloat16,
                            (unsigned short)__shfl_sync(m, (unsigned)__builtin_bit_cast(unsigned short, v), a, w));
}
__ftl_d __nv_bfloat16 __shfl_xor_sync(unsigned m, __nv_bfloat16 v, int a, int w = 32) {
  return __builtin_bit_cast(__nv_bfloat16,
                            (unsigned short)__shfl_xor_sync(m, (unsigned)__builtin_bit_cast(unsigned short, v), a, w));
}
__ftl_d __nv_bfloat16 __shfl_up_sync(unsigned m, __nv_bfloat16 v, unsigned a, int w = 32) {
  return __builtin_bit_cast(__nv_bfloat16,
                            (unsigned short)__shfl_up_sync(m, (unsigned)__builtin_bit_cast(unsigned short, v), a, w));
}
__ftl_d __nv_bfloat16 __shfl_down_sync(unsigned m, __nv_bfloat16 v, unsigned a, int w = 32) {
  return __builtin_bit_cast(__nv_bfloat16,
                            (unsigned short)__shfl_down_sync(m, (unsigned)__builtin_bit_cast(unsigned short, v), a, w));
}
__ftl_d __nv_bfloat162 __shfl_sync(unsigned m, __nv_bfloat162 v, int a, int w = 32) {
  return __builtin_bit_cast(__nv_bfloat162, (unsigned)__shfl_sync(m, (unsigned)__builtin_bit_cast(unsigned, v), a, w));
}
__ftl_d __nv_bfloat162 __shfl_xor_sync(unsigned m, __nv_bfloat162 v, int a, int w = 32) {
  return __builtin_bit_cast(__nv_bfloat162,
                            (unsigned)__shfl_xor_sync(m, (unsigned)__builtin_bit_cast(unsigned, v), a, w));
}
__ftl_d __nv_bfloat162 __shfl_up_sync(unsigned m, __nv_bfloat162 v, unsigned a, int w = 32) {
  return __builtin_bit_cast(__nv_bfloat162,
                            (unsigned)__shfl_up_sync(m, (unsigned)__builtin_bit_cast(unsigned, v), a, w));
}
__ftl_d __nv_bfloat162 __shfl_down_sync(unsigned m, __nv_bfloat162 v, unsigned a, int w = 32) {
  return __builtin_bit_cast(__nv_bfloat162,
                            (unsigned)__shfl_down_sync(m, (unsigned)__builtin_bit_cast(unsigned, v), a, w));
}
#endif
