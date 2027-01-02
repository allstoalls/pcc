// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

static unsigned int __ftl_crc_table[8][256];
static int __ftl_crc_ready;
static void __ftl_crc_start(void) {
  if (__atomic_load_n(&__ftl_crc_ready, __ATOMIC_ACQUIRE)) return;
  for (int i = 0; i < 256; ++i) {
    unsigned int c = i;
    for (int k = 0; k < 8; ++k) c = c >> 1 ^ (0xEDB88320u & -(c & 1));
    __atomic_store_n(&__ftl_crc_table[0][i], c, __ATOMIC_RELAXED);
  }
  for (int k = 1; k < 8; ++k)
    for (int i = 0; i < 256; ++i) {
      unsigned int c = __ftl_crc_table[k - 1][i];
      __atomic_store_n(&__ftl_crc_table[k][i], c >> 8 ^ __ftl_crc_table[0][c & 255], __ATOMIC_RELAXED);
    }
  __atomic_store_n(&__ftl_crc_ready, 1, __ATOMIC_RELEASE);
}
static unsigned int __ftl_crc_plain(unsigned int c, const unsigned char* p, unsigned long n) {
  for (; n >= 8; n -= 8, p += 8) {
    unsigned long w;
    memcpy(&w, p, 8);
    w ^= c, c = 0;
    for (int k = 0; k < 8; ++k) c ^= __ftl_crc_table[7 - k][w >> 8 * k & 255];
  }
  for (; n; --n) c = c >> 8 ^ __ftl_crc_table[0][(c ^ *p++) & 255];
  return c;
}
static const unsigned long __ftl_crc_ahead[4] = {0x154442bd4UL, 0x1c6e41596UL, 0x1751997d0UL, 0x0ccaa009eUL};
unsigned int __ftl_crc32(unsigned int c, const unsigned char* p, unsigned long n) {
  __ftl_crc_start();
  c = ~c;
#if defined(__x86_64__) || defined(__aarch64__)
  if (n >= 128 && __FTL_CPU_HAS(__FTL_CPU_AES)) {
    struct __ftl_v x[4], by64 = __ftl_v_load(__ftl_crc_ahead), by16 = __ftl_v_load(__ftl_crc_ahead + 2),
                         first = {{c, 0}};
    for (int i = 0; i < 4; ++i) x[i] = __ftl_v_load(p + 16 * i);
    x[0] = __ftl_v_xor(x[0], first);
    for (p += 64, n -= 64; n >= 64; p += 64, n -= 64)
      for (int i = 0; i < 4; ++i)
        x[i] =
            __ftl_v_xor(__ftl_v_xor(__ftl_v_mul_lo(x[i], by64), __ftl_v_mul_hi(x[i], by64)), __ftl_v_load(p + 16 * i));
    for (int i = 1; i < 4; ++i)
      x[i] = __ftl_v_xor(__ftl_v_xor(__ftl_v_mul_lo(x[i - 1], by16), __ftl_v_mul_hi(x[i - 1], by16)), x[i]);
    unsigned char rest[16];
    __ftl_v_store(rest, x[3]);
    c = __ftl_crc_plain(0, rest, 16);
  }
#endif
  return ~__ftl_crc_plain(c, p, n);
}
#define __FTL_XXH1 0x9E3779B185EBCA87UL
#define __FTL_XXH2 0xC2B2AE3D27D4EB4FUL
#define __FTL_XXH3 0x165667B19E3779F9UL
#define __FTL_XXH4 0x85EBCA77C2B2AE63UL
#define __FTL_XXH5 0x27D4EB2F165667C5UL
#define __FTL_ROL64(x, k) ((x) << (k) | (x) >> (64 - (k)))
#define __FTL_XXH_STEP(a, w) (__FTL_ROL64((a) + (w) * __FTL_XXH2, 31) * __FTL_XXH1)
struct __ftl_xxh64 {
  unsigned long v[4], n;
  unsigned char b[32];
};
void __ftl_xxh64_init(struct __ftl_xxh64* s) {
  *s = (struct __ftl_xxh64){{__FTL_XXH1 + __FTL_XXH2, __FTL_XXH2, 0, -__FTL_XXH1}, 0, {0}};
}
static const unsigned char* __ftl_xxh64_blocks(struct __ftl_xxh64* s, const unsigned char* p, unsigned long blocks) {
  unsigned long a = s->v[0], b = s->v[1], c = s->v[2], d = s->v[3], w[4];
  for (; blocks; --blocks, p += 32) {
    memcpy(w, p, 32);
    a = __FTL_XXH_STEP(a, w[0]), b = __FTL_XXH_STEP(b, w[1]), c = __FTL_XXH_STEP(c, w[2]), d = __FTL_XXH_STEP(d, w[3]);
  }
  s->v[0] = a, s->v[1] = b, s->v[2] = c, s->v[3] = d;
  return p;
}
void __ftl_xxh64_update(struct __ftl_xxh64* s, const unsigned char* p, unsigned long n) {
  unsigned long used = s->n & 31, take = 32 - used < n ? 32 - used : n;
  s->n += n;
  if (used) {
    memcpy(s->b + used, p, take);
    if (used + take < 32) return;
    __ftl_xxh64_blocks(s, s->b, 1), p += take, n -= take;
  }
  p = __ftl_xxh64_blocks(s, p, n / 32);
  memcpy(s->b, p, n % 32);
}
unsigned long __ftl_xxh64_final(const struct __ftl_xxh64* s) {
  unsigned long h = s->v[2] + __FTL_XXH5, w;
  unsigned int half;
  if (s->n >= 32) {
    h = __FTL_ROL64(s->v[0], 1) + __FTL_ROL64(s->v[1], 7) + __FTL_ROL64(s->v[2], 12) + __FTL_ROL64(s->v[3], 18);
    for (int i = 0; i < 4; ++i) h = (h ^ __FTL_XXH_STEP(0, s->v[i])) * __FTL_XXH1 + __FTL_XXH4;
  }
  h += s->n;
  unsigned long at = 0, n = s->n & 31;
  for (; at + 8 <= n; at += 8) {
    memcpy(&w, s->b + at, 8);
    h = __FTL_ROL64(h ^ __FTL_XXH_STEP(0, w), 27) * __FTL_XXH1 + __FTL_XXH4;
  }
  if (at + 4 <= n) {
    memcpy(&half, s->b + at, 4), at += 4;
    h = __FTL_ROL64(h ^ half * __FTL_XXH1, 23) * __FTL_XXH2 + __FTL_XXH3;
  }
  for (; at < n; ++at) h = __FTL_ROL64(h ^ s->b[at] * __FTL_XXH5, 11) * __FTL_XXH1;
  h = (h ^ h >> 33) * __FTL_XXH2;
  h = (h ^ h >> 29) * __FTL_XXH3;
  return h ^ h >> 32;
}
