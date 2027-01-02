// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@cuda
//@section cmath math.h complex random valarray
//@else
//@section cmath math.h
//@end-cuda
template <class A, class B> using __ftl_fp2_t = decltype(conditional_t<is_integral_v<A>, double, A>() + conditional_t<is_integral_v<B>, double, B>());
template <class R> using __ftl_std_fp_t = conditional_t<is_same_v<R, _Float32> || is_same_v<R, _Float16> || is_same_v<R, __bf16>,
                                                float, conditional_t<is_same_v<R, _Float64>, double, R>>;
template <class T> constexpr bool __ftl_ext_fp = !is_same_v<__ftl_std_fp_t<T>, T>;
typedef float float_t;
typedef double double_t;
//@section stdfloat cmath math.h
using float16_t = _Float16;
using bfloat16_t = __bf16;
using float128_t = _Float128;
using float32_t = _Float32;
using float64_t = _Float64;
//@cuda
//@section cmath math.h complex random valarray
//@else
//@section cmath math.h
//@end-cuda
template <class T> requires is_floating_point_v<T> constexpr T lerp(T a, T b, T t) {
  if ((a <= 0 && b >= 0) || (a >= 0 && b <= 0)) return t * b + (1 - t) * a;
  if (t == 1) return b;
  const T x = a + t * (b - a);
  return (t > 1) == (b > a) ? (b < x ? x : b) : (b > x ? x : b);
}
template <class A, class B, class C> requires(is_arithmetic_v<A> && is_arithmetic_v<B> && is_arithmetic_v<C>)
__ftl_fp2_t<__ftl_fp2_t<A, B>, C> lerp(A a, B b, C t) {
  using R = __ftl_fp2_t<__ftl_fp2_t<A, B>, C>;
  return lerp(R(a), R(b), R(t));
}
#define __FTL_MATH1L(N) \
  inline long double N(long double x) { return N##l(x); } \
  template <class T> requires is_integral_v<T> double N(T x) { return N((double)x); } \
  template <class T> requires __ftl_ext_fp<T> T N(T x) { return T(N(__ftl_std_fp_t<T>(x))); }
#define __FTL_MATH1(N) inline float N(float x) { return N##f(x); } __FTL_MATH1L(N)
#define __FTL_MATH1D(N) inline float N(float x) { return (float)N((double)x); } __FTL_MATH1L(N)
__FTL_MATH1(sin) __FTL_MATH1(cos) __FTL_MATH1(tan) __FTL_MATH1(asin) __FTL_MATH1(acos) __FTL_MATH1(atan)
__FTL_MATH1(sinh) __FTL_MATH1(cosh) __FTL_MATH1(tanh) __FTL_MATH1(asinh) __FTL_MATH1(acosh) __FTL_MATH1(atanh)
__FTL_MATH1(exp) __FTL_MATH1(exp2) __FTL_MATH1(expm1) __FTL_MATH1(log) __FTL_MATH1(log2) __FTL_MATH1(log10)
__FTL_MATH1(log1p) __FTL_MATH1(cbrt) __FTL_MATH1D(floor) __FTL_MATH1D(ceil) __FTL_MATH1D(round) __FTL_MATH1D(trunc)
__FTL_MATH1D(rint) __FTL_MATH1D(nearbyint) __FTL_MATH1(erf) __FTL_MATH1(erfc) __FTL_MATH1(tgamma) __FTL_MATH1(lgamma)
__FTL_MATH1D(logb)
inline float sqrt(float x) { return sqrtf(x); }
inline long double sqrt(long double x) { return sqrtl(x); }
inline float fabs(float x) { return fabsf(x); }
inline double fabs(double x) { return fabs(x); }
inline double abs(double x) { return fabs(x); }
inline float abs(float x) { return fabsf(x); }
inline int abs(int x) { return x < 0 ? -x : x; }
inline long abs(long x) { return labs(x); }
inline long long abs(long long x) { return llabs(x); }
inline long double abs(long double x) { return fabsl(x); }
#undef __FTL_MATH1
#undef __FTL_MATH1D
#undef __FTL_MATH1L
inline long double frexp(long double x, int* e) { return frexpl(x, e); }
inline long double ldexp(long double x, int e) { return ldexpl(x, e); }
inline long double scalbn(long double x, int e) { return scalbnl(x, e); }
inline long double scalbln(long double x, long e) { return scalblnl(x, e); }
inline long double remquo(long double x, long double y, int* q) { return remquol(x, y, q); }
inline long double fma(long double x, long double y, long double z) { return fmal(x, y, z); }
inline int ilogb(long double x) { return ilogbl(x); }
inline long lround(long double x) { return lroundl(x); }
inline long long llround(long double x) { return llroundl(x); }
inline long lrint(long double x) { return lrintl(x); }
inline long long llrint(long double x) { return llrintl(x); }
template <class T> requires is_integral_v<T> int ilogb(T x) { return ilogb((double)x); }
template <class T> requires is_integral_v<T> long lround(T x) { return lround((double)x); }
template <class T> requires is_integral_v<T> long long llround(T x) { return llround((double)x); }
template <class T> requires is_integral_v<T> long lrint(T x) { return lrint((double)x); }
template <class T> requires is_integral_v<T> long long llrint(T x) { return llrint((double)x); }
template <class T> requires is_integral_v<T> double frexp(T x, int* e) { return frexp((double)x, e); }
template <class T> requires is_integral_v<T> double ldexp(T x, int e) { return ldexp((double)x, e); }
template <class T> requires is_integral_v<T> double scalbn(T x, int e) { return scalbn((double)x, e); }
template <class T> requires is_integral_v<T> double scalbln(T x, long e) { return scalbln((double)x, e); }
#define __FTL_MATH2L(N) \
  inline long double N(long double x, long double y) { return N##l(x, y); } \
  template <class A, class B> requires(is_arithmetic_v<A> && is_arithmetic_v<B>) __ftl_fp2_t<A, B> N(A x, B y) { \
    using R = __ftl_fp2_t<A, B>; \
    using S = __ftl_std_fp_t<R>; \
    return R(N(S(x), S(y))); \
  }
#define __FTL_MATH2(N) inline float N(float x, float y) { return N##f(x, y); } __FTL_MATH2L(N)
#define __FTL_MATH2D(N) inline float N(float x, float y) { return (float)N((double)x, (double)y); } __FTL_MATH2L(N)
__FTL_MATH2(pow) __FTL_MATH2(atan2) __FTL_MATH2D(fmod) __FTL_MATH2(hypot) __FTL_MATH2D(copysign) __FTL_MATH2(fdim)
__FTL_MATH2D(remainder) __FTL_MATH2(nextafter)
#undef __FTL_MATH2
#undef __FTL_MATH2D
#undef __FTL_MATH2L
inline float modf(float x, float* ip) { return modff(x, ip); }
inline long double modf(long double x, long double* ip) { return modfl(x, ip); }
inline float frexp(float x, int* e) { return (float)frexp((double)x, e); }
inline float remquo(float x, float y, int* q) { return (float)remquo((double)x, (double)y, q); }
template <class T> T __ftl_hypot3(T x, T y, T z) {
  if constexpr (sizeof(T) <= 4) {
    const double q = (double)x * x + (double)y * y + (double)z * z;
    if (q == q) return (T)sqrt(q);
  } else {
    const T big = (T)0x1p500;
    if ((x <= big) & (x >= -big) & (y <= big) & (y >= -big) & (z <= big) & (z >= -big))
      if (const T q = x * x + y * y + z * z; q >= (T)0x1p-800) return sqrt(q);
  }
  x = x < 0 ? -x : x;
  y = y < 0 ? -y : y;
  z = z < 0 ? -z : z;
  if (x == (T)__builtin_inf() || y == (T)__builtin_inf() || z == (T)__builtin_inf()) return (T)__builtin_inf();
  T a = x < y ? (y < z ? z : y) : (x < z ? z : x);
  if (a == 0) return x + y + z + 0;
  return a * sqrt((x / a) * (x / a) + (y / a) * (y / a) + (z / a) * (z / a));
}
inline float hypot(float x, float y, float z) { return __ftl_hypot3(x, y, z); }
template <class A, class B, class C> requires(is_arithmetic_v<A> && is_arithmetic_v<B> && is_arithmetic_v<C>)
__ftl_fp2_t<__ftl_fp2_t<A, B>, C> hypot(A x, B y, C z) {
  using R = __ftl_fp2_t<__ftl_fp2_t<A, B>, C>;
  return __ftl_hypot3((R)x, (R)y, (R)z);
}
inline float fmin(float x, float y) { return fminf(x, y); }
//@cuda
inline double fmin(double x, double y) { return fmin<double, double>(x, y); }
//@else
inline double fmin(double x, double y) { return x < y || y != y ? x : y; }
//@end-cuda
template <class A, class B> requires(is_arithmetic_v<A> && is_arithmetic_v<B>) __ftl_fp2_t<A, B> fmin(A x, B y) {
  __ftl_fp2_t<A, B> a = x, b = y;
//@cuda
  if (__builtin_ftl_device()) return __builtin_fmin(a, b);
  if (b != b) return a;
  return a < b ? a : b;
//@else
  return a < b || b != b ? a : b;
//@end-cuda
}
inline float fmax(float x, float y) { return fmaxf(x, y); }
//@cuda
inline double fmax(double x, double y) { return fmax<double, double>(x, y); }
//@else
inline double fmax(double x, double y) { return x > y || y != y ? x : y; }
//@end-cuda
template <class A, class B> requires(is_arithmetic_v<A> && is_arithmetic_v<B>) __ftl_fp2_t<A, B> fmax(A x, B y) {
  __ftl_fp2_t<A, B> a = x, b = y;
//@cuda
  if (__builtin_ftl_device()) return __builtin_fmax(a, b);
  if (b != b) return a;
  return a > b ? a : b;
//@else
  return a > b || b != b ? a : b;
//@end-cuda
}
inline float nexttoward(float x, long double y) { return nexttowardf(x, y); }
template <class T> requires is_integral_v<T> double nexttoward(T x, long double y) { return nexttoward((double)x, y); }
inline long double nexttoward(long double x, long double y) { return nexttowardl(x, y); }
inline float fma(float x, float y, float z) { return fmaf(x, y, z); }
template <class A, class B, class C>
  requires(is_arithmetic_v<A> && is_arithmetic_v<B> && is_arithmetic_v<C> && !(is_same_v<A, float> && is_same_v<B, float> && is_same_v<C, float>) &&
           !(is_same_v<A, long double> && is_same_v<B, long double> && is_same_v<C, long double>))
__ftl_fp2_t<__ftl_fp2_t<A, B>, C> fma(A x, B y, C z) {
  if constexpr (is_same_v<__ftl_fp2_t<__ftl_fp2_t<A, B>, C>, long double>) return fma((long double)x, (long double)y, (long double)z);
  else return fma((double)x, (double)y, (double)z);
}
template <class A, class B> requires(is_arithmetic_v<A> && is_arithmetic_v<B> && !(is_same_v<A, float> && is_same_v<B, float>) &&
                                     !(is_same_v<A, long double> && is_same_v<B, long double>))
__ftl_fp2_t<A, B> remquo(A x, B y, int* q) {
  if constexpr (is_same_v<__ftl_fp2_t<A, B>, long double>) return remquo((long double)x, (long double)y, q);
  else return remquo((double)x, (double)y, q);
}
inline float ldexp(float x, int e) { return (float)ldexp((double)x, e); }
inline float scalbn(float x, int e) { return (float)scalbn((double)x, e); }
inline float scalbln(float x, long e) { return (float)scalbln((double)x, e); }
inline long double fmin(long double x, long double y) { return x < y || y != y ? x : y; }
inline long double fmax(long double x, long double y) { return x > y || y != y ? x : y; }
//@section cmath
inline double hermite(unsigned n, double x) {
  double a = 1, b = 2 * x;
  if (n == 0) return a;
  for (unsigned k = 1; k < n; ++k) {
    double c = 2 * x * b - 2.0 * k * a;
    a = b, b = c;
  }
  return b;
}
inline double assoc_laguerre(unsigned n, unsigned m, double x) {
  double a = 1, b = 1.0 + m - x;
  if (n == 0) return a;
  for (unsigned k = 2; k <= n; ++k) {
    double c = (2.0 * k - 1 + m - x) * b / k - (k - 1.0 + m) * a / k;
    a = b, b = c;
  }
  return b;
}
inline double laguerre(unsigned n, double x) { return assoc_laguerre(n, 0, x); }
inline double __ftl_assoc_legendre(unsigned l, unsigned m, double x) {
  if (x != x) return x;
  if (m > l) return 0;
  double low = 1;
  if (m != 0) {
    double root = sqrt((1 - x) * (1 + x));
    for (unsigned i = 1; i <= m; ++i) low *= (2.0 * i - 1) * root;
  }
  if (l == m) return low;
  double high = (2.0 * m + 1) * x * low;
  for (unsigned j = m + 2; j <= l; ++j) {
    double next = ((2.0 * j - 1) * x * high - (double)(j + m - 1) * low) / (double)(j - m);
    low = high, high = next;
  }
  return high;
}
inline double assoc_legendre(unsigned l, unsigned m, double x) { return __ftl_assoc_legendre(l, m, x); }
inline double legendre(unsigned l, double x) { return __ftl_assoc_legendre(l, 0, x); }
inline double sph_legendre(unsigned l, unsigned m, double theta) {
  if (m > l) return 0;
  if (theta != theta) return theta;
  double x = cos(theta);
  if (m > 0 && (x == 1 || x == -1)) return 0;
  double s = fabs(sin(theta)), mm = 1.0 * m * m, p0 = 0, p1 = sqrt((2.0 * l + 1) / (4 * 3.14159265358979323846));
  for (unsigned i = 1; i <= m; ++i) p1 *= -s * sqrt(1 - 0.5 / i);
  for (double k = m + 1.0; k <= l; ++k) {
    double p2 = ((2 * k - 1) * x * p1 - sqrt((k - 1) * (k - 1) - mm) * p0) / sqrt(k * k - mm);
    p0 = p1, p1 = p2;
  }
  return p1;
}
inline double beta(double a, double b) {
  if (a != a || b != b) return a + b;
  if (a + b < 170 && a > 0 && b > 0) return a > b ? tgamma(a) / tgamma(a + b) * tgamma(b) : tgamma(b) / tgamma(a + b) * tgamma(a);
  return exp(lgamma(a) + lgamma(b) - lgamma(a + b));
}
inline double __ftl_carlson_f(double x, double y, double z) {
  for (int step = 0; step < 100; ++step) {
    double m = (x + y + z) / 3;
    double dx = 1 - x / m, dy = 1 - y / m, dz = 1 - z / m;
    double far = fmax(fabs(dx), fmax(fabs(dy), fabs(dz)));
    if (far < 0x1p-11) {
      double e2 = dx * dy - dz * dz, e3 = dx * dy * dz;
      double lin = (dx + dy + dz) / 6;
      double lead = 1 / sqrt(m);
      return lead + lead * (lin - e2 / 10 + e3 / 14 + e2 * e2 / 24 - 3 * e2 * e3 / 44);
    }
    double rx = sqrt(x), ry = sqrt(y), rz = sqrt(z), s = rx * ry + ry * rz + rz * rx;
    x = (x + s) / 4, y = (y + s) / 4, z = (z + s) / 4;
  }
  return __builtin_inf();
}
inline double __ftl_carlson_c1(double e) {
  if (e > 0) return atan(sqrt(e)) / sqrt(e);
  if (e < 0) return atanh(sqrt(-e)) / sqrt(-e);
  return 1;
}
inline double __ftl_carlson_j(double x, double y, double z, double p) {
  double delta = (p - x) * (p - y) * (p - z), terms = 0, w = 1, w3 = 1;
  for (int step = 0; step < 100; ++step) {
    double m = (x + y + z + 2 * p) / 5;
    double dx = 1 - x / m, dy = 1 - y / m, dz = 1 - z / m, dp = 1 - p / m;
    double far = fmax(fmax(fabs(dx), fabs(dy)), fmax(fabs(dz), fabs(dp)));
    if (far < 0x1p-11) {
      double q = -(dx + dy + dz) / 2, xyz = dx * dy * dz;
      double e2 = dx * dy + dx * dz + dy * dz - 3 * q * q, e3 = xyz + 2 * e2 * q + 4 * q * q * q;
      double e4 = (2 * xyz + e2 * q + 3 * q * q * q) * q, e5 = xyz * q * q;
      double lin = 3 * (dx + dy + dz + 2 * dp) / 10;
      double tail = lin - 3 * e2 / 14 + e3 / 6 + 9 * e2 * e2 / 88 - 3 * e4 / 22 - 9 * e2 * e3 / 52 + 3 * e5 / 26;
      double lead = w / (m * sqrt(m));
      return lead + lead * tail + 6 * terms;
    }
    double rx = sqrt(x), ry = sqrt(y), rz = sqrt(z), rp = sqrt(p), s = rx * ry + ry * rz + rz * rx;
    double d = (rp + rx) * (rp + ry) * (rp + rz);
    terms += w * __ftl_carlson_c1(w3 * delta / (d * d)) / d;
    x = (x + s) / 4, y = (y + s) / 4, z = (z + s) / 4, p = (p + s) / 4;
    w /= 4, w3 /= 64;
  }
  return __builtin_inf();
}
inline double comp_ellint_1(double k) {
  if (!(fabs(k) <= 1)) return __builtin_nan("");
  return fabs(k) == 1 ? __builtin_inf() : __ftl_carlson_f(0, (1 - k) * (1 + k), 1);
}
inline double comp_ellint_2(double k) {
  if (!(fabs(k) <= 1)) return __builtin_nan("");
  if (fabs(k) == 1) return 1;
  double kc2 = (1 - k) * (1 + k);
  return kc2 * (__ftl_carlson_j(0, kc2, 1, 1) + __ftl_carlson_j(0, 1, kc2, kc2)) / 3;
}
inline double comp_ellint_3(double k, double nu) {
  if (!(fabs(k) <= 1) || !(nu <= 1) || !(nu > -0x1p300)) return __builtin_nan("");
  if (fabs(k) == 1 || nu == 1) return __builtin_inf();
  double kc2 = (1 - k) * (1 + k);
  return __ftl_carlson_f(0, kc2, 1) + nu * __ftl_carlson_j(0, kc2, 1, 1 - nu) / 3;
}
inline double __ftl_legendre_form(int kind, double k, double nu, double phi) {
  if (k != k || nu != nu || phi != phi) return k + nu + phi;
  if (!(fabs(k) <= 1) || fabs(phi) == __builtin_inf()) return __builtin_nan("");
  double n = nearbyint(phi / 3.14159265358979323846), psi = phi;
  if (n != 0) psi = (phi - n * 0x1.921fb54p+1) - n * 0x1.10b4611a8p-29;
  double s = sin(psi), c = cos(psi), c2 = c * c, s2 = s * s, kc2 = (1 - k) * (1 + k), y = c2 + kc2 * s2;
  double v = s;
  if (kind == 3 && (!(nu * s2 <= 1) || !(nu > -0x1p300))) return __builtin_nan("");
  if (y == 0 && c2 == 0) v = kind == 2 ? s : s * __builtin_inf();
  else if (s != 0) {
    v = s * __ftl_carlson_f(c2, y, 1);
    if (kind == 2)
      v = kc2 * v + k * k * kc2 * s * s2 * __ftl_carlson_j(c2, 1, y, y) / 3 + (kc2 == 0 ? s : k * k * s * c / sqrt(y));
    if (kind == 3) v += nu * s * s2 * __ftl_carlson_j(c2, y, 1, nu <= 1 ? c2 + (1 - nu) * s2 : 1 - nu * s2) / 3;
  }
  if (n == 0) return v;
  return v + 2 * n * (kind == 1 ? comp_ellint_1(k) : kind == 2 ? comp_ellint_2(k) : comp_ellint_3(k, nu));
}
inline double ellint_1(double k, double phi) { return __ftl_legendre_form(1, k, 0, phi); }
inline double ellint_2(double k, double phi) { return __ftl_legendre_form(2, k, 0, phi); }
inline double ellint_3(double k, double nu, double phi) { return __ftl_legendre_form(3, k, nu, phi); }
inline double __ftl_ei_series(double x) {
  double term = 1, sum = 0;
  for (int n = 1; n < 500; ++n) {
    term *= x / n;
    double add = term / n;
    sum += add;
    if (fabs(add) <= 0x1p-56 * fabs(sum)) break;
  }
  return 0x1.2788cfc6fb619p-1 + log(fabs(x)) + sum;
}
inline double __ftl_e1_fraction(double z) {
  int depth = 8 + (int)(130 / fmin(z, sqrt(z)));
  double t = 0;
  for (int n = depth; n >= 1; --n) t = -((double)n * n) / (z + 2 * n + 1 + t);
  return exp(-z) / (z + 1 + t);
}
inline double expint(double x) {
  if (x != x) return x;
  if (x == 0) return -__builtin_inf();
  if (x < -0.5) return x == -__builtin_inf() ? -0.0 : -__ftl_e1_fraction(-x);
  if (x < 50) return __ftl_ei_series(x);
  if (x == __builtin_inf()) return x;
  double sum = 1, term = 1;
  for (int k = 1; k < 60; ++k) {
    double next = term * k / x;
    if (next >= term) break;
    term = next, sum += term;
    if (term <= 0x1p-56 * sum) break;
  }
  double half = exp(x / 2);
  return half * (half / x) * sum;
}
inline double riemann_zeta(double s) {
  const double pi = 3.14159265358979323846;
  if (s != s) return s;
  if (s == 1) return __builtin_inf();
  if (s < 0) {
    if (s == floor(s) && fmod(s, 2) == 0) return 0;
    return pow(2, s) * pow(pi, s - 1) * sin(pi * s / 2) * tgamma(1 - s) * riemann_zeta(1 - s);
  }
  static const double b2k[] = {1.0 / 6, -1.0 / 30, 1.0 / 42, -1.0 / 30, 5.0 / 66, -691.0 / 2730, 7.0 / 6, -3617.0 / 510, 43867.0 / 798, -174611.0 / 330};
  const int n = 20;
  double sum = 0;
  for (int k = n - 1; k >= 1; --k) sum += pow(k, -s);
  double np = pow(n, -s), term = s * np / n, fact = 2;
  sum += np * n / (s - 1) + np / 2;
  for (int k = 0; k < 10; ++k) {
    sum += b2k[k] / fact * term;
    term *= (s + 2 * k + 1) * (s + 2 * k + 2) / (1.0 * n * n);
    fact *= (2 * k + 3) * (2 * k + 4);
  }
  return sum;
}
inline float hermitef(unsigned n, float x) { return (float)hermite(n, x); }
inline float laguerref(unsigned n, float x) { return (float)laguerre(n, x); }
inline float legendref(unsigned n, float x) { return (float)legendre(n, x); }
inline float assoc_laguerref(unsigned n, unsigned m, float x) { return (float)assoc_laguerre(n, m, x); }
inline float assoc_legendref(unsigned n, unsigned m, float x) { return (float)assoc_legendre(n, m, x); }
inline float sph_legendref(unsigned n, unsigned m, float x) { return (float)sph_legendre(n, m, x); }
inline float betaf(float a, float b) { return (float)beta(a, b); }
inline float comp_ellint_1f(float k) { return (float)comp_ellint_1(k); }
inline float comp_ellint_2f(float k) { return (float)comp_ellint_2(k); }
inline float comp_ellint_3f(float k, float nu) { return (float)comp_ellint_3(k, nu); }
inline float ellint_1f(float k, float p) { return (float)ellint_1(k, p); }
inline float ellint_2f(float k, float p) { return (float)ellint_2(k, p); }
inline float ellint_3f(float k, float nu, float p) { return (float)ellint_3(k, nu, p); }
inline float expintf(float x) { return (float)expint(x); }
inline float riemann_zetaf(float s) { return (float)riemann_zeta(s); }
template <class T> inline constexpr bool __ftl_bs_ld = !is_same_v<T, double>;
template <class T> inline constexpr T __ftl_bs_pi = T(0x1.921fb54442d18p+1) + T(0x1.1a62633145c07p-53);
template <class T> struct __ftl_bs2 { T h, l; };
template <class T> __ftl_bs2<T> __ftl_bs_sum(T a, T b) {
  T s = a + b, t = s - a;
  return {s, (a - (s - t)) + (b - t)};
}
template <class T> inline constexpr T __ftl_bs_u[] = {
    T(1) / 8, T(-5) / 24, T(9) / 128, T(-77) / 192, T(385) / 1152, T(75) / 1024, T(-4563) / 5120, T(17017) / 9216,
    T(-85085) / 82944, 0.112152099609375, -2.3640869140625, 8.78912353515625, -11.207002616222994,
    4.669584423426247, 0.22710800170898438, -7.368794359479632, 42.53499874538846, -91.81824154324002,
    84.63621767460073, -28.212072558200244, 0.5725014209747314, -26.491430486951554, 218.1905117442116,
    -699.5796273761325, 1059.9904525279999, -765.2524681411817, 212.57013003921713, 1.7277275025844574,
    -108.09091978839466, 1200.9029132163525, -5305.646978613403, 11655.393336864534, -13586.550006434138,
    8061.722181737309, -1919.457662318407, 6.074042001273483, -493.915304773088, 7109.514302489364,
    -41192.65496889755, 122200.46498301746, -203400.17728041555, 192547.00123253153, -96980.59838863752,
    20204.29133096615, 24.380529699556064, -2499.8304818112097, 45218.76898136273, -331645.1724845636,
    1268365.2733216248, -2813563.226586534, 3763271.297656404, -2998015.9185381066, 1311763.6146629772,
    -242919.18790055133, 110.01714026924674, -13886.08975371704, 308186.4046126624, -2785618.1280864547,
    13288767.166421818, -37567176.66076335, 66344512.27472903, -74105148.21153265, 50952602.49266464,
    -19706819.118432228, 3284469.853072038, 551.3358961220206, -84005.43360302408, 2243768.1779224495,
    -24474062.72573873, 142062907.7975331, -495889784.2750303, 1106842816.8230145, -1621080552.1083372,
    1553596899.57058, -939462359.6815784, 325573074.18576574, -49329253.66450996, 3038.090510922384,
    -549842.3275722887, 17395107.553978164, -225105661.88941526, 1559279864.8792574, -6563293792.619285,
    17954213731.1556, -33026599749.800724, 41280185579.753975, -34632043388.158775, 18688207509.295826,
    -5866481492.051847, 814789096.1183121, 18257.755474293175, -3871833.442572613, 143157876.71888897,
    -2167164983.223795, 17634730606.83497, -87867072178.02327, 287900649906.1506, -645364869245.3765,
    1008158106865.3821, -1098375156081.2233, 819218669548.5773, -399096175224.4665, 114498237732.0258,
    -14679261247.695616, 118838.42625678325, -29188388.122220814, 1247009293.5127103, -21822927757.529224,
    205914503232.41, -1196552880196.1816, 4612725780849.132, -12320491305598.287, 23348364044581.84,
    -31667088584785.16, 30565125519935.32, -20516899410934.438, 9109341185239.898, -2406297900028.504,
    286464035717.679, 832859.3040162893, -234557963.52225152, 11465754899.448236, -229619372968.24646,
    2485000928034.0854, -16634824724892.48, 74373122908679.14, -232604831188939.94, 523054882578444.6,
    -857461032982895.0, 1026955196082762.5, -889496939881026.5, 542739664987659.75, -221349638702525.2,
    54177510755106.05, -6019723417234.006, 6252951.493434797, -2001646928.1917763, 110997405139.17902,
    -2521558474912.8545, 31007436472896.46, -236652530451649.25, 1212675804250347.5, -4379325838364015.5,
    1.1486706978449752e+16, -2.2268225133911144e+16, 3.213827526858624e+16, -3.4447226006485144e+16,
    2.705471130619708e+16, -1.5129826322457682e+16, 5705782159023671.0, -1301012723549699.5, 135522158703093.69,
    50069589.531988926, -18078220384.658062, 1128709145410.874, -28863837631414.76, 400044457043036.25,
    -3450385511846272.5, 2.0064271476309532e+16, -8.270945651585064e+16, 2.4960365126160426e+17,
    -5.62631788074636e+17, 9.575335098169139e+17, -1.2336116931960694e+18, 1.1961991142756308e+18,
    -8.592577980317548e+17, 4.4347954614171904e+17, -1.5552983504313904e+17, 3.3192764720355224e+16,
    -3254192619642669.0, 425939216.5047669, -172283238717.3505, 12030115826419.191, -343965304743075.94,
    5335106978708839.0, -5.1605093193485224e+16, 3.37667624979061e+17, -1.5736434765189599e+18,
    5.402894876715982e+18, -1.3970803516443374e+19, 2.757282981650519e+19, -4.178861444656839e+19,
    4.859942729324836e+19, -4.301555703831444e+19, 2.846521225167657e+19, -1.3639420410571592e+19,
    4.47020096401231e+18, -8.966114215270463e+17, 8.30195760673191e+16, 3836255180.2304335, -1727704012352.9995,
    134124169151806.39, -4261935510426898.5, 7.351663610930971e+16, -7.921651119323832e+17, 5.789887667664653e+18,
    -3.025566598990372e+19, 1.1707490535797259e+20, -3.434621399768417e+20, 7.756704953461136e+20,
    -1.360203777284994e+21, 1.8571089321463453e+21, -1.9677247077053125e+21, 1.6016898573693598e+21,
    -9.824438427689858e+20, 4.392792200888712e+20, -1.351217503435996e+20, 2.5563802960529236e+19,
    -2.242438856186775e+18, 36468400807.06556, -18187262038511.04, 1561312393048467.2, -5.48403360388329e+16,
    1.0461721131134344e+18, -1.2483700995047234e+19, 1.0126774169536592e+20, -5.8917941350694964e+20,
    2.548961114664972e+21, -8.405915817108351e+21, 2.1487414815055883e+22, -4.302534303482379e+22,
    6.783661642951883e+22, -8.423222750084323e+22, 8.19433100543513e+22, -6.173206302884415e+22,
    3.528435843903409e+22, -1.4787743528433614e+22, 4.285296082829494e+21, -7.671943936729004e+20,
    6.393286613940837e+19};
template <class T> inline constexpr T __ftl_bs_zeta[] = {
    T(0.0673523010531981) + T(-6.87668e-18), T(0.007385551028673986) + T(-4.10514e-19),
    T(0.001192753911703261) + T(-4.17479e-20), T(0.00022315475845357939) + T(-6.03208e-21), 4.492623673813314e-05,
    9.439488275268397e-06, 2.039215753801366e-06, 4.492469198764566e-07, 1.0043224823968099e-07,
    2.2711094608943164e-08, 5.183475041970047e-09, 1.1921401405860912e-09, 2.7595228851242334e-10,
    6.4229645638381e-11, 1.5021384080754142e-11, 3.527742476575915e-12, 8.315385841420285e-13,
    1.9664756310966165e-13};
template <class T> inline constexpr T __ftl_bs_cs[][4] = {
    {0x1p+0, 0x0p+0, 0x0p+0, 0x0p+0},
    {0x1.fc015527d5bd3p-1, 0x1.b68f35094efb8p-55, 0x1.feaaeee86ee36p-4, -0x1.afcb2bcc6f03bp-59},
    {0x1.f01549f7deea1p-1, 0x1.d3c1e99e5cafdp-55, 0x1.faaeed4f31577p-3, -0x1.15d88508e32b8p-57},
    {0x1.dc6b7eb995912p-1, 0x1.4b364776dcd35p-58, 0x1.7710255764214p-2, -0x1.6ead7314bb6cep-57},
    {0x1.c1528065b7d5p-1, -0x1.892111312e828p-55, 0x1.eaee8744b05fp-2, -0x1.789b43c9b027dp-58},
    {0x1.9f368ed912f85p-1, -0x1.1d200c5791606p-55, 0x1.2b91dea88421ep-1, -0x1.fa371db216abp-55},
    {0x1.769fec655211fp-1, -0x1.827d5cf8c68c5p-57, 0x1.5cffc16bf8f0dp-1, 0x1.96cb370eb578ap-55},
    {0x1.4830bd7d4ceb3p-1, 0x1.df77ff20d5448p-55, 0x1.88fb7640b8da2p-1, -0x1.49987c11efaa3p-55},
    {0x1.14a280fb5068cp-1, -0x1.b71edcc9344bcp-55, 0x1.aed548f090ceep-1, 0x1.06374f484e288p-59},
    {0x1.b9865639d0596p-2, -0x1.931bd06786cb9p-56, 0x1.cdf604a1cadcep-1, -0x1.6b50757f2fa4p-56},
    {0x1.42e3dd88bd952p-2, -0x1.353a9f74bf255p-57, 0x1.e5e14fe11418cp-1, 0x1.f26492c1c25ap-57},
    {0x1.8e6f075a987d6p-3, 0x1.a57e7fd1918d8p-62, 0x1.f6379d619369dp-1, 0x1.6b296ac1928abp-55},
    {0x1.21bd54fc5f9a7p-4, 0x1.0fcb936b1ce7ep-58, 0x1.feb7a9b2c6d8bp-1, -0x1.0c8f40129a886p-56},
    {-0x1.bbd1afe4369efp-5, 0x1.50fbc01ce6562p-59, 0x1.ff3f7ff74c9a7p-1, -0x1.10dae3aca52fep-55}};
template <class T> inline constexpr T __ftl_bs_pi_low = (T(0x1.921fb54442d18p+1) - __ftl_bs_pi<T> + T(0x1.1a62633145c07p-53)) / 2;
inline double __ftl_bs_mad(double a, double b, double c) {
#if defined(__x86_64__)
  if constexpr (!(__builtin_ftl_isa() & 512)) return a * b + c;
  return fma(a, b, c);
#elif defined(__aarch64__)
  return fma(a, b, c);
#else
  return a * b + c;
#endif
}
inline long double __ftl_bs_mad(long double a, long double b, long double c) { return a * b + c; }
template <class T> __ftl_bs2<T> __ftl_bs_mul(T a, T b) {
  T p = a * b;
  return {p, fma(a, b, -p)};
}
template <class T> __ftl_bs2<T> __ftl_bs_add(__ftl_bs2<T> a, __ftl_bs2<T> b) {
  __ftl_bs2<T> s = __ftl_bs_sum(a.h, b.h);
  T l = s.l + (a.l + b.l), h = s.h + l;
  return {h, l - (h - s.h)};
}
template <class T> __ftl_bs2<T> __ftl_bs_w(T n, T x, int g) {
  if (n > 1e150 || x > 1e150) {
    __ftl_bs2<T> w = __ftl_bs_w<T>(n * 0x1p-600, x * 0x1p-600, g);
    return {w.h * 0x1p+600, w.l * 0x1p+600};
  }
  __ftl_bs2<T> a = __ftl_bs_mul(n, n), b = __ftl_bs_mul(x, g * x), s = __ftl_bs_add(a, b);
  T w = sqrt(s.h);
  return {w, (fma(-w, w, s.h) + s.l) / (2 * w)};
}
template <class T, int K, int J> [[gnu::always_inline]] inline T __ftl_bs_poly(T s) {
  constexpr T c = __ftl_bs_u<T>[(K - 1) * (K + 2) / 2 + J];
  if constexpr (J == K) return c;
  else return __ftl_bs_mad(__ftl_bs_poly<T, K, J + 1>(s), s, c);
}
template <class T, int K = 1> [[gnu::always_inline]] inline void __ftl_bs_sums(T v, T s, T d, T& even, T& odd, T f = 1) {
  f *= v;
  T v2 = v * v, a = f * __ftl_bs_poly<T, K, 0>(s), b = f * v * __ftl_bs_poly<T, K + 1, 0>(s);
  T c = f * v2 * __ftl_bs_poly<T, K + 2, 0>(s), e = f * v2 * v * __ftl_bs_poly<T, K + 3, 0>(s);
  even += d * b + e, odd += a + d * c;
  if constexpr (K < 17)
    if (fabs(c) + fabs(e) > (__ftl_bs_ld<T> ? 0x1p-68 : 0x1p-56)) __ftl_bs_sums<T, K + 4>(v, s, d, even, odd, f * v2 * v);
}
template <class T> T __ftl_bs_debye(T nu, T x, int g, bool inv) {
  __ftl_bs2<T> w = __ftl_bs_w(nu, x, g), d = __ftl_bs_add<T>({nu, 0}, w);
  T r = x / d.h, rl = (fma(-r, d.h, x) - r * d.l) / x, p = nu / w.h, even = 1, odd = 0;
  T e = nu == 0 ? 0 : nu * log(r), top = fmax(w.h, -e), big = __ftl_bs_ld<T> ? 11000 : 700;
  if (!(d.h < __builtin_inf())) return __ftl_bs_debye<T>(nu / 16, x / 16, g, inv);
  if (fabs(e + w.h) > 1.1 * big) return (e + w.h > 0) == inv ? 0 : __builtin_inf();
  __ftl_bs_sums<T>(1 / w.h, p * p, 1, even, odd);
  int halvings = 0;
  for (; top > big; top /= 2) ++halvings;
  T sg = inv ? -1 : 1, f = scalbn(sg, -halvings);
  T v = exp(w.h * f);
  if (nu != 0) v *= pow(r, nu * f);
  T tail = inv ? sqrt((g < 0 ? 2 / __ftl_bs_pi<T> : __ftl_bs_pi<T> / 2) / w.h) * (even - odd) : (even + odd) / sqrt(2 * __ftl_bs_pi<T> * w.h);
  tail += tail * sg * (w.l + nu * rl);
  if (halvings == 0) return v * tail;
  for (; halvings > 1; --halvings) v *= v;
  return v * tail * v;
}
template <class T> T __ftl_bs_cos_err(T a, __ftl_bs2<T> c) {
  int i = (int)(a * 8 + T(0.5));
  T t = a - i * T(0.125), t2 = t * t, half = t2 / 2, hl = fma(t, t, -t2) / 2;
  T s = __ftl_bs_ld<T> ? t2 / 110 * (1 - t2 / 156) : 0, u = __ftl_bs_ld<T> ? t2 / 132 * (1 - t2 / 182) : 0;
  auto f = [t2](T c, T v) { return __ftl_bs_mad(-t2 * c, v, T(1)); };
  s = f(T(1) / 20, f(T(1) / 42, f(T(1) / 72, 1 - s))) * t2 * t * (T(1) / 6);
  u = f(T(1) / 30, f(T(1) / 56, f(T(1) / 90, 1 - u))) * t2 * t2 * (T(1) / 24);
  const T* e = __ftl_bs_cs<T>[i];
  __ftl_bs2<T> p = __ftl_bs_mul(-e[0], half), q = __ftl_bs_mul(-e[2], t);
  T low = e[1] * (1 - half + u) + p.l + e[0] * (u - hl) + q.l - e[3] * (t - s) + e[2] * s;
  __ftl_bs2<T> r = __ftl_bs_add<T>({p.h, 0}, {q.h, 0});
  r = __ftl_bs_add<T>(r, {e[0], low}), r = __ftl_bs_add<T>(r, {-c.h, -c.l});
  return r.h + r.l;
}
template <class T> inline constexpr T __ftl_bs_far = __ftl_bs_ld<T> ? 0x1p32 : 0x1p25;
template <class T> T __ftl_bs_turns(T a) { return atan2(sin(a), cos(a)); }
template <class T> bool __ftl_bs_wave(T nu, T x, bool y, T& f) {
  if (x < (__ftl_bs_ld<T> ? 48 : 25) || nu >= x) return false;
  __ftl_bs2<T> w = __ftl_bs_w(x, nu, -1), t = w;
  T p = nu / w.h, even = 1, odd = 0, a = nu == 0 ? 0 : acos(nu / x);
  if (x < __ftl_bs_far<T> && w.h - nu * a < (__ftl_bs_ld<T> ? 45 : 23)) return false;
  if (x > 0x1p25) {
    __ftl_bs2<T> s = __ftl_bs_add<T>({x / 2, 0}, {w.h / 2, w.l / 2});
    T half = nu / 2, r = half / s.h;
    t = __ftl_bs_mul(-nu, r), t.l -= nu * ((fma(-r, s.h, half) - r * s.l) / s.h);
    t = __ftl_bs_add<T>({__ftl_bs_turns(x), 0}, t);
  }
  if (nu != 0) {
    T c = nu / x, cl = fma(-c, x, nu) / x;
    T al = __ftl_bs_cos_err<T>(a, {c, cl}) * x / w.h;
    __ftl_bs2<T> m = __ftl_bs_mul(-nu, a);
    m.l -= nu * al;
    t = __ftl_bs_add(t, m);
  }
  if (nu > 0x1p50) t = __ftl_bs_sum(__ftl_bs_turns(t.h), __ftl_bs_turns(t.l));
  __ftl_bs_sums<T>(1 / w.h, -p * p, -1, even, odd);
  T n = nearbyint(t.h * (2 / __ftl_bs_pi<T>) - T(0.5)), m = n + T(0.5);
  __ftl_bs2<T> h = __ftl_bs_mul(-m, __ftl_bs_pi<T> / 2);
  h.l -= m * __ftl_bs_pi_low<T>;
  t = __ftl_bs_add(t, h);
  T o = odd / even, o2 = o * o;
  if (fabs(o) > (__ftl_bs_ld<T> ? 0.01 : 0.04)) o = atan(o);
  else o -= o * o2 * (T(1) / 3 - o2 * (T(1) / 5 - o2 * (T(1) / 7 - o2 * (T(1) / 9 - o2 / 11))));
  t = __ftl_bs_add<T>(t, {-o, 0});
  int q = (int)((long long)n & 3) + (y ? 3 : 0);
  T v = q & 1 ? -(sin(t.h) + t.l * (1 - t.h * t.h / 2)) : cos(t.h) - t.l * t.h;
  if (q & 2) v = -v;
  f = v * sqrt(2 / __ftl_bs_pi<T> / w.h * (even * even + odd * odd));
  return true;
}
template <class T> void __ftl_bs_airy(T p, T q, T& w, T& d) {
  while (p != q) {
    T far = q - p, h = fmax(T(-0.5), fmin(T(0.5), far)), a = 0, b = w, c = d * h, s = w + c, e = c;
    for (int k = 1; k < (__ftl_bs_ld<T> ? 40 : 28); ++k) {
      T n = h * h * (p * b + h * a) / (k * (k + 1));
      a = b, b = c, c = n, s += n, e += (k + 1) * n;
    }
    w = s, d = e / h, p = h == far ? q : p + h;
  }
}
template <class T> bool __ftl_bs_turn(T nu, T x, bool y, T& f) {
  if (x < __ftl_bs_far<T>) return false;
  T r = cbrt(nu), a = (x - nu) / r, a2 = a * a, a3 = a2 * a, u = 1 / (r * r), two = cbrt(T(2)), t = -two * a;
  if (!(fabs(a) < (__ftl_bs_ld<T> ? 14.5 : 9))) return false;
  T w = T(0.3550280538878172) + T(2.05234e-17), d = -(T(0.2588194037928068) + T(-2.52224e-17));
  if (y) w *= -sqrt(T(3)), d *= sqrt(T(3));
  if (y || t <= 0) __ftl_bs_airy<T>(0, t, w, d);
  else {
    T p = __ftl_bs_ld<T> ? 24 : 16, v = 1, e = -sqrt(p);
    __ftl_bs_airy(p, t, v, e);
    T v0 = v, e0 = e;
    __ftl_bs_airy<T>(t, 0, v0, e0);
    v0 = w / v0, w = v * v0, d = e * v0;
  }
  T even = 1 + u * (-a / 5 + u * (a2 * (T(3) / 35 - T(9) / 100 * a3) + u * (a3 * (T(957) / 7000 * a3 - T(173) / 3150) - T(1) / 225)));
  T odd = T(3) / 10 * a2 + u * (T(1) / 70 - T(17) / 70 * a3 + u * a * (a3 * (T(611) / 3150 - T(9) / 1000 * a3) - T(37) / 3150));
  f = (w * even + two * u * d * odd) * two / r;
  return true;
}
template <class T> T __ftl_bs_half(T x, T nu) {
  return x < 1e-300 ? pow(x * 0x1p+99, nu) * pow(T(0x1p-100), nu) : pow(x / 2, nu);
}
template <class T> T __ftl_bs_first(T nu, T x) {
  if (nu == 0) return 1;
  if (nu == 1) return x / 2;
  return __ftl_bs_half(x, nu) / (nu < 1 ? tgamma(nu + 1) : nu * tgamma(nu));
}
template <class T> T __ftl_bs_series(T nu, T z) {
  T s = 0, t = z / (nu + 1), n = 1, tiny = (__ftl_bs_ld<T> ? 0x1p-66 : 0x1p-55) * fabs(t);
  while (fabs(t) > tiny) s += t, ++n, t *= z / (n * (nu + n));
  return 1 + s;
}
template <class T> [[gnu::always_inline]] inline void __ftl_bs_step(T nu, T k, T h, T hl, T g, T& a, T& al, T& b, T& bl) {
  __ftl_bs2<T> m = __ftl_bs_sum(nu, k);
  T q = m.h * h, p = q * a, ql = fma(m.h, h, -q) + __ftl_bs_mad(m.h, hl, m.l * h);
  T e = __ftl_bs_mad(q, al, __ftl_bs_mad(ql, a, fma(q, a, -p)));
  __ftl_bs2<T> s = __ftl_bs_sum(p, g * b);
  e += __ftl_bs_mad(g, bl, s.l), b = a, bl = al, a = s.h, al = e;
}
template <class T> struct __ftl_bs_walk {
  T h, hl, g, a, al, b, bl;
  __ftl_bs_walk(T x, T sign, T newer, T older) : h(2 / x), hl(fma(-h, x, T(2)) / x), g(sign), a(newer), al(0), b(older), bl(0) {}
  void run(T nu, T k, T end, T dir) {
    T v = a, vl = al, u = b, ul = bl;
    for (; k != end; k += dir) __ftl_bs_step(nu, k, h, hl, g, v, vl, u, ul);
    a = v, al = vl, b = u, bl = ul;
  }
};
template <class T> T __ftl_bs_reach(T x) { return x + (__ftl_bs_ld<T> ? 14 : T(8.5)) * cbrt(x) + 1; }
template <class T> __ftl_bs_walk<T> __ftl_bs_top(T nu, T& n, T x, int g) {
  T z = x * x / 4, low = nu + n, a, b;
  T far = g < 0 ? __ftl_bs_reach(x) : sqrt(fmax(T(0), (__ftl_bs_ld<T> ? 1600 : 500) - x * x));
  bool series = z - 1 < far && low < 100;
  if (series) far = z + (g < 0 ? 3 : -1);
  if (low < far) n += ceil(far - low);
  __ftl_bs2<T> p = __ftl_bs_sum(nu, n);
  if (series) {
    a = __ftl_bs_first(p.h, x), a += a * p.l * log(x / (2 * p.h + 1)), b = a * (x / 2 / (p.h + 1));
    a *= __ftl_bs_series(p.h, g * z), b *= __ftl_bs_series(p.h + 1, g * z);
    return {x, T(g), a, b};
  }
  T slope = log(x / (p.h + sqrt(p.h * p.h + g * x * x))), up = ceil((__ftl_bs_ld<T> ? 24 : 20) / -slope) + 1;
  if (g > 0) up = fmin(up, T(80));
  __ftl_bs_walk<T> w{x, T(g), 1e-200, 0};
  w.run(nu, n + up, n, -1);
  a = __ftl_bs_debye(p.h, x, g, false), a += a * slope * p.l;
  w.b = w.b / w.a * a, w.a = a, w.al = w.bl = 0;
  return w;
}
template <class T> void __ftl_bs_pair(T mu, T x, int g, T& f0, T& f1) {
  const T pi = __ftl_bs_pi<T>;
  const bool turn = g < 0 && x > 2 && mu < 0;
  if (turn) mu = -mu;
  T sum = 0, slope = 0, j0, j1;
  if (x < 1e-9) j0 = __ftl_bs_first(mu, x), j1 = j0 * (x / 2) / (mu + 1);
  else {
    T n = 2 * ceil((x + (__ftl_bs_ld<T> ? 15 : 11) * cbrt(x) + 3) / 2);
    __ftl_bs_walk<T> w{x, T(g), 1e-200, 0};
    T h = w.h, hl = w.hl, s = g, a = w.a, al = 0, b = 0, bl = 0, whole = 0;
    for (T k = n / 2; k > 0; --k) {
      T o = mu + 2 * k, v = a + al, d = __ftl_bs_mad(o * h / 2, v, s * (b + bl));
      T r = s * (2 * mu + k) * (mu + k) / ((k + 1) * (k + 1 - mu));
      sum = __ftl_bs_mad(r, sum, o * v), slope = __ftl_bs_mad(r, slope, o * d);
      whole = __ftl_bs_mad(-s * (mu + k) / (k + 1), whole, o * v);
      __ftl_bs_step(mu, 2 * k, h, hl, s, a, al, b, bl), __ftl_bs_step(mu, 2 * k - 1, h, hl, s, a, al, b, bl);
    }
    sum /= 1 - mu, slope /= 1 - mu;
    j0 = a + al, j1 = b + bl;
    T f = __ftl_bs_first(mu, x) / (j0 - s * whole);
    j0 *= f, j1 *= f, sum *= f, slope *= f;
  }
  T u = mu * mu, e = 0, l = x < 1e-300 ? log(x * 0x1p+99) + log(T(0x1p-100)) : log(x / 2), near, ratio = 1 / pi, half = 0, power = 1;
  for (int k = __ftl_bs_ld<T> ? 17 : 13; k >= 0; --k) e = __ftl_bs_mad(e, u, __ftl_bs_zeta<T>[k]);
  e *= u;
  e += T(0.5772156649015329) + T(-4.942915152430645e-18);
  if (fabs(mu) < 1e-20) near = -2 * (e + l) / pi;
  else {
    e += atanh(mu) / mu - 1;
    T s = sin(pi * mu), a = -2 * mu * (e + l);
    if (a > 100) {
      T p = __ftl_bs_half(x, -mu);
      f0 = j0 * p * p * exp(-2 * mu * e) / s, f0 = g > 0 ? pi / 2 * f0 : -f0;
      f1 = g > 0 ? 1 / x / j0 : (j1 * f0 - 2 / pi / x) / j0;
      return;
    }
    power = fabs(a) < 0.5 ? exp(a) : __ftl_bs_half(x, -2 * mu) * exp(-2 * mu * e);
    near = (fabs(a) < 0.5 ? expm1(a) : power - 1) / s, ratio = mu / s, half = s / (1 + cos(pi * mu));
  }
  if (g > 0) {
    f0 = pi / 2 * (j0 * near + 2 * ratio * power * sum);
    f1 = (1 / x - j1 * f0) / j0;
    return;
  }
  near = -half - near;
  f0 = j0 * near + 2 * ratio * power * sum;
  if (x < 1 || fabs(j0) > fabs(j1)) f1 = (j1 * f0 - 2 / (pi * x)) / j0;
  else {
    T d = (mu / x * j0 - j1) * near + 2 * ratio * power * (j0 / x + slope - 2 * mu / x * sum);
    f1 = mu / x * f0 - d;
  }
  if (turn) {
    T s = mu / ratio, c = cos(pi * mu), y = 2 * mu / x * f0 - f1, j = 2 * mu / x * j0 - j1;
    f0 = s * j0 + c * f0, f1 = -s * j - c * y;
  }
}
template <class T> struct __ftl_bs_cosh {
  T grow, v, old;
  __ftl_bs_cosh(T a) : old(0) { T s = sinh(a / 2); grow = 4 * s * s, v = grow / 2; }
  void next() { T n = v + (v - old) + grow * (v + 1); old = v, v = n; }
};
template <class T> void __ftl_bs_kint(T mu, T x, T& f0, T& f1) {
  const T h = __ftl_bs_ld<T> ? T(0.0625) : x < 9 ? T(0.1875) : T(0.125);
  __ftl_bs_cosh<T> c{h}, a{mu * h}, b{(mu + 1) * h};
  T sum = 0.5, sa = 0, sb = 0, cut = (__ftl_bs_ld<T> ? 48 : 41) / x;
  for (; c.v < cut; c.next(), a.next(), b.next()) {
    T e = exp(-x * c.v);
    sum += e, sa += e * a.v, sb += e * b.v;
  }
  T e = h * exp(-x);
  f0 = e * (sum + sa), f1 = e * (sum + sb);
}
template <class T> T __ftl_bs_up(T mu, T n, T x, int g, T f0, T f1) {
  if (n == 0) return f0;
  __ftl_bs_walk<T> w{x, T(g), f1, f0};
  w.run(mu, 1, n, 1);
  return fabs(w.a) < __builtin_inf() ? w.a + w.al : g * __builtin_inf();
}
template <class T> bool __ftl_bs_deep(T nu, T x) { return nu >= (__ftl_bs_ld<T> ? 48 : 25) && nu >= __ftl_bs_reach(x); }
template <class T> T __ftl_bs_j(T nu, T x) {
  if (nu != nu || x != x || nu < 0 || x < 0) return __builtin_nan("");
  if (x == 0) return nu == 0;
  if (x == __builtin_inf() || nu == __builtin_inf()) return 0;
  if (x < 2 * sqrt(nu + 1) && nu < 30) return __ftl_bs_first(nu, x) * __ftl_bs_series(nu, -x * x / 4);
  T f, n = 0;
  if (__ftl_bs_turn(nu, x, false, f)) return f;
  if (__ftl_bs_deep(nu, x)) return __ftl_bs_debye(nu, x, -1, false);
  if (__ftl_bs_wave(nu, x, false, f)) return f;
  __ftl_bs_walk<T> w = __ftl_bs_top(nu, n, x, -1);
  w.run(nu, n, 0, -1);
  return w.a + w.al;
}
template <class T> T __ftl_bs_i(T nu, T x) {
  if (nu != nu || x != x || nu < 0 || x < 0) return __builtin_nan("");
  if (x == 0) return nu == 0;
  if (nu == __builtin_inf()) return 0;
  if (x == __builtin_inf()) return x;
  if (nu * nu + x * x >= (__ftl_bs_ld<T> ? 1600 : 500)) return __ftl_bs_debye(nu, x, 1, false);
  if (x * x < 4 * (nu + 2)) return __ftl_bs_first(nu, x) * __ftl_bs_series(nu, x * x / 4);
  T n = 0;
  __ftl_bs_walk<T> w = __ftl_bs_top(nu, n, x, 1);
  w.run(nu, n, 0, -1);
  return w.a + w.al;
}
template <class T> T __ftl_bs_k(T nu, T x) {
  if (nu != nu || x != x || nu < 0 || x < 0) return __builtin_nan("");
  if (x == 0 || nu == __builtin_inf()) return __builtin_inf();
  if (x == __builtin_inf()) return 0;
  if (nu * nu + x * x >= (__ftl_bs_ld<T> ? 1600 : 500)) return __ftl_bs_debye(nu, x, 1, true);
  T n = ceil(nu - T(0.5)), mu = nu - n, f0, f1;
  if (x < 1.1) __ftl_bs_pair(mu, x, 1, f0, f1);
  else __ftl_bs_kint(mu, x, f0, f1);
  return __ftl_bs_up(mu, n, x, 1, f0, f1);
}
template <class T> T __ftl_bs_y(T nu, T x) {
  if (nu != nu || x != x || nu < 0 || x < 0) return __builtin_nan("");
  if (x == 0 || nu == __builtin_inf()) return -__builtin_inf();
  if (x == __builtin_inf()) return 0;
  T n = ceil(nu - T(0.5)), mu = nu - n, f0, f1;
  if (__ftl_bs_turn(nu, x, true, f0)) return f0;
  if (__ftl_bs_deep(nu, x)) return -__ftl_bs_debye(nu, x, -1, true);
  if (__ftl_bs_wave(nu, x, true, f0)) return f0;
  if (x >= (__ftl_bs_ld<T> ? 48 : 25)) {
    T low = floor(fmin(n - 1, x - (__ftl_bs_ld<T> ? 14 : T(8.5)) * cbrt(x)));
    while (!__ftl_bs_wave(mu + low + 1, x, true, f1)) --low;
    mu += low, n -= low;
    __ftl_bs_wave(mu, x, true, f0);
  } else if (fabs(mu) == 0.5) {
    T a = sqrt(2 / (__ftl_bs_pi<T> * x)), s = sin(x), c = cos(x);
    f0 = -a * c, f1 = -a * (c / x + s);
  } else __ftl_bs_pair(mu, x, -1, f0, f1);
  return __ftl_bs_up(mu, n, x, -1, f0, f1);
}
template <class T> T __ftl_bs_sph_j(unsigned n, T x) {
  if (x != x || x < 0) return __builtin_nan("");
  if (x == 0) return n == 0;
  if (n == 0) return x == __builtin_inf() ? 0 : sin(x) / x;
  T nu = n + T(0.5), pi = __ftl_bs_pi<T>;
  if (x < 2 * sqrt(nu + 1) && n < 30) return sqrt(pi) / 2 * pow(x / 2, (T)n) / tgamma(nu + 1) * __ftl_bs_series(nu, -x * x / 4);
  return sqrt(pi / 2) / sqrt(x) * __ftl_bs_j(nu, x);
}
template <class T> T __ftl_bs_sph_y(unsigned n, T x) {
  if (n == 0 && x > 0 && x < __builtin_inf()) return -cos(x) / x;
  T y = __ftl_bs_y(n + T(0.5), x);
  return x > 0 ? sqrt(__ftl_bs_pi<T> / 2) / sqrt(x) * y : y;
}
template <class T> using __ftl_bs_wide = conditional_t<(sizeof(T) > 8 && 1 + 0x1p-60L > 1), long double, double>;
#define __FTL_BS2(N, F) \
  inline double N(double a, double b) { return F(a, b); } \
  inline float N##f(float a, float b) { return (float)F((double)a, (double)b); } \
  inline long double N##l(long double a, long double b) { return F<__ftl_bs_wide<long double>>(a, b); } \
  template <class A, class B> requires(is_arithmetic_v<A> && is_arithmetic_v<B>) __ftl_fp2_t<A, B> N(A a, B b) { \
    return (__ftl_fp2_t<A, B>)F<__ftl_bs_wide<__ftl_fp2_t<A, B>>>(a, b); \
  }
#define __FTL_BSN(N, F) \
  inline double N(unsigned n, double x) { return F(n, x); } \
  inline float N##f(unsigned n, float x) { return (float)F(n, (double)x); } \
  inline long double N##l(unsigned n, long double x) { return F(n, (__ftl_bs_wide<long double>)x); } \
  template <class T> requires(is_arithmetic_v<T>) __ftl_fp2_t<T, T> N(unsigned n, T x) { \
    return (__ftl_fp2_t<T, T>)F(n, (__ftl_bs_wide<__ftl_fp2_t<T, T>>)x); \
  }
__FTL_BS2(cyl_bessel_i, __ftl_bs_i) __FTL_BS2(cyl_bessel_j, __ftl_bs_j)
__FTL_BS2(cyl_bessel_k, __ftl_bs_k) __FTL_BS2(cyl_neumann, __ftl_bs_y)
__FTL_BSN(sph_bessel, __ftl_bs_sph_j) __FTL_BSN(sph_neumann, __ftl_bs_sph_y)
#undef __FTL_BS2
#undef __FTL_BSN
//@section complex
template <class T> class complex;
[[gnu::cold, gnu::noinline]] template <class T> complex<T> __ftl_cmul_inf(T a, T b, T c, T d);
template <class T> class complex {
  using __ftl_lazy_members = void;
 public:
  using value_type = T;
  T __re, __im;
  constexpr complex(const T& r = T(), const T& i = T()) : __re(r), __im(i) {}
  template <class U> constexpr explicit(sizeof(U) > sizeof(T)) complex(const complex<U>& o) : __re((T)o.real()), __im((T)o.imag()) {}
//@cuda
  template <class U> requires(is_same_v<U, __ftl_cplx> || is_same_v<U, __ftl_cplxf>)
  constexpr complex(const U& z) : __re((T)z.re), __im((T)z.im) {}
//@end-cuda
  constexpr T real() const { return __re; }
  constexpr T imag() const { return __im; }
  constexpr void real(T v) { __re = v; }
  constexpr void imag(T v) { __im = v; }
  constexpr complex& operator=(const T& x) {
    __re = x;
    __im = T();
    return *this;
  }
  template <class X> constexpr complex& operator=(const complex<X>& z) {
    __re = (T)z.real();
    __im = (T)z.imag();
    return *this;
  }
  constexpr complex& operator+=(const T& x) { __re += x; return *this; }
  constexpr complex& operator-=(const T& x) { __re -= x; return *this; }
  constexpr complex& operator*=(const T& x) { __re *= x; __im *= x; return *this; }
  constexpr complex& operator/=(const T& x) { __re /= x; __im /= x; return *this; }
//@cuda
  template <class X> constexpr complex& operator+=(const complex<X>& z) {
    __re += z.real(); __im += z.imag(); return *this;
  }
  template <class X> constexpr complex& operator-=(const complex<X>& z) {
    __re -= z.real(); __im -= z.imag(); return *this;
  }
  template <class X> constexpr complex& operator*=(const complex<X>& z) {
    using C = complex<decltype(T() * X())>;
    return *this = C(*this) *= C(z);
  }
  template <class X> constexpr complex& operator/=(const complex<X>& z) {
    using C = complex<decltype(T() * X())>;
    return *this = C(*this) /= C(z);
  }
//@else
  template <class X> requires(!is_same_v<X, T>) constexpr complex& operator+=(const complex<X>& z) { __re += (T)z.real(), __im += (T)z.imag(); return *this; }
  template <class X> requires(!is_same_v<X, T>) constexpr complex& operator-=(const complex<X>& z) { __re -= (T)z.real(), __im -= (T)z.imag(); return *this; }
  template <class X> requires(!is_same_v<X, T>) constexpr complex& operator*=(const complex<X>& z) { return *this *= complex((T)z.real(), (T)z.imag()); }
  template <class X> requires(!is_same_v<X, T>) constexpr complex& operator/=(const complex<X>& z) { return *this /= complex((T)z.real(), (T)z.imag()); }
//@end-cuda
  constexpr complex& operator+=(const complex& z) { __re += z.__re; __im += z.__im; return *this; }
  constexpr complex& operator-=(const complex& z) { __re -= z.__re; __im -= z.__im; return *this; }
  constexpr complex& operator*=(const complex& z) {
    T r = __re * z.__re - __im * z.__im;
    T i = __re * z.__im + __im * z.__re;
    if constexpr (is_floating_point_v<T>)
      if (r != r && i != i) return *this = __ftl_cmul_inf(__re, __im, z.__re, z.__im);
    __re = r;
    __im = i;
    return *this;
  }
  constexpr complex& operator/=(const complex& z) {
    if constexpr (is_floating_point_v<T> && sizeof(T) <= 8)
      if (!__builtin_is_constant_evaluated()) {
        __ftl_cplx q = ::__ftl_cdiv(::__ftl_cmk(__re, __im), ::__ftl_cmk(z.__re, z.__im));
        __re = (T)q.re, __im = (T)q.im;
        return *this;
      }
    if constexpr (is_floating_point_v<T> && sizeof(T) <= 4) {
      complex<double> q = complex<double>::__ftl_cdiv(__re, __im, z.__re, z.__im);
      __re = (T)q.real(), __im = (T)q.imag();
    } else if constexpr (is_floating_point_v<T>) {
      *this = __ftl_cdiv(__re, __im, z.__re, z.__im);
    } else {
      T r = __re * z.__re + __im * z.__im;
      T n = z.__re * z.__re + z.__im * z.__im;
      __im = (__im * z.__re - __re * z.__im) / n;
      __re = r / n;
    }
    return *this;
  }
  static complex __ftl_cdiv(T a, T b, T c, T d) {
    using L = numeric_limits<T>;
    const T half = L::max() / 2, low = L::min() * 4 / L::epsilon(), be = 8 / (L::epsilon() * L::epsilon()),
            inf = L::infinity();
    auto fa = [](T v) { return v < 0 ? -v : v; };
    auto fin = [&](T v) { return v == v && fa(v) != inf; };
    auto box = [&](T v) { return (T)copysign(fa(v) == inf ? (T)1 : (T)0, v); };
    constexpr bool ld = is_same_v<T, long double>;
    auto sc = [](T v, int k) -> T { if constexpr (ld) return scalbnl(v, k); else return ldexp(v, k); };
    auto lg = [](T v) { if constexpr (ld) return ilogbl(v); else return ilogb(v); };
    bool sw = fa(d) > fa(c);
    T p = sw ? b : a, q = sw ? -a : b, g = sw ? d : c, h = sw ? -c : d, x[2], u, v;
    auto in = [](T v) {
      T m = v < 0 ? -v : v;
      return m <= (T)0x1p250 && (m >= (T)0x1p-250 || m == 0);
    };
    if (in(a) && in(b) && in(c) && in(d) && g != 0) {
      T r = h / g, t = g + h * r;
      return complex((p + q * r) / t, (q - p * r) / t);
    }
    T ab = fa(a) < fa(b) || a != a ? fa(b) : fa(a), cd = fa(c) < fa(d) || c != c ? fa(d) : fa(c);
//@cuda
    int e = 0, k, bexp = lg(be);
//@else
    int e = 0, k, bexp = 2 * L::digits + 1;
//@end-cuda
    if (ab >= half) p /= 2, q /= 2, ab /= 2, e = 1;
    if (cd >= half) g /= 2, h /= 2, cd /= 2, e -= 1;
    if (ab <= low) p *= be, q *= be, ab *= be, e -= bexp;
    if (cd <= low) g *= be, h *= be, cd *= be, e += bexp;
    if (ab != 0 && ab < cd && cd != inf && (k = lg(cd) - lg(ab) - 2) > 0) p = sc(p, k), q = sc(q, k), e -= k;
    T r = h / g, t = g + h * r;
    for (int i = 0; i < 2; i++)
      u = i ? q : p, v = i ? -p : q,
      x[i] = fa(r) < L::min() ? (u + (fa(v / g) == inf ? v * h / g : h * (v / g))) / t
             : v * r != 0 || v == 0 ? (u + v * r) / t : u / t + v / t * r;
    if (x[0] != x[0] && x[1] != x[1]) {
      if (c == 0 && d == 0 && (a == a || b == b)) x[0] = (T)copysign(inf, c) * a, x[1] = (T)copysign(inf, c) * b;
      else if ((fa(a) == inf || fa(b) == inf) && fin(c) && fin(d))
        a = box(a), b = box(b), x[0] = inf * (a * c + b * d), x[1] = inf * (b * c - a * d);
      else if ((fa(c) == inf || fa(d) == inf) && fin(a) && fin(b))
        c = box(c), d = box(d), x[0] = 0 * (a * c + b * d), x[1] = 0 * (b * c - a * d);
    }
    return complex(sc(x[0], e), sc(x[1], e));
  }
};
template <class T> inline constexpr bool __ftl_tuple_like<complex<T>> = true;
template <unsigned long I, class T> struct tuple_element<I, complex<T>> {
  static_assert(I < 2, "complex has two elements");
  using type = T;
};
template <unsigned long I, class T> constexpr T& get(complex<T>& z) noexcept {
  static_assert(I < 2, "complex has two elements");
  if constexpr (I == 0) return z.__re;
  else return z.__im;
}
template <unsigned long I, class T> constexpr const T& get(const complex<T>& z) noexcept { return get<I>(const_cast<complex<T>&>(z)); }
template <unsigned long I, class T> constexpr T&& get(complex<T>&& z) noexcept { return static_cast<T&&>(get<I>(z)); }
template <unsigned long I, class T> constexpr const T&& get(const complex<T>&& z) noexcept { return static_cast<const T&&>(get<I>(z)); }
template <class T> complex<T> __ftl_cmul_inf(T a, T b, T c, T d) {
  auto inf = [](T v) { return v - v != v - v && v == v; };
  auto box = [&](T& v) { v = copysign(inf(v) ? (T)1 : (T)0, v); };
  auto zn = [](T& v) { if (v != v) v = copysign((T)0, v); };
  T ac = a * c, bd = b * d, ad = a * d, bc = b * c;
  bool rec = false;
  if (inf(a) || inf(b)) { box(a); box(b); zn(c); zn(d); rec = true; }
  if (inf(c) || inf(d)) { box(c); box(d); zn(a); zn(b); rec = true; }
  if (!rec && (inf(ac) || inf(bd) || inf(ad) || inf(bc))) { zn(a); zn(b); zn(c); zn(d); rec = true; }
  if (!rec) return complex<T>(ac - bd, ad + bc);
  const T I = numeric_limits<T>::infinity();
  return complex<T>(I * (a * c - b * d), I * (a * d + b * c));
}
template <class T> constexpr complex<T> operator+(const complex<T>& a, const complex<T>& b) { complex<T> r = a; return r += b; }
template <class T> constexpr complex<T> operator+(const complex<T>& a, const T& b) { complex<T> r = a; return r += b; }
template <class T> constexpr complex<T> operator+(const T& a, const complex<T>& b) { complex<T> r = b; return r += a; }
template <class T> constexpr complex<T> operator-(const complex<T>& a, const complex<T>& b) { complex<T> r = a; return r -= b; }
template <class T> constexpr complex<T> operator-(const complex<T>& a, const T& b) { complex<T> r = a; return r -= b; }
template <class T> constexpr complex<T> operator-(const T& a, const complex<T>& b) { return complex<T>(a - b.real(), -b.imag()); }
template <class T> constexpr complex<T> operator*(const complex<T>& a, const complex<T>& b) { complex<T> r = a; return r *= b; }
template <class T> constexpr complex<T> operator*(const complex<T>& a, const T& b) { complex<T> r = a; return r *= b; }
template <class T> constexpr complex<T> operator*(const T& a, const complex<T>& b) { complex<T> r = b; return r *= a; }
template <class T> constexpr complex<T> operator/(const complex<T>& a, const complex<T>& b) { complex<T> r = a; return r /= b; }
template <class T> constexpr complex<T> operator/(const complex<T>& a, const T& b) { complex<T> r = a; return r /= b; }
template <class T> constexpr complex<T> operator/(const T& a, const complex<T>& b) { complex<T> r = a; return r /= b; }
template <class T> constexpr complex<T> operator+(const complex<T>& a) { return a; }
template <class T> constexpr complex<T> operator-(const complex<T>& a) { return complex<T>(-a.real(), -a.imag()); }
template <class T> constexpr bool operator==(const complex<T>& a, const complex<T>& b) { return a.real() == b.real() && a.imag() == b.imag(); }
template <class T> constexpr bool operator==(const complex<T>& a, const T& b) { return a.real() == b && a.imag() == T(); }
template <class T> constexpr bool operator!=(const complex<T>& a, const complex<T>& b) { return !(a == b); }
template <class T> constexpr T real(const complex<T>& z) { return z.real(); }
template <class T> constexpr T imag(const complex<T>& z) { return z.imag(); }
template <class T> using __ftl_cplx_r = conditional_t<is_floating_point_v<T>, T, double>;
template <class T> requires(is_arithmetic_v<T>) constexpr __ftl_cplx_r<T> real(T x) { return x; }
template <class T> requires(is_arithmetic_v<T>) constexpr __ftl_cplx_r<T> imag(T) { return 0; }
template <class T> T abs(const complex<T>& z) {
  if constexpr (is_same_v<T, long double>) {
    return hypotl(z.real(), z.imag());
  } else if constexpr (is_same_v<T, _Float128>) {
    return hypot(z.real(), z.imag());
  } else if constexpr (is_floating_point_v<T>) {
    return (T)hypot((double)z.real(), (double)z.imag());
  } else {
    T x = z.real() < 0 ? -z.real() : z.real(), y = z.imag() < 0 ? -z.imag() : z.imag();
    T s = x < y ? y : x;
    if (s == T()) return s;
    x = z.real() / s;
    y = z.imag() / s;
    return s * (T)sqrt((double)(x * x + y * y));
  }
}
template <class T> T arg(const complex<T>& z) {
  if constexpr (is_same_v<T, long double>) return atan2l(z.imag(), z.real());
  else if constexpr (is_same_v<T, float>) return atan2f(z.imag(), z.real());
  else if constexpr (is_same_v<T, _Float128>) return atan2(z.imag(), z.real());
  else return (T)atan2((double)z.imag(), (double)z.real());
}
template <class T> constexpr T norm(const complex<T>& z) { return z.real() * z.real() + z.imag() * z.imag(); }
template <class T> constexpr complex<T> conj(const complex<T>& z) { return complex<T>(z.real(), -z.imag()); }
template <class T> complex<T> polar(const T& rho, const T& theta = T()) {
  using R = __ftl_cplx_r<T>;
  if constexpr (is_same_v<T, long double>) return complex<T>(rho * cosl(theta), rho * sinl(theta));
  else return complex<T>(rho * (T)cos((R)theta), rho * (T)sin((R)theta));
}
template <class T> complex<T> proj(const complex<T>& z) {
  if (isinf(z.real()) || isinf(z.imag())) return complex<T>(numeric_limits<T>::infinity(), copysign(T(), z.imag()));
  return z;
}
template <class T> requires(is_arithmetic_v<T>) __ftl_cplx_r<T> arg(T x) { return atan2(__ftl_cplx_r<T>(0), __ftl_cplx_r<T>(x)); }
template <class T> requires(is_arithmetic_v<T>) constexpr __ftl_cplx_r<T> norm(T x) { return __ftl_cplx_r<T>(x) * __ftl_cplx_r<T>(x); }
template <class T> requires(is_arithmetic_v<T>) constexpr complex<__ftl_cplx_r<T>> conj(T x) { return conj(complex<__ftl_cplx_r<T>>(x)); }
template <class T> requires(is_arithmetic_v<T>) complex<__ftl_cplx_r<T>> proj(T x) { return proj(complex<__ftl_cplx_r<T>>(x)); }
template <class T> complex<T> __ftl_ld_k(int op, T x, T y) {
  using C = complex<T>;
  constexpr T pi_2 = 1.57079632679489661923132169163975144L, ln2 = 0.693147180559945309417232121458176568L;
  auto rot = [](C r) { return C(r.imag(), -r.real()); };
  auto sqrt_ = [](T a, T b) {
    if (a == 0 && b == 0) return C(0, b);
    T aa = fabsl(a), ab = fabsl(b), back = 1;
    if (aa >= 0x1p16380L || ab >= 0x1p16380L) aa *= 0.25L, ab *= 0.25L, back = 2;
    else if (aa < 0x1p-16300L && ab < 0x1p-16300L) aa *= 0x1p128L, ab *= 0x1p128L, back = 0x1p-64L;
    T t = sqrtl(0.5L * (aa + hypotl(aa, ab))), u = ab / (2 * t);
    t *= back, u *= back;
    return a >= 0 ? C(t, copysignl(u, b)) : C(u, copysignl(t, b));
  };
  auto sq_m1 = [](T a, T b) {
    T aa = a * a, bb = b * b, t = aa - 1, v = t - aa, e = (aa - (t - v)) + (-1 - v);
    return (t + bb) + (e + fmal(a, a, -aa) + fmal(b, b, -bb));
  };
  T ax = fabsl(x), ay = fabsl(y), a = ax > ay ? ax : ay, b = ax > ay ? ay : ax;
  bool big = a >= 0x1p28L;
  T L = big ? logl(hypotl(x * 0.5L, y * 0.5L)) + 2 * ln2 : 0;
  auto asin_k = [&](T u, T v) {
    C p = sqrt_(1 - u, -v), q = sqrt_(1 + u, v);
    return C(atan2l(u, p.real() * q.real() - p.imag() * q.imag()), asinhl(p.real() * q.imag() - p.imag() * q.real()));
  };
  if (op == 5 || op == 6 || op == 8) {
    C r = __ftl_ld_k(op == 5 ? 3 : op == 6 ? 4 : 7, -y, x);
    return op == 6 ? r : rot(r);
  }
  switch (op) {
    case 0: {
      if (y == 0) return C(expl(x), y);
      T e = expl(x > 11000 ? x * 0.5L : x), f = x > 11000 ? e : 1;
      return C(e * cosl(y) * f, e * sinl(y) * f);
    }
    case 3:
    case 4: {
      if (y == 0) return op == 3 ? C(sinhl(x), y) : C(coshl(x), copysignl(1, x) * y);
      T e = ax > 11000 ? expl(ax * 0.5L) : 1, s = sinl(y), c = cosl(y);
      T sh = ax > 11000 ? copysignl(0.5L * e, x) : sinhl(x), ch = ax > 11000 ? 0.5L * e : coshl(x);
      return op == 3 ? C(sh * c * e, ch * s * e) : C(ch * c * e, sh * s * e);
    }
    case 7: {
      if (ax > 23) return C(copysignl(1, x), 4 * sinl(y) * cosl(y) * expl(-2 * ax));
      T t = tanl(y), g = 1 + t * t, s = sinhl(x), d = 1 + g * s * s;
      return C(g * sqrtl(1 + s * s) * s / d, t / d);
    }
    case 1:
      if (a >= 0.5L && a <= 2) return C(0.5L * log1pl(sq_m1(a, b)), atan2l(y, x));
      return C(a > 0x1p16380L ? logl(hypotl(x * 0.5L, y * 0.5L)) + ln2 : logl(hypotl(x, y)), atan2l(y, x));
    case 2: return sqrt_(x, y);
    case 9: return big ? C(copysignl(L, x), atan2l(y, ax)) : rot(asin_k(-y, x));
    case 10: return big ? C(copysignl(atan2l(ax, ay), x), copysignl(L, y)) : asin_k(x, y);
    case 11: {
      if (big) return C(atan2l(ay, x), -copysignl(L, y));
      C p = sqrt_(1 - x, -y), q = sqrt_(1 + x, y);
      return C(2 * atan2l(p.real(), q.real()), asinhl(q.real() * p.imag() - q.imag() * p.real()));
    }
    case 12: {
      if (big) return C(L, copysignl(atan2l(ay, x), y));
      C p = sqrt_(x - 1, y), q = sqrt_(x + 1, y);
      return C(asinhl(p.real() * q.real() + p.imag() * q.imag()), 2 * atan2l(p.imag(), q.real()));
    }
    default: {
      if (op == 14) { T t = x; x = -y, y = t, ax = fabsl(x), ay = fabsl(y); }
      T re, im;
      if (ax - ax != 0 || ay - ay != 0) {
        re = 0, im = copysignl(pi_2, y);
      } else if (big) {
        T h = hypotl(ax, ay);
        re = ax / h / h, im = 0.5L * atan2l(2 * (y / h), -h);
      } else {
        T h = hypotl(1 - ax, ay);
        re = h < 0x1p-8000L ? 0.25L * (logl(4 * ax) - 2 * logl(h)) : 0.25L * log1pl(4 * ax / (h * h));
        im = 0.5L * atan2l(2 * y, a >= 0.5L && a <= 2 ? 0 - sq_m1(a, b) : (1 - ax) * (1 + ax) - ay * ay);
      }
      C r(copysignl(re, x), im);
      return op == 14 ? rot(r) : r;
    }
  }
}
template <class T> complex<T> __ftl_cker(int op, const complex<T>& z, const complex<T>& w = {}) {
  if constexpr (is_same_v<T, long double>) {
    if (op == 15) return exp(w * log(z));
    T x = z.real(), y = z.imag();
    if ((op == 1 || op >= 9) && x == x && y == y) return __ftl_ld_k(op, x, y);
    if ((op == 2 || (op != 1 && op < 9 && numeric_limits<T>::digits == 64)) && x - x == 0 && y - y == 0) return __ftl_ld_k(op, x, y);
  }
  if constexpr (is_same_v<T, _Float128>) {
    __ftl_cplxf128 r = ::__ftl_ckf128(op, ::__ftl_cf128_mk(z.real(), z.imag()), ::__ftl_cf128_mk(w.real(), w.imag()));
    return complex<T>(r.re, r.im);
  } else if constexpr (is_same_v<T, float>) {
    __ftl_cplxf r = ::__ftl_ckf(op, __ftl_cmkf(z.real(), z.imag()), __ftl_cmkf(w.real(), w.imag()));
    return complex<T>(r.re, r.im);
  }
  __ftl_cplx r = ::__ftl_ck(op, __ftl_cmk((double)z.real(), (double)z.imag()),
                            __ftl_cmk((double)w.real(), (double)w.imag()));
  return complex<T>((T)r.re, (T)r.im);
}
template <class T> complex<T> exp(const complex<T>& z) { return __ftl_cker(0, z); }
template <class T> complex<T> log(const complex<T>& z) { return __ftl_cker(1, z); }
template <class T> complex<T> sqrt(const complex<T>& z) { return __ftl_cker(2, z); }
template <class T> complex<T> sinh(const complex<T>& z) { return __ftl_cker(3, z); }
template <class T> complex<T> cosh(const complex<T>& z) { return __ftl_cker(4, z); }
template <class T> complex<T> sin(const complex<T>& z) { return __ftl_cker(5, z); }
template <class T> complex<T> cos(const complex<T>& z) { return __ftl_cker(6, z); }
template <class T> complex<T> tanh(const complex<T>& z) { return __ftl_cker(7, z); }
template <class T> complex<T> tan(const complex<T>& z) { return __ftl_cker(8, z); }
template <class T> complex<T> asinh(const complex<T>& z) { return __ftl_cker(9, z); }
template <class T> complex<T> asin(const complex<T>& z) { return __ftl_cker(10, z); }
template <class T> complex<T> acos(const complex<T>& z) { return __ftl_cker(11, z); }
template <class T> complex<T> acosh(const complex<T>& z) { return __ftl_cker(12, z); }
template <class T> complex<T> atanh(const complex<T>& z) { return __ftl_cker(13, z); }
template <class T> complex<T> atan(const complex<T>& z) { return __ftl_cker(14, z); }
template <class T> complex<T> log10(const complex<T>& z) { return log(z) / (T)log(conditional_t<is_same_v<T, _Float128>, T, double>(10)); }
template <class T> complex<T> __ftl_cpow_u(complex<T> x, unsigned n) {
  complex<T> acc(1);
  if (n == 0) return acc;
  unsigned bit = 1u << (31 - __builtin_clz(n));
  acc = x;
  for (bit >>= 1; bit != 0; bit >>= 1) {
    acc *= acc;
    if (n & bit) acc *= x;
  }
  return acc;
}
template <class T> complex<T> pow(const complex<T>& z, int n) {
  return n < 0 ? complex<T>(1) / __ftl_cpow_u(z, -(unsigned)n) : __ftl_cpow_u(z, (unsigned)n);
}
template <class T> complex<T> pow(const complex<T>& x, const T& y) {
  using R = __ftl_cplx_r<T>;
  if (x.imag() == T() && x.real() > T()) {
    if constexpr (is_same_v<T, long double>) return complex<T>(powl(x.real(), y));
    else return complex<T>((T)pow((R)x.real(), (R)y));
  }
  complex<T> t = log(x);
  if constexpr (is_same_v<T, long double>) return polar<T>(expl(y * logl(abs(x))), y * t.imag());
  else return polar<T>((T)exp((R)(y * t.real())), y * t.imag());
}
template <class T> complex<T> pow(const T& x, const complex<T>& y) {
  using R = __ftl_cplx_r<T>;
  if (!(x > T())) return pow(complex<T>(x), y);
  if constexpr (is_same_v<T, long double>) return polar<T>(powl(x, y.real()), y.imag() * logl(x));
  else return polar<T>((T)pow((R)x, (R)y.real()), y.imag() * (T)log((R)x));
}
template <class T> complex<T> pow(const complex<T>& x, const complex<T>& y) { return __ftl_cker(15, x, y); }
template <class T, class U> requires(is_arithmetic_v<U> && !is_same_v<U, T> && !is_same_v<U, int>)
complex<common_type_t<T, __ftl_cplx_r<U>>> pow(const complex<T>& x, const U& y) {
  using R = common_type_t<T, __ftl_cplx_r<U>>;
  return pow(complex<R>(x), (R)y);
}
template <class T, class U> requires(is_arithmetic_v<T> && !is_same_v<T, U>)
complex<common_type_t<__ftl_cplx_r<T>, U>> pow(const T& x, const complex<U>& y) {
  using R = common_type_t<__ftl_cplx_r<T>, U>;
  return pow((R)x, complex<R>(y));
}
template <class T, class U> requires(!is_same_v<T, U>)
complex<common_type_t<T, U>> pow(const complex<T>& x, const complex<U>& y) {
  using R = common_type_t<T, U>;
  return pow(complex<R>(x), complex<R>(y));
}
template <class T, class C, class Tr> basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const complex<T>& z) {
  constexpr bool narrow = is_same_v<basic_ostream<C, Tr>, ostream>;
  if constexpr (narrow)
    if (!os.width()) return os << '(' << z.real() << ',' << z.imag() << ')';
  basic_ostringstream<C, Tr> s;
  s.flags(os.flags());
  if constexpr (!narrow) s.imbue(os.getloc());
  s.precision(os.precision());
  s << '(' << z.real() << ',' << z.imag() << ')';
  return os << s.str();
}
inline complex<double> operator""i(long double v) { return complex<double>(0, (double)v); }
inline complex<double> operator""i(unsigned long long v) { return complex<double>(0, (double)v); }
inline complex<long double> operator""il(long double v) { return complex<long double>(0, v); }
inline complex<long double> operator""il(unsigned long long v) { return complex<long double>(0, (long double)v); }
inline complex<float> operator""if(long double v) { return complex<float>(0, (float)v); }
inline complex<float> operator""if(unsigned long long v) { return complex<float>(0, (float)v); }
template <class T, class C, class Tr>
basic_istream<C, Tr>& operator>>(basic_istream<C, Tr>& is, complex<T>& z) {
  T re = T(), im = T();
  C c{};
  if (!(is >> c)) return is;
  const C open = is.widen('('), comma = is.widen(','), close = is.widen(')');
  bool ok = c != open ? is.unget() && is >> re
                     : is >> re >> c && (c == close || (c == comma && is >> im >> c && c == close));
  if (!ok && c != open && is) is.putback(c);
  if (!ok) is.setstate(ios_base::failbit);
  else z = complex<T>(re, im);
  return is;
}
//@section numbers
namespace numbers {
template <class T> using __ftl_num_fp = enable_if_t<is_floating_point_v<T>, T>;
template <class T> inline constexpr T e_v = __ftl_num_fp<T>(2.718281828459045) + T(1.4456468917292502e-16) + T(-2.1277171080381768e-33);
template <class T> inline constexpr T log2e_v = __ftl_num_fp<T>(1.4426950408889634) + T(2.0355273740931033e-17) + T(-1.0614659956117258e-33);
template <class T> inline constexpr T log10e_v = __ftl_num_fp<T>(0.4342944819032518) + T(1.098319650216765e-17) + T(3.717181233110959e-34);
template <class T> inline constexpr T pi_v = __ftl_num_fp<T>(3.141592653589793) + T(1.2246467991473532e-16) + T(-2.9947698097183397e-33);
template <class T> inline constexpr T inv_pi_v = __ftl_num_fp<T>(0.3183098861837907) + T(-1.9678676675182486e-17) + T(-1.0721436282893004e-33);
template <class T> inline constexpr T inv_sqrtpi_v = __ftl_num_fp<T>(0.5641895835477563) + T(7.66772980658294e-18) + T(-2.382842298346843e-34);
template <class T> inline constexpr T ln2_v = __ftl_num_fp<T>(0.6931471805599453) + T(2.3190468138462996e-17) + T(5.707708438416212e-34);
template <class T> inline constexpr T ln10_v = __ftl_num_fp<T>(2.302585092994046) + T(-2.1707562233822494e-16) + T(-9.984262454465777e-33);
template <class T> inline constexpr T sqrt2_v = __ftl_num_fp<T>(1.4142135623730951) + T(-9.667293313452913e-17) + T(4.1386753086994136e-33);
template <class T> inline constexpr T sqrt3_v = __ftl_num_fp<T>(1.7320508075688772) + T(1.0035084221806903e-16) + T(-1.4959542475733896e-33);
template <class T> inline constexpr T inv_sqrt3_v = __ftl_num_fp<T>(0.5773502691896257) + T(3.3450280739356345e-17) + T(-2.552976689870848e-33);
template <class T> inline constexpr T egamma_v = __ftl_num_fp<T>(0.5772156649015329) + T(-4.942915152430645e-18) + T(-2.322111740706957e-34);
template <class T> inline constexpr T phi_v = __ftl_num_fp<T>(1.618033988749895) + T(-5.432115203682506e-17) + T(2.6543252083815655e-33);
inline constexpr double e = e_v<double>, log2e = log2e_v<double>, log10e = log10e_v<double>, pi = pi_v<double>,
    inv_pi = inv_pi_v<double>, inv_sqrtpi = inv_sqrtpi_v<double>, ln2 = ln2_v<double>, ln10 = ln10_v<double>,
    sqrt2 = sqrt2_v<double>, sqrt3 = sqrt3_v<double>, inv_sqrt3 = inv_sqrt3_v<double>, egamma = egamma_v<double>,
    phi = phi_v<double>;
}
