// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

struct __ftl_u128 __ftl_u128_mk(unsigned long lo, unsigned long hi) {
  struct __ftl_u128 r;
  r.lo = lo;
  r.hi = hi;
  return r;
}
struct __ftl_u128 __ftl_u128_from(long v, int sgn) {
  return __ftl_u128_mk((unsigned long)v, -(unsigned long)((sgn != 0) & (v < 0)));
}
#ifndef __cplusplus
struct __ftl_u128 __ftl_u128_wrap(struct __ftl_u128 a, int bits, int sgn) {
  int sh = 128 - bits;
  unsigned long hi = a.hi << sh;
  return __ftl_u128_mk(a.lo, sgn ? (unsigned long)((long)hi >> sh) : hi >> sh);
}
static int __ftl_bi_msb(const unsigned long* a, int n) {
  while (n > 0 && !a[n - 1]) n--;
  return n ? 64 * n - 1 - __builtin_clzll(a[n - 1]) : -1;
}
static int __ftl_bi_any_below(const unsigned long* a, int k) {
  if (k <= 0) return 0;
  for (int i = 0; i < k >> 6; i++)
    if (a[i]) return 1;
  return (k & 63) && a[k >> 6] << (64 - (k & 63)) != 0;
}
static int __ftl_bi_neg_p(const unsigned long* a, int n, int sgn) { return sgn && (long)a[n - 1] < 0; }
static void __ftl_bi_cneg(unsigned long* r, const unsigned long* a, int n, int neg) {
  unsigned long c = 1;
  for (int i = 0; i < n; i++) {
    unsigned long x = neg ? ~a[i] + c : a[i];
    c = c && x == 0;
    r[i] = x;
  }
}
static int __ftl_bi_abs(unsigned long* r, const unsigned long* a, int n, int sgn) {
  int neg = __ftl_bi_neg_p(a, n, sgn);
  __ftl_bi_cneg(r, a, n, neg);
  return neg;
}
static void __ftl_bi_ext(unsigned long* r, int n, const unsigned long* a, int an, int asgn) {
  unsigned long ext = __ftl_bi_neg_p(a, an, asgn) ? ~0UL : 0;
  for (int i = 0; i < n; i++) r[i] = i < an ? a[i] : ext;
}
static void __ftl_bi_fix(unsigned long* r, int n, int bits, int sgn) {
  int sh = 64 * n - bits;
  if (sh) r[n - 1] = sgn ? (unsigned long)((long)(r[n - 1] << sh) >> sh) : r[n - 1] << sh >> sh;
}
static int __ftl_bi_ucmp(const unsigned long* a, const unsigned long* b, int n) {
  for (int i = n - 1; i >= 0; i--)
    if (a[i] != b[i]) return a[i] < b[i] ? -1 : 1;
  return 0;
}
static void __ftl_bi_add(unsigned long* r, const unsigned long* a, const unsigned long* b, int n) {
  unsigned long c = 0;
  for (int i = 0; i < n; i++) {
    unsigned long x = a[i] + c, c2 = x < c;
    x += b[i];
    r[i] = x;
    c = c2 | (x < b[i]);
  }
}
static void __ftl_bi_sub(unsigned long* r, const unsigned long* a, const unsigned long* b, int n) {
  unsigned long br = 0;
  for (int i = 0; i < n; i++) {
    unsigned long x = a[i] - b[i] - br;
    br = a[i] < b[i] || (a[i] == b[i] && br);
    r[i] = x;
  }
}
static void __ftl_bi_mul(unsigned long* r, const unsigned long* a, const unsigned long* b, int n) {
  for (int i = 0; i < n; i++) r[i] = 0;
  for (int i = 0; i < n; i++) {
    unsigned long c = 0;
    if (!a[i]) continue;
    for (int j = 0; i + j < n; j++) {
      unsigned long lo = a[i] * b[j], hi = __builtin_ftl_mulhi_u64(a[i], b[j]);
      unsigned long s = r[i + j] + lo;
      hi += s < lo;
      s += c;
      hi += s < c;
      r[i + j] = s;
      c = hi;
    }
  }
}
int __ftl_bi_ovf(int op, const unsigned long* a, int an, int as, const unsigned long* b, int bn, int bs, void* res,
                 int rsize, int rbits, int rs) {
  unsigned long ma[5], mb[5], m[5];
  int n = (an > bn ? an : bn) * 2 + 1, rn = (rbits + 63) / 64;
  if (n < rn) n = rn;
  __ftl_bi_ext(ma, n, a, an, as);
  __ftl_bi_ext(mb, n, b, bn, bs);
  int na = __ftl_bi_abs(ma, ma, n, as), nb = __ftl_bi_abs(mb, mb, n, bs), neg;
  if (op == 1) nb = !nb && __ftl_bi_msb(mb, n) >= 0;
  if (op == 2) {
    neg = na != nb;
    __ftl_bi_mul(m, ma, mb, n);
  } else if (na == nb) {
    neg = na;
    __ftl_bi_add(m, ma, mb, n);
  } else {
    int ge = __ftl_bi_ucmp(ma, mb, n) >= 0;
    neg = ge ? na : nb;
    __ftl_bi_sub(m, ge ? ma : mb, ge ? mb : ma, n);
  }
  int top = __ftl_bi_msb(m, n), ovf;
  if (top < 0) neg = 0;
  if (!rs) ovf = neg || top >= rbits;
  else if (top != rbits - 1) ovf = top > rbits - 1;
  else ovf = !neg || __ftl_bi_any_below(m, top);
  __ftl_bi_cneg(m, m, rn, neg);
  __ftl_bi_fix(m, rn, rbits, rs);
  __builtin_memcpy(res, m, (unsigned long)(rsize < 8 * rn ? rsize : 8 * rn));
  return ovf;
}
#endif
#ifdef __FTL_X87_LONG_DOUBLE
#define __FTL_X87(op, a, b, r) __builtin_ftl_asm(21 | (op) << 8, 0, (a), (b), (r))
struct __ftl_ld __ftl_ld_bits(unsigned long m, unsigned long se) { struct __ftl_ld r; r.m = m; r.se = se; return r; }
struct __ftl_ld __ftl_ld_add(struct __ftl_ld a, struct __ftl_ld b) { struct __ftl_ld r; __FTL_X87(0, &a, &b, &r); return r; }
struct __ftl_ld __ftl_ld_sub(struct __ftl_ld a, struct __ftl_ld b) { struct __ftl_ld r; __FTL_X87(1, &a, &b, &r); return r; }
struct __ftl_ld __ftl_ld_mul(struct __ftl_ld a, struct __ftl_ld b) { struct __ftl_ld r; __FTL_X87(2, &a, &b, &r); return r; }
struct __ftl_ld __ftl_ld_div(struct __ftl_ld a, struct __ftl_ld b) { struct __ftl_ld r; __FTL_X87(3, &a, &b, &r); return r; }
struct __ftl_ld __ftl_ld_neg(struct __ftl_ld a) { struct __ftl_ld r; __FTL_X87(4, &a, 0, &r); return r; }
int __ftl_ld_cmp(struct __ftl_ld a, struct __ftl_ld b) { return (int)__FTL_X87(5, &a, &b, 0); }
int __ftl_ld_cmps(struct __ftl_ld a, struct __ftl_ld b) { return (int)__FTL_X87(26, &a, &b, 0); }
struct __ftl_ld __ftl_ld_from_i64(long x) { struct __ftl_ld r; __FTL_X87(6, &x, 0, &r); return r; }
struct __ftl_ld __ftl_ld_from_u64(unsigned long x) {
  if ((long)x >= 0) return __ftl_ld_from_i64((long)x);
  return __ftl_ld_bits(x, 16383 + 63);
}
struct __ftl_ld __ftl_ld_from_f64(double x) { struct __ftl_ld r; __FTL_X87(7, &x, 0, &r); return r; }
double __ftl_ld_to_f64(struct __ftl_ld a) { double d; __FTL_X87(8, &a, 0, &d); return d; }
float __ftl_ld_to_f32(struct __ftl_ld a) { float d; __FTL_X87(11, &a, 0, &d); return d; }
long __ftl_ld_to_i64(struct __ftl_ld a) { long v; __FTL_X87(9, &a, 0, &v); return v; }
int feraiseexcept(int e);
int fegetround(void);
static struct __ftl_ld __ftl_x87_oflow(unsigned long sign) {
  return __ftl_ld_mul(__ftl_ld_bits(1UL << 63, sign | 0x7ffe), __ftl_ld_bits(1UL << 63, 0x7ffe));
}
static struct __ftl_ld __ftl_x87_uflow(unsigned long sign) {
  return __ftl_ld_mul(__ftl_ld_bits(1UL << 63, sign | 1), __ftl_ld_bits(1UL << 63, 1));
}
static struct __ftl_ld __ftl_x87_tiny(struct __ftl_ld x) {
  if (!(x.se & 0x7fff) && x.m) (void)__ftl_ld_mul(x, x);
  return x;
}
struct __ftl_u128 __ftl_u128_neg(struct __ftl_u128 a);
struct __ftl_u128 __ftl_ld_to_u128(struct __ftl_ld a) {
  int e = (int)(a.se & 0x7fff) - 16383;
  struct __ftl_u128 r;
  r.lo = 0, r.hi = 0;
  if (e < 0) return r;
  if (e > 127) return (void)__ftl_ld_to_i64(a), r;
  if (e < 63) r.lo = a.m >> (63 - e);
  else if (e < 127) r.lo = a.m << (e - 63), r.hi = e > 63 ? a.m >> (127 - e) : 0;
  else if (e == 127) r.hi = a.m;
  return (a.se & 0x8000) ? __ftl_u128_neg(r) : r;
}
struct __ftl_ld __ftl_u128_to_ld(struct __ftl_u128 a, int sgn) {
  struct __ftl_ld hi = sgn ? __ftl_ld_from_i64((long)a.hi) : __ftl_ld_from_u64(a.hi);
  return __ftl_ld_add(__ftl_ld_mul(hi, __ftl_ld_from_f64(18446744073709551616.0)), __ftl_ld_from_u64(a.lo));
}
struct __ftl_ld __ftl_x87_sqrtl(struct __ftl_ld a) { struct __ftl_ld r; __FTL_X87(12, &a, 0, &r); return r; }
struct __ftl_ld __ftl_x87_logl(struct __ftl_ld a) { struct __ftl_ld r; __FTL_X87(13, &a, 0, &r); return r; }
struct __ftl_ld __ftl_x87_log2l(struct __ftl_ld a) { struct __ftl_ld r; __FTL_X87(14, &a, 0, &r); return r; }
struct __ftl_ld __ftl_x87_log10l(struct __ftl_ld a) { struct __ftl_ld r; __FTL_X87(15, &a, 0, &r); return r; }
static struct __ftl_ld __ftl_rintl_nearest(struct __ftl_ld a);
struct __ftl_ld __ftl_x87_ldexpl(struct __ftl_ld a, long n);
struct __ftl_ld __ftl_x87_expl(struct __ftl_ld a) {
  struct __ftl_ld r;
  int ex = (int)(a.se & 0x7fff);
  if (ex == 0x7fff) return (a.se & 0xffff) == 0xffff && !(a.m << 1) ? __ftl_ld_bits(0, 0) : __ftl_ld_add(a, a);
  if (ex >= 16383 + 14) return (a.se & 0x8000) ? __ftl_x87_uflow(0) : __ftl_x87_oflow(0);
  if (ex >= 16383) {
    struct __ftl_ld n = __ftl_rintl_nearest(__ftl_ld_mul(a, __ftl_ld_bits(0xb8aa3b295c17f0bcUL, 0x3fff))), q;
    q = __ftl_ld_sub(a, __ftl_ld_mul(n, __ftl_ld_bits(0xb17217f7d1cf0000UL, 0x3ffe)));
    q = __ftl_ld_sub(q, __ftl_ld_mul(n, __ftl_ld_bits(0xf35793c7673007e6UL, 0x3fcd)));
    __FTL_X87(16, &q, 0, &r);
    return __ftl_x87_ldexpl(r, __ftl_ld_to_i64(n));
  }
  __FTL_X87(16, &a, 0, &r);
  return r;
}
struct __ftl_ld __ftl_x87_exp2l(struct __ftl_ld a) {
  struct __ftl_ld r;
  if ((a.se & 0x7fff) == 0x7fff) return (a.se & 0xffff) == 0xffff && !(a.m << 1) ? __ftl_ld_bits(0, 0) : __ftl_ld_add(a, a);
  __FTL_X87(17, &a, 0, &r);
  if (!(r.se & 0x7fff) && r.m) feraiseexcept(__FTL_FE_INEXACT | 0x10);
  return r;
}
static int __ftl_ld_intkind(struct __ftl_ld y) {
  int e = (int)(y.se & 0x7fff) - 16383;
  if (e == 0x7fff - 16383) return 0;
  if (!y.m) return 2;
  if (e < 0) return 0;
  if (e >= 63) return e == 63 ? 2 - (int)(y.m & 1) : 2;
  if (y.m << (e + 1)) return 0;
  return 2 - (int)(y.m >> (63 - e) & 1);
}
static struct __ftl_ld __ftl_powl_pos(struct __ftl_ld x, struct __ftl_ld y);
struct __ftl_ld __ftl_x87_powl(struct __ftl_ld x, struct __ftl_ld y) {
  struct __ftl_ld r, one = __ftl_ld_bits(1UL << 63, 0x3fff), zero = __ftl_ld_bits(0, 0), inf = __ftl_ld_bits(1UL << 63, 0x7fff);
  int k = __ftl_ld_intkind(y), yneg = y.se >> 15 & 1, xneg = x.se >> 15 & 1;
  if (!y.m || ((x.se & 0xffff) == 0x3fff && x.m == 1UL << 63)) return one;
  if ((x.se & 0x7fff) == 0x7fff && x.m << 1) return __ftl_ld_add(x, y);
  if ((y.se & 0x7fff) == 0x7fff && y.m << 1) return __ftl_ld_add(x, y);
  if (!x.m) {
    if (yneg) r = (y.se & 0x7fff) == 0x7fff ? inf : __ftl_ld_div(one, zero);
    else r = zero;
    if (k == 1) r.se |= x.se & 0x8000;
    return r;
  }
  if ((y.se & 0x7fff) == 0x7fff) {
    int c = __ftl_ld_cmp(__ftl_x87_fabsl(x), one);
    if (c == 0) return one;
    return (c == 1) != yneg ? inf : zero;
  }
  if ((x.se & 0x7fff) == 0x7fff) {
    r = yneg ? zero : inf;
    if (xneg && k == 1) r.se |= 0x8000;
    return r;
  }
  if (xneg) {
    if (!k) return __ftl_ld_div(zero, zero);
    x.se &= 0x7fff;
  }
  r = __ftl_powl_pos(x, y);
  if (xneg && k == 1) r.se ^= 0x8000;
  return r;
}
struct __ftl_ld __ftl_x87_fabsl(struct __ftl_ld a) { a.se &= 0x7fff; return a; }
double sin(double);
double cos(double);
struct __ftl_ld __ftl_x87_fmal(struct __ftl_ld x, struct __ftl_ld y, struct __ftl_ld z);
struct __ftl_ld __ftl_x87_rintl(struct __ftl_ld a);
static int __ftl_x87_trig_big(struct __ftl_ld a, struct __ftl_ld* s, struct __ftl_ld* c) {
  int e = a.se & 0x7fff;
  if (e < 16383 || e == 0x7fff) return 0;
  if (e < 16383 + 63) {
    struct __ftl_ld k = __ftl_x87_rintl(__ftl_ld_mul(a, __ftl_ld_bits(0xa2f9836e4e44152aUL, 0x3ffe)));
    struct __ftl_ld nk = __ftl_ld_neg(k), p2 = __ftl_ld_bits(0x9898cc51701b8000UL, 0x3fc2);
    struct __ftl_ld r1 = __ftl_x87_fmal(nk, __ftl_ld_bits(0xc90fdaa22168c230UL, 0x3fff), a);
    struct __ftl_ld t = __ftl_ld_mul(nk, p2), te = __ftl_x87_fmal(nk, p2, __ftl_ld_neg(t));
    struct __ftl_ld h = __ftl_ld_add(r1, t), v = __ftl_ld_sub(h, r1);
    struct __ftl_ld lo = __ftl_ld_add(__ftl_ld_sub(r1, __ftl_ld_sub(h, v)), __ftl_ld_sub(t, v));
    lo = __ftl_ld_add(lo, __ftl_x87_fmal(nk, __ftl_ld_bits(0xe68948127044533eUL, 0x3f8c), te));
    struct __ftl_ld r = __ftl_ld_add(h, lo), sr, cr;
    lo = __ftl_ld_sub(lo, __ftl_ld_sub(r, h));
    __FTL_X87(19, &r, 0, &sr);
    __FTL_X87(20, &r, 0, &cr);
    struct __ftl_ld sn = __ftl_ld_add(sr, __ftl_ld_mul(cr, lo)), cs = __ftl_ld_sub(cr, __ftl_ld_mul(sr, lo));
    int q = (int)(__ftl_ld_to_i64(k) & 3);
    *s = q & 1 ? cs : sn;
    *c = q & 1 ? __ftl_ld_neg(sn) : cs;
    if (q & 2) *s = __ftl_ld_neg(*s), *c = __ftl_ld_neg(*c);
    return 1;
  }
  double hi = __ftl_ld_to_f64(a), lo = __ftl_ld_to_f64(__ftl_ld_sub(a, __ftl_ld_from_f64(hi)));
  struct __ftl_ld sh = __ftl_ld_from_f64(sin(hi)), ch = __ftl_ld_from_f64(cos(hi));
  struct __ftl_ld sl = __ftl_ld_from_f64(sin(lo)), cl = __ftl_ld_from_f64(cos(lo));
  *s = __ftl_ld_add(__ftl_ld_mul(sh, cl), __ftl_ld_mul(ch, sl));
  *c = __ftl_ld_sub(__ftl_ld_mul(ch, cl), __ftl_ld_mul(sh, sl));
  return 1;
}
struct __ftl_ld __ftl_x87_sinl(struct __ftl_ld a) {
  struct __ftl_ld r, c;
  if (__ftl_x87_trig_big(a, &r, &c)) return r;
  __FTL_X87(19, &a, 0, &r);
  return r;
}
struct __ftl_ld __ftl_x87_cosl(struct __ftl_ld a) {
  struct __ftl_ld r, s;
  if (__ftl_x87_trig_big(a, &s, &r)) return r;
  __FTL_X87(20, &a, 0, &r);
  return r;
}
struct __ftl_ld __ftl_x87_tanl(struct __ftl_ld a) {
  struct __ftl_ld r, s, c;
  if (__ftl_x87_trig_big(a, &s, &c)) return __ftl_ld_div(s, c);
  __FTL_X87(21, &a, 0, &r);
  return r;
}
struct __ftl_ld __ftl_x87_atan2l(struct __ftl_ld y, struct __ftl_ld x) { struct __ftl_ld r; __FTL_X87(22, &y, &x, &r); return r; }
struct __ftl_ld __ftl_x87_fmodl(struct __ftl_ld x, struct __ftl_ld y) { struct __ftl_ld r; __FTL_X87(23, &x, &y, &r); return r; }
static struct __ftl_ld __ftl_ldc(long v) { return __ftl_ld_from_i64(v); }
struct __ftl_ld __ftl_x87_atanl(struct __ftl_ld a) { return __ftl_x87_atan2l(a, __ftl_ldc(1)); }
struct __ftl_ld __ftl_x87_truncl(struct __ftl_ld a) {
  int e = (a.se & 0x7fff) - 16383;
  if (e >= 63) return a;
  if (e < 0) {
    a.se &= 0x8000;
    a.m = 0;
    return a;
  }
  a.m &= ~((1UL << (63 - e)) - 1);
  return a;
}
struct __ftl_ld __ftl_x87_floorl(struct __ftl_ld a) {
  struct __ftl_ld t = __ftl_x87_truncl(a);
  return __ftl_ld_cmp(t, a) == 1 ? __ftl_ld_sub(t, __ftl_ldc(1)) : t;
}
struct __ftl_ld __ftl_x87_ceill(struct __ftl_ld a) {
  struct __ftl_ld t = __ftl_x87_truncl(a);
  return __ftl_ld_cmp(t, a) == 2 ? __ftl_ld_add(t, __ftl_ldc(1)) : t;
}
struct __ftl_ld __ftl_x87_roundl(struct __ftl_ld a) {
  if ((a.se & 0x7fff) >= 16383 + 63) return a;
  struct __ftl_ld t = __ftl_x87_truncl(a), d = __ftl_x87_fabsl(__ftl_ld_sub(a, t)), h = __ftl_ld_from_f64(0.5);
  if (__ftl_ld_cmp(d, h) <= 1)
    return (a.se & 0x8000) ? __ftl_ld_sub(t, __ftl_ldc(1)) : __ftl_ld_add(t, __ftl_ldc(1));
  return t;
}
struct __ftl_ld __ftl_x87_roundevenl(struct __ftl_ld a) {
  if ((a.se & 0x7fff) >= 16383 + 63) return a;
  struct __ftl_ld t = __ftl_x87_truncl(a), d = __ftl_x87_fabsl(__ftl_ld_sub(a, t)), h = __ftl_ld_from_f64(0.5);
  int c = __ftl_ld_cmp(d, h);
  if (c == 1 || (c == 0 && (__ftl_ld_to_i64(t) & 1)))
    return (a.se & 0x8000) ? __ftl_ld_sub(t, __ftl_ldc(1)) : __ftl_ld_add(t, __ftl_ldc(1));
  return t;
}
struct __ftl_ld __ftl_x87_log1pl(struct __ftl_ld a) {
  struct __ftl_ld r, lim = __ftl_ld_bits(0x947ae147ae147ae1UL, 0x3ffd);
  if (__ftl_ld_cmp(__ftl_x87_fabsl(a), lim) != 1) { __FTL_X87(24, &a, 0, &r); return r; }
  return __ftl_x87_logl(__ftl_ld_add(a, __ftl_ldc(1)));
}
struct __ftl_ld __ftl_x87_expm1l(struct __ftl_ld a) {
  if ((a.se & 0x8000) && (a.se & 0x7fff) >= 16383 + 7 && !((a.se & 0x7fff) == 0x7fff && a.m << 1))
    return __ftl_ldc(-1);
  struct __ftl_ld t = __ftl_ld_mul(a, __ftl_ld_bits(0xb8aa3b295c17f0bcUL, 0x3fff)), r;
  if (__ftl_ld_cmp(__ftl_x87_fabsl(t), __ftl_ldc(1)) == 2) { __FTL_X87(25, &t, 0, &r); return r; }
  if (__ftl_ld_cmp(a, __ftl_ldc(-46)) == 2) return __ftl_ld_sub(__ftl_ld_bits(1UL << 63, 1), __ftl_ldc(1));
  return __ftl_ld_sub(__ftl_x87_expl(a), __ftl_ldc(1));
}
static struct __ftl_ld __ftl_x87_cos_of_asin(struct __ftl_ld a, int product) {
  struct __ftl_ld one = __ftl_ldc(1);
  struct __ftl_ld r = __ftl_x87_sqrtl(product ? __ftl_ld_mul(__ftl_ld_sub(one, a), __ftl_ld_add(one, a))
                                              : __ftl_ld_sub(one, __ftl_ld_mul(a, a)));
  if ((r.se & 0x7fff) == 0x7fff) r.se &= 0x7fff;
  return r;
}
struct __ftl_ld __ftl_x87_asinl(struct __ftl_ld a) {
  if (__ftl_x87_isnan(a)) return __ftl_ld_add(a, a);
  return __ftl_x87_atan2l(a, __ftl_x87_cos_of_asin(a, __ftl_ld_cmp(__ftl_x87_fabsl(a), __ftl_ld_from_f64(0.75)) <= 1));
}
struct __ftl_ld __ftl_x87_acosl(struct __ftl_ld a) { return __ftl_x87_atan2l(__ftl_x87_cos_of_asin(a, 1), a); }
static struct __ftl_ld __ftl_x87_half_exp(struct __ftl_ld a) {
  struct __ftl_ld half = __ftl_ld_from_f64(0.5), e = __ftl_x87_expl(__ftl_ld_mul(a, half));
  return __ftl_ld_mul(__ftl_ld_mul(e, half), e);
}
struct __ftl_ld __ftl_x87_sinhl(struct __ftl_ld a) {
  struct __ftl_ld x = __ftl_x87_fabsl(a), m = __ftl_x87_expm1l(x), r;
  if ((m.se & 0x7fff) == 0x7fff) r = __ftl_x87_half_exp(x);
  else r = __ftl_ld_div(__ftl_ld_add(m, __ftl_ld_div(m, __ftl_ld_add(m, __ftl_ldc(1)))), __ftl_ldc(2));
  r.se |= a.se & 0x8000;
  return r;
}
struct __ftl_ld __ftl_x87_coshl(struct __ftl_ld a) {
  if ((a.se & 0x7fff) == 0x7fff) return __ftl_ld_mul(a, a);
  struct __ftl_ld x = __ftl_x87_fabsl(a), e = __ftl_x87_expl(x);
  if ((e.se & 0x7fff) == 0x7fff) return __ftl_x87_half_exp(x);
  return __ftl_ld_div(__ftl_ld_add(e, __ftl_ld_div(__ftl_ldc(1), e)), __ftl_ldc(2));
}
struct __ftl_ld __ftl_x87_tanhl(struct __ftl_ld a) {
  if ((a.se & 0x7fff) != 0x7fff && __ftl_ld_cmp(__ftl_x87_fabsl(a), __ftl_ldc(23)) <= 1) {
    struct __ftl_ld r = __ftl_ld_sub(__ftl_ldc(1), __ftl_ld_bits(1UL << 63, 16383 - 100));
    r.se |= a.se & 0x8000;
    return r;
  }
  struct __ftl_ld t = __ftl_x87_fabsl(a), m = __ftl_x87_expm1l(__ftl_ld_add(t, t)), r = __ftl_ldc(1);
  if ((m.se & 0x7fff) != 0x7fff || (m.m << 1)) r = __ftl_ld_div(m, __ftl_ld_add(m, __ftl_ldc(2)));
  r.se |= a.se & 0x8000;
  return r;
}
struct __ftl_ld __ftl_x87_hypotl(struct __ftl_ld x, struct __ftl_ld y) {
  if ((((x.se & 0x7fff) == 0x7fff && !(x.m << 1)) || ((y.se & 0x7fff) == 0x7fff && !(y.m << 1))) &&
      !__ftl_x87_issignaling(x) && !__ftl_x87_issignaling(y))
    return __ftl_ld_bits(1UL << 63, 0x7fff);
  if ((x.se & 0x7fff) == 0x7fff || (y.se & 0x7fff) == 0x7fff) return __ftl_ld_add(x, y);
  if (!x.m || !y.m) return __ftl_x87_fabsl(x.m ? x : y);
  int ex = (int)(x.se & 0x7fff), ey = (int)(y.se & 0x7fff), e = (ex > ey ? ex : ey) - 16383;
  if (ex - ey > 70 || ey - ex > 70) return __ftl_ld_add(__ftl_x87_fabsl(x), __ftl_x87_fabsl(y));
  if (e > 8000 || e < -8000)
    return __ftl_x87_ldexpl(__ftl_x87_hypotl(__ftl_x87_ldexpl(x, -e), __ftl_x87_ldexpl(y, -e)), e);
  return __ftl_x87_sqrtl(__ftl_ld_add(__ftl_ld_mul(x, x), __ftl_ld_mul(y, y)));
}
static int __ftl_x87_unpack(struct __ftl_ld a, unsigned long* m, long* e) {
  long be = a.se & 0x7fff;
  int sh = __builtin_clzl(a.m);
  *m = a.m << sh;
  *e = (be ? be : 1) - 16383 - 63 - sh;
  return (int)(a.se >> 15) & 1;
}
static void __ftl_x87_shr(unsigned long* v, long d) {
  for (; d >= 64; d -= 64) {
    if (!v[0] && !v[1] && !v[2]) return;
    unsigned long st = v[0] != 0;
    v[0] = v[1] | st, v[1] = v[2], v[2] = 0;
  }
  if (d > 0) {
    unsigned long st = v[0] << (64 - d) != 0;
    v[0] = (v[0] >> d | v[1] << (64 - d)) | st, v[1] = v[1] >> d | v[2] << (64 - d), v[2] >>= d;
  }
}
struct __ftl_ld __ftl_x87_fmal(struct __ftl_ld x, struct __ftl_ld y, struct __ftl_ld z) {
  if ((x.se & 0x7fff) == 0x7fff || (y.se & 0x7fff) == 0x7fff || !x.m || !y.m)
    return __ftl_ld_add(__ftl_ld_mul(x, y), z);
  if ((z.se & 0x7fff) == 0x7fff) return z;
  if (!z.m) return __ftl_ld_mul(x, y);
  unsigned long mx, my, mz;
  long ex, ey, ez;
  int sp = __ftl_x87_unpack(x, &mx, &ex) ^ __ftl_x87_unpack(y, &my, &ey), sz = __ftl_x87_unpack(z, &mz, &ez);
  unsigned long a[3] = {0, mx * my, __builtin_ftl_mulhi_u64(mx, my)}, b[3] = {0, 0, mz};
  long ea = ex + ey - 64, eb = ez - 128;
  if (!(a[2] >> 63)) a[2] = a[2] << 1 | a[1] >> 63, a[1] <<= 1, ea--;
  int sa = sp;
  if (eb > ea || (eb == ea && (b[2] > a[2] || (b[2] == a[2] && b[1] > a[1])))) {
    for (int i = 0; i < 3; i++) { unsigned long t = a[i]; a[i] = b[i], b[i] = t; }
    long te = ea; ea = eb, eb = te;
    sa = sz, sz = sp;
  }
  __ftl_x87_shr(b, ea - eb);
  if (sa == sz) {
    unsigned long c = 0;
    for (int i = 0; i < 3; i++) {
      unsigned long t = a[i] + c, c2 = t < c;
      a[i] = t + b[i], c = c2 | (a[i] < t);
    }
    if (c) __ftl_x87_shr(a, 1), a[2] |= 1UL << 63, ea++;
  } else {
    unsigned long br = 0;
    for (int i = 0; i < 3; i++) {
      unsigned long t = a[i] - br, b2 = a[i] < br;
      br = b2 | (t < b[i]), a[i] = t - b[i];
    }
    if (!a[0] && !a[1] && !a[2])
      return __ftl_ld_bits(0, fegetround() == __FTL_FE_DOWNWARD ? 0x8000 : 0);
    while (!a[2]) a[2] = a[1], a[1] = a[0], a[0] = 0, ea -= 64;
    int sh = __builtin_clzl(a[2]);
    if (sh) a[2] = a[2] << sh | a[1] >> (64 - sh), a[1] = a[1] << sh | a[0] >> (64 - sh), a[0] <<= sh, ea -= sh;
  }
  unsigned long sign = sa ? 0x8000 : 0;
  long be = ea + 128 + 63 + 16383;
  if (be < 1) __ftl_x87_shr(a, 1 - be), be = 0;
  if (be >= 0x7fff) return __ftl_x87_oflow(sign);
  unsigned long m = a[2], half = 1UL << 63;
  int inexact = (a[1] | a[0]) != 0, mode = fegetround();
  if (mode ? inexact && mode == (sign ? __FTL_FE_DOWNWARD : __FTL_FE_UPWARD)
           : a[1] > half || (a[1] == half && (a[0] || (m & 1)))) {
    if (!++m) m = half, be++;
    else if (!be && m >> 63) be = 1;
  }
  if (be >= 0x7fff) return __ftl_x87_oflow(sign);
  if (inexact) feraiseexcept(be ? __FTL_FE_INEXACT : __FTL_FE_INEXACT | 0x10);
  return __ftl_ld_bits(m, sign | (unsigned long)be);
}
struct __ftl_ld __ftl_x87_cbrtl(struct __ftl_ld a) {
  struct __ftl_ld m = __ftl_x87_fabsl(a);
  if (__ftl_ld_cmp(m, __ftl_ldc(0)) == 0) return a;
  if ((a.se & 0x7fff) == 0x7fff) return __ftl_ld_add(a, a);
  if (!(a.se & 0x7fff)) {
    struct __ftl_ld r = __ftl_x87_cbrtl(__ftl_ld_mul(a, __ftl_ld_bits(1UL << 63, 16383 + 192)));
    return __ftl_ld_mul(r, __ftl_ld_bits(1UL << 63, 16383 - 64));
  }
  struct __ftl_ld r, third = __ftl_ld_div(__ftl_ldc(1), __ftl_ldc(3));
  __FTL_X87(18, &m, &third, &r);
  r = __ftl_ld_sub(r, __ftl_ld_div(__ftl_ld_sub(r, __ftl_ld_div(m, __ftl_ld_mul(r, r))), __ftl_ldc(3)));
  r.se |= a.se & 0x8000;
  return r;
}
struct __ftl_ld __ftl_x87_copysignl(struct __ftl_ld x, struct __ftl_ld y) { x.se = (x.se & 0x7fff) | (y.se & 0x8000); return x; }
static int __ftl_x87_ilogb(struct __ftl_ld a) {
  int ex = (int)(a.se & 0x7fff);
  return (ex ? ex : 1 - __builtin_clzl(a.m)) - 16383;
}
int __ftl_x87_ilogbl(struct __ftl_ld a) {
  int ex = (int)(a.se & 0x7fff);
  if (ex == 0x7fff || !a.m) {
    feraiseexcept(1);
    return ex == 0x7fff && !(a.m << 1) ? 2147483647 : -2147483647 - 1;
  }
  return __ftl_x87_ilogb(a);
}
struct __ftl_ld __ftl_x87_logbl(struct __ftl_ld a) {
  if ((a.se & 0x7fff) == 0x7fff) return a.m << 1 ? a : __ftl_ld_bits(a.m, 0x7fff);
  if (!a.m) return __ftl_ld_div(__ftl_ldc(-1), __ftl_ld_bits(0, 0));
  return __ftl_ld_from_i64(__ftl_x87_ilogb(a));
}
struct __ftl_ld __ftl_x87_frexpl(struct __ftl_ld a, int* e) {
  *e = 0;
  if ((a.se & 0x7fff) == 0x7fff || !a.m) return a;
  *e = __ftl_x87_ilogb(a) + 1;
  return __ftl_ld_bits(a.m << __builtin_clzl(a.m), (a.se & 0x8000) | 16382);
}
struct __ftl_ld __ftl_x87_ldexpl(struct __ftl_ld a, long n) {
  unsigned long sign = a.se & 0x8000;
  if ((a.se & 0x7fff) == 0x7fff || !a.m) return a;
  long e = __ftl_x87_ilogb(a) + 16383 + (n > 40000 ? 40000 : n < -40000 ? -40000 : n);
  a.m <<= __builtin_clzl(a.m);
  if (e >= 0x7fff) return __ftl_x87_oflow(sign);
  if (e < -70) return __ftl_x87_uflow(sign);
  if (e < 1)
    return __ftl_ld_mul(__ftl_ld_bits(a.m, sign | (unsigned long)(e + 16382)), __ftl_ld_bits(1UL << 63, 1));
  return __ftl_ld_bits(a.m, sign | (unsigned long)e);
}
struct __ftl_ld __ftl_x87_modfl(struct __ftl_ld a, struct __ftl_ld* ip) {
  struct __ftl_ld t = __ftl_x87_truncl(a);
  *ip = t;
  if ((a.se & 0x7fff) == 0x7fff && a.m << 1) return a;
  struct __ftl_ld f = (a.se & 0x7fff) == 0x7fff ? __ftl_ld_bits(0, 0) : __ftl_ld_sub(a, t);
  f.se = (f.se & 0x7fff) | (a.se & 0x8000);
  return f;
}
struct __ftl_ld __ftl_x87_nextafterl(struct __ftl_ld x, struct __ftl_ld y) {
  int c = __ftl_ld_cmp(x, y);
  if (c == 6) return __ftl_ld_add(x, y);
  if (c == 0) return y;
  if (!x.m) {
    (void)__ftl_x87_uflow(0);
    return __ftl_ld_bits(1, y.se & 0x8000);
  }
  unsigned long sign = x.se & 0x8000, e = x.se & 0x7fff;
  if ((c == 2) == !sign) {
    if (!++x.m) { x.m = 1UL << 63; e++; }
    else if (!e && x.m >> 63) e = 1;
  } else if (e && x.m == 1UL << 63) {
    e--;
    x.m = e ? ~0UL : ~0UL >> 1;
  } else
    x.m--;
  x.se = sign | e;
  if (e == 0x7fff) (void)__ftl_x87_oflow(0);
  if (!e) (void)__ftl_x87_uflow(0);
  return x;
}
static struct __ftl_ld __ftl_rintl_nearest(struct __ftl_ld a) {
  if ((a.se & 0x7fff) >= 16383 + 63) return a;
  long i = __ftl_ld_to_i64(a);
  struct __ftl_ld t = __ftl_ld_from_i64(i), d = __ftl_x87_fabsl(__ftl_ld_sub(a, t)), h = __ftl_ld_bits(1UL << 63, 0x3ffe);
  int c = __ftl_ld_cmp(d, h);
  if (c == 1 || (c == 0 && (i & 1))) t = __ftl_ld_add(t, __ftl_ldc((a.se & 0x8000) ? -1 : 1));
  t.se |= a.se & 0x8000;
  return t;
}
struct __ftl_ld __ftl_x87_rintl(struct __ftl_ld a) {
  int m = fegetround();
  if (!m || (a.se & 0x7fff) >= 16383 + 63) return __ftl_rintl_nearest(a);
  struct __ftl_ld t = __ftl_ld_from_i64(__ftl_ld_to_i64(a));
  int c = __ftl_ld_cmp(a, t);
  if (m == 0x800 && c == 1) t = __ftl_ld_add(t, __ftl_ldc(1));
  else if (m == 0x400 && c == 2) t = __ftl_ld_sub(t, __ftl_ldc(1));
  t.se |= a.se & 0x8000;
  return t;
}
int fetestexcept(int e);
int feclearexcept(int e);
struct __ftl_ld __ftl_x87_nearbyintl(struct __ftl_ld a) {
  int had = fetestexcept(__FTL_FE_INEXACT);
  struct __ftl_ld r = __ftl_x87_rintl(a);
  if (!had) feclearexcept(__FTL_FE_INEXACT);
  return r;
}
long __ftl_x87_lrintl(struct __ftl_ld a) { return __ftl_ld_to_i64(__ftl_x87_rintl(a)); }
long __ftl_x87_lroundl(struct __ftl_ld a) { return __ftl_ld_to_i64(__ftl_x87_roundl(a)); }
unsigned long __ftl_ld_to_u64(struct __ftl_ld a) {
  struct __ftl_ld t63 = __ftl_ld_from_f64(9223372036854775808.0);
  if (__ftl_ld_cmp(a, t63) == 2) return (unsigned long)__ftl_ld_to_i64(a);
  return (unsigned long)__ftl_ld_to_i64(__ftl_ld_sub(a, t63)) ^ (1UL << 63);
}
static int __ftl_x87_exp(struct __ftl_ld a) { return (int)(a.se & 0x7fff); }
static struct __ftl_ld __ftl_x87_ln2(void) { return __ftl_ld_bits(0xb17217f7d1cf79acUL, 0x3ffe); }
static struct __ftl_ld __ftl_x87_invalid(struct __ftl_ld x) { return __ftl_ld_div(__ftl_ld_sub(x, x), __ftl_ld_sub(x, x)); }
struct __ftl_ld __ftl_x87_fdiml(struct __ftl_ld x, struct __ftl_ld y) {
  int c = __ftl_ld_cmp(x, y);
  return c == 0 || c == 2 ? __ftl_ld_bits(0, 0) : __ftl_ld_sub(x, y);
}
static int __ftl_x87_rq_unpack(struct __ftl_ld a, unsigned long* m) {
  int e = (int)(a.se & 0x7fff);
  *m = a.m;
  if (e == 0) {
    int up = __builtin_clzll(a.m);
    *m <<= up;
    e = 1 - up;
  }
  return e;
}
struct __ftl_ld __ftl_x87_remquol(struct __ftl_ld x, struct __ftl_ld y, int* quo) {
  *quo = 0;
  int xe = (int)(x.se & 0x7fff), ye = (int)(y.se & 0x7fff);
  int xnan = xe == 0x7fff && (x.m << 1) != 0, ynan = ye == 0x7fff && (y.m << 1) != 0;
  if (xnan || ynan) return __ftl_ld_add(x, y);
  if (xe == 0x7fff || (ye == 0 && y.m == 0)) return __ftl_x87_invalid(x);
  if (ye == 0x7fff || (xe == 0 && x.m == 0)) return x;
  unsigned long xm, ym;
  int ex = __ftl_x87_rq_unpack(x, &xm), ey = __ftl_x87_rq_unpack(y, &ym);
  unsigned long xs = x.se & 0x8000, qneg = (x.se ^ y.se) & 0x8000, rs = xs;
  unsigned long rm, n = 0, up = 0;
  int scale;
  if (ex < ey - 1) return x;
  if (ex == ey - 1) {
    scale = ex;
    rm = xm;
    if (xm > ym) { rm = 2 * ym - xm; up = 1; rs ^= 0x8000; }
  } else {
    scale = ey;
    unsigned long r = xm;
    int gap = ex - ey;
    while (gap > 63) {
      int step = gap - 63 < 64 ? gap - 63 : 64;
      r = (unsigned long)(((unsigned __int128)r << step) % ym);
      gap -= step;
    }
    unsigned __int128 num = (unsigned __int128)r << gap;
    n = (unsigned long)(num / ym);
    r = (unsigned long)(num % ym);
    unsigned long rest = ym - r;
    if (r > rest || (r == rest && (n & 1))) { r = rest; up = 1; rs ^= 0x8000; }
    rm = r;
  }
  *quo = (int)((n & 7) + up);
  if (qneg) *quo = -*quo;
  if (rm == 0) return __ftl_ld_bits(0, xs);
  int lz = __builtin_clzll(rm), e = scale - lz;
  rm <<= lz;
  if (e >= 1) return __ftl_ld_bits(rm, (unsigned long)e | rs);
  return __ftl_ld_bits(rm >> (1 - e), rs);
}
struct __ftl_ld __ftl_x87_remainderl(struct __ftl_ld x, struct __ftl_ld y) {
  int q;
  return __ftl_x87_remquol(x, y, &q);
}
struct __ftl_ld __ftl_x87_exp10l(struct __ftl_ld x) {
  struct __ftl_ld l10 = __ftl_ld_bits(0x935d8dddaaa8ac17UL, 0x4000), l10lo = __ftl_ld_bits(0xad494ea3e9680000UL, 0xbfbd);
  int ex = __ftl_x87_exp(x), k = ex < 16383 + 12 ? 0 : x.se & 0x8000 ? -128 : 128;
  if (ex >= 16383 + 13 && ex != 0x7fff) return x.se & 0x8000 ? __ftl_x87_uflow(0) : __ftl_x87_oflow(0);
  struct __ftl_ld t = __ftl_ld_mul(x, l10);
  if (ex == 0x7fff || __ftl_x87_exp(t) == 0x7fff || ex < 16383 - 66) return __ftl_x87_expl(t);
  struct __ftl_ld e = __ftl_ld_add(__ftl_x87_fmal(x, l10, __ftl_ld_neg(t)), __ftl_ld_mul(x, l10lo));
  if (k) {
    struct __ftl_ld ln2hi = __ftl_ld_bits(0xb17217f7d1cf7980UL, 0x3ffe);
    struct __ftl_ld ln2lo = __ftl_ld_bits(0xaf278ece600fcc00UL, 0x3fc4);
    t = __ftl_ld_sub(t, __ftl_ld_mul(__ftl_ldc(k), ln2hi));
    e = __ftl_ld_sub(e, __ftl_ld_mul(__ftl_ldc(k), ln2lo));
  }
  struct __ftl_ld r = __ftl_x87_ldexpl(__ftl_ld_mul(__ftl_x87_expl(t), __ftl_ld_add(__ftl_ldc(1), e)), k);
  if (k < 0 && !(r.se & 0x7fff)) feraiseexcept(__FTL_FE_INEXACT | 0x10);
  return r;
}
struct __ftl_ld __ftl_x87_asinhl(struct __ftl_ld x) {
  int e = __ftl_x87_exp(x);
  if (e == 0x7fff) return __ftl_ld_add(x, x);
  if (e < 16383 - 34) return __ftl_x87_tiny(x);
  struct __ftl_ld a = __ftl_x87_fabsl(x), w, one = __ftl_ldc(1);
  if (e > 16383 + 34) w = __ftl_ld_add(__ftl_x87_logl(a), __ftl_x87_ln2());
  else if (e > 16383)
    w = __ftl_x87_logl(__ftl_ld_add(__ftl_ld_add(a, a), __ftl_ld_div(one, __ftl_ld_add(__ftl_x87_sqrtl(__ftl_ld_add(__ftl_ld_mul(a, a), one)), a))));
  else {
    struct __ftl_ld t = __ftl_ld_mul(a, a);
    w = __ftl_x87_log1pl(__ftl_ld_add(a, __ftl_ld_div(t, __ftl_ld_add(one, __ftl_x87_sqrtl(__ftl_ld_add(one, t))))));
  }
  w.se |= x.se & 0x8000;
  return w;
}
struct __ftl_ld __ftl_x87_acoshl(struct __ftl_ld x) {
  struct __ftl_ld one = __ftl_ldc(1);
  int c = __ftl_ld_cmp(x, one), e = __ftl_x87_exp(x);
  if (c == 6) return __ftl_ld_add(x, x);
  if (c == 2) return __ftl_x87_invalid(x);
  if (e == 0x7fff) return x;
  if (e > 16383 + 34) return __ftl_ld_add(__ftl_x87_logl(x), __ftl_x87_ln2());
  if (c == 0) return __ftl_ld_bits(0, 0);
  if (e > 16383)
    return __ftl_x87_logl(__ftl_ld_sub(__ftl_ld_add(x, x), __ftl_ld_div(one, __ftl_ld_add(x, __ftl_x87_sqrtl(__ftl_ld_sub(__ftl_ld_mul(x, x), one))))));
  struct __ftl_ld t = __ftl_ld_sub(x, one);
  return __ftl_x87_log1pl(__ftl_ld_add(t, __ftl_x87_sqrtl(__ftl_ld_add(__ftl_ld_add(t, t), __ftl_ld_mul(t, t)))));
}
struct __ftl_ld __ftl_x87_atanhl(struct __ftl_ld x) {
  struct __ftl_ld a = __ftl_x87_fabsl(x), one = __ftl_ldc(1), t;
  int c = __ftl_ld_cmp(a, one);
  if (c == 6) return __ftl_ld_add(x, x);
  if (c == 1) return __ftl_x87_invalid(x);
  if (c == 0) return __ftl_ld_div(x, __ftl_ld_bits(0, 0));
  if (__ftl_x87_exp(x) < 16383 - 34) return __ftl_x87_tiny(x);
  if (__ftl_ld_cmp(a, __ftl_ld_from_f64(0.5)) == 2) {
    t = __ftl_ld_add(a, a);
    t = __ftl_x87_log1pl(__ftl_ld_add(t, __ftl_ld_div(__ftl_ld_mul(t, a), __ftl_ld_sub(one, a))));
  } else t = __ftl_x87_log1pl(__ftl_ld_div(__ftl_ld_add(a, a), __ftl_ld_sub(one, a)));
  t = __ftl_ld_mul(t, __ftl_ld_from_f64(0.5));
  t.se |= x.se & 0x8000;
  return t;
}
extern int signgam;
typedef struct { struct __ftl_ld h, l; } __ftl_dd;
static __ftl_dd __ftl_dd_mk(struct __ftl_ld h, struct __ftl_ld l) {
  __ftl_dd r;
  r.h = __ftl_ld_add(h, l);
  r.l = __ftl_ld_sub(l, __ftl_ld_sub(r.h, h));
  return r;
}
static __ftl_dd __ftl_dd_ld(struct __ftl_ld h) { __ftl_dd r; r.h = h; r.l = __ftl_ld_bits(0, 0); return r; }
static __ftl_dd __ftl_dd_add(__ftl_dd a, __ftl_dd b) {
  struct __ftl_ld s = __ftl_ld_add(a.h, b.h), v = __ftl_ld_sub(s, a.h);
  struct __ftl_ld e = __ftl_ld_add(__ftl_ld_sub(a.h, __ftl_ld_sub(s, v)), __ftl_ld_sub(b.h, v));
  return __ftl_dd_mk(s, __ftl_ld_add(e, __ftl_ld_add(a.l, b.l)));
}
static __ftl_dd __ftl_dd_neg(__ftl_dd a) { a.h = __ftl_ld_neg(a.h); a.l = __ftl_ld_neg(a.l); return a; }
static __ftl_dd __ftl_dd_mul(__ftl_dd a, __ftl_dd b) {
  struct __ftl_ld p = __ftl_ld_mul(a.h, b.h), e = __ftl_x87_fmal(a.h, b.h, __ftl_ld_neg(p));
  return __ftl_dd_mk(p, __ftl_ld_add(e, __ftl_ld_add(__ftl_ld_mul(a.h, b.l), __ftl_ld_mul(a.l, b.h))));
}
static __ftl_dd __ftl_dd_div(__ftl_dd a, __ftl_dd b) {
  struct __ftl_ld q = __ftl_ld_div(a.h, b.h);
  __ftl_dd r = __ftl_dd_add(a, __ftl_dd_mul(b, __ftl_dd_ld(__ftl_ld_neg(q))));
  return __ftl_dd_mk(q, __ftl_ld_div(r.h, b.h));
}
static __ftl_dd __ftl_dd_c(unsigned long m1, unsigned long e1, unsigned long m2, unsigned long e2) {
  __ftl_dd r;
  r.h = __ftl_ld_bits(m1, e1);
  r.l = __ftl_ld_bits(m2, e2);
  return r;
}
static __ftl_dd __ftl_dd_i(long v) { return __ftl_dd_ld(__ftl_ld_from_i64(v)); }
static struct __ftl_ld __ftl_dd_round(__ftl_dd a) { return __ftl_ld_add(a.h, a.l); }
static __ftl_dd __ftl_dd_scale(__ftl_dd a, long n) { a.h = __ftl_x87_ldexpl(a.h, n); a.l = __ftl_x87_ldexpl(a.l, n); return a; }
static __ftl_dd __ftl_dd_exp(__ftl_dd x, long* n) {
  __ftl_dd ln2 = __ftl_dd_c(0xb17217f7d1cf79acUL, 0x3ffe, 0xd871319ff0342543UL, 0xbfbc);
  struct __ftl_ld k = __ftl_rintl_nearest(__ftl_ld_mul(x.h, __ftl_ld_bits(0xb8aa3b295c17f0bcUL, 0x3fff))), q = __ftl_ldc(0);
  __ftl_dd t = __ftl_dd_scale(__ftl_dd_add(x, __ftl_dd_mul(ln2, __ftl_dd_ld(__ftl_ld_neg(k)))), -5);
  for (int i = 10; i > 2; i--) q = __ftl_ld_mul(__ftl_ld_div(t.h, __ftl_ldc(i)), __ftl_ld_add(q, __ftl_ldc(1)));
  __ftl_dd h = __ftl_dd_scale(__ftl_dd_mul(t, t), -1);
  __ftl_dd m = __ftl_dd_add(t, __ftl_dd_add(h, __ftl_dd_ld(__ftl_ld_mul(h.h, q))));
  for (int i = 0; i < 5; i++) m = __ftl_dd_add(__ftl_dd_scale(m, 1), __ftl_dd_mul(m, m));
  *n = __ftl_ld_to_i64(k);
  return __ftl_dd_add(m, __ftl_dd_i(1));
}
static __ftl_dd __ftl_dd_log(__ftl_dd x) {
  long n;
  __ftl_dd y = __ftl_dd_ld(__ftl_x87_logl(x.h)), e = __ftl_dd_exp(__ftl_dd_neg(y), &n);
  return __ftl_dd_add(y, __ftl_dd_add(__ftl_dd_mul(__ftl_dd_scale(x, n), e), __ftl_dd_i(-1)));
}
static __ftl_dd __ftl_dd_2sqrtpi(void) { return __ftl_dd_c(0x906eba8214db688dUL, 0x3fff, 0xe3a914fed7fd8688UL, 0x3fbe); }
static __ftl_dd __ftl_erf_series(struct __ftl_ld x) {
  __ftl_dd x2 = __ftl_dd_neg(__ftl_dd_mul(__ftl_dd_ld(x), __ftl_dd_ld(x))), t = __ftl_dd_ld(x), s = t;
  for (int n = 1; n < 100; n++) {
    t = __ftl_dd_div(__ftl_dd_mul(t, x2), __ftl_dd_i(n));
    __ftl_dd u = __ftl_dd_div(t, __ftl_dd_i(2 * n + 1));
    s = __ftl_dd_add(s, u);
    if (__ftl_x87_exp(u.h) < __ftl_x87_exp(s.h) - 130) break;
  }
  return __ftl_dd_mul(s, __ftl_dd_2sqrtpi());
}
static __ftl_dd __ftl_erfc_cf(struct __ftl_ld x, long* n) {
  __ftl_dd f = __ftl_dd_ld(x);
  for (long k = 20 + __ftl_ld_to_i64(__ftl_ld_div(__ftl_ldc(500), __ftl_ld_mul(x, x))); k > 0; k--)
    f = __ftl_dd_add(__ftl_dd_ld(x), __ftl_dd_div(__ftl_dd_ld(__ftl_x87_ldexpl(__ftl_ldc(k), -1)), f));
  __ftl_dd e = __ftl_dd_exp(__ftl_dd_neg(__ftl_dd_mul(__ftl_dd_ld(x), __ftl_dd_ld(x))), n);
  return __ftl_dd_div(__ftl_dd_mul(e, __ftl_dd_scale(__ftl_dd_2sqrtpi(), -1)), f);
}
static int __ftl_x87_ge2_5(struct __ftl_ld x) { return __ftl_x87_exp(x) > 16384 || (__ftl_x87_exp(x) == 16384 && x.m >= 0xa000000000000000UL); }
static struct __ftl_ld __ftl_erfc_from(int one, struct __ftl_ld a) {
  if (__ftl_ld_cmp(a, __ftl_ldc(7)) != 2) return __ftl_ld_sub(__ftl_ldc(one), __ftl_ld_bits(1UL << 63, 16383 - 100));
  long n;
  __ftl_dd c = __ftl_erfc_cf(a, &n);
  return __ftl_dd_round(__ftl_dd_add(__ftl_dd_i(one), __ftl_dd_neg(__ftl_dd_scale(c, n))));
}
struct __ftl_ld __ftl_x87_erfl(struct __ftl_ld x) {
  int e = __ftl_x87_exp(x);
  if (e < 16383 - 33) {
    struct __ftl_ld hi_lo = __ftl_ld_bits(0xe3a914fed7fe0000UL, 0x3fbe);
    int scaled = e < 400;
    struct __ftl_ld s = scaled ? __ftl_ld_mul(x, __ftl_ld_bits(1UL << 63, 16383 + 192)) : x;
    if (!s.m) return x;
    int es = (int)(s.se & 0x7fff);
    unsigned __int128 prod = (unsigned __int128)s.m * 0x906eba8214db688dUL;
    int sh = (int)(prod >> 127) ^ 1;
    prod <<= sh;
    unsigned long sign = s.se & 0x8000, low = (unsigned long)prod;
    struct __ftl_ld p = __ftl_ld_bits((unsigned long)(prod >> 64), (unsigned long)(es + 1 - sh) | sign);
    struct __ftl_ld tail = __ftl_ld_mul(s, hi_lo);
    if (low) {
      int z = __builtin_clzll(low);
      tail = __ftl_ld_add(__ftl_ld_bits(low << z, (unsigned long)(es + 1 - sh - 64 - z) | sign), tail);
    }
    struct __ftl_ld r = __ftl_ld_add(p, tail);
    if (!scaled) return r;
    r = __ftl_ld_mul(r, __ftl_ld_bits(1UL << 63, 16383 - 192));
    if (!(r.se & 0x7fff)) feraiseexcept(__FTL_FE_INEXACT | 0x10);
    return r;
  }
  if (e == 0x7fff && x.m << 1) return __ftl_ld_add(x, x);
  if (__ftl_x87_ge2_5(x)) {
    struct __ftl_ld r = e == 0x7fff ? __ftl_ldc(1) : __ftl_erfc_from(1, __ftl_x87_fabsl(x));
    r.se |= x.se & 0x8000;
    return r;
  }
  return __ftl_dd_round(__ftl_erf_series(x));
}
struct __ftl_ld __ftl_x87_erfcl(struct __ftl_ld x) {
  int e = __ftl_x87_exp(x);
  if (e == 0x7fff) return x.m << 1 ? __ftl_ld_add(x, x) : __ftl_ldc(x.se & 0x8000 ? 2 : 0);
  if (!__ftl_x87_ge2_5(x)) return __ftl_dd_round(__ftl_dd_add(__ftl_dd_i(1), __ftl_dd_neg(__ftl_erf_series(x))));
  if (x.se & 0x8000) return __ftl_erfc_from(2, __ftl_x87_fabsl(x));
  struct __ftl_ld tiny = __ftl_ld_bits(1UL << 63, 1);
  if (__ftl_ld_cmp(x, __ftl_ldc(110)) == 1) return __ftl_ld_mul(tiny, tiny);
  long n;
  struct __ftl_ld r = __ftl_dd_round(__ftl_erfc_cf(x, &n));
  return __ftl_x87_ldexpl(r, n);
}
static __ftl_dd __ftl_lgam_big(__ftl_dd x) {
  static const int num[] = {-1, 1, -1, 1, -691, 1, -3617, 43867}, den[] = {360, 1260, 1680, 1188, 360360, 156, 122400, 244188};
  struct __ftl_ld u = __ftl_ld_div(__ftl_ldc(1), x.h), c = __ftl_ldc(0);
  struct __ftl_ld u2 = __ftl_x87_exp(x.h) > 16383 + 64 ? c : __ftl_ld_mul(u, u);
  for (int i = 7; i >= 0; i--) c = __ftl_ld_mul(__ftl_ld_add(c, __ftl_ld_div(__ftl_ldc(num[i]), __ftl_ldc(den[i]))), u2);
  __ftl_dd s = __ftl_dd_div(__ftl_dd_add(__ftl_dd_div(__ftl_dd_i(1), __ftl_dd_i(12)), __ftl_dd_ld(c)), x), l = __ftl_dd_log(x);
  __ftl_dd r = __ftl_dd_add(__ftl_dd_mul(__ftl_dd_add(x, __ftl_dd_ld(__ftl_ld_bits(1UL << 63, 0xbffe))), l), __ftl_dd_neg(x));
  return __ftl_dd_add(r, __ftl_dd_add(__ftl_dd_c(0xeb3f8e4325f5a535UL, 0x3ffe, 0xd686dffd77cdbfb8UL, 0xbfbd), s));
}
static __ftl_dd __ftl_lgam_pos(__ftl_dd x) {
  if (__ftl_ld_cmp(x.h, __ftl_ldc(20)) != 2) return __ftl_lgam_big(x);
  __ftl_dd p = x;
  for (x = __ftl_dd_add(x, __ftl_dd_i(1)); __ftl_ld_cmp(x.h, __ftl_ldc(20)) == 2; x = __ftl_dd_add(x, __ftl_dd_i(1))) p = __ftl_dd_mul(p, x);
  return __ftl_dd_add(__ftl_lgam_big(x), __ftl_dd_neg(__ftl_dd_log(p)));
}
static __ftl_dd __ftl_sinpi_abs(struct __ftl_ld x, int* neg) {
  struct __ftl_ld n = __ftl_x87_truncl(x), f = __ftl_x87_fabsl(__ftl_ld_sub(x, n)), one = __ftl_ldc(1);
  *neg = !(__ftl_ld_to_u64(__ftl_x87_fabsl(n)) & 1);
  if (__ftl_ld_cmp(f, __ftl_x87_ldexpl(one, -1)) == 1) f = __ftl_ld_sub(one, f);
  __ftl_dd t = __ftl_dd_mul(__ftl_dd_c(0xc90fdaa22168c235UL, 0x4000, 0xece675d1fc8f8cbbUL, 0xbfbe), __ftl_dd_ld(f));
  __ftl_dd t2 = __ftl_dd_neg(__ftl_dd_mul(t, t)), s = t;
  for (int k = 2; k < 80; k += 2) {
    t = __ftl_dd_div(__ftl_dd_mul(t, t2), __ftl_dd_i(k * (k + 1)));
    s = __ftl_dd_add(s, t);
    if (__ftl_x87_exp(t.h) < __ftl_x87_exp(s.h) - 130) break;
  }
  return s;
}
static __ftl_dd __ftl_lgam_neg(struct __ftl_ld x, __ftl_dd s) {
  __ftl_dd r = __ftl_dd_add(__ftl_dd_c(0x928682473d0de85fUL, 0x3fff, 0xa06a93957bc0b668UL, 0xbfbe), __ftl_dd_neg(__ftl_dd_log(s)));
  return __ftl_dd_add(r, __ftl_dd_neg(__ftl_lgam_pos(__ftl_dd_add(__ftl_dd_i(1), __ftl_dd_ld(__ftl_ld_neg(x))))));
}
static int __ftl_x87_pole(struct __ftl_ld x) { return __ftl_x87_exp(x) >= 16383 + 63 || __ftl_ld_cmp(__ftl_x87_truncl(x), x) == 0; }
struct __ftl_ld __ftl_x87_lgammal_r(struct __ftl_ld x, int* sg) {
  int e = __ftl_x87_exp(x), neg;
  if (e == 0x7fff) return *sg = 1, __ftl_ld_mul(x, x);
  *sg = x.se & 0x8000 ? -1 : 1;
  if (e < 16383 - 60) return __ftl_ld_neg(__ftl_x87_logl(__ftl_x87_fabsl(x)));
  if (!(x.se & 0x8000)) {
    for (int k = 1; k <= 2; k++) {
      struct __ftl_ld z = __ftl_ld_sub(x, __ftl_ldc(k));
      if (z.m && __ftl_x87_exp(z) >= 16383 - 40) continue;
      __ftl_dd c = k == 1 ? __ftl_dd_c(0x93c467e37db0c7a5UL, 0xbffe, 0xb90701fbfab4d2a5UL, 0x3fbc)
                          : __ftl_dd_c(0xd8773039049e70b6UL, 0x3ffd, 0xb90701fbfab4d2a5UL, 0x3fbc);
      struct __ftl_ld c2 = k == 1 ? __ftl_ld_bits(0xd28d3312983e9918UL, 0x3ffe) : __ftl_ld_bits(0xa51a6625307d3231UL, 0x3ffd);
      return __ftl_dd_round(__ftl_dd_mul(__ftl_dd_ld(z), __ftl_dd_add(c, __ftl_dd_ld(__ftl_ld_mul(c2, z)))));
    }
    if (e >= 16383 + 16370) return __ftl_ld_mul(x, __ftl_ld_sub(__ftl_x87_logl(x), __ftl_ldc(1)));
    return __ftl_dd_round(__ftl_lgam_pos(__ftl_dd_ld(x)));
  }
  if (__ftl_x87_pole(x)) return *sg = 1, __ftl_ld_div(__ftl_ldc(1), __ftl_ldc(0));
  __ftl_dd s = __ftl_sinpi_abs(x, &neg);
  *sg = neg ? -1 : 1;
  return __ftl_dd_round(__ftl_lgam_neg(x, s));
}
struct __ftl_ld __ftl_x87_lgammal(struct __ftl_ld x) { return __ftl_x87_lgammal_r(x, &signgam); }
void __ftl_x87_sincosl(struct __ftl_ld x, struct __ftl_ld* s, struct __ftl_ld* c) {
  *s = __ftl_x87_sinl(x), *c = __ftl_x87_cosl(x);
}
struct __ftl_ld __ftl_x87_tgammal(struct __ftl_ld x) {
  int e = __ftl_x87_exp(x), neg = 0;
  if (e < 16383 - 60) return __ftl_ld_sub(__ftl_ld_div(__ftl_ldc(1), x), __ftl_ld_bits(0x93c467e37db0c7a5UL, 0x3ffe));
  if (e == 0x7fff && (x.m << 1 || !(x.se & 0x8000))) return __ftl_ld_add(x, x);
  __ftl_dd l;
  if (!(x.se & 0x8000)) {
    if (__ftl_ld_cmp(x, __ftl_ldc(1800)) == 1) return __ftl_x87_oflow(0);
    l = __ftl_lgam_pos(__ftl_dd_ld(x));
  } else {
    if (__ftl_x87_pole(x)) return __ftl_x87_fabsl(__ftl_x87_invalid(x));
    __ftl_dd s = __ftl_sinpi_abs(x, &neg);
    if (__ftl_ld_cmp(x, __ftl_ldc(-1900)) == 2) return __ftl_x87_uflow(neg ? 0x8000 : 0);
    l = __ftl_lgam_neg(x, s);
  }
  long n;
  __ftl_dd r = __ftl_dd_exp(l, &n);
  struct __ftl_ld v = __ftl_x87_ldexpl(__ftl_dd_round(r), n);
  if (neg) v.se |= 0x8000;
  return v;
}
typedef struct { unsigned long h, l; } __ftl_q;
static __ftl_q __ftl_q_mul(__ftl_q a, __ftl_q b) {
  unsigned long p0 = a.l * b.l, c = __builtin_ftl_mulhi_u64(a.l, b.l), p1, p2, p3, t;
  t = a.h * b.l; p1 = c + t; c = __builtin_ftl_mulhi_u64(a.h, b.l) + (p1 < t);
  t = a.l * b.h; p1 += t; p2 = c + (p1 < t);
  c = __builtin_ftl_mulhi_u64(a.l, b.h); p2 += c; p3 = p2 < c;
  t = a.h * b.h; p2 += t; p3 += (p2 < t) + __builtin_ftl_mulhi_u64(a.h, b.h);
  (void)p0;
  __ftl_q r = {p3 << 2 | p2 >> 62, p2 << 2 | p1 >> 62};
  return r;
}
static __ftl_q __ftl_q_add(__ftl_q a, __ftl_q b) { __ftl_q r = {a.h + b.h + (a.l + b.l < a.l), a.l + b.l}; return r; }
static __ftl_q __ftl_q_sub(__ftl_q a, __ftl_q b) { __ftl_q r = {a.h - b.h - (a.l < b.l), a.l - b.l}; return r; }
static __ftl_q __ftl_q_divk(__ftl_q a, unsigned long k) {
  unsigned long r = 0, w[4] = {a.h >> 32, a.h & 0xffffffffUL, a.l >> 32, a.l & 0xffffffffUL};
  for (int i = 0; i < 4; i++) {
    unsigned long c = r << 32 | w[i];
    w[i] = c / k;
    r = c % k;
  }
  __ftl_q q = {w[0] << 32 | w[1], w[2] << 32 | w[3]};
  return q;
}
static __ftl_q __ftl_q_of(struct __ftl_ld v) {
  int s = (int)(v.se & 0x7fff) - 16320;
  __ftl_q q = {0, 0};
  if (s >= 64) q.h = v.m;
  else if (s > 0) q.h = v.m >> (64 - s), q.l = v.m << s;
  else if (s > -64) q.l = v.m >> -s;
  return q;
}
static struct __ftl_ld __ftl_q_ld(__ftl_q q, int at) {
  struct __ftl_ld h = __ftl_x87_ldexpl(__ftl_ld_from_u64(q.h), 64 - at);
  return __ftl_ld_add(h, __ftl_x87_ldexpl(__ftl_ld_from_u64(q.l), -at));
}
static __ftl_q __ftl_q_exp2(__ftl_q f) {
  __ftl_q ln2 = {0x2c5c85fdf473de6aUL, 0xf278ece600fcbdacUL}, t = __ftl_q_mul(f, ln2), one = {1UL << 62, 0};
  t.l = t.l >> 4 | t.h << 60;
  t.h >>= 4;
  __ftl_q s = __ftl_q_add(one, t), u = t;
  for (unsigned long k = 2; k <= 12; k++) {
    u = __ftl_q_divk(__ftl_q_mul(u, t), k);
    s = __ftl_q_add(s, u);
  }
  for (int i = 0; i < 4; i++) s = __ftl_q_mul(s, s);
  return s;
}
static struct __ftl_ld __ftl_powl_pos(struct __ftl_ld x, struct __ftl_ld y) {
  if (x.se == 0x3fff && x.m == 1UL << 63) return x;
  if (__ftl_x87_exp(y) >= 16383 + 80)
    return (__ftl_ld_cmp(x, __ftl_ldc(1)) == 1) != (y.se >> 15 & 1) ? __ftl_x87_oflow(0) : __ftl_x87_uflow(0);
  long k = 0;
  if (!(x.se & 0x7fff)) x = __ftl_ld_mul(x, __ftl_ld_bits(1UL << 63, 16383 + 64)), k = -64;
  k += (long)(x.se & 0x7fff) - 16383;
  struct __ftl_ld m = __ftl_ld_bits(x.m, x.m > 0xb504f333f9de6484UL ? 16382 : 16383), one = __ftl_ldc(1);
  if (x.m > 0xb504f333f9de6484UL) k++;
  __ftl_dd l, inv_ln2 = __ftl_dd_c(0xb8aa3b295c17f0bcUL, 0x3fff, 0x82f0025f2dc582eeUL, 0xbfbe);
  struct __ftl_ld d = __ftl_ld_sub(m, one);
  if (__ftl_x87_exp(d) < 16383 - 40) {
    struct __ftl_ld d2 = __ftl_ld_mul(d, d);
    l = __ftl_dd_mul(__ftl_dd_mk(d, __ftl_ld_add(__ftl_ld_neg(__ftl_x87_ldexpl(d2, -1)), __ftl_ld_div(__ftl_ld_mul(d2, d), __ftl_ldc(3)))), inv_ln2);
  } else {
    struct __ftl_ld l0 = __ftl_x87_log2l(m);
    __ftl_q unit = {1UL << 62, 0}, p = __ftl_q_of(__ftl_x87_fabsl(l0)), mq;
    mq = __ftl_q_mul(__ftl_q_of(m), __ftl_q_exp2(l0.se & 0x8000 ? p : __ftl_q_sub(unit, p)));
    if (!(l0.se & 0x8000)) mq.l = mq.l >> 1 | mq.h << 63, mq.h >>= 1;
    int neg = mq.h < unit.h;
    p = neg ? __ftl_q_sub(unit, mq) : __ftl_q_sub(mq, unit);
    struct __ftl_ld e = __ftl_q_ld(p, 126);
    if (neg) e = __ftl_ld_neg(e);
    l = __ftl_dd_mk(l0, __ftl_ld_mul(e, inv_ln2.h));
  }
  __ftl_dd lg = __ftl_dd_mul(__ftl_dd_ld(y), __ftl_dd_add(__ftl_dd_i(k), l));
  if (__ftl_ld_cmp(lg.h, __ftl_ldc(16400)) == 1) return __ftl_x87_oflow(0);
  if (__ftl_ld_cmp(lg.h, __ftl_ldc(-16500)) == 2) return __ftl_x87_uflow(0);
  struct __ftl_ld n = __ftl_x87_exp(lg.h) < 16383 ? __ftl_ldc(0) : __ftl_x87_floorl(lg.h), h = __ftl_ld_sub(lg.h, n);
  __ftl_q f = {0, 0}, c = __ftl_q_of(__ftl_x87_fabsl(h)), unit = {1UL << 62, 0};
  f = h.se & 0x8000 ? __ftl_q_sub(f, c) : c;
  c = __ftl_q_of(__ftl_x87_fabsl(lg.l));
  f = lg.l.se & 0x8000 ? __ftl_q_sub(f, c) : __ftl_q_add(f, c);
  long nn = __ftl_ld_to_i64(n);
  if (f.h >> 63) f = __ftl_q_add(f, unit), nn--;
  else if (f.h >> 62) f = __ftl_q_sub(f, unit), nn++;
  return __ftl_x87_ldexpl(__ftl_q_ld(__ftl_q_exp2(f), 126), nn);
}
#endif
struct __ftl_u128 __ftl_u128_add(struct __ftl_u128 a, struct __ftl_u128 b) {
  unsigned long lo = a.lo + b.lo;
  return __ftl_u128_mk(lo, a.hi + b.hi + (lo < a.lo));
}
struct __ftl_u128 __ftl_u128_sub(struct __ftl_u128 a, struct __ftl_u128 b) {
  return __ftl_u128_mk(a.lo - b.lo, a.hi - b.hi - (a.lo < b.lo));
}
struct __ftl_u128 __ftl_u128_mul(struct __ftl_u128 a, struct __ftl_u128 b) {
  unsigned long hi = __builtin_ftl_mulhi_u64(a.lo, b.lo) + a.lo * b.hi + a.hi * b.lo;
  return __ftl_u128_mk(a.lo * b.lo, hi);
}
struct __ftl_u128 __ftl_u128_and(struct __ftl_u128 a, struct __ftl_u128 b) { return __ftl_u128_mk(a.lo & b.lo, a.hi & b.hi); }
struct __ftl_u128 __ftl_u128_or(struct __ftl_u128 a, struct __ftl_u128 b) { return __ftl_u128_mk(a.lo | b.lo, a.hi | b.hi); }
struct __ftl_u128 __ftl_u128_xor(struct __ftl_u128 a, struct __ftl_u128 b) { return __ftl_u128_mk(a.lo ^ b.lo, a.hi ^ b.hi); }
struct __ftl_u128 __ftl_u128_not(struct __ftl_u128 a) { return __ftl_u128_mk(~a.lo, ~a.hi); }
struct __ftl_u128 __ftl_u128_neg(struct __ftl_u128 a) { return __ftl_u128_sub(__ftl_u128_mk(0, 0), a); }
struct __ftl_u128 __ftl_u128_shl(struct __ftl_u128 a, int s) {
  s &= 127;
  if (s == 0) return a;
  if (s >= 64) return __ftl_u128_mk(0, a.lo << (s - 64));
  return __ftl_u128_mk(a.lo << s, (a.hi << s) | (a.lo >> (64 - s)));
}
struct __ftl_u128 __ftl_u128_lshr(struct __ftl_u128 a, int s) {
  s &= 127;
  if (s == 0) return a;
  if (s >= 64) return __ftl_u128_mk(a.hi >> (s - 64), 0);
  return __ftl_u128_mk((a.lo >> s) | (a.hi << (64 - s)), a.hi >> s);
}
struct __ftl_u128 __ftl_u128_ashr(struct __ftl_u128 a, int s) {
  s &= 127;
  if (s == 0) return a;
  long h = (long)a.hi;
  if (s >= 64) return __ftl_u128_mk((unsigned long)(h >> (s - 64)), (unsigned long)(h >> 63));
  return __ftl_u128_mk((a.lo >> s) | (a.hi << (64 - s)), (unsigned long)(h >> s));
}
int __ftl_u128_ucmp(struct __ftl_u128 a, struct __ftl_u128 b) {
  if (a.hi != b.hi) return a.hi < b.hi ? -1 : 1;
  if (a.lo != b.lo) return a.lo < b.lo ? -1 : 1;
  return 0;
}
int __ftl_u128_scmp(struct __ftl_u128 a, struct __ftl_u128 b) {
  if (a.hi != b.hi) return (long)a.hi < (long)b.hi ? -1 : 1;
  if (a.lo != b.lo) return a.lo < b.lo ? -1 : 1;
  return 0;
}
unsigned long __ftl_divlu(unsigned long u1, unsigned long u0, unsigned long v, unsigned long* r);
#if !defined(__x86_64__)
unsigned long __ftl_divlu(unsigned long u1, unsigned long u0, unsigned long v, unsigned long* r) {
  const unsigned long b = 1UL << 32, lo = b - 1;
  int s = __builtin_clzll(v);
  v <<= s;
  unsigned long vn1 = v >> 32, vn0 = v & lo;
  unsigned long un32 = s ? (u1 << s) | (u0 >> (64 - s)) : u1, un10 = u0 << s;
  unsigned long un1 = un10 >> 32, un0 = un10 & lo;
  unsigned long q1 = un32 / vn1, rhat = un32 - q1 * vn1;
  while (q1 >= b || q1 * vn0 > b * rhat + un1) {
    q1--;
    rhat += vn1;
    if (rhat >= b) break;
  }
  unsigned long un21 = un32 * b + un1 - q1 * v;
  unsigned long q0 = un21 / vn1;
  rhat = un21 - q0 * vn1;
  while (q0 >= b || q0 * vn0 > b * rhat + un0) {
    q0--;
    rhat += vn1;
    if (rhat >= b) break;
  }
  *r = (un21 * b + un0 - q0 * v) >> s;
  return q1 * b + q0;
}
#endif
static struct __ftl_u128 __ftl_u128_divmod_to(struct __ftl_u128 a, struct __ftl_u128 b, struct __ftl_u128* rem) {
  if (a.hi == 0 && b.hi == 0) {
    *rem = __ftl_u128_mk(a.lo % b.lo, 0);
    return __ftl_u128_mk(a.lo / b.lo, 0);
  }
  if (b.hi == 0) {
    unsigned long qh = 0, u1 = a.hi, r;
    if (u1 >= b.lo) qh = u1 / b.lo, u1 %= b.lo;
    unsigned long ql = __ftl_divlu(u1, a.lo, b.lo, &r);
    *rem = __ftl_u128_mk(r, 0);
    return __ftl_u128_mk(ql, qh);
  }
  int n = __builtin_clzll(b.hi);
  unsigned long r1, q = __ftl_divlu(a.hi >> 1, a.lo >> 1 | a.hi << 63, __ftl_u128_shl(b, n).hi, &r1) >> (63 - n);
  if (q) q--;
  struct __ftl_u128 r = __ftl_u128_sub(a, __ftl_u128_mul(__ftl_u128_mk(q, 0), b));
  if (__ftl_u128_ucmp(r, b) >= 0) q++, r = __ftl_u128_sub(r, b);
  *rem = r;
  return __ftl_u128_mk(q, 0);
}
struct __ftl_u128 __ftl_u128_udiv(struct __ftl_u128 a, struct __ftl_u128 b) {
  struct __ftl_u128 r;
  return __ftl_u128_divmod_to(a, b, &r);
}
struct __ftl_u128 __ftl_u128_urem(struct __ftl_u128 a, struct __ftl_u128 b) {
  struct __ftl_u128 r;
  __ftl_u128_divmod_to(a, b, &r);
  return r;
}
struct __ftl_u128 __ftl_u128_sdiv(struct __ftl_u128 a, struct __ftl_u128 b) {
  int na = (long)a.hi < 0, nb = (long)b.hi < 0;
  struct __ftl_u128 r;
  struct __ftl_u128 q = __ftl_u128_divmod_to(na ? __ftl_u128_neg(a) : a, nb ? __ftl_u128_neg(b) : b, &r);
  return na != nb ? __ftl_u128_neg(q) : q;
}
struct __ftl_u128 __ftl_u128_srem(struct __ftl_u128 a, struct __ftl_u128 b) {
  int na = (long)a.hi < 0, nb = (long)b.hi < 0;
  struct __ftl_u128 r;
  __ftl_u128_divmod_to(na ? __ftl_u128_neg(a) : a, nb ? __ftl_u128_neg(b) : b, &r);
  return na ? __ftl_u128_neg(r) : r;
}
static long __ftl_u128_top(struct __ftl_u128 a, int sgn, int* scale) {
  int neg = sgn && (long)a.hi < 0;
  if (neg) a = __ftl_u128_neg(a);
  unsigned long top = a.lo;
  *scale = 0;
  if (a.hi) {
    int n = __builtin_clzll(a.hi);
    top = n ? a.hi << n | a.lo >> (64 - n) : a.hi;
    top |= (n ? a.lo << n : a.lo) != 0;
    *scale = 64 - n;
  }
  if (top >> 63) top = top >> 1 | (top & 1), ++*scale;
  return neg ? -(long)top : (long)top;
}
double __ftl_u128_to_f64(struct __ftl_u128 a, int sgn) {
  int k;
  double d = (double)__ftl_u128_top(a, sgn, &k);
  union { unsigned long u; double d; } p = {(unsigned long)(1023 + k) << 52};
  return d * p.d;
}
float __ftl_u128_to_f32(struct __ftl_u128 a, int sgn) {
  int k;
  float f = (float)__ftl_u128_top(a, sgn, &k);
  union { unsigned u; float f; } p = {(unsigned)(127 + k) << 23};
  return f * p.f;
}
static unsigned long __ftl_u64_from_f64(double d) {
  return d >= 9223372036854775808.0 ? (unsigned long)(long)(d - 9223372036854775808.0) + 9223372036854775808UL : (unsigned long)(long)d;
}
struct __ftl_u128 __ftl_u128_from_f64(double d, int sgn) {
  if (d < 0) return __ftl_u128_neg(__ftl_u128_from_f64(-d, 0));
  double h = floor(d / 18446744073709551616.0);
  return __ftl_u128_mk(__ftl_u64_from_f64(d - h * 18446744073709551616.0), __ftl_u64_from_f64(h));
}
int __builtin_popcountll(unsigned long x) {
  x = x - ((x >> 1) & 0x5555555555555555UL);
  x = (x & 0x3333333333333333UL) + ((x >> 2) & 0x3333333333333333UL);
  x = (x + (x >> 4)) & 0x0F0F0F0F0F0F0F0FUL;
  return (int)((x * 0x0101010101010101UL) >> 56);
}
int __builtin_popcountl(unsigned long x) { return __builtin_popcountll(x); }
int __builtin_popcount(unsigned int x) { return __builtin_popcountll((unsigned long)x); }
static const unsigned char __ftl_debruijn64[64] = {0, 1, 2, 53, 3, 7, 54, 27, 4, 38, 41, 8, 34, 55, 48, 28, 62, 5, 39,
    46, 44, 42, 22, 9, 24, 35, 59, 56, 49, 18, 29, 11, 63, 52, 6, 26, 37, 40, 33, 47, 61, 45, 43, 21, 23, 58, 17, 10,
    51, 25, 36, 32, 60, 20, 57, 16, 50, 31, 19, 15, 30, 14, 13, 12};
int __builtin_ctzll(unsigned long x) { return __ftl_debruijn64[((x & (0UL - x)) * 0x022fdd63cc95386dUL) >> 58]; }
int __builtin_ctzl(unsigned long x) { return __builtin_ctzll(x); }
int __builtin_ctz(unsigned int x) { return __builtin_ctzll((unsigned long)x); }
int __builtin_clzll(unsigned long x) {
  x |= x >> 1; x |= x >> 2; x |= x >> 4; x |= x >> 8; x |= x >> 16; x |= x >> 32;
  return 63 - __ftl_debruijn64[((x - (x >> 1)) * 0x022fdd63cc95386dUL) >> 58];
}
int __builtin_clzl(unsigned long x) { return __builtin_clzll(x); }
int __builtin_clz(unsigned int x) { return __builtin_clzll((unsigned long)x) - 32; }
unsigned long __ftl_stdc(int op, unsigned long x, int bits) {
  unsigned long m = bits == 64 ? ~0UL : (1UL << bits) - 1;
  x &= m;
  unsigned long nx = ~x & m;
  int lz = x ? __builtin_clzll(x) - (64 - bits) : bits, lo = nx ? __builtin_clzll(nx) - (64 - bits) : bits;
  int tz = x ? __builtin_ctzll(x) : bits, to = nx ? __builtin_ctzll(nx) : bits;
  int pc = __builtin_popcountll(x);
  switch (op) {
    case 0: return lz;                       case 1: return lo;
    case 2: return tz;                       case 3: return to;
    case 4: return lo == bits ? 0 : lo + 1;  case 5: return lz == bits ? 0 : lz + 1;
    case 6: return to == bits ? 0 : to + 1;  case 7: return tz == bits ? 0 : tz + 1;
    case 8: return bits - pc;                case 9: return pc;
    case 10: return pc == 1;                 case 11: return bits - lz;
    case 12: return x ? 1UL << (bits - lz - 1) : 0;
  }
  if (x <= 1) return 1;
  int w = 64 - __builtin_clzll(x - 1);
  return w >= bits ? 0 : 1UL << w;
}
int __builtin_parity(unsigned int x) { return __builtin_popcount(x) & 1; }
int __builtin_parityl(unsigned long x) { return __builtin_popcountll(x) & 1; }
int __builtin_parityll(unsigned long x) { return __builtin_popcountll(x) & 1; }
#if defined(__x86_64__)
int __get_cpuid_count(unsigned leaf, unsigned sub, unsigned* a, unsigned* b, unsigned* c, unsigned* d);
int __get_cpuid(unsigned leaf, unsigned* a, unsigned* b, unsigned* c, unsigned* d) {
  return __get_cpuid_count(leaf, 0, a, b, c, d);
}
#endif
void __builtin_cpu_init(void) {}
int __builtin_cpu_supports(const char* f);
int __builtin_ffs(int x) { return x ? __builtin_ctz((unsigned int)x) + 1 : 0; }
int __builtin_ffsl(long x) { return x ? __builtin_ctzll((unsigned long)x) + 1 : 0; }
int __builtin_ffsll(long x) { return x ? __builtin_ctzll((unsigned long)x) + 1 : 0; }
int __builtin_clrsb(int x) { return x < 0 ? (x == -1 ? 31 : __builtin_clz((unsigned int)~x) - 1) : (x == 0 ? 31 : __builtin_clz((unsigned int)x) - 1); }
int __builtin_clrsbll(long x) { return x < 0 ? (x == -1 ? 63 : __builtin_clzll((unsigned long)~x) - 1) : (x == 0 ? 63 : __builtin_clzll((unsigned long)x) - 1); }
int __builtin_clrsbl(long x) { return __builtin_clrsbll(x); }
unsigned short __builtin_bswap16(unsigned short x) { return (unsigned short)((x >> 8) | (x << 8)); }
unsigned char __builtin_rotateleft8(unsigned char x, unsigned char n) { n &= 7; return (unsigned char)((x << n) | (x >> ((8 - n) & 7))); }
unsigned short __builtin_rotateleft16(unsigned short x, unsigned short n) { n &= 15; return (unsigned short)((x << n) | (x >> ((16 - n) & 15))); }
unsigned int __builtin_rotateleft32(unsigned int x, unsigned int n) { return (x << (n & 31)) | (x >> ((32 - n) & 31)); }
unsigned long __builtin_rotateleft64(unsigned long x, unsigned long n) { return (x << (n & 63)) | (x >> ((64 - n) & 63)); }
unsigned char __builtin_rotateright8(unsigned char x, unsigned char n) { n &= 7; return (unsigned char)((x >> n) | (x << ((8 - n) & 7))); }
unsigned short __builtin_rotateright16(unsigned short x, unsigned short n) { n &= 15; return (unsigned short)((x >> n) | (x << ((16 - n) & 15))); }
unsigned int __builtin_rotateright32(unsigned int x, unsigned int n) { return (x >> (n & 31)) | (x << ((32 - n) & 31)); }
unsigned long __builtin_rotateright64(unsigned long x, unsigned long n) { return (x >> (n & 63)) | (x << ((64 - n) & 63)); }
unsigned int __builtin_bswap32(unsigned int x) {
  return (x >> 24) | ((x >> 8) & 0xff00U) | ((x << 8) & 0xff0000U) | (x << 24);
}
unsigned long __builtin_bswap64(unsigned long x) {
  return (((x << 56) | ((x & 0xff00UL) << 40)) | (((x & 0xff0000UL) << 24) | ((x & 0xff000000UL) << 8)))
       | ((((x >> 8) & 0xff000000UL) | ((x >> 24) & 0xff0000UL)) | (((x >> 40) & 0xff00UL) | (x >> 56)));
}
long __builtin_expect(long x, long c) { return x; }
long __builtin_expect_with_probability(long x, long c, double p) { return x; }
long __builtin_unpredictable(long x) { return x; }
void __builtin_unreachable(void) {}
void __builtin_ia32_pause(void) { __builtin_ftl_asm(5); }
void* __builtin_thread_pointer(void) { return (void*)__builtin_ftl_asm(19); }
void __builtin_trap(void) { __builtin_ftl_asm(30); }
void* __builtin_assume_aligned(const void* p, unsigned long a, ...) { return (void*)p; }
void __builtin_prefetch(const void* p, ...) {}
__thread char* __ftl_alloca_base;
__thread long __ftl_alloca_top;
__thread long __ftl_alloca_cap;
long __ftl_alloca_mark(void) { return __ftl_alloca_top; }
void __ftl_alloca_release(long m) { __ftl_alloca_top = m; }
void* __ftl_alloca(unsigned long n, unsigned long align) {
  if (!__ftl_alloca_base) {
    long b = -1;
#if defined(__wasm__)
    long first = 8L << 20;
#else
    long first = 1L << 30;
#endif
    for (long cap = first; b < 0 && cap >= 1L << 20; cap = cap == 1L << 30 ? 8L << 20 : cap >> 1) {
      b = __builtin_syscall(__FTL_NR_mmap, 0, cap, 3, 34 | 0x4000, -1, 0);
      __ftl_alloca_cap = cap;
    }
    if (b < 0) __ftl_out_of_memory();
    __ftl_alloca_base = (char*)b;
  }
  long p = (__ftl_alloca_top + (long)align - 1) & -(long)align;
  if (n > (unsigned long)(__ftl_alloca_cap - p)) __builtin_trap();
  __ftl_alloca_top = p + (long)n;
  return __ftl_alloca_base + p;
}
unsigned long long __builtin_ia32_rdtsc(void) { return (unsigned long long)__builtin_ftl_asm(4); }
static int __ftl_atomic_locks[64 * 16];
void __ftl_atomic_lock(const volatile void* p) { __ftl_spin_lock(&__ftl_atomic_locks[((unsigned long)p >> 4 & 63) * 16]); }
void __ftl_atomic_unlock(const volatile void* p) { __ftl_spin_unlock(&__ftl_atomic_locks[((unsigned long)p >> 4 & 63) * 16]); }
//@cuda
_Bool __ftl_atomic_cas16(void* p, void* e, const void* d, int order) {
//@else
_Bool __ftl_atomic_cas16(void* p, void* e, const void* d) {
//@end-cuda
  if (!((unsigned long)p & 15)) return __builtin_ftl_asm(26, 0, p, e, d);
  __ftl_atomic_lock(p);
  _Bool ok = __builtin_memcmp(p, e, 16) == 0;
  if (ok) __builtin_memcpy(p, d, 16);
  else __builtin_memcpy(e, p, 16);
  __ftl_atomic_unlock(p);
  return ok;
}
//@cuda
void __ftl_atomic_load16(const void* p, void* r, int order) {
//@else
void __ftl_atomic_load16(const void* p, void* r) {
//@end-cuda
  unsigned long o[2] = {0, 0};
//@cuda
  while (!__ftl_atomic_cas16((void*)p, o, o, order)) {}
//@else
  while (!__ftl_atomic_cas16((void*)p, o, o)) {}
//@end-cuda
  __builtin_memcpy(r, o, 16);
}
//@cuda
void __ftl_atomic_rmw16(void* p, const void* v, void* r, int op, int order) {
//@else
void __ftl_atomic_rmw16(void* p, const void* v, void* r, int op) {
//@end-cuda
  unsigned long o[2] = {0, 0}, x[2], n[2];
  __builtin_memcpy(x, v, 16);
  do {
    switch (op) {
      case 0: n[0] = o[0] + x[0], n[1] = o[1] + x[1] + (n[0] < o[0]); break;
      case 1: n[0] = o[0] - x[0], n[1] = o[1] - x[1] - (o[0] < x[0]); break;
      case 2: n[0] = o[0] & x[0], n[1] = o[1] & x[1]; break;
      case 3: n[0] = o[0] | x[0], n[1] = o[1] | x[1]; break;
      case 4: n[0] = o[0] ^ x[0], n[1] = o[1] ^ x[1]; break;
      case 5: n[0] = ~(o[0] & x[0]), n[1] = ~(o[1] & x[1]); break;
      default: n[0] = x[0], n[1] = x[1]; break;
    }
//@cuda
  } while (!__ftl_atomic_cas16(p, o, n, order));
//@else
  } while (!__ftl_atomic_cas16(p, o, n));
//@end-cuda
  if (r) __builtin_memcpy(r, o, 16);
}
#if defined(__x86_64__)
void __builtin_ia32_sfence(void) { __builtin_ftl_asm(8); }
void __builtin_ia32_lfence(void) { __builtin_ftl_asm(7); }
#else
void __builtin_ia32_sfence(void) { __builtin_ftl_asm(6); }
void __builtin_ia32_lfence(void) { __builtin_ftl_asm(6); }
#endif
void __builtin_ia32_mfence(void) { __builtin_ftl_asm(6); }
int __builtin_ia32_rdrand16_step(unsigned short* p) { *p = (unsigned short)__ftl_getrandom32(); return 1; }
int __builtin_ia32_rdrand32_step(unsigned int* p) { *p = __ftl_getrandom32(); return 1; }
int __builtin_ia32_rdrand64_step(unsigned long long* p) { *p = (unsigned long long)__ftl_getrandom32() << 32 | __ftl_getrandom32(); return 1; }
int __builtin_ia32_rdseed_hi_step(unsigned short* p) { return __builtin_ia32_rdrand16_step(p); }
int __builtin_ia32_rdseed_si_step(unsigned int* p) { return __builtin_ia32_rdrand32_step(p); }
int __builtin_ia32_rdseed_di_step(unsigned long long* p) { return __builtin_ia32_rdrand64_step(p); }
unsigned int __builtin_addc(unsigned int a, unsigned int b, unsigned int ci, unsigned int* co) { unsigned int s = a + b, r = s + ci; *co = (s < a) | (r < s); return r; }
unsigned long __builtin_addcl(unsigned long a, unsigned long b, unsigned long ci, unsigned long* co) { unsigned long s = a + b, r = s + ci; *co = (s < a) | (r < s); return r; }
unsigned long long __builtin_addcll(unsigned long long a, unsigned long long b, unsigned long long ci, unsigned long long* co) { unsigned long long s = a + b, r = s + ci; *co = (s < a) | (r < s); return r; }
unsigned int __builtin_subc(unsigned int a, unsigned int b, unsigned int ci, unsigned int* co) { unsigned int d = a - b, r = d - ci; *co = (a < b) | (d < ci); return r; }
unsigned long __builtin_subcl(unsigned long a, unsigned long b, unsigned long ci, unsigned long* co) { unsigned long d = a - b, r = d - ci; *co = (a < b) | (d < ci); return r; }
unsigned long long __builtin_subcll(unsigned long long a, unsigned long long b, unsigned long long ci, unsigned long long* co) { unsigned long long d = a - b, r = d - ci; *co = (a < b) | (d < ci); return r; }
unsigned __int128 __builtin_bswap128(unsigned __int128 x) { return (unsigned __int128)__builtin_bswap64((unsigned long)x) << 64 | __builtin_bswap64((unsigned long)(x >> 64)); }
int __builtin_isinf_sign(double x) { return x == __builtin_huge_val() ? 1 : x == -__builtin_huge_val() ? -1 : 0; }
int __builtin_fpclassify(int nan, int inf, int normal, int subnormal, int zero, double x) {
  int k = fpclassify(x);
  return k == 0 ? nan : k == 1 ? inf : k == 2 ? zero : k == 3 ? subnormal : normal;
}
double __builtin_powi(double x, int n) {
  unsigned m = n < 0 ? 0u - (unsigned)n : (unsigned)n;
  double r = 1;
  for (; m; m >>= 1, x *= x)
    if (m & 1) r *= x;
  return n < 0 ? 1 / r : r;
}
float __builtin_powif(float x, int n) {
  unsigned m = n < 0 ? 0u - (unsigned)n : (unsigned)n;
  float r = 1;
  for (; m; m >>= 1, x *= x)
    if (m & 1) r *= x;
  return n < 0 ? 1 / r : r;
}
int __ftl_bitg(int ctz, unsigned long x, int bits, int fb) {
  if (!x) return fb;
  return ctz ? __builtin_ctzll(x) : __builtin_clzll(x) - (64 - bits);
}
int __ftl_ovf(int op, unsigned long a, int as, unsigned long b, int bs, void* res, int size, int rs) {
  int na = as && (long)a < 0, nb = bs && (long)b < 0;
  unsigned long ma = na ? 0UL - a : a, mb = nb ? 0UL - b : b, m;
  int neg, big = 0;
  if (op == 1) nb = !nb && mb != 0;
  if (op == 2) {
    neg = na != nb;
    m = ma * mb;
    big = ma != 0 && __builtin_ftl_mulhi_u64(ma, mb) != 0;
  } else if (na == nb) {
    neg = na;
    m = ma + mb;
    big = m < ma;
  } else if (ma >= mb) {
    neg = na;
    m = ma - mb;
  } else {
    neg = nb;
    m = mb - ma;
  }
  if (m == 0) neg = 0;
  unsigned long bits = neg ? 0UL - m : m;
  int ovf = big;
  int w = size * 8;
  if (rs) {
    unsigned long lim = 1UL << (w - 1);
    if (neg ? m > lim : m > lim - 1) ovf = 1;
  } else {
    if (neg) ovf = 1;
    else if (w < 64 && m >> w) ovf = 1;
  }
  if (size == 1) *(unsigned char*)res = (unsigned char)bits;
  else if (size == 2) *(unsigned short*)res = (unsigned short)bits;
  else if (size == 4) *(unsigned int*)res = (unsigned int)bits;
  else *(unsigned long*)res = bits;
  return ovf;
}
int __ftl_ovf128(int op, const void* pa, int as, const void* pb, int bs, void* res, int size, int rs) {
  unsigned __int128 a, b, ma, mb, m, lim;
  __builtin_memcpy(&a, pa, 16);
  __builtin_memcpy(&b, pb, 16);
  int na = as && (__int128)a < 0, nb = bs && (__int128)b < 0;
  ma = na ? 0 - a : a;
  mb = nb ? 0 - b : b;
  int neg, big = 0;
  if (op == 1) nb = !nb && mb != 0;
  if (op == 2) {
    neg = na != nb;
    unsigned long a1 = (unsigned long)(ma >> 64), b1 = (unsigned long)(mb >> 64);
    unsigned __int128 lo = (unsigned __int128)(unsigned long)ma * (unsigned long)mb;
    unsigned __int128 mid = (unsigned __int128)a1 * (unsigned long)mb + (unsigned __int128)b1 * (unsigned long)ma;
    big = (a1 && b1) || (mid >> 64) != 0;
    m = lo + (mid << 64);
    if (m < lo) big = 1;
  } else if (na == nb) {
    neg = na;
    m = ma + mb;
    big = m < ma;
  } else if (ma >= mb) {
    neg = na;
    m = ma - mb;
  } else {
    neg = nb;
    m = mb - ma;
  }
  if (m == 0) neg = 0;
  unsigned __int128 bits = neg ? 0 - m : m;
  int ovf = big, w = size * 8;
  if (rs) {
    lim = (unsigned __int128)1 << (w - 1);
    if (neg ? m > lim : m > lim - 1) ovf = 1;
  } else if (neg || (w < 128 && m >> w)) {
    ovf = 1;
  }
  __builtin_memcpy(res, &bits, (unsigned long)size);
  return ovf;
}
int __ftl_bi_bitg(int op, const unsigned long* a, int bits, int fb) {
  unsigned long lo = a[0], hi = a[1];
  if (op == 2) return __builtin_popcountll(lo) + __builtin_popcountll(hi);
  if (op == 3) return __builtin_popcountll(lo ^ hi) & 1;
  if (op == 5) {
    unsigned long sign = (unsigned long)((long)hi >> 63);
    lo ^= sign, hi ^= sign;
  }
  if (!(lo | hi)) return op == 5 ? bits - 1 : op == 4 ? 0 : fb;
  if (op == 1 || op == 4) return (lo ? __builtin_ctzll(lo) : 64 + __builtin_ctzll(hi)) + (op == 4);
  return (hi ? __builtin_clzll(hi) : 64 + __builtin_clzll(lo)) - (128 - bits) - (op == 5);
}
