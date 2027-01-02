// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <math.h>

#define __FTL_MP(R, NAME, ARGS, TEXT) \
  extern "C" __device__ R __ftl_m_##NAME ARGS __asm__("ptx:" TEXT) __attribute__((const));
__FTL_MP(float, fma, (float a, float b, float c), "fma.rn%{z}.f32 %0, %1, %2, %3;")
__FTL_MP(float, abs, (float a), "abs%{z}.f32 %0, %1;")
__FTL_MP(float, min, (float a, float b), "min%{z}.f32 %0, %1, %2;")
__FTL_MP(float, max, (float a, float b), "max%{z}.f32 %0, %1, %2;")
__FTL_MP(float, copysign, (float sign, float a), "copysign.f32 %0, %1, %2;")
__FTL_MP(float, rint, (float a), "cvt.rni%{z}.f32.f32 %0, %1;")
__FTL_MP(float, trunc, (float a), "cvt.rzi%{z}.f32.f32 %0, %1;")
__FTL_MP(float, rcp, (float a), "rcp.approx.ftz.f32 %0, %1;")
__FTL_MP(float, ex2, (float a), "ex2.approx.ftz.f32 %0, %1;")
__FTL_MP(float, rsq, (float a), "rsqrt.approx.ftz.f32 %0, %1;")
__FTL_MP(float, lg2, (float a), "lg2.approx.ftz.f32 %0, %1;")
__FTL_MP(float, fmadown, (float a, float b, float c), "fma.rm.f32 %0, %1, %2, %3;")
__FTL_MP(float, fmasat, (float a, float b, float c), "fma.rn.sat.f32 %0, %1, %2, %3;")
__FTL_MP(float, adddown, (float a, float b), "add.rm.f32 %0, %1, %2;")
__FTL_MP(float, fsin, (float a), "sin.approx.ftz.f32 %0, %1;")
__FTL_MP(float, fcos, (float a), "cos.approx.ftz.f32 %0, %1;")
__FTL_MP(float, fex2, (float a), "ex2.approx.ftz.f32 %0, %1;")
__FTL_MP(float, flg2, (float a), "lg2.approx.ftz.f32 %0, %1;")
__FTL_MP(float, ftanh, (float a), "tanh.approx.f32 %0, %1;")
__FTL_MP(float, fdiv, (float a, float b), "div.full.ftz.f32 %0, %1, %2;")
__FTL_MP(float, lt, (float a, float b, float x, float y),
         "{ .reg .pred p; setp.lt%{z}.f32 p, %1, %2; selp.f32 %0, %3, %4, p; }")
__FTL_MP(float, eq, (float a, float b, float x, float y),
         "{ .reg .pred p; setp.eq%{z}.f32 p, %1, %2; selp.f32 %0, %3, %4, p; }")
__FTL_MP(float, nan, (float a, float x, float y), "{ .reg .pred p; setp.nan.f32 p, %1, %1; selp.f32 %0, %2, %3, p; }")
__FTL_MP(float, sel, (int i, float x, float y), "{ .reg .pred p; setp.ne.b32 p, %1, 0; selp.f32 %0, %2, %3, p; }")
__FTL_MP(unsigned, mulhi, (unsigned a, unsigned b), "mul.hi.u32 %0, %1, %2;")
__FTL_MP(unsigned long long, mulhi64, (unsigned long long a, unsigned long long b), "mul.hi.u64 %0, %1, %2;")
__FTL_MP(double, drcp0, (double a), "rcp.approx.ftz.f64 %0, %1;")
__FTL_MP(double, drsq0, (double a), "rsqrt.approx.ftz.f64 %0, %1;")
__FTL_MP(double, dfma, (double a, double b, double c), "fma.rn.f64 %0, %1, %2, %3;")
__FTL_MP(double, dabs, (double a), "abs.f64 %0, %1;")
__FTL_MP(double, dmin, (double a, double b), "min.f64 %0, %1, %2;")
__FTL_MP(double, dmax, (double a, double b), "max.f64 %0, %1, %2;")
__FTL_MP(double, dtrunc, (double a), "cvt.rzi.f64.f64 %0, %1;")
__FTL_MP(double, dcopysign, (double sign, double a), "copysign.f64 %0, %1, %2;")
__FTL_MP(double, dsqrt, (double a), "sqrt.rn.f64 %0, %1;")
__FTL_MP(double, drint, (double a), "cvt.rni.f64.f64 %0, %1;")
__FTL_MP(double, dlt, (double a, double b, double x, double y),
         "{ .reg .pred p; setp.lt.f64 p, %1, %2; selp.f64 %0, %3, %4, p; }")
__FTL_MP(double, deq, (double a, double b, double x, double y),
         "{ .reg .pred p; setp.eq.f64 p, %1, %2; selp.f64 %0, %3, %4, p; }")
__FTL_MP(double, dnan, (double a, double x, double y),
         "{ .reg .pred p; setp.nan.f64 p, %1, %1; selp.f64 %0, %2, %3, p; }")
__FTL_MP(double, dsel, (int i, double x, double y), "{ .reg .pred p; setp.ne.b32 p, %1, 0; selp.f64 %0, %2, %3, p; }")
#undef __FTL_MP

#pragma push_macro("P")
#pragma push_macro("F")
#pragma push_macro("D")
#pragma push_macro("Q")
#undef P
#undef F
#undef D
#undef Q
#define __FTL_M static inline __device__ __attribute__((always_inline))
#define __FTL_D extern "C" __device__ inline
#define F __ftl_m_fma
#define P(x, c) p = __ftl_m_fma(p, x, c)
#define D __ftl_m_dfma
#define Q(x, c) p = __ftl_m_dfma(p, x, c)
#define __FTL_INF __builtin_inff()
#define __FTL_INFD __builtin_inf()

__FTL_M float __ftl_m_lg2n(float a) {
  float r = __ftl_m_lg2(__ftl_m_lt(a, 1.17549435e-38f, a * 16777216.0f, a));
  return __ftl_m_lt(a, 1.17549435e-38f, r - 24.0f, r);
}
__FTL_M unsigned __ftl_m_bits(float x) { return __builtin_bit_cast(unsigned, x); }
__FTL_M float __ftl_m_flt(unsigned x) { return __builtin_bit_cast(float, x); }
__FTL_M float __ftl_m_sign(float x, float s) { return __ftl_m_copysign(s, x); }
__FTL_M float __ftl_m_flip(float x, unsigned s) { return __ftl_m_flt(__ftl_m_bits(x) ^ (s & 0x80000000u)); }

__FTL_M float __ftl_m_scale(float p, int n) {
  int h = n >> 1;
  return p * __ftl_m_flt(((unsigned)h << 23) + 0x3f800000u) * __ftl_m_flt(((unsigned)(n - h) << 23) + 0x3f800000u);
}
__FTL_M int __ftl_m_round(float x, float k, float* f) {
  float j = F(x, k, 12582912.0f);
  *f = j - 12582912.0f;
  return (int)(__ftl_m_bits(j) - 0x4b400000u);
}
__FTL_M float __ftl_m_expm1r(float r) {
  float p = 0.000199442889f;
  P(r, 0.00139326812f), P(r, 0.00833320804f), P(r, 0.0416664891f), P(r, 0.166666672f), P(r, 0.5f);
  return F(p * r, r, r);
}
__FTL_M float __ftl_m_expfrac(float x, float k, float kl, float l, float* n) {
  *n = __ftl_m_adddown(__ftl_m_fmadown(x, k, 12582912.0f), -12582912.0f);
  return __ftl_m_ex2(__ftl_m_min(F(x, kl, F(x, k, -*n)) + l, 1.5f));
}
#define __FTL_LOG2E 1.44269502f, 1.92596303e-08f
__FTL_M float __ftl_m_pow2(float p, float n) {
  float r = p * __ftl_m_ex2(__ftl_m_lt(n, -126.0f, n + 24.0f, n));
  return __ftl_m_lt(n, -126.0f, r * 5.96046448e-8f, r);
}
__FTL_M float __ftl_m_expall(float x, float k, float kl, float part, float l) {
  const float j = __ftl_m_fmadown(__ftl_m_fmasat(x, part, 0.498023719f), 253.0f, 12582913.0f);
  const float n = j - 12583039.0f;
  return __ftl_m_ex2(F(x, kl, F(x, k, -n)) + l) * __ftl_m_flt(__ftl_m_bits(j) << 23);
}
__FTL_M float __ftl_m_exp2sum(float h, float l, float k) {
  float n, r = __ftl_m_expfrac(h, __FTL_LOG2E, l * 1.44269502f, &n);
  return __ftl_m_pow2(r, n + k);
}
__FTL_D float __ftl_dev_expf(float x) {
  return __ftl_m_expall(x, __FTL_LOG2E, 0.00570235215f, -0.0f);
}
__FTL_D float __ftl_dev_exp2f(float x) {
  float r = __ftl_m_ex2(__ftl_m_lt(x, -126.0f, x + 24.0f, x));
  return __ftl_m_lt(x, -126.0f, r * 5.96046448e-8f, r);
}
__FTL_D float __ftl_dev_exp10f(float x) {
  return __ftl_m_expall(x, 3.32192802f, 7.05953696e-08f, 0.0131301507f, -0.0f);
}
__FTL_D float __ftl_dev_expm1f(float x) {
  float n;
  int i = __ftl_m_round(x, 1.44269502f, &n);
  float p = __ftl_m_expm1r(F(n, 1.90465421e-9f, F(n, -0.693147182f, x)));
  float s = __ftl_m_flt(((unsigned)i << 23) + 0x3f000000u);
  float r = F(p, s, s - 0.5f);
  r = r + r;
  r = __ftl_m_lt(x, -26.0f, -1.0f, __ftl_m_lt(89.0f, x, __FTL_INF, r));
  return __ftl_m_lt(__ftl_m_abs(x), 2.98023224e-8f, F(x, __ftl_m_abs(x), x), r);
}

__FTL_M float __ftl_m_split(float x, float* e, unsigned least = 0x3f2aaaabu) {
  float k = __ftl_m_lt(x, 1.17549435e-38f, -23.0f, 0.0f);
  unsigned a = __ftl_m_bits(__ftl_m_lt(x, 1.17549435e-38f, x * 8388608.0f, x));
  int i = (int)((a - least) & 0xff800000u);
  *e = F((float)i, 1.1920929e-7f, k);
  return __ftl_m_flt(a - (unsigned)i) - 1.0f;
}
#define __FTL_LOGPOLY(f, p) \
  P(f, 0.139846459f), P(f, -0.121874109f), P(f, 0.140057325f), P(f, -0.166801974f), P(f, 0.200104266f); \
  P(f, -0.249998063f), P(f, 0.333332151f), P(f, -0.5f);
__FTL_M float __ftl_m_logsum(float f, float i, float k) {
  float p = -0.128805578f;
  __FTL_LOGPOLY(f, p)
  return F(i, 8.26295832e-08f, F(p, f * f, f) + k * 0.693147182f);
}
#define __FTL_LOGRARE(NAME, MAIN) \
  extern "C" __device__ __attribute__((noinline)) inline float NAME(float a) { \
    if (a > 0.0f && __ftl_m_bits(a) < 0x00800000u) return MAIN(a * 8388608.0f, -23.0f); \
    return __ftl_m_eq(a, 0.0f, -__FTL_INF, F(a, __FTL_INF, __FTL_INF)); \
  }
__FTL_M int __ftl_m_logusual(float x) { return __builtin_expect(__ftl_m_bits(x) - 0x00800000u < 0x7f000000u, 1); }
__FTL_M float __ftl_m_splitn(float x, float* e) {
  const unsigned a = __ftl_m_bits(x);
  const int i = (int)((a - 0x3f2aaaabu) & 0xff800000u);
  *e = (float)i;
  return __ftl_m_flt(a - (unsigned)i) - 1.0f;
}
__FTL_M float __ftl_m_logn(float x, float k) {
  float e;
  const float f = __ftl_m_splitn(x, &e);
  return __ftl_m_logsum(f, e, k);
}
__FTL_M float __ftl_m_log2n(float x, float k) {
  float e, f = __ftl_m_splitn(x, &e), p = -0.186470076f;
  P(f, 0.202661023f), P(f, -0.17568624f), P(f, 0.201831385f), P(f, -0.240652218f), P(f, 0.288708806f);
  P(f, -0.360671043f), P(f, 0.480896026f), P(f, -0.721347511f), P(f, 2.50100758e-8f);
  return F(e, 1.1920929e-7f, F(f, 1.44269502f, p * f) + k);
}
__FTL_M float __ftl_m_log10n(float x, float k) {
  float e, f = __ftl_m_splitn(x, &e), p = -0.0564004369f;
  P(f, 0.0611393116f), P(f, -0.0528019555f), P(f, 0.0607269667f), P(f, -0.0724533051f), P(f, 0.0869121775f);
  P(f, -0.108572327f), P(f, 0.144764081f), P(f, -0.217147246f), P(f, -8.37199376e-9f);
  return F(e, 3.58855736e-08f, F(f, 0.434294492f, F(p, f, e * -1.70719491e-15f)) + k * 0.30103001f);
}
__FTL_LOGRARE(__ftl_m_lograre, __ftl_m_logn)
__FTL_LOGRARE(__ftl_m_log2rare, __ftl_m_log2n)
__FTL_LOGRARE(__ftl_m_log10rare, __ftl_m_log10n)
#undef __FTL_LOGRARE
__FTL_D float __ftl_dev_logf(float x) { return __ftl_m_logusual(x) ? __ftl_m_logn(x, -0.0f) : __ftl_m_lograre(x); }
__FTL_D float __ftl_dev_log2f(float x) { return __ftl_m_logusual(x) ? __ftl_m_log2n(x, -0.0f) : __ftl_m_log2rare(x); }
__FTL_D float __ftl_dev_log10f(float x) {
  return __ftl_m_logusual(x) ? __ftl_m_log10n(x, -0.0f) : __ftl_m_log10rare(x);
}
__FTL_M float __ftl_m_log1psum(float x, float sum) {
  unsigned e = (__ftl_m_bits(sum) - 0x3f400000u) & 0xff800000u;
  float s = __ftl_m_flt(0x40800000u - e);
  float f = __ftl_m_flt(__ftl_m_bits(x) - e) - F(-0.25f, s, 1.0f), p = -0.0451344103f;
  P(f, 0.104711153f), P(f, -0.131640986f), P(f, 0.144779876f), P(f, -0.166469306f), P(f, 0.199908331f),
      P(f, -0.250001073f), P(f, 0.333334506f), P(f, -0.5f);
  return F((float)(int)(0u - e), -8.26295832e-08f, F(p, f * f, f));
}
__FTL_M float __ftl_m_log1p(float x) { return __ftl_m_log1psum(x, x + 1.0f); }
__FTL_M float __ftl_m_log1prare(float x) { return __ftl_m_eq(x, -1.0f, -__FTL_INF, F(x, __FTL_INF, __FTL_INF)); }
__FTL_D float __ftl_dev_log1pf(float x) {
  const float sum = x + 1.0f;
  if (__builtin_expect(__ftl_m_bits(sum) - 1u < 0x7f7fffffu, 1)) return __ftl_m_log1psum(x, sum);
  return __ftl_m_log1prare(x);
}

__FTL_M float __ftl_m_loghl(float x, float* l) {
  float e, f = __ftl_m_split(x, &e);
  float q = __ftl_m_rcp(f + 2.0f);
  float h = (f + f) * q;
  float hl = F(-h, f, 2.0f * (f - h)) * q;
  float c = h * h, cl = F(h + h, hl, F(h, h, -c));
  float t = c * h, tl = F(cl, h, F(c, hl, F(c, h, -t)));
  float p = 0.000463943492f;
  P(c, 0.00222909148f), P(c, 0.0125000989f), P(c, -2.98126346e-9f);
  float u = 0.0833333358f + p, ul = p - (u - 0.0833333358f);
  float v = t * u, vl = F(tl, u, F(t, ul, F(t, u, -v)));
  float a = e * 0.693145752f;
  float s = a + h, sl = h - (s - a);
  float w = s + v, wl = v - (w - s);
  sl = F(e, 1.42860677e-6f, sl + wl + vl + hl);
  h = w + sl;
  *l = sl - (h - w);
  return h;
}
__FTL_M float __ftl_m_powpos(float a, float y) {
  float e, f = __ftl_m_split(a, &e, 0x3f3504f3u);
  const float q = __ftl_m_rcp(f + 2.0f), h = (f + f) * q, hl = F(-h, f, 2.0f * (f - h)) * q, c = h * h;
  const float t = h * 1.44269502f, tl = F(hl, 1.44269502f, F(h, 1.92596299e-8f, F(h, 1.44269502f, -t)));
  float p = 0.000641019084f;
  P(c, 0.00322098355f), P(c, 0.0180336013f), P(c, 0.120224588f);
  const float s = e + t, l = F(h * c, p, tl) + (t - (s - e)), hi = s + l, lo = l - (hi - s);
  const float x = hi * y, xl = F(lo, y, F(hi, y, -x));
  const float j = __ftl_m_fmadown(__ftl_m_fmasat(x, 0.00395256924f, 0.498023719f), 253.0f, 12582913.0f);
  return __ftl_m_ex2((x - (j - 12583039.0f)) + xl) * __ftl_m_flt(__ftl_m_bits(j) << 23);
}
__FTL_D float __ftl_dev_powbf(float y, float h, float l) {
  const float x = h * y, xl = __ftl_m_lt(__ftl_m_abs(x), 1.0e6f, F(l, y, F(h, y, -x)), 0.0f);
  const float j = __ftl_m_fmadown(__ftl_m_fmasat(x, 0.00395256924f, 0.498023719f), 253.0f, 12582913.0f);
  return __ftl_m_ex2((x - (j - 12583039.0f)) + xl) * __ftl_m_flt(__ftl_m_bits(j) << 23);
}
__FTL_M float __ftl_m_powrare(float x, float y, float r) {
  float a = __ftl_m_abs(x), b = __ftl_m_abs(y), g = y * 0.5f, sum = x + y;
  unsigned odd = __ftl_m_rint(y) == y & __ftl_m_rint(g) != g, neg = __ftl_m_bits(x) & (odd << 31);
  if (__ftl_m_bits(a) - 1u >= 0x7f7fffffu | b > 1.0e10f) {
    r = __ftl_m_flt(__ftl_m_bits(a) ^ (y < 0.0f ? 0x7f800000u : 0u));
    if (b > 1.0e10f) r = a == 1.0f ? 1.0f : (a > 1.0f) == (y > 0.0f) ? __FTL_INF : 0.0f;
  } else if (x < 0.0f & __ftl_m_rint(y) != y) r = __builtin_nanf("");
  r = __ftl_m_nan(x, sum, __ftl_m_nan(y, sum, __ftl_m_flip(r, neg)));
  return __ftl_m_eq(x, 1.0f, 1.0f, __ftl_m_eq(y, 0.0f, 1.0f, r));
}
__FTL_D float __ftl_dev_powf(float x, float y) {
  if (__builtin_constant_p(x)) return __ftl_dev_powbf(y, x, x) + __ftl_dev_exp2f(y);
  float r = __ftl_m_powpos(__ftl_m_abs(x), y);
  if (__builtin_expect(!(x > 0.0f & x < __FTL_INF) | !(__ftl_m_abs(y) <= 1.0e10f), 0)) r = __ftl_m_powrare(x, y, r);
  return r;
}
__FTL_M float __ftl_m_sqrtq(float a) {
  float y = __ftl_m_rsq(a + 1.0e-30f), s = a * y;
  return F(F(-s, s, a), 0.5f * y, s);
}
__FTL_D float __ftl_dev_cbrtf(float x) {
  float a = __ftl_m_abs(x), k = __ftl_m_lt(a, 1.17549435e-38f, 0.00390625f, 1.0f);
  a = __ftl_m_lt(a, 1.17549435e-38f, a * 16777216.0f, a);
  float r = __ftl_m_ex2(__ftl_m_lg2(a) * -0.333333343f);
  float q = r * r, c = a * q;
  c = F(F(-c * c, c, a), q * 0.333333343f, c) * k;
  return __ftl_m_nan(c, x + x, __ftl_m_sign(c, x));
}
__FTL_D float __ftl_dev_rcbrtf(float x) {
  float a = __ftl_m_abs(x), k = __ftl_m_lt(a, 1.17549435e-38f, 256.0f, 1.0f);
  a = __ftl_m_lt(a, 1.17549435e-38f, a * 16777216.0f, a);
  float r = __ftl_m_ex2(__ftl_m_lg2(a) * -0.333333343f), e = F(-a * r, r * r, 1.0f);
  r = __ftl_m_nan(e, r, F(r * 0.333333343f, e, r) * k);
  return __ftl_m_sign(r, x);
}
__FTL_D float __ftl_dev_hypotf(float x, float y) {
  float a = __ftl_m_abs(x), b = __ftl_m_abs(y), sum = a + b;
  float m = __ftl_m_max(a, b), n = __ftl_m_min(a, b);
  float u = __ftl_m_flt(__ftl_m_bits(__ftl_m_max(m, 1.17549435e-38f)) & 0x7f800000u);
  float s = __ftl_m_flt(0x7f800000u - __ftl_m_bits(u));
  float t = n * s;
  m = m * s;
  float r = __ftl_m_sqrtq(F(m, m, t * t)) * 0.5f * u;
  r = __ftl_m_nan(sum, sum, r);
  return __ftl_m_eq(a, __FTL_INF, a, __ftl_m_eq(b, __FTL_INF, b, r));
}

__FTL_M float __ftl_m_norm(float a, float b, float c, float d, int reciprocal) {
  float m = __ftl_m_max(__ftl_m_max(__ftl_m_abs(a), __ftl_m_abs(b)), __ftl_m_max(__ftl_m_abs(c), __ftl_m_abs(d)));
  float u = __ftl_m_flt(__ftl_m_bits(__ftl_m_max(m, 1.17549435e-38f)) & 0x7f800000u);
  float s = __ftl_m_flt(0x7f800000u - __ftl_m_bits(u));
  a *= s, b *= s, c *= s, d *= s;
  float q = F(a, a, F(b, b, F(c, c, d * d)));
  if (!reciprocal) return __ftl_m_eq(m, __FTL_INF, __FTL_INF, __ftl_m_sqrtq(q) * 0.5f * u);
  float y = __ftl_m_rsq(q), e = F(-q * y, y, 1.0f);
  y = __ftl_m_nan(e, y, F(e * 0.5f, y, y));
  return __ftl_m_eq(m, __FTL_INF, 0.0f, y * s);
}
__FTL_D float __ftl_dev_norm3df(float a, float b, float c) { return __ftl_m_norm(a, b, c, 0.0f, 0); }
__FTL_D float __ftl_dev_norm4df(float a, float b, float c, float d) { return __ftl_m_norm(a, b, c, d, 0); }
__FTL_D float __ftl_dev_rnorm3df(float a, float b, float c) { return __ftl_m_norm(a, b, c, 0.0f, 1); }
__FTL_D float __ftl_dev_rnorm4df(float a, float b, float c, float d) { return __ftl_m_norm(a, b, c, d, 1); }
__FTL_D float __ftl_dev_rhypotf(float a, float b) { return __ftl_m_norm(a, b, 0.0f, 0.0f, 1); }

extern "C" __device__ __attribute__((noinline, const)) inline unsigned long long __ftl_m_reducebig(float x) {
  typedef unsigned long long u64;
  static const unsigned two_over_pi[8] = {
      0, 0xa2f9836e, 0x4e441529, 0xfc2757d1, 0xf534ddc0, 0xdb629599, 0x3c439041, 0xfe5163ab};
  const unsigned a = __ftl_m_bits(x), m = (a & 0x7fffffu) | 0x800000u;
  if (a << 1 == 0xff000000u) return 0x7fc00000u;
  const unsigned at = (a >> 23 & 255u) - 120u, i = at >> 5, s = at & 31u;
  const unsigned w0 = two_over_pi[i], w1 = two_over_pi[i + 1], w2 = two_over_pi[i + 2], w3 = two_over_pi[i + 3];
  const unsigned h = (unsigned)(((u64)w0 << 32 | w1) << s >> 32), g = (unsigned)(((u64)w1 << 32 | w2) << s >> 32),
                 l = (unsigned)(((u64)w2 << 32 | w3) << s >> 32);
  const u64 p = (((u64)(m * h) << 32) + (u64)m * g) + ((u64)m * l >> 32);
  const unsigned q = (unsigned)(p >> 62) + (unsigned)(p >> 61 & 1);
  const long long v = (long long)(p << 2) >> 1;
  const float f = (float)v, t = (float)(v - (long long)f);
  const float r = F(f, 1.70306079e-19f, F(t, 1.70306079e-19f, f * -4.73925298e-27f));
  const unsigned neg = a >> 31;
  return (u64)(neg ? 0u - q : q) << 32 | (__ftl_m_bits(r) ^ neg << 31);
}
__FTL_M float __ftl_m_reduce(float x, int* q) {
  const float j = F(x, 0.636619747f, 12582912.0f), n = j - 12582912.0f;
  int i = (int)__ftl_m_bits(j);
  float r = F(n, -5.39030253e-15f, F(n, -7.54978942e-8f, F(n, -1.57079625f, x)));
  float a = __ftl_m_abs(x);
  if (__builtin_expect(a > 105615.0f, 0)) {
    unsigned long long b = __ftl_m_reducebig(x);
    r = __ftl_m_flt((unsigned)b), i = (int)(b >> 32);
  }
  *q = i;
  return r;
}
__FTL_M void __ftl_m_sincosq(float r, int q, float* sn, float* cs) {
  float z = r * r, p = -0.000195179789f;
  P(z, 0.00833218824f), P(z, -0.166666552f), P(z, 0.0f);
  float s = F(p, r, r);
  p = 2.44320872e-5f;
  P(z, -0.00138873083f), P(z, 0.0416666456f), P(z, -0.5f), P(z, 1.0f);
  *sn = __ftl_m_flip(__ftl_m_sel(q & 1, p, s), (unsigned)q << 30);
  *cs = __ftl_m_flip(__ftl_m_sel(q & 1, s, p), (unsigned)(q + 1) << 30);
}
__FTL_D void __ftl_dev_sincosf(float x, float* s, float* c) {
  int q;
  float r = __ftl_m_reduce(x, &q);
  __ftl_m_sincosq(r, q, s, c);
}
__FTL_D float __ftl_dev_sinf(float x) {
  float s, c;
  __ftl_dev_sincosf(x, &s, &c);
  return s;
}
__FTL_D float __ftl_dev_cosf(float x) {
  float s, c;
  __ftl_dev_sincosf(x, &s, &c);
  return c;
}
__FTL_D float __ftl_dev_tanf(float x) {
  int q;
  float r = __ftl_m_reduce(x, &q), s = r * r, p = 0.00444191648f;
  P(s, -4.634777e-5f), P(s, 0.0109456545f), P(s, 0.0212385766f), P(s, 0.0540686548f), P(s, 0.13332583f),
      P(s, 0.333333522f);
  s = p * s;
  float t = F(s, r, r);
  if (q & 1) t = -__ftl_m_rcp(t);
  return t;
}
__FTL_M float __ftl_m_sinpir(float r, float z) {
  float p = 0.0792725757f;
  P(z, -0.598991752f), P(z, 2.55015492f), P(z, -5.16771269f), P(z, -8.74371722e-8f);
  return F(r, 3.14159274f, p * r);
}
__FTL_M float __ftl_m_cospir(float z) {
  float p = 0.228754446f;
  P(z, -1.33473623f), P(z, 4.05869627f), P(z, -4.93480206f), P(z, 1.0f);
  return p;
}
__FTL_M float __ftl_m_sinpiq(float r, int q) {
  const float z = r * r, s = __ftl_m_sinpir(r, z), c = __ftl_m_cospir(z);
  return __ftl_m_flip(__ftl_m_sel(q & 1, c, s), (unsigned)q << 30);
}
__FTL_M float __ftl_m_piarg(float x) { return __ftl_m_lt(__ftl_m_abs(x), 16777216.0f, x, x * 0.0f); }
__FTL_D float __ftl_dev_sinpif(float x) {
  x = __ftl_m_piarg(x);
  const float n = __ftl_m_rint(x + x), r = __ftl_m_sinpiq(F(n, -0.5f, x), (int)n);
  return __ftl_m_eq(__ftl_m_trunc(x), x, x * 0.0f, r);
}
__FTL_D float __ftl_dev_cospif(float x) {
  x = __ftl_m_piarg(x);
  const float n = __ftl_m_rint(x + x);
  return __ftl_m_sinpiq(F(n, -0.5f, x), (int)n + 1) + 0.0f;
}
__FTL_D void __ftl_dev_sincospif(float x, float* sine, float* cosine) {
  x = __ftl_m_piarg(x);
  const float n = __ftl_m_rint(x + x), r = F(n, -0.5f, x), z = r * r, s = __ftl_m_sinpir(r, z), c = __ftl_m_cospir(z);
  const int q = (int)n;
  *sine = __ftl_m_eq(__ftl_m_trunc(x), x, x * 0.0f, __ftl_m_flip(__ftl_m_sel(q & 1, c, s), (unsigned)q << 30));
  *cosine = __ftl_m_flip(__ftl_m_sel(q & 1, s, c), (unsigned)(q + 1) << 30) + 0.0f;
}

__FTL_M __ftl_cplxf __ftl_m_cexp(float x, float y) {
  const float a = __ftl_m_abs(y), inf = __builtin_inff();
  float s, c;
  __ftl_dev_sincosf(y, &s, &c);
  const float e = __ftl_dev_expf(__ftl_m_lt(88.0f, x, x - 100.0f, x)), m = __ftl_m_lt(88.0f, x, 0x1.19103ep72f, 1.0f);
  float re = e * c * m * m, im = e * s * m * m;
  if (x == inf && !(a < inf)) re = inf;
  if (x == -inf && !(a < inf)) re = im = 0.0f;
  return {re, y == 0.0f ? y : im};
}
__FTL_D __ftl_cplxf __ftl_dev___ftl_ckf(int op, __ftl_cplxf z, __ftl_cplxf w) {
  return op == 0 ? __ftl_m_cexp(z.re, z.im) : __ftl_cc2f(__ftl_ck(op, __ftl_cf2c(z), __ftl_cf2c(w)));
}

__FTL_M float __ftl_m_asin(float s) {
  float p = 0.0422197357f;
  P(s, 0.0241481662f), P(s, 0.0454766564f), P(s, 0.0749524906f), P(s, 0.166667536f);
  return p * s;
}
__FTL_M float __ftl_m_halfpi(float x) { return F(1.8663789f, 0.841627777f, x); }
__FTL_D float __ftl_dev_asinf(float x) {
  float a = __ftl_m_abs(x), h = F(a, -0.5f, 0.5f);
  float s = __ftl_m_lt(0.5f, a, h, a * a), r = __ftl_m_lt(0.5f, a, __ftl_m_sqrtq(h) * -2.0f, a);
  float p = __ftl_m_asin(s);
  p = F(p, r, r);
  r = __ftl_m_lt(0.5f, a, __ftl_m_halfpi(p), p);
  return __ftl_m_sign(r, x);
}
__FTL_D float __ftl_dev_acosf(float x) {
  float a = __ftl_m_abs(x), h = F(a, -0.5f, 0.5f);
  float s = __ftl_m_lt(0.5f, a, h, a * a), r = __ftl_m_lt(0.5f, a, __ftl_m_sqrtq(h), a);
  r = F(__ftl_m_asin(s), r, r);
  float big = __ftl_m_lt(x, 0.0f, F(r, -2.0f, 3.14159274f), r + r);
  float mid = __ftl_m_halfpi(-__ftl_m_flip(r, __ftl_m_bits(x)));
  return __ftl_m_lt(0.5f, a, big, mid);
}
__FTL_M float __ftl_m_atan(float a) {
  float s = a * a, p = 0.00292031164f;
  P(s, -0.0163662117f), P(s, 0.0432087481f), P(s, -0.075519219f), P(s, 0.106658526f), P(s, -0.142110124f);
  P(s, 0.199937671f), P(s, -0.333331525f);
  return F(p * s, a, a);
}
__FTL_D float __ftl_dev_atanf(float x) {
  float a = __ftl_m_abs(x);
  float r = __ftl_m_atan(__ftl_m_lt(1.0f, a, __ftl_m_rcp(a), a));
  r = __ftl_m_lt(1.0f, a, __ftl_m_halfpi(-r), r);
  return __ftl_m_sign(r, x);
}
__FTL_M float __ftl_m_atan2(float y, float x, float (*divide)(float, float)) {
  float a = __ftl_m_abs(x), b = __ftl_m_abs(y);
  float m = __ftl_m_lt(a, b, b, a), n = __ftl_m_lt(a, b, a, b);
  float r = __ftl_m_atan(__ftl_m_eq(m, n, __ftl_m_eq(m, 0.0f, 0.0f, 1.0f), divide(n, m)));
  float quarters = __ftl_m_lt(a, b, 1.8663789f, __ftl_m_sel((int)__ftl_m_bits(x) >> 31, 3.7327578f, 0.0f));
  r = F(quarters, 0.841627777f, __ftl_m_flip(r, __ftl_m_bits(__ftl_m_lt(a, b, -x, x))));
  return __ftl_m_sign(r, y);
}
__FTL_D float __ftl_dev_atan2f(float y, float x) { return __ftl_m_atan2(y, x, [](float n, float m) { return n / m; }); }

__FTL_M float __ftl_m_halfexp(float a) {
  float n, r = __ftl_m_expfrac(a, __FTL_LOG2E, 0.0f, &n);
  return r * __ftl_m_ex2(n - 1.0f);
}
__FTL_D float __ftl_dev_coshf(float x) {
  float h = __ftl_m_halfexp(__ftl_m_abs(x));
  return F(0.25f, __ftl_m_rcp(h), h);
}
__FTL_D float __ftl_dev_sinhf(float x) {
  float a = __ftl_m_abs(x), h = __ftl_m_halfexp(a), s = a * a;
  float p = 0.000203766351f;
  P(s, 0.00833022315f), P(s, 0.166667178f);
  float r = __ftl_m_lt(a, 1.0f, F(p * s, a, a), F(-0.25f, __ftl_m_rcp(h), h));
  return __ftl_m_sign(r, x);
}
__FTL_D float __ftl_dev_tanhf(float x) {
  float a = __ftl_m_abs(x), s = a * a, p = -0.00623422908f;
  P(s, 0.0210458003f), P(s, -0.0538466871f), P(s, 0.133325398f), P(s, -0.333333164f);
  float r = __ftl_m_lt(a, 0.55f, F(p * s, a, a), F(__ftl_m_rcp(__ftl_m_ex2(a * 2.88539004f) + 1.0f), -2.0f, 1.0f));
  return __ftl_m_sign(r, x);
}
__FTL_D float __ftl_dev_asinhf(float x) {
  float a = __ftl_m_abs(x);
  float t = F(a, a * __ftl_m_rcp(F(F(a, a, 1.0f), __ftl_m_rsq(F(a, a, 1.0f)), 1.0f)), a);
  t = __ftl_m_lt(1.0e18f, a, a, t);
  float r = __ftl_m_log1p(t);
  r = __ftl_m_lt(1.0e18f, a, r + 0.693147182f, r);
  return __ftl_m_lt(a, __FTL_INF, __ftl_m_sign(r, x), x + x);
}
__FTL_D float __ftl_dev_acoshf(float x) {
  float t = x - 1.0f;
  float r = __ftl_m_log1p(__ftl_m_lt(1.0e18f, x, t, t + __ftl_m_sqrtq(F(t, t, t + t))));
  r = __ftl_m_lt(1.0e18f, x, r + 0.693147182f, r);
  r = __ftl_m_lt(x, 1.0f, __builtin_nanf(""), r);
  return __ftl_m_lt(x, __FTL_INF, r, x + x);
}
__FTL_D float __ftl_dev_atanhf(float x) {
  float a = __ftl_m_abs(x), d = 1.0f - a;
  float q = __ftl_m_rcp(d), t = (a + a) * q;
  t = F(F(-t, d, F(-t, 1.0f - d - a, a + a)), q, t);
  float r = 0.5f * __ftl_m_log1p(t);
  r = __ftl_m_lt(a, 1.0f, r, __ftl_m_eq(a, 1.0f, __FTL_INF, __builtin_nanf("")));
  return __ftl_m_sign(r, x);
}

__FTL_D float __ftl_dev_erff(float x) {
  float a = __ftl_m_abs(x), s = a * a, p = 7.9710102e-5f;
  P(s, -0.0008044063f), P(s, 0.00519195944f), P(s, -0.0268555898f), P(s, 0.112836242f), P(s, -0.376126289f),
      P(s, 0.128379166f);
  float r = F(p, a, a);
  float b = __ftl_m_lt(4.0f, a, 4.0f, a);
  p = 0.0002826916f;
  P(b, -0.0043905205f), P(b, 0.03206685f), P(b, -0.14994173f), P(b, -0.9192597f), P(b, -1.6268919f),
      P(b, -0.00028234746f);
  r = __ftl_m_lt(a, 0.92f, r, 1.0f - __ftl_m_ex2(p));
  return __ftl_m_sign(r, x);
}
__FTL_M float __ftl_m_erfc(float x, float low) {
  float a = __ftl_m_min(__ftl_m_abs(x), 11.0f);
  float q = __ftl_m_rcp(a + 2.0f), t = (a - 2.0f) * q, p = -0.000404598657f;
  t = F(F(-t, a + 2.0f, a - 2.0f), q, t);
  P(t, -0.00123807217f), P(t, 0.00131401489f), P(t, 0.0086402595f), P(t, -0.008057951f), P(t, -0.0542074665f);
  P(t, 0.164054602f), P(t, -0.166030958f), P(t, -0.0927639157f), P(t, 1.27697837f);
  float d = F(a, 2.0f, 1.0f);
  q = __ftl_m_rcp(d);
  float r = p * q;
  float c = F(-r, 1.0f - F(a, -2.0f, d), F(-r, d, p)) * q;
  float s = a * a, l = F(-a, a, s),
        e = __ftl_m_expall(-s, __FTL_LOG2E, 0.00570235215f, F(s, low * -2.0f, l) * 1.44269502f);
  r = F(r, e, c * e);
  r = __ftl_m_lt(x, 0.0f, 2.0f - r, r);
  return __ftl_m_nan(x, x, r);
}
__FTL_D float __ftl_dev_erfcf(float x) { return __ftl_m_erfc(x, 0.0f); }
__FTL_D float __ftl_dev_normcdff(float x) {
  float z = x * -0.707106769f, e = F(x, -0.707106769f, -z);
  return 0.5f * __ftl_m_erfc(z, __ftl_m_max(__ftl_m_min(F(e, __ftl_m_rcp(z), 1.71142713e-8f), 1.0e-7f), -1.0e-7f));
}

__FTL_M float __ftl_m_erfmid(float w) {
  float p = -2.34887165e-10f;
  P(w, 8.84970675e-09f), P(w, -1.12339727e-07f), P(w, 1.54536423e-07f), P(w, 8.33660033e-06f), P(w, -3.23771092e-05f);
  P(w, -0.00077336753f), P(w, 0.00554588996f), P(w, 0.16082041f), P(w, 0.886226892f);
  return p;
}
__FTL_M float __ftl_m_erftail(float r) {
  float v = r - 3.875f, p = -2.15132368e-05f;
  P(v, -5.99293526e-05f), P(v, 0.000362784573f), P(v, -0.000762098527f), P(v, 0.00128676323f), P(v, -0.00229939516f);
  P(v, 0.00391628454f), P(v, 0.836713731f), P(v, 3.05991244f);
  return p;
}
__FTL_D float __ftl_dev_erfinvf(float x) {
  const float t = F(-x, x, 1.0f), w = -__ftl_m_lg2(t);
  if (__builtin_expect(w < 8.0f, 1)) return __ftl_m_erfmid(w) * x;
  return __ftl_m_eq(t, 0.0f, x * __FTL_INF, __ftl_m_erftail(__ftl_m_sqrtq(w)) * x);
}
__FTL_D float __ftl_dev_erfcinvf(float y) {
  const float t = (2.0f - y) * y, x = 1.0f - y;
  float w = -__ftl_m_lg2(t);
  if (__builtin_expect(w < 8.0f, 1)) return __ftl_m_erfmid(w) * x;
  w = -__ftl_m_lg2n(t);
  const float r = __ftl_m_sqrtq(w), v = r - 8.0f;
  float p = 3.49332785e-09f;
  P(v, -3.71438134e-08f), P(v, 1.73672916e-07f), P(v, -8.38550136e-07f), P(v, 4.38336519e-06f), P(v, -2.76123365e-06f);
  P(v, -0.000356034376f), P(v, 0.840002f), P(v, 6.52647829f);
  return __ftl_m_eq(t, 0.0f, x * __FTL_INF, __ftl_m_lt(w, 24.0f, __ftl_m_erftail(r), p) * x);
}
__FTL_D float __ftl_dev_normcdfinvf(float p) { return __ftl_dev_erfcinvf(p + p) * -1.41421354f; }

__FTL_D float __ftl_dev_erfcxf(float x) {
  const float a = __ftl_m_abs(x), y = __ftl_m_rcp(a + 2.0f), h = (a - 2.0f) * y, q = F(F(-h, a + 2.0f, a - 2.0f), y, h);
  float p = 6.33686903e-05f;
  P(q, 0.000160803365f), P(q, -0.00035791833f), P(q, -0.00139570635f), P(q, 0.00121740852f), P(q, 0.00868915909f);
  P(q, -0.00801896222f), P(q, -0.0542119583f), P(q, 0.164049454f), P(q, -0.166031096f), P(q, -0.0927637628f),
      P(q, 1.27697839f);
  const float d = a + 0.5f, z = __ftl_m_rcp(d) * 0.5f, t = p * z;
  float r = F(F(-2.0f * d, t, p), z, t);
  r = __ftl_m_lt(a, 1.0e18f, r, 0.070523698f * __ftl_m_rcp(a * 0.125f));
  if (__builtin_expect(x < 0.0f, 0)) {
    const float s = x * x, l = F(x, x, -s), e = __ftl_dev_expf(s);
    r = __ftl_m_lt(e, __FTL_INF, F(e, l + l, F(e, 2.0f, -r)), e);
  }
  return __ftl_m_nan(x, x, r);
}

__FTL_M float __ftl_m_mod(float a, float b, unsigned* odd) {
  if (a < b) return *odd = 0, a;
  if (a < 1048576.0f * b & a > 1.0e-30f & a < 1.0e37f) {
    float q = __ftl_m_trunc(a * __ftl_m_rcp(b) * 1.00000048f), r = F(-q, b, a);
    int over = r < 0.0f;
    *odd = (unsigned)(int)q - (unsigned)over;
    return __ftl_m_sel(over, r + b, r);
  }
  int ea = 0, eb = 0;
  if (a < 1.17549435e-38f) a *= 8388608.0f, ea = -23;
  if (b < 1.17549435e-38f) b *= 8388608.0f, eb = -23;
  unsigned ma = __ftl_m_bits(a), mb = __ftl_m_bits(b);
  ea += (int)(ma >> 23), eb += (int)(mb >> 23);
  ma = (ma & 0x7fffffu) | 0x800000u, mb = (mb & 0x7fffffu) | 0x800000u;
  int n = ea - eb;
  unsigned q = ma >= mb;
  if (q) ma -= mb;
  while (n > 0) {
    int k = n < 8 ? n : 8;
    ma <<= k;
    const unsigned digit = ma / mb;
    q = q << k | digit, ma -= digit * mb;
    n -= k;
  }
  *odd = q;
  int e = eb - 23;
  float r = (float)ma;
  return e > 0 ? r * __ftl_m_flt((unsigned)e << 23)
               : r * 1.1920929e-7f * __ftl_m_flt((unsigned)(e + 23 + 23) << 23) * 1.1920929e-7f;
}
__FTL_D float __ftl_dev_fmodf(float x, float y) {
  float a = __ftl_m_abs(x), b = __ftl_m_abs(y);
  if (!(a < __FTL_INF) | !(b > 0.0f)) return (x * y) * __builtin_nanf("");
  unsigned odd;
  return __ftl_m_sign(__ftl_m_mod(a, b, &odd), x);
}
__FTL_D float __ftl_dev_remainderf(float x, float y) {
  float a = __ftl_m_abs(x), b = __ftl_m_abs(y);
  if (!(a < __FTL_INF) | !(b > 0.0f)) return (x * y) * __builtin_nanf("");
  unsigned odd;
  float r = __ftl_m_mod(a, b, &odd);
  if (b != __FTL_INF) {
    float d = b - r;
    if (r > d | (r == d & (odd & 1u) != 0u)) r = -d;
  }
  return __ftl_m_flip(r, __ftl_m_bits(x));
}
__FTL_D float __ftl_dev_remquof(float x, float y, int* quotient) {
  const float a = __ftl_m_abs(x), b = __ftl_m_abs(y);
  if (!(a < __FTL_INF) | !(b > 0.0f)) return *quotient = 0, (x * y) * __builtin_nanf("");
  unsigned n;
  float r = __ftl_m_mod(a, b, &n);
  if (b != __FTL_INF) {
    const float d = b - r;
    if (r > d | (r == d & (n & 1u) != 0u)) r = -d, ++n;
  }
  const int q = (int)(n & 7u);
  *quotient = (int)(__ftl_m_bits(x) ^ __ftl_m_bits(y)) < 0 ? -q : q;
  return __ftl_m_flip(r, __ftl_m_bits(x));
}

__FTL_M float __ftl_m_lgamma(float a) {
  float p;
  if (a >= 1.5f & a < 3.0f) {
    const float t = a - 2.0f;
    p = 5.67469397e-5f;
    P(t, -0.000228698525f), P(t, 0.000531627098f), P(t, -0.00119285483f), P(t, 0.00288682966f), P(t, -0.0073868786f);
    P(t, 0.0205810964f), P(t, -0.0673520342f), P(t, 0.322467029f), P(t, 0.422784328f);
    return p * t;
  }
  const int low = a < 0.5f;
  const float l = __ftl_dev_logf(__ftl_m_sel(low, F(a, a, a), a));
  if (a >= 3.0f) {
    const float y = __ftl_m_rcp(a);
    p = 0.000544247567f;
    P(y, -0.00291634607f), P(y, 1.4334114e-5f), P(y, 0.0833328664f), P(y, 0.418938547f);
    return F(a - 0.5f, l - 1.0f, p);
  }
  const float t = __ftl_m_sel(low, a, a - 1.0f);
  p = 5.67469397e-5f;
  P(t, -0.000228698525f), P(t, 0.000531627098f), P(t, -0.00119285483f), P(t, 0.00288682966f), P(t, -0.0073868786f);
  P(t, 0.0205810964f), P(t, -0.0673520342f), P(t, 0.322467029f), P(t, 0.422784328f);
  return F(p, t, -l);
}
__FTL_D float __ftl_dev_lgammaf(float x) {
  float a = __ftl_m_abs(x);
  if (!(a < __FTL_INF)) return a;
  float r = __ftl_m_lgamma(a);
  if (x <= 0.0f) {
    if (__ftl_m_trunc(x) == x) return __FTL_INF;
    float s = __ftl_m_abs(__ftl_dev_sinpif(a));
    r = a < 1.0e-6f ? -__ftl_dev_logf(a) : 1.14472985f - __ftl_dev_logf(a * s) - r;
  }
  return r;
}
__FTL_M float __ftl_m_gamma2(float f) {
  float g = -0.00113662786f;
#define G(c) g = F(g, f, c)
  G(0.00243840949f), G(-0.00278634089f), G(0.0110809673f), G(-0.00027577416f), G(0.0742551759f);
  G(0.0815773904f), G(0.411840171f), G(0.422784328f), G(1.0f);
#undef G
  return g;
}
__FTL_D float __ftl_dev_tgammaf(float x) {
  if (x >= 0.5f & x < 9.5f) {
    if (x < 1.5f) {
      const float g = __ftl_m_gamma2(x - 1.0f), q = __ftl_m_rcp(x), r = g * q;
      return F(F(-r, x, g), q, r);
    }
    float t = x, m = 1.0f;
    while (t > 2.5f) t -= 1.0f, m *= t;
    return __ftl_m_gamma2(t - 2.0f) * m;
  }
  if (x == 0.0f) return 1.0f / x;
  if (x < 0.0f & __ftl_m_trunc(x) == x) return __builtin_nanf("");
  const float a = __ftl_m_min(__ftl_m_abs(x), 60.0f);
  float g, d = 1.0f, e = 1.0f;
  if (a < 9.5f) {
    float t = a, m = 1.0f;
    while (t > 2.5f) t -= 1.0f, m *= t;
    float f = __ftl_m_lt(a, 0.5f, x, __ftl_m_lt(a, 1.5f, a - 1.0f, t - 2.0f));
    g = __ftl_m_gamma2(f);
    d = __ftl_m_lt(a, 0.5f, F(x, x, x), __ftl_m_lt(a, 1.5f, a, 1.0f));
    g *= m;
  } else {
    float l, h = __ftl_m_loghl(a, &l), m = a - 0.5f, y = __ftl_m_rcp(a);
    float t = m * h, tl = F(m, l, F(m, h, -t));
    float s = t - a, sl = (t - s) - a;
    float u = s + 0.918938518f, v = u - s, ul = (s - (u - v)) + (0.918938518f - v);
    float p = 0.00049645704f;
    P(y, -0.00289139361f), P(y, 1.04862183e-5f), P(y, 0.0833330303f);
    float k = __ftl_m_lt(x, 0.0f, -60.0f, 0.0f);
    e = __ftl_m_lt(x, 0.0f, 8.67361738e-19f, 1.0f);
    g = __ftl_m_exp2sum(u, F(p, y, tl + sl + ul), k);
    g = __ftl_m_lt(36.0f, x, __FTL_INF, g);
  }
  if (x <= -0.5f) {
    float t = g * (a * __ftl_dev_sinpif(__ftl_m_abs(x)));
    g = -3.14159274f * d, d = t;
  }
  return __ftl_m_nan(x, x, g / d * e);
}

__FTL_M float __ftl_m_besseltail(float x, int n, int second) {
  const float y = __ftl_m_rcp(x), w = y * y;
  float p, m;
  if (n) {
    p = -0.174740672f;
    P(w, 0.187378451f), P(w, 1.00000012f);
    m = p;
    p = 0.32525143f;
    P(w, -0.16381143f), P(w, 0.374999791f);
  } else {
    p = 0.0921255797f;
    P(w, -0.0624329522f), P(w, 0.99999994f);
    m = p;
    p = -0.17881906f;
    P(w, 0.0649385601f), P(w, -0.124999866f);
  }
  int q;
  float r = __ftl_m_reduce(x, &q) - 0.785398185f;
  p = F(p, y, 2.1855695e-08f);
  const int low = r < -0.785398185f;
  r += __ftl_m_sel(low, 1.57079637f, 0.0f);
  r += __ftl_m_sel(low, p + -4.371139e-08f, p);
  float sine, cosine;
  __ftl_m_sincosq(r, q - low - n + 1 - second, &sine, &cosine);
  return __ftl_m_lt(x, __FTL_INF, sine * m * (__ftl_m_rsq(x) * 0.797884561f), 0.0f);
}
__FTL_D float __ftl_dev_j0f(float x) {
  const float a = __ftl_m_abs(x);
  if (a >= 8.0f) {
    const float r = __ftl_m_besseltail(a, 0, 0);
    return r;
  }
  const float z = F(a, a, -64.0f);
  float p = 3.62805714e-20f;
  P(z, -4.55419217e-18f), P(z, 2.00850634e-15f), P(z, -3.90613675e-13f), P(z, 6.06700246e-11f), P(z, -6.26102548e-09f);
  P(z, 3.8929366e-07f), P(z, -1.16462525e-05f), P(z, 8.79387371e-05f);
  return p * (((a - 2.40482545f) - 1.08705905e-07f) * (a + 2.40482545f))
      * (((a - 5.52007818f) - -7.19341458e-08f) * (a + 5.52007818f));
}
__FTL_D float __ftl_dev_j1f(float x) {
  const float a = __ftl_m_abs(x);
  if (a >= 8.0f) {
    const float r = __ftl_m_besseltail(a, 1, 0);
    return x < 0.0f ? -r : r;
  }
  const float z = F(a, a, -64.0f);
  float p = -6.58281188e-19f;
    P(z, 8.31439203e-17f), P(z, -2.92144442e-14f), P(z, 4.96695046e-12f), P(z, -6.36789621e-10f), P(z, 5.18899128e-08f);
    P(z, -2.32670709e-06f), P(z, 4.02327532e-05f);
    return p * (((a - 3.83170605f) - -7.68505899e-08f) * (a + 3.83170605f))
        * (((a - 7.01558685f) - -1.83211725e-07f) * (a + 7.01558685f)) * x;
}
__FTL_D float __ftl_dev_y0f(float x) {
  if (x >= 8.0f) return __ftl_m_besseltail(x, 0, 1);
  float p;
  if (x >= 3.0f) {
    const float t = x - 5.5f;
    p = -5.26296617e-10f;
    P(t, -2.17388219e-09f), P(t, 5.29874207e-08f), P(t, 3.49502784e-07f), P(t, -5.46187675e-06f),
        P(t, -2.35283314e-05f);
    P(t, 0.000335553661f), P(t, 0.000939155114f), P(t, -0.0115561271f), P(t, -0.0121931778f), P(t, 0.138778716f);
    return p * ((x - 3.95767832f) - 1.01291178e-07f) * ((x - 7.08605099f) - 7.30581178e-08f);
  }
  const float v = x * 1.11909778f, u = (x - 0.89357698f) - -1.33579787e-08f, z = F(x, x, -9.0f), i = __ftl_m_rcp(x);
  const float l = F(F(F(-v, 0.89357698f, x), i, 1.49488843e-08f), 1.0f, __ftl_dev_logf(v)) * 0.636619772f;
  p = 3.56277424e-10f;
    P(z, -4.64435779e-08f), P(z, 4.23935217e-06f), P(z, -0.000238504465f), P(z, 0.00675119739f), P(z, -0.0565098897f);
    P(z, -0.260051966f);
  const float j = p;
  p = -6.70988209e-10f;
    P(z, 7.60786421e-08f), P(z, -6.60378191e-06f), P(z, 0.000341602921f), P(z, -0.0087472219f), P(z, 0.0703965276f);
  if (!(x > 1.0e-36f)) return x != 0.0f ? F(__ftl_dev_logf(x), 0.636619772f, -0.0738042951f) : -__FTL_INF;
  return F(l, j, p * u * (x + 0.89357698f));
}
__FTL_D float __ftl_dev_y1f(float x) {
  if (x >= 8.0f) return __ftl_m_besseltail(x, 1, 1);
  float p;
  if (x >= 3.0f) {
    const float t = x - 5.5f;
    p = -7.13137579e-12f;
    P(t, -5.39154166e-10f), P(t, 4.23126423e-09f), P(t, 4.36290293e-08f), P(t, -4.00745421e-07f),
        P(t, -4.41168413e-06f);
    P(t, 3.13461314e-05f), P(t, 0.000262969348f), P(t, -0.00129694398f), P(t, -0.00877713785f), P(t, 0.0228325743f);
    P(t, 0.109128967f);
    return p * ((x - 5.42968082f) - 2.16514351e-07f) * ((x - 8.59600544f) - 4.28572861e-07f);
  }
  const float v = x * 0.455136858f, u = (x - 2.19714141f) - -8.28892723e-08f, z = F(x, x, -9.0f), i = __ftl_m_rcp(x);
  const float l = F(F(F(-v, 2.19714141f, x), i, 3.7725963e-08f), 1.0f, __ftl_dev_logf(v)) * 0.636619772f;
  p = -4.75090056e-09f;
    P(z, 4.54732486e-07f), P(z, -3.39857943e-05f), P(z, 0.00143079995f), P(z, -0.027005095f), P(z, 0.113019653f);
  const float j = p * x;
  p = 4.96295005e-09f;
    P(z, -3.91781924e-07f), P(z, 2.32762668e-05f), P(z, -0.000595122052f), P(z, -0.00164591393f), P(z, 0.18509911f);
  if (!(x > 1.0e-36f)) return x < 0.0f ? __builtin_nanf("") : -0.636619772f / __ftl_m_abs(x);
  return F(l, j, p * u * (x + 2.19714141f) * i);
}

__FTL_M unsigned long long __ftl_m_dbits(double x) { return __builtin_bit_cast(unsigned long long, x); }
__FTL_M double __ftl_m_dbl(unsigned long long x) { return __builtin_bit_cast(double, x); }
__FTL_M unsigned __ftl_m_high(double x) { return (unsigned)(__ftl_m_dbits(x) >> 32); }
__FTL_M double __ftl_m_fromhigh(unsigned h) { return __ftl_m_dbl((unsigned long long)h << 32); }
__FTL_M double __ftl_m_dsign(double x, double s) { return __ftl_m_dcopysign(s, x); }
__FTL_M double __ftl_m_dflip(double x, unsigned s) {
  return __ftl_m_dbl(__ftl_m_dbits(x) ^ (unsigned long long)(s & 0x80000000u) << 32);
}
__FTL_M double __ftl_m_drcp(double a) {
  double r = __ftl_m_drcp0(a), e = D(-a, r, 1.0);
  e = D(e, e, e);
  return D(r, e, r);
}

__FTL_M double __ftl_m_dscale(double p, int n) {
  int h = n >> 1;
  return p * __ftl_m_fromhigh(((unsigned)h << 20) + 0x3ff00000u)
      * __ftl_m_fromhigh(((unsigned)(n - h) << 20) + 0x3ff00000u);
}
__FTL_M int __ftl_m_dround(double x, double k, double* f) {
  double j = D(x, k, 6755399441055744.0);
  *f = j - 6755399441055744.0;
  return (int)(unsigned)__ftl_m_dbits(j);
}
__FTL_M double __ftl_m_dexpm1p(double r) {
  double p = 2.0925500504005339e-9;
  Q(r, 2.511185657810446e-8), Q(r, 2.7557239234291268e-7), Q(r, 2.7557235542060622e-6), Q(r, 2.4801587364460701e-5);
  Q(r, 0.00019841269895465679), Q(r, 0.0013888888888865497), Q(r, 0.0083333333333175542), Q(r, 0.041666666666666699);
  Q(r, 0.16666666666666682), Q(r, 0.5);
  return p;
}
__FTL_M double __ftl_m_dexpm1r(double r) { return D(__ftl_m_dexpm1p(r) * r, r, r); }
__FTL_M double __ftl_m_dexprange(double x, double lo, double hi, double r) {
  return __ftl_m_dlt(x, lo, 0.0, __ftl_m_dlt(hi, x, __FTL_INFD, r));
}
__FTL_M double __ftl_m_dexpend(double x, double lim, double lo, double hi, double p, int n) {
  if (__builtin_expect(!((__ftl_m_high(x) & 0x7fffffffu) < __ftl_m_high(lim)), 0))
    return __ftl_m_dexprange(x, lo, hi, __ftl_m_dscale(p, n));
  return __ftl_m_dbl((unsigned long long)(__ftl_m_high(p) + ((unsigned)n << 20)) << 32 | (unsigned)__ftl_m_dbits(p));
}
__FTL_D double __ftl_dev_exp(double x) {
  double n;
  int i = __ftl_m_dround(x, 1.4426950408889634, &n);
  double r = D(n, -2.3190468138462996e-17, D(n, -0.69314718055994529, x)), p = 2.51146000220226e-8;
  Q(r, 2.7625471966391424e-7), Q(r, 2.7557227775506969e-6), Q(r, 2.4801507971716396e-5), Q(r, 0.00019841269902900211);
  Q(r, 0.0013888888927355435), Q(r, 0.0083333333333148549), Q(r, 0.041666666666602598), Q(r, 0.16666666666666685);
  Q(r, 0.5), Q(r, 1.0), Q(r, 1.0);
  return __ftl_m_dexpend(x, 708.0, -746.0, 710.0, p, i);
}
__FTL_D double __ftl_dev_exp2(double x) {
  double n;
  int i = __ftl_m_dround(x, 1.0, &n);
  double r = x - n, p = 4.4603538357768208e-10;
  Q(r, 7.0735539586552956e-9), Q(r, 1.0178021543456516e-7), Q(r, 1.32154368194779e-6), Q(r, 1.5252733947546545e-5);
  Q(r, 0.00015403530453455465), Q(r, 0.0013333558146257718), Q(r, 0.0096181291075977098), Q(r, 0.055504108664822596);
  Q(r, 0.24022650695910119), Q(r, 0.69314718055994529), Q(r, 1.0);
  return __ftl_m_dexpend(x, 1021.0, -1076.0, 1025.0, p, i);
}
__FTL_D double __ftl_dev_exp10(double x) {
  double n;
  int i = __ftl_m_dround(x, 3.3219280948873622, &n);
  double r = D(n, 2.8037281277851704e-18, D(n, -0.3010299956639812, x)), p = 0.00024163902093744674;
  Q(r, 0.0011574424123998747), Q(r, 0.00501395948640951), Q(r, 0.019597626826427104), Q(r, 0.068089363941289713);
  Q(r, 0.20699584937531104), Q(r, 0.5393829292121789), Q(r, 1.1712551489095868), Q(r, 2.0346785922933721);
  Q(r, 2.6509490552392014), Q(r, 2.3025850929940459), Q(r, 1.0);
  return __ftl_m_dexpend(x, 307.0, -324.0, 309.0, p, i);
}
__FTL_D double __ftl_dev_expm1(double x) {
  double n;
  int i = __ftl_m_dround(x, 1.4426950408889634, &n);
  const double f = D(n, -2.3190468138462996e-17, D(n, -0.69314718055994529, x)), t = __ftl_m_dexpm1p(f) * f;
  const double h = D(t, f, f), l = D(t, f, f - h);
  const double s = __ftl_m_fromhigh(((unsigned)i << 20) + 0x3fe00000u);
  double r = D(l, s, D(h, s, s - 0.5));
  r = r + r;
  r = __ftl_m_dlt(x, -40.0, -1.0, __ftl_m_dlt(710.0, x, __FTL_INFD, r));
  return __ftl_m_dlt(__ftl_m_dabs(x), 5.5511151231257827e-17, x, r);
}

__FTL_M double __ftl_m_dsplit(double x, double* e) {
  const unsigned small = __ftl_m_high(x) < 0x00100000u;
  x = __ftl_m_dsel((int)small, x * 18014398509481984.0, x);
  unsigned h = __ftl_m_high(x);
  int i = (int)(h - 0x3fe6a09eu) >> 20;
  *e = (double)(i - (small ? 54 : 0));
  return __ftl_m_dbl(__ftl_m_dbits(x) - ((unsigned long long)(unsigned)i << 52)) - 1.0;
}
__FTL_M int __ftl_m_dlograre(double* x, int* k, double* r) {
  const double a = *x;
  if (__ftl_m_dbits(a) - 1u < 0x000fffffffffffffull) return *x = a * 18014398509481984.0, *k = -54, 0;
  *r = __ftl_m_deq(a, 0.0, -__FTL_INFD, D(a, __FTL_INFD, __FTL_INFD));
  return 1;
}
#define __FTL_DLOGRARE(x, k) \
  if (__builtin_expect(__ftl_m_high(x) - 0x00100000u >= 0x7fe00000u, 0)) { \
    double r; \
    if (__ftl_m_dlograre(&x, &k, &r)) return r; \
  }
__FTL_M double __ftl_m_dsplitn(double x, int k, double* e) {
  const unsigned h = __ftl_m_high(x);
  const int i = (int)(h - 0x3fe6a09eu) >> 20;
  *e = (double)(i + k);
  return __ftl_m_dbl((unsigned long long)(h - ((unsigned)i << 20)) << 32 | (unsigned)__ftl_m_dbits(x)) - 1.0;
}
__FTL_M double __ftl_m_dlogm(double f, double* lo) {
  double q = __ftl_m_drcp(f + 2.0), u = (f + f) * q, c = u * u;
  double ul = D(-u, f, 2.0 * (f - u)) * q;
  double p = 1.0097660543374104e-6;
  Q(c, 4.0442212405399294e-6), Q(c, 1.8782947534288486e-5), Q(c, 8.8778214454198685e-5), Q(c, 0.00043402778529925821);
  Q(c, 0.0022321428569851177), Q(c, 0.012500000000001539), Q(c, 0.083333333333333329);
  *lo = D(p * c, u, ul);
  return u;
}
__FTL_M double __ftl_m_dlogsum(double e, double u, double lo) {
  double h = D(e, 0.69314718055994529, u);
  double t = D(e, -0.69314718055994529, h) - u;
  return h + (D(e, 2.3190468138462996e-17, lo) - t);
}
__FTL_D double __ftl_dev_log(double x) {
  int k = 0;
  __FTL_DLOGRARE(x, k)
  double e, lo, f = __ftl_m_dsplitn(x, k, &e), u = __ftl_m_dlogm(f, &lo);
  return __ftl_m_dlogsum(e, u, lo);
}
__FTL_D double __ftl_dev_log2(double x) {
  int k = 0;
  __FTL_DLOGRARE(x, k)
  double e, lo, f = __ftl_m_dsplitn(x, k, &e), u = __ftl_m_dlogm(f, &lo);
  double t = u * 1.4426950408889634, tl = D(u, 1.4426950408889634, -t);
  tl = D(lo, 1.4426950408889634, D(u, 2.0355273740931033e-17, tl));
  double s = e + t;
  return s + ((t - (s - e)) + tl);
}
__FTL_D double __ftl_dev_log10(double x) {
  int k = 0;
  __FTL_DLOGRARE(x, k)
  double e, lo, f = __ftl_m_dsplitn(x, k, &e), u = __ftl_m_dlogm(f, &lo);
  double t = u * 0.43429448190325182, tl = D(u, 0.43429448190325182, -t);
  tl = D(lo, 0.43429448190325182, D(u, 1.0983196502167651e-17, tl));
  double a = e * 0.30102999566315702, s = a + t;
  return s + ((t - (s - a)) + D(e, 8.241712586023572e-13, tl));
}
__FTL_M double __ftl_m_dlog1p(double x, double xl, int corrected = 1) {
  int i = (int)(__ftl_m_high(x + 1.0) - 0x3fe6a09eu) >> 20;
  double s = __ftl_m_fromhigh(0x40100000u - ((unsigned)i << 20));
  double g = D(0.25, s, -1.0), z = __ftl_m_dbl(__ftl_m_dbits(x) - ((unsigned long long)(unsigned)i << 52));
  double f = g + z, fl = z - (f - g);
  double lo, u = __ftl_m_dlogm(f, &lo);
  if (corrected) fl = D(xl * 0.25, s, fl);
  return __ftl_m_dlogsum((double)i, u, D(fl, __ftl_m_drcp0(f + 1.0), lo));
}
__FTL_M double __ftl_m_dlog1prare(double x) {
  if (__ftl_m_dabs(x) < 1.0e-16) return x;
  return __ftl_m_deq(x, -1.0, -__FTL_INFD, D(x, __FTL_INFD, __FTL_INFD));
}
__FTL_D double __ftl_dev_log1p(double x) {
  const unsigned h = __ftl_m_high(x);
  if (__builtin_expect((h & 0x7fffffffu) < 0x3c900000u | (int)h >= 0x7ff00000 | h >= 0xbff00000u, 0))
    return __ftl_m_dlog1prare(x);
  return __ftl_m_dlog1p(x, 0.0, 0);
}

__FTL_D double __ftl_dev_powb(double y, double h, double l) {
  double n;
  const double t = h * y;
  l = __ftl_m_dsel((__ftl_m_high(t) & 0x7fffffffu) < 0x40900000u, D(l, y, D(h, y, -t)), 0.0);
  int i = __ftl_m_dround(t, 1.4426950408889634, &n);
  double r = D(n, -0.69314718055994529, t);
  r = r + D(n, -2.3190468138462996e-17, l);
  return __ftl_m_dexpend(t, 708.0, -746.0, 710.0, __ftl_m_dexpm1r(r) + 1.0, i);
}
__FTL_M double __ftl_m_dpowrare(double x, double y, double r) {
  double a = __ftl_m_dabs(x), b = __ftl_m_dabs(y);
  double g = y * 0.5, sum = x + y;
  unsigned whole = __ftl_m_drint(y) == y, odd = whole & __ftl_m_drint(g) != g, neg = __ftl_m_high(x) & (odd << 31);
  if (__ftl_m_dbits(a) - 1u >= 0x7fefffffffffffffull | b == __FTL_INFD) {
    r = __ftl_m_dbl(__ftl_m_dbits(a) ^ (y < 0.0 ? 0x7ff0000000000000ull : 0ull));
    if (b == __FTL_INFD) r = a == 1.0 ? 1.0 : (a > 1.0) == (y > 0.0) ? __FTL_INFD : 0.0;
  } else if (x < 0.0 & !whole) r = __builtin_nan("");
  r = __ftl_m_dnan(sum, __ftl_m_dnan(x, sum, __ftl_m_dnan(y, sum, r)), r);
  r = __ftl_m_dflip(r, neg);
  return __ftl_m_deq(x, 1.0, 1.0, __ftl_m_deq(y, 0.0, 1.0, r));
}
__FTL_D double __ftl_dev_pow(double x, double y) {
  if (__builtin_constant_p(x)) return __ftl_dev_powb(y, x, x) + __ftl_dev_exp2(y);
  double a = __ftl_m_dabs(x);
  double e, f = __ftl_m_dsplit(a, &e);
  double q = __ftl_m_drcp(f + 2.0), h = (f + f) * q, hl = D(-h, f, 2.0 * (f - h)) * q;
  double c = h * h, cl = D(h + h, hl, D(h, h, -c));
  double t = c * h, tl = D(cl, h, D(c, hl, D(c, h, -t)));
  double p = 1.0110185625203886e-6;
  Q(c, 4.0436059744146027e-6), Q(c, 1.8783071259942177e-5), Q(c, 8.8778201371894524e-5), Q(c, 0.00043402778607513106);
  Q(c, 0.0022321428569597496), Q(c, 0.012500000000001952), Q(c, -2.4807168066642002e-18);
  double u = 0.083333333333333329 + p, ul = p - (u - 0.083333333333333329);
  double v = t * u, vl = D(tl, u, D(t, ul, D(t, u, -v)));
  double m = e * 0.69314718055920821;
  double s = m + h, sl = h - (s - m);
  double w = s + v, wl = v - (w - s);
  sl = D(e, 7.3710025651677989e-13, sl + wl + vl + hl);
  h = w + sl;
  double l = sl - (h - w);
  t = h * y, l = D(l, y, D(h, y, -t));
  double n;
  int i = __ftl_m_dround(t, 1.4426950408889634, &n);
  double r = D(n, -0.69314718055994529, t);
  r = r + D(n, -2.3190468138462996e-17, l);
  r = __ftl_m_dexpend(t, 708.0, -746.0, 710.0, __ftl_m_dexpm1r(r) + 1.0, i);
  if (__builtin_expect(__ftl_m_high(x) - 1u >= 0x7fefffffu | !((__ftl_m_high(y) & 0x7fffffffu) < 0x7ff00000u), 0))
    r = __ftl_m_dpowrare(x, y, r);
  return r;
}
__FTL_M double __ftl_m_dcbrtn(double a, int inverse) {
  const unsigned h = __ftl_m_high(a) & 0x7fffffffu, i = __ftl_m_mulhi(h >> 20, 0x55555556u),
                 mh = h + 0x3ff00000u - i * 0x300000u;
  const double r = (double)__ftl_m_ex2(__ftl_m_lg2(__ftl_m_flt((mh << 3) + 0x40000000u)) * -0.333333343f);
  const double c = __ftl_m_dbl((unsigned long long)mh << 32 | (unsigned)__ftl_m_dbits(a)) * (r * r), e = D(-c, r, 1.0);
  const double w = inverse ? D(D(e, 0.22222222222222221, 0.33333333333333331) * e, r, r)
                           : D(D(e, 0.55555555555555558, 0.66666666666666663) * e, c, c);
  const unsigned to = inverse ? 0x15500000u - (i << 20) : (i << 20) - 0x15500000u;
  return __ftl_m_dbl((unsigned long long)(__ftl_m_high(w) + to) << 32 | (unsigned)__ftl_m_dbits(w));
}
extern "C" __device__ __attribute__((noinline)) inline double __ftl_m_dcbrtrare(double x, int inverse) {
  const double a = __ftl_m_dabs(x);
  if (__ftl_m_dbits(a) - 1u >= 0x000fffffffffffffull) return inverse ? 1.0 / x : x + x;
  return __ftl_m_dsign(__ftl_m_dcbrtn(a * 18014398509481984.0, inverse) * (inverse ? 262144.0 : 3.814697265625e-6), x);
}
#define __FTL_DCBRT(x, inverse) \
  if (__builtin_expect((__ftl_m_high(x) & 0x7fffffffu) - 0x00100000u >= 0x7fe00000u, 0)) \
    return __ftl_m_dcbrtrare(x, inverse); \
  return __ftl_m_dsign(__ftl_m_dcbrtn(x, inverse), x);
__FTL_D double __ftl_dev_cbrt(double x) { __FTL_DCBRT(x, 0) }
__FTL_D double __ftl_dev_rcbrt(double x) { __FTL_DCBRT(x, 1) }
__FTL_M double __ftl_m_dsqrtq(double a) {
  double q = a + 1.0e-300, v = __ftl_m_drsq0(q), e = D(-q * v, v, 1.0);
  v = D(D(e, 0.375, 0.5), e * v, v);
  double g = a * v;
  return D(D(-g, g, a), 0.5 * v, g);
}
__FTL_M double __ftl_m_dsqrtn(double a) {
  double v = __ftl_m_drsq0(a), e = D(-a * v, v, 1.0);
  v = D(D(e, 0.375, 0.5), e * v, v);
  double g = a * v;
  return D(D(-g, g, a), 0.5 * v, g);
}
__FTL_D double __ftl_dev_hypot(double x, double y) {
  double a = __ftl_m_dabs(x), b = __ftl_m_dabs(y), sum = a + b;
  double m = __ftl_m_dlt(a, b, b, a), n = __ftl_m_dlt(a, b, a, b);
  if (__builtin_expect(__ftl_m_high(m) - 0x20100000u < 0x3fc00000u, 1)) return __ftl_m_dsqrtn(D(m, m, n * n));
  double u =
      __ftl_m_fromhigh(__ftl_m_high(__ftl_m_dlt(m, 2.2250738585072014e-308, 2.2250738585072014e-308, m)) & 0x7ff00000u);
  double s = __ftl_m_fromhigh(0x7ff00000u - __ftl_m_high(u)), t = n * s;
  m = m * s;
  double r = __ftl_m_dsqrtq(D(m, m, t * t)) * 0.5 * u;
  r = __ftl_m_dnan(sum, sum, r);
  return __ftl_m_deq(a, __FTL_INFD, a, __ftl_m_deq(b, __FTL_INFD, b, r));
}
__FTL_D double __ftl_dev_sqrt(double x) { return __ftl_m_dsqrt(x); }

extern "C" __device__ __attribute__((noinline)) inline int __ftl_m_dreducebig(double x, double* r) {
  typedef unsigned long long u64;
  static const u64 two_over_pi[20] = {
      0, 0xa2f9836e4e441529, 0xfc2757d1f534ddc0, 0xdb6295993c439041, 0xfe5163abdebbc561,
      0xb7246e3a424dd2e0, 0x06492eea09d1921c, 0xfe1deb1cb129a73e, 0xe88235f52ebb4484, 0xe99c7026b45f7e41,
      0x3991d639835339f4, 0x9c845f8bbdf9283b, 0x1ff897ffde05980f, 0xef2f118b5a0a6d1f, 0x6d367ecf27cb09b7,
      0x4f463f669e5fea2d, 0x7527bac7ebe5f17b, 0x3d0739f78a5292ea, 0x6bfb5fb11f8d5d08, 0x56033046fc7b6bab};
  const u64 a = __ftl_m_dbits(x), m = (a & 0xfffffffffffffull) | 0x10000000000000ull;
  const unsigned at = (unsigned)(a >> 52 & 2047u) - 1075u - 2u + 64u, i = at >> 6, s = at & 63u;
  u64 w[3];
  for (unsigned k = 0; k < 3; ++k) w[k] = two_over_pi[i + k] << s | (two_over_pi[i + k + 1] >> 1) >> (63u - s);
  u64 l = m * w[1], h = m * w[0] + __ftl_m_mulhi64(m, w[1]);
  const u64 c = __ftl_m_mulhi64(m, w[2]);
  l += c, h += l < c;
  const int q = (int)(unsigned)(h >> 62) + (int)(h >> 61 & 1);
  const long long v = (long long)(h << 2 | l >> 62) >> 1;
  const unsigned long long rest = (h << 2 | l >> 62) << 63 | (l << 2) >> 1;
  const double f = (double)v;
  const double t = D((double)rest, 5.4210108624275222e-20, (double)(v - (long long)f));
  const double g = f + t, gl = t - (g - f);
  const double y = D(g, 1.7030607900432772e-19, D(gl, 1.7030607900432772e-19, g * 6.638823600814898e-36));
  *r = __ftl_m_dflip(y, (unsigned)(a >> 32));
  return a >> 63 ? -q : q;
}
__FTL_M double __ftl_m_dreduce(double x, int* q) {
  double n;
  int i = __ftl_m_dround(x, 0.63661977236758138, &n);
  double r = D(n, -1.2098925829609741e-32, D(n, -6.1232339957367648e-17, D(n, -1.5707963267948966, x)));
  double a = __ftl_m_dabs(x);
  if (__builtin_expect(a > 1073741824.0, 0)) {
    r = x * 0.0;
    if (a != __FTL_INFD) {
      double big;
      i = __ftl_m_dreducebig(x, &big), r = big;
    }
  }
  *q = i;
  return r;
}
__FTL_M double __ftl_m_dsinr(double r, double s) {
  double p = 1.5896806093707028e-10;
  Q(s, -2.505075258341094e-08), Q(s, 2.7557313604913934e-06), Q(s, -0.00019841269829346444),
      Q(s, 0.0083333333333214833);
  Q(s, -0.16666666666666627), Q(s, 0.0);
  return D(p, r, r);
}
__FTL_M double __ftl_m_dcosr(double s) {
  double p = -1.1358511353698475e-11;
  Q(s, 2.0875692285926561e-09), Q(s, -2.7557302928471472e-07), Q(s, 2.480158713838555e-05),
      Q(s, -0.0013888888888230631);
  Q(s, 0.041666666666658018), Q(s, -0.5);
  return D(p, s, 1.0);
}
__FTL_M double __ftl_m_dsinq(double r, int q) {
  const int c = q & 1;
  const double s = r * r;
#if __CUDA_ARCH__ == 700 || __CUDA_ARCH__ == 800 || __CUDA_ARCH__ == 900 || __CUDA_ARCH__ == 1000
  const double p = __ftl_m_dsel(c, __ftl_m_dcosr(s), __ftl_m_dsinr(r, s));
#else
  double p = __ftl_m_dsel(c, -1.1358511353698475e-11, 0.0);
  Q(s, __ftl_m_dsel(c, 2.0875692285926561e-09, 1.5896806093707028e-10)),
      Q(s, __ftl_m_dsel(c, -2.7557302928471472e-07, -2.505075258341094e-08));
  Q(s, __ftl_m_dsel(c, 2.480158713838555e-05, 2.7557313604913934e-06)),
      Q(s, __ftl_m_dsel(c, -0.0013888888888230631, -0.00019841269829346444));
  Q(s, __ftl_m_dsel(c, 0.041666666666658018, 0.0083333333333214833)), Q(s, __ftl_m_dsel(c, -0.5, -0.16666666666666627));
  Q(s, 0.0);
  r = __ftl_m_dsel(c, 1.0, r);
  p = D(p, r, r);
#endif
  return __ftl_m_dflip(p, (unsigned)q << 30);
}
__FTL_D void __ftl_dev_sincos(double x, double* sn, double* cs) {
  int q;
  const double r = __ftl_m_dreduce(x, &q);
  *sn = __ftl_m_dsinq(r, q), *cs = __ftl_m_dsinq(r, q + 1);
}
__FTL_D double __ftl_dev_sin(double x) {
  double s, c;
  __ftl_dev_sincos(x, &s, &c);
  return s;
}
__FTL_D double __ftl_dev_cos(double x) {
  double s, c;
  __ftl_dev_sincos(x, &s, &c);
  return c;
}
__FTL_M double __ftl_m_dsincospi(double x, int c) {
  double q = __ftl_m_drint(x + x);
  double r = __ftl_m_dsinq(D(q, -0.5, x) * 3.1415926535897931, (int)(long long)q + c), z = x * 0.0;
  if (c) return __ftl_m_dlt(__ftl_m_dabs(x), 4.0e18, r + 0.0, z + 1.0);
  return __ftl_m_dlt(__ftl_m_dabs(x), 4.0e18, __ftl_m_deq(__ftl_m_dtrunc(x), x, z, r), z);
}
__FTL_D double __ftl_dev_sinpi(double x) { return __ftl_m_dsincospi(x, 0); }
__FTL_D double __ftl_dev_cospi(double x) { return __ftl_m_dsincospi(x, 1); }

__FTL_D double __ftl_dev_tan(double x) {
  int q;
  double r = __ftl_m_dreduce(x, &q), s = r * r, p = 2.1042306347898403e-5;
  Q(s, -4.5646469030467693e-5), Q(s, 9.0929430748684886e-5), Q(s, -2.8053488313141357e-5), Q(s, 0.00013775496312755186);
  Q(s, 0.00022175817910439428), Q(s, 0.00059528486659256026), Q(s, 0.0014547031994431635), Q(s, 0.0035922985411448831);
  Q(s, 0.0088632180605019532), Q(s, 0.02186948969167532), Q(s, 0.053968253923019308), Q(s, 0.13333333333422717);
  Q(s, 0.33333333333332715);
  p = p * s;
  double t = D(p, r, r), l = D(p, r, r - t), v = -__ftl_m_drcp0(t), e = D(v, t, 1.0);
  v = D(D(e, e, e), v, v);
  v = D(D(v, t, 1.0) + v * l, v, v);
  return __ftl_m_dsel(q & 1, v, t);
}

__FTL_M double __ftl_m_dasin(double s) {
  double p = 0.031977177429619599;
  Q(s, -0.016320091669929541), Q(s, 0.019590136353837734), Q(s, 0.0065050510147098032), Q(s, 0.012174590717929536);
  Q(s, 0.013884403552209624), Q(s, 0.017359790305547945), Q(s, 0.02237175229179398), Q(s, 0.030381959380440259);
  Q(s, 0.044642856822358509), Q(s, 0.075000000003443007), Q(s, 0.16666666666665378);
  return p * s;
}
__FTL_D double __ftl_dev_asin(double x) {
  const double a = __ftl_m_dabs(x);
  const int high = a > 0.5;
  const double h = __ftl_m_dsel(high, D(a, -0.5, 0.5), x * x), p = __ftl_m_dasin(h);
  if (!high) return D(p, x, x);
  const double r = __ftl_m_dsqrtq(h) * -2.0;
  return __ftl_m_dsign((1.5707963267948966 + r) + D(p, r, 6.123233995736766e-17), x);
}
__FTL_D double __ftl_dev_acos(double x) {
  const double a = __ftl_m_dabs(x);
  const int high = a > 0.5;
  const double h = __ftl_m_dsel(high, D(a, -0.5, 0.5), x * x), p = __ftl_m_dasin(h);
  if (!high) return 1.5707963267948966 - (D(p, x, x) - 6.123233995736766e-17);
  double r = __ftl_m_dsqrtq(h);
  r = D(p, r, r);
  return x < 0.0 ? D(r, -2.0, 3.1415926535897931) : r + r;
}
__FTL_M double __ftl_m_datan(double a) {
  double s = a * a, p = -2.0258975404289526e-5;
  Q(s, 0.00022303174092356856), Q(s, -0.0011641319271834456), Q(s, 0.0038561770759844849), Q(s, -0.0091849864851872038);
  Q(s, 0.016978656645426471), Q(s, -0.025827448369106051), Q(s, 0.034068319906944311), Q(s, -0.040926683388691071);
  Q(s, 0.046739632285884194), Q(s, -0.052392377183722375), Q(s, 0.058773090158439491), Q(s, -0.066658606104017845);
  Q(s, 0.076922129668326303), Q(s, -0.090909012392158511), Q(s, 0.11111110679022139), Q(s, -0.14285714271346506);
  Q(s, 0.19999999999755255), Q(s, -0.3333333333333186);
  return D(p * s, a, a);
}
__FTL_D double __ftl_dev_atan(double x) {
  double a = __ftl_m_dabs(x), b = __ftl_m_dlt(a, 1.0e300, a, 1.0e300);
  double r = __ftl_m_datan(__ftl_m_dlt(1.0, a, __ftl_m_drcp(b), a));
  r = __ftl_m_dlt(1.0, a, D(2.031550453003284, 0.7732007464903248, -r), r);
  return __ftl_m_dsign(r, x);
}
__FTL_D double __ftl_dev_atan2(double y, double x) {
  double a = __ftl_m_dabs(x), b = __ftl_m_dabs(y);
  double m = __ftl_m_dlt(a, b, b, a), n = __ftl_m_dlt(a, b, a, b);
  double r = __ftl_m_datan(__ftl_m_deq(m, n, __ftl_m_deq(m, 0.0, 0.0, 1.0), n / m));
  const double quarters =
      __ftl_m_dlt(a, b, 2.031550453003284, __ftl_m_dsel((int)__ftl_m_high(x) >> 31, 4.063100906006568, 0.0));
  r = D(quarters, 0.7732007464903248, __ftl_m_dsel((int)(__ftl_m_high(x) ^ (a < b ? 0x80000000u : 0u)) >> 31, -r, r));
  return __ftl_m_dsign(r, y);
}

__FTL_M double __ftl_m_dhalfexp(double a) {
  double n;
  const int i = __ftl_m_dround(a, 1.4426950408889634, &n);
  const double p = __ftl_m_dexpm1r(D(n, -2.3190468138462996e-17, D(n, -0.69314718055994529, a))) + 1.0;
  if (__builtin_expect(!(__ftl_m_high(a) < __ftl_m_high(708.0)), 0))
    return 711.0 < a ? a * __FTL_INFD : __ftl_m_dscale(p, i - 1);
  return __ftl_m_dbl((unsigned long long)(__ftl_m_high(p) + ((unsigned)(i - 1) << 20)) << 32
                     | (unsigned)__ftl_m_dbits(p));
}
__FTL_M double __ftl_m_drcplim(double h) {
  const unsigned k = __ftl_m_high(h), l = k < 0x52b00000u ? k : 0x52b00000u;
  return __ftl_m_drcp(__ftl_m_dbl((unsigned long long)l << 32 | (unsigned)__ftl_m_dbits(h)));
}
__FTL_D double __ftl_dev_cosh(double x) {
  double h = __ftl_m_dhalfexp(__ftl_m_dabs(x));
  return D(0.25, __ftl_m_drcplim(h), h);
}
__FTL_D double __ftl_dev_sinh(double x) {
  const double a = __ftl_m_dabs(x);
  if (__ftl_m_high(a) < 0x3ff00000u) {
    double s = x * x, p = 7.7757065532852551e-13;
    Q(s, 1.6056686671170848e-10), Q(s, 2.5052130679933282e-8), Q(s, 2.7557319108466806e-6),
        Q(s, 0.00019841269841589272);
    Q(s, 0.0083333333333329151), Q(s, 0.16666666666666669);
    return D(p * s, x, x);
  }
  const double h = __ftl_m_dhalfexp(a);
  return __ftl_m_dsign(D(-0.25, __ftl_m_drcplim(h), h), x);
}
__FTL_D double __ftl_dev_tanh(double x) {
  const double a = __ftl_m_dabs(x);
  if (!(a >= 0.55)) {
    double s = x * x, p = -1.9212631006919647e-5;
    Q(s, 8.2869521378720453e-5), Q(s, -0.00023307724483619918), Q(s, 0.00058832807893042214),
        Q(s, -0.0014555154029589116);
    Q(s, 0.003592087915016104), Q(s, -0.0088632322104365193), Q(s, 0.021869488363162371), Q(s, -0.053968253963018124);
    Q(s, 0.13333333333325459), Q(s, -0.33333333333333293);
    return __ftl_m_dsign(D(p * s, a, a), x);
  }
  if (a > 20.0) return __ftl_m_dsign(1.0, x);
  double n;
  const int i = __ftl_m_dround(a, 2.8853900817779268, &n);
  const double e = __ftl_m_dexpm1r(D(n, -2.3190468138462996e-17, D(n, -0.69314718055994529, a + a)));
  const double k = __ftl_m_fromhigh(((unsigned)i << 20) + 0x3fe00000u);
  return __ftl_m_dsign(1.0 - __ftl_m_drcp(D(e, k, k + 0.5)), x);
}
extern "C" __device__ __attribute__((noinline)) inline double __ftl_m_dhyprare(double a) {
  return __ftl_m_high(a) < 0x3ff00000u ? a : __ftl_dev_log(a) + 0.69314718055994529;
}
__FTL_D double __ftl_dev_asinh(double x) {
  const double a = __ftl_m_dabs(x);
  if (__builtin_expect(__ftl_m_high(a) - 0x3bd00000u >= 0x43d00000u - 0x3bd00000u, 0))
    return __ftl_m_dsign(__ftl_m_dhyprare(a), x);
  const double u = a * a * __ftl_m_drcp(1.0 + __ftl_m_dsqrtn(D(a, a, 1.0))), t = a + u;
  return __ftl_m_dsign(__ftl_m_dlog1p(t, u - (t - a)), x);
}
__FTL_D double __ftl_dev_acosh(double x) {
  if (__builtin_expect(__ftl_m_high(x) - 0x3ff00000u >= 0x43d00000u - 0x3ff00000u, 0))
    return __ftl_m_dlt(x, 1.0, __builtin_nan(""), __ftl_m_dhyprare(x));
  const double t = x - 1.0, s = __ftl_m_dsqrtq(D(t, t, t + t)), u = t + s;
  return __ftl_m_dlog1p(u, t - (u - s));
}
__FTL_D double __ftl_dev_atanh(double x) {
  double a = __ftl_m_dabs(x);
  if (__builtin_expect(__ftl_m_high(a) >= 0x3ff00000u, 0))
    return __ftl_m_deq(a, 1.0, x * __FTL_INFD, __builtin_nan(""));
  double d = 1.0 - a, q = __ftl_m_drcp(d), t = (a + a) * q;
  return __ftl_m_dsign(0.5 * __ftl_m_dlog1p(t, D(-t, d, D(-t, 1.0 - d - a, a + a)) * q), x);
}

__FTL_D double __ftl_dev_erf(double x) {
  double a = __ftl_m_dabs(x), s = a * a, p = -7.5704132060205089e-10;
  Q(s, 1.3598209684802647e-8), Q(s, -1.6180058338793146e-7), Q(s, 1.6443679338637035e-6), Q(s, -1.4924430703483903e-5);
  Q(s, 0.00012055278842864284), Q(s, -0.00085483254353927634), Q(s, 0.0052239775958346189), Q(s, -0.026866170641869021);
  Q(s, 0.11283791670936538), Q(s, -0.37612638903183337), Q(s, 0.12837916709551256);
  double r = D(p, a, a);
  if (__ftl_m_high(a) >= 0x3ff00000u) {
    double b = __ftl_m_dsel(__ftl_m_high(a) < 0x40180000u, a, 6.0), n;
    p = -4.9274885279746146e-12;
    Q(b, 2.0445518482545976e-10), Q(b, -3.933572062864264e-9), Q(b, 4.6415826747942753e-8),
        Q(b, -3.7325303221726265e-7);
    Q(b, 2.1354201944974672e-6), Q(b, -8.6661591511291495e-6), Q(b, 2.2819469777075957e-5),
        Q(b, -2.0259510711750709e-5);
    Q(b, -0.00013506361337789195), Q(b, 0.00077066251218806461), Q(b, -0.0019159653885035251),
        Q(b, 0.00041064742813867863);
    Q(b, 0.018990165732337104), Q(b, -0.10270343306373651), Q(b, -0.63664363027435344), Q(b, -1.1283740890213019);
    Q(b, -5.0289349774207985e-7);
    int i = __ftl_m_dround(p, 1.4426950408889634, &n);
    p = __ftl_m_dexpm1r(D(n, -2.3190468138462996e-17, D(n, -0.69314718055994529, p)));
    s = __ftl_m_fromhigh(((unsigned)i << 20) + 0x3ff00000u);
    r = __ftl_m_dnan(x, x, D(-p, s, 1.0 - s));
  }
  return __ftl_m_dsign(r, x);
}
__FTL_M double __ftl_m_derfctail(double a, double low, int* i) {
  const double s = a * a;
  double q = __ftl_m_drcp(a + 4.0), t = (a - 4.0) * q;
  t = D(D(-t, a + 4.0, a - 4.0), q, t);
  double p = -8.3983317744014617e-9;
  Q(t, -8.0602853826152831e-9), Q(t, 1.016282494463104e-7), Q(t, 5.5340928772745401e-8), Q(t, -8.2036705248510724e-7);
  Q(t, 3.1355825619308638e-7), Q(t, 5.7094138364996831e-6), Q(t, -1.1234077495415346e-5), Q(t, -2.440044911954272e-5);
  Q(t, 0.00015062629357363871), Q(t, -0.00019925596529340284), Q(t, -0.00075777441294499592),
      Q(t, 0.0050319697812442757);
  Q(t, -0.016197733887697834), Q(t, 0.037167515565573447), Q(t, -0.066330365827263094), Q(t, 0.093732834996316655);
  Q(t, -0.10103906603561674), Q(t, 0.068097054254754708), Q(t, 0.015379652102607205), Q(t, -0.13962111684056297);
  Q(t, 1.2329951186255526);
  double d = D(a, 2.0, 1.0);
  q = __ftl_m_drcp(d);
  const double r = p * q;
  double c = D(-r, 1.0 - D(a, -2.0, d), D(-r, d, p)) * q, l = D(s, low * -2.0, D(-a, a, s)), n;
  *i = __ftl_m_dround(s, -1.4426950408889634, &n);
  double e = __ftl_m_dexpm1r(D(n, -2.3190468138462996e-17, D(n, -0.69314718055994529, -s)) + l);
  return r + D(r, e, D(c, e, c));
}
__FTL_M double __ftl_m_derfc(double x, double low) {
  const unsigned h = __ftl_m_high(x) & 0x7fffffffu;
  const double a = __ftl_m_dabs(x);
  double r;
  if (h < 0x3fde76c8u) {
    const double s = a * a;
    double p = 1.3598209684802647e-8;
    Q(s, -1.6180058338793146e-7), Q(s, 1.6443679338637035e-6), Q(s, -1.4924430703483903e-5),
        Q(s, 0.00012055278842864284), Q(s, -0.00085483254353927634), Q(s, 0.0052239775958346189),
        Q(s, -0.026866170641869021);
    Q(s, 0.11283791670936538), Q(s, -0.37612638903183337), Q(s, 0.12837916709551256);
    r = 1.0 - D(p, a, a);
  } else {
    int i;
    r = __ftl_m_derfctail(__ftl_m_dsel(h < 0x403c0000u, a, 28.0), low, &i);
    if (__builtin_expect(h >= 0x403a8000u, 0))
      r = __ftl_m_dnan(x, x, __ftl_m_dsel(h < 0x403c0000u, __ftl_m_dscale(r, i), 0.0));
    else
      r = __ftl_m_dbl((unsigned long long)(__ftl_m_high(r) + ((unsigned)i << 20)) << 32 | (unsigned)__ftl_m_dbits(r));
  }
  return __ftl_m_dsel((int)__ftl_m_high(x) < 0, 2.0 - r, r);
}
__FTL_D double __ftl_dev_erfc(double x) { return __ftl_m_derfc(x, 0.0); }
__FTL_D double __ftl_dev_normcdf(double x) {
  double z = x * -0.70710678118654757, e = D(x, -0.70710678118654757, -z);
  return 0.5 * __ftl_m_derfc(z, D(e, __ftl_m_drcp0(z), -6.835808657661922e-17));
}

extern "C" __device__ __attribute__((noinline)) inline double __ftl_m_dmodbig(double a, double b, unsigned* odd) {
  typedef unsigned long long u64;
  const u64 one = 1ull << 52;
  u64 ma = __ftl_m_dbits(a), mb = __ftl_m_dbits(b);
  int ea = (int)(ma >> 52), eb = (int)(mb >> 52);
  ma &= one - 1, mb &= one - 1;
  if (ea) ma |= one;
  else ea = 1;
  if (eb) mb |= one;
  else eb = 1;
  int n = ea - eb;
  u64 q = ma / mb;
  ma -= q * mb;
  while (n > 0) {
    const int k = n < 11 ? n : 11;
    ma <<= k, q = ma / mb, ma -= q * mb, n -= k;
  }
  *odd = (unsigned)q & 1u;
  return __ftl_m_dscale((double)ma, eb - 1075);
}
__FTL_M double __ftl_m_dmod(double a, double b, unsigned* odd) {
  if (a < b) return *odd = 0, a;
  if (__builtin_expect(!(a < 562949953421312.0 * b & a > 1.0e-270 & a < 1.0e300), 0)) {
    unsigned o;
    const double r = __ftl_m_dmodbig(a, b, &o);
    return *odd = o, r;
  }
  const double q = __ftl_m_dtrunc(a * __ftl_m_drcp(b) * 1.0000000000000009), r = D(-q, b, a);
  const int over = r < 0.0;
  *odd = ((unsigned)(int)(long long)q - (unsigned)over) & 1u;
  return __ftl_m_dsel(over, r + b, r);
}
__FTL_M int __ftl_m_dmodeasy(double a, double b) {
  const unsigned ha = __ftl_m_high(a), hb = __ftl_m_high(b);
  return (ha - 0x08000000u < 0x76000000u) & (hb < 0x7ff00000u) & ((int)(ha - hb) < 0x01000000);
}
extern "C" __device__ __attribute__((noinline)) inline double __ftl_m_dmodrare(double x, double y, int nearest) {
  const double a = __ftl_m_dabs(x), b = __ftl_m_dabs(y);
  if (!(a < __FTL_INFD) | !(b > 0.0)) return (x * y) * __builtin_nan("");
  unsigned odd;
  double r = __ftl_m_dmod(a, b, &odd);
  if (nearest & b != __FTL_INFD) {
    const double d = b - r;
    if (r > d | (r == d & odd != 0u)) r = -d;
  }
  return r;
}
__FTL_D double __ftl_dev_fmod(double x, double y) {
  const double a = __ftl_m_dabs(x), b = __ftl_m_dabs(y);
  double r;
  if (__builtin_expect(__ftl_m_dmodeasy(a, b), 1)) {
    const double q = __ftl_m_dtrunc(a * __ftl_m_fromhigh(__ftl_m_high(__ftl_m_drcp0(b)) + 4u));
    r = D(-q, b, a);
    r = __ftl_m_dsel(__ftl_m_high(r) >> 31, r + b, r);
  } else {
    r = __ftl_m_dmodrare(x, y, 0);
  }
  return __ftl_m_dsign(r, x);
}
__FTL_D double __ftl_dev_remainder(double x, double y) {
  const double a = __ftl_m_dabs(x), b = __ftl_m_dabs(y);
  double r;
  if (__builtin_expect(__ftl_m_dmodeasy(a, b), 1)) {
    const double q = __ftl_m_drint(a * __ftl_m_drcp0(b));
    r = D(-q, b, a);
    const double t = __ftl_m_dabs(r) + __ftl_m_dabs(r);
    if (__builtin_expect(t >= b, 0)) {
      if (t > b | ((int)q & 1) != 0) r -= __ftl_m_dsign(b, r);
    }
  } else {
    r = __ftl_m_dmodrare(x, y, 1);
  }
  return __ftl_m_dflip(r, __ftl_m_high(x));
}

__FTL_M double __ftl_m_derftail(double w, double most) {
  const double r = __ftl_m_dsqrtq(w);
  double v, p;
  if (w < 16.0) {
    v = r - 3.3125;
    p = -3.3312151267499555e-08;
    Q(v, 9.3030510352740098e-08), Q(v, 6.6704977837836178e-08), Q(v, -7.9397050455312139e-07),
        Q(v, 1.3847531864097404e-06);
    Q(v, 1.7786263649153933e-06), Q(v, -1.2530796246091458e-05), Q(v, 1.7916371884515372e-05),
        Q(v, 3.1937526303889822e-05);
    Q(v, -0.00017498530079808176), Q(v, 0.00024138743906095667), Q(v, 0.00033496729799943685),
        Q(v, -0.0022308559859316088);
    Q(v, 0.0054205700032075275), Q(v, -0.0090372229408874141), Q(v, 0.012186623721393916), Q(v, 0.82869503502937458);
    Q(v, 2.5910935388197442);
  } else if (w < 28.0) {
    v = r - 4.625;
    p = 2.3020357974825539e-09;
    Q(v, -2.8355228003898227e-09), Q(v, -5.0142416515106679e-09), Q(v, -1.0017698694403374e-09),
        Q(v, 4.4201629731422511e-08);
    Q(v, -1.0919216119616323e-07), Q(v, 8.1173156300504253e-08), Q(v, 4.8403967584497251e-07),
        Q(v, -2.6123752502439006e-06);
    Q(v, 7.7970602578134756e-06), Q(v, -1.754067339472996e-05), Q(v, 3.4705618844004118e-05),
        Q(v, -7.4861764798627071e-05);
    Q(v, 0.00020765831782871495), Q(v, -0.00062990339212959953), Q(v, 0.0011761532412859468), Q(v, 0.84009247848836888);
    Q(v, 3.688961453174548);
  } else if (w < 54.0 | most <= 54.0) {
    v = r - 6.3125;
    p = 2.179704664900046e-11;
    Q(v, -7.1240122096013379e-12), Q(v, -1.0362297733882599e-10), Q(v, 1.9862202493366317e-11),
        Q(v, 2.4236413440385894e-10);
    Q(v, -1.2343505727967178e-10), Q(v, -6.0207601043532521e-11), Q(v, -3.6785491933557035e-10),
        Q(v, 1.3702251138138956e-09);
    Q(v, -5.3517353657056871e-09), Q(v, 2.9845186522603983e-08), Q(v, -1.7788938761860342e-07),
        Q(v, 1.0303841857902218e-06);
    Q(v, -5.568289461228889e-06), Q(v, 2.6311735799371033e-05), Q(v, -8.5891138378155446e-05),
        Q(v, -0.00019185544512264222);
    Q(v, 0.84104012897935798), Q(v, 5.1080268246084461);
  } else if (w < 225.0) {
    v = r - 11.125;
    p = -1.0084486154253723e-21;
    Q(v, 8.4071320261536326e-21), Q(v, -5.1652033199896554e-20), Q(v, 8.0963675686827061e-19),
        Q(v, -9.3989042139975007e-18);
    Q(v, 9.7053569369626531e-17), Q(v, -1.0700091168550011e-15), Q(v, 1.1582238940809441e-14),
        Q(v, -1.2165483915177092e-13);
    Q(v, 1.2517211629668622e-12), Q(v, -1.2505179580707654e-11), Q(v, 1.1949589187039363e-10),
        Q(v, -1.0628571339794661e-09);
    Q(v, 8.2261172847499722e-09), Q(v, -4.2762356906080537e-08), Q(v, -1.9457890920255266e-07),
        Q(v, 1.1664980933164786e-05);
    Q(v, -0.00027233293526533915), Q(v, 0.83798050327061757), Q(v, 9.1481765344027188);
  } else {
    v = r - 23.875;
    p = -2.5037541329259795e-28;
    Q(v, 4.7405422034991747e-27), Q(v, -1.318026595221526e-26), Q(v, 5.6486605929371258e-25),
        Q(v, -2.5209603737364431e-23);
    Q(v, 4.6958071482706322e-22), Q(v, -7.9633980959243929e-21), Q(v, 1.414749619078359e-19),
        Q(v, -2.0459063399630189e-18);
    Q(v, 1.2088134994484323e-17), Q(v, 6.8023019868329311e-16), Q(v, -4.2047035869717954e-14),
        Q(v, 1.7002286692191339e-12);
    Q(v, -5.9656192121417722e-11), Q(v, 1.9565812917937892e-09), Q(v, -6.1993888457222862e-08),
        Q(v, 1.93699444527017e-06);
    Q(v, -6.0820984861486699e-05), Q(v, 0.8345300606386864), Q(v, 19.805006945253044);
  }
  return p;
}
__FTL_M double __ftl_m_derfw(double t) {
  double e, lo, u = __ftl_m_dlogm(__ftl_m_dsplitn(t, 0, &e), &lo);
  return -D(u, 1.4426950408889634, D(lo, 1.4426950408889634, e));
}
__FTL_M double __ftl_m_derfmid(double w) {
  double v = w - 3.75, p;
  p = -5.2248660575852605e-23;
  Q(v, 4.2001213650428406e-23), Q(v, 5.834856666642256e-21), Q(v, -1.8126786512395341e-20),
      Q(v, -3.298539528462421e-19);
  Q(v, 3.2371056637822541e-18), Q(v, 1.9844731124103269e-18), Q(v, -3.2164025888051668e-16),
      Q(v, 2.4611886868004144e-15);
  Q(v, 1.344809151942822e-14), Q(v, -3.6243427834779002e-13), Q(v, 1.4803528942899536e-12),
      Q(v, 2.6061244839538894e-11);
  Q(v, -3.6572105089904609e-10), Q(v, 2.2009224804387414e-10), Q(v, 3.7332852667929531e-08),
      Q(v, -3.4170194394120411e-07);
  Q(v, -1.1091391063641425e-06), Q(v, 4.9694361266668499e-05), Q(v, -0.00038849828441419373),
      Q(v, -0.0021801264807232074);
  Q(v, 0.17035785957566157), Q(v, 1.5258588084078137);
  return p;
}
__FTL_D double __ftl_dev_erfinv(double x) {
  const double t = D(-x, x, 1.0);
  if (__builtin_expect(!(t > 0.0), 0)) return x * (1.0 / (t == 0.0 ? 0.0 : __builtin_nan("")));
  const double w = __ftl_m_derfw(t);
  return x * (__builtin_expect(w < 7.5, 1) ? __ftl_m_derfmid(w) : __ftl_m_derftail(w, 54.0));
}
__FTL_D double __ftl_dev_erfcinv(double y) {
  double k = 0.0, t = (2.0 - y) * y;
  if (__builtin_expect(!(t > 1.0e-300), 0)) {
    if (!(t > 0.0)) return (1.0 - y) * (1.0 / (t == 0.0 ? 0.0 : __builtin_nan("")));
    t = 2.0 * y * 18014398509481984.0, k = 54.0;
  }
  const double w = __ftl_m_derfw(t) + k;
  return (1.0 - y) * (__builtin_expect(w < 7.5, 1) ? __ftl_m_derfmid(w) : __ftl_m_derftail(w, 1100.0));
}
__FTL_D double __ftl_dev_normcdfinv(double p) {
  return __ftl_dev_erfcinv(p + p) * -1.4142135623730951;
}

__FTL_D float __ftl_dev_fmaf(float a, float b, float c) { return F(a, b, c); }
__FTL_D double __ftl_dev_fma(double a, double b, double c) { return D(a, b, c); }
__FTL_D float __ftl_dev_fabsf(float x) { return __ftl_m_abs(x); }
__FTL_D double __ftl_dev_fabs(double x) { return __ftl_m_dabs(x); }
__FTL_D float __ftl_dev_fminf(float a, float b) { return __ftl_m_min(a, b); }
__FTL_D float __ftl_dev_fmaxf(float a, float b) { return __ftl_m_max(a, b); }
__FTL_D double __ftl_dev_fmin(double a, double b) { return __ftl_m_dmin(a, b); }
__FTL_D double __ftl_dev_fmax(double a, double b) { return __ftl_m_dmax(a, b); }
__FTL_D float __ftl_dev_fdimf(float a, float b) { return a <= b ? 0.0f : F(b, -1.0f, a); }
__FTL_D double __ftl_dev_fdim(double a, double b) { return a <= b ? 0.0 : a - b; }
__FTL_D float __ftl_dev_copysignf(float x, float y) { return __ftl_m_copysign(y, x); }
__FTL_D double __ftl_dev_copysign(double x, double y) { return __ftl_m_dcopysign(y, x); }
__FTL_D float __ftl_dev_roundf(float x) { return __ftl_m_trunc(x + __ftl_m_copysign(x, 0.49999997f)); }
__FTL_D double __ftl_dev_round(double x) { return __ftl_m_dtrunc(x + __ftl_m_dcopysign(x, 0.49999999999999994)); }
__FTL_D long __ftl_dev_lroundf(float x) { return (long)__ftl_dev_roundf(x); }
__FTL_D long __ftl_dev_lround(double x) { return (long)__ftl_dev_round(x); }
__FTL_D long long __ftl_dev_llroundf(float x) { return (long long)__ftl_dev_roundf(x); }
__FTL_D long long __ftl_dev_llround(double x) { return (long long)__ftl_dev_round(x); }
__FTL_D float __ftl_dev_modff(float x, float* whole) {
  const float t = __ftl_m_trunc(x);
  *whole = t;
  return __ftl_m_eq(t, x, __ftl_m_flt(__ftl_m_bits(x) & 0x80000000u), x - t);
}
__FTL_D int __ftl_dev_ilogbf(float x) {
  const unsigned a = __ftl_m_bits(__ftl_m_abs(x));
  const int e = a < 0x800000u ? -118 - __clz((int)a) : (int)(a >> 23) - 127, f = a == 0x7f800000u ? 0x7fffffff : e;
  return a - 1u >= 0x7f800000u ? (int)0x80000000 : f;
}
__FTL_D float __ftl_dev_nextafterf(float x, float y) {
  const int i = (int)__ftl_m_bits(x);
  float r = __ftl_m_flt((unsigned)(i + ((x < y) == (i >= 0) ? 1 : -1)));
  const float least = __ftl_m_eq(1.40129846e-45f, 0.0f, 1.17549435e-38f, 1.40129846e-45f);
  r = __ftl_m_eq(x, y, y, __ftl_m_eq(x, 0.0f, __ftl_m_copysign(y, least), r));
  return __ftl_m_nan(x, x + y, __ftl_m_nan(y, x + y, __ftl_m_max(r, r)));
}
__FTL_D double __ftl_dev_modf(double x, double* whole) {
  double t = __ftl_m_dtrunc(x);
  *whole = t;
  return __ftl_m_dnan(x, x, __ftl_m_dcopysign(x, __ftl_m_deq(t, x, 0.0, x - t)));
}
__FTL_D float __ftl_dev_ldexpf(float x, int n) {
  for (int k = 0; k < 2; ++k) {
    int d = n > 127 ? 127 : n < -126 ? -102 : 0;
    x *= __ftl_m_flt(((unsigned)d << 23) + 0x3f800000u), n -= d;
  }
  n = n > 127 ? 127 : n < -126 ? -126 : n;
  return x * __ftl_m_flt(((unsigned)n << 23) + 0x3f800000u);
}
__FTL_D double __ftl_dev_ldexp(double x, int n) {
  for (int k = 0; k < 2; ++k) {
    int d = n > 1023 ? 1023 : n < -1022 ? -969 : 0;
    x *= __ftl_m_fromhigh(((unsigned)d << 20) + 0x3ff00000u), n -= d;
  }
  n = n > 1023 ? 1023 : n < -1022 ? -1022 : n;
  return x * __ftl_m_fromhigh(((unsigned)n << 20) + 0x3ff00000u);
}
__FTL_D float __ftl_dev_scalbnf(float x, int n) { return __ftl_dev_ldexpf(x, n); }
__FTL_D double __ftl_dev_scalbn(double x, int n) { return __ftl_dev_ldexp(x, n); }
__FTL_M unsigned __ftl_m_unpack(float x, int* e) {
  int small = __ftl_m_abs(x) < 1.17549435e-38f;
  unsigned a = __ftl_m_bits(__ftl_m_sel(small, x * 8388608.0f, x));
  *e = (int)(a >> 23 & 255u) - (small ? 23 : 0);
  return a & 0x807fffffu;
}
__FTL_D float __ftl_dev_frexpf(float x, int* e) {
  int i;
  unsigned m = __ftl_m_unpack(x, &i);
  int plain = __ftl_m_bits(__ftl_m_abs(x)) - 1u < 0x7f7fffffu;
  *e = plain ? i - 126 : 0;
  return __ftl_m_sel(plain, __ftl_m_flt(m | 0x3f000000u), x + x);
}
__FTL_D float __ftl_dev_logbf(float x) {
  int i;
  __ftl_m_unpack(x, &i);
  float s = __ftl_m_eq(x, 0.0f, -__FTL_INF, x * x);
  return __ftl_m_sel(__ftl_m_bits(__ftl_m_abs(x)) - 1u < 0x7f7fffffu, (float)(i - 127), s);
}

#ifdef __CUDA_ARCH__
__FTL_D float __ftl_fast_sinf(float x) { return __ftl_m_fsin(x); }
__FTL_D float __ftl_fast_cosf(float x) { return __ftl_m_fcos(x); }
__FTL_D void __ftl_fast_sincosf(float x, float* s, float* c) { *s = __ftl_m_fsin(x), *c = __ftl_m_fcos(x); }
__FTL_D float __ftl_fast_tanf(float x) { return __ftl_m_fsin(x) / __ftl_m_fcos(x); }
__FTL_D float __ftl_fast_expf(float x) { return __ftl_m_fex2(x * 1.442695041f); }
__FTL_D float __ftl_fast_exp2f(float x) { return __ftl_m_fex2(x); }
__FTL_D float __ftl_fast_exp10f(float x) { return __ftl_m_fex2(x * 3.321928095f); }
__FTL_D float __ftl_fast_logf(float x) { return __ftl_m_flg2(x) * 0.6931471806f; }
__FTL_D float __ftl_fast_log2f(float x) { return __ftl_m_flg2(x); }
__FTL_D float __ftl_fast_log10f(float x) { return __ftl_m_flg2(x) * 0.3010299957f; }
__FTL_D float __ftl_fast_powf(float x, float y) { return __ftl_m_fex2(y * __ftl_m_flg2(x)); }
__FTL_D float __ftl_fast_tanhf(float x) { return __ftl_m_ftanh(x); }
__FTL_D float __ftl_fast_atan2f(float y, float x) { return __ftl_m_atan2(y, x, __ftl_m_fdiv); }
#endif

__FTL_M double __ftl_m_dlgamma(double a) {
  double p;
  double offset = a - 2.0, l = 0.0;
  if (a < 1.5 | a >= 3.0) {
    const int low = a < 0.5;
    l = __ftl_dev_log(__ftl_m_dsel(low, D(a, a, a), a));
    if (a >= 3.0) {
      const double y = __ftl_m_drcp(a), w = y * y;
      p = -0.062731666727153745;
      Q(w, 0.047533689574643649), Q(w, -0.018648131506910706), Q(w, 0.0057505974319140372),
          Q(w, -0.0018903374164188423);
      Q(w, 0.00084103313214114821), Q(w, -0.00059522690513878274), Q(w, 0.0007936507037069958),
          Q(w, -0.0027777777774958337);
      Q(w, 0.08333333333333319);
      return D(a - 0.5, l - 1.0, D(p, y, 0.41893853320467278));
    }
    offset = __ftl_m_dsel(low, a, a - 1.0);
  }
  const double t = offset - 0.25;
  p = -4.1974240508177291e-09;
  Q(t, 8.6434483634330656e-09), Q(t, -8.5104526043431616e-09), Q(t, 2.3658521650985252e-08),
      Q(t, -7.0899245965260993e-08);
  Q(t, 1.6563969332773009e-07), Q(t, -3.8804497643563394e-07), Q(t, 9.3910654766273919e-07),
      Q(t, -2.2841397381022596e-06);
  Q(t, 5.5841708696293327e-06), Q(t, -1.3771675053183136e-05), Q(t, 3.4336121324530498e-05),
      Q(t, -8.6805843830686457e-05);
  Q(t, 0.00022352009048160775), Q(t, -0.00059016567374022921), Q(t, 0.0016148854201502008),
      Q(t, -0.0046626266712185595);
  Q(t, 0.014688323717323742), Q(t, -0.054295403852150488), Q(t, 0.29223842821659285), Q(t, 0.49948685956958638);
  return D(p, offset, -l);
}
__FTL_D double __ftl_dev_lgamma(double x) {
  const double a = __ftl_m_dabs(x);
  if (!(a < __FTL_INFD)) return a;
  double r = __ftl_m_dlgamma(a);
  if (x <= 0.0) {
    if (__ftl_m_dtrunc(x) == x) return __FTL_INFD;
    r = a < 1.0e-17 ? -__ftl_dev_log(a)
                    : (1.1447298858494002 - __ftl_dev_log(a * __ftl_m_dabs(__ftl_dev_sinpi(a)))) - r;
  }
  return r;
}

__FTL_M double __ftl_m_dbesseltail(double x, int n, int second) {
  const double y = __ftl_m_drcp(x), w = y * y;
  double p, m;
  if (n) {
    p = -365560264.5511843;
    Q(w, 42462746.711086392), Q(w, -2387076.9286859944), Q(w, 93134.809549202735), Q(w, -3250.0493633194656);
    Q(w, 131.33399631494063), Q(w, -7.7354010394735484), Q(w, 0.8052891380068814), Q(w, -0.19335936630630451);
    Q(w, 0.18749999999658751), Q(w, 1.0000000000000002);
    m = p;
    p = 2890776.3425264731;
    Q(w, -282202.99816083856), Q(w, 14460.662644104428), Q(w, -611.51793983512459), Q(w, 30.405458663089259);
    Q(w, -2.3688074471485425), Q(w, 0.37089761787322945), Q(w, -0.16406249955623753), Q(w, 0.37499999999996031);
  } else {
    p = 397183493.88181186;
    Q(w, -42817336.718481429), Q(w, 2249289.9468071363), Q(w, -82740.066067642867), Q(w, 2747.7926571755565);
    Q(w, -105.88253445372982), Q(w, 5.8457068347638375), Q(w, -0.54284133040246663), Q(w, 0.10351562001649439);
    Q(w, -0.062499999998173544), Q(w, 0.99999999999999989);
    m = p;
    p = -2450865.925321714;
    Q(w, 237669.6912966246), Q(w, -12016.900293525214), Q(w, 494.35248168847164), Q(w, -23.286244397889931);
    Q(w, 1.6375564003356882), Q(w, -0.20956960598120897), Q(w, 0.065104166284446902), Q(w, -0.12499999999996582);
  }
  int q;
  double r = __ftl_m_dreduce(x, &q) - 0.78539816339744828;
  p = D(p, y, -3.061616997868383e-17);
  const int low = r < -0.78539816339744828;
  r += __ftl_m_dsel(low, 1.5707963267948966, 0.0);
  r += __ftl_m_dsel(low, p + 6.123233995736766e-17, p);
  r = __ftl_m_dsinq(r, q - low - n + 1 - second) * m * (__ftl_m_dsqrtq(y * 0.63661977236758138));
  return __ftl_m_dlt(x, __FTL_INFD, r, 0.0);
}
__FTL_D double __ftl_dev_j0(double x) {
  const double a = __ftl_m_dabs(x);
  if (a >= 8.0) {
    const double r = __ftl_m_dbesseltail(a, 0, 0);
    return r;
  }
  const double z = D(a, a, -64.0);
  double p = -3.2746602740889936e-34;
  Q(z, 1.5907493423529942e-31), Q(z, -1.3549096708968038e-28), Q(z, 8.3050383748805705e-26),
      Q(z, -4.3835489616306587e-23);
  Q(z, 1.9088379687615944e-20), Q(z, -6.7313752807713365e-18), Q(z, 1.8706695518908228e-15),
      Q(z, -3.954481995008566e-13);
  Q(z, 6.0575145723261855e-11), Q(z, -6.2620157171685043e-09), Q(z, 3.8928880863770033e-07),
      Q(z, -1.1646260988991339e-05);
  Q(z, 8.793873470842997e-05);
  return p * (((a - 2.4048255576957729) - -1.176691651530894e-16) * (a + 2.4048255576957729))
      * (((a - 5.5200781102863106) - 8.0885971461467223e-17) * (a + 5.5200781102863106));
}
__FTL_D double __ftl_dev_j1(double x) {
  const double a = __ftl_m_dabs(x);
  if (a >= 8.0) {
    const double r = __ftl_m_dbesseltail(a, 1, 0);
    return x < 0.0 ? -r : r;
  }
  const double z = D(a, a, -64.0);
  double p = 9.6734170200854616e-33;
  Q(z, -4.3005279838148176e-30), Q(z, 3.41498421071042e-27), Q(z, -1.9196911338429027e-24),
      Q(z, 9.2300783629687885e-22);
  Q(z, -3.6234712055073802e-19), Q(z, 1.1373515626696121e-16), Q(z, -2.7671913529937849e-14),
      Q(z, 5.0083104485345352e-12);
  Q(z, -6.3620935515919819e-10), Q(z, 5.1893759133383344e-08), Q(z, -2.3266977186248199e-06),
      Q(z, 4.0232757124382859e-05);
  return p * (((a - 3.8317059702075125) - -1.5269184090088067e-16) * (a + 3.8317059702075125))
      * (((a - 7.0155866698156188) - -9.4141656534103889e-17) * (a + 7.0155866698156188)) * x;
}
__FTL_D double __ftl_dev_y0(double x) {
  if (x >= 8.0) return __ftl_m_dbesseltail(x, 0, 1);
  double p;
  if (x >= 3.0) {
    const double t = x - 5.5;
    p = 2.9108499890177637e-20;
    Q(t, -1.7656960925157653e-19), Q(t, -1.594434334570472e-19), Q(t, 1.274845855099283e-18),
        Q(t, 1.3457954728290652e-17);
    Q(t, -8.2932001628938182e-17), Q(t, 2.6254821320331641e-16), Q(t, -1.451117858620667e-15),
        Q(t, 1.0251146410936063e-14);
    Q(t, -6.521153999609372e-14), Q(t, 2.4244991945803434e-13), Q(t, -3.4739253062205912e-14),
        Q(t, 3.023159581988862e-11);
    Q(t, -4.3819657275802775e-10), Q(t, -2.6460815957026095e-09), Q(t, 5.151380715199127e-08),
        Q(t, 3.5174626228784244e-07);
    Q(t, -5.452535782489792e-06), Q(t, -2.3531857263287249e-05), Q(t, 0.00033552805897536043),
        Q(t, 0.00093915569573345924);
    Q(t, -0.011556101062875138), Q(t, -0.012193177301705041), Q(t, 0.13877871182260279);
    return p * ((x - 3.957678419314858) - -1.0764340697562706e-16)
        * ((x - 7.0860510603017728) - -8.8352857230854081e-17);
  }
  const double v = x * 1.1190977808704887, u = (x - 0.89357696627916749) - 2.6596231539720385e-17, z = D(x, x, -9.0),
               i = __ftl_m_drcp(x);
  const double l =
      D(D(D(-v, 0.89357696627916749, x), i, -2.9763783695618787e-17), 1.0, __ftl_dev_log(v)) * 0.63661977236758138;
  p = 6.3961029246610621e-20;
  Q(z, -2.2998360632771781e-17), Q(z, 7.2868642798516384e-15), Q(z, -1.8054667257911095e-12),
      Q(z, 3.3918264891772839e-10);
  Q(z, -4.611243457044741e-08), Q(z, 4.2449261804447265e-06), Q(z, -0.0002384743227282752), Q(z, 0.006751267508136977);
  Q(z, -0.056509826420989548), Q(z, -0.26005195490193345);
  const double j = p;
  p = -1.3172271461245363e-19;
  Q(z, 4.5336837790600398e-17), Q(z, -1.3908931848759908e-14), Q(z, 3.3144959736359927e-12),
      Q(z, -5.9500768548255672e-10);
  Q(z, 7.6625149588480809e-08), Q(z, -6.60258972622097e-06), Q(z, 0.00034160168734599438), Q(z, -0.0087472269177711042);
  Q(z, 0.070396526173312254);
  if (!(x > 1.0e-290)) return x != 0.0 ? D(__ftl_dev_log(x), 0.63661977236758138, -0.073804295108687232) : -__FTL_INFD;
  return D(l, j, p * u * (x + 0.89357696627916749));
}
__FTL_D double __ftl_dev_y1(double x) {
  if (x >= 8.0) return __ftl_m_dbesseltail(x, 1, 1);
  double p;
  if (x >= 3.0) {
    const double t = x - 5.5;
    p = -2.2583128448287372e-20;
    Q(t, 9.1464680425264128e-20), Q(t, 3.6218807645201799e-19), Q(t, -7.82023228466205e-19),
        Q(t, -1.0231215415667314e-17);
    Q(t, 3.6595356377834469e-17), Q(t, -5.9784057431737306e-17), Q(t, 5.0877083261775487e-16),
        Q(t, -3.6313074156819134e-15);
    Q(t, 1.8564344526925005e-14), Q(t, -1.0612020091509392e-13), Q(t, 6.4731858778953099e-13),
        Q(t, -1.3760317280882545e-12);
    Q(t, -5.5334519121851725e-12), Q(t, -4.0234700697609168e-10), Q(t, 4.0544446378896975e-09),
        Q(t, 4.1889458507118426e-08);
    Q(t, -3.9938704605443776e-07), Q(t, -4.4029984084983088e-06), Q(t, 3.1342400059490912e-05),
        Q(t, 0.00026295076081034199);
    Q(t, -0.001296940389487249), Q(t, -0.0087771234770812074), Q(t, 0.022832573620582292), Q(t, 0.1091289651235328);
    return p * ((x - 5.4296810407941347) - 4.162514026670377e-16) * ((x - 8.5960058683311686) - 2.8415838340063664e-16);
  }
  const double v = x * 0.45513685813121108, u = (x - 2.1971413260310171) - -4.8259835876454966e-17, z = D(x, x, -9.0),
               i = __ftl_m_drcp(x);
  const double l =
      D(D(D(-v, 2.1971413260310171, x), i, 2.1964830074737615e-17), 1.0, __ftl_dev_log(v)) * 0.63661977236758138;
  p = -1.3063983373016723e-18;
  Q(z, 4.1293896752247691e-16), Q(z, -1.1660617971214958e-13), Q(z, 2.5276393474715242e-11),
      Q(z, -4.0701925024107273e-09);
  Q(z, 4.6112434350822079e-07), Q(z, -3.3959409447548069e-05), Q(z, 0.0014308459363656355), Q(z, -0.02700507003254983);
  Q(z, 0.1130196528419788);
  const double j = p * x;
  p = -5.8555636425494816e-21;
  Q(z, 1.5441448819808012e-18), Q(z, -5.4288039418338636e-16), Q(z, 1.4228062138048141e-13),
      Q(z, -2.8425757945554752e-11);
  Q(z, 4.1123797303785498e-09), Q(z, -4.0080012598753106e-07), Q(z, 2.3232681134507192e-05),
      Q(z, -0.0005952171415320557);
  Q(z, -0.0016459901651189835), Q(z, 0.18509909968469468);
  if (!(x > 1.0e-290)) return x < 0.0 ? __builtin_nan("") : -0.63661977236758138 / __ftl_m_dabs(x);
  return D(l, j, p * u * (x + 2.1971413260310171) * i);
}

__FTL_D unsigned long __ftl_dev___ftl_divlu(unsigned long u1, unsigned long u0, unsigned long v, unsigned long* r) {
  const unsigned long lo = 0xffffffffUL;
  int s = __builtin_clzll(v);
  v <<= s;
  unsigned long vn1 = v >> 32, vn0 = v & lo, un = u1 << s | (u0 >> 1) >> (63 - s), ul = u0 << s, q = 0;
  for (int k = 0; k < 2; k++) {
    unsigned long d = k ? ul & lo : ul >> 32, q1 = un / vn1, rh = un - q1 * vn1;
    while (q1 > lo || q1 * vn0 > (rh << 32 | d)) {
      q1--, rh += vn1;
      if (rh > lo) break;
    }
    un = (un << 32 | d) - q1 * v, q = q << 32 | q1;
  }
  *r = un >> s;
  return q;
}

#undef __FTL_INFD
#undef __FTL_INF
#undef F
#undef P
#undef D
#undef Q
#undef __FTL_M
#undef __FTL_D
#pragma pop_macro("P")
#pragma pop_macro("F")
#pragma pop_macro("D")
#pragma pop_macro("Q")
