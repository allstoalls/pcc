// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

struct __ftl_sha256_ctx {
  unsigned int h[8];
  unsigned long n;
  unsigned char b[64];
};
#define __FTL_ROR32(x, k) ((x) >> (k) | (x) << (32 - (k)))
void __ftl_sha256_blocks(unsigned int* h, const unsigned char* p, unsigned long n) {
  static const unsigned int K[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98,
    0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786,
    0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8,
    0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
    0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819,
    0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a,
    0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7,
    0xc67178f2};
  for (; n; --n, p += 64) {
    unsigned int w[64], a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], k = h[7];
    for (int i = 0; i < 16; ++i)
      w[i] = (unsigned int)p[4 * i] << 24 | (unsigned int)p[4 * i + 1] << 16 | (unsigned int)p[4 * i + 2] << 8
          | p[4 * i + 3];
    for (int i = 16; i < 64; ++i) {
      unsigned int x = w[i - 15], y = w[i - 2];
      w[i] = w[i - 16] + w[i - 7] + (__FTL_ROR32(x, 7) ^ __FTL_ROR32(x, 18) ^ x >> 3)
          + (__FTL_ROR32(y, 17) ^ __FTL_ROR32(y, 19) ^ y >> 10);
    }
    for (int i = 0; i < 64; ++i) {
      unsigned int t = k + (__FTL_ROR32(e, 6) ^ __FTL_ROR32(e, 11) ^ __FTL_ROR32(e, 25)) + ((e & f) ^ (~e & g))
          + K[i] + w[i];
      unsigned int m = (__FTL_ROR32(a, 2) ^ __FTL_ROR32(a, 13) ^ __FTL_ROR32(a, 22)) + ((a & b) ^ (a & c) ^ (b & c));
      k = g, g = f, f = e, e = d + t, d = c, c = b, b = a, a = t + m;
    }
    h[0] += a, h[1] += b, h[2] += c, h[3] += d, h[4] += e, h[5] += f, h[6] += g, h[7] += k;
  }
}
void __ftl_sha256_init(struct __ftl_sha256_ctx* s) {
  static const unsigned int iv[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                                     0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
  for (int i = 0; i < 8; ++i) s->h[i] = iv[i];
  s->n = 0;
}
void __ftl_sha256_update(struct __ftl_sha256_ctx* s, const void* data, unsigned long len) {
  const unsigned char* p = (const unsigned char*)data;
  unsigned long used = s->n & 63;
  s->n += len;
  if (used) {
    unsigned long take = 64 - used < len ? 64 - used : len;
    for (unsigned long i = 0; i < take; ++i) s->b[used + i] = p[i];
    p += take, len -= take, used += take;
    if (used < 64) return;
    __ftl_sha256_blocks(s->h, s->b, 1);
  }
  __ftl_sha256_blocks(s->h, p, len >> 6);
  p += len & ~63UL;
  for (unsigned long i = 0; i < (len & 63); ++i) s->b[i] = p[i];
}
void __ftl_sha256_finish(struct __ftl_sha256_ctx* s, unsigned char* out) {
  unsigned long used = s->n & 63, bits = s->n * 8;
  s->b[used++] = 0x80;
  if (used > 56) {
    while (used < 64) s->b[used++] = 0;
    __ftl_sha256_blocks(s->h, s->b, 1);
    used = 0;
  }
  while (used < 56) s->b[used++] = 0;
  for (int i = 0; i < 8; ++i) s->b[56 + i] = (unsigned char)(bits >> (56 - 8 * i));
  __ftl_sha256_blocks(s->h, s->b, 1);
  for (int i = 0; i < 32; ++i) out[i] = (unsigned char)(s->h[i >> 2] >> (24 - 8 * (i & 3)));
}
void __ftl_sha256(const void* data, unsigned long len, unsigned char* out) {
  struct __ftl_sha256_ctx s;
  __ftl_sha256_init(&s);
  __ftl_sha256_update(&s, data, len);
  __ftl_sha256_finish(&s, out);
}
