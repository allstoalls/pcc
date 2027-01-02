// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

static double __ftl_qnan(void) {
  unsigned long b = 0x7ff8000000000000UL;
  return *(double*)&b;
}
static double __ftl_opaque(double x) {
  volatile double v = x;
  return v;
}
static float __ftl_opaquef(float x) {
  volatile float v = x;
  return v;
}
static double __ftl_oflow(int neg) { return __ftl_opaque(neg ? -0x1p769 : 0x1p769) * 0x1p769; }
static double __ftl_uflow(int neg) { return __ftl_opaque(neg ? -0x1p-767 : 0x1p-767) * 0x1p-767; }
static float __ftl_oflowf(int neg) { return __ftl_opaquef(neg ? -0x1p97f : 0x1p97f) * 0x1p97f; }
static float __ftl_uflowf(int neg) { return __ftl_opaquef(neg ? -0x1p-95f : 0x1p-95f) * 0x1p-95f; }
static void __ftl_force_eval(double x) {
  volatile double v = x;
  (void)v;
}
int feraiseexcept(int e);
static double __ftl_qnan_invalid(void) {
  feraiseexcept(1);
  return __ftl_qnan();
}
static double __ftl_tiny(double x) {
  unsigned long u = *(unsigned long*)&x << 1;
  if (u && u < 0x0020000000000000UL) {
    volatile double v = x * x;
    (void)v;
  }
  return x;
}
static float __ftl_tinyf(float x) {
  unsigned u = *(unsigned*)&x << 1;
  if (u && u < 0x01000000u) {
    volatile float v = x * x;
    (void)v;
  }
  return x;
}
#if defined(__aarch64__) || defined(__wasm__)
#define __FTL_HW_ROUND 1
#else
#define __FTL_HW_ROUND (__builtin_ftl_isa() & 8)
#endif
double copysign(double x, double y);
#define __FTL_TRUNC_BITS(t, x) \
  double t; \
  { \
    unsigned long u_ = *(unsigned long*)&x; \
    int e_ = (int)((u_ >> 52) & 0x7ff) - 1023; \
    u_ &= e_ < 0 ? 0x8000000000000000UL : ~(0xfffffffffffffUL >> e_); \
    t = *(double*)&u_; \
  }
double floor(double x) {
  if (__FTL_HW_ROUND) return __builtin_ftl_round(x, 9);
  if (x != x) return x + x;
  if (x >= 4503599627370496.0 || x <= -4503599627370496.0) return x;
  __FTL_TRUNC_BITS(t, x)
  return t > x ? t - 1 : t;
}
double ceil(double x) {
  if (__FTL_HW_ROUND) return __builtin_ftl_round(x, 10);
  if (x != x) return x + x;
  if (x >= 4503599627370496.0 || x <= -4503599627370496.0) return x;
  __FTL_TRUNC_BITS(t, x)
  return t < x ? t + 1 : t;
}
double trunc(double x) {
  if (__FTL_HW_ROUND) return __builtin_ftl_round(x, 11);
  if (x != x) return x + x;
  if (x >= 4503599627370496.0 || x <= -4503599627370496.0) return x;
  __FTL_TRUNC_BITS(t, x)
  return t;
}
double round(double x) {
#if defined(__aarch64__)
  return __builtin_ftl_round(x, 16);
#endif
  if (__FTL_HW_ROUND) {
    union { double d; unsigned long u; } v = {x};
    if (((v.u >> 52) & 0x7ff) >= 1023 + 52) return x + 0.0;
    double t = __builtin_ftl_round(x, 11);
    return t - __builtin_ftl_round((t - x) * 2, 11);
  }
  if (x != x) return x + x;
  if (x >= 4503599627370496.0 || x <= -4503599627370496.0) return x;
  double t = trunc(x);
  if (x - t >= 0.5) t += 1;
  else if (x - t <= -0.5) t -= 1;
  return t;
}
static double __ftl_fma_soft(double a, double b, double c);
static double __ftl_fmod_bits(double x, double y);
double fmod(double x, double y) {
#if defined(__aarch64__)
#define __FTL_FMOD_FUSED 1
#define __FTL_FMOD_WHOLE(q) trunc(q)
#else
#define __FTL_FMOD_FUSED __builtin_ftl_isa() & 512
#define __FTL_FMOD_WHOLE(q) (double)(long)q
#endif
  if (__FTL_FMOD_FUSED) {
    unsigned long bx = *(unsigned long*)&x << 1, by = *(unsigned long*)&y << 1;
    if (__builtin_expect(by - (1UL << 53) < 0xffcUL << 52 && bx < 0xffeUL << 52, 1)) {
      if (bx < by) return x;
      if (__builtin_expect((bx >> 53) - (by >> 53) <= 50, 1)) {
        double ax = fabs(x), ay = fabs(y), q = ax / ay;
        double r = __builtin_ftl_fma(-__FTL_FMOD_WHOLE(q), ay, ax);
        if (r < 0) r += ay;
        return copysign(r, x);
      }
    }
  }
  return __ftl_fmod_bits(x, y);
}
__attribute__((always_inline)) static double __ftl_reduce(unsigned long ax, unsigned long ay, unsigned long neg,
                                                          int qneg, int* quo) {
  unsigned long frac = 0x000fffffffffffffUL, lead = 0x0010000000000000UL;
  int ea = (int)(ax >> 52), eb = (int)(ay >> 52);
  unsigned long a = ax & frac, b = ay & frac;
  if (ea) a |= lead;
  else { int up = __builtin_clzll(a) - 11; a <<= up; ea = 1 - up; }
  if (eb) b |= lead;
  else { int up = __builtin_clzll(b) - 11; b <<= up; eb = 1 - up; }
  int gap = ea - eb;
  unsigned long q, r;
  if (gap == 0) {
    q = 1;
    r = a - b;
  } else if (gap <= 11) {
    q = (a << gap) / b;
    r = (a << gap) - q * b;
  } else if (b == lead) {
    q = gap >= 55 ? 0 : (a << gap) >> 52;
    r = gap >= 52 ? 0 : (a << gap) & frac;
  } else {
    unsigned long inv = (unsigned long)(((unsigned __int128)1 << 116) / b);
    r = a >= b ? a - b : a;
    int step = (gap - 1) % 63 + 1;
    q = __builtin_ftl_mulhi_u64(r << 11, inv) >> (63 - step);
    r = (r << step) - q * b;
    if (r >= b) r -= b, q++;
    for (gap -= step; gap; gap -= 63) {
      q = __builtin_ftl_mulhi_u64(r << 11, inv);
      r = (r << 63) - q * b;
      if (r >= b) r -= b, q++;
    }
  }
  if (quo) {
    if (r + r > b || (r + r == b && (q & 1))) {
      r = b - r;
      neg ^= 1UL << 63;
      q++;
    }
    int low = (int)(q & 7);
    *quo = qneg ? -low : low;
  }
  if (r == 0) { unsigned long z = neg; return *(double*)&z; }
  int up = __builtin_clzll(r) - 11, e = eb - up;
  r <<= up;
  unsigned long out;
  if (e >= 1) out = ((unsigned long)e << 52) | (r & frac);
  else out = r >> (1 - e);
  out |= neg;
  return *(double*)&out;
}
__attribute__((noinline)) static double __ftl_fmod_bits(double x, double y) {
  unsigned long xb = *(unsigned long*)&x, yb = *(unsigned long*)&y;
  unsigned long neg = xb & 0x8000000000000000UL, inf = 0x7ff0000000000000UL;
  unsigned long ax = xb ^ neg, ay = yb & 0x7fffffffffffffffUL;
  if (ax > inf || ay > inf) return x + y;
  if (ax == inf || ay == 0) return (x * y) / (x * y);
  if (ax < ay) return x;
  return __ftl_reduce(ax, ay, neg, 0, 0);
}
double __ftl_ldexp(double x, int k) {
  unsigned long u = *(unsigned long*)&x;
  long e = (long)(u >> 52 & 0x7ff);
  if (__builtin_expect((unsigned)e - 1 >= 2046, 0)) {
    if (e == 0x7ff || x == 0) return x + x;
    x *= 0x1p64, u = *(unsigned long*)&x, e = (long)(u >> 52 & 0x7ff) - 64;
  }
  e += k;
  if (__builtin_expect((unsigned long)e - 1 < 2046, 1)) {
    u = (u & 0x800fffffffffffffUL) | (unsigned long)e << 52;
    return *(double*)&u;
  }
  if (e >= 0x7ff) return x * 0x1p1023 * 0x1p1023 * 0x1p1023;
  long f = e > -54 ? e + 54 : 1023;
  unsigned long r = (u & 0x800fffffffffffffUL) | (unsigned long)f << 52;
  double y = *(double*)&r;
  return e > -54 ? y * 0x1p-54 : y * 0x1p-1074 * 0x1p-20;
}

int isnan(double x) { return x != x; }
int isinf(double x) { unsigned long u = *(unsigned long*)&x; return (u << 1) == 0xffe0000000000000UL; }
int __ftl_isinf_sign(double x) { return isinf(x) ? (*(long*)&x < 0 ? -1 : 1) : 0; }
int isfinite(double x) { unsigned long u = *(unsigned long*)&x; return (u << 1) < 0xffe0000000000000UL; }
int isnormal(double x) { unsigned long u = *(unsigned long*)&x; return ((u >> 52) & 0x7ff) - 1 < 0x7fe; }
int signbit(double x) { long b = *(long*)&x; return b < 0; }
double copysign(double x, double y) { long a = *(long*)&x; long b = *(long*)&y; a = (a & 0x7fffffffffffffffL) | (b & (long)0x8000000000000000UL); return *(double*)&a; }
double ldexp(double x, int k) { return __ftl_ldexp(x, k); }
double frexp(double x, int* e) {
  unsigned long b = *(unsigned long*)&x;
  int ex = (int)(b >> 52) & 2047;
  if (__builtin_expect((unsigned)ex - 1 >= 2046, 0)) {
    if (x == 0 || ex == 2047) { *e = 0; return x; }
    int shift = __builtin_clzll(b << 1) - 10;
    b = (b & (1UL << 63)) | (b << shift);
    ex = 1 - shift;
  }
  *e = ex - 1022;
  b = (b & 0x800fffffffffffffUL) | (1022UL << 52);
  return *(double*)&b;
}
double modf(double x, double* ip) { double t = trunc(x); *ip = t; return x != x ? x : copysign(isinf(x) ? 0.0 : x - t, x); }
double rint(double x) {
  if (__FTL_HW_ROUND) return __builtin_ftl_round(x, 4);
  if (x != x) return x + x;
  if (x >= 4503599627370496.0 || x <= -4503599627370496.0) return x;
  volatile double t = x < 0 ? -4503599627370496.0 : 4503599627370496.0;
  return copysign((x + t) - t, x);
}
#if defined(__aarch64__)
typedef struct { unsigned int __fpcr; unsigned int __fpsr; } fenv_t;
typedef unsigned int fexcept_t;
#else
typedef struct { unsigned __w[8]; } fenv_t;
typedef unsigned short fexcept_t;
#endif
int fesetround(int r);
int fetestexcept(int e);
int fesetenv(const fenv_t* e);
int feclearexcept(int e);
static int __ftl_nearest_begin(void) {
  int m = fegetround();
  if (m) fesetround(0);
  return m;
}
static volatile double __ftl_tiny60 = 0x1p-60;
static int __ftl_directed(void) {
  double t = __ftl_tiny60;
  return 1.0 + t != 1.0 - t;
}
static void __ftl_nearest_end(int m) {
  if (m) fesetround(m);
}
int feupdateenv(const fenv_t* e) {
  int raised = fetestexcept(__FTL_FE_ALL_EXCEPT);
  fesetenv(e);
  return feraiseexcept(raised);
}
int fegetexceptflag(fexcept_t* f, int e) {
  *f = (fexcept_t)fetestexcept(e);
  return 0;
}
int fesetexcept(int e) { return feraiseexcept(e); }
int fetestexceptflag(const fexcept_t* f, int e) { return *f & e & __FTL_FE_ALL_EXCEPT; }
typedef unsigned femode_t;
int fegetmode(femode_t* m) { *m = (unsigned)fegetround(); return 0; }
int fesetmode(const femode_t* m) { return fesetround(m == (const femode_t*)-1L ? 0 : (int)*m); }
int fesetexceptflag(const fexcept_t* f, int e) {
  feclearexcept(e);
  return feraiseexcept(*f & e);
}
double nearbyint(double x) {
  if (__FTL_HW_ROUND) return __builtin_ftl_round(x, 12);
  int had = fetestexcept(__FTL_FE_INEXACT);
  double r = rint(x);
  if (!had) feclearexcept(__FTL_FE_INEXACT);
  return r;
}
double sqrt(double x) { return sqrt(x); }
#ifndef __cplusplus
int abs(int x) { return x < 0 ? -x : x; }
double fabs(double x) {
  unsigned long u = *(unsigned long*)&x & 0x7fffffffffffffffUL;
  return *(double*)&u;
}
#ifdef __aarch64__
double __builtin_ftl_fminnum(double, double);
double __builtin_ftl_fmaxnum(double, double);
double fmax(double x, double y) { return __builtin_ftl_fmaxnum(x, y); }
double fmin(double x, double y) { return __builtin_ftl_fminnum(x, y); }
#else
double fmax(double x, double y) { return y != y || (x == x && x > y) ? x : y; }
double fmin(double x, double y) { return y != y || (x == x && x < y) ? x : y; }
#endif
int printf(const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  return vprintf(f, ap);
}
int scanf(const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  return vscanf(f, ap);
}
#endif
long long llabs(long long x) { return x < 0 ? -x : x; }
#if defined(__x86_64__)
#define __FTL_LDD
//@cuda
#define __FTL_LDF(f) __builtin_choose_expr(__builtin_ftl_device(), f, __ftl_x87_##f##l)
//@else
#define __FTL_LDF(f) __ftl_x87_##f##l
//@end-cuda
struct __ftl_ld __ftl_x87_copysignl(struct __ftl_ld x, struct __ftl_ld y);
struct __ftl_ld __ftl_x87_nextafterl(struct __ftl_ld x, struct __ftl_ld y);
struct __ftl_ld __ftl_x87_ldexpl(struct __ftl_ld a, long n);
struct __ftl_ld __ftl_x87_frexpl(struct __ftl_ld a, int* e);
struct __ftl_ld __ftl_x87_modfl(struct __ftl_ld a, struct __ftl_ld* ip);
//@cuda
long double modfl(long double x, long double* ip) {
  return __FTL_LDF(modf)(x, __builtin_choose_expr(__builtin_ftl_device(), (double*)ip, (struct __ftl_ld*)ip));
}
//@else
long double modfl(long double x, long double* ip) { return __ftl_x87_modfl(x, ip); }
//@end-cuda
#else
#define __FTL_LDD (double)
#define __FTL_LDF(f) f
long double modfl(long double x, long double* ip) { double i; double r = modf(__FTL_LDD x, &i); *ip = i; return r; }
#endif
long double sqrtl(long double x) { return sqrt(__FTL_LDD x); }
long double fabsl(long double x) { return fabs(__FTL_LDD x); }
long double expl(long double x) { return exp(__FTL_LDD x); }
long double logl(long double x) { return log(__FTL_LDD x); }
long double sinl(long double x) { return sin(__FTL_LDD x); }
long double cosl(long double x) { return cos(__FTL_LDD x); }
long double tanl(long double x) { return tan(__FTL_LDD x); }
long double atanl(long double x) { return atan(__FTL_LDD x); }
long double asinl(long double x) { return asin(__FTL_LDD x); }
long double acosl(long double x) { return acos(__FTL_LDD x); }
long double sinhl(long double x) { return sinh(__FTL_LDD x); }
long double coshl(long double x) { return cosh(__FTL_LDD x); }
long double tanhl(long double x) { return tanh(__FTL_LDD x); }
long double floorl(long double x) { return floor(__FTL_LDD x); }
long double ceill(long double x) { return ceil(__FTL_LDD x); }
long double roundl(long double x) { return round(__FTL_LDD x); }
long double log10l(long double x) { return log10(__FTL_LDD x); }
long double log2l(long double x) { return log2(__FTL_LDD x); }
long double cbrtl(long double x) { return cbrt(__FTL_LDD x); }
long double truncl(long double x) { return trunc(__FTL_LDD x); }
long double exp2l(long double x) { return exp2(__FTL_LDD x); }
long double expm1l(long double x) { return expm1(__FTL_LDD x); }
long double log1pl(long double x) { return log1p(__FTL_LDD x); }
long double erfl(long double x) { return erf(__FTL_LDD x); }
long double erfcl(long double x) { return erfc(__FTL_LDD x); }
long double lgammal(long double x) { return lgamma(__FTL_LDD x); }
double lgamma_r(double x, int* s);
long double lgammal_r(long double x, int* s) { return lgamma_r(x, s); }
void sincosl(long double x, long double* s, long double* c) { *s = sin(x), *c = cos(x); }
long double tgammal(long double x) { return tgamma(__FTL_LDD x); }
long double asinhl(long double x) { return asinh(__FTL_LDD x); }
long double acoshl(long double x) { return acosh(__FTL_LDD x); }
long double atanhl(long double x) { return atanh(__FTL_LDD x); }
long double rintl(long double x) { return rint(__FTL_LDD x); }
long double nearbyintl(long double x) { return nearbyint(__FTL_LDD x); }
long double logbl(long double x) { return logb(__FTL_LDD x); }
long double powl(long double x, long double y) { return pow((double)x, (double)y); }
long double atan2l(long double x, long double y) { return atan2((double)x, (double)y); }
long double fmodl(long double x, long double y) { return fmod((double)x, (double)y); }
long double hypotl(long double x, long double y) { return hypot((double)x, (double)y); }
long double copysignl(long double x, long double y) { return __FTL_LDF(copysign)(__FTL_LDD x, __FTL_LDD y); }
long double fmaxl(long double x, long double y) { return x != x || (y == y && x < y) ? y : x; }
long double fminl(long double x, long double y) { return y != y || (x == x && x < y) ? x : y; }
long double fdiml(long double x, long double y) { return fdim(__FTL_LDD x, __FTL_LDD y); }
long double remainderl(long double x, long double y) { return remainder(__FTL_LDD x, __FTL_LDD y); }
long double nextafterl(long double x, long double y) { return __FTL_LDF(nextafter)(__FTL_LDD x, __FTL_LDD y); }
long double ldexpl(long double x, int e) { return __FTL_LDF(ldexp)(__FTL_LDD x, e); }
long double frexpl(long double x, int* e) { return __FTL_LDF(frexp)(__FTL_LDD x, e); }
long double fmal(long double a, long double b, long double c) { return fma(__FTL_LDD a, __FTL_LDD b, __FTL_LDD c); }
long lroundl(long double x) { return lround(__FTL_LDD x); }
long long llroundl(long double x) { return lround(__FTL_LDD x); }
long double nanl(const char* s) { return __ftl_qnan(); }
long double strtold(const char* s, char** end) {
  double d = strtod(s, end);
  return d != d ? (__builtin_signbit(d) ? -__ftl_qnan() : __ftl_qnan()) : d;
}
#define __FTL_LB 1300
static int __ftl_lb_bits(const unsigned int* a, int n) {
  while (n > 0 && !a[n - 1]) n--;
  if (!n) return 0;
  return (n - 1) * 32 + 32 - __builtin_clz(a[n - 1]);
}
static void __ftl_lb_shl(unsigned int* a, int* n, int k) {
  int w = k / 32, b = k % 32;
  if (!k || !*n) return;
  int nn = *n + w + 1;
  if (nn > __FTL_LB) nn = __FTL_LB;
  for (int i = nn - 1; i >= 0; i--) {
    int j = i - w;
    unsigned int hi = j >= 0 && j < *n ? a[j] : 0, lo = j - 1 >= 0 && j - 1 < *n ? a[j - 1] : 0;
    a[i] = b ? (hi << b) | (lo >> (32 - b)) : hi;
  }
  *n = nn;
  while (*n > 0 && !a[*n - 1]) (*n)--;
}
static void __ftl_lb_shr1(unsigned int* a, int* n) {
  for (int i = 0; i < *n; i++) a[i] = (a[i] >> 1) | (i + 1 < *n ? a[i + 1] << 31 : 0);
  while (*n > 0 && !a[*n - 1]) (*n)--;
}
static int __ftl_lb_cmp(const unsigned int* a, int an, const unsigned int* b, int bn) {
  if (an != bn) return an < bn ? -1 : 1;
  for (int i = an - 1; i >= 0; i--) if (a[i] != b[i]) return a[i] < b[i] ? -1 : 1;
  return 0;
}
static void __ftl_lb_sub(unsigned int* a, int* an, const unsigned int* b, int bn) {
  long borrow = 0;
  for (int i = 0; i < *an; i++) {
    long v = (long)a[i] - borrow - (i < bn ? (long)b[i] : 0);
    borrow = v < 0;
    a[i] = (unsigned int)(v + (borrow ? 4294967296L : 0));
  }
  while (*an > 0 && !a[*an - 1]) (*an)--;
}
#ifdef __FTL_X87_LONG_DOUBLE
void __ftl_str_from_ld(struct __ftl_string* d, struct __ftl_ld v) {
  __ftl_sinit(d);
  struct __ftl_string* saved = __ftl_cap;
  __ftl_cap = d;
  __ftl_put_fmt_ld(v, 0, 0, 6, 'f');
  __ftl_cap = saved;
}
int __ftl_x87_isnan(struct __ftl_ld x) { return (x.se & 0x7fff) == 0x7fff && (x.m << 1) != 0; }
int __ftl_x87_isinf(struct __ftl_ld x) { return (x.se & 0x7fff) == 0x7fff && (x.m << 1) == 0; }
int __ftl_x87_isinf_sign(struct __ftl_ld x) { return __ftl_x87_isinf(x) ? (x.se & 0x8000 ? -1 : 1) : 0; }
int __ftl_x87_isfinite(struct __ftl_ld x) { return (x.se & 0x7fff) != 0x7fff; }
int __ftl_x87_isnormal(struct __ftl_ld x) { return (x.se & 0x7fff) != 0x7fff && (x.se & 0x7fff) != 0 && (x.m >> 63); }
int __ftl_x87_issignaling(struct __ftl_ld x) {
  return (x.se & 0x7fff) == 0x7fff && !(x.m & (1UL << 62)) && (x.m << 2) != 0;
}
int __ftl_x87_signbit(struct __ftl_ld x) { return (int)((x.se >> 15) & 1); }
int __ftl_ld_cmp(struct __ftl_ld a, struct __ftl_ld b);
int __ftl_x87_isgreater(struct __ftl_ld x, struct __ftl_ld y) { return __ftl_ld_cmp(x, y) == 1; }
int __ftl_x87_isgreaterequal(struct __ftl_ld x, struct __ftl_ld y) { return __ftl_ld_cmp(x, y) <= 1; }
int __ftl_x87_isless(struct __ftl_ld x, struct __ftl_ld y) { return __ftl_ld_cmp(x, y) == 2; }
int __ftl_x87_islessequal(struct __ftl_ld x, struct __ftl_ld y) { int c = __ftl_ld_cmp(x, y); return c == 0 || c == 2; }
int __ftl_x87_islessgreater(struct __ftl_ld x, struct __ftl_ld y) { int c = __ftl_ld_cmp(x, y); return c == 1 || c == 2; }
int __ftl_x87_isunordered(struct __ftl_ld x, struct __ftl_ld y) { return __ftl_ld_cmp(x, y) == 6; }
int __ftl_x87_fpclassify(struct __ftl_ld x) {
  if ((x.se & 0x7fff) == 0x7fff) return (x.m << 1) == 0;
  return !x.m ? 2 : (x.se & 0x7fff) ? 4 : 3;
}
int __ftl_x87_fpclassify6(int nan, int inf, int normal, int subnormal, int zero, struct __ftl_ld x) {
  int k = __ftl_x87_fpclassify(x);
  return k == 0 ? nan : k == 1 ? inf : k == 2 ? zero : k == 3 ? subnormal : normal;
}
unsigned long __ftl_div128(unsigned long n1, unsigned long n0, unsigned long d, unsigned long* r);
static struct __ftl_ld __ftl_ld_word(unsigned long m, int e, int neg) {
  unsigned long p = 1, q, r;
  for (int i = e < 0 ? -e : e; i > 0; i--) p *= 5;
  int ex, half = 0, sticky = 0;
  if (e >= 0) {
    unsigned long hi = __builtin_ftl_mulhi_u64(m, p), lo = m * p;
    int z = __builtin_clzll(hi ? hi : lo);
    if (hi) {
      unsigned long rest = lo << z;
      q = z ? hi << z | lo >> (64 - z) : hi;
      half = (int)(rest >> 63), sticky = (rest << 1) != 0;
      ex = e + 64 - z;
    } else {
      q = lo << z, ex = e - z;
    }
  } else {
    int zm = __builtin_clzll(m), zp = __builtin_clzll(p);
    unsigned long mm = m << zm, d = p << zp;
    q = __ftl_div128(mm >> 1, mm << 63, d, &r);
    ex = e - 63 + zp - zm;
    if (!(q >> 63)) {
      int b = r >= d - r;
      q = q << 1 | (unsigned long)b, r = b ? r - (d - r) : 2 * r, ex--;
    }
    half = r >= d - r, sticky = r != d - r && r != 0;
  }
  if (half && (sticky || (q & 1)) && !++q) q = 1UL << 63, ex++;
  struct __ftl_ld v;
  v.m = q;
  v.se = (unsigned long)(ex + 63 + 16383) | (neg ? 0x8000UL : 0);
  return v;
}
unsigned long __ftl_nan_raw(const char* s, const char* e);
static int __ftl_nan_char(char c) { return (unsigned)((c | 32) - 'a') < 26 || (unsigned)(c - '0') < 10 || c == '_'; }
static struct __ftl_ld __ftl_x87_nan(const char* s, const char* e, int neg) {
  struct __ftl_ld r;
  r.m = 0xC000000000000000UL | (__ftl_nan_raw(s, e) & 0x3fffffffffffffffUL);
  r.se = 0x7fffUL | (neg ? 0x8000UL : 0);
  return r;
}
struct __ftl_ld __ftl_x87_nanl(const char* s) {
  const char* e = s;
  while (__ftl_nan_char(*e)) e++;
  return __ftl_x87_nan(s, *e ? s : e, 0);
}
static int __ftl_ld_decimal(const char* p, const char* pe, unsigned long m, int q, int trunc, int x, struct __ftl_ld* r) {
  unsigned long w[2] = {0, m}, g[2];
  if (trunc) {
    unsigned long b = 0, pw = 1;
    int nd = 0, dot = 0;
    for (m = 0, q = x; p < pe; p++) {
      unsigned long d = (unsigned long)(*p - '0');
      if (*p == '.') { dot = 1; continue; }
      if (nd < 19) m = m * 10 + d;
      else if (nd < 38) b = b * 10 + d, pw *= 10;
      if (nd < 38) q -= dot;
      else q += !dot;
      nd += nd || d;
    }
    w[0] = __ftl_mul128(m, pw, &w[1]);
    w[1] += b, w[0] += w[1] < b;
  }
  if (q < -5100 || q > 4933) return 0;
  int lz = 0, e = 128 + 16383 + __ftl_ld_pow10(q, g);
  if (!w[0]) w[0] = w[1], w[1] = 0, lz = 64;
  int z = __builtin_clzl(w[0]);
  if (z) w[0] = w[0] << z | w[1] >> (64 - z), w[1] <<= z;
  int nz = __ftl_mulhi_128(w, g, w);
  e -= lz + z + nz;
  unsigned long v = w[0], f = w[1];
  if (e <= 0) {
    int k = 1 - e;
    if (k > 64) return k == 65 && !~v ? 0 : (errno = 34, 1);
    f = k == 64 ? v | (f != 0) : v << (64 - k) | f >> k, v = k == 64 ? 0 : v >> k;
    e = 0;
  }
  if (f - ((1UL << 63) - 128) <= 256) return 0;
  if (f >> 63 && !++v) v = 1UL << 63, e++;
  if (!e && v >> 63) e = 1;
  if (!e) errno = 34;
  if (e >= 0x7fff) v = 1UL << 63, e = 0x7fff, errno = 34;
  r->m = v, r->se |= (unsigned long)e;
  return 1;
}
struct __ftl_ld __ftl_x87_strtold(const char* s, char** end) {
  static __thread unsigned int __ftl_ln[__FTL_LB];
  static __thread unsigned int __ftl_ld2[__FTL_LB];
  static __thread int __ftl_lnn;
  static __thread int __ftl_ld2n;
  const char* p = s;
  while (*p == ' ' || (*p >= '\t' && *p <= '\r')) p++;
  int neg = 0;
  if (*p == '+' || *p == '-') neg = *p++ == '-';
  if ((p[0] | 32) == 'n' && (p[1] | 32) == 'a' && (p[2] | 32) == 'n') {
    const char* q = p + 4;
    while (p[3] == '(' && __ftl_nan_char(*q)) q++;
    int seq = p[3] == '(' && *q == ')';
    if (end) *end = (char*)(seq ? q + 1 : p + 3);
    return __ftl_x87_nan(p + 4, seq ? q : p + 4, neg);
  }
  if (*p == '0' && (p[1] == 'x' || p[1] == 'X')) {
    const char* q = p + 2;
    unsigned long m = 0;
    long e2 = 0;
    int nd = 0, any = 0, sticky = 0, rbit = 0, dotx = 0;
    for (;; q++) {
      int v = __ftl_hexval(*q);
      if (*q == '.' && !dotx) { dotx = 1; continue; }
      if (v < 0) break;
      any = 1;
      if (!m && !v) { if (dotx) e2 -= 4; continue; }
      if (!(m >> 60)) { m = m << 4 | (unsigned long)v; nd++; if (dotx) e2 -= 4; }
      else if (!(m >> 63)) {
        int lz = __builtin_clzl(m), rest = 4 - lz;
        m = m << lz | (unsigned long)(v >> rest);
        e2 += rest - (dotx ? 4 : 0);
        rbit = (v >> (rest - 1)) & 1;
        sticky = (v & ((1 << (rest - 1)) - 1)) != 0;
        nd = 17;
      } else { if (nd == 16 && !rbit && !sticky && nd++ >= 0) { rbit = v >> 3; sticky = (v & 7) != 0; } else if (v) sticky = 1; if (!dotx) e2 += 4; }
    }
    if (any) {
      if ((*q == 'p' || *q == 'P') && ((q[1] >= '0' && q[1] <= '9') || ((q[1] == '+' || q[1] == '-') && q[2] >= '0' && q[2] <= '9'))) {
        q++;
        int en = 0;
        if (*q == '+' || *q == '-') en = *q++ == '-';
        long x = 0;
        while (*q >= '0' && *q <= '9') { if (x < 100000000) x = x * 10 + (*q - '0'); q++; }
        e2 += en ? -x : x;
      }
      if (end) *end = (char*)q;
      struct __ftl_ld r;
      r.m = 0;
      r.se = neg ? 0x8000 : 0;
      if (!m) return r;
      int lz = __builtin_clzl(m);
      if (lz) { m <<= lz; e2 -= lz; }
      long biased = e2 + 63 + 16383;
      if (biased <= 0) {
        long k = 1 - biased;
        if (k > 64) { errno = 34; return r; }
        unsigned long lost = k == 64 ? m : m << (64 - k);
        int half = k == 64 ? (int)(m >> 63) : (int)(lost >> 63);
        int more = sticky || rbit || (lost << 1) != 0;
        if (half || more) errno = 34;
        m = k == 64 ? 0 : m >> k;
        if (half && (more || (m & 1))) m++;
        biased = (m >> 63) ? 1 : 0;
      } else if (rbit && (sticky || (m & 1))) {
        m++;
        if (!m) { m = 1UL << 63; biased++; }
      }
      if (biased >= 0x7fff) { r.m = 1UL << 63; r.se |= 0x7fff; errno = 34; return r; }
      r.m = m;
      r.se |= (unsigned long)biased;
      return r;
    }
  }
  unsigned long dm;
  int df[4];
  const char* dt[2];
  const char* de = __ftl_dec_scan_in(p, (const char*)(~0UL >> 1), &dm, df, dt);
  if (!de) return __ftl_ld_from_f64(strtod(s, end));
  if (dm && !df[3] && df[0] >= -27 && df[0] <= 27) {
    if (end) *end = (char*)de;
    return __ftl_ld_word(dm, df[0], neg);
  }
  struct __ftl_ld r;
  r.m = 0;
  r.se = neg ? 0x8000 : 0;
  if (dm && __ftl_ld_decimal(dt[0], dt[1], dm, df[0], df[3], df[1], &r)) {
    if (end) *end = (char*)de;
    return r;
  }
  __ftl_lnn = 0;
  long e10 = df[1];
  int sig = 0, dot = 0, sticky = 0;
  unsigned int chunk = 0, pw = 1;
  for (p = dt[0]; p < dt[1]; p++) {
    if (*p == '.') { dot = 1; continue; }
    if (!sig && *p == '0') { if (dot) e10--; continue; }
    if (sig < 11520) {
      chunk = chunk * 10 + (unsigned)(*p - '0'), pw *= 10, sig++;
      if (pw == 1000000000) __ftl_lnn = __ftl_bn_mul(__ftl_ln, __ftl_lnn, pw, chunk), chunk = 0, pw = 1;
      if (dot) e10--;
    } else { if (*p != '0') sticky = 1; if (!dot) e10++; }
  }
  if (pw > 1) __ftl_lnn = __ftl_bn_mul(__ftl_ln, __ftl_lnn, pw, chunk);
  if (end) *end = (char*)de;
  if (__ftl_lnn == 0) return r;
  if (e10 + sig > 4933) { r.m = 1UL << 63; r.se |= 0x7fff; errno = 34; return r; }
  if (e10 + sig < -4951) { errno = 34; return r; }
  __ftl_ld2n = 1;
  __ftl_ld2[0] = 1;
  unsigned int base = e10 < 0 ? 5 : 10;
  long step = e10 < 0 ? 13 : 9;
  for (long k = e10 < 0 ? -e10 : e10; k > 0; k -= step) {
    unsigned int m = 1;
    for (long j = 0; j < k && j < step; j++) m *= base;
    if (e10 < 0) __ftl_ld2n = __ftl_bn_mul(__ftl_ld2, __ftl_ld2n, m, 0);
    else __ftl_lnn = __ftl_bn_mul(__ftl_ln, __ftl_lnn, m, 0);
  }
  long sh = 67 - ((long)__ftl_lb_bits(__ftl_ln, __ftl_lnn) - (long)__ftl_lb_bits(__ftl_ld2, __ftl_ld2n));
  if (sh > 0) __ftl_lb_shl(__ftl_ln, &__ftl_lnn, (int)sh);
  else if (sh < 0) __ftl_lb_shl(__ftl_ld2, &__ftl_ld2n, (int)-sh);
  __ftl_lb_shl(__ftl_ld2, &__ftl_ld2n, 69);
  unsigned long qhi = 0, qlo = 0;
  for (int bit = 69; bit >= 0; bit--) {
    if (__ftl_lb_cmp(__ftl_ln, __ftl_lnn, __ftl_ld2, __ftl_ld2n) >= 0) {
      __ftl_lb_sub(__ftl_ln, &__ftl_lnn, __ftl_ld2, __ftl_ld2n);
      if (bit >= 64) qhi |= 1UL << (bit - 64); else qlo |= 1UL << bit;
    }
    __ftl_lb_shr1(__ftl_ld2, &__ftl_ld2n);
  }
  if (__ftl_lnn) sticky = 1;
  int lq = qhi ? 64 + 64 - __builtin_clzl(qhi) : 64 - __builtin_clzl(qlo);
  long biased = lq - 1 - sh + 16383 + (e10 < 0 ? e10 : 0);
  long drop = lq - 64;
  if (biased <= 0) { drop += 1 - biased; biased = 0; }
  if (drop > 100) { errno = 34; return r; }
  unsigned long mant = 0;
  for (long k = 63; k >= 0; k--) {
    long b = k + drop;
    int v = b < 0 ? 0 : b >= 64 ? (b - 64 < 64 ? (int)(qhi >> (b - 64) & 1) : 0) : (int)(qlo >> b & 1);
    mant = mant << 1 | (unsigned long)v;
  }
  if (drop > 0) {
    long hb = drop - 1;
    int half = hb >= 64 ? (int)(qhi >> (hb - 64) & 1) : (int)(qlo >> hb & 1);
    if (half) {
      int more = sticky;
      for (long k = 0; k < hb && !more; k++) more = k >= 64 ? (int)(qhi >> (k - 64) & 1) : (int)(qlo >> k & 1);
      if (more || (mant & 1)) { mant++; if (!mant) { mant = 1UL << 63; biased++; } }
    }
  }
  if (biased == 0 && (mant >> 63)) biased = 1;
  for (long k = 0; k < drop && !sticky; k++) sticky = k >= 64 ? (int)(qhi >> (k - 64) & 1) : (int)(qlo >> k & 1);
  if (biased == 0 && sticky) errno = 34;
  if (biased >= 0x7fff) { r.m = 1UL << 63; r.se |= 0x7fff; errno = 34; return r; }
  r.m = mant;
  r.se |= (unsigned long)biased;
  return r;
}
#endif
struct __ftl_cplx { double re; double im; };
struct __ftl_cplxf { float re; float im; };
struct __ftl_cplx __ftl_cmk(double re, double im) {
  struct __ftl_cplx z;
  z.re = re;
  z.im = im;
  return z;
}
struct __ftl_cplxf __ftl_cmkf(double re, double im) {
  struct __ftl_cplxf z;
  z.re = (float)re;
  z.im = (float)im;
  return z;
}
struct __ftl_cplx __ftl_cf2c(struct __ftl_cplxf z) { return __ftl_cmk(z.re, z.im); }
struct __ftl_cplxf __ftl_cc2f(struct __ftl_cplx z) { return __ftl_cmkf(z.re, z.im); }
struct __ftl_cplx __ftl_cadd(struct __ftl_cplx a, struct __ftl_cplx b) { return __ftl_cmk(a.re + b.re, a.im + b.im); }
struct __ftl_cplx __ftl_csub(struct __ftl_cplx a, struct __ftl_cplx b) { return __ftl_cmk(a.re - b.re, a.im - b.im); }
struct __ftl_cplx __ftl_cneg(struct __ftl_cplx a) { return __ftl_cmk(-a.re, -a.im); }
int __ftl_ceq(struct __ftl_cplx a, struct __ftl_cplx b) { return a.re == b.re && a.im == b.im; }
//@expand
#define __FTL_CMUL(T, S, C, MK) \
  C __ftl_cmul##S(C z, C w) { \
    T a = z.re, b = z.im, c = w.re, d = w.im, ac = a * c, bd = b * d, ad = a * d, bc = b * c; \
    T x = ac - bd, y = ad + bc; \
    if (x != x && y != y) { \
      int ab = isinf(a) || isinf(b), cd = isinf(c) || isinf(d), big = isinf(ac) || isinf(bd) || isinf(ad) || isinf(bc); \
      if (ab) a = copysign##S(isinf(a), a), b = copysign##S(isinf(b), b); \
      if (cd) c = copysign##S(isinf(c), c), d = copysign##S(isinf(d), d); \
      if (ab || big) c = c != c ? copysign##S(0, c) : c, d = d != d ? copysign##S(0, d) : d; \
      if (cd || big) a = a != a ? copysign##S(0, a) : a, b = b != b ? copysign##S(0, b) : b; \
      if (ab || cd || big) x = (T)__builtin_inf() * (a * c - b * d), y = (T)__builtin_inf() * (a * d + b * c); \
    } \
    return MK(x, y); \
  }
__FTL_CMUL(double, , struct __ftl_cplx, __ftl_cmk)
__FTL_CMUL(float, f, struct __ftl_cplxf, __ftl_cmkf)
double remquo(double x, double y, int* quo) {
  *quo = 0;
  if (x != x || y != y) return x * y;
  if (isinf(x) || y == 0) return (x * y) / (x * y);
  unsigned long xb = *(unsigned long*)&x, yb = *(unsigned long*)&y;
  unsigned long ax = xb & 0x7fffffffffffffffUL, ay = yb & 0x7fffffffffffffffUL;
  int qneg = (int)((xb ^ yb) >> 63);
  if (ax < ay) {
    double a = fabs(x), p = fabs(y);
    if (p >= 0x1p-1021 ? a <= p * 0.5 : a + a <= p) return x;
    *quo = qneg ? -1 : 1;
    return signbit(x) ? p - a : a - p;
  }
  return __ftl_reduce(ax, ay, xb ^ ax, qneg, quo);
}
static void __ftl_next_flags(unsigned long bits_x2, unsigned long inf_x2, unsigned long min_x2) {
  if (bits_x2 >= inf_x2) __ftl_force_eval(__ftl_oflow(0));
  else if (bits_x2 < min_x2) __ftl_force_eval(__ftl_uflow(0));
}
double nextafter(double x, double y) {
  if (x != x || y != y) return x + y;
  if (x == y) return y;
  unsigned long ux = *(unsigned long*)&x;
  if (x == 0) {
    ux = 1;
    if (signbit(y)) ux |= 1UL << 63;
  } else if ((x < y) == !signbit(x)) {
    ux++;
  } else {
    ux--;
  }
  __ftl_next_flags(ux << 1, 0x7ffUL << 53, 1UL << 53);
  return *(double*)&ux;
}
double nexttoward(double x, long double y) {
  if (x != x || y != y) return (double)(x + y);
  if ((long double)x == y) return (double)y;
  return nextafter(x, (long double)x < y ? __builtin_inf() : -__builtin_inf());
}
double nextup(double x) { return nextafter(x, __builtin_inf()); }
double nextdown(double x) { return nextafter(x, -__builtin_inf()); }
double roundeven(double x) {
  if (x != x || !(x < 4503599627370496.0 && x > -4503599627370496.0)) return x + 0.0;
  double t = trunc(x), d = fabs(x - t);
  if (d > 0.5 || (d == 0.5 && trunc(t * 0.5) != t * 0.5)) t += x < 0 ? -1.0 : 1.0;
  return t;
}
float roundevenf(float x) { return (float)roundeven(x); }
float nextupf(float x) { return nextafterf(x, (float)__builtin_inf()); }
float nextdownf(float x) { return nextafterf(x, -(float)__builtin_inf()); }
long double roundevenl(long double x) { return roundeven(__FTL_LDD x); }
static float __ftl_round_odd(double s, double e) {
  union { double d; unsigned long u; } v = {s};
  if ((e > 0 || e < 0) && !(v.u & 1) && !fegetround()) v.u += (e > 0) != (v.u >> 63) ? 1 : -1;
  return (float)v.d;
}
float fadd(double x, double y) {
  double s = x + y, z;
  if (!isfinite(s)) return s;
  z = s - x;
  return __ftl_round_odd(s, (x - (s - z)) + (y - z));
}
float fsub(double x, double y) { return fadd(x, -y); }
float fmul(double x, double y) {
  double p = x * y;
  return isfinite(p) ? __ftl_round_odd(p, fma(x, y, -p)) : p;
}
float fdiv(double x, double y) {
  double q = x / y, r = isfinite(q) ? -fma(q, y, -x) : 0;
  return __ftl_round_odd(q, y < 0 ? -r : r);
}
float ffma(double x, double y, double z) {
  double s = fma(x, y, z), as = fabs(s), p = x * y;
  if (!(as >= 0x1p-200 && as <= 0x1p200)) return (float)s;
  if (fabs(p) < 0x1p-900) return __ftl_round_odd(s, copysign(x != 0 && y != 0, p));
  double e = fma(x, y, -p), v = z + e, t = v - z, w = (z - (v - t)) + (e - t);
  double b = p + v, c = b - p, d = (p - (b - c)) + (v - c), g = (b - s) + d;
  return __ftl_round_odd(s, g + w);
}
float fsqrt(double x) {
  double r = sqrt(x);
  return isfinite(r) ? __ftl_round_odd(r, fma(-r, r, x)) : r;
}
#if defined(__x86_64__)
static double __ftl_round_oddl(long double s, long double e) {
  union { long double l; struct { unsigned long m; unsigned short se; } b; } v = {s};
  int up = (e > 0) != (v.b.se >> 15);
  if ((e > 0 || e < 0) && !(v.b.m & 1) && (up || v.b.m << 1) && !fegetround()) v.b.m += up ? 1 : -1;
  return (double)v.l;
}
double daddl(long double x, long double y) {
  long double s = x + y, z;
  if (!isfinite(s)) return s;
  z = s - x;
  return __ftl_round_oddl(s, (x - (s - z)) + (y - z));
}
double dmull(long double x, long double y) {
  long double p = x * y;
  return isfinite(p) ? __ftl_round_oddl(p, fmal(x, y, -p)) : p;
}
double ddivl(long double x, long double y) {
  long double q = x / y, r = isfinite(q) ? -fmal(q, y, -x) : 0;
  return __ftl_round_oddl(q, y < 0 ? -r : r);
}
double dsqrtl(long double x) {
  long double r = sqrtl(x);
  return isfinite(r) ? __ftl_round_oddl(r, fmal(-r, r, x)) : r;
}
#else
double daddl(long double x, long double y) { return x + y; }
double dmull(long double x, long double y) { return x * y; }
double ddivl(long double x, long double y) { return x / y; }
double dsqrtl(long double x) { return sqrt(x); }
#endif
double dsubl(long double x, long double y) { return daddl(x, -y); }
long llogb(double x) {
  int e = ilogb(x);
  return e == -2147483647 - 1 ? -9223372036854775807L - 1 : e == -2147483647 ? -9223372036854775807L
       : e == 2147483647 ? 9223372036854775807L : e;
}
int canonicalize(double* cx, const double* x) { *cx = *x; return 0; }
int iszero(double x) { return x == 0; }
int iscanonical(double x) { (void)x; return 1; }
int issignaling(double x) {
  unsigned long b = *(unsigned long*)&x;
  return (b & 0x7ff0000000000000UL) == 0x7ff0000000000000UL && (b & 0xfffffffffffffUL) && !(b & 0x8000000000000UL);
}
static double __ftl_fromfp_round(double x, int mode) {
  switch (mode) {
    case 0: return ceil(x);
    case 1: return floor(x);
    case 2: return trunc(x);
    case 3: return round(x);
    default: return roundeven(x);
  }
}
static double __ftl_fromfp(double x, int mode, unsigned width, int is_unsigned, int exact) {
  double r = __ftl_fromfp_round(x, mode);
  if (width > 64) width = 64;
  double end = ldexp(1, (int)width - !is_unsigned), lo = is_unsigned ? 0 : -end;
  if (x != x || width == 0 || r < lo || r >= end) {
    feraiseexcept(1);
    return width == 0 ? 0 : signbit(x) ? lo : end - 1;
  }
  if (exact && r != x) feraiseexcept(__FTL_FE_INEXACT);
  return r == 0 ? 0.0 : r;
}
double fromfp(double x, int mode, unsigned width) { return __ftl_fromfp(x, mode, width, 0, 0); }
double ufromfp(double x, int mode, unsigned width) { return __ftl_fromfp(x, mode, width, 1, 0); }
double fromfpx(double x, int mode, unsigned width) { return __ftl_fromfp(x, mode, width, 0, 1); }
double ufromfpx(double x, int mode, unsigned width) { return __ftl_fromfp(x, mode, width, 1, 1); }
float nextafterf(float x, float y) {
  unsigned int ux = *(unsigned int*)&x, uy = *(unsigned int*)&y;
  unsigned int ax = ux << 1, ay = uy << 1;
  if (ax > 0xff000000U || ay > 0xff000000U) return x + y;
  if (ux == uy) return y;
  if (ax == 0) {
    if (ay == 0) return y;
    ux = 1 | (uy & ((unsigned int)1 << 31));
  } else {
    unsigned int down = ((ux ^ uy) >> 31) | (ax > ay);
    ux += 1 - 2 * down;
  }
  __ftl_next_flags((unsigned long)ux << 33, 0xffUL << 56, 1UL << 56);
  return *(float*)&ux;
}
double scalbn(double x, int n) { return __ftl_ldexp(x, n); }
double scalbln(double x, long n) { return __ftl_ldexp(x, n > 100000 ? 100000 : n < -100000 ? -100000 : (int)n); }
#if defined(__aarch64__)
#define __FTL_ILOGB_SPECIAL(x) if (x == 0) return __ftl_ilogb_invalid(-2147483647); if (x != x) return __ftl_ilogb_invalid(2147483647);
#else
#define __FTL_ILOGB_SPECIAL(x) if (x != x || x == 0) return __ftl_ilogb_invalid((int)-2147483648L);
#endif
static int __ftl_ilogb_invalid(int r) {
  feraiseexcept(1);
  return r;
}
int ilogb(double x) {
  unsigned long m = *(unsigned long*)&x << 1;
  unsigned e = m >> 53;
  if (__builtin_expect(e - 1 < 2046, 1)) return (int)e - 1023;
  if (e == 0 && m) return -1012 - __builtin_clzll(m);
  __FTL_ILOGB_SPECIAL(x)
  return __ftl_ilogb_invalid(2147483647);
}
double logb(double x) {
  unsigned long m = *(unsigned long*)&x << 1;
  unsigned e = m >> 53;
  if (__builtin_expect(e - 1 < 2046, 1)) return (double)((int)e - 1023);
  if (e == 0 && m) return (double)(-1012 - __builtin_clzll(m));
  if (x != x) return x;
  if (x == 0) return -1.0 / __ftl_opaque(0.0);
  return __builtin_inf();
}
int fpclassify(double x) {
  unsigned long a = *(unsigned long*)&x & 0x7fffffffffffffffUL;
  if (a >= 0x7ff0000000000000UL) return a == 0x7ff0000000000000UL;
  if (a < 0x0010000000000000UL) return a ? 3 : 2;
  return 4;
}
int issubnormal(double x) { return fpclassify(x) == 3; }
int __ftl_fpclassifyf(float x) {
  unsigned a = *(unsigned*)&x & 0x7fffffff;
  if (a >= 0x7f800000) return a == 0x7f800000;
  if (a < 0x00800000) return a ? 3 : 2;
  return 4;
}
int __ftl_issignalingf(float x) {
  unsigned b = *(unsigned*)&x;
  return (b & 0x7f800000u) == 0x7f800000u && (b & 0x7fffffu) && !(b & 0x400000u);
}
int __ftl_fpclassify6f(int nan, int inf, int normal, int subnormal, int zero, float x) {
  int k = __ftl_fpclassifyf(x);
  return k == 0 ? nan : k == 1 ? inf : k == 2 ? zero : k == 3 ? subnormal : normal;
}
int __ftl_isnormalf(float x) { return __ftl_fpclassifyf(x) == 4; }
int __ftl_issubnormalf(float x) { return __ftl_fpclassifyf(x) == 3; }
int isgreater(double x, double y) { return x == x && y == y && x > y; }
int isgreaterequal(double x, double y) { return x == x && y == y && x >= y; }
int isless(double x, double y) { return x == x && y == y && x < y; }
int islessequal(double x, double y) { return x == x && y == y && x <= y; }
int islessgreater(double x, double y) { return x == x && y == y && x != y; }
int isunordered(double x, double y) { return x != x || y != y; }
int iseqsig(double x, double y) {
  if (x != x || y != y) {
    feraiseexcept(0x01);
    return 0;
  }
  return x == y;
}
double __ftl_nan_tag(const char* s, int fl);
double nan(const char* s) { return __ftl_nan_tag(s, 0); }
#if defined(__x86_64__) || defined(__aarch64__)
static int __ftl_fma_hw;
#else
enum { __ftl_fma_hw = 1 };
#endif
static int __ftl_fma_check(void);
#if defined(__x86_64__)
#define __FTL_IF_FMA(hw, other) __builtin_choose_expr(__builtin_ftl_isa() & 512, hw, other)
#elif defined(__aarch64__)
#define __FTL_IF_FMA(hw, other) hw
#else
#define __FTL_IF_FMA(hw, other) other
#endif
#if defined(__aarch64__)
#define __FTL_FMA_DISPATCH(R, name, P, A, hw, sw) __attribute__((const)) R name P { return hw; }
#else
#define __FTL_FMA_DISPATCH(R, name, P, A, hw, sw) \
  static R __ftl_##name##_first P; \
  __attribute__((const)) R name P { return (__builtin_ftl_isa() & 512) || __ftl_fma_hw == 2 ? hw : __ftl_##name##_first A; } \
  static R __ftl_##name##_first P { \
    if (!__ftl_fma_hw) __ftl_fma_check(); \
    return __ftl_fma_hw == 2 ? name A : __FTL_IF_FMA(name A, sw); \
  }
#endif
#if !defined(__x86_64__)
static inline double __ftl_fma_fast(double a, double b, double c);
#endif
double fma(double a, double b, double c) {
#if defined(__x86_64__) || defined(__aarch64__)
  return __FTL_IF_FMA(__builtin_ftl_fma(a, b, c),
                      (__builtin_ftl_isa() & 512) || (__ftl_fma_hw ? __ftl_fma_hw : __ftl_fma_check()) == 2
                          ? __builtin_ftl_fma(a, b, c)
                          : __ftl_fma_soft(a, b, c));
#else
  if ((__builtin_ftl_isa() & 512) || (__ftl_fma_hw ? __ftl_fma_hw : __ftl_fma_check()) == 2)
    return __builtin_ftl_fma(a, b, c);
  return __ftl_fma_fast(a, b, c);
#endif
}
struct __ftl_fma_w { unsigned long long hi, lo; };
static int __ftl_fma_split(double x, unsigned long long* m) {
  union { double d; unsigned long long u; } v = {x};
  int e = (int)(v.u >> 52 & 0x7ff), z;
  *m = v.u & 0xfffffffffffffULL;
  if (e) *m |= 1ULL << 52;
  else e = 1;
  z = __builtin_clzll(*m) - 11;
  *m <<= z;
  return e - 1075 - z;
}
static struct __ftl_fma_w __ftl_fma_shr(struct __ftl_fma_w x, int k) {
  unsigned long long lost = 0;
  if (k <= 0) return x;
  if (k >= 128) lost = x.hi | x.lo, x.hi = x.lo = 0;
  else if (k >= 64) lost = x.lo | (k > 64 ? x.hi << (128 - k) : 0), x.lo = x.hi >> (k - 64), x.hi = 0;
  else lost = x.lo << (64 - k), x.lo = x.lo >> k | x.hi << (64 - k), x.hi >>= k;
  x.lo |= lost != 0;
  return x;
}
static int __ftl_fma_top(struct __ftl_fma_w x) {
  return x.hi ? 127 - __builtin_clzll(x.hi) : 63 - __builtin_clzll(x.lo);
}
static int __ftl_fma_bit(struct __ftl_fma_w x, int i) {
  return i < 128 && (int)((i >= 64 ? x.hi >> (i - 64) : x.lo >> i) & 1);
}
static int __ftl_fma_below(struct __ftl_fma_w x, int n) {
  if (n <= 0) return 0;
  if (n >= 128) return x.hi != 0 || x.lo != 0;
  if (n < 64) return (x.lo << (64 - n)) != 0;
  return x.lo != 0 || (n > 64 && (x.hi << (128 - n)) != 0);
}
static double __ftl_fma_exact(double a, double b, double c) {
  unsigned long long ma, mb, mc;
  int ea = __ftl_fma_split(a, &ma), eb = __ftl_fma_split(b, &mb), ec = __ftl_fma_split(c, &mc);
  int sp = (a < 0) != (b < 0), sc = c < 0, s = sp;
  unsigned long long al = ma & 0xffffffffULL, ah = ma >> 32, bl = mb & 0xffffffffULL, bh = mb >> 32;
  unsigned long long ll = al * bl, lh = al * bh, hl = ah * bl;
  unsigned long long mid = (ll >> 32) + (lh & 0xffffffffULL) + (hl & 0xffffffffULL);
  struct __ftl_fma_w p = {ah * bh + (lh >> 32) + (hl >> 32) + (mid >> 32), (mid << 32) | (ll & 0xffffffffULL)};
  int k = 125 - __ftl_fma_top(p);
  p.hi = p.hi << k | p.lo >> (64 - k), p.lo <<= k;
  struct __ftl_fma_w q = {mc << 9, 0};
  int ep = ea + eb - k, eq = ec - 73, e = ep > eq ? ep : eq;
  p = __ftl_fma_shr(p, e - ep), q = __ftl_fma_shr(q, e - eq);
  struct __ftl_fma_w r;
  if (sp == sc) {
    r.lo = p.lo + q.lo, r.hi = p.hi + q.hi + (r.lo < p.lo);
  } else {
    if (p.hi < q.hi || (p.hi == q.hi && p.lo < q.lo)) {
      struct __ftl_fma_w t = p;
      p = q, q = t, s = sc;
    }
    r.lo = p.lo - q.lo, r.hi = p.hi - q.hi - (p.lo < q.lo);
  }
  if (!r.hi && !r.lo) return 0.0;
  int top = __ftl_fma_top(r), sub = top + e < -1022, cut = sub ? -1074 - e : top - 52;
  unsigned long long keep;
  if (cut <= 0) {
    keep = r.lo << -cut;
  } else {
    keep = cut >= 128 ? 0 : cut >= 64 ? r.hi >> (cut - 64) : r.lo >> cut | r.hi << (64 - cut);
    if (__ftl_fma_bit(r, cut - 1) && (__ftl_fma_below(r, cut - 1) || (keep & 1))) keep++;
    if (!sub && keep >> 53) keep >>= 1, cut++;
  }
  union { double d; unsigned long long u; } v;
  if (sub) {
    v.u = keep;
  } else {
    long biased = (long)e + cut + 52 + 1023;
    if (biased >= 2047) return s ? -INFINITY : INFINITY;
    v.u = (unsigned long long)biased << 52 | (keep & 0xfffffffffffffULL);
  }
  v.u |= (unsigned long long)s << 63;
  return v.d;
}
static inline double __ftl_fma_dekker(double a, double b, double c, double p) {
  double as = a * 134217729.0, bs = b * 134217729.0;
  double ah = as - (as - a), al = a - ah, bh = bs - (bs - b), bl = b - bh;
  double pe = ((ah * bh - p) + ah * bl + al * bh) + al * bl;
  double s1 = pe + c, z1 = s1 - pe, e1 = (pe - (s1 - z1)) + (c - z1);
  double s2 = p + s1, z2 = s2 - p, e2 = (p - (s2 - z2)) + (s1 - z2);
  double t = e2 + e1, z3 = t - e2, te = (e2 - (t - z3)) + (e1 - z3);
  union { double d; unsigned long long u; } v = {t};
  if (te != 0 && (v.u & 1) == 0) v.u += (te > 0) == (t > 0) ? 1 : -1;
  return s2 + v.d;
}
static double __ftl_fma_soft(double a, double b, double c) {
  double p = a * b;
  if (a != a || b != b || c != c || isinf(a) || isinf(b)) return p + c;
  if (isinf(c)) return c;
  if (a == 0 || b == 0) return p + c;
  if (c == 0) return p;
  double ap = fabs(a), bp = fabs(b), pp = fabs(p), cp = fabs(c);
  if (!(ap <= 0x1p+500 && bp <= 0x1p+500 && pp >= 0x1p-900 && cp >= 0x1p-900 && cp <= 0x1p+1000))
    return __ftl_fma_exact(a, b, c);
  return __ftl_fma_dekker(a, b, c, p);
}
#if defined(__x86_64__)
#define __FTL_SW_FMA fma
#else
static inline double __ftl_fma_fast(double a, double b, double c) {
  double p = a * b, ap = fabs(a), bp = fabs(b), pp = fabs(p), cp = fabs(c);
  if (!(ap <= 0x1p+500 && bp <= 0x1p+500 && pp >= 0x1p-900 && cp >= 0x1p-900 && cp <= 0x1p+1000))
    return __ftl_fma_soft(a, b, c);
  return __ftl_fma_dekker(a, b, c, p);
}
#define __FTL_SW_FMA __ftl_fma_fast
#endif
#define __FTL_MAXMIN(T, s)                                                                                          \
  T fmaximum##s(T x, T y) { return x != x || y != y ? x + y : x > y || (x == y && !__builtin_signbit(x)) ? x : y; } \
  T fminimum##s(T x, T y) { return x != x || y != y ? x + y : x < y || (x == y && __builtin_signbit(x)) ? x : y; }  \
  T fmaximum_num##s(T x, T y) { return x != x ? (y != y ? x + y : y) : y != y ? x : fmaximum##s(x, y); }             \
  T fminimum_num##s(T x, T y) { return x != x ? (y != y ? x + y : y) : y != y ? x : fminimum##s(x, y); }             \
  T fmaximum_mag##s(T x, T y) {                                                                                      \
    if (x != x || y != y) return x + y;                                                                              \
    T ax = __builtin_signbit(x) ? -x : x, ay = __builtin_signbit(y) ? -y : y;                                        \
    return ax > ay ? x : ay > ax ? y : fmaximum##s(x, y);                                                            \
  }                                                                                                                  \
  T fminimum_mag##s(T x, T y) {                                                                                      \
    if (x != x || y != y) return x + y;                                                                              \
    T ax = __builtin_signbit(x) ? -x : x, ay = __builtin_signbit(y) ? -y : y;                                        \
    return ax < ay ? x : ay < ax ? y : fminimum##s(x, y);                                                            \
  }                                                                                                                  \
  T fmaximum_mag_num##s(T x, T y) { return x != x ? (y != y ? x + y : y) : y != y ? x : fmaximum_mag##s(x, y); }     \
  T fminimum_mag_num##s(T x, T y) { return x != x ? (y != y ? x + y : y) : y != y ? x : fminimum_mag##s(x, y); }
__FTL_MAXMIN(double, )
__FTL_MAXMIN(float, f)
__FTL_MAXMIN(long double, l)
