// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#define __CUDA_FP16_H__
#define __CUDA_FP16_TYPES_EXIST__
#pragma GCC system_header
typedef struct __attribute__((aligned(2))) { unsigned short x; } __half_raw;
typedef struct __attribute__((aligned(4))) { unsigned short x, y; } __half2_raw;
#ifdef __cplusplus
#include "cuda_half_ops.h"
#include "math_functions.h"

template <class T> __ftl_hd T __ftl_f2int(float v) {
  constexpr bool neg = (T)-1 < (T)0;
  constexpr T low = (T)((unsigned long long)neg << (sizeof(T) * 8 - 1)), top = (T)~low;
#ifdef __CUDA_ARCH__
  if constexpr (sizeof(T) >= 4) return (T)v;
  const int i = (int)v;
  return (T)(i < (int)low ? (int)low : i > (int)top ? (int)top : i);
#else
  constexpr float end = 2.0f * (float)(1ull << (sizeof(T) * 8 - 1 - neg));
  return v >= end ? top : v <= (float)low ? low : v != v && sizeof(T) < 8 ? (T)0 : (T)v;
#endif
}

#ifdef __CUDA_ARCH__
#define __FTL_F2H(M, P) \
  __FTL_PTXC(unsigned, __ftl_f2h_##M, (float v), "{ .reg .b16 h; cvt." P ".f16.f32 h, %1; mov.b32 %0, {h, 0}; }") \
  __FTL_PTXC(unsigned, __ftl_d2h_##M, (double v), "{ .reg .b16 h; cvt." P ".f16.f64 h, %1; mov.b32 %0, {h, 0}; }")
__FTL_F2H(rn, "rn")
__FTL_F2H(rz, "rz")
__FTL_F2H(ru, "rp")
__FTL_F2H(rd, "rm")
#undef __FTL_F2H
__FTL_PTXC(float, __ftl_h2f_raw, (unsigned v), "{ .reg .b16 h; mov.b32 {h, _}, %1; cvt.f32.f16 %0, h; }")
__ftl_hd unsigned short __ftl_f2h(float v) { return (unsigned short)__ftl_f2h_rn(v); }
__ftl_hd unsigned short __ftl_d2h(double v) { return (unsigned short)__ftl_d2h_rn(v); }
__ftl_hd float __ftl_h2f(unsigned short v) { return __ftl_h2f_raw(v); }
__FTL_N2(hadd, "add.rn.f16") __FTL_N2(hsub, "sub.rn.f16") __FTL_N2(hmul, "mul.rn.f16") __FTL_N3(hfma, "fma.rn.f16")
__FTL_N2(hadd_sat, "add.rn.sat.f16") __FTL_N2(hsub_sat, "sub.rn.sat.f16")
__FTL_N2(hmul_sat, "mul.rn.sat.f16") __FTL_N3(hfma_sat, "fma.rn.sat.f16")
__FTL_N1(hfloor, "cvt.rmi.f16.f16") __FTL_N1(hceil, "cvt.rpi.f16.f16")
__FTL_N1(htrunc, "cvt.rzi.f16.f16") __FTL_N1(hrint, "cvt.rni.f16.f16")
__FTL_NCMPS(h, "f16")
__FTL_NCMADD(h2cmadd, "f16")
#if __CUDA_ARCH__ >= 800
__FTL_N2(hmin, "min.f16") __FTL_N2(hmax, "max.f16") __FTL_N2(hmin_nan, "min.NaN.f16")
__FTL_N2(hmax_nan, "max.NaN.f16") __FTL_N3(hfma_relu, "fma.rn.relu.f16")
__FTL_PTXC(unsigned, __ftl_h2_f2h, (float a, float b),
           "{ .reg .f32 a, b; mov.f32 a, %1; mov.f32 b, %2; cvt.rn.f16x2.f32 %0, b, a; }")
__FTL_P2(h2min, "min.f16x2") __FTL_P2(h2max, "max.f16x2") __FTL_P2(h2min_nan, "min.NaN.f16x2")
__FTL_P2(h2max_nan, "max.NaN.f16x2") __FTL_P3(h2fma_relu, "fma.rn.relu.f16x2")
#endif
__FTL_PTXC(float, __ftl_h_rcp, (float a), "rcp.approx.ftz.f32 %0, %1;")
__ftl_hd float __ftl_h_div(float a, float b) {
  const float r = __ftl_h_rcp(b), q = a * r, d = __builtin_fmaf(-q, b, a), e = __builtin_fmaf(d, r, q);
  return __builtin_fabsf(d) > 0.f ? e : q;
}
__FTL_P2(h2add, "add.rn.f16x2") __FTL_P2(h2sub, "sub.rn.f16x2")
__FTL_P2(h2mul, "mul.rn.f16x2") __FTL_P3(h2fma, "fma.rn.f16x2")
__FTL_P2(h2add_sat, "add.rn.sat.f16x2") __FTL_P2(h2sub_sat, "sub.rn.sat.f16x2")
__FTL_P2(h2mul_sat, "mul.rn.sat.f16x2") __FTL_P3(h2fma_sat, "fma.rn.sat.f16x2")
__FTL_PTXC(unsigned, __ftl_i2h, (int v), "{ .reg .b16 h; cvt.rn.f16.s32 h, %1; mov.b32 %0, {h, 0}; }")
__FTL_PTXC(unsigned, __ftl_u2h, (unsigned v), "{ .reg .b16 h; cvt.rn.f16.u32 h, %1; mov.b32 %0, {h, 0}; }")
__FTL_PTXC(int, __ftl_h2s8, (unsigned v), "{ .reg .b16 h; mov.b32 {h, _}, %1; cvt.rzi.s8.f16 %0, h; }")
__FTL_PTXC(int, __ftl_h2u8, (unsigned v), "{ .reg .b16 h; mov.b32 {h, _}, %1; cvt.rzi.u8.f16 %0, h; }")
__FTL_PTXC(int, __ftl_h2i, (unsigned v), "{ .reg .b16 h; mov.b32 {h, _}, %1; cvt.rzi.s32.f16 %0, h; }")
__FTL_PTXC(unsigned, __ftl_h2u, (unsigned v), "{ .reg .b16 h; mov.b32 {h, _}, %1; cvt.rzi.u32.f16 %0, h; }")
#else
static inline __host__ __device__ unsigned __ftl_round_half(double v, int mode) {
  const unsigned long long u = __builtin_bit_cast(unsigned long long, v);
  const unsigned s = (unsigned)(u >> 48) & 0x8000u;
  const int e = (int)(u >> 52 & 0x7ff) - 1023;
  unsigned long long m = u & 0xfffffffffffffull;
  if (e == 1024) return m ? 0x7fffu : s | 0x7c00u;
  int shift = 42;
  unsigned r = 0;
  if (e < -14) {
    shift = 42 + (-14 - e);
    if (shift > 60) shift = 60;
    if (e != -1023) m |= 1ull << 52;
  } else if (e > 15) {
    r = 0x7bffu, shift = 0, m = 0;
    const bool away = mode == 0 || (mode == 2 && !s) || (mode == 3 && s);
    return s | (away ? 0x7c00u : r);
  } else {
    r = (unsigned)(e + 15) << 10;
  }
  r += (unsigned)(m >> shift);
  const unsigned long long rest = m & ((1ull << shift) - 1), half = 1ull << (shift - 1);
  if (mode == 0 ? rest > half || (rest == half && (r & 1)) : rest && ((mode == 2 && !s) || (mode == 3 && s))) ++r;
  return s | r;
}
__ftl_hd unsigned short __ftl_f2h(float v) { return (unsigned short)__ftl_round_half(v, 0); }
__ftl_hd float __ftl_h_rcp(float a) { return 1.0f / a; }
__ftl_hd float __ftl_h_div(float a, float b) { return a / b; }
__ftl_hd unsigned short __ftl_d2h(double v) { return (unsigned short)__ftl_round_half(v, 0); }
__ftl_hd unsigned __ftl_f2h_rn(float v) { return __ftl_round_half(v, 0); }
__ftl_hd unsigned __ftl_f2h_rz(float v) { return __ftl_round_half(v, 1); }
__ftl_hd unsigned __ftl_f2h_ru(float v) { return __ftl_round_half(v, 2); }
__ftl_hd unsigned __ftl_f2h_rd(float v) { return __ftl_round_half(v, 3); }
__ftl_hd unsigned __ftl_d2h_rn(double v) { return __ftl_round_half(v, 0); }
__ftl_hd unsigned __ftl_d2h_rz(double v) { return __ftl_round_half(v, 1); }
__ftl_hd unsigned __ftl_d2h_ru(double v) { return __ftl_round_half(v, 2); }
__ftl_hd unsigned __ftl_d2h_rd(double v) { return __ftl_round_half(v, 3); }
__ftl_hd float __ftl_h2f(unsigned short h) {
  const unsigned s = (h & 0x8000u) << 16, e = h >> 10 & 31, m = h & 1023u;
  if (e == 0) {
    const float f = (float)m * 5.9604644775390625e-8f;
    return s ? -f : f;
  }
  if (e == 31 && m) return __builtin_bit_cast(float, 0x7fffffffu);
  return __builtin_bit_cast(float, s | (e == 31 ? 0x7f800000u : (e + 112) << 23) | m << 13);
}
__ftl_hd unsigned __ftl_i2h(int v) { return __ftl_d2h(v); }
__ftl_hd unsigned __ftl_u2h(unsigned v) { return __ftl_d2h(v); }
__ftl_hd int __ftl_h2i(unsigned short v) { return __ftl_f2int<int>(__ftl_h2f(v)); }
__ftl_hd unsigned __ftl_h2u(unsigned short v) { return __ftl_f2int<unsigned>(__ftl_h2f(v)); }
__ftl_hd int __ftl_h2s8(unsigned short v) { return __ftl_f2int<signed char>(__ftl_h2f(v)); }
__ftl_hd int __ftl_h2u8(unsigned short v) { return __ftl_f2int<unsigned char>(__ftl_h2f(v)); }
#define __FTL_H_OP(N, OP) \
  __ftl_hd unsigned __ftl_h##N(unsigned a, unsigned b) { \
    return __ftl_f2h(__ftl_h2f((unsigned short)a) OP __ftl_h2f((unsigned short)b)); \
  }
__FTL_H_OP(add, +) __FTL_H_OP(sub, -) __FTL_H_OP(mul, *)
#undef __FTL_H_OP
__ftl_hd unsigned __ftl_hfma(unsigned a, unsigned b, unsigned c) {
  return __ftl_d2h((double)__ftl_h2f((unsigned short)a) * __ftl_h2f((unsigned short)b) + __ftl_h2f((unsigned short)c));
}
#endif

struct __nv_bfloat16;
struct __attribute__((aligned(2))) __half {
  unsigned short __x;
  __half() = default;
  __host__ __device__ __half(__half_raw v) : __x(v.x) {}
  __host__ __device__ operator __half_raw() const { return {__x}; }
  __host__ __device__ __half(float v) : __x(__ftl_f2h(v)) {}
  __host__ __device__ __half(double v) : __x(__ftl_d2h(v)) {}
  __host__ __device__ __half(int v) : __x((unsigned short)__ftl_i2h(v)) {}
  __host__ __device__ __half(unsigned v) : __x((unsigned short)__ftl_u2h(v)) {}
  __host__ __device__ __half(short v) : __x(__ftl_f2h((float)v)) {}
  __host__ __device__ __half(unsigned short v) : __x(__ftl_f2h((float)v)) {}
  __host__ __device__ __half(long v) : __x(__ftl_d2h((double)v)) {}
  __host__ __device__ __half(unsigned long v) : __x(__ftl_d2h((double)v)) {}
  __host__ __device__ __half(long long v) : __x(__ftl_d2h((double)v)) {}
  __host__ __device__ __half(unsigned long long v) : __x(__ftl_d2h((double)v)) {}
  template <class T> requires(__is_same(T, __nv_bfloat16))
  __host__ __device__ explicit __half(T v) : __x(__ftl_f2h(v.operator float())) {}
  __host__ __device__ operator float() const { return __ftl_h2f(__x); }
  __host__ __device__ explicit operator double() const { return (double)__ftl_h2f(__x); }
  __host__ __device__ explicit operator int() const { return __ftl_h2i(__x); }
  __host__ __device__ explicit operator unsigned() const { return __ftl_h2u(__x); }
  template <class T> requires(__is_integral(T) && !__is_same(T, bool))
  __host__ __device__ explicit(sizeof(T) >= 4 && (T)-1 < (T)0) operator T() const {
    if constexpr (sizeof(T) == 1) return (T)((T)-1 < (T)0 ? __ftl_h2s8(__x) : __ftl_h2u8(__x));
    else return __ftl_f2int<T>(__ftl_h2f(__x));
  }
  __host__ __device__ explicit operator bool() const { return (__x & 0x7fff) != 0; }
  template <class T> requires(__is_same(T, __half)) __host__ __device__ __half(const volatile T& v) : __x(v.__x) {}
  template <class T> requires(__is_same(T, __half))
  __host__ __device__ __half& operator=(const volatile T& v) {
    return __x = v.__x, *this;
  }
  template <class T> requires(__is_same(T, __half))
  __host__ __device__ volatile __half& operator=(const volatile T& v) volatile {
    return __x = v.__x, *this;
  }
};
struct __half2;
__ftl_hd unsigned __ftl_pack(__half2 a);
__ftl_hd __half2 __ftl_unpack_h(unsigned v);
struct __attribute__((aligned(4))) __half2 {
  __half x, y;
  __half2() = default;
  __host__ __device__ __half2(__half2_raw v) { x.__x = v.x, y.__x = v.y; }
  __host__ __device__ operator __half2_raw() const { return {x.__x, y.__x}; }
  __host__ __device__ __half2(__half a, __half b) : x(a), y(b) {}
  __host__ __device__ explicit __half2(__half a) : x(a), y(a) {}
  __host__ __device__ explicit __half2(float a) : x(a), y(a) {}
};
__ftl_hd unsigned __ftl_pack(__half2 a) { return (unsigned)a.y.__x << 16 | a.x.__x; }
__ftl_hd __half2 __ftl_unpack_h(unsigned v) {
  __half2 r;
  return r.x.__x = (unsigned short)v, r.y.__x = (unsigned short)(v >> 16), r;
}
__ftl_hd __half __ftl_half_bits(unsigned v) {
  __half h;
  return h.__x = (unsigned short)v, h;
}
__ftl_hd float __half2float(__half h) { return __ftl_h2f(h.__x); }
__ftl_hd __half make_half(__half h) { return h; }
__ftl_hd __half2 make_half2(__half a, __half b) { return {a, b}; }
__ftl_hd __half2 __halves2half2(__half a, __half b) { return {a, b}; }
__ftl_hd __half __low2half(__half2 v) { return v.x; }
__ftl_hd __half __high2half(__half2 v) { return v.y; }
__ftl_hd float __low2float(__half2 v) { return __half2float(v.x); }
__ftl_hd float __high2float(__half2 v) { return __half2float(v.y); }
__ftl_hd __half2 __low2half2(__half2 a) { return {a.x, a.x}; }
__ftl_hd __half2 __high2half2(__half2 a) { return {a.y, a.y}; }
__ftl_hd __half2 __lows2half2(__half2 a, __half2 b) { return {a.x, b.x}; }
__ftl_hd __half2 __highs2half2(__half2 a, __half2 b) { return {a.y, b.y}; }
__ftl_hd __half2 __lowhigh2highlow(__half2 a) { return {a.y, a.x}; }
__ftl_hd __half2 __half2half2(__half a) { return {a, a}; }
#ifdef __CUDA_ARCH__
#define __FTL_H_BIN(N) \
  __ftl_hd __half __h##N(__half a, __half b) { return a.__x = (unsigned short)__ftl_h##N(a.__x, b.__x), a; } \
  __ftl_hd __half2 __h##N##2(__half2 a, __half2 b) { return __ftl_unpack_h(__ftl_h2##N(__ftl_pack(a), __ftl_pack(b))); }
#else
#define __FTL_H_BIN(N) \
  __ftl_hd __half __h##N(__half a, __half b) { return a.__x = (unsigned short)__ftl_h##N(a.__x, b.__x), a; } \
  __ftl_hd __half2 __h##N##2(__half2 a, __half2 b) { return {__h##N(a.x, b.x), __h##N(a.y, b.y)}; }
#endif
__FTL_H_BIN(add) __FTL_H_BIN(sub) __FTL_H_BIN(mul)
#undef __FTL_H_BIN
__ftl_hd __half __hdiv(__half a, __half b) { return __half(__ftl_h_div(__ftl_h2f(a.__x), __ftl_h2f(b.__x))); }
__ftl_hd __half2 __hdiv2(__half2 a, __half2 b) { return {__hdiv(a.x, b.x), __hdiv(a.y, b.y)}; }
#define __FTL_HT __half
#define __FTL_HT2 __half2
#define __FTL_HF __half2float
#define __FTL_HP(N) __ftl_h##N
#define __FTL_H1 0x3c00u
#define __FTL_HU __ftl_unpack_h
#if defined __CUDA_ARCH__
#define __FTL_HCMP 1
#else
#define __FTL_HCMP 0
#endif
#include "cuda_half_compare.h"
#undef __FTL_HP
#undef __FTL_H1
#undef __FTL_HU
#undef __FTL_HCMP
__ftl_hd __half __hneg(__half a) {
  a.__x ^= 0x8000;
  return a;
}
__ftl_hd __half2 __hneg2(__half2 a) { return __ftl_unpack_h(__ftl_pack(a) ^ 0x80008000u); }
__ftl_hd __half __habs(__half a) {
  a.__x &= 0x7fff;
  return a;
}
__ftl_hd __half2 __habs2(__half2 a) { return __ftl_unpack_h(__ftl_pack(a) & 0x7fff7fffu); }
__ftl_hd __half __hfma(__half a, __half b, __half c) {
  return a.__x = (unsigned short)__ftl_hfma(a.__x, b.__x, c.__x), a;
}
#ifdef __CUDA_ARCH__
__ftl_hd __half2 __hfma2(__half2 a, __half2 b, __half2 c) {
  return __ftl_unpack_h(__ftl_h2fma(__ftl_pack(a), __ftl_pack(b), __ftl_pack(c)));
}
#else
__ftl_hd __half2 __hfma2(__half2 a, __half2 b, __half2 c) { return {__hfma(a.x, b.x, c.x), __hfma(a.y, b.y, c.y)}; }
#endif
#if __CUDA_ARCH__ >= 800
__ftl_hd __half __hmin(__half a, __half b) { return __ftl_half_bits(__ftl_hmin(a.__x, b.__x)); }
__ftl_hd __half __hmax(__half a, __half b) { return __ftl_half_bits(__ftl_hmax(a.__x, b.__x)); }
__ftl_hd __half2 __hmin2(__half2 a, __half2 b) { return __ftl_unpack_h(__ftl_h2min(__ftl_pack(a), __ftl_pack(b))); }
__ftl_hd __half2 __hmax2(__half2 a, __half2 b) { return __ftl_unpack_h(__ftl_h2max(__ftl_pack(a), __ftl_pack(b))); }
#else
#ifdef __CUDA_ARCH__
__ftl_hd float __ftl_min_ordered(float a, float b) { return fminf(a, b); }
__ftl_hd float __ftl_max_ordered(float a, float b) { return fmaxf(a, b); }
#else
__ftl_hd float __ftl_min_ordered(float a, float b) { return a == b ? (signbit(a) ? a : b) : fminf(a, b); }
__ftl_hd float __ftl_max_ordered(float a, float b) { return a == b ? (signbit(a) ? b : a) : fmaxf(a, b); }
#endif
__ftl_hd __half __hmin(__half a, __half b) { return __half(__ftl_min_ordered(__half2float(a), __half2float(b))); }
__ftl_hd __half __hmax(__half a, __half b) { return __half(__ftl_max_ordered(__half2float(a), __half2float(b))); }
__ftl_hd __half2 __hmin2(__half2 a, __half2 b) { return {__hmin(a.x, b.x), __hmin(a.y, b.y)}; }
__ftl_hd __half2 __hmax2(__half2 a, __half2 b) { return {__hmax(a.x, b.x), __hmax(a.y, b.y)}; }
#endif
template <class T> requires __is_same(T, __half) __ftl_hd T fma(T a, __half b, __half c) { return __hfma(a, b, c); }
__ftl_hd int __hisinf(__half a) { return a.__x == 0x7c00 ? 1 : a.__x == (0x8000 | 0x7c00) ? -1 : 0; }
template <class T> requires __is_same(T, __half) __ftl_hd bool isnan(T a) { return __hisnan(a); }
template <class T> requires __is_same(T, __half) __ftl_hd bool isinf(T a) { return __hisinf(a) != 0; }
template <class T> requires __is_same(T, __half) __ftl_hd bool isfinite(T a) { return (a.__x & 0x7fff) < 0x7c00; }
#define __FTL_H_ONE(N, R) \
  __ftl_hd __half h##N(__half a) { return R; } \
  __ftl_hd __half2 h2##N(__half2 a) { return {h##N(a.x), h##N(a.y)}; }
#ifdef __CUDA_ARCH__
__ftl_hd float __ftl_h_log(float a, float c, float k) {
  const float t = a - 1.0f, l = __ftl_n_lg2(a) * c,
              s = __builtin_fmaf(t * t, __builtin_fmaf(t, 0.333333343f, -0.5f), t) * k;
  return __builtin_fabsf(t) < 0.03125f ? s : l;
}
__ftl_hd float __ftl_h_sin(float a, unsigned n) {
  const float m = __builtin_fmaf(a, 0.636619747f, 12582912.0f), k = m - 12582912.0f;
  const unsigned q = __builtin_bit_cast(unsigned, m) + n;
  const float r = __builtin_fmaf(k, -7.54979013e-8f, __builtin_fmaf(k, -1.57079625f, a)), s = r * r;
  const bool c = q & 1;
  const float t = __builtin_fmaf(c ? -1.36487139e-3f : -1.95152825e-4f, s, c ? 4.16610725e-2f : 8.3321603e-3f);
  const float p = __builtin_fmaf(t, s, c ? -0.5f : -0.166666552f);
  const float v = (c ? 1.0f : r) * __builtin_fmaf(p, s, 1.0f);
  return q & 2 ? -v : v;
}
#define __FTL_H_BITS(N) __FTL_H_ONE(N, __ftl_half_bits(__ftl_h##N(a.__x)))
#define __FTL_H_VAL(N, F) __FTL_H_ONE(N, __half(F))
__FTL_H_BITS(floor) __FTL_H_BITS(ceil) __FTL_H_BITS(trunc) __FTL_H_BITS(rint)
__FTL_H_VAL(sqrt, __ftl_n_sqrt_ftz(__half2float(a)))
__FTL_H_VAL(rsqrt, __ftl_n_rsqrt_ftz(__half2float(a)))
__FTL_H_VAL(exp, __ftl_n_ex2_ftz(__half2float(a) * 1.44269502f))
__FTL_H_VAL(exp2, __ftl_n_ex2_ftz(__half2float(a)))
__FTL_H_VAL(exp10, __ftl_n_ex2_ftz(__half2float(a) * 3.32192802f))
__FTL_H_VAL(log, __ftl_h_log(__half2float(a), 0.693147182f, 1.0f))
__FTL_H_VAL(log2, __ftl_h_log(__half2float(a), 1.0f, 1.44269502f))
__FTL_H_VAL(log10, __ftl_h_log(__half2float(a), 0.30103001f, 0.434294492f))
__FTL_H_VAL(sin, __ftl_h_sin(__half2float(a), 0))
__FTL_H_VAL(cos, __ftl_h_sin(__half2float(a), 1))
__FTL_H_VAL(tanh, tanhf(__half2float(a)))
#undef __FTL_H_BITS
#undef __FTL_H_VAL
#else
#define __FTL_H_FN(N) __FTL_H_ONE(N, __half(N##f(__half2float(a))))
__FTL_H_FN(sqrt) __FTL_H_FN(rsqrt) __FTL_H_FN(exp) __FTL_H_FN(exp2)
__FTL_H_FN(exp10) __FTL_H_FN(log) __FTL_H_FN(log2) __FTL_H_FN(log10)
__FTL_H_FN(sin) __FTL_H_FN(cos) __FTL_H_FN(tanh) __FTL_H_FN(floor) __FTL_H_FN(ceil) __FTL_H_FN(trunc) __FTL_H_FN(rint)
#undef __FTL_H_FN
#endif
#undef __FTL_H_ONE
__ftl_hd __half hrcp(__half a) { return __half(__ftl_h_rcp(__half2float(a))); }
__ftl_hd __half2 h2rcp(__half2 a) { return {hrcp(a.x), hrcp(a.y)}; }
template <class T> requires __is_same(T, __half) __ftl_hd T abs(T a) { return __habs(a); }
template <class T> requires __is_same(T, __half) __ftl_hd T fabs(T a) { return __habs(a); }

__ftl_hd __half htanh_approx(__half a) { return htanh(a); }
__ftl_hd __half2 h2tanh_approx(__half2 a) { return h2tanh(a); }

#define __FTL_HP(N) __ftl_h##N
#define __FTL_HU __ftl_unpack_h
#define __FTL_HB __ftl_half_bits
#ifdef __CUDA_ARCH__
#define __FTL_HSAT 1
#else
#define __FTL_HSAT 0
#endif
#include "cuda_half_common.h"
#ifndef __CUDA_NO_HALF_OPERATORS__
#define __FTL_HO __half
#define __FTL_HN(N) __h##N
#define __FTL_HNB(N) __ftl_cmp_##N
#include "cuda_half_operators.h"
#endif
#ifndef __CUDA_NO_HALF2_OPERATORS__
#define __FTL_HO __half2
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

#ifndef CUDA_NO_HALF
typedef __half half;
typedef __half2 half2;
typedef __half __nv_half;
typedef __half2 __nv_half2;
typedef __half_raw __nv_half_raw;
typedef __half2_raw __nv_half2_raw;
typedef __half nv_half;
typedef __half2 nv_half2;
#endif

#ifdef __CUDA_ARCH__
#define __FTL_H_RNDI(M, R) \
  __FTL_PTXC(unsigned, __ftl_i2h_##M, (int v), "{ .reg .b16 h; cvt." R ".f16.s32 h, %1; mov.b32 %0, {h, 0}; }") \
  __FTL_PTXC(unsigned, __ftl_u2h_##M, (unsigned v), "{ .reg .b16 h; cvt." R ".f16.u32 h, %1; mov.b32 %0, {h, 0}; }")
#else
#define __FTL_H_RNDI(M, R) \
  __ftl_hd unsigned __ftl_i2h_##M(int v) { return __ftl_d2h_##M((double)v); } \
  __ftl_hd unsigned __ftl_u2h_##M(unsigned v) { return __ftl_d2h_##M((double)v); }
#endif
__FTL_H_RNDI(rn, "rn") __FTL_H_RNDI(rz, "rz") __FTL_H_RNDI(ru, "rp") __FTL_H_RNDI(rd, "rm")
#undef __FTL_H_RNDI
#define __FTL_H_RND(M) \
  __ftl_hd __half __float2half_##M(float v) { return __ftl_half_bits(__ftl_f2h_##M(v)); } \
  __ftl_hd __half __double2half_##M(double v) { return __ftl_half_bits(__ftl_d2h_##M(v)); } \
  __ftl_hd __half __int2half_##M(int v) { return __ftl_half_bits(__ftl_i2h_##M(v)); } \
  __ftl_hd __half __uint2half_##M(unsigned v) { return __ftl_half_bits(__ftl_u2h_##M(v)); }
__FTL_H_RND(rn) __FTL_H_RND(rz) __FTL_H_RND(ru) __FTL_H_RND(rd)
#undef __FTL_H_RND
__ftl_hd __half __float2half(float v) { return __half(v); }
__ftl_hd __half __double2half(double v) { return __half(v); }
__ftl_hd double __half2double(__half h) { return (double)__half2float(h); }
#if __CUDA_ARCH__ >= 800
__ftl_hd __half2 __floats2half2_rn(float a, float b) { return __ftl_unpack_h(__ftl_h2_f2h(a, b)); }
#else
__ftl_hd __half2 __floats2half2_rn(float a, float b) { return {__half(a), __half(b)}; }
#endif
__ftl_hd __half2 __float22half2_rn(float2 v) { return __floats2half2_rn(v.x, v.y); }
__ftl_hd float2 __half22float2(__half2 v) { return {__half2float(v.x), __half2float(v.y)}; }
__ftl_hd __half2 __float2half2_rn(float a) { return {__half(a), __half(a)}; }

__FTL_PTX(unsigned, __ftl_atom_add_f16, (volatile void* p, unsigned v),
          "{ .reg .b16 v, r; mov.b32 {v, _}, %2; atom.add.noftz.f16 r, [%1], v; mov.b32 %0, {r, 0}; }")
__FTL_PTX(unsigned, __ftl_atom_add_f16x2, (volatile void* p, unsigned v), "atom.add.noftz.f16x2 %0, [%1], %{G2};")
__ftl_d __half atomicAdd(__half* p, __half v) { return __ftl_half_bits(__ftl_atom_add_f16(p, v.__x)); }
__ftl_d __half2 atomicAdd(__half2* p, __half2 v) {
  const unsigned r = __ftl_atom_add_f16x2(p, (unsigned)v.y.__x << 16 | v.x.__x);
  return {__ftl_half_bits(r & 0xffffu), __ftl_half_bits(r >> 16)};
}
__ftl_hd __half __ushort_as_half(unsigned short v) { return __ftl_half_bits(v); }
__ftl_hd unsigned short __half_as_ushort(__half h) { return h.__x; }
__ftl_hd __half __short_as_half(short v) { return __ftl_half_bits((unsigned short)v); }
__ftl_hd short __half_as_short(__half h) { return (short)h.__x; }
#ifdef __CUDA_ARCH__
#define __FTL_H_INT(M, R) \
  __ftl_hd int __half2int_##M(__half h) { return __ftl_h2i_##M(h.__x); } \
  __ftl_hd unsigned __half2uint_##M(__half h) { return __ftl_h2u_##M(h.__x); } \
  __ftl_hd long long __half2ll_##M(__half h) { return __float2ll_##M(__half2float(h)); } \
  __ftl_hd unsigned long long __half2ull_##M(__half h) { return __float2ull_##M(__half2float(h)); } \
  __ftl_hd short __half2short_##M(__half h) { return (short)__ftl_clamp(__ftl_h2i_##M(h.__x), -32768, 32767); } \
  __ftl_hd unsigned short __half2ushort_##M(__half h) { \
    return (unsigned short)__ftl_clamp(__ftl_h2i_##M(h.__x), 0, 65535); \
  } \
  __FTL_PTXC(unsigned, __ftl_ll2h_##M, (long long v), "{ .reg .b16 h; cvt." R ".f16.s64 h, %1; mov.b32 %0, {h, 0}; }") \
  __FTL_PTXC(unsigned, __ftl_ull2h_##M, (unsigned long long v), \
             "{ .reg .b16 h; cvt." R ".f16.u64 h, %1; mov.b32 %0, {h, 0}; }") \
  __ftl_hd __half __ll2half_##M(long long v) { return __ftl_half_bits(__ftl_ll2h_##M(v)); } \
  __ftl_hd __half __ull2half_##M(unsigned long long v) { return __ftl_half_bits(__ftl_ull2h_##M(v)); } \
  __ftl_hd __half __short2half_##M(short v) { return __int2half_##M(v); } \
  __ftl_hd __half __ushort2half_##M(unsigned short v) { return __uint2half_##M(v); }
__FTL_H_INT(rn, "rn") __FTL_H_INT(rz, "rz") __FTL_H_INT(ru, "rp") __FTL_H_INT(rd, "rm")
__ftl_hd signed char __half2char_rz(__half h) { return (signed char)__ftl_clamp(__ftl_h2i_rz(h.__x), -128, 127); }
__ftl_hd unsigned char __half2uchar_rz(__half h) { return (unsigned char)__ftl_clamp(__ftl_h2i_rz(h.__x), 0, 255); }
#else
#define __FTL_H_INT(M, F) \
  __ftl_hd int __half2int_##M(__half h) { return (int)__ftl_h_to(F(__half2float(h)), -2147483648.0, 2147483647.0); } \
  __ftl_hd unsigned __half2uint_##M(__half h) { return (unsigned)__ftl_h_to(F(__half2float(h)), 0.0, 4294967295.0); } \
  __ftl_hd long long __half2ll_##M(__half h) { return __ftl_h_ll(F(__half2float(h))); } \
  __ftl_hd unsigned long long __half2ull_##M(__half h) { return __ftl_h_ull(F(__half2float(h))); } \
  __ftl_hd short __half2short_##M(__half h) { return (short)__ftl_h_to(F(__half2float(h)), -32768.0, 32767.0); } \
  __ftl_hd unsigned short __half2ushort_##M(__half h) { \
    return (unsigned short)__ftl_h_to(F(__half2float(h)), 0.0, 65535.0); \
  } \
  __ftl_hd __half __ll2half_##M(long long v) { return __ftl_half_bits(__ftl_d2h_##M((double)v)); } \
  __ftl_hd __half __ull2half_##M(unsigned long long v) { return __ftl_half_bits(__ftl_d2h_##M((double)v)); } \
  __ftl_hd __half __short2half_##M(short v) { return __ftl_half_bits(__ftl_f2h_##M((float)v)); } \
  __ftl_hd __half __ushort2half_##M(unsigned short v) { return __ftl_half_bits(__ftl_f2h_##M((float)v)); }
__FTL_H_INT(rn, rintf) __FTL_H_INT(rz, truncf) __FTL_H_INT(ru, ceilf) __FTL_H_INT(rd, floorf)
__ftl_hd signed char __half2char_rz(__half h) { return (signed char)__ftl_h_to(__half2float(h), -128.0, 127.0); }
__ftl_hd unsigned char __half2uchar_rz(__half h) { return (unsigned char)__ftl_h_to(__half2float(h), 0.0, 255.0); }
#endif
#undef __FTL_H_INT

__ftl_d __half __shfl_sync(unsigned m, __half v, int a, int w = 32) {
  return __builtin_bit_cast(__half,
                            (unsigned short)__shfl_sync(m, (unsigned)__builtin_bit_cast(unsigned short, v), a, w));
}
__ftl_d __half __shfl_xor_sync(unsigned m, __half v, int a, int w = 32) {
  return __builtin_bit_cast(__half,
                            (unsigned short)__shfl_xor_sync(m, (unsigned)__builtin_bit_cast(unsigned short, v), a, w));
}
__ftl_d __half __shfl_up_sync(unsigned m, __half v, unsigned a, int w = 32) {
  return __builtin_bit_cast(__half,
                            (unsigned short)__shfl_up_sync(m, (unsigned)__builtin_bit_cast(unsigned short, v), a, w));
}
__ftl_d __half __shfl_down_sync(unsigned m, __half v, unsigned a, int w = 32) {
  return __builtin_bit_cast(__half,
                            (unsigned short)__shfl_down_sync(m, (unsigned)__builtin_bit_cast(unsigned short, v), a, w));
}
__ftl_d __half2 __shfl_sync(unsigned m, __half2 v, int a, int w = 32) {
  return __builtin_bit_cast(__half2, (unsigned)__shfl_sync(m, (unsigned)__builtin_bit_cast(unsigned, v), a, w));
}
__ftl_d __half2 __shfl_xor_sync(unsigned m, __half2 v, int a, int w = 32) {
  return __builtin_bit_cast(__half2, (unsigned)__shfl_xor_sync(m, (unsigned)__builtin_bit_cast(unsigned, v), a, w));
}
__ftl_d __half2 __shfl_up_sync(unsigned m, __half2 v, unsigned a, int w = 32) {
  return __builtin_bit_cast(__half2, (unsigned)__shfl_up_sync(m, (unsigned)__builtin_bit_cast(unsigned, v), a, w));
}
__ftl_d __half2 __shfl_down_sync(unsigned m, __half2 v, unsigned a, int w = 32) {
  return __builtin_bit_cast(__half2, (unsigned)__shfl_down_sync(m, (unsigned)__builtin_bit_cast(unsigned, v), a, w));
}
#endif
