// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

float sqrtf(float x) { return (float)sqrt((double)x); }
float fabsf(float x) {
  unsigned u = *(unsigned*)&x & 0x7fffffffu;
  return *(float*)&u;
}
static unsigned __ftl_f2u(float f) {
  union { float f; unsigned u; } v = {f};
  return v.u;
}
static float __ftl_u2f(unsigned u) {
  union { unsigned u; float f; } v = {u};
  return v.f;
}
double erf(double x);
double erfc(double x);
float exp10f(float x) { return (float)exp10((double)x); }
float erff(float x) { return __ftl_tinyf((float)erf((double)x)); }
float erfcf(float x) { return (float)erfc((double)x); }
float floorf(float x) { return (float)floor((double)x); }
float ceilf(float x) { return (float)ceil((double)x); }
float roundf(float x) { return (float)round((double)x); }
float truncf(float x) { return (float)trunc((double)x); }
float fmodf(float x, float y) { return (float)fmod(x, y); }
float hypotf(float x, float y) {
  if ((isinf(x) || isinf(y)) && !__ftl_issignalingf(x) && !__ftl_issignalingf(y)) return __builtin_inff();
  if (x != x || y != y) return x + y;
  return (float)sqrt((double)x * (double)x + (double)y * (double)y);
}
#ifdef __aarch64__
double __builtin_ftl_fminnum(double, double);
double __builtin_ftl_fmaxnum(double, double);
float fminf(float x, float y) { return (float)__builtin_ftl_fminnum(x, y); }
float fmaxf(float x, float y) { return (float)__builtin_ftl_fmaxnum(x, y); }
#else
//@cuda
float fminf(float x, float y) {
  if (y != y) return x;
  if (x != x) return y;
  return y < x ? y : x;
}
float fmaxf(float x, float y) {
  if (y != y) return x;
  if (x != x) return y;
  return y > x ? y : x;
}
//@else
float fminf(float x, float y) { return y != y || (x == x && x <= y) ? x : y; }
float fmaxf(float x, float y) { return y != y || (x == x && x >= y) ? x : y; }
//@end-cuda
#endif
float copysignf(float x, float y) { return __ftl_u2f((__ftl_f2u(x) & 0x7fffffffu) | (__ftl_f2u(y) & 0x80000000u)); }
long lroundf(float x) { return (long)round(x); }
__CORE double __ftl_erf_poly(const double* c, int n, double t, int hw) {
  double u = t * t, even = n & 1 ? c[--n] : 0, odd = 0;
  for (; n > 0; n -= 2) even = __MAD(even, u, c[n - 2]), odd = __MAD(odd, u, c[n - 1]);
  return __MAD(odd, t, even);
}
__CORE double __ftl_erf_near0(double x, double* lo, int hw) {
  const double* c = __ftl_erf_p;
  double sh = c[0], sl = c[1];
  if (fabs(x) >= 0x1p-260) {
    double y = x * x, ye = __FMA(x, x, -y), p = __ftl_erf_poly(c + 4, 11, y, hw);
    double m = c[2] * y, me = __FMA(c[2], y, -m);
    sh = __ftl_el_sum(c[0], m, &sl), sl += c[1] + me + c[2] * ye + c[3] * y + y * y * p;
  }
  double h = x * sh;
  *lo = __FMA(x, sh, -h) + x * sl;
  return h;
}
__CORE double __ftl_erfc_dd(double x, int* k, double* lo, int hw) {
  int i;
  double mid, ih;
  if (x < 6) i = (int)(x * 2) - 1, mid = i * 0.5 + 0.75, ih = 4;
  else if (x < 8) i = 11, mid = 7, ih = 1;
  else if (x < 12) i = 12, mid = 10, ih = 0.5;
  else if (x < 16) i = 13, mid = 14, ih = 0.5;
  else if (x < 24) i = 14, mid = 20, ih = 0.25;
  else i = 15, mid = 28, ih = 0.25;
  const double* c = __ftl_erfc_p + __ftl_erfc_at[i];
  double t = (x - mid) * ih, p = __ftl_erf_poly(c + 4, __ftl_erfc_at[i + 1] - __ftl_erfc_at[i] - 4, t, hw);
  double m = c[2] * t, me = __FMA(c[2], t, -m), fl, fh = __ftl_el_sum(c[0], m, &fl), el, e, r;
  fl += c[1] + me + c[3] * t + t * t * p;
  double q = x * x, qe = __FMA(x, x, -q);
  __U64 n = __ftl_el_exp(-q, -qe, __ftl_e_b, 0, &e, hw);
  *k = (int)n >> 8, r = __ftl_el_step(n & 255), r = __ftl_el_sum(r, r * e, &el);
  double h = r * fh;
  *lo = __FMA(r, fh, -h) + (r * fl + el * fh);
  return h;
}
__CORE double __ftl_erf(double x, int hw) {
  double ax = fabs(x), s = __builtin_copysign(1.0, x), l, h;
  if (x != x) return x + x;
  if (x == 0) return x;
  if (ax < 0x1p-900) {
    h = __ftl_erf_near0(x * 0x1p128, &l, hw);
    return __ftl_el_round_scaled(h, l, -128);
  }
  if (ax < 0.5) return h = __ftl_erf_near0(x, &l, hw), h + l;
  if (ax == __builtin_inf()) return s;
  if (ax >= 6) return s - s * __ftl_opaque(0x1p-60);
  int k;
  h = __ftl_erfc_dd(ax, &k, &l, hw);
  h = __ftl_el_ldexp(h, k), l = __ftl_el_ldexp(l, k);
  double r = 1 - h, rl = ((1 - r) - h) - l;
  return s * r + s * rl;
}
double erf(double x) { return __DISPATCH(__ftl_erf, x); }
__CORE double __ftl_erfc(double x, int hw) {
  double ax = fabs(x), l, h;
  if (x != x) return x + x;
  if (ax < 0x1p-60) return 1 - x;
  if (ax < 0x1p-5) {
    double v = x * x, xh = (float)x, xl = x - xh, r = 1 - xh * 0x1.20dd76p+0;
    double e = ((1 - r) - xh * 0x1.20dd76p+0) - xl * 0x1.20dd76p+0;
    return r + (e - x * (-0x1.f7ac925dca38bp-25 + 0x1.20dd750429b6dp+0 * v * (-0x1.5555555555555p-2 + v * (0x1.999999999999ap-4 + v * (-0x1.8618618618618p-6 + v * (0x1.2f684bda12f68p-8 + v * (-0x1.8d3018d3018d3p-11)))))));
  }
  if (ax < 0.5) {
    h = __ftl_erf_near0(x, &l, hw);
    double r = 1 - h;
    return r + (((1 - r) - h) - l);
  }
  if (ax == __builtin_inf()) return x > 0 ? 0 : 2;
  if (x <= -6) return 2 - __ftl_opaque(0x1p-60);
  if (x >= 0x1.b39dc41e48bfdp+4) return errno = 34, __ftl_uflow(0);
  int k;
  h = __ftl_erfc_dd(ax, &k, &l, hw);
  if (x < 0) {
    h = __ftl_el_ldexp(h, k), l = __ftl_el_ldexp(l, k);
    double r = 2 - h;
    return r + (((2 - r) - h) - l);
  }
  double r = __ftl_el_round_scaled(h, l, k);
  if (r < 0x1p-1022) errno = 34;
  return r;
}
double erfc(double x) { return __DISPATCH(__ftl_erfc, x); }
