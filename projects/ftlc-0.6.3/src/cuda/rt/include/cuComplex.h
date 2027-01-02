// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#define CU_COMPLEX_H_
#include <math.h>
#include "vector_functions.h"

typedef float2 cuFloatComplex;
typedef double2 cuDoubleComplex;
typedef cuFloatComplex cuComplex;

#ifdef __cplusplus
#define __FTL_CV(C, X, Y) return C{X, Y}
#else
#define __FTL_CV(C, X, Y) do { C r_; r_.x = X, r_.y = Y; return r_; } while (0)
#endif
#define __FTL_CPLX(C, R, S, FABS, SQRT) \
  __ftl_hd R cuCreal##S(C a) { return a.x; } \
  __ftl_hd R cuCimag##S(C a) { return a.y; } \
  __ftl_hd C cuConj##S(C a) { __FTL_CV(C, a.x, -a.y); } \
  __ftl_hd C cuCadd##S(C a, C b) { __FTL_CV(C, a.x + b.x, a.y + b.y); } \
  __ftl_hd C cuCsub##S(C a, C b) { __FTL_CV(C, a.x - b.x, a.y - b.y); } \
  __ftl_hd C cuCmul##S(C a, C b) { __FTL_CV(C, a.x * b.x - a.y * b.y, a.x * b.y + a.y * b.x); } \
  __ftl_hd C cuCdiv##S(C a, C b) { \
    \
    R k = (R)1 / (FABS(b.x) + FABS(b.y)); \
    R ar = a.x * k, ai = a.y * k, br = b.x * k, bi = b.y * k; \
    R n = (R)1 / (br * br + bi * bi); \
    __FTL_CV(C, (ar * br + ai * bi) * n, (ai * br - ar * bi) * n); \
  } \
  __ftl_hd R cuCabs##S(C z) { \
    R a = FABS(z.x), b = FABS(z.y); \
    R hi = a > b ? a : b, lo = a > b ? b : a; \
    if (hi == (R)0 || !(hi <= (R)3.402823466e38)) return hi + lo; \
    R t = lo / hi; \
    return hi * SQRT((R)1 + t * t); \
  } \
  __ftl_hd C cuCfma##S(C a, C b, C c) { return cuCadd##S(cuCmul##S(a, b), c); }
__FTL_CPLX(cuFloatComplex, float, f, fabsf, sqrtf)
#undef __FTL_CPLX
__ftl_hd cuFloatComplex make_cuFloatComplex(float r, float i) { __FTL_CV(cuFloatComplex, r, i); }
__ftl_hd cuComplex make_cuComplex(float r, float i) { __FTL_CV(cuComplex, r, i); }
__ftl_hd cuDoubleComplex make_cuDoubleComplex(double r, double i) { __FTL_CV(cuDoubleComplex, r, i); }
__ftl_hd cuFloatComplex cuComplexDoubleToFloat(cuDoubleComplex c) { __FTL_CV(cuFloatComplex, (float)c.x, (float)c.y); }
__ftl_hd cuDoubleComplex cuComplexFloatToDouble(cuFloatComplex c) {
  __FTL_CV(cuDoubleComplex, (double)c.x, (double)c.y);
}
__ftl_hd double cuCreal(cuDoubleComplex a) { return a.x; }
__ftl_hd double cuCimag(cuDoubleComplex a) { return a.y; }
__ftl_hd cuDoubleComplex cuConj(cuDoubleComplex a) { __FTL_CV(cuDoubleComplex, a.x, -a.y); }
__ftl_hd cuDoubleComplex cuCadd(cuDoubleComplex a, cuDoubleComplex b) {
  __FTL_CV(cuDoubleComplex, a.x + b.x, a.y + b.y);
}
__ftl_hd cuDoubleComplex cuCsub(cuDoubleComplex a, cuDoubleComplex b) {
  __FTL_CV(cuDoubleComplex, a.x - b.x, a.y - b.y);
}
__ftl_hd cuDoubleComplex cuCmul(cuDoubleComplex a, cuDoubleComplex b) {
  __FTL_CV(cuDoubleComplex, a.x * b.x - a.y * b.y, a.x * b.y + a.y * b.x);
}
__ftl_hd cuDoubleComplex cuCfma(cuDoubleComplex a, cuDoubleComplex b, cuDoubleComplex c) {
  return cuCadd(cuCmul(a, b), c);
}
__ftl_hd cuDoubleComplex cuCdiv(cuDoubleComplex a, cuDoubleComplex b) {
  double k = 1.0 / (fabs(b.x) + fabs(b.y));
  double ar = a.x * k, ai = a.y * k, br = b.x * k, bi = b.y * k, n = 1.0 / (br * br + bi * bi);
  __FTL_CV(cuDoubleComplex, (ar * br + ai * bi) * n, (ai * br - ar * bi) * n);
}
__ftl_hd double cuCabs(cuDoubleComplex z) {
  double a = fabs(z.x), b = fabs(z.y), hi = a > b ? a : b, lo = a > b ? b : a;
  if (hi == 0.0 || !(hi <= 1.7976931348623157e308)) return hi + lo;
  double t = lo / hi;
  return hi * sqrt(1.0 + t * t);
}
#undef __FTL_CV
