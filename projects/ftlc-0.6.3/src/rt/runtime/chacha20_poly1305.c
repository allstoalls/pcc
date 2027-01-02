// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#define __FTL_CHACHA_ROUNDS(QR) \
  for (int i = 0; i < 10; ++i) { \
    QR(0, 4, 8, 12) QR(1, 5, 9, 13) QR(2, 6, 10, 14) QR(3, 7, 11, 15) \
    QR(0, 5, 10, 15) QR(1, 6, 11, 12) QR(2, 7, 8, 13) QR(3, 4, 9, 14) \
  }
#if defined(__FTL_CRYPTO_VEC)
#define __FTL_CHACHA_QRV(V_, a, b, c, d) \
  x##a = V_##add32(x##a, x##b), x##d = V_##bytes(V_##xor(x##d, x##a), rot16); \
  x##c = V_##add32(x##c, x##d), x##b = V_##xor(x##b, x##c); \
  x##b = V_##or(V_##shl12(x##b, x##b), V_##shr20(x##b, x##b)); \
  x##a = V_##add32(x##a, x##b), x##d = V_##bytes(V_##xor(x##d, x##a), rot8); \
  x##c = V_##add32(x##c, x##d), x##b = V_##xor(x##b, x##c), x##b = V_##or(V_##shl7(x##b, x##b), V_##shr25(x##b, x##b));
#define __FTL_CHACHA_ROWS(T, V_, a, b, c, d) { \
    x##a = V_##add32(x##a, first[a]), x##b = V_##add32(x##b, first[b]); \
    x##c = V_##add32(x##c, first[c]), x##d = V_##add32(x##d, first[d]); \
    struct T t0 = V_##low32(x##a, x##b), t1 = V_##high32(x##a, x##b); \
    struct T t2 = V_##low32(x##c, x##d), t3 = V_##high32(x##c, x##d); \
    x##a = V_##low64(t0, t2), x##b = V_##high64(t0, t2), x##c = V_##low64(t1, t3), x##d = V_##high64(t1, t3); \
  }
#define __FTL_CHACHA_PUT_1(b, j, x) \
  __ftl_v_store(out + 64 * b + 16 * j, __ftl_v_xor(x, __ftl_v_load(in + 64 * b + 16 * j)));
#define __FTL_CHACHA_PUT_2(at, a) __ftl_w_store(out + at, __ftl_w_xor(a, __ftl_w_load(in + at)));
#define __FTL_CHACHA_PUTS_1(b, x, y, z, w) \
  __FTL_CHACHA_PUT_1(b, 0, x) __FTL_CHACHA_PUT_1(b, 1, y) __FTL_CHACHA_PUT_1(b, 2, z) __FTL_CHACHA_PUT_1(b, 3, w)
#define __FTL_CHACHA_PUTS_2(b, x, y, z, w) \
  __FTL_CHACHA_PUT_2(64 * b, __ftl_w_halves0(x, y)) __FTL_CHACHA_PUT_2(64 * b + 32, __ftl_w_halves0(z, w)) \
  __FTL_CHACHA_PUT_2(64 * b + 256, __ftl_w_halves1(x, y)) __FTL_CHACHA_PUT_2(64 * b + 288, __ftl_w_halves1(z, w))
#define __FTL_CHACHA_KERNEL(T, V_, N, ...) \
  __attribute__((noinline)) void V_##chacha20(unsigned char* out, const unsigned char* in, const unsigned int* key) { \
    static const struct T rot16 = {{__VA_ARGS__ 0x0504070601000302UL, 0x0D0C0F0E09080B0AUL}}; \
    static const struct T rot8 = {{__FTL_CHACHA_ROT8_##N 0x0605040702010003UL, 0x0E0D0C0F0A09080BUL}}; \
    struct T first[16]; \
    for (int i = 0; i < 16; ++i) first[i] = V_##all32(key[i]); \
    first[12] = V_##add32(first[12], V_##load(__ftl_chacha20_count)); \
    struct T x0 = first[0], x1 = first[1], x2 = first[2], x3 = first[3]; \
    struct T x4 = first[4], x5 = first[5], x6 = first[6], x7 = first[7]; \
    struct T x8 = first[8], x9 = first[9], x10 = first[10], x11 = first[11]; \
    struct T x12 = first[12], x13 = first[13], x14 = first[14], x15 = first[15]; \
    __FTL_CHACHA_ROUNDS(__FTL_CHACHA_QR_##N) \
    __FTL_CHACHA_ROWS(T, V_, 0, 1, 2, 3) __FTL_CHACHA_ROWS(T, V_, 4, 5, 6, 7) \
    __FTL_CHACHA_ROWS(T, V_, 8, 9, 10, 11) __FTL_CHACHA_ROWS(T, V_, 12, 13, 14, 15) \
    __FTL_CHACHA_PUTS_##N(0, x0, x4, x8, x12) __FTL_CHACHA_PUTS_##N(1, x1, x5, x9, x13) \
    __FTL_CHACHA_PUTS_##N(2, x2, x6, x10, x14) __FTL_CHACHA_PUTS_##N(3, x3, x7, x11, x15) \
    explicit_bzero(first, sizeof first); \
  }
static const _Alignas(32) unsigned int __ftl_chacha20_count[8] = {0, 1, 2, 3, 4, 5, 6, 7};
#define __FTL_CHACHA_ROT8_1
#define __FTL_CHACHA_ROT8_2 0x0605040702010003UL, 0x0E0D0C0F0A09080BUL,
#define __FTL_CHACHA_QR_1(a, b, c, d) __FTL_CHACHA_QRV(__ftl_v_, a, b, c, d)
#define __FTL_CHACHA_QR_2(a, b, c, d) __FTL_CHACHA_QRV(__ftl_w_, a, b, c, d)
__FTL_CHACHA_KERNEL(__ftl_v, __ftl_v_, 1, )
#if defined(__x86_64__)
__FTL_CHACHA_KERNEL(__ftl_w, __ftl_w_, 2, 0x0504070601000302UL, 0x0D0C0F0E09080B0AUL, )
#define __FTL_CHACHA_TURN(name, how) __FTL_V_OP(__ftl_w, name, 0x70 | 16384 | 4096 | how##L << 16 | __FTL_W_YMM)
__FTL_CHACHA_TURN(__ftl_w_turn1, 0x39)
__FTL_CHACHA_TURN(__ftl_w_turn2, 0x4E)
__FTL_CHACHA_TURN(__ftl_w_turn3, 0x93)
#define __FTL_CHACHA_TURNS(b, c, d, B, D) \
  x##b = __ftl_w_turn##B(x##b, x##b), x##c = __ftl_w_turn2(x##c, x##c), x##d = __ftl_w_turn##D(x##d, x##d);
#define __FTL_CHACHA_PAIR(b, x, y, z, w, n) \
  x = __ftl_w_add32(x, k0), y = __ftl_w_add32(y, k1), z = __ftl_w_add32(z, k2), w = __ftl_w_add32(w, n); \
  __FTL_CHACHA_PUT_2(128 * b, __ftl_w_halves0(x, y)) __FTL_CHACHA_PUT_2(128 * b + 32, __ftl_w_halves0(z, w)) \
  __FTL_CHACHA_PUT_2(128 * b + 64, __ftl_w_halves1(x, y)) __FTL_CHACHA_PUT_2(128 * b + 96, __ftl_w_halves1(z, w))
__attribute__((noinline)) void __ftl_w_chacha20_4(unsigned char* out, const unsigned char* in,
                                                  const unsigned int* key) {
  static const struct __ftl_w rot16 = {{0x0504070601000302UL, 0x0D0C0F0E09080B0AUL, 0x0504070601000302UL,
                                        0x0D0C0F0E09080B0AUL}};
  static const struct __ftl_w rot8 = {{0x0605040702010003UL, 0x0E0D0C0F0A09080BUL, 0x0605040702010003UL,
                                       0x0E0D0C0F0A09080BUL}};
  static const struct __ftl_w next[2] = {{{0, 0, 1, 0}}, {{2, 0, 3, 0}}};
  struct __ftl_w k0 = __ftl_w_twice(__ftl_v_load(key)), k1 = __ftl_w_twice(__ftl_v_load(key + 4));
  struct __ftl_w k2 = __ftl_w_twice(__ftl_v_load(key + 8)), k3 = __ftl_w_twice(__ftl_v_load(key + 12));
  struct __ftl_w n0 = __ftl_w_add32(k3, next[0]), n1 = __ftl_w_add32(k3, next[1]);
  struct __ftl_w x0 = k0, x1 = k1, x2 = k2, x3 = n0, x4 = k0, x5 = k1, x6 = k2, x7 = n1;
  for (int i = 0; i < 10; ++i) {
    __FTL_CHACHA_QR_2(0, 1, 2, 3) __FTL_CHACHA_QR_2(4, 5, 6, 7)
    __FTL_CHACHA_TURNS(1, 2, 3, 1, 3) __FTL_CHACHA_TURNS(5, 6, 7, 1, 3)
    __FTL_CHACHA_QR_2(0, 1, 2, 3) __FTL_CHACHA_QR_2(4, 5, 6, 7)
    __FTL_CHACHA_TURNS(1, 2, 3, 3, 1) __FTL_CHACHA_TURNS(5, 6, 7, 3, 1)
  }
  __FTL_CHACHA_PAIR(0, x0, x1, x2, x3, n0) __FTL_CHACHA_PAIR(1, x4, x5, x6, x7, n1)
}
#endif
#endif
#if defined(__x86_64__)
#define __FTL_Z(n) "%%zmm" #n
#define __FTL_CHACHA_HALF_Z(a, b, c, d, x, y) \
  "vpaddd " __FTL_Z(b) "," __FTL_Z(a) "," __FTL_Z(a) "\n vpxord " __FTL_Z(a) "," __FTL_Z(d) "," __FTL_Z(d) "\n" \
  "vprold $" x "," __FTL_Z(d) "," __FTL_Z(d) "\n vpaddd " __FTL_Z(d) "," __FTL_Z(c) "," __FTL_Z(c) "\n" \
  "vpxord " __FTL_Z(c) "," __FTL_Z(b) "," __FTL_Z(b) "\n vprold $" y "," __FTL_Z(b) "," __FTL_Z(b) "\n"
#define __FTL_CHACHA_4_Z(x, y, b0, b1, b2, b3, c0, c1, c2, c3, d0, d1, d2, d3) \
  __FTL_CHACHA_HALF_Z(0, b0, c0, d0, x, y) __FTL_CHACHA_HALF_Z(1, b1, c1, d1, x, y) \
  __FTL_CHACHA_HALF_Z(2, b2, c2, d2, x, y) __FTL_CHACHA_HALF_Z(3, b3, c3, d3, x, y)
#define __FTL_CHACHA_FIRST_Z(i, j) \
  "vpbroadcastd 4*" #i "(%[k])," __FTL_Z(j) "\n"
#define __FTL_CHACHA_ROWS_Z(a, b, c, d, A, B, C, D) \
  "vpaddd " __FTL_Z(A) "," __FTL_Z(a) "," __FTL_Z(a) "\n vpaddd " __FTL_Z(B) "," __FTL_Z(b) "," __FTL_Z(b) "\n" \
  "vpaddd " __FTL_Z(C) "," __FTL_Z(c) "," __FTL_Z(c) "\n vpaddd " __FTL_Z(D) "," __FTL_Z(d) "," __FTL_Z(d) "\n" \
  "vpunpckldq " __FTL_Z(b) "," __FTL_Z(a) "," __FTL_Z(A) "\n" \
  "vpunpckhdq " __FTL_Z(b) "," __FTL_Z(a) "," __FTL_Z(B) "\n" \
  "vpunpckldq " __FTL_Z(d) "," __FTL_Z(c) "," __FTL_Z(C) "\n" \
  "vpunpckhdq " __FTL_Z(d) "," __FTL_Z(c) "," __FTL_Z(D) "\n" \
  "vpunpcklqdq " __FTL_Z(C) "," __FTL_Z(A) "," __FTL_Z(a) "\n" \
  "vpunpckhqdq " __FTL_Z(C) "," __FTL_Z(A) "," __FTL_Z(b) "\n" \
  "vpunpcklqdq " __FTL_Z(D) "," __FTL_Z(B) "," __FTL_Z(c) "\n" \
  "vpunpckhqdq " __FTL_Z(D) "," __FTL_Z(B) "," __FTL_Z(d) "\n"
#define __FTL_CHACHA_PUT_Z(at, how, x, y) \
  "vshufi32x4 $" how "," __FTL_Z(y) "," __FTL_Z(x) ",%%zmm20\n" \
  "vpxord 64*(" #at ")(%[in]),%%zmm20,%%zmm20\n vmovdqu64 %%zmm20,64*(" #at ")(%[out])\n"
#define __FTL_CHACHA_PUTS_Z(at, a, b, c, d) \
  "vshufi32x4 $0x44," __FTL_Z(b) "," __FTL_Z(a) ",%%zmm16\n vshufi32x4 $0xee," __FTL_Z(b) "," __FTL_Z(a) ",%%zmm17\n" \
  "vshufi32x4 $0x44," __FTL_Z(d) "," __FTL_Z(c) ",%%zmm18\n vshufi32x4 $0xee," __FTL_Z(d) "," __FTL_Z(c) ",%%zmm19\n" \
  __FTL_CHACHA_PUT_Z(at, "0x88", 16, 18) __FTL_CHACHA_PUT_Z(at + 4, "0xdd", 16, 18) \
  __FTL_CHACHA_PUT_Z(at + 8, "0x88", 17, 19) __FTL_CHACHA_PUT_Z(at + 12, "0xdd", 17, 19)
__attribute__((noinline)) void __ftl_z_chacha20(unsigned char* out, const unsigned char* in, const unsigned int* key) {
  static const unsigned int count[16] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15};
  long n = 10;
  __asm__ volatile(
      __FTL_CHACHA_FIRST_Z(0, 16) __FTL_CHACHA_FIRST_Z(1, 17) __FTL_CHACHA_FIRST_Z(2, 18) __FTL_CHACHA_FIRST_Z(3, 19)
      __FTL_CHACHA_FIRST_Z(4, 20) __FTL_CHACHA_FIRST_Z(5, 21) __FTL_CHACHA_FIRST_Z(6, 22) __FTL_CHACHA_FIRST_Z(7, 23)
      __FTL_CHACHA_FIRST_Z(8, 24) __FTL_CHACHA_FIRST_Z(9, 25) __FTL_CHACHA_FIRST_Z(10, 26) __FTL_CHACHA_FIRST_Z(11, 27)
      __FTL_CHACHA_FIRST_Z(12, 28) __FTL_CHACHA_FIRST_Z(13, 29) __FTL_CHACHA_FIRST_Z(14, 30)
      __FTL_CHACHA_FIRST_Z(15, 31)
      "vpaddd (%[count]),%%zmm28,%%zmm28\n"
      "vmovdqa64 %%zmm16,%%zmm0\n vmovdqa64 %%zmm17,%%zmm1\n vmovdqa64 %%zmm18,%%zmm2\n vmovdqa64 %%zmm19,%%zmm3\n"
      "vmovdqa64 %%zmm20,%%zmm4\n vmovdqa64 %%zmm21,%%zmm5\n vmovdqa64 %%zmm22,%%zmm6\n vmovdqa64 %%zmm23,%%zmm7\n"
      "vmovdqa64 %%zmm24,%%zmm8\n vmovdqa64 %%zmm25,%%zmm9\n vmovdqa64 %%zmm26,%%zmm10\n vmovdqa64 %%zmm27,%%zmm11\n"
      "vmovdqa64 %%zmm28,%%zmm12\n vmovdqa64 %%zmm29,%%zmm13\n vmovdqa64 %%zmm30,%%zmm14\n vmovdqa64 %%zmm31,%%zmm15\n"
      "1:\n"
      __FTL_CHACHA_4_Z("16", "12", 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15)
      __FTL_CHACHA_4_Z("8", "7", 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15)
      __FTL_CHACHA_4_Z("16", "12", 5, 6, 7, 4, 10, 11, 8, 9, 15, 12, 13, 14)
      __FTL_CHACHA_4_Z("8", "7", 5, 6, 7, 4, 10, 11, 8, 9, 15, 12, 13, 14)
      "decq %[n]\n jne 1b\n"
      __FTL_CHACHA_ROWS_Z(0, 1, 2, 3, 16, 17, 18, 19) __FTL_CHACHA_ROWS_Z(4, 5, 6, 7, 20, 21, 22, 23)
      __FTL_CHACHA_ROWS_Z(8, 9, 10, 11, 24, 25, 26, 27) __FTL_CHACHA_ROWS_Z(12, 13, 14, 15, 28, 29, 30, 31)
      __FTL_CHACHA_PUTS_Z(0, 0, 4, 8, 12) __FTL_CHACHA_PUTS_Z(1, 1, 5, 9, 13)
      __FTL_CHACHA_PUTS_Z(2, 2, 6, 10, 14) __FTL_CHACHA_PUTS_Z(3, 3, 7, 11, 15)
      "vzeroupper\n"
      : [n] "+r"(n) : [k] "r"(key), [count] "r"(count), [in] "r"(in), [out] "r"(out) : __FTL_VEC_CLOBBERS);
}
#endif
#define __FTL_CHACHA_ROT(x, k) x = x << k | x >> (32 - k)
#define __FTL_CHACHA_QR(a, b, c, d) \
  x[a] += x[b], x[d] ^= x[a], __FTL_CHACHA_ROT(x[d], 16), x[c] += x[d], x[b] ^= x[c], __FTL_CHACHA_ROT(x[b], 12); \
  x[a] += x[b], x[d] ^= x[a], __FTL_CHACHA_ROT(x[d], 8), x[c] += x[d], x[b] ^= x[c], __FTL_CHACHA_ROT(x[b], 7);
__attribute__((noinline)) void __ftl_chacha20_c(unsigned char* out, const unsigned char* in, const unsigned int* key) {
  unsigned int x[16], w;
  memcpy(x, key, 64);
  __FTL_CHACHA_ROUNDS(__FTL_CHACHA_QR)
  for (int i = 0; i < 16; ++i) memcpy(&w, in + 4 * i, 4), w ^= x[i] + key[i], memcpy(out + 4 * i, &w, 4);
  explicit_bzero(x, sizeof x);
}
static void __ftl_chacha20_xor(unsigned char* out, const unsigned char* in, unsigned long n, unsigned int* key) {
#if defined(__x86_64__)
  if (__FTL_CPU_HAS(__FTL_CPU_AVX512))
    for (; n >= 1024; n -= 1024, in += 1024, out += 1024) __ftl_z_chacha20(out, in, key), key[12] += 16;
  if (__FTL_CPU_HAS(__FTL_CPU_AVX2)) {
    for (; n >= 512; n -= 512, in += 512, out += 512) __ftl_w_chacha20(out, in, key), key[12] += 8;
    for (; n >= 256; n -= 256, in += 256, out += 256) __ftl_w_chacha20_4(out, in, key), key[12] += 4;
  }
#endif
#if defined(__FTL_CRYPTO_VEC)
  if (!__FTL_CPU_HAS(__FTL_CPU_SCALAR))
    for (; n >= 256; n -= 256, in += 256, out += 256) __ftl_v_chacha20(out, in, key), key[12] += 4;
#endif
  for (; n; n -= 64, in += 64, out += 64) __ftl_chacha20_c(out, in, key), ++key[12];
}
struct __ftl_poly1305 {
  unsigned long r[3], r2[3], h[3], pad[2];
#if defined(__x86_64__)
  int lanes;
  _Alignas(64) unsigned long wide[80];
#endif
};
#define __FTL_POLY_ADD(h, t) \
  h##0 += (t)[0] & m44, h##1 += ((t)[0] >> 44 | (t)[1] << 20) & m44, h##2 += (t)[1] >> 24 | 1UL << 40
#define __FTL_POLY_MUL(d, op, a0, a1, a2, b) \
  d##0 op (unsigned __int128)(a0) * b##0 + (unsigned __int128)(a1) * (b##2 * 20) \
      + (unsigned __int128)(a2) * (b##1 * 20); \
  d##1 op (unsigned __int128)(a0) * b##1 + (unsigned __int128)(a1) * b##0 + (unsigned __int128)(a2) * (b##2 * 20); \
  d##2 op (unsigned __int128)(a0) * b##2 + (unsigned __int128)(a1) * b##1 + (unsigned __int128)(a2) * b##0
#define __FTL_POLY_CARRY(h, d) \
  c = (unsigned long)(d##0 >> 44), h##0 = (unsigned long)d##0 & m44, d##1 += c; \
  c = (unsigned long)(d##1 >> 44), h##1 = (unsigned long)d##1 & m44, d##2 += c; \
  c = (unsigned long)(d##2 >> 42), h##2 = (unsigned long)d##2 & m42, h##0 += c * 5; \
  c = h##0 >> 44, h##0 &= m44, h##1 += c
static void __ftl_poly1305_times(unsigned long* r, const unsigned long* a, const unsigned long* b) {
  const unsigned long m44 = (1UL << 44) - 1, m42 = (1UL << 42) - 1;
  unsigned long a0 = a[0], a1 = a[1], a2 = a[2], b0 = b[0], b1 = b[1], b2 = b[2], h0, h1, h2, c;
  unsigned __int128 d0, d1, d2;
  __FTL_POLY_MUL(d, =, a0, a1, a2, b);
  __FTL_POLY_CARRY(h, d);
  r[0] = h0, r[1] = h1 & m44, r[2] = h2 + (h1 >> 44);
}
void __ftl_poly1305_init(struct __ftl_poly1305* s, const unsigned char* key) {
  unsigned long k[4];
  memcpy(k, key, 32);
  s->r[0] = k[0] & 0xffc0fffffffUL;
  s->r[1] = (k[0] >> 44 | k[1] << 20) & 0xfffffc0ffffUL;
  s->r[2] = k[1] >> 24 & 0x00ffffffc0fUL;
  __ftl_poly1305_times(s->r2, s->r, s->r);
  s->h[0] = s->h[1] = s->h[2] = 0;
  s->pad[0] = k[2], s->pad[1] = k[3];
#if defined(__x86_64__)
  s->lanes = 0;
#endif
  explicit_bzero(k, sizeof k);
}
#if defined(__x86_64__)
#define __FTL_POLY_M(h, i, d) \
  "vpmuludq 32*(" i ")(%[t]),%%ymm" #h ",%%ymm10\n vpaddq %%ymm10,%%ymm" #d ",%%ymm" #d "\n"
#define __FTL_POLY_D(d, a, b, c, e, f) \
  "vpmuludq 32*(" a ")(%[t]),%%ymm0,%%ymm" #d "\n" __FTL_POLY_M(1, b, d) __FTL_POLY_M(2, c, d) __FTL_POLY_M(3, e, d) \
  __FTL_POLY_M(4, f, d)
#define __FTL_POLY_C(from, to) \
  "vpsrlq $26,%%ymm" #from ",%%ymm10\n vpand %%ymm15,%%ymm" #from ",%%ymm" #from "\n" \
  "vpaddq %%ymm10,%%ymm" #to ",%%ymm" #to "\n"
#define __FTL_POLY_TIMES(o) \
  __FTL_POLY_D(5, o "+0", o "+8", o "+7", o "+6", o "+5") __FTL_POLY_D(6, o "+1", o "+0", o "+8", o "+7", o "+6") \
  __FTL_POLY_D(7, o "+2", o "+1", o "+0", o "+8", o "+7") __FTL_POLY_D(8, o "+3", o "+2", o "+1", o "+0", o "+8") \
  __FTL_POLY_D(9, o "+4", o "+3", o "+2", o "+1", o "+0") __FTL_POLY_C(5, 6) __FTL_POLY_C(8, 9) __FTL_POLY_C(6, 7) \
  "vpsrlq $26,%%ymm9,%%ymm10\n vpand %%ymm15,%%ymm9,%%ymm9\n vpaddq %%ymm10,%%ymm5,%%ymm5\n" \
  "vpsllq $2,%%ymm10,%%ymm10\n vpaddq %%ymm10,%%ymm5,%%ymm5\n" \
  __FTL_POLY_C(7, 8) __FTL_POLY_C(5, 6) __FTL_POLY_C(8, 9) \
  "vmovdqa %%ymm5,%%ymm0\n vmovdqa %%ymm6,%%ymm1\n vmovdqa %%ymm7,%%ymm2\n vmovdqa %%ymm8,%%ymm3\n" \
  "vmovdqa %%ymm9,%%ymm4\n"
#define __FTL_POLY_LOAD \
  "vmovdqu (%[p]),%%ymm5\n vmovdqu 32(%[p]),%%ymm6\n addq $64,%[p]\n" \
  "vpunpcklqdq %%ymm6,%%ymm5,%%ymm7\n" \
  "vpunpckhqdq %%ymm6,%%ymm5,%%ymm8\n" \
  "vpand %%ymm15,%%ymm7,%%ymm9\n vpaddq %%ymm9,%%ymm0,%%ymm0\n" \
  "vpsrlq $26,%%ymm7,%%ymm9\n vpand %%ymm15,%%ymm9,%%ymm9\n vpaddq %%ymm9,%%ymm1,%%ymm1\n" \
  "vpsrlq $52,%%ymm7,%%ymm7\n vpsllq $12,%%ymm8,%%ymm9\n vpor %%ymm7,%%ymm9,%%ymm9\n" \
  "vpand %%ymm15,%%ymm9,%%ymm9\n vpaddq %%ymm9,%%ymm2,%%ymm2\n" \
  "vpsrlq $14,%%ymm8,%%ymm9\n vpand %%ymm15,%%ymm9,%%ymm9\n vpaddq %%ymm9,%%ymm3,%%ymm3\n" \
  "vpsrlq $40,%%ymm8,%%ymm8\n vpor %%ymm14,%%ymm8,%%ymm8\n vpaddq %%ymm8,%%ymm4,%%ymm4\n"
__attribute__((noinline)) static void __ftl_w_poly1305(unsigned long* h, const unsigned long* t, const unsigned char* p,
                                                       long n) {
  static const unsigned long m[2] = {(1UL << 26) - 1, 1UL << 24};
  __asm__ volatile(
      "vpbroadcastq (%[m]),%%ymm15\n vpbroadcastq 8(%[m]),%%ymm14\n vmovdqu (%[h]),%%ymm0\n vmovdqu 32(%[h]),%%ymm1\n"
      "vmovdqu 64(%[h]),%%ymm2\n vmovdqu 96(%[h]),%%ymm3\n vmovdqu 128(%[h]),%%ymm4\n"
      __FTL_POLY_LOAD "decq %[n]\n je 2f\n 1:\n" __FTL_POLY_TIMES("0") __FTL_POLY_LOAD "decq %[n]\n jne 1b\n"
      "2:\n" __FTL_POLY_TIMES("9")
      "vmovdqu %%ymm0,(%[h])\n vmovdqu %%ymm1,32(%[h])\n vmovdqu %%ymm2,64(%[h])\n vmovdqu %%ymm3,96(%[h])\n"
      "vmovdqu %%ymm4,128(%[h])\n vzeroupper\n"
      : [p] "+r"(p), [n] "+r"(n) : [h] "r"(h), [t] "r"(t), [m] "r"(m) : __FTL_VEC_CLOBBERS);
}
#define __FTL_POLY_M52(h, i, d, D) \
  "vpmadd52luq 64*(" i ")(%[t]),%%zmm" #h ",%%zmm" #d "\n vpmadd52huq 64*(" i ")(%[t]),%%zmm" #h ",%%zmm" #D "\n"
#define __FTL_POLY_D52(d, D, a, b, c) \
  "vpxorq %%zmm" #d ",%%zmm" #d ",%%zmm" #d "\n vpxorq %%zmm" #D ",%%zmm" #D ",%%zmm" #D "\n" \
  __FTL_POLY_M52(0, a, d, D) __FTL_POLY_M52(1, b, d, D) __FTL_POLY_M52(2, c, d, D)
#define __FTL_POLY_TIMES52(o) \
  __FTL_POLY_D52(3, 6, o "+0", o "+4", o "+3") __FTL_POLY_D52(4, 7, o "+1", o "+0", o "+4") \
  __FTL_POLY_D52(5, 8, o "+2", o "+1", o "+0") \
  "vpsllq $8,%%zmm6,%%zmm6\n vpsrlq $44,%%zmm3,%%zmm9\n vpandq %%zmm15,%%zmm3,%%zmm0\n" \
  "vpaddq %%zmm6,%%zmm4,%%zmm4\n vpaddq %%zmm9,%%zmm4,%%zmm4\n" \
  "vpsllq $8,%%zmm7,%%zmm7\n vpsrlq $44,%%zmm4,%%zmm9\n vpandq %%zmm15,%%zmm4,%%zmm1\n" \
  "vpaddq %%zmm7,%%zmm5,%%zmm5\n vpaddq %%zmm9,%%zmm5,%%zmm5\n" \
  "vpsllq $10,%%zmm8,%%zmm8\n vpsrlq $42,%%zmm5,%%zmm9\n vpandq %%zmm13,%%zmm5,%%zmm2\n" \
  "vpaddq %%zmm8,%%zmm9,%%zmm9\n vpaddq %%zmm9,%%zmm0,%%zmm0\n" \
  "vpsllq $2,%%zmm9,%%zmm9\n vpaddq %%zmm9,%%zmm0,%%zmm0\n" \
  "vpsrlq $44,%%zmm0,%%zmm9\n vpandq %%zmm15,%%zmm0,%%zmm0\n vpaddq %%zmm9,%%zmm1,%%zmm1\n"
#define __FTL_POLY_LOAD52 \
  "vmovdqu64 (%[p]),%%zmm3\n vmovdqu64 64(%[p]),%%zmm4\n addq $128,%[p]\n" \
  "vpunpcklqdq %%zmm4,%%zmm3,%%zmm5\n" \
  "vpunpckhqdq %%zmm4,%%zmm3,%%zmm6\n" \
  "vpandq %%zmm15,%%zmm5,%%zmm3\n vpaddq %%zmm3,%%zmm0,%%zmm0\n vpsrlq $44,%%zmm5,%%zmm5\n vpsllq $20,%%zmm6,%%zmm4\n" \
  "vporq %%zmm5,%%zmm4,%%zmm4\n vpandq %%zmm15,%%zmm4,%%zmm4\n vpaddq %%zmm4,%%zmm1,%%zmm1\n" \
  "vpsrlq $24,%%zmm6,%%zmm6\n vporq %%zmm14,%%zmm6,%%zmm6\n vpaddq %%zmm6,%%zmm2,%%zmm2\n"
__attribute__((noinline)) static void __ftl_z_poly1305(unsigned long* h, const unsigned long* t, const unsigned char* p,
                                                       long n) {
  static const unsigned long m[3] = {(1UL << 44) - 1, 1UL << 40, (1UL << 42) - 1};
  __asm__ volatile(
      "vpbroadcastq (%[m]),%%zmm15\n vpbroadcastq 8(%[m]),%%zmm14\n vpbroadcastq 16(%[m]),%%zmm13\n"
      "vmovdqu64 (%[h]),%%zmm0\n vmovdqu64 64(%[h]),%%zmm1\n vmovdqu64 128(%[h]),%%zmm2\n"
      __FTL_POLY_LOAD52 "decq %[n]\n je 2f\n 1:\n" __FTL_POLY_TIMES52("0") __FTL_POLY_LOAD52 "decq %[n]\n jne 1b\n"
      "2:\n" __FTL_POLY_TIMES52("5")
      "vmovdqu64 %%zmm0,(%[h])\n vmovdqu64 %%zmm1,64(%[h])\n vmovdqu64 %%zmm2,128(%[h])\n vzeroupper\n"
      : [p] "+r"(p), [n] "+r"(n) : [h] "r"(h), [t] "r"(t), [m] "r"(m) : __FTL_VEC_CLOBBERS);
}
static unsigned long __ftl_poly1305_limb(const unsigned long* h, int i) {
  const unsigned long m = (1UL << 26) - 1;
  return i == 0 ? h[0] & m : i == 1 ? (h[0] >> 26 | h[1] << 18) & m : i == 2 ? h[1] >> 8 & m
         : i == 3 ? (h[1] >> 34 | h[2] << 10) & m : h[2] >> 16;
}
static void __ftl_poly1305_powers(struct __ftl_poly1305* s) {
  int lanes = __FTL_CPU_HAS(__FTL_CPU_AVX512) ? 8 : 4;
  unsigned long r[9][3], *t = s->wide;
  memcpy(r[1], s->r, 24);
  for (int i = 2; i <= lanes; ++i) __ftl_poly1305_times(r[i], r[i - 1], s->r);
  for (int part = 0; part < 2; ++part)
    for (int e = 0; e < (lanes == 8 ? 5 : 9); ++e)
      for (int l = 0; l < lanes; ++l) {
        const unsigned long* from = r[part ? lanes - (l & 1) * lanes / 2 - l / 2 : lanes];
        if (lanes == 8) *t++ = e < 3 ? from[e] : 20 * from[e - 2];
        else *t++ = e < 5 ? __ftl_poly1305_limb(from, e) : 5 * __ftl_poly1305_limb(from, e - 4);
      }
  s->lanes = lanes;
  explicit_bzero(r, sizeof r);
}
static void __ftl_poly1305_wide(struct __ftl_poly1305* s, const unsigned char* p, unsigned long n) {
  const unsigned long m44 = (1UL << 44) - 1, m42 = (1UL << 42) - 1;
  if (!s->lanes) __ftl_poly1305_powers(s);
  unsigned long h[24] = {0}, v[5] = {0}, c;
  int ifma = s->lanes == 8, limbs = ifma ? 3 : 5;
  for (int i = 0; i < limbs; ++i) h[i * s->lanes] = ifma ? s->h[i] : __ftl_poly1305_limb(s->h, i);
  if (ifma) __ftl_z_poly1305(h, s->wide, p, (long)(n / 128));
  else __ftl_w_poly1305(h, s->wide, p, (long)(n / 64));
  for (int i = 0; i < limbs; ++i)
    for (int l = 0; l < s->lanes; ++l) v[i] += h[i * s->lanes + l];
  if (!ifma) {
    unsigned __int128 x = v[0] + ((unsigned __int128)v[1] << 26) + ((unsigned __int128)v[2] << 52)
                          + ((unsigned __int128)v[3] << 78);
    v[0] = (unsigned long)x & m44, v[1] = (unsigned long)(x >> 44) & m44;
    v[2] = (unsigned long)(x >> 88) + (v[4] << 16);
  }
  c = v[1] + (v[0] >> 44), v[2] += c >> 44;
  v[0] = (v[0] & m44) + (v[2] >> 42) * 5, v[1] = (c & m44) + (v[0] >> 44);
  s->h[0] = v[0] & m44, s->h[1] = v[1] & m44, s->h[2] = (v[2] & m42) + (v[1] >> 44);
}
#endif
__attribute__((noinline)) void __ftl_poly1305_update(struct __ftl_poly1305* s, const unsigned char* p,
                                                     unsigned long n) {
#if defined(__x86_64__)
  if (n >= 384 && __FTL_CPU_HAS(__FTL_CPU_AVX2)) {
    unsigned long whole = n & ~127UL;
    __ftl_poly1305_wide(s, p, whole);
    p += whole, n -= whole;
  }
#endif
  const unsigned long m44 = (1UL << 44) - 1, m42 = (1UL << 42) - 1;
  unsigned long r0 = s->r[0], r1 = s->r[1], r2 = s->r[2], q0 = s->r2[0], q1 = s->r2[1], q2 = s->r2[2];
  unsigned long h0 = s->h[0], h1 = s->h[1], h2 = s->h[2], c;
  unsigned __int128 d0, d1, d2;
  for (; n >= 32; p += 32, n -= 32) {
    unsigned long t[4], b0 = 0, b1 = 0, b2 = 0;
    memcpy(t, p, 32);
    __FTL_POLY_ADD(h, t);
    __FTL_POLY_ADD(b, (t + 2));
    __FTL_POLY_MUL(d, =, h0, h1, h2, q);
    __FTL_POLY_MUL(d, +=, b0, b1, b2, r);
    __FTL_POLY_CARRY(h, d);
  }
  while (n) {
    unsigned long t[2] = {0, 0};
    unsigned long take = n < 16 ? n : 16;
    memcpy(t, p, take);
    p += take, n -= take;
    __FTL_POLY_ADD(h, t);
    __FTL_POLY_MUL(d, =, h0, h1, h2, r);
    __FTL_POLY_CARRY(h, d);
  }
  s->h[0] = h0, s->h[1] = h1 & m44, s->h[2] = h2 + (h1 >> 44);
}
void __ftl_poly1305_finish(struct __ftl_poly1305* s, unsigned char* tag) {
  const unsigned long m44 = (1UL << 44) - 1, m42 = (1UL << 42) - 1;
  unsigned long h0 = s->h[0], h1 = s->h[1], h2 = s->h[2], g0, g1, g2, c, out[2];
  for (int i = 0; i < 2; ++i) {
    c = h1 >> 44, h1 &= m44, h2 += c;
    c = h2 >> 42, h2 &= m42, h0 += c * 5;
    c = h0 >> 44, h0 &= m44, h1 += c;
  }
  g0 = h0 + 5, c = g0 >> 44, g0 &= m44;
  g1 = h1 + c, c = g1 >> 44, g1 &= m44;
  g2 = h2 + c - (1UL << 42);
  c = (g2 >> 63) - 1;
  h0 = (h0 & ~c) | (g0 & c), h1 = (h1 & ~c) | (g1 & c), h2 = (h2 & ~c) | (g2 & c);
  unsigned __int128 v = (unsigned __int128)(h0 | h1 << 44) + s->pad[0];
  out[0] = (unsigned long)v;
  out[1] = (h1 >> 20 | h2 << 24) + s->pad[1] + (unsigned long)(v >> 64);
  memcpy(tag, out, 16);
}
void __ftl_chacha20_poly1305(const unsigned char* key, const unsigned char* nonce, const unsigned char* ad,
                             unsigned long adn, unsigned char* out, const unsigned char* in, unsigned long n,
                             unsigned char* tag, int open) {
  unsigned int k[16] = {0x61707865, 0x3320646e, 0x79622d32, 0x6b206574};
  unsigned char buf[1024];
  struct __ftl_poly1305 mac;
  unsigned long lens[2] = {adn, n};
  memcpy(k + 4, key, 32), memcpy(k + 13, nonce, 12);
  unsigned long first = n <= 960 ? n : n & 960;
  unsigned long batch = first > 192 && __FTL_CPU_HAS(__FTL_CPU_AVX512) ? 1024 : (first + 319) & ~255UL;
  memset(buf, 0, 64), memset(buf + 64 + first, 0, batch - 64 - first);
  if (first) memcpy(buf + 64, in, first);
  __ftl_chacha20_xor(buf, buf, batch, k);
  k[12] = 1 + (unsigned)first / 64;
  __ftl_poly1305_init(&mac, buf);
  if (adn) __ftl_poly1305_update(&mac, ad, adn);
  if (open) __ftl_poly1305_update(&mac, in, first);
  if (first) memcpy(out, buf + 64, first);
  if (!open) __ftl_poly1305_update(&mac, out, first);
  for (in += first, out += first, n -= first; n;) {
    unsigned long take = n < 4096 ? n : 4096, whole = take & ~63UL, tail = take & 63;
    if (open) __ftl_poly1305_update(&mac, in, take);
    __ftl_chacha20_xor(out, in, whole, k);
    if (tail) {
      memcpy(buf, in + whole, tail), __ftl_chacha20_xor(buf, buf, __FTL_CPU_HAS(__FTL_CPU_SCALAR) ? 64 : 256, k);
      memcpy(out + whole, buf, tail);
    }
    if (!open) __ftl_poly1305_update(&mac, out, take);
    in += take, out += take, n -= take;
  }
  __ftl_poly1305_update(&mac, (const unsigned char*)lens, 16);
  __ftl_poly1305_finish(&mac, tag);
  explicit_bzero(k, sizeof k), explicit_bzero(buf, sizeof buf), explicit_bzero(&mac, sizeof mac);
}
