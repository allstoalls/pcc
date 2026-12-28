// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section cmath math.h
template <class A, class B> using __ftl_fp2_t = decltype(conditional_t<is_integral_v<A>, double, A>() + conditional_t<is_integral_v<B>, double, B>());
typedef float float_t;
typedef double double_t;
//@section stdfloat cmath math.h
using float16_t = _Float16;
using bfloat16_t = __bf16;
using float128_t = _Float128;
using float32_t = _Float32;
using float64_t = _Float64;
//@section cmath math.h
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
  template <class T> requires is_integral_v<T> double N(T x) { return N((double)x); }
#define __FTL_MATH1(N) inline float N(float x) { return N##f(x); } __FTL_MATH1L(N)
#define __FTL_MATH1D(N) inline float N(float x) { return (float)N((double)x); } __FTL_MATH1L(N)
__FTL_MATH1(sin) __FTL_MATH1(cos) __FTL_MATH1(tan) __FTL_MATH1(asin) __FTL_MATH1(acos) __FTL_MATH1(atan)
__FTL_MATH1(sinh) __FTL_MATH1(cosh) __FTL_MATH1(tanh) __FTL_MATH1(asinh) __FTL_MATH1(acosh) __FTL_MATH1(atanh)
__FTL_MATH1(exp) __FTL_MATH1(exp2) __FTL_MATH1(expm1) __FTL_MATH1(log) __FTL_MATH1(log2) __FTL_MATH1(log10)
__FTL_MATH1(log1p) __FTL_MATH1(cbrt) __FTL_MATH1D(floor) __FTL_MATH1D(ceil) __FTL_MATH1D(round) __FTL_MATH1D(trunc)
__FTL_MATH1D(rint) __FTL_MATH1D(nearbyint) __FTL_MATH1(erf) __FTL_MATH1(erfc) __FTL_MATH1(tgamma) __FTL_MATH1(lgamma)
__FTL_MATH1D(logb)
inline float sqrt(float x) { return sqrtf(x); }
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
    return N(R(x), R(y)); \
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
  x = x < 0 ? -x : x;
  y = y < 0 ? -y : y;
  z = z < 0 ? -z : z;
  if (x == (T)__builtin_inf() || y == (T)__builtin_inf() || z == (T)__builtin_inf()) return (T)__builtin_inf();
  T a = x < y ? (y < z ? z : y) : (x < z ? z : x);
  if (a == 0) return 0;
  return a * sqrt((x / a) * (x / a) + (y / a) * (y / a) + (z / a) * (z / a));
}
inline float hypot(float x, float y, float z) { return __ftl_hypot3(x, y, z); }
template <class A, class B, class C> requires(is_arithmetic_v<A> && is_arithmetic_v<B> && is_arithmetic_v<C>)
__ftl_fp2_t<__ftl_fp2_t<A, B>, C> hypot(A x, B y, C z) {
  using R = __ftl_fp2_t<__ftl_fp2_t<A, B>, C>;
  return __ftl_hypot3((R)x, (R)y, (R)z);
}
inline float fmin(float x, float y) { return fminf(x, y); }
template <class A, class B> requires(is_arithmetic_v<A> && is_arithmetic_v<B>) __ftl_fp2_t<A, B> fmin(A x, B y) {
  __ftl_fp2_t<A, B> a = x, b = y;
  return a < b || b != b ? a : b;
}
inline float fmax(float x, float y) { return fmaxf(x, y); }
template <class A, class B> requires(is_arithmetic_v<A> && is_arithmetic_v<B>) __ftl_fp2_t<A, B> fmax(A x, B y) {
  __ftl_fp2_t<A, B> a = x, b = y;
  return a > b || b != b ? a : b;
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
    int e = 0, k, bexp = 2 * L::digits + 1;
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
  switch (op) {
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
    if (op == 2 && x - x == 0 && y - y == 0) return __ftl_ld_k(op, x, y);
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
