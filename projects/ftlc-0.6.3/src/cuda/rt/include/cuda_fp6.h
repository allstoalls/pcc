// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include "cuda_fp8.h"

typedef __nv_fp8_storage_t __nv_fp6_storage_t;
typedef __nv_fp8x2_storage_t __nv_fp6x2_storage_t;
typedef __nv_fp8x4_storage_t __nv_fp6x4_storage_t;
enum __nv_fp6_interpretation_t { __NV_E2M3 = 0, __NV_E3M2 = 1 };

__ftl_hd unsigned char __ftl_to_fp6(double v, int man, cudaRoundMode mode = cudaRoundNearest) {
  const unsigned long long u = __builtin_bit_cast(unsigned long long, v);
  const bool s = u >> 63;
  const double a = s ? -v : v;
  const int emin = man == 3 ? 0 : -2, exp = (int)(u >> 52 & 2047u) - 1023, e = exp < emin ? emin : exp;
  if (!(a < 32.0)) return s && v == v ? 0x3f : 0x1f;
  const double q = a * __builtin_bit_cast(double, (unsigned long long)(man - e + 1023) << 52);
  const bool towards_zero = mode == cudaRoundZero || (mode == cudaRoundPosInf) == s;
  const double r = mode == cudaRoundNearest ? rint(q) : towards_zero ? floor(q) : ceil(q);
  const unsigned b = ((unsigned)(e - emin) << man) + (unsigned)r;
  return (unsigned char)((b > 31u ? 31u : b) | (s ? 32u : 0u));
}
__ftl_hd float __ftl_from_fp6(unsigned b, int man) {
  const unsigned e = (b & 31u) >> man, m = b & ((1u << man) - 1);
  const float f = (float)(e ? ((1u << man) | m) << (e - 1) : m) * (man == 3 ? 0.125f : 0.0625f);
  return b & 32u ? -f : f;
}

__ftl_hd __nv_fp6_storage_t __nv_cvt_float_to_fp6(float v, __nv_fp6_interpretation_t k, cudaRoundMode m) {
  return __ftl_to_fp6(v, 3 - k, m);
}
__ftl_hd __nv_fp6_storage_t __nv_cvt_double_to_fp6(double v, __nv_fp6_interpretation_t k, cudaRoundMode m) {
  return __ftl_to_fp6(v, 3 - k, m);
}
__ftl_hd __nv_fp6_storage_t __nv_cvt_halfraw_to_fp6(__half_raw v, __nv_fp6_interpretation_t k, cudaRoundMode m) {
  return __ftl_to_fp6(__ftl_h2f(v.x), 3 - k, m);
}
__ftl_hd __nv_fp6_storage_t __nv_cvt_bfloat16raw_to_fp6(__nv_bfloat16_raw v, __nv_fp6_interpretation_t k,
                                                        cudaRoundMode m) {
  return __ftl_to_fp6(__ftl_b2f(v.x), 3 - k, m);
}
__ftl_hd __nv_fp6x2_storage_t __nv_cvt_double2_to_fp6x2(double2 v, __nv_fp6_interpretation_t k, cudaRoundMode m) {
  return __ftl_pack8(__ftl_to_fp6(v.x, 3 - k, m), __ftl_to_fp6(v.y, 3 - k, m));
}
__ftl_hd __nv_fp6x2_storage_t __nv_cvt_float2_to_fp6x2(float2 v, __nv_fp6_interpretation_t k, cudaRoundMode m) {
  return __nv_cvt_double2_to_fp6x2({v.x, v.y}, k, m);
}
__ftl_hd __nv_fp6x2_storage_t __nv_cvt_halfraw2_to_fp6x2(__half2_raw v, __nv_fp6_interpretation_t k, cudaRoundMode m) {
  return __nv_cvt_double2_to_fp6x2({__ftl_h2f(v.x), __ftl_h2f(v.y)}, k, m);
}
__ftl_hd __nv_fp6x2_storage_t __nv_cvt_bfloat16raw2_to_fp6x2(__nv_bfloat162_raw v, __nv_fp6_interpretation_t k,
                                                             cudaRoundMode m) {
  return __nv_cvt_double2_to_fp6x2({__ftl_b2f(v.x), __ftl_b2f(v.y)}, k, m);
}
__ftl_hd __half_raw __nv_cvt_fp6_to_halfraw(__nv_fp6_storage_t v, __nv_fp6_interpretation_t k) {
  return {__ftl_f2h(__ftl_from_fp6(v, 3 - k))};
}
__ftl_hd __half2_raw __nv_cvt_fp6x2_to_halfraw2(__nv_fp6x2_storage_t v, __nv_fp6_interpretation_t k) {
  return {__ftl_f2h(__ftl_from_fp6(v, 3 - k)), __ftl_f2h(__ftl_from_fp6(v >> 8, 3 - k))};
}

#define __FTL_HDM __host__ __device__
#define __FTL_FP6(E, MAN) \
  struct __nv_fp6_##E { \
    __nv_fp6_storage_t __x; \
    __nv_fp6_##E() = default; \
    template <class T> requires(__is_arithmetic(T)) \
    __FTL_HDM explicit __nv_fp6_##E(T v) : __x(__ftl_to_fp6((double)v, MAN)) {} \
    __FTL_HDM explicit __nv_fp6_##E(__half v) : __x(__ftl_to_fp6(__half2float(v), MAN)) {} \
    __FTL_HDM explicit __nv_fp6_##E(__nv_bfloat16 v) : __x(__ftl_to_fp6(__bfloat162float(v), MAN)) {} \
    template <class T> requires(__is_arithmetic(T) || __is_same(T, __half) || __is_same(T, __nv_bfloat16)) \
    __FTL_HDM __nv_fp6_##E& operator=(T v) { return *this = __nv_fp6_##E(v); } \
    __FTL_HDM explicit operator float() const { return __ftl_from_fp6(__x, MAN); } \
    __FTL_HDM explicit operator double() const { return __ftl_from_fp6(__x, MAN); } \
    __FTL_HDM explicit operator __half() const { return __half(__ftl_from_fp6(__x, MAN)); } \
    __FTL_HDM explicit operator __nv_bfloat16() const { return __nv_bfloat16(__ftl_from_fp6(__x, MAN)); } \
    __FTL_HDM explicit operator bool() const { return (__x & 31) != 0; } \
    template <class T> requires(__is_integral(T) && !__is_same(T, bool)) \
    __FTL_HDM explicit operator T() const { return __ftl_f2int<T>(__ftl_from_fp6(__x, MAN)); } \
  }; \
  struct __attribute__((aligned(2))) __nv_fp6x2_##E { \
    __nv_fp6x2_storage_t __x; \
    __nv_fp6x2_##E() = default; \
    __FTL_HDM explicit __nv_fp6x2_##E(double2 v) : __x(__ftl_pack8(__ftl_to_fp6(v.x, MAN), __ftl_to_fp6(v.y, MAN))) {} \
    __FTL_HDM explicit __nv_fp6x2_##E(float2 v) : __nv_fp6x2_##E(double2{v.x, v.y}) {} \
    __FTL_HDM explicit __nv_fp6x2_##E(__half2 v) : __nv_fp6x2_##E(double2{__half2float(v.x), __half2float(v.y)}) {} \
    __FTL_HDM explicit __nv_fp6x2_##E(__nv_bfloat162 v) \
        : __nv_fp6x2_##E(double2{__bfloat162float(v.x), __bfloat162float(v.y)}) {} \
    __FTL_HDM explicit operator float2() const { return {__ftl_from_fp6(__x, MAN), __ftl_from_fp6(__x >> 8, MAN)}; } \
    __FTL_HDM explicit operator __half2() const { \
      return {__half(__ftl_from_fp6(__x, MAN)), __half(__ftl_from_fp6(__x >> 8, MAN))}; \
    } \
    __FTL_HDM explicit operator __nv_bfloat162() const { \
      return {__nv_bfloat16(__ftl_from_fp6(__x, MAN)), __nv_bfloat16(__ftl_from_fp6(__x >> 8, MAN))}; \
    } \
  }; \
  struct __attribute__((aligned(4))) __nv_fp6x4_##E { \
    __nv_fp6x4_storage_t __x; \
    __nv_fp6x4_##E() = default; \
    __FTL_HDM explicit __nv_fp6x4_##E(double4 v) \
        : __x(__nv_fp6x2_##E(double2{v.x, v.y}).__x | (unsigned)__nv_fp6x2_##E(double2{v.z, v.w}).__x << 16) {} \
    __FTL_HDM explicit __nv_fp6x4_##E(float4 v) : __nv_fp6x4_##E(double4{v.x, v.y, v.z, v.w}) {} \
    __FTL_HDM __nv_fp6x4_##E(__half2 a, __half2 b) \
        : __x(__nv_fp6x2_##E(a).__x | (unsigned)__nv_fp6x2_##E(b).__x << 16) {} \
    __FTL_HDM __nv_fp6x4_##E(__nv_bfloat162 a, __nv_bfloat162 b) \
        : __x(__nv_fp6x2_##E(a).__x | (unsigned)__nv_fp6x2_##E(b).__x << 16) {} \
    __FTL_HDM explicit operator float4() const { \
      return {__ftl_from_fp6(__x, MAN), __ftl_from_fp6(__x >> 8, MAN), __ftl_from_fp6(__x >> 16, MAN), \
              __ftl_from_fp6(__x >> 24, MAN)}; \
    } \
  };
__FTL_FP6(e2m3, 3)
__FTL_FP6(e3m2, 2)
#undef __FTL_FP6
#undef __FTL_HDM
