// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#define __CUDA_FP8_H__
#define __CUDA_FP8_TYPES_EXIST__
#pragma GCC system_header
#include "cuda_bf16.h"
#include "cuda_fp16.h"
#ifdef __cplusplus

typedef unsigned char __nv_fp8_storage_t;
typedef unsigned short __nv_fp8x2_storage_t;
typedef unsigned __nv_fp8x4_storage_t;
enum __nv_saturation_t { __NV_NOSAT = 0, __NV_SATFINITE = 1 };
enum __nv_fp8_interpretation_t { __NV_E4M3 = 0, __NV_E5M2 = 1 };

#if defined(__CUDA_ARCH__) && __CUDA_ARCH__ >= 890
#define __FTL_FP8_UNIT 1
__FTL_PTXC(unsigned, __ftl_e4m3x2_f32, (float hi, float lo),
           "{ .reg .b16 r; cvt.rn.satfinite.e4m3x2.f32 r, %1, %2; mov.b32 %0, {r, 0}; }")
__FTL_PTXC(unsigned, __ftl_e5m2x2_f32, (float hi, float lo),
           "{ .reg .b16 r; cvt.rn.satfinite.e5m2x2.f32 r, %1, %2; mov.b32 %0, {r, 0}; }")
__FTL_PTXC(unsigned, __ftl_f16x2_e4m3, (unsigned v), "{ .reg .b16 a; mov.b32 {a, _}, %1; cvt.rn.f16x2.e4m3x2 %0, a; }")
__FTL_PTXC(unsigned, __ftl_f16x2_e5m2, (unsigned v), "{ .reg .b16 a; mov.b32 {a, _}, %1; cvt.rn.f16x2.e5m2x2 %0, a; }")
__FTL_PTXC(unsigned, __ftl_e4m3x2_f16x2, (unsigned v),
           "{ .reg .b16 r; .reg .b32 a; mov.b32 a, %1; cvt.rn.satfinite.e4m3x2.f16x2 r, a; mov.b32 %0, {r, 0}; }")
__FTL_PTXC(unsigned, __ftl_e5m2x2_f16x2, (unsigned v),
           "{ .reg .b16 r; .reg .b32 a; mov.b32 a, %1; cvt.rn.satfinite.e5m2x2.f16x2 r, a; mov.b32 %0, {r, 0}; }")
__ftl_d unsigned __ftl_fp8x2(float hi, float lo, int man) {
  return man == 3 ? __ftl_e4m3x2_f32(hi, lo) : __ftl_e5m2x2_f32(hi, lo);
}
__ftl_d unsigned __ftl_fp8x2_f16(unsigned v, int man) { return man == 3 ? __ftl_f16x2_e4m3(v) : __ftl_f16x2_e5m2(v); }
#endif
template <class F> __ftl_hd unsigned char __ftl_to_fp8(F v, int man, bool sat) {
#ifdef __FTL_FP8_UNIT
  if constexpr (sizeof(F) == 4)
    if (sat) return (unsigned char)__ftl_fp8x2(0.0f, v, man);
#endif
  const int emin = man == 3 ? -6 : -14;
  const F a = v < F(0) ? -v : v, top = man == 3 ? F(448) : F(57344);
  int e;
  unsigned s;
  if constexpr (sizeof(F) == 4) {
    const unsigned u = __builtin_bit_cast(unsigned, v);
    s = u >> 24 & 0x80u;
    e = (int)(u >> 23 & 255u) - 127;
  } else {
    const unsigned long long u = __builtin_bit_cast(unsigned long long, v);
    s = (unsigned)(u >> 56) & 0x80u;
    e = (int)(u >> 52 & 2047u) - 1023;
  }
  if (v != v) return 0x7f;
  if (e < emin) e = emin;
  unsigned r;
  if (e > 15) {
    r = 0x100;
  } else {
    F q;
    if constexpr (sizeof(F) == 4) q = rintf(a * __builtin_bit_cast(float, (unsigned)(man - e + 127) << 23));
    else q = rint(a * __builtin_bit_cast(double, (unsigned long long)(man - e + 1023) << 52));
    r = ((unsigned)(e - emin) << man) + (unsigned)q;
  }
  const unsigned last = man == 3 ? 0x7eu : 0x7bu;
  if (r > last || a > top * F(2)) r = sat ? last : man == 3 ? 0x7fu : 0x7cu;
  return (unsigned char)(s | r);
}
__ftl_hd float __ftl_from_fp8(unsigned char b, int man) {
#ifdef __FTL_FP8_UNIT
  return __ftl_h2f((unsigned short)__ftl_fp8x2_f16(b, man));
#else
  const unsigned s = (b & 0x80u) << 24, m = b & 0x7fu, bias = man == 3 ? 7 : 15;
  const unsigned e = m >> man, f = m & ((1u << man) - 1);
  if (man == 3 ? m == 0x7f : e == 31)
    return __builtin_bit_cast(float, s | 0x7f800000u | (man == 3 ? 0x400000u : f << 21));
  if (e) return __builtin_bit_cast(float, s | (e + 127 - bias) << 23 | f << (23 - man));
  const float t = (float)f * (man == 3 ? 0.001953125f : 0.0000152587890625f);
  return s ? -t : t;
#endif
}
__ftl_hd unsigned char __ftl_to_e8m0(double v, bool sat, cudaRoundMode mode) {
  if (v != v) return 0xff;
  const unsigned long long u = __builtin_bit_cast(unsigned long long, v) & 0x7fffffffffffffffull;
  const double a = __builtin_bit_cast(double, u);
  if (a > 0x1p127) {
    const bool rounds_down = mode != cudaRoundPosInf && (mode != cudaRoundNearest || a < 0x1.8p127);
    return sat || (rounds_down && a < __builtin_inf()) ? 0xfe : 0xff;
  }
  int e = (int)(u >> 52) - 1023;
  const unsigned long long m = u & 0xfffffffffffffull;
  if (e < -127) return 0;
  if (mode == cudaRoundPosInf ? m != 0 : mode == cudaRoundNearest && m >= 0x8000000000000ull) ++e;
  return (unsigned char)(e + 127);
}
__ftl_hd float __ftl_from_e8m0(unsigned char b) {
  return __builtin_bit_cast(float, b == 0xff ? 0x7fc00000u : b ? (unsigned)b << 23 : 0x400000u);
}

__ftl_hd __nv_fp8_storage_t __nv_cvt_float_to_fp8(float v, __nv_saturation_t s, __nv_fp8_interpretation_t k) {
  return __ftl_to_fp8(v, 3 - k, s);
}
__ftl_hd __nv_fp8_storage_t __nv_cvt_double_to_fp8(double v, __nv_saturation_t s, __nv_fp8_interpretation_t k) {
  return __ftl_to_fp8(v, 3 - k, s);
}
__ftl_hd __nv_fp8_storage_t __nv_cvt_halfraw_to_fp8(__half_raw v, __nv_saturation_t s, __nv_fp8_interpretation_t k) {
#ifdef __FTL_FP8_UNIT
  if (s) return (__nv_fp8_storage_t)(k == __NV_E4M3 ? __ftl_e4m3x2_f16x2(v.x) : __ftl_e5m2x2_f16x2(v.x));
#endif
  return __ftl_to_fp8(__ftl_h2f(v.x), 3 - k, s);
}
__ftl_hd __nv_fp8_storage_t __nv_cvt_bfloat16raw_to_fp8(__nv_bfloat16_raw v, __nv_saturation_t s,
                                                        __nv_fp8_interpretation_t k) {
  return __ftl_to_fp8(__ftl_b2f(v.x), 3 - k, s);
}
__ftl_hd __half_raw __nv_cvt_fp8_to_halfraw(__nv_fp8_storage_t v, __nv_fp8_interpretation_t k) {
#ifdef __FTL_FP8_UNIT
  return {(unsigned short)__ftl_fp8x2_f16(v, 3 - k)};
#endif
  return {__ftl_f2h(__ftl_from_fp8(v, 3 - k))};
}
__ftl_hd __nv_fp8x2_storage_t __ftl_pack8(unsigned a, unsigned b) { return (__nv_fp8x2_storage_t)(a | b << 8); }
__ftl_hd __nv_fp8x2_storage_t __nv_cvt_float2_to_fp8x2(float2 v, __nv_saturation_t s, __nv_fp8_interpretation_t k) {
#ifdef __FTL_FP8_UNIT
  if (s) return (__nv_fp8x2_storage_t)__ftl_fp8x2(v.y, v.x, 3 - k);
#endif
  return __ftl_pack8(__ftl_to_fp8(v.x, 3 - k, s), __ftl_to_fp8(v.y, 3 - k, s));
}
__ftl_hd __nv_fp8x2_storage_t __nv_cvt_double2_to_fp8x2(double2 v, __nv_saturation_t s, __nv_fp8_interpretation_t k) {
  return __ftl_pack8(__ftl_to_fp8(v.x, 3 - k, s), __ftl_to_fp8(v.y, 3 - k, s));
}
__ftl_hd __nv_fp8x2_storage_t __nv_cvt_halfraw2_to_fp8x2(__half2_raw v, __nv_saturation_t s,
                                                         __nv_fp8_interpretation_t k) {
#ifdef __FTL_FP8_UNIT
  if (s) {
    const unsigned both = v.x | (unsigned)v.y << 16;
    return (__nv_fp8x2_storage_t)(k == __NV_E4M3 ? __ftl_e4m3x2_f16x2(both) : __ftl_e5m2x2_f16x2(both));
  }
#endif
  return __ftl_pack8(__ftl_to_fp8(__ftl_h2f(v.x), 3 - k, s), __ftl_to_fp8(__ftl_h2f(v.y), 3 - k, s));
}
__ftl_hd __nv_fp8x2_storage_t __nv_cvt_bfloat16raw2_to_fp8x2(__nv_bfloat162_raw v, __nv_saturation_t s,
                                                             __nv_fp8_interpretation_t k) {
#ifdef __FTL_FP8_UNIT
  if (s) return (__nv_fp8x2_storage_t)__ftl_fp8x2(__ftl_b2f(v.y), __ftl_b2f(v.x), 3 - k);
#endif
  return __ftl_pack8(__ftl_to_fp8(__ftl_b2f(v.x), 3 - k, s), __ftl_to_fp8(__ftl_b2f(v.y), 3 - k, s));
}
__ftl_hd __half2_raw __nv_cvt_fp8x2_to_halfraw2(__nv_fp8x2_storage_t v, __nv_fp8_interpretation_t k) {
#ifdef __FTL_FP8_UNIT
  const unsigned h = __ftl_fp8x2_f16(v, 3 - k);
  return {(unsigned short)h, (unsigned short)(h >> 16)};
#endif
  return {__ftl_f2h(__ftl_from_fp8((unsigned char)v, 3 - k)),
          __ftl_f2h(__ftl_from_fp8((unsigned char)(v >> 8), 3 - k))};
}
__ftl_hd __nv_bfloat16_raw __nv_cvt_fp8_to_bf16raw(__nv_fp8_storage_t v, __nv_fp8_interpretation_t k) {
  return {__ftl_f2b(__ftl_from_fp8(v, 3 - k))};
}
__ftl_hd __nv_bfloat162_raw __nv_cvt_fp8x2_to_bf162raw(__nv_fp8x2_storage_t v, __nv_fp8_interpretation_t k) {
  return {__ftl_f2b(__ftl_from_fp8((unsigned char)v, 3 - k)),
          __ftl_f2b(__ftl_from_fp8((unsigned char)(v >> 8), 3 - k))};
}
__ftl_hd __nv_fp8_storage_t __nv_cvt_float_to_e8m0(float v, __nv_saturation_t s, cudaRoundMode m) {
  return __ftl_to_e8m0(v, s, m);
}
__ftl_hd __nv_fp8_storage_t __nv_cvt_double_to_e8m0(double v, __nv_saturation_t s, cudaRoundMode m) {
  return __ftl_to_e8m0(v, s, m);
}
__ftl_hd __nv_fp8_storage_t __nv_cvt_bfloat16raw_to_e8m0(__nv_bfloat16_raw v, __nv_saturation_t s, cudaRoundMode m) {
  return __ftl_to_e8m0(__ftl_b2f(v.x), s, m);
}
__ftl_hd __nv_fp8x2_storage_t __nv_cvt_float2_to_e8m0x2(float2 v, __nv_saturation_t s, cudaRoundMode m) {
  return __ftl_pack8(__ftl_to_e8m0(v.x, s, m), __ftl_to_e8m0(v.y, s, m));
}
__ftl_hd __nv_fp8x2_storage_t __nv_cvt_double2_to_e8m0x2(double2 v, __nv_saturation_t s, cudaRoundMode m) {
  return __ftl_pack8(__ftl_to_e8m0(v.x, s, m), __ftl_to_e8m0(v.y, s, m));
}
__ftl_hd __nv_fp8x2_storage_t __nv_cvt_bfloat162raw_to_e8m0x2(__nv_bfloat162_raw v, __nv_saturation_t s,
                                                              cudaRoundMode m) {
  return __ftl_pack8(__ftl_to_e8m0(__ftl_b2f(v.x), s, m), __ftl_to_e8m0(__ftl_b2f(v.y), s, m));
}
__ftl_hd __nv_bfloat16_raw __nv_cvt_e8m0_to_bf16raw(__nv_fp8_storage_t v) { return {__ftl_f2b(__ftl_from_e8m0(v))}; }
__ftl_hd __nv_bfloat162_raw __nv_cvt_e8m0x2_to_bf162raw(__nv_fp8x2_storage_t v) {
  return {__ftl_f2b(__ftl_from_e8m0((unsigned char)v)), __ftl_f2b(__ftl_from_e8m0((unsigned char)(v >> 8)))};
}

__ftl_hd double __ftl_sticky(unsigned long long v) {
  return (double)(v >> 53 ? (v & ~0x7ffull) | (v & 0x7ff ? 0x800 : 0) : v);
}
__ftl_hd double __ftl_sticky(long long v) {
  return v < 0 ? -__ftl_sticky(0ull - (unsigned long long)v) : __ftl_sticky((unsigned long long)v);
}
__ftl_hd double __ftl_sticky(unsigned long v) { return __ftl_sticky((unsigned long long)v); }
__ftl_hd double __ftl_sticky(long v) { return __ftl_sticky((long long)v); }
#define __FTL_HDM __host__ __device__
#define __FTL_FP8(N, TO, FROM) \
  struct N { \
    __nv_fp8_storage_t __x; \
    N() = default; \
    template <class T> requires(__is_arithmetic(T)) __FTL_HDM explicit N(T v) { \
      if constexpr (__is_same(T, float) || (__is_integral(T) && sizeof(T) <= 2)) __x = TO((float)v); \
      else if constexpr (__is_integral(T) && sizeof(T) == 8) __x = TO(__ftl_sticky(v)); \
      else __x = TO((double)v); \
    } \
    __FTL_HDM explicit N(__half v) : __x(TO(__half2float(v))) {} \
    __FTL_HDM explicit N(__nv_bfloat16 v) : __x(TO(__bfloat162float(v))) {} \
    template <class T> requires(__is_arithmetic(T)) __FTL_HDM N& operator=(T v) { return *this = N(v); } \
    __FTL_HDM N& operator=(__half v) { return *this = N(v); } \
    __FTL_HDM N& operator=(__nv_bfloat16 v) { return *this = N(v); } \
    __FTL_HDM explicit operator float() const { return FROM(__x); } \
    __FTL_HDM explicit operator __half() const { return __half(FROM(__x)); } \
    __FTL_HDM explicit operator __nv_bfloat16() const { return __nv_bfloat16(FROM(__x)); } \
    __FTL_HDM explicit operator double() const { return FROM(__x); } \
    __FTL_HDM explicit operator bool() const { return FROM(__x) != 0.0f; } \
    template <class T> requires(__is_integral(T) && !__is_same(T, bool)) \
    __FTL_HDM explicit operator T() const { return __ftl_f2int<T>(FROM(__x)); } \
  }; \
  struct __attribute__((aligned(2))) __FTL_X2(N) { \
    __nv_fp8x2_storage_t __x; \
    __FTL_X2(N)() = default; \
    __FTL_HDM explicit __FTL_X2(N)(float2 v) : __x(__ftl_pack8(TO(v.x), TO(v.y))) {} \
    __FTL_HDM explicit __FTL_X2(N)(double2 v) : __x(__ftl_pack8(TO(v.x), TO(v.y))) {} \
    __FTL_HDM explicit __FTL_X2(N)(__half2 v) : __x(__ftl_pack8(TO(__half2float(v.x)), TO(__half2float(v.y)))) {} \
    __FTL_HDM explicit __FTL_X2(N)(__nv_bfloat162 v) \
        : __x(__ftl_pack8(TO(__bfloat162float(v.x)), TO(__bfloat162float(v.y)))) {} \
    __FTL_HDM explicit operator float2() const { return {FROM((unsigned char)__x), FROM((unsigned char)(__x >> 8))}; } \
    __FTL_HDM explicit operator __half2() const { \
      return {__half(FROM((unsigned char)__x)), __half(FROM((unsigned char)(__x >> 8)))}; \
    } \
    __FTL_HDM explicit operator __nv_bfloat162() const { \
      return {__nv_bfloat16(FROM((unsigned char)__x)), __nv_bfloat16(FROM((unsigned char)(__x >> 8)))}; \
    } \
  }; \
  struct __attribute__((aligned(4))) __FTL_X4(N) { \
    __nv_fp8x4_storage_t __x; \
    __FTL_X4(N)() = default; \
    __FTL_HDM explicit __FTL_X4(N)(float4 v) \
        : __x(__ftl_pack8(TO(v.x), TO(v.y)) | (unsigned)__ftl_pack8(TO(v.z), TO(v.w)) << 16) {} \
    __FTL_HDM explicit __FTL_X4(N)(double4 v) \
        : __x(__ftl_pack8(TO(v.x), TO(v.y)) | (unsigned)__ftl_pack8(TO(v.z), TO(v.w)) << 16) {} \
    __FTL_HDM __FTL_X4(N)(__half2 a, __half2 b) : __x(__FTL_X2(N)(a).__x | (unsigned)__FTL_X2(N)(b).__x << 16) {} \
    __FTL_HDM __FTL_X4(N)(__nv_bfloat162 a, __nv_bfloat162 b) \
        : __x(__FTL_X2(N)(a).__x | (unsigned)__FTL_X2(N)(b).__x << 16) {} \
    __FTL_HDM explicit operator float4() const { \
      return {FROM((unsigned char)__x), FROM((unsigned char)(__x >> 8)), FROM((unsigned char)(__x >> 16)), \
              FROM((unsigned char)(__x >> 24))}; \
    } \
  };
#define __ftl_to_e4m3(v) __ftl_to_fp8(v, 3, true)
#define __ftl_to_e5m2(v) __ftl_to_fp8(v, 2, true)
#define __ftl_to_e8m0p(v) __ftl_to_e8m0((double)(v), true, cudaRoundPosInf)
#define __ftl_from_e4m3(b) __ftl_from_fp8(b, 3)
#define __ftl_from_e5m2(b) __ftl_from_fp8(b, 2)
#define __FTL_X2(N) __FTL_X2_##N
#define __FTL_X4(N) __FTL_X4_##N
#define __FTL_X2___nv_fp8_e4m3 __nv_fp8x2_e4m3
#define __FTL_X4___nv_fp8_e4m3 __nv_fp8x4_e4m3
#define __FTL_X2___nv_fp8_e5m2 __nv_fp8x2_e5m2
#define __FTL_X4___nv_fp8_e5m2 __nv_fp8x4_e5m2
#define __FTL_X2___nv_fp8_e8m0 __nv_fp8x2_e8m0
#define __FTL_X4___nv_fp8_e8m0 __nv_fp8x4_e8m0
__FTL_FP8(__nv_fp8_e4m3, __ftl_to_e4m3, __ftl_from_e4m3)
__FTL_FP8(__nv_fp8_e5m2, __ftl_to_e5m2, __ftl_from_e5m2)
__FTL_FP8(__nv_fp8_e8m0, __ftl_to_e8m0p, __ftl_from_e8m0)
#undef __FTL_FP8
#undef __FTL_HDM
typedef __nv_fp8_e4m3 fp8_e4m3;
typedef __nv_fp8_e5m2 fp8_e5m2;
#endif
