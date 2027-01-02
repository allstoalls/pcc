// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@expand
#define __FTL_CDIV(T, S, C, MK, HALF, MIN, LOW, BE, BEXP) \
 \
static int __ftl_cdiv_in##S(T v) { \
  T m = fabs##S(v); \
  return m <= 0x1p250 && (m >= 0x1p-250 || m == 0); \
} \
static C __ftl_cdiv_k##S(T a, T b, T c, T d) { \
  int sw = fabs##S(d) > fabs##S(c), e = 0, k, i; \
  T p = sw ? b : a, q = sw ? -a : b, g = sw ? d : c, h = sw ? -c : d, ab, cd, x[2], r, t, u, v; \
  if (__ftl_cdiv_in##S(a) && __ftl_cdiv_in##S(b) && __ftl_cdiv_in##S(c) && __ftl_cdiv_in##S(d) && g != 0) \
    return r = h / g, t = g + h * r, MK((p + q * r) / t, (q - p * r) / t); \
  ab = fmax##S(fabs##S(a), fabs##S(b)), cd = fmax##S(fabs##S(c), fabs##S(d)); \
  if (ab >= HALF) p *= 0.5, q *= 0.5, ab *= 0.5, e = 1; \
  if (cd >= HALF) g *= 0.5, h *= 0.5, cd *= 0.5, e -= 1; \
  if (ab <= LOW) p *= BE, q *= BE, ab *= BE, e -= BEXP; \
  if (cd <= LOW) g *= BE, h *= BE, cd *= BE, e += BEXP; \
  if (ab != 0 && ab < cd * 0.25 && isfinite(cd) && (k = ilogb##S(cd) - ilogb##S(ab) - 2) > 0) \
    p = ldexp##S(p, k), q = ldexp##S(q, k), e -= k; \
  r = h / g, t = g + h * r; \
  for (i = 0; i < 2; i++) \
    u = i ? q : p, v = i ? -p : q, \
    x[i] = fabs##S(r) < MIN ? (u + (isinf(v / g) ? v * h / g : h * (v / g))) / t \
         : v * r != 0 || v == 0 ? (u + v * r) / t : u / t + v / t * r; \
  if (isnan(x[0]) && isnan(x[1])) { \
    T inf = __builtin_inf(); \
    if (c == 0 && d == 0 && (!isnan(a) || !isnan(b))) { \
      x[0] = copysign##S(inf, c) * a, x[1] = copysign##S(inf, c) * b; \
    } else if ((isinf(a) || isinf(b)) && isfinite(c) && isfinite(d)) { \
      a = copysign##S(isinf(a) ? 1 : 0, a), b = copysign##S(isinf(b) ? 1 : 0, b); \
      x[0] = inf * (a * c + b * d), x[1] = inf * (b * c - a * d); \
    } else if ((isinf(c) || isinf(d)) && isfinite(a) && isfinite(b)) { \
      c = copysign##S(isinf(c) ? 1 : 0, c), d = copysign##S(isinf(d) ? 1 : 0, d); \
      x[0] = 0 * (a * c + b * d), x[1] = 0 * (b * c - a * d); \
    } \
  } \
  return e ? MK(ldexp##S(x[0], e), ldexp##S(x[1], e)) : MK(x[0], x[1]); \
}
__FTL_CDIV(double, , struct __ftl_cplx, __ftl_cmk, 0x1.fffffffffffffp1022, 0x1p-1022, 0x1p-968, 0x1p107, 107)
struct __ftl_cplx __ftl_cdiv(struct __ftl_cplx z, struct __ftl_cplx w) {
  double a = z.re, b = z.im, c = w.re, d = w.im, n, x[2];
  if (__ftl_cdiv_in(a) && __ftl_cdiv_in(b) && __ftl_cdiv_in(c) && __ftl_cdiv_in(d) && (n = c * c + d * d) != 0) {
    for (int i = 0; i < 2; i++) {
      double u = i ? b : a, v = i ? -a : b, p = u * c, q = v * d, s = p + q, e = s - p, t = ((s - e) - p) + (e - q);
      x[i] = (s - ((t - __FTL_IF_FMA(__builtin_ftl_fma(u, c, -p), __FTL_SW_FMA(u, c, -p)))
                   - __FTL_IF_FMA(__builtin_ftl_fma(v, d, -q), __FTL_SW_FMA(v, d, -q)))) / n;
    }
    return __ftl_cmk(x[0], x[1]);
  }
  return __ftl_cdiv_k(a, b, c, d);
}
struct __ftl_cplx __ftl_cconj(struct __ftl_cplx z) { return __ftl_cmk(z.re, -z.im); }
struct __ftl_cplx __ftl_cproj(struct __ftl_cplx z) {
  return isinf(z.re) || isinf(z.im) ? __ftl_cmk(__builtin_inf(), copysign(0, z.im)) : z;
}
//@expand
#define __FTL_CKERN(T, S, C, MK, MUL, LN2, PI2, EXPB, TANHB, BIG, HUGE, TINY, UP, DOWN, HTINY, SMALL) \
 \
static T __ftl_c_sq_m1##S(T x, T y) { \
  T xx = x * x, yy = y * y, t = xx - 1, v = t - xx, e = (xx - (t - v)) + (-1 - v); \
  return (t + yy) + (e + fma##S(x, x, -xx) + fma##S(y, y, -yy)); \
} \
 \
static T __ftl_c_log2abs##S(T x, T y) { return log##S(hypot##S(x * 0.5, y * 0.5)) + 2 * LN2; } \
static C __ftl_cexp_k##S(T x, T y) { \
  if (y == 0) return MK(exp##S(x), y); \
  if (!isfinite(y)) { \
    if (isinf(x)) return x < 0 ? MK(0, copysign##S(0, y)) : MK(x, y - y); \
    T n = isnan(x) && isnan(y) ? __ftl_qnan() : __ftl_qnan_invalid(); \
    return MK(n, n); \
  } \
  if (isnan(x)) return MK(x, x); \
  T s = sin##S(y), c = cos##S(y); \
  if (isinf(x)) return x > 0 ? MK(x * c, x * s) : MK(copysign##S(0, c), copysign##S(0, s)); \
  if (x > EXPB) { \
    T e = exp##S(x * 0.5); \
    return MK(c * e * e, s * e * e); \
  } \
  T e = exp##S(x); \
  return MK(e * c, e * s); \
} \
static C __ftl_clog_k##S(T x, T y) { \
  if (isnan(x) || isnan(y)) return MK(isinf(x) || isinf(y) ? __builtin_inf() : __ftl_qnan(), __ftl_qnan()); \
  T ax = fabs##S(x), ay = fabs##S(y), a = ax > ay ? ax : ay, b = ax > ay ? ay : ax, re; \
  if (a >= 0.5 && a <= 2 ) re = 0.5 * log1p##S(__ftl_c_sq_m1##S(a, b)); \
  else if (a < TINY) re = log##S(hypot##S(x * UP, y * UP)) - log##S(UP); \
  else re = a > HUGE ? log##S(hypot##S(x * 0.5, y * 0.5)) + LN2 : log##S(hypot##S(x, y)); \
  return MK(re, atan2##S(y, x)); \
} \
static C __ftl_csqrt_k##S(T x, T y) { \
  if (isinf(y)) return MK(__builtin_inf(), y); \
  if (isnan(x)) return MK(x, x); \
  if (isinf(x)) { \
    if (x > 0) return MK(x, isnan(y) ? y : copysign##S(0, y)); \
    return MK(isnan(y) ? y : 0, copysign##S(__builtin_inf(), y)); \
  } \
  if (isnan(y)) return MK(y, y); \
  if (x == 0 && y == 0) return MK(0, y); \
  \
  T ax = fabs##S(x), ay = fabs##S(y), back = 1; \
  if (ax >= HUGE || ay >= HUGE) ax *= 0.25, ay *= 0.25, back = 2; \
  else if (ax < TINY && ay < TINY) ax *= UP, ay *= UP, back = DOWN; \
  T t = sqrt##S(0.5 * (ax + hypot##S(ax, ay))), u = ay / (2 * t); \
  t *= back, u *= back; \
  return x >= 0 ? MK(t, copysign##S(u, y)) : MK(u, copysign##S(t, y)); \
} \
 \
static C __ftl_csinh_k##S(T x, T y, int cosh_) { \
  if (isfinite(x) && isfinite(y)) { \
    if (y == 0) return cosh_ ? MK(cosh##S(x), copysign##S(1, x) * y) : MK(sinh##S(x), y); \
    T s = sin##S(y), c = cos##S(y), sh, ch; \
    if (fabs##S(x) > EXPB) { \
      T e = exp##S(fabs##S(x) * 0.5); \
      ch = 0.5 * e, sh = copysign##S(ch, x); \
      return cosh_ ? MK(ch * c * e, sh * s * e) : MK(sh * c * e, ch * s * e); \
    } \
    sh = sinh##S(x), ch = cosh##S(x); \
    return cosh_ ? MK(ch * c, sh * s) : MK(sh * c, ch * s); \
  } \
  if (x == 0) return cosh_ ? MK(y - y, x * copysign##S(1, y)) : MK(x, y - y); \
  if (y == 0) return cosh_ ? MK(x * x, copysign##S(1, x) * y) : MK(x, y); \
  if (isinf(x)) { \
    if (isfinite(y)) { \
      T s = sin##S(y), c = cos##S(y); \
      return cosh_ ? MK(__builtin_inf() * c, x * s) : MK(x * c, __builtin_inf() * s); \
    } \
    return cosh_ ? MK(x * x, y - y) : MK(x, y - y); \
  } \
  T n = isinf(y) || (!cosh_ && !isnan(x)) ? __ftl_qnan_invalid() : __ftl_qnan(); \
  return MK(n, n); \
} \
 \
static C __ftl_ctanh_k##S(T x, T y) { \
  if (isfinite(x) && isfinite(y)) { \
    if (fabs##S(x) > TANHB) return MK(copysign##S(1, x), 4 * sin##S(y) * cos##S(y) * exp##S(-2 * fabs##S(x))); \
    T t = tan##S(y), b = 1 + t * t, s = sinh##S(x), d = 1 + b * s * s; \
    return MK(b * sqrt##S(1 + s * s) * s / d, t / d); \
  } \
  if (isinf(x)) return MK(copysign##S(1, x), isfinite(y) ? copysign##S(0, sin##S(y) * cos##S(y)) : copysign##S(0, y)); \
  if (y == 0) return MK(x, y); \
  if (x == 0) return MK(x, y - y); \
  return MK(x + (y - y), x + (y - y)); \
} \
static C __ftl_csin_k##S(T x, T y) { \
  C r = __ftl_csinh_k##S(-y, x, 0); \
  return MK(r.im, -r.re); \
} \
static C __ftl_ctan_k##S(T x, T y) { \
  C r = __ftl_ctanh_k##S(-y, x); \
  return MK(r.im, -r.re); \
} \
 \
static C __ftl_casin_k##S(T x, T y) { \
  C p = __ftl_csqrt_k##S(1 - x, -y), q = __ftl_csqrt_k##S(1 + x, y); \
  return MK(atan2##S(x, p.re * q.re - p.im * q.im), asinh##S(p.re * q.im - p.im * q.re)); \
} \
static int __ftl_c_big##S(T x, T y) { return fabs##S(x) >= BIG || fabs##S(y) >= BIG; } \
static C __ftl_casinh_k##S(T x, T y) { \
  if (isnan(x) || isnan(y)) { \
    if (isinf(x)) return MK(x, y); \
    if (isinf(y)) return MK(y, x); \
    if (y == 0) return MK(x, y); \
    return MK(x + y, x + y); \
  } \
  if (__ftl_c_big##S(x, y)) return MK(copysign##S(__ftl_c_log2abs##S(x, y), x), atan2##S(y, fabs##S(x))); \
  if (fabs##S(x) < SMALL && fabs##S(y) < SMALL) return MK(x, y); \
  C r = __ftl_casin_k##S(-y, x); \
  return MK(r.im, -r.re); \
} \
static C __ftl_casin_f##S(T x, T y) { \
  C r = __ftl_casinh_k##S(-y, x); \
  return MK(r.im, -r.re); \
} \
static C __ftl_cacos_k##S(T x, T y) { \
  if (isnan(x) || isnan(y)) { \
    if (isinf(x)) return MK(y, x); \
    if (isinf(y)) return MK(x, -y); \
    if (x == 0) return MK(PI2, y); \
    return MK(x + y, x + y); \
  } \
  if (__ftl_c_big##S(x, y)) return MK(atan2##S(fabs##S(y), x), -copysign##S(__ftl_c_log2abs##S(x, y), y)); \
  C p = __ftl_csqrt_k##S(1 - x, -y), q = __ftl_csqrt_k##S(1 + x, y); \
  return MK(2 * atan2##S(p.re, q.re), asinh##S(q.re * p.im - q.im * p.re)); \
} \
static C __ftl_cacosh_k##S(T x, T y) { \
  if (isnan(x) || isnan(y)) { \
    if (isinf(x) || isinf(y)) return MK(__builtin_inf(), x + y); \
    if (x == 0) return MK(y, PI2); \
    return MK(x + y, x + y); \
  } \
  if (__ftl_c_big##S(x, y)) return MK(__ftl_c_log2abs##S(x, y), copysign##S(atan2##S(fabs##S(y), x), y)); \
  C p = __ftl_csqrt_k##S(x - 1, y), q = __ftl_csqrt_k##S(x + 1, y); \
  return MK(asinh##S(p.re * q.re + p.im * q.im), 2 * atan2##S(p.im, q.re)); \
} \
 \
static C __ftl_catanh_k##S(T x, T y) { \
  if (isnan(x) || isnan(y)) { \
    if (isinf(x)) return MK(copysign##S(0, x), y); \
    if (isinf(y)) return MK(copysign##S(0, x), copysign##S(PI2, y)); \
    if (x == 0) return MK(x, y); \
    return MK(x + y, x + y); \
  } \
  if (isinf(x) || isinf(y)) return MK(copysign##S(0, x), copysign##S(PI2, y)); \
  if (fabs##S(x) < SMALL && fabs##S(y) < SMALL) return MK(x, y); \
  T ax = fabs##S(x), ay = fabs##S(y), re, im; \
  if (ax >= BIG || ay >= BIG) { \
    T h = hypot##S(ax, ay); \
    re = ax / h / h, im = 0.5 * atan2##S(2 * (y / h), -h); \
  } else { \
    T h = hypot##S(1 - ax, ay), a = ax > ay ? ax : ay, b = ax > ay ? ay : ax; \
    re = h < HTINY ? 0.25 * (log##S(4 * ax) - 2 * log##S(h)) : 0.25 * log1p##S(4 * ax / (h * h)); \
    T m = a >= 0.5 && a <= 2 ? 0 - __ftl_c_sq_m1##S(a, b) : (1 - ax) * (1 + ax) - ay * ay; \
    im = 0.5 * atan2##S(2 * y, m); \
  } \
  return MK(copysign##S(re, x), im); \
} \
static C __ftl_catan_k##S(T x, T y) { \
  C r = __ftl_catanh_k##S(-y, x); \
  return MK(r.im, -r.re); \
} \
static C __ftl_cpow_k##S(C z, C w) { \
  C l = __ftl_clog_k##S(z.re, z.im), p = MUL(w, l); \
  return __ftl_cexp_k##S(p.re, p.im); \
} \
 \
static C __ftl_ck_op##S(int op, C z, C w) { \
  T x = z.re, y = z.im; \
  switch (op) { \
    case 0: return __ftl_cexp_k##S(x, y);       case 1: return __ftl_clog_k##S(x, y); \
    case 2: return __ftl_csqrt_k##S(x, y);      case 3: return __ftl_csinh_k##S(x, y, 0); \
    case 4: return __ftl_csinh_k##S(x, y, 1);   case 5: return __ftl_csin_k##S(x, y); \
    case 6: return __ftl_csinh_k##S(-y, x, 1);  case 7: return __ftl_ctanh_k##S(x, y); \
    case 8: return __ftl_ctan_k##S(x, y);       case 9: return __ftl_casinh_k##S(x, y); \
    case 10: return __ftl_casin_f##S(x, y);     case 11: return __ftl_cacos_k##S(x, y); \
    case 12: return __ftl_cacosh_k##S(x, y);    case 13: return __ftl_catanh_k##S(x, y); \
    case 14: return __ftl_catan_k##S(x, y);     default: return __ftl_cpow_k##S(z, w); \
  } \
} \
 \
static C __ftl_cpn##S(C r) { \
  if (r.re != r.re) r.re = __ftl_qnan(); \
  if (r.im != r.im) r.im = __ftl_qnan(); \
  return r; \
} \
C __ftl_ck##S(int op, C z, C w) { return __ftl_cpn##S(__ftl_ck_op##S(op, z, w)); }
__FTL_CKERN(double, , struct __ftl_cplx, __ftl_cmk, __ftl_cmul, 0.69314718055994530942, 1.57079632679489661923, 709, 22, 0x1p28, 0x1p1020, 0x1p-1000, 0x1p108, 0x1p-54, 0x1p-300, 0x1p-27)
struct __ftl_cplxf __ftl_ckf(int op, struct __ftl_cplxf z, struct __ftl_cplxf w) {
  return __ftl_cc2f(__ftl_ck(op, __ftl_cf2c(z), __ftl_cf2c(w)));
}
#ifndef __cplusplus
static struct __ftl_cplx __ftl_csinh_s(double x, double y) { return __ftl_csinh_k(x, y, 0); }
static struct __ftl_cplx __ftl_ccosh_s(double x, double y) { return __ftl_csinh_k(x, y, 1); }
static struct __ftl_cplx __ftl_ccos_s(double x, double y) { return __ftl_csinh_k(-y, x, 1); }
static double _Complex __ftl_zd(struct __ftl_cplx r) { return *(double _Complex*)&r; }
static float _Complex __ftl_zf(struct __ftl_cplx r) {
  struct __ftl_cplxf f = __ftl_cc2f(r);
  return *(float _Complex*)&f;
}
static long double _Complex __ftl_zl(struct __ftl_cplx r) { return *(long double _Complex*)&r; }
//@expand
#define __FTL_CPART(T, S, M) \
  T creal##S(T _Complex z) { return ((M*)&z)[0]; } \
  T cimag##S(T _Complex z) { return ((M*)&z)[1]; } \
  T _Complex conj##S(T _Complex z) { ((M*)&z)[1] = -((M*)&z)[1]; return z; }
__FTL_CPART(double, , double)
__FTL_CPART(float, f, float)
__FTL_CPART(long double, l, double)
#undef __FTL_CPART
//@expand
#define __FTL_CFN(name, k) \
  double _Complex name(double _Complex z) { \
    double x = creal(z), y = cimag(z); \
    struct __ftl_cplx r = __ftl_cpn(k(x, y)); \
    return __ftl_zd(r); \
  } \
  float _Complex name##f(float _Complex z) { \
    double x = crealf(z), y = cimagf(z); \
    struct __ftl_cplx r = __ftl_cpn(k(x, y)); \
    return __ftl_zf(r); \
  } \
  long double _Complex name##l(long double _Complex z) { \
    double x = (double)creall(z), y = (double)cimagl(z); \
    struct __ftl_cplx r = __ftl_cpn(k(x, y)); \
    return __ftl_zl(r); \
  }
__FTL_CFN(cexp, __ftl_cexp_k)
__FTL_CFN(clog, __ftl_clog_k)
__FTL_CFN(csqrt, __ftl_csqrt_k)
__FTL_CFN(csinh, __ftl_csinh_s)
__FTL_CFN(ccosh, __ftl_ccosh_s)
__FTL_CFN(ctanh, __ftl_ctanh_k)
__FTL_CFN(csin, __ftl_csin_k)
__FTL_CFN(ccos, __ftl_ccos_s)
__FTL_CFN(ctan, __ftl_ctan_k)
__FTL_CFN(casinh, __ftl_casinh_k)
__FTL_CFN(casin, __ftl_casin_f)
__FTL_CFN(cacos, __ftl_cacos_k)
__FTL_CFN(cacosh, __ftl_cacosh_k)
__FTL_CFN(catanh, __ftl_catanh_k)
__FTL_CFN(catan, __ftl_catan_k)
#undef __FTL_CFN
double _Complex cpow(double _Complex z, double _Complex w) {
  struct __ftl_cplx r = __ftl_cpow_k(__ftl_cmk(creal(z), cimag(z)), __ftl_cmk(creal(w), cimag(w)));
  return __ftl_zd(r);
}
float _Complex cpowf(float _Complex z, float _Complex w) {
  struct __ftl_cplx r = __ftl_cpow_k(__ftl_cmk(crealf(z), cimagf(z)), __ftl_cmk(crealf(w), cimagf(w)));
  return __ftl_zf(r);
}
long double _Complex cpowl(long double _Complex z, long double _Complex w) {
  struct __ftl_cplx r = __ftl_cpow_k(__ftl_cmk((double)creall(z), (double)cimagl(z)),
                                     __ftl_cmk((double)creall(w), (double)cimagl(w)));
  return __ftl_zl(r);
}
double _Complex cproj(double _Complex z) { return __ftl_zd(__ftl_cproj(__ftl_cmk(creal(z), cimag(z)))); }
float _Complex cprojf(float _Complex z) { return __ftl_zf(__ftl_cproj(__ftl_cmk(crealf(z), cimagf(z)))); }
long double _Complex cprojl(long double _Complex z) {
  return isinf(creall(z)) || isinf(cimagl(z)) ? __ftl_zl(__ftl_cmk(__builtin_inf(), copysign(0, cimagl(z)))) : z;
}
double cabs(double _Complex z) { return hypot(creal(z), cimag(z)); }
float cabsf(float _Complex z) { return hypotf(crealf(z), cimagf(z)); }
long double cabsl(long double _Complex z) { return hypotl(creall(z), cimagl(z)); }
double carg(double _Complex z) { return atan2(cimag(z), creal(z)); }
float cargf(float _Complex z) { return atan2f(cimagf(z), crealf(z)); }
long double cargl(long double _Complex z) { return atan2l(cimagl(z), creall(z)); }
#endif
