// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

static void __ftl_dec_small(unsigned v, char* p, int n) {
  int i = n;
  while (v >= 100) {
    unsigned q = v / 100;
    memcpy(p + i - 2, __ftl_dig2 + (v - q * 100) * 2, 2);
    i -= 2;
    v = q;
  }
  if (v >= 10) memcpy(p, __ftl_dig2 + v * 2, 2);
  else p[0] = (char)('0' + v);
}
static void __ftl_dec8(unsigned x, char* p) {
  unsigned a = x / 10000, b = x - a * 10000;
  unsigned a1 = a / 100, b1 = b / 100;
  memcpy(p, __ftl_dig2 + a1 * 2, 2);
  memcpy(p + 2, __ftl_dig2 + (a - a1 * 100) * 2, 2);
  memcpy(p + 4, __ftl_dig2 + b1 * 2, 2);
  memcpy(p + 6, __ftl_dig2 + (b - b1 * 100) * 2, 2);
}
static unsigned long __ftl_dec8_word(unsigned long x) {
  x = x / 10000 | x % 10000 << 32;
  unsigned long y = x * 10486 >> 20 & 0x7F0000007F;
  x = y | (x - y * 100) << 16, y = x * 103 >> 10 & 0x000F000F000F000F;
  return y | (x - y * 10) << 8;
}
static int __ftl_ndig32(unsigned v) {
  int n = 1;
  while (n < 10 && v >= (unsigned)__ftl_p10x[n]) n++;
  return n;
}
int __ftl_u64_dec(unsigned long v, char* p) {
  if (v < 100000000UL) {
    int n = __ftl_ndig32((unsigned)v);
    __ftl_dec_small((unsigned)v, p, n);
    return n;
  }
  if (v < 10000000000000000UL) {
    unsigned long hi = v / 100000000UL;
    int n = __ftl_ndig32((unsigned)hi);
    __ftl_dec_small((unsigned)hi, p, n);
    __ftl_dec8((unsigned)(v - hi * 100000000UL), p + n);
    return n + 8;
  }
  unsigned long top = v / 10000000000000000UL, rest = v - top * 10000000000000000UL;
  unsigned long mid = rest / 100000000UL;
  int n = __ftl_ndig32((unsigned)top);
  __ftl_dec_small((unsigned)top, p, n);
  __ftl_dec8((unsigned)mid, p + n);
  __ftl_dec8((unsigned)(rest - mid * 100000000UL), p + n + 8);
  return n + 16;
}
int __ftl_u64_base(unsigned long v, int base, char* p) {
  if (base == 10) return __ftl_u64_dec(v, p);
  char buf[64];
  int i = 64;
  const char* digits = "0123456789abcdefghijklmnopqrstuvwxyz";
  for (; v >> 32; v /= (unsigned long)base) buf[--i] = digits[v % (unsigned long)base];
  for (unsigned w = (unsigned)v; w || i == 64; w /= (unsigned)base)
    buf[--i] = digits[w % (unsigned)base];
  memcpy(p, buf + i, 64 - i);
  return 64 - i;
}
static const unsigned char __ftl_dig36[256] = {
  99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99,
  99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 99, 99, 99, 99, 99, 99,
  99, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 99, 99, 99, 99, 99,
  99, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 99, 99, 99, 99, 99,
  99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99,
  99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99,
  99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99,
  99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99,
};
__attribute__((noinline)) static long __ftl_parse_u64_pow2(const char* f, const char* l, int sh, unsigned long* out, int* ovf) {
  const char* p = f;
  unsigned long v = 0;
  for (; p < l; p++) {
    unsigned d = __ftl_dig36[(unsigned char)*p];
    if (d >> sh) break;
    v = v << sh | d;
  }
  *ovf = 0;
  if ((p - f) * sh > 64) {
    const char* s = f;
    while (s < p && *s == '0') s++;
    *ovf = s < p && (p - s - 1) * sh + (32 - __builtin_clz(__ftl_dig36[(unsigned char)*s])) > 64;
  }
  *out = v;
  return p - f;
}
long __ftl_parse_u64(const char* f, const char* l, int base, unsigned long* out, int* ovf) {
  const char* p = f;
  unsigned long v = 0;
  *ovf = 0;
  if (base == 10) {
    while (l - p >= 8 && v < 100000000000UL) {
      unsigned long w;
      memcpy(&w, p, 8);
      unsigned long a = w - 0x3030303030303030UL;
      if (((a | (a + 0x7676767676767676UL)) & 0x8080808080808080UL) != 0) break;
      a = (a * 10 + (a >> 8)) & 0x00ff00ff00ff00ffUL;
      a = (a * 100 + (a >> 16)) & 0x0000ffff0000ffffUL;
      a = (a * 10000 + (a >> 32)) & 0xffffffffUL;
      v = v * 100000000UL + a;
      p += 8;
    }
    for (; p < l && p - f < 19; p++) {
      unsigned d = (unsigned)(unsigned char)*p - '0';
      if (d >= 10) break;
      v = v * 10 + d;
    }
  } else if ((base & (base - 1)) == 0) return __ftl_parse_u64_pow2(f, l, __builtin_ctz(base), out, ovf);
  for (; p < l; p++) {
    int d = __ftl_digit36((unsigned char)*p);
    if (d >= base) break;
    unsigned long lo = v * (unsigned long)base, nv = lo + (unsigned long)d;
    if (__builtin_ftl_mulhi_u64(v, (unsigned long)base) | (nv < lo)) *ovf = 1;
    v = nv;
  }
  *out = v;
  return p - f;
}
__attribute__((always_inline)) static const unsigned long* __ftl_shortest_pow10(int e) {
  static const unsigned long t[617][2] = {
//@shortest-powers
};
  return t[e];
}
static unsigned long __ftl_shortest_round_odd(const unsigned long* g, unsigned long cp) {
  unsigned long a0, a1 = __ftl_mul128(g[1], cp, &a0), b0, b1 = __ftl_mul128(g[0], cp, &b0);
  unsigned long w1 = b0 + a1, w2 = b1 + (w1 < a1);
  return w2 >> 1 | !(!(w2 & 1) && !w1 && a0 <= cp);
}
unsigned long __ftl_shortest(unsigned long ieeeM, int ieeeE, int mbits, int* exp10) {
  int bias = mbits == 52 ? 1075 : 150, q = (ieeeE ? ieeeE : 1) - bias, lop = !ieeeM && ieeeE > 1;
  unsigned long c = ieeeE ? ieeeM | 1UL << mbits : ieeeM;
  int k = (int)((q * 1262611L - (lop ? 524032 : 0)) >> 22);
  int h = q + (int)((-k * 435411L) >> 17) + 4;
  const unsigned long* g = __ftl_shortest_pow10(292 - k);
  unsigned long vx = __ftl_shortest_round_odd(g, 4 * c << h),
                vl = __ftl_shortest_round_odd(g, (4 * c - 2 + (unsigned long)lop) << h);
  unsigned long vr = __ftl_shortest_round_odd(g, (4 * c + 2) << h), s = vx >> 2, d;
  int in = !(c & 1);
  unsigned long d10 = s / 10, lo = 40 * d10, hi = lo + 40;
  int lin = (vl < lo) | (in & (vl == lo)), hin = (hi < vr) | (in & (hi == vr));
  if (lin | hin) {
    d = d10 + (unsigned long)(!lin | (hin & ((vx > lo + 20) | ((vx == lo + 20) & (int)(d10 & 1)))));
    k++;
    while (d % 100 == 0) d /= 100, k += 2;
    if (d % 10 == 0) d /= 10, k++;
  } else {
    lo = 4 * s, hi = lo + 4;
    lin = (vl < lo) | (in & (vl == lo)), hin = (hi < vr) | (in & (hi == vr));
    d = s + (unsigned long)(!lin | (hin & ((vx > lo + 2) | ((vx == lo + 2) & (int)(s & 1)))));
  }
  *exp10 = k;
  return d;
}
static int __ftl_shortest_fixed(int nd, int X, int f) {
  int e10 = X - nd + 1, ax = X < 0 ? -X : X;
  return f == 2 || (f == 3 ? X >= -4 && X < 6
                           : f != 1 && (e10 >= 0 ? nd + e10 : X >= 0 ? nd + 1 : nd + 1 - X)
                                           <= nd + (nd > 1) + (ax >= 100 ? 5 : 4));
}
static int __ftl_shortest_out(char* p, char* ds, int nd, int X, int fmt, int big, unsigned long m, int e2, int ld) {
  int fixed = __ftl_shortest_fixed(nd, X, fmt & 255);
  if (fixed && X >= nd && big) {
    ds = __ftl_dg;
    unsigned int* b = __ftl_big;
    if (__builtin_ftl_x87_ld_used() && ld) ds = __ftl_ldg, b = __ftl_lbig;
    __ftl_dec_expand(b, ds, &nd, m, e2);
    X = nd - 1;
  }
  return __ftl_layout(p, ds, nd, X, !fixed, fixed ? (nd - 1 - X > 0 ? nd - 1 - X : 0) : nd - 1, fmt >> 8, 0);
}
double __ftl_strtod_word(unsigned long m, int e, int fl);
__attribute__((always_inline)) static int __ftl_shortest_text(double d, int fmt, int isf, char* p) {
  unsigned long bits = *(unsigned long*)&d, man = bits & 4503599627370495UL;
  int n = (int)(bits >> 63), ex = (int)(bits >> 52 & 2047), nd, X = 0;
  p[0] = '-';
  if (ex == 2047) {
    memcpy(p + n, man ? "nan" : "inf", 3);
    return n + 3;
  }
  double a = __builtin_fabs(d);
  char ds[24] = "0";
  if (a == 0) nd = 1;
  else {
    unsigned long rm = man;
    int re = ex, mb = 52;
    if (isf) {
      float f = (float)a;
      unsigned fb;
      memcpy(&fb, &f, 4);
      rm = fb & 0x7fffff, re = (int)(fb >> 23), mb = 23;
    }
    unsigned long v = __ftl_shortest(rm, re, mb, &X), top = v / 10000000000000000UL, w[5] = {0};
    v -= top * 10000000000000000UL;
    w[0] = top << 56, w[1] = __ftl_dec8_word(v / 100000000), w[2] = __ftl_dec8_word(v % 100000000);
    int lead = top ? 7 : w[1] ? 8 + __builtin_ctzl(w[1]) / 8 : 16 + __builtin_ctzl(w[2]) / 8;
    for (int i = 0; i < 3; i++) w[i] |= 0x3030303030303030UL;
    const char* s = (const char*)w + lead;
    nd = 24 - lead, X += nd - 1;
    if (!fmt && X >= 0 && X < nd - 1) {
      memcpy(p + n, s, 16), memcpy(p + n + X + 2, s + X + 1, 16);
      p[n + X + 1] = '.';
      return n + nd + 1;
    }
    memcpy(ds, s, 17);
  }
  return n + __ftl_shortest_out(p + n, ds, nd, X, fmt, a >= (isf ? 16777216.0 : 9007199254740992.0),
                             ex ? man | 4503599627370496UL : man, (ex ? ex : 1) - 1075, 0);
}
int __ftl_shortest_f64(double d, int fmt, char* p) { return __ftl_shortest_text(d, fmt, 0, p); }
int __ftl_shortest_f32(double d, int fmt, char* p) { return __ftl_shortest_text(d, fmt, 1, p); }
struct __ftl_ld __ftl_x87_strtold(const char* s, char** end);
static int __ftl_ld_shortest(unsigned long m, int e2, int pow2, char* ds, int* X) {
  unsigned long hl[2], half;
  int K = __ftl_ld_scale(m, e2, hl, &half);
  for (int j = 19;; j--) {
    unsigned long T = __ftl_p10x[j], q = hl[1] / T, r = hl[1] - q * T;
    int up = r > T / 2;
    unsigned long d = up ? T - r : r, lim = pow2 && !up ? half / 2 : half;
    if (d - (lim - 32) <= 64) return 0;
    if (d > lim) {
      if (!pow2 || up) continue;
      d = T - r;
      if (d - (half - 32) <= 64) return 0;
      if (d > half) continue;
      up = 1;
    } else if (r - (T / 2 - 16) <= 32 || (r - T / 2 < T / 10 && (r + 16) % 10000000000000UL <= 32)) return 0;
    q += (unsigned long)up;
    if (q == __ftl_p10x[19 - j]) q = 0, hl[0]++;
    int n = __ftl_u64_dec(hl[0], ds);
    for (int k = 19 - j; k-- > 0; q /= 10) ds[n + k] = (char)('0' + q % 10);
    n += 19 - j;
    *X = n - 1 + j - K;
    while (n > 1 && ds[n - 1] == '0') n--;
    return n;
  }
}
static int __ftl_ld_shortest_sub(unsigned long m, int e2, char* ds, int* X) {
  unsigned long hl[2], unused;
  char dg[40];
  int z = __builtin_clzl(m), K = __ftl_ld_scale(m << z, e2 - z, hl, &unused);
  int n = __ftl_u64_dec(hl[0], dg) + 19, j = 17;
  for (unsigned long v = hl[1], k = 19; k-- > 0; v /= 10) dg[n - 19 + (int)k] = (char)('0' + v % 10);
  unsigned __int128 half = ((unsigned __int128)hl[0] * 10000000000000000000UL + hl[1]) / (2 * m), d;
  unsigned __int128 T = 10000000000000000UL, r = hl[1] % 10000000000000000UL;
  for (; j < n; j++, T *= 10) {
    unsigned __int128 s = r + T * (unsigned long)(dg[n - j] - '0');
    d = s > T * 10 - s ? T * 10 - s : s;
    if (d + 32 - half <= 64) return 0;
    if (d > half) break;
    r = s;
  }
  if (r + 32 - T / 2 <= 64) return 0;
  int keep = n - j + 1;
  *X = n - 1 - K;
  if (__ftl_dec_round(dg, &n, keep, 0)) dg[0] = '1', n = 1, ++*X;
  while (n > 1 && dg[n - 1] == '0') n--;
  memcpy(ds, dg, 24);
  return n;
}
int __ftl_shortest_ld(const void* lv, int fmt, char* p) {
  if (__builtin_ftl_x87_ld_used()) {
    const struct __ftl_ld* v = (const struct __ftl_ld*)lv;
    int n = (int)(v->se >> 15 & 1), ex = (int)(v->se & 0x7fff), e2 = (ex ? ex : 1) - 16446, nd = 1, X;
    if (n) p[0] = '-';
    if (ex == 0x7fff) {
      memcpy(p + n, v->m << 1 ? "nan" : "inf", 3);
      return n + 3;
    }
    char t[48], ds[24] = "0", *g;
    if (ex && v->m >> 63 && (nd = __ftl_ld_shortest(v->m, e2, v->m == 1UL << 63 && ex > 1, ds, &X)))
      return n + __ftl_shortest_out(p + n, ds, nd, X, fmt, ex >= 16383 + 64, v->m, e2, 1);
    if (!ex && v->m && !(v->m >> 63) && (nd = __ftl_ld_shortest_sub(v->m, e2, ds, &X)))
      return n + __ftl_shortest_out(p + n, ds, nd, X, fmt, 0, v->m, e2, 1);
    nd = 1;
    int ng = __ftl_gen(0, v->m, e2, 0, __FTL_LD_PREC, 1, &X, &g), X0 = X;
    int e2r = e2 - 2, q = e2r >= 0 ? ((e2r * 78913) >> 18) - (e2r > 3) : (int)(((long)-e2r * 732923) >> 20) - (-e2r > 1);
    int j0 = X0 - (e2r >= 0 ? q : q + e2r) + 1;
    int ties = e2r >= 0 ? q >= 1 && q <= 55 && X0 < ng && (g[X0] == '0' || g[X0] == '5') : q < 127;
    for (int k = 1; ng && k <= 21; k++) {
      int c = k < ng ? g[k] : '0', up = c > '5', i;
      nd = k, X = X0;
      for (i = 0; i < k; i++) ds[i] = i < ng ? g[i] : '0';
      if (c == '5') {
        up = !ties || (ds[k - 1] - '0') & 1;
        for (i = k + 1; i < ng && !up; i++) up = g[i] != '0' && i != j0;
      }
      for (i = k - 1; up && i >= 0 && ds[i] == '9'; i--) ds[i] = '0';
      if (up && i < 0) ds[0] = '1', X++;
      else if (up) ds[i]++;
      t[__ftl_layout(t, ds, nd, X, 1, nd - 1, 0, 0)] = 0;
      struct __ftl_ld r = __ftl_x87_strtold(t, 0);
      if (r.m == v->m && (int)(r.se & 0x7fff) == ex) break;
    }
    while (nd > 1 && ds[nd - 1] == '0') nd--;
    return n + __ftl_shortest_out(p + n, ds, nd, X, fmt, v->m && ex >= 16383 + 64, v->m, e2, 1);
  }
  return __ftl_shortest_f64(*(const double*)lv, fmt, p);
}
__attribute__((always_inline)) static const unsigned long* __ftl_dec_to_bin_pow5(int q) {
  static const unsigned long t[651][2] = {
//@parse-powers
};
  return t[q];
}
struct __ftl_dec_to_bin_big { int n; unsigned v[48]; };
static void __ftl_dec_to_bin_set(struct __ftl_dec_to_bin_big* a, unsigned long x) {
  a->v[0] = (unsigned)x, a->v[1] = (unsigned)(x >> 32), a->n = a->v[1] ? 2 : 1;
}
static void __ftl_dec_to_bin_mulw(struct __ftl_dec_to_bin_big* a, unsigned m) {
  unsigned long c = 0;
  for (int i = 0; i < a->n; i++) c += (unsigned long)a->v[i] * m, a->v[i] = (unsigned)c, c >>= 32;
  if (c) a->v[a->n++] = (unsigned)c;
}
static void __ftl_dec_to_bin_mul5(struct __ftl_dec_to_bin_big* a, int n) {
  for (; n >= 13; n -= 13) __ftl_dec_to_bin_mulw(a, 1220703125u);
  unsigned m = 1;
  while (n-- > 0) m *= 5;
  __ftl_dec_to_bin_mulw(a, m);
}
static void __ftl_dec_to_bin_shl(struct __ftl_dec_to_bin_big* a, int s) {
  int w = s >> 5, r = s & 31;
  a->v[a->n] = 0;
  for (int i = a->n; i >= 0; i--) {
    unsigned x = a->v[i] << r;
    if (r && i) x |= a->v[i - 1] >> (32 - r);
    a->v[i + w] = x;
  }
  for (int i = 0; i < w; i++) a->v[i] = 0;
  a->n += w + 1;
  while (a->n > 1 && !a->v[a->n - 1]) a->n--;
}
__attribute__((noinline, cold)) static int __ftl_dec_to_bin_exact(unsigned long w, int q, unsigned long h, int g) {
  struct __ftl_dec_to_bin_big a, b;
  __ftl_dec_to_bin_set(&a, w), __ftl_dec_to_bin_set(&b, 2 * h + 1);
  if (q >= 0) __ftl_dec_to_bin_mul5(&a, q);
  else __ftl_dec_to_bin_mul5(&b, -q);
  if (q >= g) __ftl_dec_to_bin_shl(&a, q - g);
  else __ftl_dec_to_bin_shl(&b, g - q);
  if (a.n != b.n) return a.n < b.n ? -1 : 1;
  for (int i = a.n - 1; i >= 0; i--)
    if (a.v[i] != b.v[i]) return a.v[i] < b.v[i] ? -1 : 1;
  return 0;
}
__attribute__((noinline)) static unsigned long __ftl_dec_to_bin_full(unsigned long w, int q) {
  unsigned long bits;
  if (q < -342) bits = 0;
  else if (q > 308) bits = 0x7ff0000000000000UL;
  else {
    const unsigned long* f = __ftl_dec_to_bin_pow5(q + 342);
    int lz = __builtin_clzl(w);
    unsigned long W = w << lz, p1, p2 = __ftl_mul128(W, f[0], &p1), p0;
    int S = ((q * 152170) >> 16) - 127 + q - lz;
    int b = 190 + (int)(p2 >> 63) - 52;
    if (b < -1074 - S) b = -1074 - S;
    if (b > 192) bits = 0;
    else {
      int c = b - 128, up;
      unsigned long hb = 1UL << (c - 1), fh = c == 64 ? p2 : p2 & ((hb << 1) - 1), m = c == 64 ? 0 : p2 >> c;
      if (fh <= hb - 3) up = 0;
      else if (fh > hb) up = 1;
      else {
        unsigned long h1 = __ftl_mul128(W, f[1], &p0);
        p1 += h1, fh += p1 < h1;
        if (fh > hb || (fh == hb && (p1 | p0))) up = 1;
        else if ((unsigned)q <= 55) up = fh == hb && (m & 1);
        else if (fh < hb - 1 || (fh == hb - 1 && p1 != ~0UL)) up = 0;
        else {
          int s = __ftl_dec_to_bin_exact(w, q, m, b + S - 1);
          up = s > 0 || (s == 0 && (m & 1));
        }
      }
      m += up;
      if (m >> 53) m >>= 1, b++;
      if (m >> 52) {
        int be = b + S + 52 + 1023;
        bits = be >= 2047 ? 0x7ff0000000000000UL : (unsigned long)be << 52 | (m & 0xfffffffffffffUL);
      } else bits = m;
    }
  }
  return bits;
}
static int __ftl_dec_to_bin(unsigned long w, int q, double* out) {
  unsigned long bits;
  if ((unsigned)(q + 342) <= 650) {
    int lz = __builtin_clzl(w);
    unsigned long p1, p2 = __ftl_mul128(w << lz, __ftl_dec_to_bin_pow5(q + 342)[0], &p1);
    int hi = (int)(p2 >> 63), c = 10 + hi, E = ((q * 152170) >> 16) + 63 + hi + q - lz;
    unsigned long fh = p2 & ((1UL << c) - 1), hb = 1UL << (c - 1);
    if ((unsigned)(E + 1022) < 2046 && ((fh <= hb - 3) | (fh > hb))) {
      bits = ((unsigned long)(E + 1022) << 52) + (p2 >> c) + (fh > hb);
      goto done;
    }
  }
  bits = __ftl_dec_to_bin_full(w, q);
done:
  memcpy(out, &bits, 8);
  return bits >= 0x3810000000000000UL && bits < 0x47e0000000000000UL && (bits & 0x1fffffffUL) != 0x10000000UL;
}
static const char* __ftl_dec_exp(const char* q, const char* l, int* x) {
  if (q == l || (*q | 32) != 'e') return q;
  const char* r = q + 1;
  int en = r < l && *r == '-';
  if (r < l && (*r == '-' || *r == '+')) r++;
  if (r == l || (unsigned)(*r - '0') >= 10) return q;
  for (; r < l && (unsigned)(*r - '0') < 10; r++) if (*x < 100000000) *x = *x * 10 + (*r - '0');
  if (en) *x = -*x;
  return r;
}
__attribute__((always_inline)) static const char* __ftl_dec_scan_in(const char* p, const char* l, unsigned long* mp, int* f,
                                                                    const char** t) {
  const char* q = p;
  unsigned long m = 0;
  int e = 0, digits = 0, trunc = 0;
  for (; q < l && (unsigned)(*q - '0') < 10; q++) {
    if (digits < 19) { m = m * 10 + (unsigned long)(*q - '0'); if (m) digits++; }
    else { e++; if (*q != '0') trunc = 1; }
  }
  long ni = q - p;
  if (q < l && *q == '.')
    for (q++; q < l && (unsigned)(*q - '0') < 10; q++) {
      if (digits < 19) { m = m * 10 + (unsigned long)(*q - '0'); if (m) digits++; e--; }
      else if (*q != '0') trunc = 1;
    }
  if (!ni && q - p < 2) return 0;
  t[0] = p, t[1] = q;
  int x = 0;
  q = __ftl_dec_exp(q, l, &x);
  *mp = m, f[0] = e + x, f[1] = x, f[3] = trunc;
  return q;
}
unsigned long __ftl_nan_raw(const char* s, const char* e) {
  unsigned long m = 0, base = 10;
  const char* q = s;
  if (q < e && *q == '0') base = e - q > 2 && (q[1] | 32) == 'x' ? (q += 2, 16) : 8;
  int ovf = 0;
  for (int d; q < e && (d = __ftl_digit36((unsigned char)*q)) < (int)base; q++) {
    ovf |= m > (~0UL - (unsigned long)d) / base;
    m = m * base + (unsigned long)d;
  }
  return q != e || s == e ? 0 : ovf ? ~0UL : m;
}
__attribute__((noinline, cold)) double __ftl_nan_payload(const char* s, const char* e, int neg, int fl) {
  unsigned long m = __ftl_nan_raw(s, e);
  m = fl & 1 ? (m & 0x7fffff) << 29 : m & 0xfffffffffffffUL;
  unsigned long b = 0x7ff8000000000000UL | (unsigned long)neg << 63 | m;
  double v;
  memcpy(&v, &b, 8);
  return v;
}
double __ftl_nan_tag(const char* s, int fl) {
  const char* e = s;
  while ((unsigned)((*e | 32) - 'a') < 26 || (unsigned)(*e - '0') < 10 || *e == '_') e++;
  return __ftl_nan_payload(s, *e ? s : e, 0, fl);
}
const char* __ftl_dec_special(const char* p, const char* l, int neg, int fl, double* v) {
  if (l - p >= 3 && (p[0] | 32) == 'i' && (p[1] | 32) == 'n' && (p[2] | 32) == 'f') {
    *v = neg ? -1.0 / 0.0 : 1.0 / 0.0;
    return p + (l - p >= 8 && strncasecmp(p + 3, "inity", 5) == 0 ? 8 : 3);
  }
  if (l - p >= 3 && (p[0] | 32) == 'n' && (p[1] | 32) == 'a' && (p[2] | 32) == 'n') {
    *v = __ftl_nan_payload(p, p, neg, fl);
    const char* q = p + 3;
    if (q < l && *q == '(') {
      for (q++; q < l && ((unsigned)((*q | 32) - 'a') < 26 || (unsigned)(*q - '0') < 10 || *q == '_'); q++) {}
      if (q < l && *q == ')') return *v = __ftl_nan_payload(p + 4, fl & 4 ? p + 4 : q, neg, fl), q + 1;
    }
    return p + 3;
  }
  return 0;
}
__attribute__((always_inline)) static double __ftl_dec_value(unsigned long m, const int* f, const char** t, int neg, int fl) {
  int e = f[0], f1 = fl & 1, trunc = f[3];
  double v = 0, w;
  if (m) {
    int ok = __ftl_dec_to_bin(m, e, &v) || !f1;
    if (trunc) __ftl_dec_to_bin(m + 1, e, &w);
    if ((trunc && w != v) || !ok)
      v = !trunc && e >= -27 && e <= 27 ? __ftl_strtod_word(m, e, f1) : __ftl_strtod_far(m, e, t[0], t[1], f[1], f1);
  }
  if (!(fl & 2) && m != 0 && (f1 ? v > 3.4028234663852886e38 || v < 1.1754943508222875e-38 : isinf(v) || v < 2.2250738585072014e-308))
    errno = 34;
  return neg ? -v : v;
}
__attribute__((noinline)) static const char* __ftl_dec_parse_any(const char* p, const char* l, int neg, int fl, double* v) {
  unsigned long m;
  int f[4];
  const char* t[2];
  const char* q = __ftl_dec_scan_in(p, l, &m, f, t);
  if (q) *v = __ftl_dec_value(m, f, t, neg, fl);
  return q;
}
__attribute__((noinline)) const char* __ftl_dec_parse(const char* p, const char* l, int neg, int fl, double* v) {
  const char* q = p;
  unsigned long m = 0;
  unsigned d;
  while (q < l && (d = (unsigned)(*q - '0')) < 10) m = m * 10 + d, q++;
  long n = q - p;
  int e = 0;
  if (q < l && *q == '.') {
    const char* fs = ++q;
    while (q < l && (d = (unsigned)(*q - '0')) < 10) m = m * 10 + d, q++;
    e = (int)(fs - q);
    n -= e;
  }
  if (!n) return 0;
  if (n > 19) return __ftl_dec_parse_any(p, l, neg, fl, v);
  int x = 0;
  q = __ftl_dec_exp(q, l, &x);
  e += x;
  double r;
  if (m <= (1UL << 53) && e >= -22 && e <= 22) {
    double sm = neg ? -(double)(long)m : (double)(long)m;
    r = e >= 0 ? sm * __ftl_p10[e] : sm / __ftl_p10[-e];
    if (!(fl & 1)) return *v = r, q;
    unsigned long rb;
    memcpy(&rb, &r, 8);
    if ((rb & 0x1fffffffUL) != 0x10000000UL) return *v = r, q;
  } else if (m) {
    if ((__ftl_dec_to_bin(m, e, &r) || !(fl & 1)) && r >= 2.2250738585072014e-308 && r - r == 0)
      return *v = neg ? -r : r, q;
  }
  return __ftl_dec_parse_any(p, l, neg, fl, v);
}
long __ftl_parse_double(const char* f, const char* l, int fl, double* out) {
  int neg = f < l && *f == '-';
  const char* q = __ftl_dec_parse(f + neg, l, neg, fl | 2, out);
  if (!q) {
    q = __ftl_dec_special(f + neg, l, neg, fl | 4, out);
    return q ? q - f : 0;
  }
  if (fl) *out = (float)*out;
  int range = *out - *out != 0;
  if (*out == 0)
    for (const char* p = f + neg; p < q && (*p | 32) != 'e'; p++) range |= (unsigned)(*p - '1') < 9;
  return range ? f - q : q - f;
}
int __ftl_u64_dec_fast(unsigned long v, char* p) {
  if (v >= 100000000UL) return __ftl_u64_dec(v, p);
  unsigned x = (unsigned)v;
  const unsigned long frac = (1UL << 57) - 1;
  unsigned long y = x * 144115188076UL, w = 0;
  for (int i = 0; i < 64; i += 16, y = (y & frac) * 100) {
    unsigned short dd;
    memcpy(&dd, __ftl_dig2 + (y >> 57) * 2, 2);
    w |= (unsigned long)dd << i;
  }
  int zeros = __builtin_ctzl((w ^ 0x3030303030303030UL) | 1UL << 56) & 56;
  w >>= zeros;
  int n = 8 - zeros / 8;
  if (n >= 4) {
    unsigned lo = (unsigned)w, hi = (unsigned)(w >> (8 * n - 32));
    memcpy(p, &lo, 4);
    memcpy(p + n - 4, &hi, 4);
  } else if (n >= 2) {
    unsigned short lo = (unsigned short)w, hi = (unsigned short)(w >> (8 * n - 16));
    memcpy(p, &lo, 2);
    memcpy(p + n - 2, &hi, 2);
  } else {
    *p = (char)w;
  }
  return n;
}
