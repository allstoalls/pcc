// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

double remainder(double x, double y) {
  int q;
  return remquo(x, y, &q);
}
float remainderf(float x, float y) { return (float)remainder(x, y); }
float fmaf(float a, float b, float c) {
  double p = (double)a * (double)b, s = p + (double)c;
  union { double d; unsigned long long u; } v = {s};
  if ((~v.u & 0x7ff0000000000000ULL) == 0 || s == 0) return (float)s;
  double z = s - p, e = (p - (s - z)) + ((double)c - z);
  if (e != 0 && !(v.u & 1)) {
    if ((e > 0) == (s > 0)) v.u++;
    else v.u--;
  }
  return (float)v.d;
}
static float __ftl_ldexpf(float x, int n) {
  unsigned u = *(unsigned*)&x, e = (u >> 23) & 255;
  if (__builtin_expect(e - 1 < 254 && e + (unsigned)n - 1 < 254, 1)) {
    u += (unsigned)n << 23;
    return *(float*)&u;
  }
  return (float)__ftl_ldexp(x, n);
}
float scalbnf(float x, int n) { return __ftl_ldexpf(x, n); }
float ldexpf(float x, int n) { return __ftl_ldexpf(x, n); }
float frexpf(float x, int* e) {
  unsigned b = *(unsigned*)&x;
  int ex = (int)(b >> 23) & 255;
  if (__builtin_expect((unsigned)ex - 1 >= 254, 0)) {
    if (ex == 255) return (float)frexp(x, e);
    if (!(b << 1)) { *e = 0; return x; }
    int shift = __builtin_clz(b << 1) - 7;
    b = (b & (1U << 31)) | (b << shift);
    ex = 1 - shift;
  }
  *e = ex - 126;
  b = (b & 0x807fffffU) | (126U << 23);
  return *(float*)&b;
}
float modff(float x, float* ip) { double d; double f = modf(x, &d); *ip = (float)d; return (float)f; }
float rintf(float x) { return (float)rint(x); }
float nearbyintf(float x) { return (float)nearbyint(x); }
float fdimf(float x, float y) { return x != x || y != y ? x + y : x > y ? x - y : 0; }
long lround(double x) { return (long)round(x); }
long long llround(double x) { return (long)round(x); }
long lrint(double x) { return (long)rint(x); }
long long llrint(double x) { return (long)rint(x); }
long lrintf(float x) { return (long)rint(x); }
long long llrintf(float x) { return (long)rint(x); }
long long llroundf(float x) { return (long)round(x); }
float nexttowardf(float x, long double y) {
  if (x != x || y != y) return (float)(x + y);
  if ((long double)x == y) return (float)y;
  return nextafterf(x, (long double)x < y ? __builtin_inff() : -__builtin_inff());
}
long double nexttowardl(long double x, long double y) { return nextafter(__FTL_LDD x, __FTL_LDD y); }
long double exp10l(long double x) { return exp10(__FTL_LDD x); }
int ilogbl(long double x) { return ilogb(__FTL_LDD x); }
long lrintl(long double x) { return lrint(__FTL_LDD x); }
long long llrintl(long double x) { return lrint(__FTL_LDD x); }
long double remquol(long double x, long double y, int* quo) { return remquo(__FTL_LDD x, __FTL_LDD y, quo); }
float scalblnf(float x, long n) { return (float)scalbln(x, n); }
long double scalbnl(long double x, int n) { return __FTL_LDF(ldexp)(__FTL_LDD x, n); }
long double scalblnl(long double x, long n) { return scalbln(__FTL_LDD x, n); }
int ilogbf(float x) {
  unsigned m = *(unsigned*)&x << 1, e = m >> 24;
  if (__builtin_expect(e - 1 < 254, 1)) return (int)e - 127;
  if (e == 0 && m) return -119 - __builtin_clz(m);
  return ilogb(x);
}
float logbf(float x) {
  unsigned m = *(unsigned*)&x << 1, e = m >> 24;
  if (__builtin_expect(e - 1 < 254, 1)) return (float)((int)e - 127);
  if (e == 0 && m) return (float)(-119 - __builtin_clz(m));
  return (float)logb(x);
}
double __ftl_nan_tag(const char* s, int fl);
float nanf(const char* s) { return (float)__ftl_nan_tag(s, 1); }
float remquof(float x, float y, int* q) { return (float)remquo(x, y, q); }
double drem(double x, double y) { return remainder(x, y); }
float dremf(float x, float y) { return remainderf(x, y); }
double scalb(double x, double n) {
  if (x != x || n != n) return x + n;
  if (n == INFINITY) return x * n;
  if (n == -INFINITY) return x / -n;
  if (trunc(n) != n) {
    double u = (n - trunc(n)) + 0x1p60;
    return (u - u) / (u - u);
  }
  int k = n >= 2200 ? 2200 : n <= -2200 ? -2200 : (int)n;
  return scalbn(x, k);
}
float scalbf(float x, float n) {
  if (x != x || n != n) return x + n;
  if (n == INFINITY) return x * n;
  if (n == -INFINITY) return x / -n;
  if (truncf(n) != n) {
    float u = (n - truncf(n)) + 0x1p30f;
    return (u - u) / (u - u);
  }
  int k = n >= 400 ? 400 : n <= -400 ? -400 : (int)n;
  return scalbnf(x, k);
}
double significand(double x) { return scalbln(x, -(long)ilogb(x)); }
double fdim(double x, double y) { return x != x || y != y ? x + y : x > y ? x - y : 0; }
