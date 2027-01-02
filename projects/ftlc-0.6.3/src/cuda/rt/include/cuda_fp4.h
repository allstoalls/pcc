// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include "cuda_fp8.h"

typedef unsigned char __nv_fp4_storage_t;
typedef unsigned char __nv_fp4x2_storage_t;
typedef unsigned short __nv_fp4x4_storage_t;
enum __nv_fp4_interpretation_t { __NV_E2M1 = 0 };

__ftl_hd unsigned char __ftl_to_fp4(double v, cudaRoundMode mode = cudaRoundNearest) {
  if (v != v) return 7;
  const bool s = __builtin_bit_cast(unsigned long long, v) >> 63;
  const double a = s ? -v : v, from = a < 2.0 ? 0.0 : a < 4.0 ? 2.0 : 4.0;
  const double q = a < 2.0 ? a * 2.0 : a < 4.0 ? a : a * 0.5;
  const bool towards_zero = mode == cudaRoundZero || (mode == cudaRoundPosInf) == s;
  const double r = from + (mode == cudaRoundNearest ? rint(q) : towards_zero ? floor(q) : ceil(q));
  return (unsigned char)((r > 7.0 ? 7u : (unsigned)r) | (s ? 8u : 0u));
}
__ftl_hd float __ftl_from_fp4(unsigned b) {
  const unsigned e = b >> 1 & 3u, m = b & 1u;
  const float f = e ? (float)((2u + m) << (e - 1)) * 0.5f : 0.5f * (float)m;
  return b & 8u ? -f : f;
}
__ftl_hd unsigned char __ftl_pack4(unsigned a, unsigned b) { return (unsigned char)(a | b << 4); }
__ftl_hd __nv_fp4_storage_t __nv_cvt_float_to_fp4(float v, __nv_fp4_interpretation_t, cudaRoundMode m) {
  return __ftl_to_fp4(v, m);
}
__ftl_hd __nv_fp4_storage_t __nv_cvt_double_to_fp4(double v, __nv_fp4_interpretation_t, cudaRoundMode m) {
  return __ftl_to_fp4(v, m);
}
__ftl_hd __nv_fp4_storage_t __nv_cvt_halfraw_to_fp4(__half_raw v, __nv_fp4_interpretation_t, cudaRoundMode m) {
  return __ftl_to_fp4(__ftl_h2f(v.x), m);
}
__ftl_hd __nv_fp4_storage_t __nv_cvt_bfloat16raw_to_fp4(__nv_bfloat16_raw v, __nv_fp4_interpretation_t,
                                                        cudaRoundMode m) {
  return __ftl_to_fp4(__ftl_b2f(v.x), m);
}
__ftl_hd __nv_fp4x2_storage_t __nv_cvt_float2_to_fp4x2(float2 v, __nv_fp4_interpretation_t, cudaRoundMode m) {
  return __ftl_pack4(__ftl_to_fp4(v.x, m), __ftl_to_fp4(v.y, m));
}
__ftl_hd __nv_fp4x2_storage_t __nv_cvt_double2_to_fp4x2(double2 v, __nv_fp4_interpretation_t, cudaRoundMode m) {
  return __ftl_pack4(__ftl_to_fp4(v.x, m), __ftl_to_fp4(v.y, m));
}
__ftl_hd __nv_fp4x2_storage_t __nv_cvt_halfraw2_to_fp4x2(__half2_raw v, __nv_fp4_interpretation_t, cudaRoundMode m) {
  return __ftl_pack4(__ftl_to_fp4(__ftl_h2f(v.x), m), __ftl_to_fp4(__ftl_h2f(v.y), m));
}
__ftl_hd __nv_fp4x2_storage_t __nv_cvt_bfloat16raw2_to_fp4x2(__nv_bfloat162_raw v, __nv_fp4_interpretation_t,
                                                             cudaRoundMode m) {
  return __ftl_pack4(__ftl_to_fp4(__ftl_b2f(v.x), m), __ftl_to_fp4(__ftl_b2f(v.y), m));
}
__ftl_hd __half_raw __nv_cvt_fp4_to_halfraw(__nv_fp4_storage_t v, __nv_fp4_interpretation_t) {
  return {__ftl_f2h(__ftl_from_fp4(v))};
}
__ftl_hd __half2_raw __nv_cvt_fp4x2_to_halfraw2(__nv_fp4x2_storage_t v, __nv_fp4_interpretation_t) {
  return {__ftl_f2h(__ftl_from_fp4(v & 15u)), __ftl_f2h(__ftl_from_fp4(v >> 4))};
}

#define __FTL_HDM __host__ __device__
struct __nv_fp4_e2m1 {
  __nv_fp4_storage_t __x;
  __nv_fp4_e2m1() = default;
  template <class T> requires(__is_arithmetic(T))
  __FTL_HDM explicit __nv_fp4_e2m1(T v) : __x(__ftl_to_fp4((double)v)) {}
  __FTL_HDM explicit __nv_fp4_e2m1(__half v) : __x(__ftl_to_fp4(__half2float(v))) {}
  __FTL_HDM explicit __nv_fp4_e2m1(__nv_bfloat16 v) : __x(__ftl_to_fp4(__bfloat162float(v))) {}
  __FTL_HDM explicit operator float() const { return __ftl_from_fp4(__x); }
  __FTL_HDM explicit operator double() const { return __ftl_from_fp4(__x); }
  __FTL_HDM explicit operator __half() const { return __half(__ftl_from_fp4(__x)); }
  __FTL_HDM explicit operator __nv_bfloat16() const { return __nv_bfloat16(__ftl_from_fp4(__x)); }
  __FTL_HDM explicit operator bool() const { return (__x & 7) != 0; }
  template <class T> requires(__is_integral(T) && !__is_same(T, bool))
  __FTL_HDM explicit operator T() const { return __ftl_f2int<T>(__ftl_from_fp4(__x)); }
};
struct __nv_fp4x2_e2m1 {
  __nv_fp4x2_storage_t __x;
  __nv_fp4x2_e2m1() = default;
  __FTL_HDM explicit __nv_fp4x2_e2m1(float2 v) : __x(__ftl_pack4(__ftl_to_fp4(v.x), __ftl_to_fp4(v.y))) {}
  __FTL_HDM explicit __nv_fp4x2_e2m1(double2 v) : __x(__ftl_pack4(__ftl_to_fp4(v.x), __ftl_to_fp4(v.y))) {}
  __FTL_HDM explicit __nv_fp4x2_e2m1(__half2 v) : __x(__nv_cvt_halfraw2_to_fp4x2(v, __NV_E2M1, cudaRoundNearest)) {}
  __FTL_HDM explicit __nv_fp4x2_e2m1(__nv_bfloat162 v)
      : __x(__nv_cvt_bfloat16raw2_to_fp4x2(v, __NV_E2M1, cudaRoundNearest)) {}
  __FTL_HDM explicit operator float2() const { return {__ftl_from_fp4(__x & 15u), __ftl_from_fp4(__x >> 4)}; }
  __FTL_HDM explicit operator __half2() const {
    return {__half(__ftl_from_fp4(__x & 15u)), __half(__ftl_from_fp4(__x >> 4))};
  }
  __FTL_HDM explicit operator __nv_bfloat162() const {
    return {__nv_bfloat16(__ftl_from_fp4(__x & 15u)), __nv_bfloat16(__ftl_from_fp4(__x >> 4))};
  }
};
struct __attribute__((aligned(2))) __nv_fp4x4_e2m1 {
  __nv_fp4x4_storage_t __x;
  __nv_fp4x4_e2m1() = default;
  __FTL_HDM explicit __nv_fp4x4_e2m1(float4 v)
      : __x((unsigned short)(__nv_fp4x2_e2m1(float2{v.x, v.y}).__x | __nv_fp4x2_e2m1(float2{v.z, v.w}).__x << 8)) {}
  __FTL_HDM explicit __nv_fp4x4_e2m1(double4 v)
      : __x((unsigned short)(__nv_fp4x2_e2m1(double2{v.x, v.y}).__x | __nv_fp4x2_e2m1(double2{v.z, v.w}).__x << 8)) {}
  __FTL_HDM __nv_fp4x4_e2m1(__half2 a, __half2 b)
      : __x((unsigned short)(__nv_fp4x2_e2m1(a).__x | __nv_fp4x2_e2m1(b).__x << 8)) {}
  __FTL_HDM __nv_fp4x4_e2m1(__nv_bfloat162 a, __nv_bfloat162 b)
      : __x((unsigned short)(__nv_fp4x2_e2m1(a).__x | __nv_fp4x2_e2m1(b).__x << 8)) {}
  __FTL_HDM explicit operator float4() const {
    return {__ftl_from_fp4(__x & 15u), __ftl_from_fp4(__x >> 4 & 15u), __ftl_from_fp4(__x >> 8 & 15u),
            __ftl_from_fp4(__x >> 12)};
  }
};
#undef __FTL_HDM
