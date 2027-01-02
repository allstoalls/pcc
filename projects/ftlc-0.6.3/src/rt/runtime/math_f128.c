// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

struct __ftl_f128 __ftl_f128_bits(unsigned long lo, unsigned long hi);
struct __ftl_f128 __ftl_f128_pack(int sign, long exp, unsigned long hi, unsigned long lo, int sticky);
struct __ftl_f128 __ftl_f128_add(struct __ftl_f128 a, struct __ftl_f128 b);
struct __ftl_f128 __ftl_f128_sub(struct __ftl_f128 a, struct __ftl_f128 b);
struct __ftl_f128 __ftl_f128_div(struct __ftl_f128 a, struct __ftl_f128 b);
struct __ftl_f128 __ftl_f128_floor(struct __ftl_f128 a);

struct __ftl_wide {
  int neg;
  long e;
  unsigned long m[4];
};
#define __FTL_W_ZERO_EXP (-(1L << 40))
#define __FTL_W_HUGE_EXP (1L << 20)
#define __FTL_W_TINY_EXP (-120)
#define __FTL_W_TINY_TRIG_EXP (-57)
static const struct __ftl_wide __ftl_w_one = {0, 0, {0, 0, 0, 1UL << 63}};
static const struct __ftl_wide __ftl_w_two = {0, 1, {0, 0, 0, 1UL << 63}};
static const struct __ftl_wide __ftl_w_half = {0, -1, {0, 0, 0, 1UL << 63}};
static const struct __ftl_wide __ftl_w_pi = {
  0, 1, {0x020bbea63b139b22UL, 0x29024e088a67cc74UL, 0xc4c6628b80dc1cd1UL, 0xc90fdaa22168c234UL}};
static const struct __ftl_wide __ftl_w_ln2 = {
  0, -1, {0x8a0d175b8baafa2bUL, 0x40f343267298b62dUL, 0xc9e3b39803f2f6afUL, 0xb17217f7d1cf79abUL}};
static const struct __ftl_wide __ftl_w_inv_ln2 = {
  0, 0, {0x8b25166cd1a13247UL, 0xeb577aa8dd695a58UL, 0xbe87fed0691d3e88UL, 0xb8aa3b295c17f0bbUL}};
static const struct __ftl_wide __ftl_w_2_sqrtpi = {
  0, 0, {0x39a15830cce620b0UL, 0x1409a0ebac3e7517UL, 0x71d48a7f6bfec344UL, 0x906eba8214db688dUL}};
static struct __ftl_wide __ftl_w_norm(int neg, long e, const unsigned long* p, int n) {
  struct __ftl_wide r = {0, __FTL_W_ZERO_EXP, {0, 0, 0, 0}};
  int i = n - 1, s, j;
  while (i >= 0 && !p[i]) i--, e -= 64;
  if (i < 0) return r;
  s = __builtin_clzl(p[i]);
  r.neg = neg, r.e = e - s;
  for (j = 3; j >= 0 && i >= 0; j--, i--) r.m[j] = p[i] << s | (i ? p[i - 1] >> 1 >> (63 - s) : 0);
  return r;
}
static struct __ftl_wide __ftl_w_int(unsigned long n) { return __ftl_w_norm(0, 63, &n, 1); }
static struct __ftl_wide __ftl_w_scale(struct __ftl_wide a, long k) { a.e += k; return a; }
static struct __ftl_wide __ftl_w_abs(struct __ftl_wide a) { a.neg = 0; return a; }
static struct __ftl_wide __ftl_w_neg(struct __ftl_wide a) { a.neg ^= 1; return a; }
static unsigned long __ftl_w_adc(unsigned long a, unsigned long b, int* carry) {
  unsigned long s = a + b, r = s + (unsigned long)*carry;
  *carry = (s < a) | (r < s);
  return r;
}
static struct __ftl_wide __ftl_w_add(struct __ftl_wide a, struct __ftl_wide b) {
  unsigned long p[5];
  int i, same = a.neg == b.neg, carry, lost = 0;
  if (a.e < b.e) {
    struct __ftl_wide t = a;
    a = b, b = t;
  }
  if (!b.m[3]) return a;
  long d = a.e - b.e;
  int limbs = d > 255 ? 4 : (int)(d >> 6), s = (int)(d & 63);
  for (i = 0; i < limbs; i++) lost |= b.m[i] != 0;
  if (limbs < 4) lost |= (b.m[limbs] & ((1UL << s) - 1)) != 0;
  carry = !same && !lost;
  for (i = 0; i < 4; i++) {
    int k = i + limbs;
    unsigned long v = k > 3 ? 0 : b.m[k] >> s | (k < 3 ? b.m[k + 1] << 1 << (63 - s) : 0);
    p[i] = __ftl_w_adc(a.m[i], same ? v : ~v, &carry);
  }
  p[4] = same && carry;
  if (!same && !carry) {
    carry = 1;
    for (i = 0; i < 4; i++) p[i] = __ftl_w_adc(~p[i], 0, &carry);
    a.neg ^= 1;
  }
  return __ftl_w_norm(a.neg, a.e + 64, p, 5);
}
static struct __ftl_wide __ftl_w_sub(struct __ftl_wide a, struct __ftl_wide b) {
  return __ftl_w_add(a, __ftl_w_neg(b));
}
static struct __ftl_wide __ftl_w_mul(struct __ftl_wide a, struct __ftl_wide b) {
  unsigned long p[8] = {0, 0, 0, 0, 0, 0, 0, 0};
  int i, j;
  for (i = 0; i < 4; i++) {
    unsigned long carry = 0;
    if (!a.m[i]) continue;
    for (j = i < 2 ? 2 - i : 0; j < 4; j++) {
      unsigned long lo = a.m[i] * b.m[j], hi = __builtin_ftl_mulhi_u64(a.m[i], b.m[j]);
      lo += carry, hi += lo < carry;
      p[i + j] += lo, hi += p[i + j] < lo;
      carry = hi;
    }
    p[i + 4] = carry;
  }
  return __ftl_w_norm(a.neg ^ b.neg, a.e + b.e + 1, p, 8);
}
static struct __ftl_wide __ftl_w_sqr(struct __ftl_wide a) { return __ftl_w_mul(a, a); }
static struct __ftl_wide __ftl_w_div_int(struct __ftl_wide a, unsigned n) {
  unsigned long q[5], rem = 0;
  int i;
  for (i = 4; i >= 0; i--) {
    unsigned long v = i ? a.m[i - 1] : 0, hi;
    rem = rem << 32 | v >> 32, hi = rem / n, rem %= n;
    rem = rem << 32 | (v & 0xffffffffUL), q[i] = hi << 32 | rem / n, rem %= n;
  }
  return __ftl_w_norm(a.neg, a.e, q, 5);
}
static struct __ftl_wide __ftl_w_inv(struct __ftl_wide a) {
  struct __ftl_wide v = a, y = __ftl_w_int(~0UL / (a.m[3] >> 32)), e;
  int i;
  v.neg = 0, v.e = 0, y.e -= 33;
  for (i = 0; i < 2; i++) {
    e = __ftl_w_sub(__ftl_w_one, __ftl_w_mul(y, v));
    y = __ftl_w_add(y, __ftl_w_mul(y, __ftl_w_add(e, __ftl_w_sqr(e))));
  }
  y.neg = a.neg, y.e -= a.e;
  return y;
}
static struct __ftl_wide __ftl_w_div(struct __ftl_wide a, struct __ftl_wide b) {
  return __ftl_w_mul(a, __ftl_w_inv(b));
}
static struct __ftl_wide __ftl_w_rsqrt(struct __ftl_wide a) {
  unsigned long root = 0, bit, top = a.m[3] >> !(a.e & 1);
  struct __ftl_wide v = a, y, e;
  int i;
  for (bit = 1UL << 31; bit; bit >>= 1)
    if ((root | bit) * (root | bit) <= top) root |= bit;
  v.e = a.e & 1;
  y = __ftl_w_int(~0UL / root), y.e -= 33;
  for (i = 0; i < 2; i++) {
    e = __ftl_w_scale(__ftl_w_sub(__ftl_w_one, __ftl_w_mul(__ftl_w_sqr(y), v)), -1);
    y = __ftl_w_add(y, __ftl_w_mul(y, __ftl_w_add(e, __ftl_w_mul(__ftl_w_scale(__ftl_w_int(3), -1), __ftl_w_sqr(e)))));
  }
  return __ftl_w_scale(y, -(a.e >> 1));
}
static struct __ftl_wide __ftl_w_sqrt(struct __ftl_wide a) { return a.m[3] ? __ftl_w_mul(a, __ftl_w_rsqrt(a)) : a; }

static int __ftl_w_kind(struct __ftl_f128 x) {
  unsigned long h = x.hi << 1;
  if (!(h | x.lo)) return __FTL_SF_ZERO;
  if (h < 0xfffeUL << 48) return __FTL_SF_FINITE;
  return h == 0xfffeUL << 48 && !x.lo ? __FTL_SF_INFINITE : __FTL_SF_ISNAN;
}
static int __ftl_w_cmp1(struct __ftl_f128 x) {
  unsigned long h = x.hi << 1 >> 1, one = 0x3fffUL << 48;
  return h < one ? -1 : h > one || x.lo;
}
static int __ftl_w_intkind(struct __ftl_f128 x) {
  long unit = 112 + 16383 - (long)(x.hi >> 48 & 0x7fff);
  unsigned long hi = (x.hi & 0xffffffffffffUL) | 1UL << 48;
  if (__ftl_w_kind(x) == __FTL_SF_ZERO || unit < 0) return 2;
  if (unit > 112) return 0;
  if (unit >= 64) return x.lo || hi & ((1UL << (unit - 64)) - 1) ? 0 : 2 - (int)(hi >> (unit - 64) & 1);
  return x.lo & ((1UL << unit) - 1) ? 0 : 2 - (int)(x.lo >> unit & 1);
}
static struct __ftl_wide __ftl_w_from(struct __ftl_f128 x) {
  long e = (long)(x.hi >> 48 & 0x7fff);
  unsigned long p[2];
  p[0] = x.lo, p[1] = (x.hi & 0xffffffffffffUL) | (e ? 1UL << 48 : 0);
  return __ftl_w_norm(__ftl_f128_signbit(x), (e ? e : 1) - 16383 + 15, p, 2);
}
static struct __ftl_f128 __ftl_w_round_exact(struct __ftl_wide w) {
  return __ftl_f128_pack(w.neg, w.e - 127, w.m[3], w.m[2], (w.m[1] | w.m[0]) != 0);
}
static struct __ftl_f128 __ftl_w_round(struct __ftl_wide w) {
  return __ftl_f128_pack(w.neg, w.e - 127, w.m[3], w.m[2], w.m[3] != 0);
}
static struct __ftl_wide __ftl_w_snap(struct __ftl_wide w, int bits) {
  struct __ftl_wide t = w;
  int i, carry = 0;
  t.m[0] = __ftl_w_adc(t.m[0], 1UL << bits, &carry);
  for (i = 1; i < 4; i++) t.m[i] = __ftl_w_adc(t.m[i], 0, &carry);
  if ((t.m[2] & 0x3fff) || t.m[1] || t.m[0] >> (bits + 1)) return w;
  if (carry) t.m[3] = 1UL << 63, t.e++;
  t.m[0] = 0;
  return t;
}
static struct __ftl_f128 __ftl_w_round_near(struct __ftl_wide x, int away) {
  struct __ftl_wide ulp = __ftl_w_scale(x, -256);
  return __ftl_w_round(away ? __ftl_w_add(x, ulp) : __ftl_w_sub(x, ulp));
}
static struct __ftl_f128 __ftl_w_outcome(char what, struct __ftl_f128 x) {
  struct __ftl_f128 one = __ftl_f128_bits(0, 0x3fffUL << 48), inf = __ftl_f128_bits(0, 0x7fffUL << 48);
  switch (what) {
  case '0': return __ftl_f128_bits(0, 0);
  case '1': return one;
  case '2': return __ftl_f128_bits(0, 0x4000UL << 48);
  case 'n': return __ftl_f128_bits(0, 0xbfffUL << 48);
  case 'i': return inf;
  case 'v': return __ftl_f128_sub(inf, inf);
  case 'p': return __ftl_f128_div(one, __ftl_f128_bits(0, 0));
  case 'q': return __ftl_f128_div(one, __ftl_f128_bits(0, 1UL << 63));
  case 's': return __ftl_f128_div(one, __ftl_f128_bits(0, x.hi & 1UL << 63));
  default: return x;
  }
}
static struct __ftl_f128 __ftl_w_special(struct __ftl_f128 x, const char* at) {
  int kind = __ftl_w_kind(x);
  if (kind == __FTL_SF_ISNAN) return __ftl_f128_add(x, x);
  return __ftl_w_outcome(at[kind == __FTL_SF_ZERO ? 0 : 1 + __ftl_f128_signbit(x)], x);
}

static struct __ftl_wide __ftl_w_exp_core(struct __ftl_wide t, long* exp2) {
  struct __ftl_wide q = __ftl_w_abs(__ftl_w_mul(t, __ftl_w_inv_ln2)), p = __ftl_w_one, u;
  unsigned long c = 1;
  int i;
  *exp2 = t.neg ? -__FTL_W_HUGE_EXP : __FTL_W_HUGE_EXP;
  if (t.e >= 15) return __ftl_w_int(0);
  q = __ftl_w_add(q, __ftl_w_half);
  *exp2 = q.e < 0 ? 0 : (long)(q.m[3] >> (63 - q.e));
  q = __ftl_w_mul(__ftl_w_int((unsigned long)*exp2), __ftl_w_ln2);
  if (t.neg) q = __ftl_w_neg(q), *exp2 = -*exp2;
  q = __ftl_w_scale(__ftl_w_sub(t, q), -8);
  for (i = 20; i > 1; i--) {
    c *= (unsigned long)i;
    p = __ftl_w_add(__ftl_w_mul(p, q), __ftl_w_int(c));
  }
  u = __ftl_w_div(__ftl_w_mul(q, p), __ftl_w_int(c));
  for (i = 0; i < 8; i++) u = __ftl_w_mul(u, __ftl_w_add(__ftl_w_two, u));
  return u;
}
static struct __ftl_wide __ftl_w_exp(struct __ftl_wide t) {
  long k;
  struct __ftl_wide u = __ftl_w_exp_core(t, &k);
  return __ftl_w_scale(__ftl_w_add(__ftl_w_one, u), k);
}
static struct __ftl_wide __ftl_w_expm1(struct __ftl_wide t) {
  long k;
  struct __ftl_wide u = __ftl_w_exp_core(t, &k);
  return k ? __ftl_w_sub(__ftl_w_scale(__ftl_w_add(__ftl_w_one, u), k), __ftl_w_one) : u;
}
static struct __ftl_f128 __ftl_w_round_exp(struct __ftl_wide t, int neg) {
  struct __ftl_wide r = __ftl_w_exp(t);
  r.neg = neg;
  if (t.m[3] && t.e < __FTL_W_TINY_EXP) return __ftl_w_round(r);
  return __ftl_w_round_exact(__ftl_w_snap(r, t.e < 0 || t.e > 14 ? 8 : 12 + (int)t.e));
}
static struct __ftl_wide __ftl_w_atan_series(struct __ftl_wide t, int hyperbolic) {
  const unsigned long lcm = 0x415c8cc2fbf273bUL;
  struct __ftl_wide z = __ftl_w_sqr(t), p = __ftl_w_int(lcm / 45);
  unsigned long n;
  z.neg = !hyperbolic;
  for (n = 45; n > 1;) n -= 2, p = __ftl_w_add(__ftl_w_mul(z, p), __ftl_w_int(lcm / n));
  return __ftl_w_div(__ftl_w_mul(t, p), __ftl_w_int(lcm));
}
static struct __ftl_wide __ftl_w_log(struct __ftl_wide v, struct __ftl_wide u) {
  long k = v.e + (v.m[3] > 0xb504f333f9de6484UL);
  struct __ftl_wide s = __ftl_w_scale(v, -k), den = __ftl_w_one, r;
  int i;
  if (k) u = __ftl_w_sub(s, __ftl_w_one);
  for (i = 0; i < 3; i++) s = __ftl_w_sqrt(s), den = __ftl_w_mul(den, __ftl_w_add(__ftl_w_one, s));
  den = __ftl_w_mul(den, __ftl_w_add(__ftl_w_one, s));
  r = __ftl_w_scale(__ftl_w_atan_series(__ftl_w_div(u, den), 1), 4);
  if (!k) return r;
  s = __ftl_w_mul(__ftl_w_int((unsigned long)(k < 0 ? -k : k)), __ftl_w_ln2);
  s.neg = k < 0;
  return __ftl_w_add(s, r);
}
static struct __ftl_wide __ftl_w_logx(struct __ftl_wide v) { return __ftl_w_log(v, __ftl_w_sub(v, __ftl_w_one)); }
static struct __ftl_wide __ftl_w_log1p(struct __ftl_wide u) { return __ftl_w_log(__ftl_w_add(__ftl_w_one, u), u); }
static void __ftl_w_sincos(struct __ftl_wide r, struct __ftl_wide* s, struct __ftl_wide* c) {
  struct __ftl_wide z = __ftl_w_scale(__ftl_w_sqr(r), -20), p = __ftl_w_one, v;
  unsigned long d = 1;
  int i;
  for (i = 20; i > 2; i -= 2) {
    d *= (unsigned long)(i * (i - 1));
    p = __ftl_w_sub(__ftl_w_int(d), __ftl_w_mul(z, p));
  }
  v = __ftl_w_neg(__ftl_w_div(__ftl_w_mul(z, p), __ftl_w_int(2 * d)));
  for (i = 0; i < 10; i++) v = __ftl_w_scale(__ftl_w_mul(v, __ftl_w_add(__ftl_w_two, v)), 1);
  *c = __ftl_w_add(__ftl_w_one, v);
  *s = __ftl_w_sqrt(__ftl_w_neg(__ftl_w_mul(v, __ftl_w_add(__ftl_w_two, v))));
  s->neg = r.neg;
}
static void __ftl_w_trig(struct __ftl_f128 x, struct __ftl_wide* s, struct __ftl_wide* c) {
  static const unsigned long two_over_pi[263] = {
    0xa2f9836e4e441529UL, 0xfc2757d1f534ddc0UL, 0xdb6295993c439041UL, 0xfe5163abdebbc561UL, 0xb7246e3a424dd2e0UL,
    0x06492eea09d1921cUL, 0xfe1deb1cb129a73eUL, 0xe88235f52ebb4484UL, 0xe99c7026b45f7e41UL, 0x3991d639835339f4UL,
    0x9c845f8bbdf9283bUL, 0x1ff897ffde05980fUL, 0xef2f118b5a0a6d1fUL, 0x6d367ecf27cb09b7UL, 0x4f463f669e5fea2dUL,
    0x7527bac7ebe5f17bUL, 0x3d0739f78a5292eaUL, 0x6bfb5fb11f8d5d08UL, 0x56033046fc7b6babUL, 0xf0cfbc209af4361dUL,
    0xa9e391615ee61b08UL, 0x6599855f14a06840UL, 0x8dffd8804d732731UL, 0x06061556ca73a8c9UL, 0x60e27bc08c6b47c4UL,
    0x19c367cddce8092aUL, 0x8359c4768b961ca6UL, 0xddaf44d15719053eUL, 0xa5ff07053f7e33e8UL, 0x32c2de4f98327dbbUL,
    0xc33d26ef6b1e5ef8UL, 0x9f3a1f35caf27f1dUL, 0x87f121907c7c246aUL, 0xfa6ed5772d30433bUL, 0x15c614b59d19c3c2UL,
    0xc4ad414d2c5d000cUL, 0x467d862d71e39ac6UL, 0x9b0062337cd2b497UL, 0xa7b4d55537f63ed7UL, 0x1810a3fc764d2a9dUL,
    0x64abd770f87c6357UL, 0xb07ae715175649c0UL, 0xd9d63b3884a7cb23UL, 0x24778ad623545ab9UL, 0x1f001b0af1dfce19UL,
    0xff319f6a1e666157UL, 0x9947fbacd87f7eb7UL, 0x652289e83260bfe6UL, 0xcdc4ef09366cd43fUL, 0x5dd7de16de3b5892UL,
    0x9bde2822d2e88628UL, 0x4d58e232cac616e3UL, 0x08cb7de050c017a7UL, 0x1df35be01834132eUL, 0x6212830148835b8eUL,
    0xf57fb0adf2e91e43UL, 0x4a48d36710d8ddaaUL, 0x425faece616aa428UL, 0x0ab499d3f2a6067fUL, 0x775c83c2a3883c61UL,
    0x78738a5a8cafbdd7UL, 0x6f63a62dcbbff4efUL, 0x818d67c12645ca55UL, 0x36d9cad2a8288d61UL, 0xc277c9121426049bUL,
    0x4612c459c444c5c8UL, 0x91b24df31700ad43UL, 0xd4e5492910d5fdfcUL, 0xbe00cc941eeece70UL, 0xf53e1380f1ecc3e7UL,
    0xb328f8c79405933eUL, 0x71c1b3092ef3450bUL, 0x9c12887b20ab9fb5UL, 0x2ec292472f327b6dUL, 0x550c90a7721fe76bUL,
    0x96cb314a1679e279UL, 0x4189dff49794e884UL, 0xe6e29731996bed88UL, 0x365f5f0efdbbb49aUL, 0x486ca46742727132UL,
    0x5d8db8159f09e5bcUL, 0x25318d3974f71c05UL, 0x30010c0d68084b58UL, 0xee2c90aa4702e774UL, 0x24d6bda67df77248UL,
    0x6eef169fa6948ef6UL, 0x91b45153d1f20acfUL, 0x3398207e4bf56863UL, 0xb25f3edd035d407fUL, 0x8985295255c06437UL,
    0x10d86d324832754cUL, 0x5bd4714e6e5445c1UL, 0x090b69f52ad56614UL, 0x9d072750045ddb3bUL, 0xb4c576ea17f9877dUL,
    0x6b49ba271d296996UL, 0xacccc65414ad6ae2UL, 0x9089d98850722cbeUL, 0xa4049407777030f3UL, 0x27fc00a871ea49c2UL,
    0x663de06483dd9797UL, 0x3fa3fd94438c860dUL, 0xde41319d39928c70UL, 0xdde7b7173bdf082bUL, 0x3715a0805c93805aUL,
    0x921110d8e80faf80UL, 0x6c4bffdb0f903876UL, 0x185915a562bbcb61UL, 0xb989c7bd401004f2UL, 0xd2277549f6b6ebbbUL,
    0x22dbaa140a2f2689UL, 0x768364333b091a94UL, 0x0eaa3a51c2a31daeUL, 0xedaf12265c4dc26dUL, 0x9c7a2d9756c0833fUL,
    0x03f6f0098c402b99UL, 0x316d07b43915200cUL, 0x5bc3d8c492f54badUL, 0xc6a5ca4ecd37a736UL, 0xa9e69492ab6842ddUL,
    0xde6319ef8c76528bUL, 0x6837dbfcaba1ae31UL, 0x15dfa1ae00dafb0cUL, 0x664d64b705ed3065UL, 0x29bf56573aff47b9UL,
    0xf96af3be75df9328UL, 0x3080abf68c6615cbUL, 0x040622fa1de4d9a4UL, 0xb33d8f1b5709cd36UL, 0xe9424ea4be13b523UL,
    0x331aaaf0a8654fa5UL, 0xc1d20f3f0bcd785bUL, 0x76f923048b7b7217UL, 0x8953a6c6e26e6f00UL, 0xebef584a9bb7dac4UL,
    0xba66aacfcf761d02UL, 0xd12df1b1c1998c77UL, 0xadc3da4886a05df7UL, 0xf480c62ff0ac9aecUL, 0xddbc5c3f6dded01fUL,
    0xc790b6db2a3a25a3UL, 0x9aaf009353ad0457UL, 0xb6b42d297e804ba7UL, 0x07da0eaa76a1597bUL, 0x2a12162db7dcfde5UL,
    0xfafedb89fdbe896cUL, 0x76e4fca90670803eUL, 0x156e85ff87fd073eUL, 0x2833676186182aeaUL, 0xbd4dafe7b36e6d8fUL,
    0x3967955bbf3148d7UL, 0x8416df30432dc735UL, 0x6125ce70c9b8cb30UL, 0xfd6cbfa200a4e46cUL, 0x05a0dd5a476f21d2UL,
    0x1262845cb9496170UL, 0xe0566b0152993755UL, 0x50b7d51ec4f1335fUL, 0x6e13e4305da92e85UL, 0xc3b21d3632a1a4b7UL,
    0x08d4b1ea21f716e4UL, 0x698f77ff2780030cUL, 0x2d408da0cd4f99a5UL, 0x20d3a2b30a5d2f42UL, 0xf9b4cbda11d0be7dUL,
    0xc1db9bbd17ab81a2UL, 0xca5c6a0817552e55UL, 0x0027f0147f8607e1UL, 0x640b148d4196debeUL, 0x872afddab6256b34UL,
    0x897bfef3059ebfb9UL, 0x4f6a68a82a4a5ac4UL, 0x4fbcf82d985ad795UL, 0xc7f48d4d0da63a20UL, 0x5f57a4b13f149538UL,
    0x800120cc86dd71b6UL, 0xdec9f560bf11654dUL, 0x6b0701acb08cd0c0UL, 0xb24855510efb1ec3UL, 0x72953b06a33540c0UL,
    0x7bdc06cc45e0fa29UL, 0x4ec8cad641f3e8deUL, 0x647cd8649b31bed9UL, 0xc397a4d45877c5e3UL, 0x6913daf03c3aba46UL,
    0x18465f7555f5bdd2UL, 0xc6926e5d2eaced44UL, 0x0e423e1c87c461e9UL, 0xfd29f3d6e7ca7c22UL, 0x35916fc5e0088dd7UL,
    0xffe26a6ec6fdb0c1UL, 0x0893745d7cb2ad6bUL, 0x9d6ecd7b723e6a11UL, 0xc6a9cff7df7329baUL, 0xc9b55100b70db2e2UL,
    0x24ba74607de58ad8UL, 0x742c150d0c188194UL, 0x667e162901767a9fUL, 0xbefdfdef4556367eUL, 0xd913d9ecb9ba8bfcUL,
    0x97c427a831c36ef1UL, 0x36c59456a8d8b5a8UL, 0xb40ecccf2d891234UL, 0x576f89562ce3ce99UL, 0xb920d6aa5e6b9c2aUL,
    0x3ecc5f114a0bfdfbUL, 0xf4e16d3b8e2c86e2UL, 0x84d4e9a9b4fcd1eeUL, 0xefc9352e61392f44UL, 0x2138c8d91b0afc81UL,
    0x6a4afbd81c2f84b4UL, 0x538c994ecc2254dcUL, 0x552ad6c6c096190bUL, 0xb8701a649569605aUL, 0x26ee523f0f117f11UL,
    0xb5f4f5cbfc2dbc34UL, 0xeebc34cc5de8605eUL, 0xdd9b8e67ef3392b8UL, 0x17c99b5861bc57e1UL, 0xc68351103ed84871UL,
    0xdddd1c2da118af46UL, 0x2c21d7f359987ad9UL, 0xc0549efa864ffc06UL, 0x56ae79e536228922UL, 0xad38dc9367aae855UL,
    0x3826829be7caa40dUL, 0x51b133990ed7a948UL, 0x0569f0b265a7887fUL, 0x974c8836d1f9b392UL, 0x214a827b21cf98dcUL,
    0x9f405547dc3a74e1UL, 0x42eb67df9dfe5fd4UL, 0x5ea4677b7aacbaa2UL, 0xf65523882b55ba41UL, 0x086e59862a218347UL,
    0x39e6e389d49ee540UL, 0xfb49e956ffca0f1cUL, 0x8a59c52bfa94c5c1UL, 0xd3cfc50fae5adb86UL, 0xc5476243853b8621UL,
    0x94792c8761107b4cUL, 0x2a1a2c8012bf4390UL, 0x2688893c78e4c4a8UL, 0x7bdbe5c23ac4eaf4UL, 0x268a67f7bf920d2bUL,
    0xa365b1933d0b7cbdUL, 0xdc51a463dd27dde1UL, 0x6919949a9529a828UL, 0xce68b4ed09209f44UL, 0xca984e638270237cUL,
    0x7e32b90f8ef5a7e7UL, 0x561408f1212a9db5UL, 0x4d7e6f5119a5abf9UL, 0xb5d6df8261dd9602UL, 0x36169f3ac4a1a283UL,
    0x6ded727a8d39a9b8UL, 0x825c326b5b2746edUL, 0x34007700d255f4fcUL, 0x4d59018071e0e13fUL, 0x89b295f364a8f1aeUL,
    0xa74b38fc4ceab2bbUL, 0x47270babc3a734baUL, 0x6052dd34f8563aebUL
  };
  struct __ftl_wide w = __ftl_w_from(x), t;
  unsigned long f[9] = {0, 0, 0, 0, 0, 0, 0, 0, 0}, carry = 0;
  long exp2 = w.e - 127, first = (exp2 - 2) >> 6;
  int i, j, quadrant, up, shift = (int)((exp2 - 2) & 63);
  if (w.e < __FTL_W_TINY_TRIG_EXP) {
    *s = __ftl_w_sub(w, __ftl_w_scale(w, -256));
    *c = __ftl_w_sub(__ftl_w_one, __ftl_w_scale(__ftl_w_one, -256));
    return;
  }
  if (w.e < -1) {
    __ftl_w_sincos(w, s, c);
    return;
  }
  for (i = 0; i < 2; i++) {
    carry = 0;
    for (j = 0; i + j < 9; j++) {
      long limb = first + 8 - j;
      unsigned long d = limb < 0 ? 0 : two_over_pi[limb];
      unsigned long lo = w.m[2 + i] * d, hi = __builtin_ftl_mulhi_u64(w.m[2 + i], d);
      lo += carry, hi += lo < carry;
      f[i + j] += lo, hi += f[i + j] < lo;
      carry = hi;
    }
  }
  for (i = 8; i >= 0; i--) f[i] = f[i] << shift | (i ? f[i - 1] >> 1 >> (63 - shift) : 0);
  up = (int)(f[8] >> 61 & 1), quadrant = (int)(f[8] >> 62) + up;
  if (up)
    for (i = 0; i < 9; i++) f[i] = ~f[i];
  f[8] &= (1UL << 62) - 1;
  __ftl_w_sincos(__ftl_w_scale(__ftl_w_mul(__ftl_w_pi, __ftl_w_norm(up, 1, f, 9)), -1), s, c);
  if (quadrant & 1) t = *s, *s = *c, *c = __ftl_w_neg(t);
  if (quadrant & 2) *s = __ftl_w_neg(*s), *c = __ftl_w_neg(*c);
  s->neg ^= w.neg;
}
static struct __ftl_wide __ftl_w_atan2(struct __ftl_wide y, struct __ftl_wide x) {
  struct __ftl_wide sec = __ftl_w_rsqrt(__ftl_w_add(__ftl_w_sqr(y), __ftl_w_sqr(x)));
  struct __ftl_wide c = __ftl_w_mul(__ftl_w_abs(x), sec), t = __ftl_w_mul(__ftl_w_abs(y), sec), r;
  int i;
  for (i = 0; i < 6; i++) {
    c = __ftl_w_scale(__ftl_w_add(__ftl_w_one, c), -1);
    sec = __ftl_w_rsqrt(c);
    c = __ftl_w_mul(c, sec);
    t = __ftl_w_mul(t, sec);
  }
  r = __ftl_w_atan_series(__ftl_w_scale(__ftl_w_mul(t, sec), -6), 0);
  r = __ftl_w_scale(r, 6);
  if (x.neg) r = __ftl_w_sub(__ftl_w_pi, r);
  r.neg = y.neg;
  return r;
}
static struct __ftl_wide __ftl_w_erfc_tail(struct __ftl_wide x) {
  struct __ftl_wide p = x, q = __ftl_w_one, t;
  unsigned long k;
  for (k = 280; k; k--) {
    t = __ftl_w_add(__ftl_w_mul(x, p), __ftl_w_mul(__ftl_w_scale(__ftl_w_int(k), -1), q));
    q = p, p = t;
  }
  t = __ftl_w_mul(__ftl_w_exp(__ftl_w_neg(__ftl_w_sqr(x))), __ftl_w_scale(__ftl_w_2_sqrtpi, -1));
  return __ftl_w_mul(t, __ftl_w_div(q, p));
}
static struct __ftl_wide __ftl_w_erf(struct __ftl_wide x) {
  struct __ftl_wide z = __ftl_w_sqr(x), term = x, sum = x;
  unsigned n;
  if (x.e >= 2) {
    sum = __ftl_w_sub(__ftl_w_one, __ftl_w_erfc_tail(__ftl_w_abs(x)));
    sum.neg = x.neg;
    return sum;
  }
  for (n = 3; term.e > sum.e - 256; n += 2) {
    term = __ftl_w_scale(__ftl_w_div_int(__ftl_w_mul(z, term), n), 1);
    sum = __ftl_w_add(sum, term);
  }
  return __ftl_w_mul(__ftl_w_mul(__ftl_w_2_sqrtpi, sum), __ftl_w_exp(__ftl_w_neg(z)));
}
static struct __ftl_wide __ftl_w_stirling(struct __ftl_wide x, struct __ftl_wide* shift) {
  static const struct __ftl_wide __ftl_w_half_ln2pi = {
    0, -1, {0xdec6a3133daa155dUL, 0xcfb08f8d13458b4dUL, 0x94bc900144192023UL, 0xeb3f8e4325f5a534UL}};
  static const long num[17] = {1, -1, 1, -1, 1, -691, 1, -3617, 43867, -174611, 77683, -236364091, 657931,
                               -3392780147L, 1723168255201L, -7709321041217L, 151628697551L};
  static const unsigned den[17] = {12, 360, 1260, 1680, 1188, 360360, 156, 122400, 244188, 125400, 5796,
                                   1506960, 300, 93960, 2492028, 505920, 396};
  struct __ftl_wide z = x, iz, iz2, sum = __ftl_w_int(0), r;
  int i;
  *shift = __ftl_w_one;
  for (; z.e < 8; z = __ftl_w_add(z, __ftl_w_one)) *shift = __ftl_w_mul(z, *shift);
  iz = __ftl_w_inv(z), iz2 = __ftl_w_sqr(iz);
  for (i = 16; i >= 0; i--) {
    long n = num[i];
    r = __ftl_w_div_int(__ftl_w_int((unsigned long)(n < 0 ? -n : n)), den[i]);
    r.neg = n < 0;
    sum = __ftl_w_add(__ftl_w_mul(sum, iz2), r);
  }
  r = __ftl_w_sub(__ftl_w_mul(__ftl_w_sub(z, __ftl_w_half), __ftl_w_logx(z)), z);
  return __ftl_w_add(__ftl_w_add(r, __ftl_w_half_ln2pi), __ftl_w_mul(sum, iz));
}
static struct __ftl_wide __ftl_w_lgamma(struct __ftl_wide x) {
  static const struct __ftl_wide __ftl_w_euler = {
    0, -1, {0x0c03df34709affbdUL, 0xa1cecc3af65cc019UL, 0xd1be3f810152cb56UL, 0x93c467e37db0c7a4UL}};
  static const struct __ftl_wide __ftl_w_zeta3_3 = {
    0, -2, {0x36312fc761e54f25UL, 0x1007a920f8622ae9UL, 0xf64b92e699b5aa12UL, 0xcd26aadf5596b7acUL}};
  struct __ftl_wide e = __ftl_w_sub(x, __ftl_w_one), e2 = __ftl_w_sub(e, __ftl_w_one), shift, r;
  int near2 = e2.e < -50;
  if (near2) e = e2;
  if (e.e < -50) {
    r = __ftl_w_sub(__ftl_w_div_int(__ftl_w_sqr(__ftl_w_pi), 12), __ftl_w_mul(e, __ftl_w_zeta3_3));
    r = __ftl_w_mul(e, __ftl_w_sub(__ftl_w_mul(e, r), __ftl_w_euler));
    return near2 ? __ftl_w_add(r, __ftl_w_log1p(e)) : r;
  }
  r = __ftl_w_stirling(x, &shift);
  return x.e < 8 ? __ftl_w_sub(r, __ftl_w_logx(shift)) : r;
}
static struct __ftl_wide __ftl_w_reflection(struct __ftl_f128 x) {
  struct __ftl_wide w = __ftl_w_from(x), floor = __ftl_w_from(__ftl_f128_floor(x)), s, c;
  struct __ftl_wide below = __ftl_w_sub(w, floor), above = __ftl_w_sub(__ftl_w_add(floor, __ftl_w_one), w);
  __ftl_w_sincos(__ftl_w_mul(__ftl_w_pi, below.e < -1 ? below : above), &s, &c);
  return __ftl_w_div(__ftl_w_pi, s);
}

struct __ftl_f128 __ftl_f128_exp(struct __ftl_f128 x) {
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "1i0");
  return __ftl_w_round(__ftl_w_exp(__ftl_w_from(x)));
}
struct __ftl_f128 __ftl_f128_exp2(struct __ftl_f128 x) {
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "1i0");
  return __ftl_w_round_exp(__ftl_w_mul(__ftl_w_from(x), __ftl_w_ln2), 0);
}
struct __ftl_f128 __ftl_f128_exp10(struct __ftl_f128 x) {
  static const struct __ftl_wide __ftl_w_ln10 = {
    0, 1, {0x83c61e8201f02d72UL, 0xe28fecf9da5df90eUL, 0xea56d62b82d30a28UL, 0x935d8dddaaa8ac16UL}};
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "1i0");
  return __ftl_w_round_exp(__ftl_w_mul(__ftl_w_from(x), __ftl_w_ln10), 0);
}
struct __ftl_f128 __ftl_f128_expm1(struct __ftl_f128 x) {
  struct __ftl_wide w = __ftl_w_from(x);
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "xin");
  return w.e < __FTL_W_TINY_EXP ? __ftl_w_round_near(w, !w.neg) : __ftl_w_round(__ftl_w_expm1(w));
}
struct __ftl_f128 __ftl_f128_log(struct __ftl_f128 x) {
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "qiv");
  return __ftl_f128_signbit(x) ? __ftl_w_outcome('v', x) : __ftl_w_round(__ftl_w_logx(__ftl_w_from(x)));
}
struct __ftl_f128 __ftl_f128_log2(struct __ftl_f128 x) {
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "qiv");
  if (__ftl_f128_signbit(x)) return __ftl_w_outcome('v', x);
  return __ftl_w_round_exact(__ftl_w_snap(__ftl_w_mul(__ftl_w_logx(__ftl_w_from(x)), __ftl_w_inv_ln2), 8));
}
struct __ftl_f128 __ftl_f128_log10(struct __ftl_f128 x) {
  static const struct __ftl_wide __ftl_w_inv_ln10 = {
    0, -2, {0x3a3f2d44f78ea53cUL, 0x3ee3460245c9a202UL, 0x355baaafad33dc32UL, 0xde5bd8a937287195UL}};
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "qiv");
  if (__ftl_f128_signbit(x)) return __ftl_w_outcome('v', x);
  return __ftl_w_round_exact(__ftl_w_snap(__ftl_w_mul(__ftl_w_logx(__ftl_w_from(x)), __ftl_w_inv_ln10), 8));
}
struct __ftl_f128 __ftl_f128_log1p(struct __ftl_f128 x) {
  struct __ftl_wide w = __ftl_w_from(x);
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "xiv");
  if (w.neg && w.e >= 0) return __ftl_w_outcome(__ftl_w_cmp1(x) ? 'v' : 'q', x);
  return w.e < __FTL_W_TINY_EXP ? __ftl_w_round_near(w, w.neg) : __ftl_w_round(__ftl_w_log1p(w));
}
struct __ftl_f128 __ftl_f128_pow(struct __ftl_f128 x, struct __ftl_f128 y) {
  int kx = __ftl_w_kind(x), ky = __ftl_w_kind(y), grows, odd = !ky && __ftl_w_intkind(y) == 1;
  struct __ftl_f128 r;
  if (__ftl_f128_issignaling(x) || __ftl_f128_issignaling(y)) return __ftl_f128_add(x, y);
  if (ky == __FTL_SF_ZERO || (!__ftl_f128_signbit(x) && !__ftl_w_cmp1(x))) return __ftl_w_outcome('1', x);
  if (kx == __FTL_SF_ISNAN || ky == __FTL_SF_ISNAN) return __ftl_f128_add(x, y);
  if (ky == __FTL_SF_INFINITE && !__ftl_w_cmp1(x)) return __ftl_w_outcome('1', x);
  if (kx || ky) {
    grows = (kx == __FTL_SF_INFINITE || (!kx && __ftl_w_cmp1(x) > 0)) != __ftl_f128_signbit(y);
    r = __ftl_w_outcome(!grows ? '0' : kx == __FTL_SF_ZERO && !ky ? 'p' : 'i', x);
  } else if (__ftl_f128_signbit(x) && !__ftl_w_intkind(y)) {
    return __ftl_w_outcome('v', x);
  } else {
    struct __ftl_wide log = __ftl_w_logx(__ftl_w_abs(__ftl_w_from(x)));
    return __ftl_w_round_exp(__ftl_w_mul(__ftl_w_from(y), log), odd && __ftl_f128_signbit(x));
  }
  if (odd) r.hi |= x.hi & 1UL << 63;
  return r;
}
struct __ftl_f128 __ftl_f128_cbrt(struct __ftl_f128 x) {
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "xxx");
  return __ftl_w_round_exp(__ftl_w_div_int(__ftl_w_logx(__ftl_w_abs(__ftl_w_from(x))), 3), __ftl_f128_signbit(x));
}
struct __ftl_f128 __ftl_f128_hypot(struct __ftl_f128 x, struct __ftl_f128 y) {
  int kx = __ftl_w_kind(x), ky = __ftl_w_kind(y);
  struct __ftl_wide a = __ftl_w_from(x), b = __ftl_w_from(y);
  if (__ftl_f128_issignaling(x) || __ftl_f128_issignaling(y)) return __ftl_f128_add(x, y);
  if (kx == __FTL_SF_INFINITE || ky == __FTL_SF_INFINITE) return __ftl_w_outcome('i', x);
  if (kx == __FTL_SF_ISNAN || ky == __FTL_SF_ISNAN) return __ftl_f128_add(x, y);
  if (kx || ky) return __ftl_w_round_exact(__ftl_w_abs(kx ? b : a));
  if (a.e - b.e > 60 || b.e - a.e > 60) return __ftl_w_round_near(__ftl_w_abs(a.e > b.e ? a : b), 1);
  return __ftl_w_round_exact(__ftl_w_snap(__ftl_w_sqrt(__ftl_w_add(__ftl_w_sqr(a), __ftl_w_sqr(b))), 8));
}
struct __ftl_f128 __ftl_f128_sin(struct __ftl_f128 x) {
  struct __ftl_wide w = __ftl_w_from(x), s, c;
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "xvv");
  if (w.e < __FTL_W_TINY_EXP) return __ftl_w_round_near(w, 0);
  __ftl_w_trig(x, &s, &c);
  return __ftl_w_round(s);
}
struct __ftl_f128 __ftl_f128_cos(struct __ftl_f128 x) {
  struct __ftl_wide s, c;
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "1vv");
  __ftl_w_trig(x, &s, &c);
  return __ftl_w_round(c);
}
void __ftl_f128_sincos(struct __ftl_f128 x, struct __ftl_f128* s, struct __ftl_f128* c) {
  *s = __ftl_f128_sin(x), *c = __ftl_f128_cos(x);
}
struct __ftl_f128 __ftl_f128_tan(struct __ftl_f128 x) {
  struct __ftl_wide w = __ftl_w_from(x), s, c;
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "xvv");
  if (w.e < __FTL_W_TINY_TRIG_EXP) return __ftl_w_round_near(w, 1);
  __ftl_w_trig(x, &s, &c);
  return __ftl_w_round(__ftl_w_div(s, c));
}
static struct __ftl_wide __ftl_w_cofactor(struct __ftl_wide x) {
  return __ftl_w_sqrt(__ftl_w_mul(__ftl_w_sub(__ftl_w_one, x), __ftl_w_add(__ftl_w_one, x)));
}
struct __ftl_f128 __ftl_f128_asin(struct __ftl_f128 x) {
  struct __ftl_wide w = __ftl_w_from(x);
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "xvv");
  if (__ftl_w_cmp1(x) > 0) return __ftl_w_outcome('v', x);
  return w.e < __FTL_W_TINY_EXP ? __ftl_w_round_near(w, 1) : __ftl_w_round(__ftl_w_atan2(w, __ftl_w_cofactor(w)));
}
struct __ftl_f128 __ftl_f128_acos(struct __ftl_f128 x) {
  struct __ftl_wide w = __ftl_w_from(x);
  if (__ftl_w_kind(x) >= __FTL_SF_INFINITE) return __ftl_w_special(x, "xvv");
  if (__ftl_w_cmp1(x) > 0) return __ftl_w_outcome('v', x);
  return __ftl_w_round(__ftl_w_atan2(__ftl_w_cofactor(w), w));
}
struct __ftl_f128 __ftl_f128_atan2(struct __ftl_f128 y, struct __ftl_f128 x) {
  int kx = __ftl_w_kind(x), ky = __ftl_w_kind(y), left = __ftl_f128_signbit(x), eighths;
  struct __ftl_wide a = __ftl_w_from(y), b = __ftl_w_from(x), r;
  if (kx == __FTL_SF_ISNAN || ky == __FTL_SF_ISNAN) return __ftl_f128_add(x, y);
  if (kx || ky) {
    if (kx == __FTL_SF_INFINITE && ky == __FTL_SF_INFINITE) eighths = left ? 3 : 1;
    else if (ky == __FTL_SF_ZERO || kx == __FTL_SF_INFINITE) eighths = left ? 4 : 0;
    else eighths = 2;
    r = __ftl_w_scale(__ftl_w_mul(__ftl_w_int((unsigned long)eighths), __ftl_w_pi), -2);
    r.neg = __ftl_f128_signbit(y);
    return __ftl_w_round(r);
  }
  if (!left && a.e - b.e < __FTL_W_TINY_EXP) return __ftl_w_round_near(__ftl_w_snap(__ftl_w_div(a, b), 8), 0);
  return __ftl_w_round(__ftl_w_atan2(a, b));
}
struct __ftl_f128 __ftl_f128_atan(struct __ftl_f128 x) { return __ftl_f128_atan2(x, __ftl_w_outcome('1', x)); }
struct __ftl_f128 __ftl_f128_sinh(struct __ftl_f128 x) {
  struct __ftl_wide w = __ftl_w_from(x), u;
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "xxx");
  if (w.e < __FTL_W_TINY_EXP) return __ftl_w_round_near(w, 1);
  u = __ftl_w_expm1(__ftl_w_abs(w));
  u = __ftl_w_scale(__ftl_w_add(u, __ftl_w_div(u, __ftl_w_add(__ftl_w_one, u))), -1);
  u.neg = w.neg;
  return __ftl_w_round(u);
}
struct __ftl_f128 __ftl_f128_cosh(struct __ftl_f128 x) {
  struct __ftl_wide w = __ftl_w_from(x), e;
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "1ii");
  if (w.e < __FTL_W_TINY_EXP) return __ftl_w_round_near(__ftl_w_one, 1);
  e = __ftl_w_exp(__ftl_w_abs(w));
  return __ftl_w_round(__ftl_w_scale(__ftl_w_add(e, __ftl_w_inv(e)), -1));
}
struct __ftl_f128 __ftl_f128_tanh(struct __ftl_f128 x) {
  struct __ftl_wide w = __ftl_w_from(x), u, v;
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "x1n");
  if (w.e < __FTL_W_TINY_EXP) return __ftl_w_round_near(w, 0);
  u = __ftl_w_expm1(__ftl_w_scale(__ftl_w_abs(w), 1)), v = __ftl_w_inv(__ftl_w_add(__ftl_w_two, u));
  u = w.e < 0 ? __ftl_w_mul(u, v) : __ftl_w_sub(__ftl_w_one, __ftl_w_scale(v, 1));
  u.neg = w.neg;
  return __ftl_w_round(u);
}
struct __ftl_f128 __ftl_f128_asinh(struct __ftl_f128 x) {
  struct __ftl_wide w = __ftl_w_from(x), z = __ftl_w_sqr(w), u;
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "xxx");
  if (w.e < __FTL_W_TINY_EXP) return __ftl_w_round_near(w, 0);
  u = __ftl_w_div(z, __ftl_w_add(__ftl_w_one, __ftl_w_sqrt(__ftl_w_add(__ftl_w_one, z))));
  u = __ftl_w_log1p(__ftl_w_add(__ftl_w_abs(w), u));
  u.neg = w.neg;
  return __ftl_w_round(u);
}
struct __ftl_f128 __ftl_f128_acosh(struct __ftl_f128 x) {
  struct __ftl_wide u = __ftl_w_sub(__ftl_w_from(x), __ftl_w_one);
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "viv");
  if (u.neg) return __ftl_w_outcome('v', x);
  return __ftl_w_round(__ftl_w_log1p(__ftl_w_add(u, __ftl_w_sqrt(__ftl_w_mul(u, __ftl_w_add(u, __ftl_w_two))))));
}
struct __ftl_f128 __ftl_f128_atanh(struct __ftl_f128 x) {
  struct __ftl_wide w = __ftl_w_from(x), u;
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "xvv");
  if (__ftl_w_cmp1(x) >= 0) return __ftl_w_outcome(__ftl_w_cmp1(x) ? 'v' : 's', x);
  if (w.e < __FTL_W_TINY_EXP) return __ftl_w_round_near(w, 1);
  u = __ftl_w_abs(w);
  u = __ftl_w_scale(__ftl_w_log1p(__ftl_w_scale(__ftl_w_div(u, __ftl_w_sub(__ftl_w_one, u)), 1)), -1);
  u.neg = w.neg;
  return __ftl_w_round(u);
}
struct __ftl_f128 __ftl_f128_erf(struct __ftl_f128 x) {
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "x1n");
  return __ftl_w_round(__ftl_w_erf(__ftl_w_from(x)));
}
struct __ftl_f128 __ftl_f128_erfc(struct __ftl_f128 x) {
  struct __ftl_wide w = __ftl_w_from(x);
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "102");
  if (!w.neg && w.e >= 2) return __ftl_w_round(__ftl_w_erfc_tail(w));
  return __ftl_w_round(__ftl_w_sub(__ftl_w_one, __ftl_w_erf(w)));
}
struct __ftl_f128 __ftl_f128_tgamma(struct __ftl_f128 x) {
  struct __ftl_wide w = __ftl_w_from(x), shift, r;
  if (__ftl_w_kind(x)) return __ftl_w_special(x, "siv");
  if (w.neg && __ftl_w_intkind(x)) return __ftl_w_outcome('v', x);
  r = __ftl_w_exp(__ftl_w_stirling(w.neg ? __ftl_w_sub(__ftl_w_one, w) : w, &shift));
  if (!w.neg) {
    r = __ftl_w_div(r, shift);
    return __ftl_w_intkind(x) ? __ftl_w_round_exact(__ftl_w_snap(r, 26)) : __ftl_w_round(r);
  }
  r = __ftl_w_div(__ftl_w_mul(__ftl_w_reflection(x), shift), r);
  r.neg = __ftl_w_intkind(__ftl_f128_floor(x)) == 1;
  return __ftl_w_round(r);
}
struct __ftl_f128 __ftl_f128_lgamma_r(struct __ftl_f128 x, int* sign) {
  struct __ftl_wide w = __ftl_w_from(x), r;
  int kind = __ftl_w_kind(x), neg = __ftl_f128_signbit(x);
  *sign = kind == __FTL_SF_ZERO && neg ? -1 : 1;
  if (kind) return __ftl_w_special(x, "pii");
  if (!neg) return __ftl_w_round(__ftl_w_lgamma(w));
  if (__ftl_w_intkind(x)) return __ftl_w_outcome('p', x);
  if (__ftl_w_intkind(__ftl_f128_floor(x)) == 1) *sign = -1;
  r = __ftl_w_sub(__ftl_w_logx(__ftl_w_reflection(x)), __ftl_w_lgamma(__ftl_w_sub(__ftl_w_one, w)));
  return __ftl_w_round(r);
}
struct __ftl_f128 __ftl_f128_lgamma(struct __ftl_f128 x) {
  return __ftl_f128_lgamma_r(x, &signgam);
}
__FTL_CKERN(_Float128, f128, struct __ftl_cplxf128, __ftl_cf128_mk, __ftl_cmulf128, 0.693147180559945309417232121458176568f128, 1.57079632679489661923132169163975144f128, 11356, 40, 0x1p57f128, 0x1p16380f128, 0x1p-16300f128, 0x1p128f128, 0x1p-64f128, 0x1p-8000f128, 0x1p-57f128)
__FTL_CDIV(_Float128, f128, struct __ftl_cplxf128, __ftl_cf128_mk, 0x1.ffffffffffffffffffffffffffffp16382f128, 0x1p-16382f128, 0x1p-16268f128, 0x1p227f128, 227)
struct __ftl_cplxf128 __ftl_cdivf128(struct __ftl_cplxf128 z, struct __ftl_cplxf128 w) { return __ftl_cdiv_kf128(z.re, z.im, w.re, w.im); }
#undef __FTL_CKERNELS
_Float128 __ftl_f128_creal(struct __ftl_cplxf128 z) { return z.re; }
_Float128 __ftl_f128_cimag(struct __ftl_cplxf128 z) { return z.im; }
_Float128 __ftl_f128_cabs(struct __ftl_cplxf128 z) { return hypotf128(z.re, z.im); }
_Float128 __ftl_f128_carg(struct __ftl_cplxf128 z) { return atan2f128(z.im, z.re); }
struct __ftl_cplxf128 __ftl_f128_conj(struct __ftl_cplxf128 z) { return __ftl_cf128_conj(z); }
struct __ftl_cplxf128 __ftl_f128_cproj(struct __ftl_cplxf128 z) {
  return isinf(z.re) || isinf(z.im) ? __ftl_cf128_mk(__builtin_inf(), copysignf128(0, z.im)) : z;
}
struct __ftl_cplxf128 __ftl_f128_cpow(struct __ftl_cplxf128 z, struct __ftl_cplxf128 w) { return __ftl_ckf128(15, z, w); }
//@expand
#define __FTL_CWQ(n, op) \
  struct __ftl_cplxf128 __ftl_f128_##n(struct __ftl_cplxf128 z) { return __ftl_ckf128(op, z, z); }
__FTL_CWQ(cexp, 0)
__FTL_CWQ(clog, 1)
__FTL_CWQ(csqrt, 2)
__FTL_CWQ(csinh, 3)
__FTL_CWQ(ccosh, 4)
__FTL_CWQ(csin, 5)
__FTL_CWQ(ccos, 6)
__FTL_CWQ(ctanh, 7)
__FTL_CWQ(ctan, 8)
__FTL_CWQ(casinh, 9)
__FTL_CWQ(casin, 10)
__FTL_CWQ(cacos, 11)
__FTL_CWQ(cacosh, 12)
__FTL_CWQ(catanh, 13)
__FTL_CWQ(catan, 14)
