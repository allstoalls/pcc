// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

static const unsigned long __ftl_keccak_rc[24] = {
    0x0000000000000001, 0x0000000000008082, 0x800000000000808a, 0x8000000080008000, 0x000000000000808b,
    0x0000000080000001, 0x8000000080008081, 0x8000000000008009, 0x000000000000008a, 0x0000000000000088,
    0x0000000080008009, 0x000000008000000a, 0x000000008000808b, 0x800000000000008b, 0x8000000000008089,
    0x8000000000008003, 0x8000000000008002, 0x8000000000000080, 0x000000000000800a, 0x800000008000000a,
    0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,};
static unsigned long __ftl_k_xor(unsigned long a, unsigned long b) { return a ^ b; }
static unsigned long __ftl_k_andn(unsigned long a, unsigned long b) { return ~a & b; }
static unsigned long __ftl_k_all(unsigned long a) { return a; }
#define __ftl_k_rol(x, k) ((x) << (k) | (x) >> (63 & (64 - (k))))
#define __FTL_KECCAK_ROW(P, a, e, o, s0, c0, r0, s1, c1, r1, s2, c2, r2, s3, c3, r3, s4, c4, r4) \
  b0 = P##xor(a[s0], d##c0), b1 = P##rol(P##xor(a[s1], d##c1), r1), b2 = P##rol(P##xor(a[s2], d##c2), r2); \
  b3 = P##rol(P##xor(a[s3], d##c3), r3), b4 = P##rol(P##xor(a[s4], d##c4), r4); \
  if (r0) b0 = P##rol(b0, r0); \
  e[o] = P##xor(b0, P##andn(b1, b2)), e[o + 1] = P##xor(b1, P##andn(b2, b3)), e[o + 2] = P##xor(b2, P##andn(b3, b4)); \
  e[o + 3] = P##xor(b3, P##andn(b4, b0)), e[o + 4] = P##xor(b4, P##andn(b0, b1));
#define __FTL_KECCAK_SUM(P, a, i) P##xor(P##xor(P##xor(a[i], a[i + 5]), P##xor(a[i + 10], a[i + 15])), a[i + 20])
#define __FTL_KECCAK_ROUND(T, P, a, e, i) { \
  T c0 = __FTL_KECCAK_SUM(P, a, 0), c1 = __FTL_KECCAK_SUM(P, a, 1), c2 = __FTL_KECCAK_SUM(P, a, 2); \
  T c3 = __FTL_KECCAK_SUM(P, a, 3), c4 = __FTL_KECCAK_SUM(P, a, 4), b0, b1, b2, b3, b4; \
  T d0 = P##xor(c4, P##rol(c1, 1)), d1 = P##xor(c0, P##rol(c2, 1)), d2 = P##xor(c1, P##rol(c3, 1)); \
  T d3 = P##xor(c2, P##rol(c4, 1)), d4 = P##xor(c3, P##rol(c0, 1)); \
  __FTL_KECCAK_ROW(P, a, e, 0, 0, 0, 0, 6, 1, 44, 12, 2, 43, 18, 3, 21, 24, 4, 14) \
  __FTL_KECCAK_ROW(P, a, e, 5, 3, 3, 28, 9, 4, 20, 10, 0, 3, 16, 1, 45, 22, 2, 61) \
  __FTL_KECCAK_ROW(P, a, e, 10, 1, 1, 1, 7, 2, 6, 13, 3, 25, 19, 4, 8, 20, 0, 18) \
  __FTL_KECCAK_ROW(P, a, e, 15, 4, 4, 27, 5, 0, 36, 11, 1, 10, 17, 2, 15, 23, 3, 56) \
  __FTL_KECCAK_ROW(P, a, e, 20, 2, 2, 62, 8, 3, 55, 14, 4, 39, 15, 0, 41, 21, 1, 2) \
  e[0] = P##xor(e[0], P##all(__ftl_keccak_rc[i])); }
#define __FTL_KECCAK(T, P, name) \
  __attribute__((noinline)) static void name(T* a) { \
    T e[25]; \
    for (int i = 0; i < 24; i += 2) { \
      __FTL_KECCAK_ROUND(T, P, a, e, i) \
      __FTL_KECCAK_ROUND(T, P, e, a, i + 1) \
    } \
  }
__FTL_KECCAK(unsigned long, __ftl_k_, __ftl_keccak)
#if defined(__x86_64__)
__FTL_V_OP(__ftl_w, __ftl_w_andn, 0xDF | __FTL_W_YMM)
static struct __ftl_w __ftl_w_all(unsigned long x) {
  struct __ftl_w r;
  __builtin_ftl_vsplat(8 | 256, &r, (long)x);
  return r;
}
#define __ftl_w_rol(x, k) ({ \
  struct __ftl_w y = x; \
  __ftl_w_xor(__ftl_w_shift(0x73, y, 6L, k), __ftl_w_shift(0x73, y, 2L, 64 - (k))); })
__FTL_KECCAK(struct __ftl_w, __ftl_w_, __ftl_w_keccak)
#endif
static void __ftl_keccak_4(struct __ftl_w* s, int count) {
#if defined(__x86_64__)
  if (count > 1 && __FTL_CPU_HAS(__FTL_CPU_AVX2)) {
    __ftl_w_keccak(s);
    return;
  }
#endif
  unsigned long a[25];
  for (int l = 0; l < count; ++l) {
    for (int i = 0; i < 25; ++i) a[i] = s[i].v[l];
    __ftl_keccak(a);
    for (int i = 0; i < 25; ++i) s[i].v[l] = a[i];
  }
  explicit_bzero(a, sizeof a);
}
static void __ftl_sha3_absorb(unsigned long* s, int rate, int pad, const void* in, unsigned long n, const void* more,
                              unsigned long m) {
  unsigned char* b = (unsigned char*)s;
  const unsigned char* p = (const unsigned char*)in;
  int at = 0;
  memset(s, 0, 200);
  for (int part = 0; part < 2; ++part, p = (const unsigned char*)more, n = m)
    while (n) {
      unsigned long word;
      if (!(at & 7) && n >= 8) memcpy(&word, p, 8), s[at / 8] ^= word, at += 8, p += 8, n -= 8;
      else b[at++] ^= *p++, --n;
      if (at == rate) __ftl_keccak(s), at = 0;
    }
  b[at] ^= (unsigned char)pad, b[rate - 1] ^= 0x80;
  __ftl_keccak(s);
}
static void __ftl_sha3(unsigned char* out, unsigned long size, int rate, int pad, const void* in, unsigned long n,
                       const void* more, unsigned long m) {
  unsigned long s[25];
  __ftl_sha3_absorb(s, rate, pad, in, n, more, m);
  for (;;) {
    unsigned long take = size < (unsigned long)rate ? size : (unsigned long)rate;
    memcpy(out, s, take);
    out += take, size -= take;
    if (!size) break;
    __ftl_keccak(s);
  }
  explicit_bzero(s, sizeof s);
}
#define __FTL_KEM_Q 3329
struct __ftl_poly { _Alignas(32) short c[256]; };
static const short __ftl_kem_zeta[128] = {
    -1044, -758, -359, -1517, 1493, 1422, 287, 202, -171, 622, 1577, 182, 962, -1202, -1474, 1468, 573, -1325, 264, 383,
    -829, 1458, -1602, -130, -681, 1017, 732, 608, -1542, 411, -205, -1571, 1223, -552, -1293, -282, 516, -320, -1618,
    126, -853, -271, 107, -247, -398, -1508, 448, 677, 652, 1015, 1491, -1544, -8, -666, -1162, 1469, -90, 830, -1421,
    -951, 961, -725, -1065, -1275, -1103, -1251, 422, -291, -246, -777, -1590, 418, 817, 1322, -1215, -874, -1185,
    -1510, -108, 958, 430, 871, 587, -460, 778, 1483, 644, 329, 1097, -1285, -136, 220, -1530, -854, -308, -1460, 555,
    1550, 177, 1574, 1159, -602, -872, -156, 603, -1465, 1218, -1187, -1278, -870, 996, 1522, 843, 105, -235, 1653,
    -147, 1119, 349, -75, 610, 384, -1335, -1659, 794, 478, 991, 1628,};
static const short __ftl_kem_back[127] = {
    1628, 991, 478, 794, -1659, -1335, 384, 610, -75, 349, 1119, -147, 1653, -235, 105, 843, 1522, 996, -870, -1278,
    -1187, 1218, -1465, 603, -156, -872, -602, 1159, 1574, 177, 1550, 555, -1460, -308, -854, -1530, 220, -136, -1285,
    1097, 329, 644, 1483, 778, -460, 587, 871, 430, 958, -108, -1510, -1185, -874, -1215, 1322, 817, 418, -1590, -777,
    -246, -291, 422, -1251, -1103, -1275, -1065, -725, 961, -951, -1421, 830, -90, 1469, -1162, -666, -8, -1544, 1491,
    1015, 652, 677, 448, -1508, -398, -247, 107, -271, -853, 126, -1618, -320, 516, -282, -1293, -552, 1223, -1571,
    -205, 411, -1542, 608, 732, 1017, -681, -130, -1602, 1458, -829, 383, 264, -1325, 573, 1468, -1474, -1202, 962, 182,
    1577, 622, -171, 202, 287, 1422, 1493, -1517, -359, -758,};
struct __ftl_s { short v[1]; };
#if defined(__FTL_CRYPTO_VEC)
#define __FTL_V_SHORTS(T, V_, L, W) \
  __FTL_V_OP(T, V_##add16, 0xFD | W) \
  __FTL_V_OP(T, V_##sub16, 0xF9 | W) \
  __FTL_V_OP(T, V_##mullo16, 0xD5 | W) \
  __FTL_V_OP(T, V_##mulhi16, 0xE5 | W) \
  __FTL_V_OP(T, V_##down10, 0x71 | 8192 | 4L << 24 | 4096 | 10L << 16 | W) \
  static struct T V_##all16(int x) { \
    struct T r; \
    __builtin_ftl_vsplat(L, &r, (long)((unsigned short)x * 65537u)); \
    return r; \
  }
__FTL_V_SHORTS(__ftl_v, __ftl_v_, 4, 0)
#if defined(__x86_64__)
__FTL_V_SHORTS(__ftl_w, __ftl_w_, 4 | 256, __FTL_W_YMM)
#endif
#else
static struct __ftl_s __ftl_s_load(const void* p) { return *(const struct __ftl_s*)p; }
static void __ftl_s_store(void* p, struct __ftl_s a) { *(struct __ftl_s*)p = a; }
static struct __ftl_s __ftl_s_all16(int x) { return (struct __ftl_s){{(short)x}}; }
static struct __ftl_s __ftl_s_add16(struct __ftl_s a, struct __ftl_s b) { return __ftl_s_all16(a.v[0] + b.v[0]); }
static struct __ftl_s __ftl_s_sub16(struct __ftl_s a, struct __ftl_s b) { return __ftl_s_all16(a.v[0] - b.v[0]); }
static struct __ftl_s __ftl_s_mullo16(struct __ftl_s a, struct __ftl_s b) { return __ftl_s_all16(a.v[0] * b.v[0]); }
static struct __ftl_s __ftl_s_mulhi16(struct __ftl_s a, struct __ftl_s b) {
  return __ftl_s_all16(a.v[0] * b.v[0] >> 16);
}
static struct __ftl_s __ftl_s_down10(struct __ftl_s a, struct __ftl_s b) { return __ftl_s_all16(a.v[0] >> 10); }
#endif
#define __FTL_KEM_KERNEL(T, V_, N) \
  static struct T V_##by(struct T b) { return V_##mullo16(b, V_##all16(-3327)); } \
  static struct T V_##times(struct T a, struct T b, struct T by) { \
    return V_##sub16(V_##mulhi16(a, b), V_##mulhi16(V_##mullo16(a, by), V_##all16(__FTL_KEM_Q))); \
  } \
  static struct T V_##reduce(struct T a) { \
    struct T t = V_##add16(V_##mulhi16(a, V_##all16(20159)), V_##all16(512)); \
    return V_##sub16(a, V_##mullo16(V_##down10(t, t), V_##all16(__FTL_KEM_Q))); \
  } \
  static void V_##layer(short* c, int rows, const short* zeta, int wide, int back) { \
    for (int i = 0; i < 16; i += N) { \
      struct T z = wide ? V_##load(zeta + i) : V_##all16(*zeta), by = V_##by(z); \
      for (short *p = c + i, *q = p + 16 * rows, *end = q; p < end; p += 16, q += 16) { \
        struct T a = V_##load(p), b = V_##load(q); \
        if (back) { \
          V_##store(p, V_##reduce(V_##add16(a, b))), V_##store(q, V_##times(V_##sub16(b, a), z, by)); \
        } else { \
          b = V_##times(b, z, by); \
          V_##store(p, V_##add16(a, b)), V_##store(q, V_##sub16(a, b)); \
        } \
      } \
    } \
  } \
  __attribute__((noinline)) static void V_##kem_ntt(struct __ftl_poly* p) { \
    const short* z = __ftl_kem_zeta + 1; \
    for (int len = 8; len; len >>= 1) \
      for (int i = 0; i < 16; i += 2 * len) V_##layer(p->c + 16 * i, len, z++, 0, 0); \
    __ftl_kem_turn(p); \
    for (int len = 8; len > 1; len >>= 1) \
      for (int i = 0; i < 16; i += 2 * len, z += 16) V_##layer(p->c + 16 * i, len, z, 1, 0); \
    for (int i = 0; i < 256; i += N) V_##store(p->c + i, V_##reduce(V_##load(p->c + i))); \
  } \
  __attribute__((noinline)) static void V_##kem_scale(struct __ftl_poly* p, int k, const struct __ftl_poly* e) { \
    struct T z = V_##all16(k), by = V_##by(z); \
    for (int i = 0; i < 256; i += N) \
      V_##store(p->c + i, V_##reduce(V_##add16(V_##times(V_##load(p->c + i), z, by), V_##load(e->c + i)))); \
  } \
  __attribute__((noinline)) static void V_##kem_back(struct __ftl_poly* p) { \
    const short* z = __ftl_kem_back; \
    for (int len = 2; len < 16; len <<= 1) \
      for (int i = 0; i < 16; i += 2 * len, z += 16) V_##layer(p->c + 16 * i, len, z, 1, 1); \
    __ftl_kem_turn(p); \
    for (int len = 1; len < 16; len <<= 1) \
      for (int i = 0; i < 16; i += 2 * len) V_##layer(p->c + 16 * i, len, z++, 0, 1); \
  } \
  __attribute__((noinline)) static void V_##kem_dot(struct __ftl_poly* r, const struct __ftl_poly* a, int step, \
                                                    const struct __ftl_poly* b) { \
    for (int i = 0; i < 256; i += (i + N) & 15 ? N : 16 + N) { \
      const short* zeta = __ftl_kem_zeta + 64 + (i >> 6) * 16 + (i & 15); \
      struct T low = V_##all16(0), high = low, cross = low, z = V_##load(zeta); \
      for (int k = 0; k < 3; ++k) { \
        struct T x0 = V_##load(a[k * step].c + i), x1 = V_##load(a[k * step].c + i + 16); \
        struct T y0 = V_##load(b[k].c + i), y1 = V_##load(b[k].c + i + 16), by0 = V_##by(y0), by1 = V_##by(y1); \
        low = V_##add16(low, V_##times(x0, y0, by0)), high = V_##add16(high, V_##times(x1, y1, by1)); \
        cross = V_##add16(cross, V_##add16(V_##times(x0, y1, by1), V_##times(x1, y0, by0))); \
      } \
      high = V_##times(high, z, V_##by(z)); \
      V_##store(r->c + i, V_##reduce(i & 32 ? V_##sub16(low, high) : V_##add16(low, high))); \
      V_##store(r->c + i + 16, V_##reduce(cross)); \
    } \
  }
#if defined(__FTL_CRYPTO_VEC)
__FTL_V_OP(__ftl_v, __ftl_v_low16, 0x61)
__FTL_V_OP(__ftl_v, __ftl_v_high16, 0x69)
static void __ftl_kem_turn(struct __ftl_poly* p) {
  struct __ftl_v s[4][8], t[8];
  for (int b = 0; b < 4; ++b) {
    for (int i = 0; i < 8; ++i) s[b][i] = __ftl_v_load(p->c + 128 * (b >> 1) + 8 * (b & 1) + 16 * i);
    for (int k = 0; k < 3; ++k) {
      for (int i = 0; i < 4; ++i)
        t[2 * i] = __ftl_v_low16(s[b][i], s[b][i + 4]), t[2 * i + 1] = __ftl_v_high16(s[b][i], s[b][i + 4]);
      for (int i = 0; i < 8; ++i) s[b][i] = t[i];
    }
  }
  for (int b = 0; b < 4; ++b)
    for (int i = 0; i < 8; ++i) __ftl_v_store(p->c + 128 * (b & 1) + 8 * (b >> 1) + 16 * i, s[b][i]);
}
__FTL_KEM_KERNEL(__ftl_v, __ftl_v_, 8)
#else
static void __ftl_kem_turn(struct __ftl_poly* p) {
  for (int i = 0; i < 256; ++i) {
    int j = i >> 4 | (i & 15) << 4;
    short t = p->c[i];
    if (i < j) p->c[i] = p->c[j], p->c[j] = t;
  }
}
__FTL_KEM_KERNEL(__ftl_s, __ftl_s_, 1)
#endif
#if defined(__x86_64__)
__FTL_KEM_KERNEL(__ftl_w, __ftl_w_, 16)
#define __FTL_KEM(f, ...) \
  (__FTL_CPU_HAS(__FTL_CPU_AVX2) ? __ftl_w_kem_##f(__VA_ARGS__) : __ftl_v_kem_##f(__VA_ARGS__))
#elif defined(__FTL_CRYPTO_VEC)
#define __FTL_KEM(f, ...) __ftl_v_kem_##f(__VA_ARGS__)
#else
#define __FTL_KEM(f, ...) __ftl_s_kem_##f(__VA_ARGS__)
#endif
static unsigned __ftl_kem_positive(int a) {
  a -= ((20159 * a + (1 << 25)) >> 26) * __FTL_KEM_Q;
  return (unsigned)(a + (a >> 31 & __FTL_KEM_Q));
}
static void __ftl_kem_start(struct __ftl_w* s, const unsigned char* seed, int rate) {
  memset(s, 0, 25 * sizeof *s);
  for (int i = 0; i < 4; ++i)
    for (int l = 0; l < 4; ++l) memcpy(&s[i].v[l], seed + 8 * i, 8), s[rate / 8 - 1].v[l] = 1UL << 63;
}
static void __ftl_kem_matrix(struct __ftl_poly* r, const unsigned char* rho) {
  struct __ftl_w s[25];
  unsigned long w[21];
  const unsigned char* b = (const unsigned char*)w;
  for (int at = 0; at < 9; at += 4, r += 4) {
    int n[4] = {0}, count = at < 8 ? 4 : 1, left = count;
    __ftl_kem_start(s, rho, 168);
    for (int l = 0; l < count; ++l) s[4].v[l] = (unsigned long)((at + l) % 3 | (at + l) / 3 << 8 | 31 << 16);
    while (left) {
      __ftl_keccak_4(s, count);
      for (int l = 0; l < count; ++l) {
        if (n[l] == 256) continue;
        for (int i = 0; i < 21; ++i) w[i] = s[i].v[l];
        short* c = r[l].c;
        int k = n[l];
        for (int i = 0; i < 168 && k < 256; i += 3) {
          int u = b[i] | (b[i + 1] & 15) << 8, v = b[i + 1] >> 4 | b[i + 2] << 4;
          c[k] = (short)u, k += u < __FTL_KEM_Q;
          if (k < 256) c[k] = (short)v, k += v < __FTL_KEM_Q;
        }
        n[l] = k;
        if (k == 256) __ftl_kem_turn(r + l), --left;
      }
    }
  }
}
static void __ftl_kem_noise(struct __ftl_poly* r, int count, const unsigned char* seed) {
  struct __ftl_w s[25];
  const unsigned long m = 0x5555555555555555UL, m2 = 0x3333333333333333UL;
  for (int at = 0; at < count; at += 4) {
    int lanes = count - at < 4 ? count - at : 4;
    __ftl_kem_start(s, seed, 136);
    for (int l = 0; l < lanes; ++l) s[4].v[l] = (unsigned long)((at + l) | 31 << 8);
    __ftl_keccak_4(s, lanes);
    for (int l = 0; l < lanes; ++l, ++r) {
      unsigned long w[16];
      const unsigned char* b = (const unsigned char*)w;
      for (int i = 0; i < 16; ++i) {
        unsigned long x = s[i].v[l], t = (x & m) + (x >> 1 & m);
        w[i] = (t & m2) + 4 * (m2 / 3) - (t >> 2 & m2);
      }
      for (int i = 0; i < 128; ++i) r->c[2 * i] = (short)((b[i] & 15) - 4), r->c[2 * i + 1] = (short)((b[i] >> 4) - 4);
      explicit_bzero(w, sizeof w);
    }
  }
  explicit_bzero(s, sizeof s);
}
static void __ftl_kem_pack12(unsigned char* out, struct __ftl_poly p) {
  __ftl_kem_turn(&p);
  for (int i = 0; i < 256; i += 2, out += 3) {
    unsigned a = __ftl_kem_positive(p.c[i]), b = __ftl_kem_positive(p.c[i + 1]);
    out[0] = (unsigned char)a, out[1] = (unsigned char)(a >> 8 | b << 4), out[2] = (unsigned char)(b >> 4);
  }
}
static int __ftl_kem_unpack12(struct __ftl_poly* p, const unsigned char* in) {
  int bad = 0;
  for (int i = 0; i < 256; i += 2, in += 3) {
    int a = in[0] | (in[1] & 15) << 8, b = in[1] >> 4 | in[2] << 4;
    bad |= (__FTL_KEM_Q - 1 - a) | (__FTL_KEM_Q - 1 - b);
    p->c[i] = (short)a, p->c[i + 1] = (short)b;
  }
  __ftl_kem_turn(p);
  return bad >= 0;
}
struct __ftl_mlkem768 {
  struct __ftl_poly a[3][3], t[3], s[3];
  unsigned char ek[1184], h[32], z[32];
};
__attribute__((noinline)) void __ftl_mlkem768_from(struct __ftl_mlkem768* k, const unsigned char* seeds,
                                                   const unsigned char* z) {
  struct __ftl_poly n[6];
  memcpy(k->ek + 1152, seeds, 32), memcpy(k->z, z, 32);
  __ftl_kem_matrix(k->a[0], seeds);
  __ftl_kem_noise(n, 6, seeds + 32);
  for (int i = 0; i < 6; ++i) __FTL_KEM(ntt, n + i);
  memcpy(k->s, n, sizeof k->s);
  for (int i = 0; i < 3; ++i) {
    __FTL_KEM(dot, &k->t[i], k->a[i], 1, k->s);
    __FTL_KEM(scale, &k->t[i], 1353, n + 3 + i);
    __ftl_kem_pack12(k->ek + 384 * i, k->t[i]);
  }
  __ftl_sha3(k->h, 32, 136, 6, k->ek, 1184, 0, 0);
  explicit_bzero(n, sizeof n);
}
void __ftl_mlkem768_key(struct __ftl_mlkem768* k, const unsigned char* seed) {
  unsigned char s[64], three = 3;
  __ftl_sha3(s, 64, 72, 6, seed, 32, &three, 1);
  __ftl_mlkem768_from(k, s, seed + 32);
  explicit_bzero(s, sizeof s);
}
int __ftl_mlkem768_public(struct __ftl_mlkem768* k, const unsigned char* ek) {
  int ok = 1;
  memcpy(k->ek, ek, 1184);
  for (int i = 0; i < 3; ++i) ok &= __ftl_kem_unpack12(&k->t[i], ek + 384 * i);
  if (!ok) return 0;
  __ftl_kem_matrix(k->a[0], k->ek + 1152);
  __ftl_sha3(k->h, 32, 136, 6, k->ek, 1184, 0, 0);
  return 1;
}
static void __ftl_kem_encrypt(const struct __ftl_mlkem768* k, unsigned char* c, const unsigned char* m,
                              const unsigned char* coins) {
  struct __ftl_poly n[7], u;
  __ftl_kem_noise(n, 7, coins);
  for (int i = 0; i < 3; ++i) __FTL_KEM(ntt, n + i);
  for (int i = 0; i < 4; ++i) {
    __FTL_KEM(dot, &u, i < 3 ? &k->a[0][i] : k->t, i < 3 ? 3 : 1, n);
    __FTL_KEM(back, &u);
    __FTL_KEM(scale, &u, 1441, n + 3 + i);
    if (i < 3) {
      for (int j = 0; j < 256; j += 4, c += 5) {
        unsigned long w = 0;
        for (int l = 0; l < 4; ++l)
          w |= ((((unsigned long)__ftl_kem_positive(u.c[j + l]) << 10) + 1665) * 1290167 >> 32 & 1023) << (10 * l);
        memcpy(c, &w, 5);
      }
    } else {
      for (int j = 0; j < 256; j += 2) {
        unsigned w = 0;
        for (int l = 0; l < 2; ++l) {
          int bit = -(m[j >> 3] >> ((j & 7) + l) & 1) & 1665;
          w |= (((__ftl_kem_positive(u.c[j + l] + bit) << 4) + 1665) * 80635u >> 28) << (4 * l);
        }
        *c++ = (unsigned char)w;
      }
    }
  }
  explicit_bzero(n, sizeof n), explicit_bzero(&u, sizeof u);
}
__attribute__((noinline)) void __ftl_mlkem768_encaps(const struct __ftl_mlkem768* k, unsigned char* c,
                                                     unsigned char* secret, const unsigned char* m) {
  unsigned char g[64];
  __ftl_sha3(g, 64, 72, 6, m, 32, k->h, 32);
  __ftl_kem_encrypt(k, c, m, g + 32);
  memcpy(secret, g, 32);
  explicit_bzero(g, sizeof g);
}
__attribute__((noinline)) void __ftl_mlkem768_decaps(const struct __ftl_mlkem768* k, unsigned char* secret,
                                                     const unsigned char* c) {
  static const struct __ftl_poly zero = {{0}};
  struct __ftl_poly u[3], w;
  unsigned char m[32] = {0}, g[64], again[1088];
  for (int i = 0; i < 3; ++i) {
    for (int j = 0; j < 256; j += 4) {
      unsigned long x = 0;
      memcpy(&x, c + 320 * i + j / 4 * 5, 5);
      for (int l = 0; l < 4; ++l) u[i].c[j + l] = (short)(((x >> (10 * l) & 1023) * __FTL_KEM_Q + 512) >> 10);
    }
    __FTL_KEM(ntt, u + i);
  }
  __FTL_KEM(dot, &w, k->s, 1, u);
  __FTL_KEM(back, &w);
  __FTL_KEM(scale, &w, 1441, &zero);
  for (int j = 0; j < 256; ++j) {
    int v = ((c[960 + j / 2] >> (4 * (j & 1)) & 15) * __FTL_KEM_Q + 8) >> 4;
    unsigned x = __ftl_kem_positive(v - w.c[j]);
    m[j >> 3] |= (unsigned char)((((x << 1) + 1665) * 80635u >> 28 & 1) << (j & 7));
  }
  __ftl_sha3(g, 64, 72, 6, m, 32, k->h, 32);
  __ftl_kem_encrypt(k, again, m, g + 32);
  __ftl_sha3(secret, 32, 136, 31, k->z, 32, c, 1088);
  unsigned char same = (unsigned char)(0 - __ftl_ct_equal(c, again, 1088));
  for (int i = 0; i < 32; ++i) secret[i] ^= same & (secret[i] ^ g[i]);
  explicit_bzero(u, sizeof u), explicit_bzero(&w, sizeof w), explicit_bzero(m, sizeof m), explicit_bzero(g, sizeof g);
}
