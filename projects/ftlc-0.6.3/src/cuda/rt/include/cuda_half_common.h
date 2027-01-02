// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#if __CUDA_ARCH__ >= 800
#define __FTL_HM(N) \
  __ftl_hd __FTL_HT __h##N##_nan(__FTL_HT a, __FTL_HT b) { return __FTL_HB(__FTL_HP(N##_nan)(a.__x, b.__x)); } \
  __ftl_hd __FTL_HT2 __h##N##2_nan(__FTL_HT2 a, __FTL_HT2 b) { \
    return __FTL_HU(__FTL_HP(2##N##_nan)(__ftl_pack(a), __ftl_pack(b))); \
  }
__FTL_HM(min) __FTL_HM(max)
#undef __FTL_HM
__ftl_hd __FTL_HT __hfma_relu(__FTL_HT a, __FTL_HT b, __FTL_HT c) {
  return __FTL_HB(__FTL_HP(fma_relu)(a.__x, b.__x, c.__x));
}
__ftl_hd __FTL_HT2 __hfma2_relu(__FTL_HT2 a, __FTL_HT2 b, __FTL_HT2 c) {
  return __FTL_HU(__FTL_HP(2fma_relu)(__ftl_pack(a), __ftl_pack(b), __ftl_pack(c)));
}
#else
__ftl_hd __FTL_HT __hmin_nan(__FTL_HT a, __FTL_HT b) {
  return __ftl_cmp_nan(a, b) ? __FTL_HT(__builtin_nanf("")) : __hmin(a, b);
}
__ftl_hd __FTL_HT __hmax_nan(__FTL_HT a, __FTL_HT b) {
  return __ftl_cmp_nan(a, b) ? __FTL_HT(__builtin_nanf("")) : __hmax(a, b);
}
__ftl_hd __FTL_HT2 __hmin2_nan(__FTL_HT2 a, __FTL_HT2 b) { return {__hmin_nan(a.x, b.x), __hmin_nan(a.y, b.y)}; }
__ftl_hd __FTL_HT2 __hmax2_nan(__FTL_HT2 a, __FTL_HT2 b) { return {__hmax_nan(a.x, b.x), __hmax_nan(a.y, b.y)}; }
__ftl_hd __FTL_HT __hfma_relu(__FTL_HT a, __FTL_HT b, __FTL_HT c) {
  return __hmax_nan(__hfma(a, b, c), __FTL_HT(0.0f));
}
__ftl_hd __FTL_HT2 __hfma2_relu(__FTL_HT2 a, __FTL_HT2 b, __FTL_HT2 c) {
  return {__hfma_relu(a.x, b.x, c.x), __hfma_relu(a.y, b.y, c.y)};
}
#endif
#define __FTL_HS(N) \
  __ftl_hd __FTL_HT __h##N##_rn(__FTL_HT a, __FTL_HT b) { return __h##N(a, b); } \
  __ftl_hd __FTL_HT2 __h##N##2_rn(__FTL_HT2 a, __FTL_HT2 b) { return __h##N##2(a, b); }
__FTL_HS(add) __FTL_HS(sub) __FTL_HS(mul)
#undef __FTL_HS
#if __FTL_HSAT
#define __FTL_HS(N) \
  __ftl_hd __FTL_HT __h##N##_sat(__FTL_HT a, __FTL_HT b) { return __FTL_HB(__FTL_HP(N##_sat)(a.__x, b.__x)); } \
  __ftl_hd __FTL_HT2 __h##N##2_sat(__FTL_HT2 a, __FTL_HT2 b) { \
    return __FTL_HU(__FTL_HP(2##N##_sat)(__ftl_pack(a), __ftl_pack(b))); \
  }
__ftl_hd __FTL_HT __hfma_sat(__FTL_HT a, __FTL_HT b, __FTL_HT c) {
  return __FTL_HB(__FTL_HP(fma_sat)(a.__x, b.__x, c.__x));
}
__ftl_hd __FTL_HT2 __hfma2_sat(__FTL_HT2 a, __FTL_HT2 b, __FTL_HT2 c) {
  return __FTL_HU(__FTL_HP(2fma_sat)(__ftl_pack(a), __ftl_pack(b), __ftl_pack(c)));
}
#else
__ftl_hd __FTL_HT __ftl_hsat(__FTL_HT a) { return __hmin(__hmax(a, __FTL_HT(0.0f)), __FTL_HT(1.0f)); }
__ftl_hd __FTL_HT2 __ftl_hsat(__FTL_HT2 a) { return __hmin2(__hmax2(a, __FTL_HT2(0.0f)), __FTL_HT2(1.0f)); }
#define __FTL_HS(N) \
  __ftl_hd __FTL_HT __h##N##_sat(__FTL_HT a, __FTL_HT b) { return __ftl_hsat(__h##N(a, b)); } \
  __ftl_hd __FTL_HT2 __h##N##2_sat(__FTL_HT2 a, __FTL_HT2 b) { return __ftl_hsat(__h##N##2(a, b)); }
__ftl_hd __FTL_HT __hfma_sat(__FTL_HT a, __FTL_HT b, __FTL_HT c) { return __ftl_hsat(__hfma(a, b, c)); }
__ftl_hd __FTL_HT2 __hfma2_sat(__FTL_HT2 a, __FTL_HT2 b, __FTL_HT2 c) { return __ftl_hsat(__hfma2(a, b, c)); }
#endif
__FTL_HS(add) __FTL_HS(sub) __FTL_HS(mul)
#undef __FTL_HS
#if __CUDA_ARCH__ >= 800
__ftl_hd __FTL_HT2 __hcmadd(__FTL_HT2 a, __FTL_HT2 b, __FTL_HT2 c) {
  return __FTL_HU(__FTL_HP(2cmadd)(__ftl_pack(a), __ftl_pack(b), __ftl_pack(c)));
}
#else
__ftl_hd __FTL_HT2 __hcmadd(__FTL_HT2 a, __FTL_HT2 b, __FTL_HT2 c) {
  return {__hfma(__hneg(a.y), b.y, __hfma(a.x, b.x, c.x)), __hfma(a.y, b.x, __hfma(a.x, b.y, c.y))};
}
#endif
__ftl_hd __FTL_HT2 __h2div(__FTL_HT2 a, __FTL_HT2 b) { return __hdiv2(a, b); }
#ifndef __FTL_HALF_TO_INT
#define __FTL_HALF_TO_INT
__ftl_hd long long __ftl_h_to(float v, double low, double high) {
  return v != v ? 0 : v < low ? (long long)low : v > high ? (long long)high : (long long)v;
}
__ftl_hd unsigned long long __ftl_h_ull(float v) {
  return v != v ? 1ull << 63 : v <= 0.0f ? 0ull : v >= 0x1p64f ? ~0ull : (unsigned long long)v;
}
__ftl_hd long long __ftl_h_ll(float v) {
  if (v >= 0x1p63f) return 0x7fffffffffffffffll;
  return v >= -0x1p63f ? (long long)v : -0x7fffffffffffffffll - 1;
}
#endif
