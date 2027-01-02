// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include <limits.h>
#include "device_functions.h"

#pragma push_macro("min")
#pragma push_macro("max")
#pragma push_macro("abs")
#undef min
#undef max
#undef abs

#define __FTL_MM(R, A, B) \
  __ftl_hd constexpr R min(A a, B b) { return (R)a < (R)b ? (R)a : (R)b; } \
  __ftl_hd constexpr R max(A a, B b) { return (R)a > (R)b ? (R)a : (R)b; }
__FTL_MM(int, int, int)
__FTL_MM(unsigned, unsigned, unsigned)
__FTL_MM(unsigned, int, unsigned)
__FTL_MM(unsigned, unsigned, int)
__FTL_MM(long, long, long)
__FTL_MM(unsigned long, unsigned long, unsigned long)
__FTL_MM(unsigned long, long, unsigned long)
__FTL_MM(unsigned long, unsigned long, long)
__FTL_MM(long long, long long, long long)
__FTL_MM(unsigned long long, unsigned long long, unsigned long long)
__FTL_MM(unsigned long long, long long, unsigned long long)
__FTL_MM(unsigned long long, unsigned long long, long long)
#undef __FTL_MM
__ftl_hd float min(float a, float b) { return fminf(a, b); }
__ftl_hd float max(float a, float b) { return fmaxf(a, b); }
__ftl_hd double min(double a, double b) { return fmin(a, b); }
__ftl_hd double max(double a, double b) { return fmax(a, b); }
__ftl_hd double min(float a, double b) { return fmin((double)a, b); }
__ftl_hd double max(float a, double b) { return fmax((double)a, b); }
__ftl_hd double min(double a, float b) { return fmin(a, (double)b); }
__ftl_hd double max(double a, float b) { return fmax(a, (double)b); }
__ftl_hd int abs(int a) { return a < 0 ? -a : a; }
__ftl_hd long abs(long a) { return a < 0 ? -a : a; }
__ftl_hd long long abs(long long a) { return a < 0 ? -a : a; }
__ftl_hd float abs(float a) { return __builtin_fabsf(a); }
__ftl_hd double abs(double a) { return __builtin_fabs(a); }
__ftl_hd unsigned umin(unsigned a, unsigned b) { return a < b ? a : b; }
__ftl_hd unsigned umax(unsigned a, unsigned b) { return a > b ? a : b; }
__ftl_hd long long llmin(long long a, long long b) { return a < b ? a : b; }
__ftl_hd long long llmax(long long a, long long b) { return a > b ? a : b; }
__ftl_hd unsigned long long ullmin(unsigned long long a, unsigned long long b) { return a < b ? a : b; }
__ftl_hd unsigned long long ullmax(unsigned long long a, unsigned long long b) { return a > b ? a : b; }

#ifdef __CUDA_ARCH__
__ftl_d float rsqrtf(float x) { return __ftl_rsqrt_f32(x); }
__ftl_d double rsqrt(double x) { return __ftl_rsqrt_f64(x); }
#else
__ftl_hd float rsqrtf(float x) { return 1.0f / sqrtf(x); }
__ftl_hd double rsqrt(double x) { return 1.0 / sqrt(x); }
#endif
__ftl_hd float rsqrt(float x) { return rsqrtf(x); }

static inline __host__ __device__ double __ftl_sincospi(double x, int cosine) {
  double q = rint(2.0 * x);
  if (!(fabs(x) < 4503599627370496.0)) {
    if (!(fabs(x) <= 1.7976931348623157e308)) return x - x;
    if (!cosine) return copysign(0.0, x);
    return fabs(x) < 9007199254740992.0 && ((long long)x & 1) ? -1.0 : 1.0;
  }
  double r = (x - 0.5 * q) * 3.14159265358979323846;
  int n = (int)((long long)q & 3) + (cosine ? 1 : 0);
  double v = (n & 1) ? cos(r) : sin(r);
  if (n & 2) v = -v;
  if (v == 0) return cosine ? 0.0 : copysign(0.0, x);
  return v;
}
#ifdef __CUDA_ARCH__
extern "C" __device__ double __ftl_dev_sinpi(double x);
__ftl_hd double sinpi(double x) { return __ftl_dev_sinpi(x); }
#else
static inline __host__ __device__ double sinpi(double x) { return __ftl_sincospi(x, 0); }
#endif
#ifdef __CUDA_ARCH__
extern "C" __device__ double __ftl_dev_cospi(double x);
__ftl_hd double cospi(double x) { return __ftl_dev_cospi(x); }
#else
static inline __host__ __device__ double cospi(double x) { return __ftl_sincospi(x, 1); }
#endif
static inline __host__ __device__ void sincospi(double x, double* s, double* c) { *s = sinpi(x), *c = cospi(x); }
static inline __host__ __device__ float __ftl_sincospif(float x, int cosine) {
  if (!(fabsf(x) < 16777216.0f)) {
    if (!(fabsf(x) <= 3.402823466e38f)) return x - x;
    return cosine ? 1.0f : copysignf(0.0f, x);
  }
  float q = rintf(2.0f * x);
  float r = fmaf(q, -0.5f, x), z = r * r;
  int n = (int)q + (cosine ? 1 : 0);
  float v;
  if (n & 1) {
    v = fmaf(z, 0.2313785f, -1.3352624f);
    v = fmaf(v, z, 4.0587120f);
    v = fmaf(v, z, -4.9348022f);
    v = fmaf(v, z, 1.0f);
  } else {
    float p = fmaf(z, 0.0821458866f, -0.599264529f);
    p = fmaf(p, z, 2.55016404f);
    p = fmaf(p, z, -5.16771278f);
    v = fmaf(p * z, r, fmaf(r, -8.74227766e-8f, r * 3.14159274f));
  }
  if (n & 2) v = -v;
  if (v == 0) return cosine ? 0.0f : copysignf(0.0f, x);
  return v;
}
#ifdef __CUDA_ARCH__
extern "C" __device__ float __ftl_dev_sinpif(float x);
extern "C" __device__ float __ftl_dev_cospif(float x);
extern "C" __device__ void __ftl_dev_sincospif(float x, float* s, float* c);
__ftl_hd float sinpif(float x) { return __ftl_dev_sinpif(x); }
__ftl_hd float cospif(float x) { return __ftl_dev_cospif(x); }
__ftl_hd void sincospif(float x, float* s, float* c) { __ftl_dev_sincospif(x, s, c); }
#else
static inline __host__ __device__ float sinpif(float x) { return __ftl_sincospif(x, 0); }
static inline __host__ __device__ float cospif(float x) { return __ftl_sincospif(x, 1); }
static inline __host__ __device__ void sincospif(float x, float* s, float* c) { *s = sinpif(x), *c = cospif(x); }
#endif
__ftl_hd float sinpi(float x) { return sinpif(x); }
__ftl_hd float cospi(float x) { return cospif(x); }
__ftl_hd void sincospi(float x, float* s, float* c) { sincospif(x, s, c); }
__ftl_hd void sincos(float x, float* s, float* c) { sincosf(x, s, c); }
extern "C" double exp10(double);
__ftl_hd float exp10(float x) { return exp10f(x); }

#ifdef __CUDA_ARCH__
extern "C" __device__ float __ftl_dev_rcbrtf(float x);
__ftl_hd float rcbrtf(float x) { return __ftl_dev_rcbrtf(x); }
#else
__ftl_hd float rcbrtf(float x) { return 1.0f / cbrtf(x); }
#endif
#ifdef __CUDA_ARCH__
extern "C" __device__ double __ftl_dev_rcbrt(double x);
__ftl_hd double rcbrt(double x) { return __ftl_dev_rcbrt(x); }
#else
__ftl_hd double rcbrt(double x) { return 1.0 / cbrt(x); }
#endif
__ftl_hd float rcbrt(float x) { return rcbrtf(x); }
#ifdef __CUDA_ARCH__
extern "C" __device__ float __ftl_dev_norm3df(float a, float b, float c);
__ftl_hd float norm3df(float a, float b, float c) { return __ftl_dev_norm3df(a, b, c); }
#else
__ftl_hd float norm3df(float a, float b, float c) { return (float)sqrt((double)a * a + (double)b * b + (double)c * c); }
#endif
#ifdef __CUDA_ARCH__
extern "C" __device__ float __ftl_dev_norm4df(float a, float b, float c, float d);
__ftl_hd float norm4df(float a, float b, float c, float d) { return __ftl_dev_norm4df(a, b, c, d); }
#else
__ftl_hd float norm4df(float a, float b, float c, float d) {
  return (float)sqrt((double)a * a + (double)b * b + (double)c * c + (double)d * d);
}
#endif
#ifdef __CUDA_ARCH__
extern "C" __device__ float __ftl_dev_rnorm3df(float a, float b, float c);
__ftl_hd float rnorm3df(float a, float b, float c) { return __ftl_dev_rnorm3df(a, b, c); }
#else
__ftl_hd float rnorm3df(float a, float b, float c) {
  return (float)(1.0 / sqrt((double)a * a + (double)b * b + (double)c * c));
}
#endif
#ifdef __CUDA_ARCH__
extern "C" __device__ float __ftl_dev_rnorm4df(float a, float b, float c, float d);
__ftl_hd float rnorm4df(float a, float b, float c, float d) { return __ftl_dev_rnorm4df(a, b, c, d); }
#else
__ftl_hd float rnorm4df(float a, float b, float c, float d) {
  return (float)(1.0 / sqrt((double)a * a + (double)b * b + (double)c * c + (double)d * d));
}
#endif
__ftl_hd double norm3d(double a, double b, double c) { return hypot(hypot(a, b), c); }
__ftl_hd double norm4d(double a, double b, double c, double d) { return hypot(hypot(a, b), hypot(c, d)); }
__ftl_hd double rnorm3d(double a, double b, double c) {
  const double r = 1.0 / norm3d(a, b, c);
  return r == 0.0 ? 0.25 / norm3d(0.25 * a, 0.25 * b, 0.25 * c) : r;
}
__ftl_hd double rnorm4d(double a, double b, double c, double d) {
  const double r = 1.0 / norm4d(a, b, c, d);
  return r == 0.0 ? 0.25 / norm4d(0.25 * a, 0.25 * b, 0.25 * c, 0.25 * d) : r;
}
#ifdef __CUDA_ARCH__
extern "C" __device__ float __ftl_dev_rhypotf(float a, float b);
__ftl_hd float rhypotf(float a, float b) { return __ftl_dev_rhypotf(a, b); }
#else
__ftl_hd float rhypotf(float a, float b) { return (float)(1.0 / sqrt((double)a * a + (double)b * b)); }
#endif
__ftl_hd double rhypot(double a, double b) {
  const double r = 1.0 / hypot(a, b);
  return r == 0.0 ? 0.25 / hypot(0.25 * a, 0.25 * b) : r;
}
__ftl_hd float rhypot(float a, float b) { return rhypotf(a, b); }
static inline __host__ __device__ double __ftl_norm(int dim, const double* p, double scale) {
  double s = 0;
  for (int i = 0; i < dim; ++i) s = hypot(s, scale * p[i]);
  return s;
}
static inline __host__ __device__ double __ftl_norm(int dim, const float* p) {
  double s = 0;
  float most = 0;
  for (int i = 0; i < dim; ++i) s += (double)p[i] * p[i], most = fmaxf(most, fabsf(p[i]));
  return most == HUGE_VALF ? HUGE_VAL : sqrt(s);
}
static inline __host__ __device__ double norm(int dim, const double* p) { return __ftl_norm(dim, p, 1.0); }
static inline __host__ __device__ float normf(int dim, const float* p) { return (float)__ftl_norm(dim, p); }
static inline __host__ __device__ double rnorm(int dim, const double* p) {
  const double r = 1.0 / norm(dim, p);
  return r == 0.0 ? 0x1p-40 / __ftl_norm(dim, p, 0x1p-40) : r;
}
static inline __host__ __device__ float rnormf(int dim, const float* p) { return (float)(1.0 / __ftl_norm(dim, p)); }

#ifdef __CUDA_ARCH__
extern "C" __device__ double __ftl_dev_normcdf(double x);
extern "C" __device__ float __ftl_dev_normcdff(float x);
__ftl_hd double normcdf(double x) { return __ftl_dev_normcdf(x); }
__ftl_hd float normcdff(float x) { return __ftl_dev_normcdff(x); }
#else
__ftl_hd double normcdf(double x) { return 0.5 * erfc(-x * 0.70710678118654752440); }
__ftl_hd float normcdff(float x) { return (float)(0.5 * erfc(-(double)x * 0.70710678118654752440)); }
#endif
__ftl_hd float normcdf(float x) { return normcdff(x); }
#ifdef __CUDA_ARCH__
extern "C" __device__ double __ftl_dev_normcdfinv(double x);
__ftl_hd double normcdfinv(double x) { return __ftl_dev_normcdfinv(x); }
#else
static inline __host__ __device__ double normcdfinv(double p) {
  if (!(p > 0.0 && p < 1.0)) return p == 0.0 ? -HUGE_VAL : p == 1.0 ? HUGE_VAL : NAN;
  double t = sqrt(-2.0 * log(p < 0.5 ? p : 1.0 - p));
  double x = t - (2.515517 + t * (0.802853 + t * 0.010328)) / (1.0 + t * (1.432788 + t * (0.189269 + t * 0.001308)));
  if (p < 0.5) x = -x;
  for (int i = 0; i < 3; ++i) {
    double e = (x < 0 ? normcdf(x) - p : (1.0 - p) - normcdf(-x)) * 2.50662827463100050242 * exp(0.5 * x * x);
    x -= e / (1.0 + 0.5 * x * e);
  }
  return x;
}
#endif
#ifdef __CUDA_ARCH__
extern "C" __device__ float __ftl_dev_normcdfinvf(float p);
__ftl_hd float normcdfinvf(float p) { return __ftl_dev_normcdfinvf(p); }
#else
__ftl_hd float normcdfinvf(float p) { return (float)normcdfinv((double)p); }
#endif
__ftl_hd float normcdfinv(float p) { return normcdfinvf(p); }
#ifdef __CUDA_ARCH__
extern "C" __device__ double __ftl_dev_erfcinv(double x);
__ftl_hd double erfcinv(double x) { return __ftl_dev_erfcinv(x); }
#else
static inline __host__ __device__ double erfcinv(double y) { return -0.70710678118654752440 * normcdfinv(0.5 * y); }
#endif
#ifdef __CUDA_ARCH__
extern "C" __device__ double __ftl_dev_erfinv(double x);
__ftl_hd double erfinv(double x) { return __ftl_dev_erfinv(x); }
#else
static inline __host__ __device__ double erfinv(double y) {
  double a = fabs(y);
  if (!(a < 1.0)) return a == 1.0 ? copysign(HUGE_VAL, y) : NAN;
  if (a < 1e-8) return y * 0.88622692545275801365;
  double x = a < 0.5 ? a * 0.88622692545275801365 : erfcinv(1.0 - a);
  for (int i = 0; i < 4; ++i) {
    double e = (erf(x) - a) * 0.88622692545275801365 * exp(x * x);
    x -= e / (1.0 + x * e);
  }
  return copysign(x, y);
}
#endif
#ifdef __CUDA_ARCH__
extern "C" __device__ float __ftl_dev_erfinvf(float y);
__ftl_hd float erfinvf(float y) { return __ftl_dev_erfinvf(y); }
#else
__ftl_hd float erfinvf(float y) { return (float)erfinv((double)y); }
#endif
#ifdef __CUDA_ARCH__
extern "C" __device__ float __ftl_dev_erfcinvf(float y);
__ftl_hd float erfcinvf(float y) { return __ftl_dev_erfcinvf(y); }
#else
__ftl_hd float erfcinvf(float y) { return (float)erfcinv((double)y); }
#endif
__ftl_hd float erfinv(float y) { return erfinvf(y); }
__ftl_hd float erfcinv(float y) { return erfcinvf(y); }
static inline __host__ __device__ double erfcx(double x) {
  if (x < 5.0) return exp(x * x) * erfc(x);
  double f = 0.0;
  for (int k = 40; k > 0; --k) f = 0.5 * k / (x + f);
  return 0.56418958354775628695 / (x + f);
}
#ifdef __CUDA_ARCH__
extern "C" __device__ float __ftl_dev_erfcxf(float x);
__ftl_hd float erfcxf(float x) { return __ftl_dev_erfcxf(x); }
#else
__ftl_hd float erfcxf(float x) { return (float)erfcx((double)x); }
#endif
__ftl_hd float erfcx(float x) { return erfcxf(x); }
static inline __host__ __device__ double __ftl_bessel_i(int n, double x) {
  double a = fabs(x), s;
  if (!(a < HUGE_VAL)) return n ? x : a;
  if (a < 30.0) {
    double q = 0.25 * a * a, t = n ? 0.5 * a : 1.0;
    s = t;
    for (int k = 1; k < 200; ++k) {
      t *= q / ((double)k * (k + n));
      s += t;
      if (t < s * 1e-17) break;
    }
  } else {
    double t = 1.0, m = 4.0 * n * n;
    s = 1.0;
    for (int k = 1; k < 20; ++k) t *= -(m - (2.0 * k - 1) * (2.0 * k - 1)) / (8.0 * k * a), s += t;
    const double half = exp(0.5 * a);
    s = half * (half * s / sqrt(6.28318530717958647693 * a));
  }
  return n && x < 0 ? -s : s;
}
__ftl_hd double cyl_bessel_i0(double x) { return __ftl_bessel_i(0, x); }
__ftl_hd double cyl_bessel_i1(double x) { return __ftl_bessel_i(1, x); }
__ftl_hd float cyl_bessel_i0f(float x) { return (float)__ftl_bessel_i(0, x); }
__ftl_hd float cyl_bessel_i1f(float x) { return (float)__ftl_bessel_i(1, x); }

__ftl_hd int __isnanf(float x) { return x != x; }
__ftl_hd int __isnan(double x) { return x != x; }
__ftl_hd int __isinff(float x) { return __builtin_fabsf(x) == HUGE_VALF; }
__ftl_hd int __isinf(double x) { return __builtin_fabs(x) == HUGE_VAL; }
__ftl_hd int __finitef(float x) { return __builtin_fabsf(x) <= 3.402823466e38f; }
__ftl_hd int __finite(double x) { return __builtin_fabs(x) <= 1.7976931348623157e308; }
__ftl_hd int __signbitf(float x) { return (int)(__builtin_bit_cast(unsigned, x) >> 31); }
__ftl_hd int __signbit(double x) { return (int)(__builtin_bit_cast(unsigned long long, x) >> 63); }
__ftl_hd int __signbitd(double x) { return (int)(__builtin_bit_cast(unsigned long long, x) >> 63); }

static inline __host__ __device__ void __ftl_bessel_jy(int n, double x, double* j, double* y) {
  const double pi = 3.14159265358979323846;
  if (x >= 25.0) {
    double p = 1.0, q = 0.0, t = 1.0, m = 4.0 * n * n;
    for (int k = 1; k < 24; ++k) {
      const double u = t * (m - (2.0 * k - 1) * (2.0 * k - 1)) / (8.0 * k * x);
      if (fabs(u) < 1e-18 || (k > n && fabs(u) > fabs(t))) break;
      t = u;
      if (k & 1) q += k & 2 ? -t : t;
      else p += k & 2 ? -t : t;
    }
    const double a = sqrt(1.0 / (pi * x)), s = sin(x), c = cos(x);
    const double cs = n ? s - c : s + c, sn = n ? -s - c : s - c;
    *j = a * (p * cs - q * sn), *y = a * (p * sn + q * cs);
    return;
  }
  const int top = 2 * (int)(0.7 * x + 18.0);
  double hi = 0.0, lo = 1e-250, sum = 0.0, s0 = 0.0, s1 = 0.0, j0 = 0.0, j1 = 0.0;
  for (int k = top; k > 0; --k) {
    const int h = k >> 1;
    if (!(k & 1)) sum += lo, s0 += (h & 1 ? -lo : lo) / h;
    else if (h) s1 += (h & 1 ? -lo : lo) * k / ((double)h * (h + 1));
    const double t = 2.0 * k / (x > 1e-300 ? x : 1e-300) * lo - hi;
    if (k == 1) j1 = lo;
    hi = lo, lo = t;
    if (fabs(lo) > 1e200) lo *= 1e-300, hi *= 1e-300, sum *= 1e-300, s0 *= 1e-300, s1 *= 1e-300, j1 *= 1e-300;
  }
  j0 = lo;
  const double f = 1.0 / (j0 + 2.0 * sum), l = log(0.5 * x) + 0.57721566490153286061;
  *j = (n ? j1 : j0) * f;
  *y = n ? 2.0 / pi * ((l - 1.0) * j1 - j0 / x - s1) * f : 2.0 / pi * (l * j0 - 2.0 * s0) * f;
}
#ifdef __CUDA_ARCH__
extern "C" __device__ double __ftl_dev_j0(double x);
extern "C" __device__ float __ftl_dev_j0f(float x);
__ftl_hd double j0(double x) { return __ftl_dev_j0(x); }
extern "C" __device__ double __ftl_dev_j1(double x);
extern "C" __device__ float __ftl_dev_j1f(float x);
__ftl_hd double j1(double x) { return __ftl_dev_j1(x); }
extern "C" __device__ double __ftl_dev_y0(double x);
extern "C" __device__ float __ftl_dev_y0f(float x);
__ftl_hd double y0(double x) { return __ftl_dev_y0(x); }
extern "C" __device__ double __ftl_dev_y1(double x);
extern "C" __device__ float __ftl_dev_y1f(float x);
__ftl_hd double y1(double x) { return __ftl_dev_y1(x); }
#else
static inline __host__ __device__ double j0(double x) {
  double j, y;
  if (x != x || x == 0.0) return x + 1.0;
  if (fabs(x) == HUGE_VAL) return 0.0;
  return __ftl_bessel_jy(0, fabs(x), &j, &y), j;
}
static inline __host__ __device__ double j1(double x) {
  double j, y;
  if (x != x || fabs(x) < 1e-100) return 0.5 * x;
  if (fabs(x) == HUGE_VAL) return 0.0;
  return __ftl_bessel_jy(1, fabs(x), &j, &y), x < 0 ? -j : j;
}
static inline __host__ __device__ double y0(double x) {
  double j, y;
  if (!(x > 0.0)) return x == 0.0 ? -HUGE_VAL : NAN;
  if (x == HUGE_VAL) return 0.0;
  return __ftl_bessel_jy(0, x, &j, &y), y;
}
static inline __host__ __device__ double y1(double x) {
  double j, y;
  if (!(x > 0.0)) return x == 0.0 ? -HUGE_VAL : NAN;
  if (x == HUGE_VAL) return 0.0;
  if (x < 1e-150) return -0.63661977236758134308 / x;
  return __ftl_bessel_jy(1, x, &j, &y), y;
}
#endif
static inline __host__ __device__ double jn(int n, double x) {
#ifdef __CUDA_ARCH__
  if (n < 0) return NAN;
#endif
  if (n < 0) n = -n, x = -x;
  if (n < 2) return n ? j1(x) : j0(x);
  const double a = fabs(x);
  if (x != x || a == 0.0 || a == HUGE_VAL) return x != x ? x : 0.0;
  double lo, hi, r;
  if (a > n) {
    lo = j0(a), hi = j1(a);
    for (int k = 1; k < n; ++k) r = 2.0 * k / a * hi - lo, lo = hi, hi = r;
    r = hi;
  } else {
    double sum = 0.0;
    hi = 0.0, lo = 1e-250, r = 0.0;
    for (int k = 2 * ((n + (int)sqrt(60.0 * n)) / 2 + 10); k > 0; --k) {
      const double t = 2.0 * k / a * lo - hi;
      if (!(k & 1)) sum += lo;
      if (k == n) r = lo;
      hi = lo, lo = t;
      if (fabs(lo) > 1e200) lo *= 1e-300, hi *= 1e-300, sum *= 1e-300, r *= 1e-300;
    }
    r /= lo + 2.0 * sum;
  }
  return x < 0 && (n & 1) ? -r : r;
}
static inline __host__ __device__ double yn(int n, double x) {
#ifdef __CUDA_ARCH__
  if (n < 0) return NAN;
#endif
  const bool odd = n < 0 && (n & 1);
  if (n < 0) n = -n;
  double lo = y0(x), hi = n ? y1(x) : lo;
  for (int k = 1; k < n && hi > -HUGE_VAL; ++k) {
    const double t = 2.0 * k / x * hi - lo;
    lo = hi, hi = t;
  }
  return odd ? -hi : hi;
}
#ifdef __CUDA_ARCH__
__ftl_hd float j0f(float x) { return __ftl_dev_j0f(x); }
__ftl_hd float j1f(float x) { return __ftl_dev_j1f(x); }
__ftl_hd float y0f(float x) { return __ftl_dev_y0f(x); }
__ftl_hd float y1f(float x) { return __ftl_dev_y1f(x); }
#else
__ftl_hd float j0f(float x) { return (float)j0((double)x); }
__ftl_hd float j1f(float x) { return (float)j1((double)x); }
__ftl_hd float y0f(float x) { return (float)y0((double)x); }
__ftl_hd float y1f(float x) { return (float)y1((double)x); }
#endif
__ftl_hd float jnf(int n, float x) { return (float)jn(n, (double)x); }
__ftl_hd float ynf(int n, float x) { return (float)yn(n, (double)x); }
__ftl_hd float fdividef(float a, float b) { return a / b; }

#pragma pop_macro("min")
#pragma pop_macro("max")
#pragma pop_macro("abs")

#ifdef __CUDA_ARCH__
#include "device_math.h"
#endif
