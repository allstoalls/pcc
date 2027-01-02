// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

struct __ftl_f128 __ftl_f128_bits(unsigned long lo, unsigned long hi);
struct __ftl_f128 __ftl_f128_pack(int sign, long exp, unsigned long hi, unsigned long lo, int sticky);
int fegetround(void);

static unsigned long __ftl_ft_muladd(unsigned long* a, int n, unsigned long m, unsigned long c) {
  for (int i = 0; i < n; i++) {
    unsigned long hi = __builtin_ftl_mulhi_u64(a[i], m), lo = a[i] * m + c;
    c = hi + (lo < c);
    a[i] = lo;
  }
  return c;
}
static int __ftl_ft_grow(unsigned long* a, int n, unsigned long m, unsigned long c) {
  c = __ftl_ft_muladd(a, n, m, c);
  if (c) a[n++] = c;
  return n;
}
static int __ftl_ft_pow5(unsigned long* a, int n, long k) {
  for (; k >= 27; k -= 27) n = __ftl_ft_grow(a, n, 7450580596923828125UL, 0);
  unsigned long m = 1;
  while (k-- > 0) m *= 5;
  return __ftl_ft_grow(a, n, m, 0);
}
static unsigned long __ftl_ft_div19(unsigned long* a, int n) {
  const unsigned long d = 10000000000000000000UL, v = 15581492618384294730UL;
  unsigned long r = 0;
  while (n-- > 0) {
    unsigned long u0 = a[n], q0 = v * r + u0, q1 = __builtin_ftl_mulhi_u64(v, r) + r + (q0 < u0) + 1;
    r = u0 - q1 * d;
    if (r > q0) q1--, r += d;
    if (r >= d) q1++, r -= d;
    a[n] = q1;
  }
  return r;
}
int __ftl_u128_dec(unsigned long lo, unsigned long hi, char* p) {
  if (!hi) return __ftl_u64_dec(lo, p);
  unsigned long a[2] = {lo, hi}, tail[2];
  int blocks = 0;
  while (a[1]) tail[blocks++] = __ftl_ft_div19(a, 2);
  int n = __ftl_u64_dec(a[0], p);
  while (blocks) {
    int k = __ftl_u64_dec(tail[--blocks], p + n);
    if (k < 19) {
      memmove(p + n + 19 - k, p + n, k);
      memset(p + n, '0', 19 - k);
    }
    n += 19;
  }
  return n;
}
static long __ftl_ft_norm(unsigned long* a, int n, int len) {
  int s = __builtin_clzl(a[n - 1]), pad = len - n;
  for (int i = n - 1; i >= 0; i--) a[i + pad] = a[i] << s | (s && i ? a[i - 1] >> (64 - s) : 0);
  for (int i = 0; i < pad; i++) a[i] = 0;
  return s + 64L * pad;
}
static int __ftl_ft_any(const unsigned long* a, int n) {
  while (n > 0 && !a[n - 1]) n--;
  return n > 0;
}

static int __ftl_ft_at(const char* p, const char* l) { return l && p >= l ? 0 : (unsigned char)*p; }
static int __ftl_ft_digit(int c) {
  if (c >= '0' && c <= '9') return c - '0';
  c |= 32;
  return c >= 'a' && c <= 'f' ? c - 'a' + 10 : 99;
}
static int __ftl_ft_word(const char* p, const char* l, const char* w) {
  int n = 0;
  while (w[n] && (__ftl_ft_at(p + n, l) | 32) == w[n]) n++;
  return n;
}
static struct __ftl_f128 __ftl_ft_scale10(int neg, unsigned long* num, int n, long e) {
  unsigned long den[640], hi = 0, lo = 0;
  if (e >= 0) {
    n = __ftl_ft_pow5(num, n, e);
    int len = n < 2 ? 2 : n;
    e += 64L * (len - 2) - __ftl_ft_norm(num, n, len);
    return __ftl_f128_pack(neg, e, num[len - 1], num[len - 2], __ftl_ft_any(num, len - 2));
  }
  den[0] = 1;
  int dn = __ftl_ft_pow5(den, 1, -e), len = n > dn ? n : dn;
  e += __ftl_ft_norm(den, dn, len) - __ftl_ft_norm(num, n, len) - 127;
  unsigned long carry = 0;
  for (int bit = 0; bit < 128; bit++) {
    int i = len - 1;
    while (i > 0 && num[i] == den[i]) i--;
    unsigned long ge = carry || num[i] >= den[i], borrow = 0;
    hi = hi << 1 | lo >> 63, lo = lo << 1 | ge;
    for (i = 0; ge && i < len; i++) {
      unsigned long x = num[i] - den[i], y = x - borrow;
      borrow = (num[i] < den[i]) | (x < borrow);
      num[i] = y;
    }
    carry = 0;
    for (i = 0; i < len; i++) {
      unsigned long x = num[i];
      num[i] = x << 1 | carry;
      carry = x >> 63;
    }
  }
  return __ftl_f128_pack(neg, e, hi, lo, carry || __ftl_ft_any(num, len));
}
static struct __ftl_f128 __ftl_ft_number(const char* p, const char* l, int base, int neg, const char** end) {
  int max = base == 10 ? 11564 : 31, chunk = base == 10 ? 19 : 15, n = 0, nd = 0, dot = 0, any = 0, sticky = 0;
  unsigned long num[640], w = 0, pw = 1;
  long e = 0, x = 0;
  const char* start = p;
  for (;; p++) {
    int c = __ftl_ft_at(p, l), v = __ftl_ft_digit(c);
    if (c == '.' && !dot) { dot = 1; continue; }
    if (v >= base) break;
    any = 1;
    if (nd == max) {
      sticky |= v;
      e += !dot;
      continue;
    }
    e -= dot;
    if (!nd && !v) continue;
    w = w * (unsigned long)base + (unsigned long)v, pw *= (unsigned long)base;
    if (++nd % chunk == 0) n = __ftl_ft_grow(num, n, pw, w), w = 0, pw = 1;
  }
  *end = any ? p : start;
  if (any && (__ftl_ft_at(p, l) | 32) == (base == 10 ? 'e' : 'p')) {
    int sg = __ftl_ft_at(++p, l), c;
    if (sg == '+' || sg == '-') p++;
    for (; (c = __ftl_ft_at(p, l)) >= '0' && c <= '9'; *end = ++p)
      if (x < 1000000000000000L) x = x * 10 + (c - '0');
    if (sg == '-') x = -x;
  }
  if (!nd) return __ftl_f128_pack(any && neg, 0, 0, 0, 0);
  if (pw > 1) n = __ftl_ft_grow(num, n, pw, w);
  if (base == 16) return __ftl_f128_pack(neg, 4 * e + x, n > 1 ? num[1] : 0, num[0], sticky);
  e += x;
  if (e + nd > 4940 || e + nd < -4970) return __ftl_f128_pack(neg, e + nd > 0 ? 20000 : -20000, 0, 1, 0);
  if (sticky) n = __ftl_ft_grow(num, n, 10, 1), e--;
  return __ftl_ft_scale10(neg, num, n, e);
}
static unsigned long __ftl_ft_payload(const char* p, const char* e) {
  unsigned long m = 0, base = 10;
  int ovf = 0;
  if (p < e && *p == '0') {
    base = 8;
    if (e - p > 2 && (p[1] | 32) == 'x') base = 16, p += 2;
  }
  for (; p < e; p++) {
    unsigned long d = (unsigned long)__ftl_ft_digit((unsigned char)*p);
    if (d >= base) return 0;
    ovf |= m > (~0UL - d) / base;
    m = m * base + d;
  }
  return ovf ? ~0UL : m;
}
struct __ftl_f128 __ftl_f128_from_text(const char* s, unsigned long n, const char** end) {
  const char *l = n == ~0UL ? 0 : s + n, *p = s, *q;
  int c, k;
  while ((c = __ftl_ft_at(p, l)) == ' ' || (c >= '\t' && c <= '\r')) p++;
  int neg = c == '-';
  if (neg || c == '+') p++;
  unsigned long top = (unsigned long)neg << 63 | 0x7fffUL << 48;
  if ((k = __ftl_ft_word(p, l, "infinity")) >= 3) {
    if (end) *end = p + (k == 8 ? 8 : 3);
    return __ftl_f128_bits(0, top);
  }
  if (__ftl_ft_word(p, l, "nan") == 3) {
    unsigned long payload = 0;
    p += 3;
    if (__ftl_ft_at(p, l) == '(') {
      q = p + 1;
      while ((c = __ftl_ft_at(q, l)) == '_' || (c >= '0' && c <= '9') || ((c | 32) >= 'a' && (c | 32) <= 'z')) q++;
      if (c == ')') payload = __ftl_ft_payload(p + 1, q), p = q + 1;
    }
    if (end) *end = p;
    return __ftl_f128_bits(payload, top | 1UL << 47);
  }
  int hex = __ftl_ft_word(p, l, "0x") == 2;
  hex = hex && __ftl_ft_digit(__ftl_ft_at(p + 2 + (__ftl_ft_at(p + 2, l) == '.'), l)) < 16;
  if (hex) p += 2;
  struct __ftl_f128 r = __ftl_ft_number(p, l, hex ? 16 : 10, neg, &q);
  if (end) *end = q == p ? s : q;
  return r;
}

static int __ftl_ft_gen(char* ds, unsigned long hi, unsigned long lo, long e2, int fixed, long want, int* X) {
  unsigned long a[264], c[264];
  int s = (int)(e2 & 63), q = (int)(e2 >> 6), nf = q < 0 ? -q : 0, top = nf + (q < 0 ? 3 : q + 3), z = q + nf, nc = 0;
  for (int i = 0; i < top; i++) a[i] = 0;
  a[z] = lo << s;
  a[z + 1] = hi << s | (s ? lo >> (64 - s) : 0);
  a[z + 2] = s ? hi >> (64 - s) : 0;
  for (;;) {
    while (top > nf && !a[top - 1]) top--;
    if (top <= nf) break;
    c[nc++] = __ftl_ft_div19(a + nf, top - nf);
  }
  int nd = 0;
  for (int pos = 19 * nc - 1;; pos -= 19) {
    while (z < nf && !a[z]) z++;
    if (nd > want) {
      int rest = z < nf;
      while (nc) rest |= c[--nc] != 0;
      if (rest) ds[nd++] = '1';
      return nd;
    }
    if (!nc && z >= nf) return nd;
    unsigned long v = nc ? c[--nc] : __ftl_ft_muladd(a + z, nf - z, 10000000000000000000UL, 0);
    if (!nd && !v) continue;
    int k = 19;
    if (!nd) {
      for (unsigned long t = v; k > 0 && t < 1000000000000000000UL; t *= 10) k--;
      *X = pos - 19 + k;
      if (fixed) want += *X + 1;
    }
    for (int i = k; i-- > 0; v /= 10) ds[nd + i] = (char)('0' + v % 10);
    nd += k;
  }
}
static int __ftl_ft_round(char* ds, int nd, long want, int dir, int* X) {
  if (want >= nd) return nd;
  int n = want < 0 ? 0 : (int)want, i = n + 1;
  while (i < nd && ds[i] == '0') i++;
  int up = dir == 1 && (ds[n] != '0' || i < nd);
  if (!dir) up = want >= 0 && (ds[n] > '5' || (ds[n] == '5' && (i < nd || (n && (ds[n - 1] & 1)))));
  if (!up) return n;
  while (n && ds[n - 1] == '9') n--;
  if (n) return ds[n - 1]++, n;
  ds[0] = '1';
  *X += want < 0 ? 1 - (int)want : 1;
  return 1;
}

struct __ftl_ft_out { char* p; unsigned long cap, n; };
static void __ftl_ft_put(struct __ftl_ft_out* o, const char* s, long n) {
  if (n <= 0) return;
  for (unsigned long i = o->n, e = i + (unsigned long)n; i < e && i < o->cap; i++) o->p[i] = s ? *s++ : '0';
  o->n += (unsigned long)n;
}
static void __ftl_ft_put_exp(struct __ftl_ft_out* o, char mark, int x, int mindig) {
  char b[8];
  int i = 8, neg = x < 0;
  for (x = neg ? -x : x; x || i > 8 - mindig; x /= 10) b[--i] = (char)('0' + x % 10);
  b[--i] = neg ? '-' : '+';
  b[--i] = mark;
  __ftl_ft_put(o, b + i, 8 - i);
}
unsigned long __ftl_f128_fmt(char* out, unsigned long cap, struct __ftl_f128 x, int conv, int prec, int flags) {
  struct __ftl_ft_out o;
  o.p = out, o.cap = cap, o.n = 0;
  int neg = (int)(x.hi >> 63), ex = (int)(x.hi >> 48 & 0x7fff), caps = conv < 'a' ? 32 : 0, mode = conv | 32;
  unsigned long hi = x.hi & 0xffffffffffffUL, lo = x.lo;
  if (neg || flags & 6) __ftl_ft_put(&o, neg ? "-" : flags & 2 ? "+" : " ", 1);
  if (ex == 0x7fff) {
    __ftl_ft_put(&o, hi | lo ? (caps ? "NAN" : "nan") : caps ? "INF" : "inf", 3);
    return o.n;
  }
  int rm = fegetround(), dir = !rm ? 0 : rm == (neg ? __FTL_FE_DOWNWARD : __FTL_FE_UPWARD) ? 1 : 2;
  if (mode == 'a') {
    char h[29];
    int n = 28, e = ex ? ex - 16383 : hi | lo ? -16382 : 0;
    h[0] = (char)('0' + (ex != 0));
    for (int i = 0; i < 28; i++) {
      int d = (int)((i < 12 ? hi >> (44 - 4 * i) : lo >> (108 - 4 * i)) & 15);
      h[i + 1] = (char)(d < 10 ? '0' + d : 'a' - caps + d - 10);
    }
    while (n && h[n] == '0') n--;
    if (prec >= 0 && prec < n) {
      int d = __ftl_ft_digit(h[prec + 1]), odd = __ftl_ft_digit(h[prec]) & 1;
      int away = dir ? dir == 1 : d > 8 || (d == 8 && (n > prec + 1 || odd));
      n = prec;
      if (away) {
        int i = n;
        while (i && (h[i] | 32) == 'f') h[i--] = '0';
        h[i] = h[i] == '9' ? (char)('a' - caps) : (char)(h[i] + 1);
      }
    }
    __ftl_ft_put(&o, caps ? "0X" : "0x", 2);
    __ftl_ft_put(&o, h, 1);
    if (n || prec > 0 || flags & 1) __ftl_ft_put(&o, ".", 1);
    __ftl_ft_put(&o, h + 1, n);
    __ftl_ft_put(&o, 0, prec - n);
    __ftl_ft_put_exp(&o, (char)('p' - caps), e, 1);
    return o.n;
  }
  char ds[11600];
  int X = 0, n = 1, sci = mode == 'e', carried = 0;
  long fd = prec < 0 ? 6 : prec, P = mode == 'g' ? fd + !fd : fd + sci;
  ds[0] = '0';
  if (ex | hi | lo) {
    n = __ftl_ft_gen(ds, hi | (unsigned long)(ex != 0) << 48, lo, (ex ? ex : 1) - 16495, mode == 'f', P, &X);
    int X0 = X;
    n = __ftl_ft_round(ds, n, mode == 'f' ? P + X + 1 : P, dir, &X);
    carried = X != X0;
  }
  if (mode == 'g') {
    sci = X >= P || X < -4;
    while (n > 1 && ds[n - 1] == '0') n--;
    int keep_zeros = flags & 1 && !(carried && X == P);
    fd = (keep_zeros ? P : n) - 1 - (sci ? 0 : X);
    if (fd < 0) fd = 0;
  }
  int lead = sci ? 0 : X, in = lead < 0 ? 0 : lead + 1 < n ? lead + 1 : n;
  if (!in) __ftl_ft_put(&o, 0, 1);
  __ftl_ft_put(&o, ds, in);
  __ftl_ft_put(&o, 0, lead + 1 - in);
  if (fd || flags & 1) __ftl_ft_put(&o, ".", 1);
  long zeros = lead < 0 ? -1L - lead : 0;
  if (zeros > fd) zeros = fd;
  __ftl_ft_put(&o, 0, zeros);
  fd -= zeros;
  long rest = n - in < fd ? n - in : fd;
  __ftl_ft_put(&o, ds + in, rest);
  __ftl_ft_put(&o, 0, fd - rest);
  if (sci) __ftl_ft_put_exp(&o, (char)('e' - caps), X, 2);
  return o.n;
}

static int __ftl_ft_rest(const char* d) {
  while (*d == '0') d++;
  return *d != 0;
}
static int __ftl_sf_shortest(struct __ftl_f128 x, int p, int emin, char* digits, int* exp10) {
  int ex = (int)(x.hi >> 48 & 0x7fff), X[3];
  unsigned long hi = (x.hi & 0xffffffffffffUL) | (unsigned long)(ex != 0) << 48, lo = x.lo;
  *exp10 = 0;
  digits[0] = '0';
  if (!(hi | lo)) return 1;
  if (!ex) ex = 1;
  int drop = 113 - p + (ex - 16383 < emin ? emin - (ex - 16383) : 0);
  if (drop >= 64) lo = hi >> (drop - 64), hi = 0;
  else if (drop) lo = lo >> drop | hi << (64 - drop), hi >>= drop;
  int even = !(lo & 1), closer = ex - 16383 > emin && !(p > 64 ? hi << (129 - p) | lo : lo << (65 - p));
  char buf[3][72];
  const char* d[3];
  long e2 = ex - 16497 + drop;
  unsigned long h4 = hi << 2 | lo >> 62, l4 = lo << 2, down = closer ? 1 : 2;
  for (int i = 0; i < 3; i++) {
    for (int k = 0; k < 71; k++) buf[i][k] = '0';
    buf[i][71] = 0;
    unsigned long l = i == 0 ? l4 - down : i == 1 ? l4 : l4 + 2;
    __ftl_ft_gen(buf[i] + 1, h4 - (unsigned long)(i == 0 && l4 < down), l, e2, 0, 40, &X[i]);
  }
  for (int i = 0; i < 3; i++) d[i] = buf[i] + (X[i] == X[2]);
  int below = 0, above = 0, k = 0, lo_ok, hi_ok;
  do {
    below = below > 1 ? 2 : below * 10 + d[1][k] - d[0][k];
    above = above > 1 ? 2 : above * 10 + d[2][k] - d[1][k];
    k++;
    lo_ok = below > 0 || (even && !__ftl_ft_rest(d[0] + k));
    hi_ok = above > 1 || (above == 1 && (even || __ftl_ft_rest(d[2] + k)));
  } while (!lo_ok && !hi_ok);
  int up = hi_ok, skip = 0;
  if (lo_ok && hi_ok) up = d[1][k] > '5' || (d[1][k] == '5' && (__ftl_ft_rest(d[1] + k + 1) || (d[1][k - 1] & 1)));
  while (skip < k - 1 && d[1][skip] == '0') skip++;
  for (int i = skip; i < k; i++) digits[i - skip] = d[1][i];
  digits[k - skip - 1] = (char)(digits[k - skip - 1] + up);
  *exp10 = X[2] - skip;
  return k - skip;
}
unsigned long __ftl_od_f128_chars(char* out, unsigned long cap, struct __ftl_f128 x, int type, int prec, int flags);
int __ftl_od_sf_2s(struct __ftl_f128 x, int p, int emin, int fmt, char* out) {
  int n = (int)(x.hi >> 63), nd, X;
  char ds[40];
  if ((x.hi >> 48 & 0x7fff) == 0x7fff) return (int)__ftl_f128_fmt(out, 5, x, 'f', 0, 0);
  if (n) out[0] = '-';
  if (fmt == 4 && !(x.hi << 1 >> 49) && (x.hi << 1 | x.lo)) {
    unsigned __int128 m = (unsigned __int128)x.hi << 64 | x.lo;
    int up = (x.hi << 1 ? __builtin_clzl(x.hi << 1) - 1 : 64 + __builtin_clzl(x.lo)) - 15, e = 16382 + up;
    m <<= up;
    n = (int)__ftl_od_f128_chars(out, 40, (struct __ftl_f128){(unsigned long)m, (x.hi >> 63 << 63) + (16382UL << 48) + (unsigned long)(m >> 64)}, 'a', -1, 0);
    for (nd = 4; nd >= 0; nd--, e /= 10) out[n - 1 + nd] = (char)('0' + e % 10);
    out[n - 2] = '-';
    return n + 4;
  }
  if (fmt == 4) return (int)__ftl_od_f128_chars(out, 40, x, 'a', -1, 0);
  nd = __ftl_sf_shortest(x, p, emin, ds, &X);
  if (X >= nd && __ftl_shortest_fixed(nd, X, fmt & 255)) {
    n = (int)__ftl_f128_fmt(out, 5000, x, 'f', 0, 0);
    if (fmt >> 8) out[n++] = '.';
    return n;
  }
  return n + __ftl_shortest_out(out + n, ds, nd, X, fmt, 0, 0, 0, 0);
}
unsigned long __ftl_od_f128_chars(char* out, unsigned long cap, struct __ftl_f128 x, int type, int prec, int flags) {
  char b[80], *q = b;
  if ((type | 32) != 'a') return __ftl_f128_fmt(out, cap, x, type, prec, flags);
  if (prec > 28) q = (char*)malloc((unsigned long)prec + 40);
  unsigned long n = __ftl_f128_fmt(q, ~0UL, x, type, prec, flags), at = q[0] < '0', k = 0;
  if (q[at] == '0') n -= 2;
  for (; k < n && k < cap; k++) out[k] = q[k < at || q[at] != '0' ? k : k + 2];
  if (q != b) free(q);
  return n;
}
void __ftl_fmt_f128(struct __ftl_f128 v, int fill, int align, int sign, int alt, int zero, int width, int prec, int type) {
  struct __ftl_string t;
  char b[128], *p = b;
  unsigned long n, k;
  int fl = (alt && type ? 1 : 0) | (sign == '+' ? 2 : sign == ' ' ? 4 : 0);
  if (width > 0) __ftl_fmt_capture_begin(&t);
  if (!type && prec < 0) {
    if (sign && !(v.hi >> 63)) __ftl_put_char(sign);
    n = (unsigned long)__ftl_od_sf_2s(v, 113, -16382, alt << 8, b);
  } else {
    int conv = type ? type : 'g';
    if (prec < 0 && (conv | 32) != 'a') prec = 6;
    n = __ftl_od_f128_chars(b, sizeof b, v, conv, prec, fl);
    if (n >= sizeof b) p = (char*)malloc(n + 1), __ftl_od_f128_chars(p, n, v, conv, prec, fl);
    for (k = 0; k < n && p[k] != '.' && p[k] != 'e'; k++) {}
    if (!type && alt && (k == n || p[k] == 'e') && (v.hi >> 48 & 0x7fff) != 0x7fff) {
      __ftl_put_str(p, (long)k), __ftl_put_char('.');
      __ftl_put_str(p + k, (long)(n - k));
      n = 0;
    }
  }
  __ftl_put_str(p, (long)n);
  if (p != b) free(p);
  if (width <= 0) return;
  __ftl_fmt_end();
  __ftl_fmt_zpad(&t, zero && (v.hi >> 48 & 0x7fff) != 0x7fff, fill, align, width, 1);
}
int __ftl_f128_strfrom(char* s, unsigned long n, const char* f, struct __ftl_f128 x) {
  int prec = -1;
  if (*++f == '.')
    for (prec = 0, f++; *f >= '0' && *f <= '9'; f++) prec = prec * 10 + (*f - '0');
  unsigned long k = __ftl_f128_fmt(s, n ? n - 1 : 0, x, *f, prec, 0);
  if (n) s[k < n ? k : n - 1] = 0;
  return (int)k;
}
static struct __ftl_f128 __ftl_ft_odd(const char* s, unsigned long n, int hex, const char** end) {
  int m = fegetround(), old = fetestexcept(__FTL_FE_ALL_EXCEPT), neg = hex && *s == '-';
  fesetround(__FTL_FE_TOWARDZERO);
  feclearexcept(__FTL_FE_ALL_EXCEPT);
  struct __ftl_f128 r = hex ? __ftl_ft_number(s + neg, s + n, 16, neg, end) : __ftl_f128_from_text(s, n, end);
  if (fetestexcept(__FTL_FE_INEXACT)) r.lo |= 1;
  feclearexcept(__FTL_FE_ALL_EXCEPT);
  feraiseexcept(old);
  fesetround(m);
  return r;
}
#define __FTL_SF_STRTO(T, READ) \
  struct __ftl_##T __ftl_##T##_strto(const char* s, char** end) { \
    int old = fetestexcept(__FTL_FE_ALL_EXCEPT); \
    feclearexcept(__FTL_FE_ALL_EXCEPT); \
    struct __ftl_##T r = READ; \
    if (fetestexcept(__FTL_FE_OVERFLOW | __FTL_FE_UNDERFLOW)) errno = 34; \
    feraiseexcept(old); \
    return r; \
  }
__FTL_SF_STRTO(f128, __ftl_f128_from_text(s, ~0UL, (const char**)end))
__FTL_SF_STRTO(f16, __ftl_f128_to_f16(__ftl_ft_odd(s, ~0UL, 0, (const char**)end)))
__FTL_SF_STRTO(bf16, __ftl_f128_to_bf16(__ftl_ft_odd(s, ~0UL, 0, (const char**)end)))
static const char* __ftl_ft_narrow(const char* q, const char* l, int neg, int p, struct __ftl_f128* out) {
  unsigned long m, w, hi, d = 1, r = 0;
  int f[4], k, e, z, emax = p == 11 ? 15 : 127;
  const char* t[2];
  q = __ftl_dec_scan_in(q, l, &m, f, t);
  if (!q || f[3]) return 0;
  if (!m) return *out = __ftl_f128_bits(0, (unsigned long)neg << 63), q;
  e = f[0];
  if (e < -27 || e > 27) return 0;
  for (k = e < 0 ? -e : e; k > 0; k--) d *= 5;
  if (e >= 0) {
    hi = __builtin_ftl_mulhi_u64(m, d), w = m * d;
    z = hi ? __builtin_clzl(hi) : 64 + __builtin_clzl(w);
    if (z < 64) r = w << z, w = z ? hi << z | w >> (64 - z) : hi;
    else w <<= z - 64;
    e += 127 - z;
  } else {
    z = __builtin_clzl(m), k = __builtin_clzl(d);
    m <<= z, d <<= k;
    w = __ftl_divlu(m >> 1, m << 63, d, &r);
    e += k - z;
    if (!(w >> 63)) w <<= 1, e--;
  }
  if (e <= -emax || e > emax) return 0;
  r = w << p | (r != 0), w >>= 64 - p;
  if (r) {
    if (__ftl_directed()) return 0;
    w += r > (1UL << 63) - (w & 1);
    if (w >> p) w >>= 1, e++;
    if (e > emax) return 0;
  }
  *out = __ftl_f128_bits(0, (unsigned long)neg << 63 | (unsigned long)(e + 16383) << 48 | (w << (49 - p) & 0xffffffffffffUL));
  return q;
}
long __ftl_od_sf_parse(const char* f, const char* l, int fmt, int p, struct __ftl_f128* out) {
  const char *q = f, *e;
  struct __ftl_f128 r;
  if (q != l && *q == '-') q++;
  if (q == l || *q == '+' || *q == ' ' || (*q >= '\t' && *q <= '\r')) return 0;
  int word = (*q | 32) == 'i' || (*q | 32) == 'n', c;
  if (!word && fmt != 4) {
    for (e = q; e != l && ((*e >= '0' && *e <= '9') || *e == '.'); e++) {}
    if (fmt == 2) l = e;
    if (e != l && (*e | 32) != 'e') l = e;
    if (fmt == 1) {
      c = __ftl_ft_at(e + 1, l);
      if (e == l || (c == '+' || c == '-' ? __ftl_ft_digit(__ftl_ft_at(e + 2, l)) : __ftl_ft_digit(c)) > 9) return 0;
    }
    if ((p == 11 || p == 8) && (e = __ftl_ft_narrow(q, l, *f == '-', p, out))) return e - f;
  }
  r = __ftl_ft_odd(f, (unsigned long)(l - f), !word && fmt == 4, &e);
  if (e == f || e == q) return 0;
  int zero = !((r.hi & ~(1UL << 63)) | r.lo);
  if (p == 11) r = __ftl_f16_to_f128(__ftl_f128_to_f16(r));
  else if (p == 8) r = __ftl_bf16_to_f128(__ftl_f128_to_bf16(r));
  else if (!word)
    r = fmt == 4 ? __ftl_ft_number(q, l, 16, *f == '-', &e) : __ftl_f128_from_text(f, (unsigned long)(l - f), &e);
  if (!word && ((r.hi >> 48 & 0x7fff) == 0x7fff || (!zero && !((r.hi & ~(1UL << 63)) | r.lo)))) return f - e;
  *out = r;
  return e - f;
}
