// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

int fegetround(void);
int fegetexcept(void);
double modf(double x, double* ip);
int feraiseexcept(int e);

#define __FTL_SF_SIGN 0x8000000000000000UL
#define __FTL_SF_INF 0x7fff000000000000UL
#define __FTL_SF_QUIET 0x0000800000000000UL
#define __FTL_SF_FRAC 0x0000ffffffffffffUL
#define __FTL_SF_TIES_AWAY 1
#if defined(__x86_64__)
#define __FTL_SF_NAN (__FTL_SF_SIGN | __FTL_SF_INF | __FTL_SF_QUIET)
#else
#define __FTL_SF_NAN (__FTL_SF_INF | __FTL_SF_QUIET)
#endif

enum { __FTL_SF_FINITE, __FTL_SF_ZERO, __FTL_SF_INFINITE, __FTL_SF_ISNAN };
struct __ftl_sf { unsigned long hi, lo; long e; int s, c; };

static struct __ftl_u128 __ftl_sf_pair(unsigned long hi, unsigned long lo) {
  struct __ftl_u128 r;
  r.lo = lo, r.hi = hi;
  return r;
}
static struct __ftl_u128 __ftl_sf_plus(struct __ftl_u128 a, struct __ftl_u128 b) {
  unsigned long lo = a.lo + b.lo;
  return __ftl_sf_pair(a.hi + b.hi + (lo < a.lo), lo);
}
static struct __ftl_u128 __ftl_sf_minus(struct __ftl_u128 a, struct __ftl_u128 b) {
  return __ftl_sf_pair(a.hi - b.hi - (a.lo < b.lo), a.lo - b.lo);
}
static int __ftl_sf_less(struct __ftl_u128 a, struct __ftl_u128 b) {
  return a.hi < b.hi || (a.hi == b.hi && a.lo < b.lo);
}
static struct __ftl_u128 __ftl_sf_shl(struct __ftl_u128 a, int n) {
  if (n >= 64) return __ftl_sf_pair(a.lo << (n - 64), 0);
  return n ? __ftl_sf_pair(a.hi << n | a.lo >> (64 - n), a.lo << n) : a;
}
static struct __ftl_u128 __ftl_sf_shr(struct __ftl_u128 a, long n, int* rest) {
  unsigned long out = 0, below = 0;
  if (n > 192) n = 192;
  for (; n >= 64; n -= 64) below |= out, out = a.lo, a.lo = a.hi, a.hi = 0;
  if (n) {
    below |= out << (64 - n);
    out = out >> n | a.lo << (64 - n);
    a.lo = a.lo >> n | a.hi << (64 - n);
    a.hi >>= n;
  }
  *rest = (int)(out >> 63) << 1 | ((out << 1 | below) != 0);
  return a;
}
static struct __ftl_u128 __ftl_sf_scale(struct __ftl_u128 a, unsigned long b) {
  return __ftl_sf_pair(a.hi * b + __builtin_ftl_mulhi_u64(a.lo, b), a.lo * b);
}
static int __ftl_sf_round_up(int mode, int sign, int odd, int rest) {
  if (mode == 0) return rest + odd > 2;
  if (mode == __FTL_SF_TIES_AWAY) return rest >= 2;
  return rest && mode == (sign ? __FTL_FE_DOWNWARD : __FTL_FE_UPWARD);
}

static struct __ftl_u128 __ftl_sf_round(int sign, long e, struct __ftl_u128 m, int sticky, int p, long emax) {
  int rest, n, up, tiny = 0, flags = __FTL_FE_INEXACT, mode;
  long biased, drop = 128 - p;
  struct __ftl_u128 r, fraction;
  if (!m.hi) m.hi = m.lo, m.lo = 0, e -= 64;
  if (!m.hi) return m;
  n = __builtin_clzl(m.hi);
  m = __ftl_sf_shl(m, n);
  biased = e - n + 127 + emax;
  if (biased > 2 * emax) {
    feraiseexcept(__FTL_FE_OVERFLOW | __FTL_FE_INEXACT);
    r = __ftl_sf_shl(__ftl_sf_pair(0, 2 * emax + 1), p - 1);
    return __ftl_sf_round_up(fegetround(), sign, 1, 3) ? r : __ftl_sf_minus(r, __ftl_sf_pair(0, 1));
  }
  if (biased < 1) tiny = 1, drop += 1 - biased;
  r = __ftl_sf_shr(m, drop, &rest);
  rest |= sticky != 0;
  if (!tiny) r = __ftl_sf_plus(r, __ftl_sf_shl(__ftl_sf_pair(0, biased - 1), p - 1));
  if (!rest) {
    if (tiny && fegetexcept() & __FTL_FE_UNDERFLOW) feraiseexcept(__FTL_FE_UNDERFLOW);
    return r;
  }
  mode = fegetround();
  up = __ftl_sf_round_up(mode, sign, r.lo & 1, rest);
  if (biased == 0) {
    struct __ftl_u128 zeros = __ftl_sf_shr(__ftl_sf_pair(~m.hi, ~m.lo), 128 - p, &rest);
    (void)__ftl_sf_shr(m, 128 - p, &rest);
    tiny = (zeros.hi | zeros.lo) || !__ftl_sf_round_up(mode, sign, 1, rest | (sticky != 0));
  }
  r = __ftl_sf_plus(r, __ftl_sf_pair(0, up));
  if (tiny) flags |= __FTL_FE_UNDERFLOW;
  fraction = __ftl_sf_shl(r, 129 - p);
  if (biased == 2 * emax && up && !(fraction.hi | fraction.lo)) flags |= __FTL_FE_OVERFLOW;
  feraiseexcept(flags);
  return r;
}
static struct __ftl_u128 __ftl_sf_encode(struct __ftl_sf x, int p, long emax) {
  struct __ftl_u128 m = __ftl_sf_pair(x.hi, x.lo);
  int rest;
  if (x.c < __FTL_SF_INFINITE) return __ftl_sf_round(x.s, x.e, m, 0, p, emax);
  if (x.c == __FTL_SF_ISNAN && !(m.hi >> 62 & 1)) feraiseexcept(__FTL_FE_INVALID), m.hi |= 1UL << 62;
  return __ftl_sf_plus(__ftl_sf_shr(m, 128 - p, &rest), __ftl_sf_shl(__ftl_sf_pair(0, 2 * emax), p - 1));
}
static struct __ftl_sf __ftl_sf_make(int s, int c, long e, struct __ftl_u128 m) {
  struct __ftl_sf r;
  r.s = s, r.c = c, r.e = e, r.hi = m.hi, r.lo = m.lo;
  return r;
}
static struct __ftl_sf __ftl_sf_decode(int s, struct __ftl_u128 mag, int p, long emax) {
  int rest, n;
  long biased = (long)__ftl_sf_shr(mag, p - 1, &rest).lo;
  struct __ftl_u128 m = __ftl_sf_shl(mag, 128 - p);
  m.hi &= ~__FTL_SF_SIGN;
  if (biased == 2 * emax + 1) {
    int c = m.hi | m.lo ? __FTL_SF_ISNAN : __FTL_SF_INFINITE;
    m.hi |= __FTL_SF_SIGN;
    return __ftl_sf_make(s, c, 100000, m);
  }
  if (biased) m.hi |= __FTL_SF_SIGN;
  else if (!(m.hi | m.lo)) return __ftl_sf_make(s, __FTL_SF_ZERO, -100000, m);
  else {
    n = m.hi ? __builtin_clzl(m.hi) : 64 + __builtin_clzl(m.lo);
    m = __ftl_sf_shl(m, n);
    biased = 1 - n;
  }
  return __ftl_sf_make(s, __FTL_SF_FINITE, biased - emax - 127, m);
}

struct __ftl_f128 __ftl_f128_bits(unsigned long lo, unsigned long hi) {
  struct __ftl_f128 r;
  r.lo = lo, r.hi = hi;
  return r;
}
static struct __ftl_f128 __ftl_f128_signed(int sign, struct __ftl_u128 mag) {
  return __ftl_f128_bits(mag.lo, mag.hi | (unsigned long)sign << 63);
}
static struct __ftl_u128 __ftl_f128_mag(struct __ftl_f128 a) { return __ftl_sf_pair(a.hi & ~__FTL_SF_SIGN, a.lo); }
static struct __ftl_sf __ftl_f128_unpack(struct __ftl_f128 a) {
  return __ftl_sf_decode((int)(a.hi >> 63), __ftl_f128_mag(a), 113, 16383);
}
struct __ftl_f128 __ftl_f128_pack(int sign, long exp, unsigned long hi, unsigned long lo, int sticky) {
  return __ftl_f128_signed(sign, __ftl_sf_round(sign, exp, __ftl_sf_pair(hi, lo), sticky, 113, 16383));
}
static int __ftl_f128_isnan(struct __ftl_f128 a) {
  return __ftl_sf_less(__ftl_sf_pair(__FTL_SF_INF, 0), __ftl_f128_mag(a));
}
int __ftl_f128_issignaling(struct __ftl_f128 a) { return __ftl_f128_isnan(a) && !(a.hi & __FTL_SF_QUIET); }
static struct __ftl_f128 __ftl_f128_invalid(void) {
  feraiseexcept(__FTL_FE_INVALID);
  return __ftl_f128_bits(0, __FTL_SF_NAN);
}
static struct __ftl_f128 __ftl_f128_nan(struct __ftl_f128 a, struct __ftl_f128 b, int tie_a) {
  struct __ftl_u128 fa = __ftl_sf_pair(a.hi & __FTL_SF_FRAC, a.lo), fb = __ftl_sf_pair(b.hi & __FTL_SF_FRAC, b.lo);
  int take_a = tie_a ? !__ftl_sf_less(fa, fb) : __ftl_sf_less(fb, fa);
  if (__ftl_f128_issignaling(a) || __ftl_f128_issignaling(b)) feraiseexcept(__FTL_FE_INVALID);
  if (!__ftl_f128_isnan(b) || (take_a && __ftl_f128_isnan(a))) b = a;
  b.hi |= __FTL_SF_QUIET;
  return b;
}
static struct __ftl_f128 __ftl_f128_quiet(struct __ftl_f128 a) {
  return __ftl_f128_isnan(a) ? __ftl_f128_nan(a, a, 1) : a;
}
static int __ftl_f128_usual(unsigned long sign, long e, struct __ftl_u128 m, int sticky, struct __ftl_f128* r) {
  if ((unsigned long)(e - 1) >= 0x7ffd) return 0;
  unsigned long rest = (m.lo & 0x7fff) | (sticky != 0), lo = m.lo >> 15 | m.hi << 49;
  if (rest) {
    double t = __ftl_opaque(0x1p-60);
    if (1.0 + t != 1.0 - t) return 0;
  }
  r->lo = lo + (rest + (lo & 1) > 0x4000);
  r->hi = sign + ((unsigned long)(e - 1) << 48) + (m.hi >> 15) + (r->lo < lo);
  return 1;
}

static struct __ftl_sf __ftl_f128_sum(struct __ftl_f128 a, struct __ftl_f128 b, unsigned long flip) {
  struct __ftl_sf x, y;
  struct __ftl_u128 p, q;
  int rest;
  if (__ftl_f128_isnan(a) || __ftl_f128_isnan(b)) return __ftl_f128_unpack(__ftl_f128_nan(a, b, !flip));
  b.hi ^= flip;
  if (__ftl_sf_less(__ftl_f128_mag(a), __ftl_f128_mag(b))) {
    struct __ftl_f128 t = a;
    a = b, b = t;
  }
  x = __ftl_f128_unpack(a), y = __ftl_f128_unpack(b);
  if (x.c == __FTL_SF_INFINITE) return y.c == x.c && x.s != y.s ? __ftl_f128_unpack(__ftl_f128_invalid()) : x;
  p = __ftl_sf_shr(__ftl_sf_pair(x.hi, x.lo), 1, &rest);
  q = __ftl_sf_shr(__ftl_sf_pair(y.hi, y.lo), x.e - y.e + 1, &rest);
  q.lo |= rest != 0;
  p = x.s == y.s ? __ftl_sf_plus(p, q) : __ftl_sf_minus(p, q);
  if (x.s != y.s && !(p.hi | p.lo)) x.s = fegetround() == __FTL_FE_DOWNWARD;
  return __ftl_sf_make(x.s, __FTL_SF_FINITE, x.e + 1, p);
}
static struct __ftl_f128 __ftl_f128_addsub(struct __ftl_f128 a, struct __ftl_f128 b, unsigned long flip) {
  struct __ftl_f128 v = a, w = __ftl_f128_bits(b.lo, b.hi ^ flip);
  long ea = (long)(v.hi >> 48 & 0x7fff), eb = (long)(w.hi >> 48 & 0x7fff), d = ea - eb;
  if ((unsigned long)(ea - 1) < 0x7ffe && (unsigned long)(eb - 1) < 0x7ffe) {
    if (d < 0 || (d == 0 && __ftl_sf_less(__ftl_f128_mag(v), __ftl_f128_mag(w)))) {
      struct __ftl_f128 t = v;
      v = w, w = t, ea = eb, d = -d;
    }
    if (d <= 126) {
      struct __ftl_u128 p = __ftl_sf_pair(v.hi << 15 | v.lo >> 49 | __FTL_SF_SIGN, v.lo << 15);
      struct __ftl_u128 q = __ftl_sf_pair(w.hi << 15 | w.lo >> 49 | __FTL_SF_SIGN, w.lo << 15);
      int rest = 0;
      p.lo = p.lo >> 1 | p.hi << 63, p.hi >>= 1;
      d++;
      if (d >= 64) rest = q.lo != 0, q.lo = q.hi, q.hi = 0, d -= 64;
      if (d) {
        rest |= q.lo << (64 - d) != 0;
        q.lo = q.lo >> d | q.hi << (64 - d), q.hi >>= d;
      }
      q.lo |= (unsigned long)rest;
      p = (long)(v.hi ^ w.hi) < 0 ? __ftl_sf_minus(p, q) : __ftl_sf_plus(p, q);
      if (p.hi) {
        int z = __builtin_clzl(p.hi);
        if (z) p.hi = p.hi << z | p.lo >> (64 - z), p.lo <<= z;
        if (__ftl_f128_usual(v.hi & __FTL_SF_SIGN, ea + 1 - z, p, 0, &v)) return v;
      }
    }
  }
  struct __ftl_sf r = __ftl_f128_sum(a, b, flip);
  return __ftl_f128_signed(r.s, __ftl_sf_encode(r, 113, 16383));
}
struct __ftl_f128 __ftl_f128_add(struct __ftl_f128 a, struct __ftl_f128 b) { return __ftl_f128_addsub(a, b, 0); }
struct __ftl_f128 __ftl_f128_sub(struct __ftl_f128 a, struct __ftl_f128 b) {
  return __ftl_f128_addsub(a, b, __FTL_SF_SIGN);
}
static void __ftl_sf_mul(unsigned long* r, struct __ftl_sf x, struct __ftl_sf y) {
  struct __ftl_u128 low = __ftl_sf_pair(__builtin_ftl_mulhi_u64(x.lo, y.lo), x.lo * y.lo);
  struct __ftl_u128 high = __ftl_sf_pair(__builtin_ftl_mulhi_u64(x.hi, y.hi), x.hi * y.hi);
  struct __ftl_u128 mid = __ftl_sf_pair(__builtin_ftl_mulhi_u64(x.hi, y.lo), x.hi * y.lo);
  mid = __ftl_sf_plus(mid, __ftl_sf_pair(0, low.hi));
  high = __ftl_sf_plus(high, __ftl_sf_pair(0, mid.hi));
  mid = __ftl_sf_plus(__ftl_sf_pair(0, mid.lo), __ftl_sf_pair(__builtin_ftl_mulhi_u64(x.lo, y.hi), x.lo * y.hi));
  high = __ftl_sf_plus(high, __ftl_sf_pair(0, mid.hi));
  r[0] = low.lo, r[1] = mid.lo, r[2] = high.lo, r[3] = high.hi;
}
struct __ftl_f128 __ftl_f128_mul(struct __ftl_f128 a, struct __ftl_f128 b) {
  unsigned long r[4];
  long ea = (long)(a.hi >> 48 & 0x7fff), eb = (long)(b.hi >> 48 & 0x7fff);
  if ((unsigned long)(ea - 1) < 0x7ffe && (unsigned long)(eb - 1) < 0x7ffe) {
    struct __ftl_f128 v;
    struct __ftl_sf p, q;
    p.hi = a.hi << 15 | a.lo >> 49 | __FTL_SF_SIGN, p.lo = a.lo << 15;
    q.hi = b.hi << 15 | b.lo >> 49 | __FTL_SF_SIGN, q.lo = b.lo << 15;
    __ftl_sf_mul(r, p, q);
    int z = !(r[3] >> 63);
    if (z) r[3] = r[3] << 1 | r[2] >> 63, r[2] <<= 1;
    if (__ftl_f128_usual((a.hi ^ b.hi) & __FTL_SF_SIGN, ea + eb - 16382 - z, __ftl_sf_pair(r[3], r[2]),
                         (r[1] | r[0]) != 0, &v))
      return v;
  }
  struct __ftl_sf x = __ftl_f128_unpack(a), y = __ftl_f128_unpack(b);
  int s = x.s ^ y.s;
  if (x.c | y.c) {
    if (x.c == __FTL_SF_ISNAN || y.c == __FTL_SF_ISNAN) return __ftl_f128_nan(a, b, 1);
    if (x.c + y.c == __FTL_SF_ZERO + __FTL_SF_INFINITE) return __ftl_f128_invalid();
    return __ftl_f128_signed(s, __ftl_sf_pair((x.c | y.c) & __FTL_SF_INFINITE ? __FTL_SF_INF : 0, 0));
  }
  __ftl_sf_mul(r, x, y);
  return __ftl_f128_pack(s, x.e + y.e + 128, r[3], r[2], (r[1] | r[0]) != 0);
}
static unsigned long __ftl_sf_digit(struct __ftl_u128* r, struct __ftl_u128 b, int k) {
  unsigned long q = r->hi / ((b.hi >> 29) + 1) >> (29 - k);
  *r = __ftl_sf_minus(__ftl_sf_shl(*r, k), __ftl_sf_scale(b, q));
  return q;
}
struct __ftl_f128 __ftl_f128_div(struct __ftl_f128 a, struct __ftl_f128 b) {
  struct __ftl_sf x = __ftl_f128_unpack(a), y = __ftl_f128_unpack(b);
  struct __ftl_u128 r, d, q = __ftl_sf_pair(0, 0);
  int s = x.s ^ y.s, i;
  if (x.c | y.c) {
    if (x.c == __FTL_SF_ISNAN || y.c == __FTL_SF_ISNAN) return __ftl_f128_nan(a, b, 0);
    if (x.c == y.c) return __ftl_f128_invalid();
    if (y.c == __FTL_SF_ZERO && x.c == __FTL_SF_FINITE) feraiseexcept(__FTL_FE_DIVBYZERO);
    return __ftl_f128_signed(s, __ftl_sf_pair(x.c == __FTL_SF_INFINITE || y.c == __FTL_SF_ZERO ? __FTL_SF_INF : 0, 0));
  }
  r = __ftl_sf_shr(__ftl_sf_pair(x.hi, x.lo), 3, &i);
  d = __ftl_sf_shr(__ftl_sf_pair(y.hi, y.lo), 3, &i);
  for (i = 0; i < 4; i++) q = __ftl_sf_plus(__ftl_sf_shl(q, 29), __ftl_sf_pair(0, __ftl_sf_digit(&r, d, 29)));
  for (; !__ftl_sf_less(r, d); r = __ftl_sf_minus(r, d)) q = __ftl_sf_plus(q, __ftl_sf_pair(0, 1));
  struct __ftl_f128 v;
  i = __builtin_clzl(q.hi);
  if (__ftl_f128_usual((unsigned long)s << 63, x.e - y.e + 16394 - i, __ftl_sf_shl(q, i), (r.hi | r.lo) != 0, &v))
    return v;
  return __ftl_f128_pack(s, x.e - y.e - 4 * 29, q.hi, q.lo, (r.hi | r.lo) != 0);
}
struct __ftl_f128 __ftl_f128_neg(struct __ftl_f128 a) { return __ftl_f128_bits(a.lo, a.hi ^ __FTL_SF_SIGN); }
struct __ftl_f128 __ftl_f128_fabs(struct __ftl_f128 a) { return __ftl_f128_bits(a.lo, a.hi & ~__FTL_SF_SIGN); }
struct __ftl_f128 __ftl_f128_copysign(struct __ftl_f128 a, struct __ftl_f128 b) {
  return __ftl_f128_signed((int)(b.hi >> 63), __ftl_f128_mag(a));
}
static int __ftl_f128_compare(struct __ftl_f128 a, struct __ftl_f128 b, int signaling) {
  struct __ftl_u128 x = __ftl_f128_mag(a), y = __ftl_f128_mag(b);
  if (__ftl_f128_isnan(a) || __ftl_f128_isnan(b)) {
    if (signaling || __ftl_f128_issignaling(a) || __ftl_f128_issignaling(b)) feraiseexcept(__FTL_FE_INVALID);
    return 6;
  }
  if (!(x.hi | x.lo | y.hi | y.lo) || (a.hi == b.hi && a.lo == b.lo)) return 0;
  if ((a.hi ^ b.hi) >> 63) return 1 + (int)(a.hi >> 63);
  return 1 + (__ftl_sf_less(x, y) ^ (int)(a.hi >> 63));
}
int __ftl_f128_cmp(struct __ftl_f128 a, struct __ftl_f128 b) { return __ftl_f128_compare(a, b, 0); }
int __ftl_f128_cmps(struct __ftl_f128 a, struct __ftl_f128 b) { return __ftl_f128_compare(a, b, 1); }

static struct __ftl_sf __ftl_sf_from_int(struct __ftl_u128 a, int sgn) {
  int s = sgn && a.hi >> 63;
  return __ftl_sf_make(s, __FTL_SF_FINITE, 0, s ? __ftl_sf_minus(__ftl_sf_pair(0, 0), a) : a);
}
static struct __ftl_sf __ftl_sf_from_i64(long x) {
  return __ftl_sf_from_int(__ftl_sf_pair(x < 0 ? ~0UL : 0, (unsigned long)x), 1);
}
static struct __ftl_sf __ftl_sf_from_f64(double x) {
  union { double d; unsigned long u; } v;
  v.d = x;
  return __ftl_sf_decode((int)(v.u >> 63), __ftl_sf_pair(0, v.u & ~__FTL_SF_SIGN), 53, 1023);
}
static struct __ftl_f128 __ftl_f128_encode(struct __ftl_sf x) {
  return __ftl_f128_signed(x.s, __ftl_sf_encode(x, 113, 16383));
}
struct __ftl_f128 __ftl_f128_from_i64(long x) { return __ftl_f128_encode(__ftl_sf_from_i64(x)); }
struct __ftl_f128 __ftl_f128_from_u64(unsigned long x) { return __ftl_f128_pack(0, 0, 0, x, 0); }
struct __ftl_f128 __ftl_f128_from_f64(double x) {
  union { double d; unsigned long u; } v;
  v.d = x;
  unsigned long e = v.u >> 52 & 0x7ff;
  if (e - 1 < 0x7fe)
    return __ftl_f128_bits(v.u << 60, (v.u & __FTL_SF_SIGN) | (e + 16383 - 1023) << 48 | (v.u << 12 >> 16));
  return __ftl_f128_encode(__ftl_sf_from_f64(x));
}
struct __ftl_f128 __ftl_u128_to_f128(struct __ftl_u128 a, int sgn) {
  return __ftl_f128_encode(__ftl_sf_from_int(a, sgn));
}
double __ftl_f128_to_f64(struct __ftl_f128 a) {
  union { double d; unsigned long u; } v;
  v.u = __ftl_sf_encode(__ftl_f128_unpack(a), 53, 1023).lo | (a.hi & __FTL_SF_SIGN);
  return v.d;
}
float __ftl_f128_to_f32(struct __ftl_f128 a) {
  union { float f; unsigned u; } v;
  v.u = (unsigned)(__ftl_sf_encode(__ftl_f128_unpack(a), 24, 127).lo | a.hi >> 63 << 31);
  return v.f;
}
static unsigned long __ftl_f128_to_int(struct __ftl_f128 a, unsigned long pos, unsigned long neg, int mode) {
  struct __ftl_sf x = __ftl_f128_unpack(a);
  unsigned long max = x.s ? neg : pos;
  int rest = 0;
  struct __ftl_u128 r = __ftl_sf_pair(1, 0);
  if (x.c < __FTL_SF_INFINITE && x.e <= -64) r = __ftl_sf_shr(__ftl_sf_pair(x.hi, x.lo), -x.e, &rest);
  r = __ftl_sf_plus(r, __ftl_sf_pair(0, __ftl_sf_round_up(mode, x.s, r.lo & 1, rest)));
  if (r.hi || r.lo > max) r.lo = max, feraiseexcept(__FTL_FE_INVALID);
  else if (rest) feraiseexcept(__FTL_FE_INEXACT);
  return x.s ? 0 - r.lo : r.lo;
}
long __ftl_f128_to_i64(struct __ftl_f128 a) {
  return (long)__ftl_f128_to_int(a, ~__FTL_SF_SIGN, __FTL_SF_SIGN, __FTL_FE_TOWARDZERO);
}
long __ftl_f128_lrint(struct __ftl_f128 a) {
  return (long)__ftl_f128_to_int(a, ~__FTL_SF_SIGN, __FTL_SF_SIGN, fegetround());
}
unsigned long __ftl_f128_to_u64(struct __ftl_f128 a) { return __ftl_f128_to_int(a, ~0UL, 0, __FTL_FE_TOWARDZERO); }
struct __ftl_u128 __ftl_f128_to_u128(struct __ftl_f128 a) {
  struct __ftl_sf x = __ftl_f128_unpack(a);
  struct __ftl_u128 r = __ftl_sf_pair(0, 0);
  int rest;
  if (x.c >= __FTL_SF_INFINITE || x.e > 0) return feraiseexcept(__FTL_FE_INVALID), r;
  r = __ftl_sf_shr(__ftl_sf_pair(x.hi, x.lo), -x.e, &rest);
  if (rest) feraiseexcept(__FTL_FE_INEXACT);
  return x.s ? __ftl_sf_minus(__ftl_sf_pair(0, 0), r) : r;
}
struct __ftl_f128 __ftl_f128_from_ld(struct __ftl_ld a) {
  int s = (int)(a.se >> 15 & 1), biased = (int)(a.se & 0x7fff);
  if (biased && !(a.m >> 63)) return __ftl_f128_invalid();
  if (biased < 0x7fff) return __ftl_f128_pack(s, (biased ? biased : 1) - 16383 - 63, 0, a.m, 0);
  return __ftl_f128_encode(__ftl_sf_make(s, a.m << 1 ? __FTL_SF_ISNAN : __FTL_SF_INFINITE, 0, __ftl_sf_pair(a.m, 0)));
}
struct __ftl_ld __ftl_f128_to_ld(struct __ftl_f128 a) {
  struct __ftl_u128 r = __ftl_sf_encode(__ftl_f128_unpack(a), 64, 16383);
  unsigned long biased = r.hi << 1 | r.lo >> 63;
  struct __ftl_ld v;
  v.m = biased ? r.lo | __FTL_SF_SIGN : r.lo;
  v.se = biased | a.hi >> 63 << 15;
  return v;
}

static struct __ftl_f128 __ftl_f128_integral(struct __ftl_f128 a, int mode, int inexact) {
  int e = (int)(a.hi >> 48 & 0x7fff) - 16383, s = (int)(a.hi >> 63), rest = 0;
  struct __ftl_u128 m = __ftl_f128_mag(a), r;
  if (e >= 112) return __ftl_f128_quiet(a);
  if (e >= 0) {
    r = __ftl_sf_shr(m, 112 - e, &rest);
    r = __ftl_sf_plus(r, __ftl_sf_pair(0, __ftl_sf_round_up(mode, s, r.lo & 1, rest)));
    r = __ftl_sf_shl(r, 112 - e);
  } else {
    if (m.hi | m.lo) rest = e < -1 ? 1 : (m.hi & __FTL_SF_FRAC) | m.lo ? 3 : 2;
    r = __ftl_sf_pair(__ftl_sf_round_up(mode, s, 0, rest) ? 0x3fff000000000000UL : 0, 0);
  }
  if (inexact && rest) feraiseexcept(__FTL_FE_INEXACT);
  return __ftl_f128_signed(s, r);
}
struct __ftl_f128 __ftl_f128_floor(struct __ftl_f128 a) { return __ftl_f128_integral(a, __FTL_FE_DOWNWARD, 0); }
struct __ftl_f128 __ftl_f128_ceil(struct __ftl_f128 a) { return __ftl_f128_integral(a, __FTL_FE_UPWARD, 0); }
struct __ftl_f128 __ftl_f128_trunc(struct __ftl_f128 a) { return __ftl_f128_integral(a, __FTL_FE_TOWARDZERO, 0); }
struct __ftl_f128 __ftl_f128_round(struct __ftl_f128 a) { return __ftl_f128_integral(a, __FTL_SF_TIES_AWAY, 0); }
struct __ftl_f128 __ftl_f128_roundeven(struct __ftl_f128 a) { return __ftl_f128_integral(a, 0, 0); }
struct __ftl_f128 __ftl_f128_rint(struct __ftl_f128 a) { return __ftl_f128_integral(a, fegetround(), 1); }
struct __ftl_f128 __ftl_f128_nearbyint(struct __ftl_f128 a) { return __ftl_f128_integral(a, fegetround(), 0); }
long __ftl_f128_lround(struct __ftl_f128 a) { return __ftl_f128_to_i64(__ftl_f128_round(a)); }

struct __ftl_f128 __ftl_f128_sqrt(struct __ftl_f128 a) {
  struct __ftl_sf x = __ftl_f128_unpack(a);
  struct __ftl_u128 r, b, d;
  unsigned long n, s, q;
  int odd = (int)(x.e & 1), shift;
  if (x.c == __FTL_SF_ISNAN) return __ftl_f128_quiet(a);
  if (x.c == __FTL_SF_ZERO) return a;
  if (x.s) return __ftl_f128_invalid();
  if (x.c == __FTL_SF_INFINITE) return a;
  r = __ftl_sf_shr(__ftl_sf_pair(x.hi, x.lo), odd, &shift);
  n = r.hi;
  s = (n >> 31) / 3 + 0x58000000;
  s = (s + n / s) >> 1, s = (s + n / s) >> 1, s = (s + n / s) >> 1;
  s -= s * s - 1 >= n;
  r = __ftl_sf_shl(__ftl_sf_minus(r, __ftl_sf_pair(s * s, 0)), 28);
  b = __ftl_sf_pair(s << 29, 0);
  for (shift = 63; shift > 0; shift -= 29) {
    q = r.hi / ((b.hi >> 29) + 1);
    q -= q != 0;
    d = __ftl_sf_shl(__ftl_sf_pair(0, q), shift);
    r = __ftl_sf_minus(__ftl_sf_shl(r, 29), __ftl_sf_scale(__ftl_sf_plus(b, d), q));
    b = __ftl_sf_plus(b, __ftl_sf_shl(d, 1));
  }
  for (d = __ftl_sf_pair(0, 32); !__ftl_sf_less(r, __ftl_sf_plus(b, d)); b = __ftl_sf_plus(b, __ftl_sf_shl(d, 1)))
    r = __ftl_sf_minus(r, __ftl_sf_plus(b, d));
  return __ftl_f128_pack(0, (x.e + 126 + odd) / 2 - 124, b.hi, b.lo, (r.hi | r.lo) != 0);
}
static void __ftl_sf_shl256(unsigned long* v, int n) {
  int i;
  for (i = 3; n && i >= 0; i--) v[i] = v[i] << n | (i ? v[i - 1] >> (64 - n) : 0);
}
struct __ftl_f128 __ftl_f128_fma(struct __ftl_f128 a, struct __ftl_f128 b, struct __ftl_f128 c) {
  struct __ftl_sf x = __ftl_f128_unpack(a), y = __ftl_f128_unpack(b), z = __ftl_f128_unpack(c);
  unsigned long p[4], q[4], *big = p, *small = q, carry = 0, lost = 0;
  long e = x.e + y.e, d = e - (z.e - 128);
  int s = x.s ^ y.s, i, n;
  if (x.c | y.c) return __ftl_f128_add(__ftl_f128_mul(a, b), c);
  if (z.c >= __FTL_SF_INFINITE) return __ftl_f128_quiet(c);
  if (z.c == __FTL_SF_ZERO) return __ftl_f128_mul(a, b);
  __ftl_sf_mul(p, x, y);
  if (!(p[3] >> 63)) __ftl_sf_shl256(p, 1), e--, d--;
  q[0] = 0, q[1] = 0, q[2] = z.lo, q[3] = z.hi;
  if (d < 0 || (d == 0 && __ftl_sf_less(__ftl_sf_pair(p[3], p[2]), __ftl_sf_pair(q[3], q[2])))) {
    big = q, small = p, d = -d, e += d;
    i = s, s = z.s, z.s = i;
  }
  for (d = d > 256 ? 256 : d; d >= 64; d -= 64) {
    lost |= small[0];
    for (i = 0; i < 4; i++) small[i] = i < 3 ? small[i + 1] : 0;
  }
  if (d) {
    lost |= small[0] << (64 - d);
    for (i = 0; i < 4; i++) small[i] = small[i] >> d | (i < 3 ? small[i + 1] << (64 - d) : 0);
  }
  small[0] |= lost != 0;
  if (s != z.s) {
    for (i = 0; i < 4; i++) small[i] = ~small[i];
    carry = 1;
  }
  for (i = 0; i < 4; i++) {
    unsigned long t = big[i] + carry;
    carry = t < carry;
    big[i] = t + small[i];
    carry |= big[i] < t;
  }
  if (s == z.s && carry) return __ftl_f128_pack(s, e + 129, big[3] >> 1 | 1UL << 63, big[2] >> 1 | big[3] << 63,
                                                ((big[2] & 1) | big[1] | big[0]) != 0);
  for (i = 0; i < 3 && !big[3]; i++) big[3] = big[2], big[2] = big[1], big[1] = big[0], big[0] = 0, e -= 64;
  if (!big[3]) return __ftl_f128_bits(0, fegetround() == __FTL_FE_DOWNWARD ? __FTL_SF_SIGN : 0);
  n = __builtin_clzl(big[3]);
  __ftl_sf_shl256(big, n);
  return __ftl_f128_pack(s, e - n + 128, big[3], big[2], (big[1] | big[0]) != 0);
}

static unsigned long __ftl_sf_rem(struct __ftl_sf a, struct __ftl_sf b, struct __ftl_u128* r, struct __ftl_u128* d) {
  long n = a.e - b.e;
  unsigned long q = 0;
  int k;
  *r = __ftl_sf_shr(__ftl_sf_pair(a.hi, a.lo), n < 0 ? 4 : 3, &k);
  *d = __ftl_sf_shr(__ftl_sf_pair(b.hi, b.lo), 3, &k);
  for (; n > 0; n -= k) {
    k = n < 29 ? (int)n : 29;
    q = (q << k) + __ftl_sf_digit(r, *d, k);
  }
  for (; !__ftl_sf_less(*r, *d); q++) *r = __ftl_sf_minus(*r, *d);
  return q;
}
static int __ftl_f128_rem_special(struct __ftl_sf x, struct __ftl_sf y) {
  return x.c >= __FTL_SF_INFINITE || y.c == __FTL_SF_ZERO || y.c == __FTL_SF_ISNAN;
}
struct __ftl_f128 __ftl_f128_fmod(struct __ftl_f128 a, struct __ftl_f128 b) {
  struct __ftl_sf x = __ftl_f128_unpack(a), y = __ftl_f128_unpack(b);
  struct __ftl_u128 r, d;
  if (__ftl_f128_rem_special(x, y)) return a = __ftl_f128_mul(a, b), __ftl_f128_div(a, a);
  if (__ftl_sf_less(__ftl_f128_mag(a), __ftl_f128_mag(b))) return a;
  (void)__ftl_sf_rem(x, y, &r, &d);
  return __ftl_f128_pack(x.s, y.e + 3, r.hi, r.lo, 0);
}
struct __ftl_f128 __ftl_f128_remquo(struct __ftl_f128 a, struct __ftl_f128 b, int* quo) {
  struct __ftl_sf x = __ftl_f128_unpack(a), y = __ftl_f128_unpack(b);
  struct __ftl_u128 r, d, up;
  int quotient;
  *quo = 0;
  if (__ftl_f128_rem_special(x, y)) return a = __ftl_f128_mul(a, b), __ftl_f128_div(a, a);
  if (x.c == __FTL_SF_ZERO || x.e < y.e - 1) return a;
  quotient = (int)(__ftl_sf_rem(x, y, &r, &d) & 7);
  up = __ftl_sf_minus(d, r);
  if (__ftl_sf_less(up, r) || (quotient & 1 && r.hi == up.hi && r.lo == up.lo))
    r = up, quotient++, a.hi ^= __FTL_SF_SIGN;
  *quo = x.s ^ y.s ? -quotient : quotient;
  return __ftl_f128_pack((int)(a.hi >> 63), y.e + 3, r.hi, r.lo, 0);
}
struct __ftl_f128 __ftl_f128_remainder(struct __ftl_f128 a, struct __ftl_f128 b) {
  int quo;
  return __ftl_f128_remquo(a, b, &quo);
}

struct __ftl_f128 __ftl_f128_frexp(struct __ftl_f128 a, int* e) {
  struct __ftl_sf x = __ftl_f128_unpack(a);
  *e = 0;
  if (x.c) return __ftl_f128_quiet(a);
  *e = (int)x.e + 128;
  return __ftl_f128_pack(x.s, -128, x.hi, x.lo, 0);
}
struct __ftl_f128 __ftl_f128_ldexp(struct __ftl_f128 a, long n) {
  struct __ftl_sf x = __ftl_f128_unpack(a);
  if (x.c) return __ftl_f128_quiet(a);
  return __ftl_f128_pack(x.s, x.e + (n > 50000 ? 50000 : n < -50000 ? -50000 : n), x.hi, x.lo, 0);
}
struct __ftl_f128 __ftl_f128_logb(struct __ftl_f128 a) {
  struct __ftl_sf x = __ftl_f128_unpack(a);
  if (x.c == __FTL_SF_FINITE) return __ftl_f128_from_i64(x.e + 127);
  if (x.c == __FTL_SF_ISNAN) return __ftl_f128_quiet(a);
  if (x.c == __FTL_SF_INFINITE) return __ftl_f128_fabs(a);
  feraiseexcept(__FTL_FE_DIVBYZERO);
  return __ftl_f128_bits(0, __FTL_SF_SIGN | __FTL_SF_INF);
}
int __ftl_f128_ilogb(struct __ftl_f128 a) {
  struct __ftl_sf x = __ftl_f128_unpack(a);
  if (x.c == __FTL_SF_FINITE) return (int)x.e + 127;
  return ilogb(__ftl_f128_to_f64(a));
}
struct __ftl_f128 __ftl_f128_modf(struct __ftl_f128 a, struct __ftl_f128* ip) {
  *ip = __ftl_f128_trunc(a);
  if (__ftl_f128_isnan(a)) return *ip;
  if ((a.hi & __FTL_SF_INF) == __FTL_SF_INF) return __ftl_f128_bits(0, a.hi & __FTL_SF_SIGN);
  return __ftl_f128_copysign(__ftl_f128_sub(a, *ip), a);
}
static struct __ftl_f128 __ftl_f128_step(struct __ftl_f128 a, int away) {
  struct __ftl_u128 one = __ftl_sf_pair(0, 1), m = __ftl_f128_mag(a);
  return __ftl_f128_signed((int)(a.hi >> 63), away ? __ftl_sf_plus(m, one) : __ftl_sf_minus(m, one));
}
struct __ftl_f128 __ftl_f128_nextup(struct __ftl_f128 a) {
  if (__ftl_f128_isnan(a)) return __ftl_f128_quiet(a);
  if (!((a.hi & ~__FTL_SF_SIGN) | a.lo)) return __ftl_f128_bits(1, 0);
  return a.hi == __FTL_SF_INF ? a : __ftl_f128_step(a, !(a.hi >> 63));
}
struct __ftl_f128 __ftl_f128_nextdown(struct __ftl_f128 a) {
  return __ftl_f128_neg(__ftl_f128_nextup(__ftl_f128_neg(a)));
}
struct __ftl_f128 __ftl_f128_nextafter(struct __ftl_f128 a, struct __ftl_f128 b) {
  int c = __ftl_f128_cmp(a, b);
  unsigned long e;
  if (c == 6) return __ftl_f128_nan(a, b, 1);
  if (c == 0) return b;
  a = c == 2 ? __ftl_f128_nextup(a) : __ftl_f128_nextdown(a);
  e = a.hi & __FTL_SF_INF;
  if (e == __FTL_SF_INF) feraiseexcept(__FTL_FE_OVERFLOW | __FTL_FE_INEXACT);
  if (e == 0) feraiseexcept(__FTL_FE_UNDERFLOW | __FTL_FE_INEXACT);
  return a;
}
static struct __ftl_f128 __ftl_f128_select(struct __ftl_f128 a, struct __ftl_f128 b, int want) {
  int c = __ftl_f128_cmp(a, b);
  if (c != 6) return c == 0 || c == want ? a : b;
  if (__ftl_f128_issignaling(a) || __ftl_f128_issignaling(b)) return __ftl_f128_nan(a, b, 1);
  return __ftl_f128_isnan(b) ? a : b;
}
struct __ftl_f128 __ftl_f128_fmax(struct __ftl_f128 a, struct __ftl_f128 b) { return __ftl_f128_select(a, b, 1); }
struct __ftl_f128 __ftl_f128_fmin(struct __ftl_f128 a, struct __ftl_f128 b) { return __ftl_f128_select(a, b, 2); }
static struct __ftl_f128 __ftl_f128_extreme(struct __ftl_f128 a, struct __ftl_f128 b, int want, int mag, int num) {
  int c = __ftl_f128_cmp(a, b);
  if (c == 6) return num && !__ftl_f128_isnan(b) ? b : num && !__ftl_f128_isnan(a) ? a : __ftl_f128_nan(a, b, 1);
  if (mag && (mag = __ftl_f128_cmp(__ftl_f128_fabs(a), __ftl_f128_fabs(b)))) c = mag;
  return (c ? c : 1 + (int)(a.hi >> 63)) == want ? a : b;
}
//@expand
#define __FTL_SF_EXTREME(name, mag, num) \
  struct __ftl_f128 __ftl_f128_fmaximum##name(struct __ftl_f128 a, struct __ftl_f128 b) { \
    return __ftl_f128_extreme(a, b, 1, mag, num); \
  } \
  struct __ftl_f128 __ftl_f128_fminimum##name(struct __ftl_f128 a, struct __ftl_f128 b) { \
    return __ftl_f128_extreme(a, b, 2, mag, num); \
  }
__FTL_SF_EXTREME(, 0, 0)
__FTL_SF_EXTREME(_num, 0, 1)
__FTL_SF_EXTREME(_mag, 1, 0)
__FTL_SF_EXTREME(_mag_num, 1, 1)
int __ftl_f128_canonicalize(struct __ftl_f128* r, const struct __ftl_f128* a) { *r = __ftl_f128_quiet(*a); return 0; }
long __ftl_f128_llogb(struct __ftl_f128 a) {
  struct __ftl_sf x = __ftl_f128_unpack(a);
  return x.c == __FTL_SF_FINITE ? x.e + 127 : llogb(__ftl_f128_to_f64(a));
}
struct __ftl_f128 __ftl_f128_fdim(struct __ftl_f128 a, struct __ftl_f128 b) {
  int c = __ftl_f128_cmp(a, b);
  return c == 1 || c == 6 ? __ftl_f128_sub(a, b) : __ftl_f128_bits(0, 0);
}
int __ftl_f128_fpclassify(struct __ftl_f128 a) {
  unsigned long e = a.hi & __FTL_SF_INF, f = (a.hi & __FTL_SF_FRAC) | a.lo;
  if (e == __FTL_SF_INF) return f ? 0 : 1;
  return e ? 4 : f ? 3 : 2;
}

int __ftl_f128_signbit(struct __ftl_f128 a) { return (int)(a.hi >> 63); }
int __ftl_f128_isinf_sign(struct __ftl_f128 a) {
  return a.lo || (a.hi & ~__FTL_SF_SIGN) != __FTL_SF_INF ? 0 : a.hi >> 63 ? -1 : 1;
}
int __ftl_fpclassify6(int nan, int inf, int normal, int subnormal, int zero, int c) {
  return c == 0 ? nan : c == 1 ? inf : c == 2 ? zero : c == 3 ? subnormal : normal;
}

struct __ftl_f16 __ftl_f16_bits(unsigned long v) {
  struct __ftl_f16 r;
  r.v = (unsigned short)v;
  return r;
}
struct __ftl_bf16 __ftl_bf16_bits(unsigned long v) {
  struct __ftl_bf16 r;
  r.v = (unsigned short)v;
  return r;
}
float __ftl_f16_to_f32(struct __ftl_f16 a) {
  union { float f; unsigned u; } v;
  v.u = (a.v & 0x7fffu) << 13;
  v.f *= 0x1p112f;
  if (v.f >= 65536) v.u |= 0x7f800000;
  v.u |= (a.v & 0x8000u) << 16;
  return v.f != v.f ? v.f + v.f : v.f;
}
float __ftl_bf16_to_f32(struct __ftl_bf16 a) {
  union { float f; unsigned u; } v;
  v.u = (unsigned)a.v << 16;
  return v.f != v.f ? v.f + v.f : v.f;
}
static struct __ftl_f16 __ftl_f16_encode(struct __ftl_sf x) {
  return __ftl_f16_bits(__ftl_sf_encode(x, 11, 15).lo | (unsigned long)x.s << 15);
}
static struct __ftl_bf16 __ftl_bf16_encode(struct __ftl_sf x) {
  return __ftl_bf16_bits(__ftl_sf_encode(x, 8, 127).lo | (unsigned long)x.s << 15);
}
static int __ftl_f32_cmp(float x, float y) { return x == y ? 0 : x != x || y != y ? 6 : x < y ? 2 : 1; }
static int __ftl_f32_cmps(float x, float y) {
  int c = __ftl_f32_cmp(x, y);
  if (c == 6) feraiseexcept(__FTL_FE_INVALID);
  return c;
}
static unsigned long __ftl_f32_to_u64(float x) {
  float high = x >= 0x1p63f ? 0x1p63f : 0;
  return (unsigned long)(long)(x - high) ^ (high != 0 ? __FTL_SF_SIGN : 0);
}
static unsigned __ftl_f16_step(unsigned v, int up) {
  if (!(v & 0x7fff)) return up ? 1 : 0x8001;
  return (v >> 15) == (unsigned)up ? v - 1 : v + 1;
}
static int __ftl_sf_directed(void) { return __ftl_directed(); }
__attribute__((always_inline)) static int __ftl_sf_narrow(double x, int p, int emax) {
  union { double d; unsigned long u; } v;
  v.d = x;
  unsigned long m = (v.u << 1 >> 1) - ((unsigned long)(1024 - emax) << 52), half = 1UL << (52 - p);
  int sign = (int)(v.u >> 48 & 0x8000);
  if (m < ((unsigned long)(2 * emax) << 52) - half) {
    if (!(m & (2 * half - 1)) || !__ftl_sf_directed())
      return (int)((m + (1UL << 52) + half - 1 + (m >> (53 - p) & 1)) >> (53 - p)) | sign;
  } else if (!(v.u << 1)) return sign;
  return -1;
}
#define __FTL_SF_NARROW(T, INF, P, EMAX) \
  struct __ftl_f128 __ftl_##T##_to_f128(struct __ftl_##T a) { return __ftl_f128_from_f64(__ftl_##T##_to_f64(a)); } \
  struct __ftl_##T __ftl_u128_to_##T(struct __ftl_u128 a, int sgn) { \
    return __ftl_##T##_encode(__ftl_sf_from_int(a, sgn)); \
  } \
  double __ftl_##T##_to_f64(struct __ftl_##T a) { return __ftl_##T##_to_f32(a); } \
  long __ftl_##T##_to_i64(struct __ftl_##T a) { return (long)__ftl_##T##_to_f32(a); } \
  unsigned long __ftl_##T##_to_u64(struct __ftl_##T a) { return __ftl_f32_to_u64(__ftl_##T##_to_f32(a)); } \
  struct __ftl_##T __ftl_f128_to_##T(struct __ftl_f128 a) { return __ftl_##T##_encode(__ftl_f128_unpack(a)); } \
  __attribute__((noinline, cold)) static struct __ftl_##T __ftl_##T##_from_f64_general(double x) { \
    return __ftl_##T##_encode(__ftl_sf_from_f64(x)); \
  } \
  struct __ftl_##T __ftl_##T##_from_f64(double x) { \
    int r = __ftl_sf_narrow(x, P, EMAX); \
    return r < 0 ? __ftl_##T##_from_f64_general(x) : __ftl_##T##_bits((unsigned)r); \
  } \
  struct __ftl_##T __ftl_##T##_from_i64(long x) { return __ftl_##T##_encode(__ftl_sf_from_i64(x)); } \
  struct __ftl_##T __ftl_##T##_from_u64(unsigned long x) { return __ftl_u128_to_##T(__ftl_sf_pair(0, x), 0); } \
  struct __ftl_##T __ftl_##T##_from_f32(float x) { return __ftl_##T##_from_f64(x); } \
  struct __ftl_##T __ftl_##T##_neg(struct __ftl_##T a) { return __ftl_##T##_bits(a.v ^ 0x8000u); } \
  int __ftl_##T##_cmp(struct __ftl_##T a, struct __ftl_##T b) { \
    return __ftl_f32_cmp(__ftl_##T##_to_f32(a), __ftl_##T##_to_f32(b)); \
  } \
  int __ftl_##T##_cmps(struct __ftl_##T a, struct __ftl_##T b) { \
    return __ftl_f32_cmps(__ftl_##T##_to_f32(a), __ftl_##T##_to_f32(b)); \
  } \
  int __ftl_##T##_fpclassify(struct __ftl_##T a) { \
    unsigned m = a.v & 0x7fffu; \
    return m >= INF ? m == INF : m > (INF & -INF) - 1 ? 4 : m ? 3 : 2; \
  } \
  struct __ftl_##T __ftl_##T##_fabs(struct __ftl_##T a) { a.v &= 0x7fff; return a; } \
  int __ftl_##T##_signbit(struct __ftl_##T a) { return a.v >> 15; } \
  int __ftl_##T##_isinf_sign(struct __ftl_##T a) { return a.v == INF ? 1 : a.v == (INF | 0x8000) ? -1 : 0; } \
  int __ftl_##T##_issignaling(struct __ftl_##T a) { \
    return (a.v & 0x7fffu) > INF && !(a.v & (INF & -INF) >> 1); \
  } \
  struct __ftl_##T __ftl_##T##_fma(struct __ftl_##T a, struct __ftl_##T b, struct __ftl_##T c) { \
    struct __ftl_f128 p = __ftl_f128_mul(__ftl_##T##_to_f128(a), __ftl_##T##_to_f128(b));  \
    return __ftl_##T##_encode(__ftl_f128_sum(p, __ftl_##T##_to_f128(c), 0)); \
  } \
  struct __ftl_##T __ftl_##T##_modf(struct __ftl_##T a, struct __ftl_##T* ip) { \
    double i, f = modf(__ftl_##T##_to_f64(a), &i); \
    *ip = __ftl_##T##_from_f64(i); \
    return __ftl_##T##_from_f64(f); \
  } \
  struct __ftl_##T __ftl_##T##_nextafter(struct __ftl_##T a, struct __ftl_##T b) { \
    float x = __ftl_##T##_to_f32(a), y = __ftl_##T##_to_f32(b); \
    struct __ftl_##T r; \
    if (x != x || y != y) return __ftl_##T##_from_f64(x + y); \
    if (x == y) return b; \
    r = __ftl_##T##_bits(__ftl_f16_step(a.v, x < y)); \
    if ((r.v & 0x7fff) == INF) feraiseexcept(__FTL_FE_OVERFLOW | __FTL_FE_INEXACT); \
    if ((r.v & INF) == 0) feraiseexcept(__FTL_FE_UNDERFLOW | __FTL_FE_INEXACT); \
    return r; \
  } \
  struct __ftl_##T __ftl_##T##_nextup(struct __ftl_##T a) { \
    float x = __ftl_##T##_to_f32(a); \
    return x != x || a.v == INF ? a : __ftl_##T##_bits(__ftl_f16_step(a.v, 1)); \
  } \
  struct __ftl_##T __ftl_##T##_nextdown(struct __ftl_##T a) { \
    float x = __ftl_##T##_to_f32(a); \
    return x != x || a.v == (INF | 0x8000) ? a : __ftl_##T##_bits(__ftl_f16_step(a.v, 0)); \
  }
__FTL_SF_NARROW(f16, 0x7c00, 11, 15)
__FTL_SF_NARROW(bf16, 0x7f80, 8, 127)

struct __ftl_cplxf128 { _Float128 re, im; };
struct __ftl_cplxf16 { _Float16 re, im; };
struct __ftl_cplxbf16 { __bf16 re, im; };
#define __FTL_SF_CMK(T, N) \
  struct __ftl_cplx##N __ftl_c##N##_mk(T re, T im) { \
    struct __ftl_cplx##N z; \
    z.re = re, z.im = im; \
    return z; \
  }
__FTL_SF_CMK(_Float128, f128)
__FTL_SF_CMK(_Float16, f16)
__FTL_SF_CMK(__bf16, bf16)
#define __FTL_SF_C2(OP, RE, IM) \
  struct __ftl_cplxf128 __ftl_cf128_##OP(struct __ftl_cplxf128 a, struct __ftl_cplxf128 b) { \
    return __ftl_cf128_mk(RE, IM); \
  }
#define __FTL_SF_C1(OP, RE, IM) \
  struct __ftl_cplxf128 __ftl_cf128_##OP(struct __ftl_cplxf128 a) { return __ftl_cf128_mk(RE, IM); }
__FTL_SF_C2(add, a.re + b.re, a.im + b.im)
__FTL_SF_C2(sub, a.re - b.re, a.im - b.im)
__FTL_SF_C1(neg, -a.re, -a.im)
__FTL_SF_C1(conj, a.re, -a.im)
int __ftl_cf128_eq(struct __ftl_cplxf128 a, struct __ftl_cplxf128 b) { return a.re == b.re && a.im == b.im; }
__FTL_CMUL(_Float128, f128, struct __ftl_cplxf128, __ftl_cf128_mk)
