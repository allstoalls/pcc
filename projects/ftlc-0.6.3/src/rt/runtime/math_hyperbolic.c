// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

__CORE double __ftl_hy_near(double h, double l, double r, int i, int odd, int hw) {
  const double* c = __ftl_hy_p[i];
  double r2 = r * r, p = r * __MAD(r2 * r2, __POLY4(c + 4), __POLY4(c));
  if (i < 4 && !odd) return __MAD(h, p, h);
  l = __MAD(h, p, l);
  return __ROUND(h, l);
}

__CORE void __ftl_hy_both(double x, double* s, double* sl, double* c, double* cl, int hw) {
  double n = __ftl_el_near(x * __FTL_E_K, hw), q = __MAD(n, -__FTL_E_LN2H, x), rl, dl, al, e, f;
  double r = __ftl_el_sum(q, -(n * __FTL_E_LN2L), &rl), r2 = r * r;
  __U64 k = __BITS(n + __SHIFT);
  double a = __ftl_el_step(k - 256), b = __ftl_el_step(-k - 256);
  double ar = a * __ftl_e2_rel[k & 255], br = b * __ftl_e2_rel[-k & 255];
  double d = __ftl_el_sum(a, -b, &dl), m = __ftl_el_sum(a, b, &al), p = m * r, pl = __FMA(m, r, -p);
  double sr = __MAD(r * r2, __MAD(r2, __ftl_em_p[2], __ftl_em_p[0]), rl), cr = r2 * __MAD(r2, __ftl_em_p[1], 0.5);
  *s = __ftl_el_sum(d, p, &e), *sl = __MAD(m, sr, __MAD(d, cr, e + (__MAD(al, r, pl) + dl + (ar - br))));
  *c = __ftl_el_sum(m, d * r, &f), *cl = __MAD(m, cr, __MAD(d, sr, f + (al + (ar + br))));
}
__EDGE double __ftl_hy_sinh_edge(double x, int what) {
  double ax = fabs(x), t;
  if (x != x) return x + x;
  if (ax < 1) return what == 1 ? 1.0 + 0x1p-60 * (x != 0) : __ftl_el_tiny(x, what ? -0x1p-60 : 0x1p-60);
  if (what == 2) return ax == __builtin_inf() ? __builtin_copysign(1.0, x) : x < 0 ? __ftl_opaque(0x1p-60) - 1.0 : 1.0 - __ftl_opaque(0x1p-60);
  if (ax == __builtin_inf()) return what ? ax : x;
  int k = ax > 711 ? 1 << 20 : (int)__ftl_el_exp(ax, 0, __ftl_e_b, 10, &t, 0);
  double r = ax > 711 ? __ftl_oflow(!what && x < 0) : __ftl_el_scaled(t, k - 256);
  if (ax > 711 || r == __builtin_inf()) errno = 34;
  if (!what && x < 0 && r == __builtin_inf()) return __ftl_oflow(1);
  return what || ax > 711 ? r : __builtin_copysign(r, x);
}
__CORE double __ftl_hy_sinh(double x, int what, int odd, int hw) {
  if (__OUTSIDE(x, 0x3e400000, what == 2 ? 0x40360000 : 0x40840000)) return __ftl_hy_sinh_edge(x, what);
  if (what != 1 && fabs(x) < (what ? 0.125 : 0.25)) return __ftl_hy_near(x, 0, x * x, what >> 1, odd, hw);
  double s, sl, c, cl;
  __ftl_hy_both(fabs(x), &s, &sl, &c, &cl, hw);
  if (what == 1) return __ROUND(c, cl);
  if (what == 2) c = __ftl_el_sum(c, cl, &cl), s = __ftl_el_quotient(s, sl, c, cl, &sl, hw);
  return __builtin_copysign(__ROUND(s, sl), x);
}
double sinh(double x) { return __DISPATCH(__ftl_hy_sinh, x, 0, 0); }
double cosh(double x) { return __DISPATCH(__ftl_hy_sinh, x, 1, 0); }
double tanh(double x) { return __DISPATCH(__ftl_hy_sinh, x, 2, 0); }

__EDGE double __ftl_hy_asinh_edge(double x, int what, int odd) {
  double ax = fabs(x), l;
  if (x != x) return x + x;
  if (what == 2 && ax > 1) return errno = 33, (x - x) / (x - x);
  if (what == 1 && x < 1) return errno = 33, __ftl_qnan_invalid();
  if (what == 2 && ax == 1) return errno = 34, x / __ftl_opaque(0.0);
  if (ax <= 1) return what == 1 ? 0.0 : __ftl_el_tiny(x, what ? 0x1p-60 : -0x1p-60);
  if (ax == __builtin_inf()) return x;
  ax = __ftl_el_log_parts(ax, 1, &l, 0);
  return __builtin_copysign(__ROUND(ax, l), x);
}
__CORE double __ftl_hy_asinh(double x, int what, int odd, int hw) {
  if (what == 1 ? __UNLIKELY(__BITS(x) - 0x3ff0000000000001ull >= 28ull << 52)
                : __OUTSIDE(x, 0x3e400000, what ? 0x3ff00000 : 0x41b00000))
    return __ftl_hy_asinh_edge(x, what, odd);
  double a = fabs(x), u, l, e;
  if (what != 1 && a < 0.125) return __ftl_hy_near(x, 0, x * x, 2 + what / 2, odd, hw);
  if (what == 1 && x < 1.03125) {
    u = __ftl_el_root(2.0 * (x - 1.0), 0, &l, hw);
    return __ftl_hy_near(u, l, x - 1.0, 4, odd, hw);
  }
  if (what == 2) {
    u = __ftl_el_sum(1.0, -a, &e), u = __ftl_el_quotient(a + a, 0, u, e, &l, hw);
  } else {
    double p = a * a, one = what ? -1.0 : 1.0, w = __ftl_el_sum(p > 1 ? p : one, p > 1 ? one : p, &e);
    double h = __ftl_el_root(w, e + __FMA(a, a, -p), &l, hw);
    u = __ftl_el_sum(what ? a : h, what ? h : a, &e) - 1.0, l += e;
  }
  u = __ftl_el_log1p(u, l, 1, &l, hw), u = __ROUND(u, l);
  return what == 1 ? u : __builtin_copysign(what ? 0.5 * u : u, x);
}
double asinh(double x) { return __DISPATCH(__ftl_hy_asinh, x, 0, 0); }
double acosh(double x) { return __DISPATCH(__ftl_hy_asinh, x, 1, 0); }
double atanh(double x) { return __DISPATCH(__ftl_hy_asinh, x, 2, 0); }

__CORE double __ftl_hy_log10(double x, int odd, int hw) {
  const double ih = 0x1.bcb7b1526e50ep-2, il = 0x1.95355baaafad4p-57;
  int k = 0;
  if (__UNLIKELY(__BITS(x) - 0x0010000000000000ull >= 0x7fe0000000000000ull)) {
    if (x != x || x == __builtin_inf()) return x + x;
    if (x <= 0) return x < 0 ? (errno = 33, __ftl_qnan_invalid()) : (errno = 34, -1.0 / __ftl_opaque(0.0));
    x *= 0x1p52, k = -52;
  }
  double l, h = __ftl_el_log_parts(x, k, &l, hw), p = h * ih;
  l = __FMA(h, ih, -p) + (h * il + l * ih);
  return __ROUND(p, l);
}
double log10(double x) { return __DISPATCH(__ftl_hy_log10, x, 0); }

__CORE double __ftl_hy_expf(double x, int f, int hw) {
  const double* c = __ftl_ef_p;
  double m = __MAD(x, __FTL_E_K, __SHIFT), r = __MAD(m - __SHIFT, -__FTL_E_LN2, x), r2 = r * r;
  __U64 k = __BITS(m);
  if (f == 3) {
    double s = __ftl_el_step(k);
    return __MAD(s, __MAD(r2, __POLY2(c + 1), r), s - 1.0);
  }
  double a = __ftl_el_step(k - 256), b = __ftl_el_step(-k - 256), d = a - b, s = a + b;
  double sr = __MAD(r * r2, c[2], r), cr = __MAD(r2, c[1], 1.0), h = __MAD(d, cr, s * sr), g = __MAD(s, cr, d * sr);
  return f == 0 ? h : f == 1 ? g : h / g;
}
__CORE double __ftl_hy_logf(double z, int hw) {
  __U64 i;
  const double* c = __ftl_lf_p;
  double n, r = __ftl_el_piece(z, 0, &n, &i, hw), r2 = r * r;
  return __MAD(r2, __MAD(r2, c[3], __POLY2(c + 1)), __MAD(n, __FTL_L_LN2, __ftl_l_tab[i][0]) + r);
}
#define __HYPERBOLIC(name, special, v, kernel, ...)                                   \
  __EDGE float __ftl_hy_##name##f_rare(float x) {                                     \
    return __ftl_tinyf((float)kernel((double)x, __VA_ARGS__, 0));                     \
  }                                                                                   \
  __CORE float __ftl_hy_##name##f(float x, int hw) {                                  \
    double t = (double)x, r;                                                          \
    unsigned a = __ABSF(x);                                                           \
    if (__UNLIKELY(special)) return __ftl_hy_##name##f_rare(x);                       \
    r = v;                                                                            \
    return __TIE(r, 0x100000) ? __ftl_hy_##name##f_rare(x) : (float)r;                \
  }                                                                                   \
  float name##f(float x) { return __DISPATCH(__ftl_hy_##name##f, x); }
__HYPERBOLIC(sinh, a - 0x39800000 >= 0x42b00000 - 0x39800000, __ftl_hy_expf(t, 0, hw), __ftl_hy_sinh, 0, 1)
__HYPERBOLIC(cosh, a - 0x39800000 >= 0x42b00000 - 0x39800000, __ftl_hy_expf(t, 1, hw), __ftl_hy_sinh, 1, 1)
__HYPERBOLIC(tanh, a - 0x39800000 >= 0x41100000 - 0x39800000, __ftl_hy_expf(t, 2, hw), __ftl_hy_sinh, 2, 1)
__HYPERBOLIC(expm1, a - 0x39800000 >= 0x42b00000 - 0x39800000, __ftl_hy_expf(t, 3, hw), __ftl_el_expm1, 1)
__HYPERBOLIC(log1p, a - 0x39800000 >= 0x7f800000 - 0x39800000 || t <= -1,
             __ftl_hy_logf(1.0 + t, hw), __ftl_el_log1p_of, 1)
__HYPERBOLIC(log10, a - 1 >= 0x7f7fffff || t < 0, 0x1.bcb7b1526e50ep-2 * __ftl_hy_logf(t, hw), __ftl_hy_log10, 1)
__HYPERBOLIC(asinh, a - 0x39800000 >= 0x7f800000 - 0x39800000,
             fabs(t) < 0.125 ? __ftl_hy_near(t, 0, t * t, 2, 0, hw)
                             : __builtin_copysign(__ftl_hy_logf(fabs(t) + __builtin_sqrt(__MAD(t, t, 1.0)), hw), t),
             __ftl_hy_asinh, 0, 1)
__HYPERBOLIC(acosh, __ftl_el_bitsf(x) - 0x3f800001 >= 0x7f800000 - 0x3f800001,
             __ftl_hy_logf(t + __builtin_sqrt(__MAD(t, t, -1.0)), hw), __ftl_hy_asinh, 1, 1)
__HYPERBOLIC(atanh, a - 0x39800000 >= 0x3f800000 - 0x39800000,
             fabs(t) < 0.125 ? __ftl_hy_near(t, 0, t * t, 3, 0, hw) : 0.5 * __ftl_hy_logf((1.0 + t) / (1.0 - t), hw),
             __ftl_hy_asinh, 2, 1)
