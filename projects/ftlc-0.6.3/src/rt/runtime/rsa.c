// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

static void __ftl_rsa_step(unsigned long* x, const unsigned long* d, unsigned long flip, int n) {
  unsigned long carry = flip & 1;
  for (int i = 0; i < n; ++i) {
    unsigned __int128 v = (unsigned __int128)x[i] + (d[i] ^ flip) + carry;
    x[i] = (unsigned long)v, carry = (unsigned long)(v >> 64);
  }
  x[n] += flip + carry;
}
static void __ftl_rsa_enter(unsigned long* r, const unsigned long* a, const unsigned long* m, int n) {
  unsigned long d[128], x[129];
  int k = __builtin_clzll(m[n - 1]);
  for (int i = n - 1; i >= 0; --i) {
    d[i] = m[i] << k | (i && k ? m[i - 1] >> (64 - k) : 0);
    x[i] = a[i] << k | (i && k ? a[i - 1] >> (64 - k) : 0);
  }
  unsigned long top = d[n - 1], inverse = (unsigned long)(((unsigned __int128)~top << 64 | ~0UL) / top);
  for (int step = 0; step < n; ++step) {
    memmove(x + 1, x, 8 * (unsigned long)n), x[0] = 0;
    unsigned long q = x[n] + (unsigned long)((unsigned __int128)inverse * x[n] >> 64), c = 0;
    for (int i = 0; i < n; ++i) {
      unsigned __int128 v = (unsigned __int128)q * d[i] + c;
      c = (unsigned long)(v >> 64) + (x[i] < (unsigned long)v), x[i] -= (unsigned long)v;
    }
    x[n] -= c;
    while ((long)x[n] < 0) __ftl_rsa_step(x, d, 0, n);
    while (x[n] || x[n - 1] > top) __ftl_rsa_step(x, d, ~0UL, n);
  }
  while (!__ftl_less(x, d, n)) __ftl_rsa_step(x, d, ~0UL, n);
  for (int i = 0; i < n; ++i) r[i] = x[i] >> k | (i < n - 1 && k ? x[i + 1] << (64 - k) : 0);
}
int __ftl_rsa_public(unsigned char* out, const unsigned char* modulus, unsigned long size, unsigned long e,
                     const unsigned char* sig) {
  unsigned long m[128], s[128], y[128];
  unsigned char b[1024];
  if (size < 256 || size > 1024 || !modulus[0] || !(modulus[size - 1] & 1) || e < 3 || !(e & 1)) return 0;
  int n = (int)((size + 7) / 8), pad = 8 * n - (int)size;
  memset(b, 0, sizeof b), memcpy(b + pad, modulus, size), __ftl_from_be(m, b, n);
  memset(b, 0, sizeof b), memcpy(b + pad, sig, size), __ftl_from_be(s, b, n);
  if (!__ftl_less(s, m, n)) return 0;
  unsigned long m0 = __ftl_mont_mod0(m[0]);
  __ftl_rsa_enter(y, s, m, n);
  unsigned long x[128];
  memcpy(x, y, sizeof x);
  for (int i = 62 - __builtin_clzll(e); i >= 0; --i) {
    __ftl_mont_mul(y, y, y, m, m0, n);
    if (e >> i & 1) __ftl_mont_mul(y, y, i ? x : s, m, m0, n);
  }
  __ftl_to_be(b, y, n);
  memcpy(out, b + pad, size);
  return 1;
}
