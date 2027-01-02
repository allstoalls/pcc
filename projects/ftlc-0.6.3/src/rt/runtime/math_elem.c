// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#define __U64 unsigned long long
#define __CORE __attribute__((always_inline)) static inline
#define __EDGE __attribute__((noinline)) static
#define __UNLIKELY(c) __builtin_expect(!!(c), 0)
#define __SIGN (1ull << 63)
#define __EXPONENT 0xfff0000000000000ull
#define __SHIFT 0x1.8p52
__CORE __U64 __ftl_el_bits(double d) { return (union { double d; __U64 u; }){.d = d}.u; }
__CORE double __ftl_el_dbl(__U64 u) { return (union { __U64 u; double d; }){.u = u}.d; }
__CORE unsigned __ftl_el_bitsf(float f) { return (union { float f; unsigned u; }){.f = f}.u; }
__CORE float __ftl_el_flt(unsigned u) { return (union { unsigned u; float f; }){.u = u}.f; }
#define __BITS(x) __ftl_el_bits(x)
#define __DBL(u) __ftl_el_dbl(u)
#define __HIGH(x) ((unsigned)(__BITS(x) >> 32) & 0x7fffffff)
#define __ABSF(x) (__ftl_el_bitsf(x) & 0x7fffffff)
#define __OUTSIDE(x, lo, hi) __UNLIKELY(__HIGH(x) - (lo) >= (hi) - (lo))
__CORE double __ftl_el_fma(double a, double b, double c, int hw) {
  return hw ? __builtin_ftl_fma(a, b, c) : __FTL_SW_FMA(a, b, c);
}
__CORE double __ftl_el_mad(double a, double b, double c, int hw) {
  return hw ? __builtin_ftl_fma(a, b, c) : a * b + c;
}
#define __FMA(a, b, c) __ftl_el_fma(a, b, c, hw)
#define __MAD(a, b, c) __ftl_el_mad(a, b, c, hw)
#define __POLY2(c) __MAD(r, (c)[1], (c)[0])
#define __POLY4(c) __MAD(r2, __POLY2((c) + 2), __POLY2(c))
#define __POLY5(c) __MAD(r2, __MAD(r2, (c)[4], __POLY2((c) + 2)), __POLY2(c))
#define __POLY6(c) __MAD(r2, __POLY4((c) + 2), __POLY2(c))
__CORE double __ftl_el_sum(double a, double b, double* l) {
  double s = a + b;
  *l = (a - s) + b;
  return s;
}
__CORE double __ftl_el_quotient(double a, double al, double b, double bl, double* l, int hw) {
  double i = 1.0 / b, q = a * i;
  *l = (__FMA(-q, b, a) + (al - q * bl)) * i;
  return q;
}
__CORE double __ftl_el_root(double a, double b, double* l, int hw) {
  double i = 0.5 / a, h = __builtin_sqrt(a), d = __FMA(-h, h, a) + b;
  if (!l) return __MAD(d, i * h, h);
  *l = d * (i * h);
  return h;
}
__CORE double __ftl_el_near(double x, int hw) {
  return hw || __FTL_HW_ROUND ? __builtin_ftl_round(x, 8) : (double)(long long)(x + __builtin_copysign(0.5, x));
}
#define __HAVE_FMA ((__builtin_ftl_isa() & 512) || (__ftl_fma_hw ? __ftl_fma_hw : __ftl_fma_check()) == 2)
#define __DISPATCH(f, ...) (__HAVE_FMA ? f(__VA_ARGS__, 1) : f(__VA_ARGS__, 0))
#define __FUNCTION(R, name, P, A, f, ...) __FTL_FMA_DISPATCH(R, name, P, A, f(__VA_ARGS__, 1), f(__VA_ARGS__, 0))

static double __ftl_el_odd(double h, double l) {
  double v = h + l, e = (h - v) + l;
  return e == 0 ? v : __DBL((__BITS(v) - ((e > 0) != (v > 0))) | 1);
}
#define __ROUND(h, l) (odd ? __ftl_el_odd(h, l) : (h) + (l))
#define __TIE(v, w) __UNLIKELY((unsigned)__BITS(v) * 8 + 0x80000000 + 8 * (w) < 16u * (w))

static double __ftl_el_p2(int e) { return __DBL((__U64)(e + 1023) << 52); }
static double __ftl_el_ldexp(double v, int e) {
  if (e > 1023) return v * __ftl_el_p2(e - 1023) * 0x1p1023;
  if (e < -1022) return v * 0x1p-600 * __ftl_el_p2(e + 600);
  return v * __ftl_el_p2(e);
}
static double __ftl_el_round_scaled(double h, double l, int e) {
  double r = __ftl_el_ldexp(h + l, e);
  if (fabs(r) >= 0x1p-1022) return r;
  __ftl_force_eval(__ftl_opaque(0x1p-1022) * 0x1p-1022);
  double a = __ftl_opaque(0x1.8p-53);
  if (1 + a == 1 || -1 - a == -1) return r;
  double d = (h - __ftl_el_ldexp(r, -e)) + l;
  if (fabs(d) > 0.5 * __ftl_el_ldexp(0x1p-1074, -e)) r += __builtin_copysign(0x1p-1074, d);
  return r;
}
static double __ftl_el_tiny(double x, double d) {
  if (fabs(x) >= 0x1p-960) return x + x * __ftl_opaque(d);
  if (fabs(x) >= 0x1p-1022) __ftl_force_eval(__ftl_opaque(1.0) + 0x1p-60);
  return __ftl_tiny(x);
}

__CORE __U64 __ftl_el_exp(double x, double xl, const double* B, int base, double* t, int hw) {
  double shift = base == 2 ? 0x1.8p44 : __SHIFT, m = base == 2 ? x + shift : __MAD(x, B[2], shift), n = m - shift;
  double r = base == 2 ? x - n : base ? __MAD(n, -B[4], __MAD(n, -B[3], x)) : __MAD(n, -B[3], x) + __MAD(n, -B[4], xl);
  double r2 = r * r;
  __U64 k = __BITS(m);
  *t = __MAD(r2, __POLY4(B + 6), (base ? r * B[5] : r) + __ftl_e2_rel[k & 255]);
  return k;
}
__CORE double __ftl_el_step(__U64 k) { return __DBL(__ftl_e2_val[k & 255] + (k << 44)); }
__EDGE double __ftl_el_scaled(double t, int k) {
  double v = __ftl_el_step(k & 255);
  return __ftl_el_round_scaled(v, v * t, k >> 8);
}
__EDGE double __ftl_el_exp_edge(double x, const double* B) {
  if (x != x) return x + x;
  if (fabs(x) < 0x1p-54) return 1.0 + (B[5] == 1.0 || fabs(x) < 0x1p-200 ? x : x * B[5]);
  if (x >= B[1]) return x == __builtin_inf() ? x : __ftl_oflow(0);
  if (x <= B[0]) return x == -__builtin_inf() ? 0.0 : __ftl_uflow(0);
  double t;
  __U64 k = __ftl_el_exp(x, 0, B, 10, &t, 0);
  return __ftl_el_scaled(t, (int)k);
}
__CORE double __ftl_el_exp_of(double x, const double* B, int base, unsigned top, int hw) {
  if (__OUTSIDE(x, 0x3c900000, top - (hw ? 0 : 0x20000))) return __ftl_el_exp_edge(x, B);
  double t, s = __ftl_el_step(__ftl_el_exp(x, 0, B, base, &t, hw));
  return __MAD(s, t, s);
}
__FUNCTION(double, exp, (double x), (x), __ftl_el_exp_of, x, __ftl_e_b, 1, 0x40862000)
__FUNCTION(double, exp2, (double x), (x), __ftl_el_exp_of, x, __ftl_e2_b, 2, 0x408ff000)
__FUNCTION(double, exp10, (double x), (x), __ftl_el_exp_of, x, __ftl_e10_b, 10, 0x40733000)

__EDGE double __ftl_el_expm1_edge(double x) {
  if (x != x) return x + x;
  if (fabs(x) < 0x1p-53) return __ftl_el_tiny(x, x < 0 ? -0x1p-60 : 0x1p-60);
  if (x < 0) return x == -__builtin_inf() ? -1.0 : __ftl_opaque(0x1p-60) - 1.0;
  return __ftl_el_exp_edge(x, __ftl_e_b);
}
__CORE double __ftl_el_expm1(double x, int odd, int hw) {
  if (__OUTSIDE(x, 0x3ca00000, 0x40862000) || __UNLIKELY(x < -38.0)) return __ftl_el_expm1_edge(x);
  double n = __ftl_el_near(x * __FTL_E_K, hw), q = __MAD(n, -__FTL_E_LN2H, x), rl, hl;
  double r = __ftl_el_sum(q, -(n * __FTL_E_LN2L), &rl), r2 = r * r;
  __U64 k = __BITS(n + __SHIFT);
  double s = __ftl_el_step(k), m = s - 1.0, b = m - s, ml = (s - (m - b)) - (1.0 + b);
  double p = s * r, pl = __FMA(s, r, -p), h = __ftl_el_sum(m, p, &hl);
  double t = __MAD(r2, __MAD(r, __POLY4(__ftl_em_p), 0.5), __MAD(__ftl_e2_rel[k & 255], r + 1.0, rl));
  t = __MAD(s, t, hl + (ml + pl));
  return __ROUND(h, t);
}
__FUNCTION(double, expm1, (double x), (x), __ftl_el_expm1, x, 0)

__CORE double __ftl_el_piece(double x, long long k, double* n, __U64* i, int hw) {
  __U64 ix = __BITS(x), o = ix - __FTL_L_OFF;
  *n = (double)(((long long)o >> 52) + k), *i = o >> 44 & 255;
  double z = __DBL(ix - (o & __EXPONENT)), v = __ftl_l_inv[*i];
  if (hw) return __FMA(z, v, -1.0);
  double zh = __DBL(__BITS(z) & ~0xffffffffull);
  return (zh * v - 1.0) + (z - zh) * v;
}
__CORE double __ftl_el_piecef(float x, double* n, unsigned* i, int hw) {
  unsigned ix = __ftl_el_bitsf(x), o = ix - ((unsigned)(__FTL_L_OFF >> 29) - (896u << 23));
  *n = (double)((int)o >> 23), *i = o >> 15 & 255;
  return __MAD((double)__ftl_el_flt(ix - (o & 0xff800000)), __ftl_l_inv[*i], -1.0);
}
__CORE double __ftl_el_log(double x, int k, int two, double* l, int hw) {
  __U64 i;
  double n, r = __ftl_el_piece(x, k, &n, &i, hw), r2 = r * r, q = r, ql, w, s;
  const double* T = two ? __ftl_l2_tab[i] : __ftl_l_tab[i];
  if (two) q = r * __FTL_IVLN2_H, ql = __MAD(r, __FTL_IVLN2_L, T[1]) + __FMA(r, __FTL_IVLN2_H, -q), w = n + T[0];
  else ql = __MAD(n, __FTL_L_LN2L, T[1]), w = __MAD(n, __FTL_L_LN2H, T[0]);
  s = w + q;
  double p = __POLY6(two ? __ftl_l2_p : __ftl_l_p);
  *l = __MAD(r2, p, ((w - s) + q) + ql);
  return s;
}
__CORE double __ftl_el_log_any(double x, int two, int odd) {
  if (x != x || x == __builtin_inf()) return x + x;
  if (x <= 0) return x < 0 ? (x - x) / (x - x) : -1.0 / __ftl_opaque(0.0);
  int small = x < 0x1p-1022;
  double l, h = __ftl_el_log(small ? x * 0x1p52 : x, small ? -52 : 0, two, &l, __FTL_IF_FMA(1, 0));
  return __ROUND(h, l);
}
__EDGE double __ftl_el_log_edge(double x) { return __ftl_el_log_any(x, 0, 0); }
__EDGE double __ftl_el_log2_edge(double x) { return __ftl_el_log_any(x, 1, 0); }
__CORE double __ftl_el_log_of(double x, int two, int hw) {
  if (__UNLIKELY(__BITS(x) - 0x0010000000000000ull >= 0x7fe0000000000000ull))
    return two ? __ftl_el_log2_edge(x) : __ftl_el_log_edge(x);
  double l, h = __ftl_el_log(x, 0, two, &l, hw);
  return h + l;
}
__FUNCTION(double, log, (double x), (x), __ftl_el_log_of, x, 0)
__FUNCTION(double, log2, (double x), (x), __ftl_el_log_of, x, 1)

__CORE double __ftl_el_log_sum(double n, __U64 i, double r, double rl, int pow, double* l, int hw) {
  const double *T = __ftl_l_tab[i], *c = (pow ? __ftl_ld_p : __ftl_l_p) + 1;
  double w = __MAD(n, __FTL_L_LN2H, T[0]), e = __MAD(n, __FTL_L_LN2L, T[1]), g = -0.5 * r, r2 = r * r, t, f, a;
  if (!pow) e += __MAD(rl, -r, rl);
  if (hw) {
    double v = __FMA(g, r, r);
    t = __ftl_el_sum(w, v, &f), f += __FMA(g, r, r - v);
  } else {
    double v = g * r, u = __ftl_el_sum(w, r, &a);
    t = __ftl_el_sum(u, v, &f), f += __FMA(g, r, -v) + a;
  }
  *l = __MAD(r * r2, pow ? __POLY6(c) : __POLY5(c), e) + f;
  return t;
}
__CORE double __ftl_el_log_parts(double x, int k, double* l, int hw) {
  __U64 i;
  double n, e, r = __ftl_el_piece(x, k, &n, &i, hw), h = __ftl_el_log_sum(n, i, r, 0, 1, &e, hw);
  return __ftl_el_sum(h, e, l);
}
__CORE double __ftl_el_log1p(double x, double xl, int two, double* l, int hw) {
  __U64 o = __BITS(1.0 + x) - __FTL_L_OFF, i = o >> 44 & 255;
  double s = __DBL(((const __U64*)__ftl_l_inv)[i] - (o & __EXPONENT)), p = s * x, pl = __FMA(s, x, -p);
  double rl, r = __ftl_el_sum(s - 1.0, p, &rl);
  double t = rl + (two ? __MAD(s, xl, pl) : pl), rs = r + t;
  return __ftl_el_log_sum((double)((long long)o >> 52), i, rs, (r - rs) + t, 0, l, hw);
}
__EDGE double __ftl_el_log1p_edge(double x, int odd) {
  if (x != x || x == __builtin_inf()) return x + x;
  if (x <= -1) return x < -1 ? __ftl_qnan_invalid() : -1.0 / __ftl_opaque(0.0);
  if (x < 1) return __ftl_el_tiny(x, x < 0 ? 0x1p-60 : -0x1p-60);
  if (x > 0x1p60) return __ftl_el_log_any(x, 0, odd);
  double l, h = __ftl_el_log_parts(x, 0, &l, 0);
  l += 1.0 / x;
  return __ROUND(h, l);
}
__CORE double __ftl_el_log1p_of(double x, int odd, int hw) {
  if (__OUTSIDE(x, 0x3ca00000, 0x42a00000) || __UNLIKELY(x <= -1)) return __ftl_el_log1p_edge(x, odd);
  double l, h = __ftl_el_log1p(x, 0, 0, &l, hw);
  return __ROUND(h, l);
}
__FUNCTION(double, log1p, (double x), (x), __ftl_el_log1p_of, x, 0)

__CORE __U64 __ftl_el_pow(double ax, int j, double y, double* e, double* t, int hw) {
  double hl, h = __ftl_el_log_parts(ax, j, &hl, hw);
  *e = y * h;
  return __ftl_el_exp(*e, __MAD(y, hl, __FMA(y, h, -*e)), __ftl_e_b, 0, t, hw);
}
__CORE double __ftl_el_pow_of(double ax, int j, double y, __U64 sign, int hw) {
  double e, t;
  __U64 k = __ftl_el_pow(ax, j, y, &e, &t, hw);
  if (__UNLIKELY(fabs(e) >= (hw ? 700.0 : 640.0))) {
    if (e > 710.0) return __ftl_oflow(sign != 0);
    if (e < -746.0) return __ftl_uflow(sign != 0);
    return __DBL(__BITS(__ftl_el_scaled(t, (int)k)) | sign);
  }
  double s = __DBL(__BITS(__ftl_el_step(k)) | sign);
  return __MAD(s, t, s);
}
static int __ftl_el_parity(double y) {
  __U64 u = __BITS(y);
  int e = (int)(u >> 52) & 0x7ff;
  if (e < 1023) return 0;
  if (e > 1075) return 2;
  __U64 one = 1ull << (1075 - e);
  return u & (one - 1) ? 0 : u & one ? 1 : 2;
}
__EDGE int __ftl_el_pow_special(double x, double y, double* r) {
  double ax = fabs(x), ay = fabs(y), inf = __builtin_inf();
  int odd = __builtin_signbit(x) ? __ftl_el_parity(y) : 2;
  double sg = odd == 1 ? -1.0 : 1.0;
  if (y == 0 || x == 1) *r = 1.0;
  else if (x != x || y != y) *r = x + y;
  else if (ay == inf) *r = ax == 1 ? 1.0 : (ax > 1) == (y > 0) ? inf : 0.0;
  else if (x == 0) *r = y > 0 ? sg * 0.0 : sg / __ftl_opaque(0.0);
  else if (ax == inf) *r = y > 0 ? sg * inf : sg * 0.0;
  else if (!odd) *r = (x - x) / (x - x);
  else return *r = sg, ax == 1 ? 0 : 1;
  return 0;
}
__EDGE double __ftl_el_pow_edge(double x, double y) {
  double ax = fabs(x), ay = fabs(y), sg;
  if (issignaling(x) || issignaling(y)) return x + y;
  if (!__ftl_el_pow_special(x, y, &sg)) return sg;
  int up = (ax > 1) == (y > 0), j = ax < 0x1p-1022 ? -54 : 0;
  if (ay >= 0x1p63) return up ? __ftl_oflow(sg < 0) : __ftl_uflow(sg < 0);
  if (ay < 0x1p-64) return sg * (1.0 + (up ? 0x1p-60 : -0x1p-60));
  return __ftl_el_pow_of(j ? ax * 0x1p54 : ax, j, y, sg < 0 ? __SIGN : 0, 0);
}
__CORE double __ftl_el_pow_xy(double x, double y, int hw) {
  if (__UNLIKELY(__BITS(x) - 0x0010000000000000ull >= 0x7fe0000000000000ull) || __OUTSIDE(y, 0x3bf00000, 0x43e00000))
    return __ftl_el_pow_edge(x, y);
  return __ftl_el_pow_of(x, 0, y, 0, hw);
}
__FUNCTION(double, pow, (double x, double y), (x, y), __ftl_el_pow_xy, x, y)

__EDGE int __ftl_el_reduce_far(double ax, double* r, double* rl) {
  __U64 u = __BITS(ax), m = (u & ~__EXPONENT) | 1ull << 52, p[3];
  int at = (int)(u >> 52) - 1075 + 63, w = at >> 6, s = at & 63;
  unsigned __int128 c = 0;
  for (int j = 2; j >= 0; j--) {
    c += (unsigned __int128)(__ftl_ipi[w + j] << s | __ftl_ipi[w + j + 1] >> 1 >> (63 - s)) * m;
    p[j] = (__U64)c, c >>= 64;
  }
  __int128 f = (__int128)((unsigned __int128)p[0] << 73 | (unsigned __int128)p[1] << 9 | p[2] >> 55) >> 1;
  long long fh = (long long)(f >> 64);
  double ah = (double)fh, a = ah * 0x1p64;
  double b = ((double)(fh - (long long)ah) * 0x1p64 + (double)(unsigned long long)f) + (double)(p[2] << 8) * 0x1p-64;
  a *= 0x1p-127, b *= 0x1p-127;
  double q = a * __FTL_S_P1;
  *r = __ftl_el_sum(q, (__FTL_SW_FMA(a, __FTL_S_P1, -q) + a * __FTL_S_P2) + b * __FTL_S_P1, rl);
  return ((int)(p[0] >> 55) + (f < 0)) & 511;
}
__CORE unsigned __ftl_el_reduce(double x, double* r, double* rl, int hw) {
  if (__UNLIKELY(__HIGH(x) >= 0x41500000)) {
    double h, l;
    int k = __ftl_el_reduce_far(fabs(x), &h, &l);
    *r = x < 0 ? -h : h, *rl = x < 0 ? -l : l;
    return x < 0 ? -k : k;
  }
  double n = __ftl_el_near(x * __FTL_S_K, hw), v = n * __FTL_S_P2, e;
  *r = __ftl_el_sum(__FMA(n, -__FTL_S_P1, x), -v, &e);
  *rl = e - __MAD(n, __FTL_S_P3, __FMA(n, __FTL_S_P2, -v));
  return (unsigned)__BITS(n + __SHIFT);
}
__CORE double __ftl_el_sin(unsigned k, double r, double rl, double* l, int hw) {
  const double *S = __ftl_s_tab[k & 255], *C = S + 256, *s = __ftl_s_p, *c = __ftl_c_p;
  double r2 = r * r, sr = __MAD(r * r2, __MAD(r2, __MAD(r2, s[2], s[1]), s[0]), rl);
  double cr = __MAD(r2, __MAD(r2, __MAD(r2, c[1], c[0]), -0.5), -r * rl);
  double p = C[0] * r, pl = __FMA(C[0], r, -p), e, h = __ftl_el_sum(S[0], p, &e);
  *l = __MAD(S[0], cr, __MAD(C[0], sr, e + (pl + __MAD(C[1], r, S[1]))));
  return h;
}
__CORE double __ftl_el_flip(double v, unsigned k) { return __DBL(__BITS(v) ^ (__U64)(k & 256) << 55); }
__EDGE double __ftl_el_sin_edge(double x, int what) {
  if (x - x != 0) {
    if (x == x) errno = 33;
    return x - x;
  }
  return what == 1 ? 1.0 - 0x1p-60 * (x != 0) : __ftl_el_tiny(x, what == 3 ? 0x1p-60 : -0x1p-60);
}
__CORE double __ftl_el_sin_of(double x, int what, double* cosine, int odd, int hw) {
  if (__OUTSIDE(x, 0x3e400000, 0x7ff00000)) {
    if (what == 2) *cosine = __ftl_el_sin_edge(x, 1);
    return __ftl_el_sin_edge(x, what);
  }
  double r, rl, l, cl;
  unsigned k = __ftl_el_reduce(x, &r, &rl, hw);
  if (what == 1) k += 128;
  double h = __ftl_el_sin(k, r, rl, &l, hw);
  if (what < 2) return __ftl_el_flip(__ROUND(h, l), k);
  double c = __ftl_el_sin(k + 128, r, rl, &cl, hw);
  if (what == 2) return *cosine = __ftl_el_flip(c + cl, k + 128), __ftl_el_flip(h + l, k);
  if (k & 128) c = -c, cl = -cl;
  c = __ftl_el_sum(c, cl, &cl), h = __ftl_el_quotient(h, l, c, cl, &l, hw);
  return __ROUND(h, l);
}
double __ftl_sincos2(double x, double* c) { return __DISPATCH(__ftl_el_sin_of, x, 2, c, 0); }
void sincos(double x, double* s, double* c) {
  double v;
  *s = __ftl_sincos2(x, &v);
  *c = v;
}
__FUNCTION(double, sin, (double x), (x), __ftl_el_sin_of, x, 0, 0, 0)
__FUNCTION(double, cos, (double x), (x), __ftl_el_sin_of, x, 1, 0, 0)
__FUNCTION(double, tan, (double x), (x), __ftl_el_sin_of, x, 3, 0, 0)

__CORE double __ftl_el_arc(const double (*T)[12], double q, double ql, double* l, int hw) {
  int i = (int)__MAD(q, 64.0, 0.5);
  double r = __MAD((double)i, -0x1p-6, q), r2 = r * r, e;
  const double* c = T[i];
  double p = c[2] * r, pl = __MAD(__MAD(c[4], r + r, c[2]), ql, __MAD(c[3], r, __FMA(c[2], r, -p)));
  double h = __ftl_el_sum(c[0], p, &e);
  *l = __MAD(r2, __MAD(r2, __POLY6(c + 6), __POLY2(c + 4)), e + (c[1] + pl));
  return h;
}
#define __TURN(m) (m) * __FTL_PI2_H, (m) * __FTL_PI2_L
__CORE double __ftl_el_turn(double a, double b, double h, double* l) {
  double e, t = __ftl_el_sum(a, -h, &e);
  *l = e + (b - *l);
  return t;
}
static double __ftl_el_right(double m) { return m * __FTL_PI2_H + __ftl_opaque(0x1p-60); }
__EDGE double __ftl_el_atan_edge(double x) {
  if (x != x) return x + x;
  return fabs(x) < 1 ? __ftl_el_tiny(x, -0x1p-60) : __builtin_copysign(__ftl_el_right(1), x);
}
__CORE double __ftl_el_atan(double x, int odd, int hw) {
  if (__OUTSIDE(x, 0x3e400000, 0x43b00000)) return __ftl_el_atan_edge(x);
  double ax = fabs(x), l, h;
  if (ax <= 1.0) {
    h = __ftl_el_arc(__ftl_at_tab, ax, 0, &l, hw);
  } else {
    double q = 1.0 / ax;
    h = __ftl_el_arc(__ftl_at_tab, q, __FMA(-q, ax, 1.0) * q, &l, hw), h = __ftl_el_turn(__TURN(1), h, &l);
  }
  return __builtin_copysign(__ROUND(h, l), x);
}
__FUNCTION(double, atan, (double x), (x), __ftl_el_atan, x, 0)
static double __ftl_el_atan2_edge(double y, double x);
static const double __ftl_el_turns[4][3] = {{__TURN(0), -1}, {__TURN(1), 1}, {__TURN(2), 1}, {__TURN(1), -1}};
__CORE double __ftl_el_atan2(double y, double x, int odd, int hw) {
  if (__OUTSIDE(x, 0x31000000, 0x4f000000) || __OUTSIDE(y, 0x31000000, 0x4f000000)) return __ftl_el_atan2_edge(y, x);
  double ax = fabs(x), ay = fabs(y), l;
  int up = ay > ax;
  const double* t = __ftl_el_turns[2 * (__BITS(x) >> 63) + up];
  double n = up ? ax : ay, d = up ? ay : ax, i = 1.0 / d, q = n * i;
  double h = __ftl_el_arc(__ftl_at_tab, q, __FMA(-q, d, n) * i, &l, hw);
  l *= t[2], h = __ftl_el_turn(t[0], t[1], h * t[2], &l);
  return __builtin_copysign(__ROUND(h, l), y);
}
__EDGE double __ftl_el_atan2_edge(double y, double x) {
  if (x != x || y != y) return x + y;
  double ax = fabs(x), ay = fabs(y), inf = __builtin_inf();
  int left = __builtin_signbit(x), apart = (int)(__HIGH(y) >> 20) - (int)(__HIGH(x) >> 20);
  if (ax == inf && ay == inf) return __builtin_copysign(__ftl_el_right(left ? 1.5 : 0.5), y);
  if (ay != 0 && (ax == 0 || apart > 70)) return __builtin_copysign(__ftl_el_right(1), y);
  if (ay == 0 || apart < -70) {
    if (left) return __builtin_copysign(__ftl_el_right(2), y);
    return ay == 0 || ax == inf ? __builtin_copysign(0.0, y) : __ftl_tiny(y / x);
  }
  double f = ax > 1 ? 0x1p-300 : 0x1p300;
  return __ftl_el_atan2(y * f, x * f, 0, 0);
}
__FUNCTION(double, atan2, (double y, double x), (y, x), __ftl_el_atan2, y, x, 0)

__EDGE double __ftl_el_asin_edge(double x, int co) {
  if (x != x) return x + x;
  if (fabs(x) > 1) return __ftl_qnan_invalid();
  if (fabs(x) < 1) return co ? __ftl_el_right(1) : __ftl_el_tiny(x, 0x1p-60);
  return !co ? __builtin_copysign(__ftl_el_right(1), x) : x > 0 ? 0.0 : __ftl_el_right(2);
}
__CORE double __ftl_el_asin_of(double x, int co, int odd, int hw) {
  if (__OUTSIDE(x, co ? 0x3c000000 : 0x3e400000, 0x3ff00000)) return __ftl_el_asin_edge(x, co);
  double ax = fabs(x), l, h;
  if (ax <= 0.5) {
    h = __ftl_el_arc(__ftl_as_tab, ax, 0, &l, hw);
    if (co) l = x < 0 ? -l : l, h = __ftl_el_turn(__TURN(1), x < 0 ? -h : h, &l);
  } else {
    double z = __MAD(ax, -0.5, 0.5), i = 0.5 / z, s = __builtin_sqrt(z);
    h = 2.0 * __ftl_el_arc(__ftl_as_tab, s, __FMA(-s, s, z) * (i * s), &l, hw), l *= 2.0;
    if (!co) h = __ftl_el_turn(__TURN(1), h, &l);
    else if (x < 0) h = __ftl_el_turn(__TURN(2), h, &l);
  }
  h = __ROUND(h, l);
  return co ? h : __builtin_copysign(h, x);
}
__FUNCTION(double, asin, (double x), (x), __ftl_el_asin_of, x, 0, 0)
__FUNCTION(double, acos, (double x), (x), __ftl_el_asin_of, x, 1, 0)

__CORE __U64 __ftl_el_cbrt_scale(__U64 ix, unsigned* j) {
  unsigned e = (unsigned)(ix >> 52 & 0x7ff) + 1977, q = e / 3;
  *j = e - 3 * q;
  return ((__U64)(q - 1000) << 52) + (ix & __SIGN);
}
__CORE double __ftl_el_cbrt(__U64 ix, unsigned j, double* l, int hw) {
  const double* c = __ftl_cb_tab[ix >> 48 & 15];
  double u = __DBL((ix & 0xffffffffffffull) | 0x3ffull << 52) - (1.0 + 0x1p-5);
  double v = __MAD(u, __MAD(u, c[2], c[1]), c[0]) * __ftl_cb_r[j];
  double m = __DBL((ix & ~__EXPONENT) | (__U64)(0x3ff + j) << 52);
  double d = __MAD(-m * v, v * v, 1.0);
  v = __MAD(v * d, __MAD(d, 0x1.c71c71c71c71cp-3, 0x1.5555555555555p-2), v);
  double v2 = v * v, y = m * v2, y2 = y * y, y2l = __FMA(y, y, -y2);
  *l = __MAD(-y2l, y, __FMA(-y2, y, m)) * (v2 * 0x1.5555555555555p-2);
  return y;
}
__CORE double __ftl_el_cbrt_of(double x, int hw) {
  __U64 ix = __BITS(x), small = 0;
  if (__OUTSIDE(x, 0x00100000, 0x7ff00000)) {
    if (x == 0 || __HIGH(x) >= 0x7ff00000) return x + x;
    ix = __BITS(x * 0x1p54), small = 18ull << 52;
  }
  unsigned j;
  __U64 e = __ftl_el_cbrt_scale(ix, &j) - small;
  double l, y = __ftl_el_cbrt(ix, j, &l, hw);
  return __DBL(__BITS(y + l) + e);
}
__FUNCTION(double, cbrt, (double x), (x), __ftl_el_cbrt_of, x)

__CORE double __ftl_el_hypot(double x, double y, double* l, int hw) {
  double p = x * x, q = y * y, pl = __FMA(x, x, -p), ql = __FMA(y, y, -q), e;
  double s = __ftl_el_sum(p > q ? p : q, p > q ? q : p, &e);
  return __ftl_el_root(s, e + (pl + ql), l, hw);
}
__EDGE double __ftl_el_hypot_edge(double x, double y) {
  double ax = fabs(x), ay = fabs(y), inf = __builtin_inf();
  if ((ax == inf && !issignaling(y)) || (ay == inf && !issignaling(x))) return inf;
  if (x != x || y != y) return x + y;
  double g = ax > ay ? ax : ay, t = ax > ay ? ay : ax;
  if (t == 0 || (int)(__HIGH(g) >> 20) - (int)(__HIGH(t) >> 20) > 60) return g + t;
  double f = g > 1 ? 0x1p-600 : 0x1p600, l, h = __ftl_el_hypot(g * f, t * f, &l, 0);
  return __ftl_el_round_scaled(h, l, g > 1 ? 600 : -600);
}
__CORE double __ftl_el_hypot_of(double x, double y, int hw) {
  if (__OUTSIDE(x, 0x33700000, 0x5f000000) || __OUTSIDE(y, 0x33700000, 0x5f000000)) return __ftl_el_hypot_edge(x, y);
  return __ftl_el_hypot(x, y, 0, hw);
}
__FUNCTION(double, hypot, (double x, double y), (x, y), __ftl_el_hypot_of, x, y)

__EDGE float __ftl_el_expf_rare(float x, const double* B) {
  if (__ABSF(x) >= 0x7f800000) return __ftl_el_bitsf(x) == 0xff800000 ? 0 : x + x;
  if ((double)x >= B[10]) return __ftl_oflowf(0);
  if ((double)x <= B[11]) return __ftl_uflowf(0);
  double t, s = __ftl_el_step(__ftl_el_exp((double)x, 0, B, 10, &t, 0));
  return (float)__ftl_el_odd(s, s * t);
}
__CORE float __ftl_el_expf(float x, int two, int hw) {
  const double *B = two ? __ftl_e2_b : __ftl_e_b, *c = two ? __ftl_e2f_p : __ftl_ef_p;
  if (__UNLIKELY(__ABSF(x) >= (two ? 0x42fc0000 : 0x42ae0000))) return __ftl_el_expf_rare(x, B);
  float m = x + 0x1.8p15f;
  double t = (double)x, n = __MAD(t, __FTL_E_K, __SHIFT);
  double r = two ? (double)(x - (m - 0x1.8p15f)) : __MAD(n - __SHIFT, -__FTL_E_LN2, t);
  double s = __ftl_el_step(two ? __ftl_el_bitsf(m) : __BITS(n));
  double v = __MAD(s, __MAD(r * r, __POLY2(c + 1), two ? r * c[0] : r), s);
  return __TIE(v, 0x1000) ? __ftl_el_expf_rare(x, B) : (float)v;
}
__FUNCTION(float, expf, (float x), (x), __ftl_el_expf, x, 0)
__FUNCTION(float, exp2f, (float x), (x), __ftl_el_expf, x, 1)

__EDGE float __ftl_el_logf_rare(float x) { return (float)__ftl_el_log_any((double)x, 0, 1); }
__EDGE float __ftl_el_log2f_rare(float x) { return (float)__ftl_el_log_any((double)x, 1, 1); }
__CORE float __ftl_el_logf(float x, int two, int hw) {
  if (__UNLIKELY(__ftl_el_bitsf(x) - 0x800000 >= 0x7f000000))
    return two ? __ftl_el_log2f_rare(x) : __ftl_el_logf_rare(x);
  unsigned i;
  const double* c = two ? __ftl_l2f_p : __ftl_lf_p;
  double n, r = __ftl_el_piecef(x, &n, &i, hw), r2 = r * r;
  double v = two ? __MAD(r, c[0], n + __ftl_l2f_tab[i]) : __MAD(n, __FTL_L_LN2, __ftl_l_tab[i][0]) + r;
  v = __MAD(r2, __MAD(r2, c[3], __POLY2(c + 1)), v);
  if (__TIE(v, 0x100000)) return two ? __ftl_el_log2f_rare(x) : __ftl_el_logf_rare(x);
  return (float)v;
}
__FUNCTION(float, logf, (float x), (x), __ftl_el_logf, x, 0)
__FUNCTION(float, log2f, (float x), (x), __ftl_el_logf, x, 1)

__EDGE float __ftl_el_powf_rare(float x, float y) {
  double sg, e, t;
  if (__ftl_issignalingf(x) || __ftl_issignalingf(y)) return x + y;
  if (!__ftl_el_pow_special((double)x, (double)y, &sg)) return (float)sg;
  double s = __ftl_el_step(__ftl_el_pow(fabs((double)x), 0, (double)y, &e, &t, 0));
  if (fabs(e) >= 110.0) return e > 0 ? __ftl_oflowf(sg < 0) : __ftl_uflowf(sg < 0);
  double l, h = __ftl_el_sum(s, s * t, &l);
  return (float)(sg * __ftl_el_odd(h, fabs(l) < h * 0x1p-60 ? 0 : l));
}
__CORE float __ftl_el_powf(float x, float y, int hw) {
  if (__UNLIKELY(__ftl_el_bitsf(x) - 0x800000 >= 0x7f000000 || __ABSF(y) >= 0x7f800000))
    return __ftl_el_powf_rare(x, y);
  unsigned i;
  const double* c = __ftl_e2f_p;
  double n, r = __ftl_el_piecef(x, &n, &i, hw), r2 = r * r, t = (double)y;
  double v = __MAD(t * r2, __POLY4(__ftl_l2_p), t * __MAD(r, __FTL_IVLN2_H, n + __ftl_l2f_tab[i]));
  if (__UNLIKELY(fabs(v) >= 126.0)) return __ftl_el_powf_rare(x, y);
  double m = v + 0x1.8p44;
  r = v - (m - 0x1.8p44);
  double s = __ftl_el_step(__BITS(m)), w = __MAD(s, __MAD(r * r, __POLY2(c + 1), r * c[0]), s);
  return __TIE(w, 0x8000) ? __ftl_el_powf_rare(x, y) : (float)w;
}
__FUNCTION(float, powf, (float x, float y), (x, y), __ftl_el_powf, x, y)

__EDGE float __ftl_el_sinf_rare(float x, int what) {
  if (x - x != 0) return x - x;
  if (!what && __ABSF(x) <= 0x800000) return x;
  return (float)__ftl_el_sin_of((double)x, what, 0, 1, 0);
}
__CORE unsigned __ftl_el_reducef(float x, double* r, double* rl, int hw) {
  double t = (double)x, n = __ftl_el_near(t * __FTL_S_K, hw);
  *r = __FMA(n, -__FTL_S_P1, t), *rl = __MAD(n, -__FTL_S_P2, *r);
  return (unsigned)__BITS(n + __SHIFT);
}
__CORE double __ftl_el_sinf_sum(unsigned k, double r, double rl, int hw) {
  const double *S = __ftl_s_tab[k & 255], *C = S + 256, *c = __ftl_sf_p;
  double r2 = r * r;
  return __MAD(C[0], __MAD(r * r2, c[0], rl), __MAD(S[0], r2 * c[1], S[0]));
}
__CORE float __ftl_el_sinf_at(float x, int what, unsigned k, double r, double rl, int hw) {
  k += 128 * what;
  double v = __ftl_el_sinf_sum(k, r, rl, hw);
  return __TIE(v, 0x30000) ? __ftl_el_sinf_rare(x, what) : (float)__ftl_el_flip(v, k);
}
__CORE float __ftl_el_sinf(float x, int what, float* cosine, int hw) {
  if (__UNLIKELY(__ABSF(x) - 0x39800000 >= 0x4a800000 - 0x39800000)) {
    if (what == 2) *cosine = __ftl_el_sinf_rare(x, 1);
    return __ftl_el_sinf_rare(x, what & 1);
  }
  double r, rl;
  unsigned k = __ftl_el_reducef(x, &r, &rl, hw);
  if (what == 2) *cosine = __ftl_el_sinf_at(x, 1, k, r, rl, hw);
  return __ftl_el_sinf_at(x, what & 1, k, r, rl, hw);
}
__CORE __U64 __ftl_el_sincosf(float x, int hw) {
  float c, s = __ftl_el_sinf(x, 2, &c, hw);
  return (__U64)__ftl_el_bitsf(c) << 32 | __ftl_el_bitsf(s);
}
__FUNCTION(__U64, __ftl_sincosf2, (float x), (x), __ftl_el_sincosf, x)
__FUNCTION(float, sinf, (float x), (x), __ftl_el_sinf, x, 0, 0)
__FUNCTION(float, cosf, (float x), (x), __ftl_el_sinf, x, 1, 0)
void sincosf(float x, float* s, float* c) {
  __U64 v = __ftl_sincosf2(x);
  *s = __ftl_el_flt((unsigned)v), *c = __ftl_el_flt((unsigned)(v >> 32));
}

__EDGE float __ftl_el_tanf_rare(float x) { return __ftl_tinyf((float)__ftl_el_sin_of((double)x, 3, 0, 1, 0)); }
__CORE float __ftl_el_tanf(float x, int hw) {
  if (__UNLIKELY(__ABSF(x) - 0x39800000 >= 0x4a800000 - 0x39800000)) return __ftl_el_tanf_rare(x);
  double r, rl;
  unsigned k = __ftl_el_reducef(x, &r, &rl, hw);
  double v = __ftl_el_sinf_sum(k, r, rl, hw) / __ftl_el_sinf_sum(k + 128, r, rl, hw);
  return __TIE(v, 0x60000) ? __ftl_el_tanf_rare(x) : (float)(k & 128 ? -v : v);
}
__FUNCTION(float, tanf, (float x), (x), __ftl_el_tanf, x)

__EDGE float __ftl_el_atanf_rare(float x) { return __ftl_tinyf((float)__ftl_el_atan((double)x, 1, 0)); }
__EDGE float __ftl_el_atan2f_rare(float y, float x) {
  return __ftl_tinyf((float)__ftl_el_atan2((double)y, (double)x, 1, 0));
}
__CORE double __ftl_el_arcf(double q, int hw) {
  int i = (int)__MAD(q, 64.0, 0.5);
  const double* c = __ftl_at_tab[i];
  double r = __MAD((double)i, -0x1p-6, q), r2 = r * r;
  return __MAD(r2, __POLY4(c + 4), __MAD(r, c[2], c[0]));
}
__CORE float __ftl_el_atanf(float x, int hw) {
  if (__UNLIKELY(__ABSF(x) - 0x39800000 >= 0x4c800000 - 0x39800000)) return __ftl_el_atanf_rare(x);
  double a = fabs((double)x), v = a <= 1 ? __ftl_el_arcf(a, hw) : __FTL_PI2_H - __ftl_el_arcf(1.0 / a, hw);
  return __TIE(v, 0x10000) ? __ftl_el_atanf_rare(x) : (float)__builtin_copysign(v, (double)x);
}
__FUNCTION(float, atanf, (float x), (x), __ftl_el_atanf, x)
__CORE float __ftl_el_atan2f(float y, float x, int hw) {
  if (__UNLIKELY(__ABSF(x) - 1 >= 0x7f7fffff || __ABSF(y) - 1 >= 0x7f7fffff)) return __ftl_el_atan2f_rare(y, x);
  double ax = fabs((double)x), ay = fabs((double)y);
  int up = ay > ax;
  const double* t = __ftl_el_turns[2 * (__ftl_el_bitsf(x) >> 31) + up];
  double v = __MAD(-t[2], __ftl_el_arcf((up ? ax : ay) / (up ? ay : ax), hw), t[0]);
  return v < 0x1p-126 || __TIE(v, 0x10000) ? __ftl_el_atan2f_rare(y, x) : (float)__builtin_copysign(v, (double)y);
}
__FUNCTION(float, atan2f, (float y, float x), (y, x), __ftl_el_atan2f, y, x)

__EDGE float __ftl_el_asinf_rare(float x, int co) { return __ftl_tinyf((float)__ftl_el_asin_of((double)x, co, 1, 0)); }
__CORE float __ftl_el_asinf(float x, int co, int hw) {
  if (__UNLIKELY(__ABSF(x) - 0x39800000 >= 0x3f800000 - 0x39800000)) return __ftl_el_asinf_rare(x, co);
  double t = (double)x, s = t, r;
  int far = __ABSF(x) > 0x3f000000;
  if (far) r = 0.5 - 0.5 * fabs(t), s = __builtin_sqrt(2.0 - 2.0 * fabs(t));
  else r = t * t;
  const double* c = __ftl_asf_p;
  double r2 = r * r, p = __MAD(r2 * r2, __MAD(r2, c[6], __POLY2(c + 4)), __POLY4(c)), v = __MAD(s * r, p, s);
  if (co) v = !far ? __FTL_PI2_H - v : x > 0 ? v : 2 * __FTL_PI2_H - v;
  else if (far) v = __builtin_copysign(__FTL_PI2_H - v, t);
  return __TIE(v, 0x100000) ? __ftl_el_asinf_rare(x, co) : (float)v;
}
__FUNCTION(float, asinf, (float x), (x), __ftl_el_asinf, x, 0)
__FUNCTION(float, acosf, (float x), (x), __ftl_el_asinf, x, 1)

__CORE float __ftl_el_cbrtf(float x, int hw) {
  if (__UNLIKELY(__ABSF(x) - 1 >= 0x7f7fffff)) return x + x;
  unsigned j;
  __U64 ix = __BITS((double)x), e = __ftl_el_cbrt_scale(ix, &j);
  const double* c = __ftl_cbf_tab[ix >> 48 & 15];
  double r = __DBL((ix & 0xffffffffffffull) | 0x3ffull << 52) - (1.0 + 0x1p-5), r2 = r * r;
  double y = __POLY6(c) * __ftl_cbf_r[j];
  return __TIE(y, 0x4000) ? (float)cbrt((double)x) : (float)__DBL(__BITS(y) + e);
}
__FUNCTION(float, cbrtf, (float x), (x), __ftl_el_cbrtf, x)
