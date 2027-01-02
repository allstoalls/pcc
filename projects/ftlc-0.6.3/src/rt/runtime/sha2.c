// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

struct __ftl_sha256_ctx {
  unsigned int h[8];
  unsigned long n;
  unsigned char b[64];
};
struct __ftl_sha512_ctx {
  unsigned long h[8];
  unsigned long n;
  unsigned char b[128];
};
static const unsigned int __ftl_sha256_k[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};
static const unsigned long __ftl_sha512_k[80] = {
    0x428a2f98d728ae22UL, 0x7137449123ef65cdUL, 0xb5c0fbcfec4d3b2fUL, 0xe9b5dba58189dbbcUL, 0x3956c25bf348b538UL,
    0x59f111f1b605d019UL, 0x923f82a4af194f9bUL, 0xab1c5ed5da6d8118UL, 0xd807aa98a3030242UL, 0x12835b0145706fbeUL,
    0x243185be4ee4b28cUL, 0x550c7dc3d5ffb4e2UL, 0x72be5d74f27b896fUL, 0x80deb1fe3b1696b1UL, 0x9bdc06a725c71235UL,
    0xc19bf174cf692694UL, 0xe49b69c19ef14ad2UL, 0xefbe4786384f25e3UL, 0x0fc19dc68b8cd5b5UL, 0x240ca1cc77ac9c65UL,
    0x2de92c6f592b0275UL, 0x4a7484aa6ea6e483UL, 0x5cb0a9dcbd41fbd4UL, 0x76f988da831153b5UL, 0x983e5152ee66dfabUL,
    0xa831c66d2db43210UL, 0xb00327c898fb213fUL, 0xbf597fc7beef0ee4UL, 0xc6e00bf33da88fc2UL, 0xd5a79147930aa725UL,
    0x06ca6351e003826fUL, 0x142929670a0e6e70UL, 0x27b70a8546d22ffcUL, 0x2e1b21385c26c926UL, 0x4d2c6dfc5ac42aedUL,
    0x53380d139d95b3dfUL, 0x650a73548baf63deUL, 0x766a0abb3c77b2a8UL, 0x81c2c92e47edaee6UL, 0x92722c851482353bUL,
    0xa2bfe8a14cf10364UL, 0xa81a664bbc423001UL, 0xc24b8b70d0f89791UL, 0xc76c51a30654be30UL, 0xd192e819d6ef5218UL,
    0xd69906245565a910UL, 0xf40e35855771202aUL, 0x106aa07032bbd1b8UL, 0x19a4c116b8d2d0c8UL, 0x1e376c085141ab53UL,
    0x2748774cdf8eeb99UL, 0x34b0bcb5e19b48a8UL, 0x391c0cb3c5c95a63UL, 0x4ed8aa4ae3418acbUL, 0x5b9cca4f7763e373UL,
    0x682e6ff3d6b2b8a3UL, 0x748f82ee5defb2fcUL, 0x78a5636f43172f60UL, 0x84c87814a1f0ab72UL, 0x8cc702081a6439ecUL,
    0x90befffa23631e28UL, 0xa4506cebde82bde9UL, 0xbef9a3f7b2c67915UL, 0xc67178f2e372532bUL, 0xca273eceea26619cUL,
    0xd186b8c721c0c207UL, 0xeada7dd6cde0eb1eUL, 0xf57d4f7fee6ed178UL, 0x06f067aa72176fbaUL, 0x0a637dc5a2c898a6UL,
    0x113f9804bef90daeUL, 0x1b710b35131c471bUL, 0x28db77f523047d84UL, 0x32caab7b40c72493UL, 0x3c9ebe0a15c9bebcUL,
    0x431d67c49c100d4cUL, 0x4cc5d4becb3e42b6UL, 0x597f299cfc657e2aUL, 0x5fcb6fab3ad6faecUL, 0x6c44198c4a475817UL};
#define __FTL_ROR32(x, k) ((x) >> (k) | (x) << (32 - (k)))
#define __FTL_ROR64(x, k) ((x) >> (k) | (x) << (64 - (k)))
#define __FTL_SHA_T(a, b, c, d, e, f, g, h, S0, S1, in) \
  t = h + S1(e) + (g ^ (e & (f ^ g))) + (in), d += t, h = t + S0(a) + ((a & b) | (c & (a | b)))
#define __FTL_SHA_8(R, i) \
  R(a, b, c, d, e, f, g, h, i); R(h, a, b, c, d, e, f, g, i + 1); R(g, h, a, b, c, d, e, f, i + 2); \
  R(f, g, h, a, b, c, d, e, i + 3); R(e, f, g, h, a, b, c, d, i + 4); R(d, e, f, g, h, a, b, c, i + 5); \
  R(c, d, e, f, g, h, a, b, i + 6); R(b, c, d, e, f, g, h, a, i + 7)
#define __FTL_SHA_W(i, s0, s1) (w[(i) & 15] += s1(w[((i) + 14) & 15]) + w[((i) + 9) & 15] + s0(w[((i) + 1) & 15]))
#define __FTL_SHA256_A(x) (__FTL_ROR32(x, 2) ^ __FTL_ROR32(x, 13) ^ __FTL_ROR32(x, 22))
#define __FTL_SHA256_E(x) (__FTL_ROR32(x, 6) ^ __FTL_ROR32(x, 11) ^ __FTL_ROR32(x, 25))
#define __FTL_SHA256_U(x) (__FTL_ROR32(x, 7) ^ __FTL_ROR32(x, 18) ^ (x) >> 3)
#define __FTL_SHA256_V(x) (__FTL_ROR32(x, 17) ^ __FTL_ROR32(x, 19) ^ (x) >> 10)
#define __FTL_SHA256_R0(a, b, c, d, e, f, g, h, i) \
  __FTL_SHA_T(a, b, c, d, e, f, g, h, __FTL_SHA256_A, __FTL_SHA256_E, __ftl_sha256_k[i] + w[i])
#define __FTL_SHA256_R1(a, b, c, d, e, f, g, h, i) \
  __FTL_SHA_T(a, b, c, d, e, f, g, h, __FTL_SHA256_A, __FTL_SHA256_E, \
              __ftl_sha256_k[i] + __FTL_SHA_W(i, __FTL_SHA256_U, __FTL_SHA256_V))
#define __FTL_SHA512_A(x) (__FTL_ROR64(x, 28) ^ __FTL_ROR64(x, 34) ^ __FTL_ROR64(x, 39))
#define __FTL_SHA512_E(x) (__FTL_ROR64(x, 14) ^ __FTL_ROR64(x, 18) ^ __FTL_ROR64(x, 41))
#define __FTL_SHA512_U(x) (__FTL_ROR64(x, 1) ^ __FTL_ROR64(x, 8) ^ (x) >> 7)
#define __FTL_SHA512_V(x) (__FTL_ROR64(x, 19) ^ __FTL_ROR64(x, 61) ^ (x) >> 6)
#define __FTL_SHA512_R0(a, b, c, d, e, f, g, h, i) \
  __FTL_SHA_T(a, b, c, d, e, f, g, h, __FTL_SHA512_A, __FTL_SHA512_E, __ftl_sha512_k[i] + w[i])
#define __FTL_SHA512_R1(a, b, c, d, e, f, g, h, i) \
  __FTL_SHA_T(a, b, c, d, e, f, g, h, __FTL_SHA512_A, __FTL_SHA512_E, \
              __ftl_sha512_k[i] + __FTL_SHA_W(i, __FTL_SHA512_U, __FTL_SHA512_V))
#define __FTL_SHA_PLAIN(bits, T, swap, rounds) \
  __attribute__((noinline)) void __ftl_sha##bits##_blocks_c(T* s, const unsigned char* p, unsigned long n) { \
    for (T w[16], t; n; --n, p += sizeof w) { \
      T a = s[0], b = s[1], c = s[2], d = s[3], e = s[4], f = s[5], g = s[6], h = s[7]; \
      memcpy(w, p, sizeof w); \
      for (int i = 0; i < 16; ++i) w[i] = swap(w[i]); \
      __FTL_SHA_8(__FTL_SHA##bits##_R0, 0); \
      __FTL_SHA_8(__FTL_SHA##bits##_R0, 8); \
      for (int i = 16; i < rounds; i += 8) { __FTL_SHA_8(__FTL_SHA##bits##_R1, i); } \
      s[0] += a, s[1] += b, s[2] += c, s[3] += d, s[4] += e, s[5] += f, s[6] += g, s[7] += h; \
    } \
  }
__FTL_SHA_PLAIN(256, unsigned int, __builtin_bswap32, 64)
__FTL_SHA_PLAIN(512, unsigned long, __builtin_bswap64, 80)
#if defined(__x86_64__)
#define __FTL_SHA_BMI_ROUND(q, e1, e2, e3, a1, a2, a3, at, a, b, d, e, f, g, h, T, U, V) \
  "add" q " " at "(%[w]), " h "\n mov" q " " f ", " U "\n and" q " " e ", " U "\n add" q " " U ", " h "\n" \
  "andn" q " " g ", " e ", " U "\n add" q " " U ", " h "\n rorx" q " $" e1 ", " e ", " T "\n" \
  "rorx" q " $" e2 ", " e ", " U "\n xor" q " " T ", " U "\n rorx" q " $" e3 ", " e ", " T "\n" \
  "xor" q " " U ", " T "\n add" q " " T ", " h "\n add" q " " h ", " d "\n" \
  "rorx" q " $" a1 ", " a ", " T "\n rorx" q " $" a2 ", " a ", " U "\n xor" q " " T ", " U "\n" \
  "rorx" q " $" a3 ", " a ", " T "\n xor" q " " U ", " T "\n mov" q " " b ", " U "\n xor" q " " a ", " U "\n" \
  "and" q " " U ", " V "\n xor" q " " b ", " V "\n add" q " " V ", " h "\n add" q " " T ", " h "\n"
#define __FTL_SHA_BMI_8(...) __FTL_SHA_BMI_8X(__VA_ARGS__)
#define __FTL_SHA_BMI_8X(R, a, b, c, d, e, f, g, h, U, V, i0, i1, i2, i3, i4, i5, i6, i7) \
  R(i0, a, b, d, e, f, g, h, U, V) R(i1, h, a, c, d, e, f, g, V, U) R(i2, g, h, b, c, d, e, f, U, V) \
  R(i3, f, g, a, b, c, d, e, V, U) R(i4, e, f, h, a, b, c, d, U, V) R(i5, d, e, g, h, a, b, c, V, U) \
  R(i6, c, d, f, g, h, a, b, U, V) R(i7, b, c, e, f, g, h, a, V, U)
#define __FTL_SHA256_BMI(at, a, b, d, e, f, g, h, U, V) \
  __FTL_SHA_BMI_ROUND("l", "25", "11", "6", "22", "13", "2", at, a, b, d, e, f, g, h, "%k[t]", U, V)
#define __FTL_SHA512_BMI(at, a, b, d, e, f, g, h, U, V) \
  __FTL_SHA_BMI_ROUND("q", "41", "18", "14", "39", "34", "28", at, a, b, d, e, f, g, h, "%[t]", U, V)
#define __FTL_SHA_W_OP(name, enc) __FTL_V_OP(__ftl_w, name, enc | __FTL_W_YMM)
__FTL_SHA_W_OP(__ftl_w_add64, 0xD4)
__FTL_SHA_W_OP(__ftl_w_next32, 0x0F | 512 | 4096 | 4L << 16)
__FTL_SHA_W_OP(__ftl_w_next64, 0x0F | 512 | 4096 | 8L << 16)
__FTL_SHA_W_OP(__ftl_w_pairs0, 0x70 | 16384 | 4096 | 0x50L << 16)
__FTL_SHA_W_OP(__ftl_w_pairs1, 0x70 | 16384 | 4096 | 0xFAL << 16)
#define __FTL_SHA_ROR(op, bits, x, k) __ftl_w_xor(__ftl_w_shift(op, x, 2L, k), __ftl_w_shift(op, x, 6L, bits - k))
#define __FTL_SHA_MIX(op, bits, x, i, j, k) \
  __ftl_w_xor(__ftl_w_xor(__FTL_SHA_ROR(op, bits, x, i), __FTL_SHA_ROR(op, bits, x, j)), __ftl_w_shift(op, x, 2L, k))
static struct __ftl_w __ftl_sha512_next(struct __ftl_w a, struct __ftl_w b, struct __ftl_w e, struct __ftl_w f,
                                        struct __ftl_w h) {
  b = __ftl_w_next64(b, a);
  a = __ftl_w_add64(__ftl_w_add64(a, __ftl_w_next64(f, e)), __FTL_SHA_MIX(0x73, 64, b, 1, 8, 7));
  return __ftl_w_add64(a, __FTL_SHA_MIX(0x73, 64, h, 19, 61, 6));
}
static struct __ftl_w __ftl_sha256_sigma(struct __ftl_w x, const unsigned long* pick) {
  struct __ftl_w r = __ftl_w_xor(__ftl_w_shift(0x73, x, 2L, 17), __ftl_w_shift(0x73, x, 2L, 19));
  return __ftl_w_bytes(__ftl_w_xor(r, __ftl_w_shift(0x72, x, 2L, 10)), __ftl_w_load(pick));
}
static struct __ftl_w __ftl_sha256_next(struct __ftl_w a, struct __ftl_w b, struct __ftl_w c, struct __ftl_w d) {
  static const unsigned long low[4] = {0x0B0A090803020100UL, ~0UL, 0x0B0A090803020100UL, ~0UL};
  static const unsigned long high[4] = {~0UL, 0x0B0A090803020100UL, ~0UL, 0x0B0A090803020100UL};
  b = __ftl_w_next32(b, a);
  a = __ftl_w_add32(__ftl_w_add32(a, __ftl_w_next32(d, c)), __FTL_SHA_MIX(0x72, 32, b, 7, 18, 3));
  a = __ftl_w_add32(a, __ftl_sha256_sigma(__ftl_w_pairs1(d, d), low));
  return __ftl_w_add32(a, __ftl_sha256_sigma(__ftl_w_pairs0(a, a), high));
}
#define __FTL_SHA_ROUNDS(P, R, I0, I1, at) \
  v = b ^ c; \
  __asm__ volatile(__FTL_SHA_BMI_8(R, P "[a]", P "[b]", P "[c]", P "[d]", P "[e]", P "[f]", P "[g]", P "[h]", \
                                   P "[u]", P "[v]", I0()) \
                   __FTL_SHA_BMI_8(R, P "[a]", P "[b]", P "[c]", P "[d]", P "[e]", P "[f]", P "[g]", P "[h]", \
                                   P "[u]", P "[v]", I1()) \
                   : [a] "+r"(a), [b] "+r"(b), [c] "+r"(c), [d] "+r"(d), [e] "+r"(e), [f] "+r"(f), \
                     [g] "+r"(g), [h] "+r"(h), [t] "=&r"(t), [u] "=&r"(u), [v] "+r"(v) \
                   : [w] "r"(at) : "cc", "memory")
#define __FTL_SHA_WIDE(name, T, P, V_add, K, size, rounds, lanes, swap0, swap1, next, R, I0, I1) \
  __attribute__((noinline)) static void name(T* s, const unsigned char* p, unsigned long n) { \
    static const unsigned long swap[4] = {swap0, swap1, swap0, swap1}; \
    const struct __ftl_w reverse = __ftl_w_load(swap); \
    struct __ftl_w w[size / 16], k[rounds / lanes]; \
    while (n) { \
      int two = n > 1; \
      for (int i = 0; i < size / 16; ++i) { \
        struct __ftl_w x = __ftl_w_widen(__ftl_v_load(p + 16 * i)); \
        x = __ftl_w_halves0(x, __ftl_w_widen(__ftl_v_load(p + size * two + 16 * i))); \
        w[i] = __ftl_w_bytes(x, reverse); \
      } \
      for (int one = 0; one <= two; ++one) { \
        T a = s[0], b = s[1], c = s[2], d = s[3], e = s[4], f = s[5], g = s[6], h = s[7], t, u, v; \
        for (int i = 0; i < rounds / 16; ++i) { \
          if (i && !one) next \
          for (int j = 0; j < size / 16 && !one; ++j) \
            k[i * size / 16 + j] = V_add(w[j], __ftl_w_twice(__ftl_v_load(K + 16 * i + lanes * j))); \
          __FTL_SHA_ROUNDS(P, R, I0, I1, (const char*)k + 2 * size * i + 16 * one); \
        } \
        s[0] += a, s[1] += b, s[2] += c, s[3] += d, s[4] += e, s[5] += f, s[6] += g, s[7] += h; \
      } \
      p += size << two, n -= 1 + two; \
    } \
  }
#define __FTL_SHA256_AT0() "0", "4", "8", "12", "32", "36", "40", "44"
#define __FTL_SHA256_AT1() "64", "68", "72", "76", "96", "100", "104", "108"
#define __FTL_SHA512_AT0() "0", "8", "32", "40", "64", "72", "96", "104"
#define __FTL_SHA512_AT1() "128", "136", "160", "168", "192", "200", "224", "232"
#define __FTL_SHA256_NEXT \
  w[0] = __ftl_sha256_next(w[0], w[1], w[2], w[3]), w[1] = __ftl_sha256_next(w[1], w[2], w[3], w[0]), \
  w[2] = __ftl_sha256_next(w[2], w[3], w[0], w[1]), w[3] = __ftl_sha256_next(w[3], w[0], w[1], w[2]);
#define __FTL_SHA512_NEXT \
  for (int j = 0; j < 8; ++j) \
    w[j] = __ftl_sha512_next(w[j], w[(j + 1) & 7], w[(j + 4) & 7], w[(j + 5) & 7], w[(j + 7) & 7]);
__FTL_SHA_WIDE(__ftl_sha256_blocks_w, unsigned int, "%k", __ftl_w_add32, __ftl_sha256_k, 64, 64, 4,
               0x0405060700010203UL, 0x0C0D0E0F08090A0BUL, __FTL_SHA256_NEXT, __FTL_SHA256_BMI, __FTL_SHA256_AT0,
               __FTL_SHA256_AT1)
__FTL_SHA_WIDE(__ftl_sha512_blocks_w, unsigned long, "%", __ftl_w_add64, __ftl_sha512_k, 128, 80, 2,
               0x0001020304050607UL, 0x08090A0B0C0D0E0FUL, __FTL_SHA512_NEXT, __FTL_SHA512_BMI, __FTL_SHA512_AT0,
               __FTL_SHA512_AT1)
#define __FTL_SHA512_LOAD_Z(i) \
  "vmovdqu 16*" #i "(%[p]), %%xmm8\n vinserti128 $1, 16*" #i "+128(%[p]), %%ymm8, %%ymm8\n" \
  "vmovdqu 16*" #i "+256(%[p]), %%xmm9\n vinserti128 $1, 16*" #i "+384(%[p]), %%ymm9, %%ymm9\n" \
  "vinserti64x4 $1, %%ymm9, %%zmm8, %%zmm8\n vpshufb %%zmm11, %%zmm8, %%zmm" #i "\n"
#define __FTL_SHA512_KEY_Z(i) \
  "vbroadcasti32x4 16*" #i "(%[k]), %%zmm8\n vpaddq %%zmm8, %%zmm" #i ", %%zmm8\n vmovdqu64 %%zmm8, 64*" #i "(%[w])\n"
#define __FTL_SHA512_MIX_Z(a, x, i, j, k) \
  "vprorq $" #i ", " x ", %%zmm9\n vprorq $" #j ", " x ", %%zmm10\n vpsrlq $" #k ", " x ", %%zmm8\n" \
  "vpternlogq $0x96, %%zmm9, %%zmm10, %%zmm8\n vpaddq %%zmm8, " a ", " a "\n"
#define __FTL_SHA512_NEXT_Z(a, b, e, f, h) \
  "vpalignr $8, %%zmm" #e ", %%zmm" #f ", %%zmm9\n vpalignr $8, %%zmm" #a ", %%zmm" #b ", %%zmm8\n" \
  "vpaddq %%zmm9, %%zmm" #a ", %%zmm" #a "\n" \
  __FTL_SHA512_MIX_Z("%%zmm" #a, "%%zmm8", 1, 8, 7) __FTL_SHA512_MIX_Z("%%zmm" #a, "%%zmm" #h, 19, 61, 6)
#define __FTL_SHA512_AT_Z0() "0", "8", "64", "72", "128", "136", "192", "200"
#define __FTL_SHA512_AT_Z1() "256", "264", "320", "328", "384", "392", "448", "456"
__attribute__((noinline)) static void __ftl_sha512_blocks_z(unsigned long* s, const unsigned char* p, unsigned long n) {
  static const unsigned long swap[2] = {0x0001020304050607UL, 0x08090A0B0C0D0E0FUL};
  _Alignas(64) unsigned long w[320];
  for (; n > 3; n -= 4, p += 512) {
    const unsigned long* k = __ftl_sha512_k;
    unsigned long *to = w, left = 5;
    __asm__ volatile(
        "vbroadcasti32x4 (%[swap]), %%zmm11\n" __FTL_V_8(__FTL_SHA512_LOAD_Z)
        "1:\n" __FTL_V_8(__FTL_SHA512_KEY_Z) "addq $128, %[k]\n addq $512, %[w]\n subq $1, %[left]\n je 2f\n"
        __FTL_SHA512_NEXT_Z(0, 1, 4, 5, 7) __FTL_SHA512_NEXT_Z(1, 2, 5, 6, 0) __FTL_SHA512_NEXT_Z(2, 3, 6, 7, 1)
        __FTL_SHA512_NEXT_Z(3, 4, 7, 0, 2) __FTL_SHA512_NEXT_Z(4, 5, 0, 1, 3) __FTL_SHA512_NEXT_Z(5, 6, 1, 2, 4)
        __FTL_SHA512_NEXT_Z(6, 7, 2, 3, 5) __FTL_SHA512_NEXT_Z(7, 0, 3, 4, 6) "jmp 1b\n 2:\n vzeroupper\n"
        : [k] "+r"(k), [w] "+r"(to), [left] "+r"(left)
        : [p] "r"(p), [swap] "r"(swap)
        : "xmm0", "xmm1", "xmm2", "xmm3", "xmm4", "xmm5", "xmm6", "xmm7", "xmm8", "xmm9", "xmm10", "xmm11", "cc",
          "memory");
    for (const unsigned long* one = w; one < w + 8; one += 2) {
      unsigned long a = s[0], b = s[1], c = s[2], d = s[3], e = s[4], f = s[5], g = s[6], h = s[7], t, u, v;
      for (const unsigned long* at = one; at < w + 320; at += 64) {
        __FTL_SHA_ROUNDS("%", __FTL_SHA512_BMI, __FTL_SHA512_AT_Z0, __FTL_SHA512_AT_Z1, at);
      }
      s[0] += a, s[1] += b, s[2] += c, s[3] += d, s[4] += e, s[5] += f, s[6] += g, s[7] += h;
    }
  }
  if (n) __ftl_sha512_blocks_w(s, p, n);
}
#define __FTL_SHA_NI4(at, a) \
  "movdqu " at "(%[k]), %%xmm0\n paddd " a ", %%xmm0\n sha256rnds2 %%xmm1, %%xmm2\n" \
  "pshufd $0x0e, %%xmm0, %%xmm0\n sha256rnds2 %%xmm2, %%xmm1\n"
#define __FTL_SHA_NI4W(at, a, b, c, d) \
  __FTL_SHA_NI4(at, a) "movdqa " d ", %%xmm7\n palignr $4, " c ", %%xmm7\n sha256msg1 " b ", " a "\n" \
  "paddd %%xmm7, " a "\n sha256msg2 " d ", " a "\n"
#define __FTL_SHA_NI16W(a0, a1, a2, a3) \
  __FTL_SHA_NI4W(a0, "%%xmm3", "%%xmm4", "%%xmm5", "%%xmm6") \
  __FTL_SHA_NI4W(a1, "%%xmm4", "%%xmm5", "%%xmm6", "%%xmm3") \
  __FTL_SHA_NI4W(a2, "%%xmm5", "%%xmm6", "%%xmm3", "%%xmm4") __FTL_SHA_NI4W(a3, "%%xmm6", "%%xmm3", "%%xmm4", "%%xmm5")
__attribute__((noinline)) void __ftl_sha256_blocks_ni(unsigned int* h, const unsigned char* p, unsigned long n) {
  static const unsigned long swap[2] = {0x0405060700010203UL, 0x0c0d0e0f08090a0bUL};
  if (!n) return;
  if (__FTL_CPU_HAS(__FTL_CPU_AVX))
    __asm__ volatile("vzeroupper" : : : "xmm0", "xmm1", "xmm2", "xmm3", "xmm4", "xmm5", "xmm6", "xmm7", "xmm8",
                     "xmm9", "xmm10", "xmm11", "xmm12", "xmm13", "xmm14", "xmm15");
  __asm__ volatile(
      "movdqu (%[h]), %%xmm3\n movdqu 16(%[h]), %%xmm2\n movdqu (%[swap]), %%xmm8\n"
      "pshufd $0xb1, %%xmm3, %%xmm3\n pshufd $0x1b, %%xmm2, %%xmm2\n"
      "movdqa %%xmm3, %%xmm1\n palignr $8, %%xmm2, %%xmm1\n pblendw $0xf0, %%xmm3, %%xmm2\n"
      "1:\n movdqa %%xmm1, %%xmm9\n movdqa %%xmm2, %%xmm10\n"
      "movdqu (%[p]), %%xmm3\n movdqu 16(%[p]), %%xmm4\n movdqu 32(%[p]), %%xmm5\n movdqu 48(%[p]), %%xmm6\n"
      "pshufb %%xmm8, %%xmm3\n pshufb %%xmm8, %%xmm4\n pshufb %%xmm8, %%xmm5\n pshufb %%xmm8, %%xmm6\n"
      __FTL_SHA_NI16W("0", "16", "32", "48")
      __FTL_SHA_NI16W("64", "80", "96", "112")
      __FTL_SHA_NI16W("128", "144", "160", "176")
      __FTL_SHA_NI4("192", "%%xmm3") __FTL_SHA_NI4("208", "%%xmm4")
      __FTL_SHA_NI4("224", "%%xmm5") __FTL_SHA_NI4("240", "%%xmm6")
      "paddd %%xmm9, %%xmm1\n paddd %%xmm10, %%xmm2\n addq $64, %[p]\n subq $1, %[n]\n jne 1b\n"
      "pshufd $0x1b, %%xmm1, %%xmm1\n pshufd $0xb1, %%xmm2, %%xmm2\n"
      "movdqa %%xmm1, %%xmm3\n pblendw $0xf0, %%xmm2, %%xmm1\n palignr $8, %%xmm3, %%xmm2\n"
      "movdqu %%xmm1, (%[h])\n movdqu %%xmm2, 16(%[h])\n"
      : [p] "+r"(p), [n] "+r"(n)
      : [h] "r"(h), [k] "r"(__ftl_sha256_k), [swap] "r"(swap)
      : "xmm0", "xmm1", "xmm2", "xmm3", "xmm4", "xmm5", "xmm6", "xmm7", "xmm8", "xmm9", "xmm10", "cc", "memory");
}
#elif defined(__aarch64__)
#define __FTL_SHA_OP3(name, opc) \
  static struct __ftl_v name(struct __ftl_v a, struct __ftl_v b, struct __ftl_v c) { \
    struct __ftl_v r; \
    __builtin_ftl_vop3(__FTL_V_NEON(0, opc, 15), &r, &a, &b, &c); \
    return r; \
  }
__FTL_SHA_OP3(__ftl_sha_h, 0)
__FTL_SHA_OP3(__ftl_sha_h2, 1)
__FTL_SHA_OP3(__ftl_sha_su1, 2)
__FTL_V_OP(__ftl_v, __ftl_sha_su0, __FTL_V_NEON(0, 2, 30))
__attribute__((noinline)) void __ftl_sha256_blocks_ni(unsigned int* h, const unsigned char* p, unsigned long n) {
  static const struct __ftl_v swap = {{0x0405060700010203UL, 0x0c0d0e0f08090a0bUL}};
  struct __ftl_v x = __ftl_v_load(h), y = __ftl_v_load(h + 4);
  for (; n; --n, p += 64) {
    struct __ftl_v x0 = x, y0 = y, m[4];
    for (int i = 0; i < 4; ++i) m[i] = __ftl_v_bytes(__ftl_v_load(p + 16 * i), swap);
    for (int i = 0; i < 16; ++i) {
      struct __ftl_v k = __ftl_v_add32(m[i & 3], __ftl_v_load(__ftl_sha256_k + 4 * i)), t = x;
      x = __ftl_sha_h(x, y, k), y = __ftl_sha_h2(y, t, k);
      m[i & 3] = __ftl_sha_su1(__ftl_sha_su0(m[i & 3], m[(i + 1) & 3]), m[(i + 2) & 3], m[(i + 3) & 3]);
    }
    x = __ftl_v_add32(x, x0), y = __ftl_v_add32(y, y0);
  }
  __ftl_v_store(h, x), __ftl_v_store(h + 4, y);
}
#endif
void __ftl_sha256_blocks(unsigned int* h, const unsigned char* p, unsigned long n) {
#if defined(__FTL_CRYPTO_VEC)
  if (__FTL_CPU_HAS(__FTL_CPU_SHA)) {
    __ftl_sha256_blocks_ni(h, p, n);
    return;
  }
#endif
#if defined(__x86_64__)
  if (__FTL_CPU_HAS(__FTL_CPU_AVX2) && __FTL_CPU_HAS(__FTL_CPU_BMI2)) {
    __ftl_sha256_blocks_w(h, p, n);
    return;
  }
#endif
  __ftl_sha256_blocks_c(h, p, n);
}
static void __ftl_sha512_blocks(unsigned long* h, const unsigned char* p, unsigned long n) {
#if defined(__x86_64__)
  if (__FTL_CPU_HAS(__FTL_CPU_AVX2) && __FTL_CPU_HAS(__FTL_CPU_BMI2)) {
    if (n > 3 && __FTL_CPU_HAS(__FTL_CPU_AVX512)) __ftl_sha512_blocks_z(h, p, n);
    else __ftl_sha512_blocks_w(h, p, n);
    return;
  }
#endif
  __ftl_sha512_blocks_c(h, p, n);
}
void __ftl_sha256_init(struct __ftl_sha256_ctx* s) {
  static const unsigned int iv[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                                     0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
  memcpy(s->h, iv, 32);
  s->n = 0;
}
void __ftl_sha384_init(struct __ftl_sha512_ctx* s) {
  static const unsigned long iv[8] = {0xcbbb9d5dc1059ed8UL, 0x629a292a367cd507UL, 0x9159015a3070dd17UL,
                                      0x152fecd8f70e5939UL, 0x67332667ffc00b31UL, 0x8eb44a8768581511UL,
                                      0xdb0c2e0d64f98fa7UL, 0x47b5481dbefa4fa4UL};
  memcpy(s->h, iv, 64);
  s->n = 0;
}
void __ftl_sha512_init(struct __ftl_sha512_ctx* s) {
  static const unsigned long iv[8] = {0x6a09e667f3bcc908UL, 0xbb67ae8584caa73bUL, 0x3c6ef372fe94f82bUL,
                                      0xa54ff53a5f1d36f1UL, 0x510e527fade682d1UL, 0x9b05688c2b3e6c1fUL,
                                      0x1f83d9abfb41bd6bUL, 0x5be0cd19137e2179UL};
  memcpy(s->h, iv, 64);
  s->n = 0;
}
#define __FTL_SHA_STREAM(bits, size) \
  void __ftl_sha##bits##_update(struct __ftl_sha##bits##_ctx* s, const void* data, unsigned long len) { \
    const unsigned char* p = (const unsigned char*)data; \
    unsigned long used = s->n & (size - 1); \
    if (!len) return; \
    s->n += len; \
    if (used) { \
      unsigned long take = size - used < len ? size - used : len; \
      memcpy(s->b + used, p, take); \
      if (used + take < size) return; \
      __ftl_sha##bits##_blocks(s->h, s->b, 1); \
      p += take, len -= take; \
    } \
    if (len >= size) __ftl_sha##bits##_blocks(s->h, p, len / size); \
    memcpy(s->b, p + (len & -size), len & (size - 1)); \
  } \
  static void __ftl_sha##bits##_last(struct __ftl_sha##bits##_ctx* s) { \
    unsigned long used = s->n & (size - 1), length[2] = {__builtin_bswap64(s->n >> 61), __builtin_bswap64(s->n << 3)}; \
    s->b[used++] = 0x80; \
    if (used > size - size / 8) { \
      memset(s->b + used, 0, size - used); \
      __ftl_sha##bits##_blocks(s->h, s->b, 1); \
      used = 0; \
    } \
    memset(s->b + used, 0, size - size / 8 - used); \
    memcpy(s->b + size - size / 8, length + 2 - size / 64, size / 8); \
    __ftl_sha##bits##_blocks(s->h, s->b, 1); \
  }
__FTL_SHA_STREAM(256, 64UL)
__FTL_SHA_STREAM(512, 128UL)
void __ftl_sha256_finish(struct __ftl_sha256_ctx* s, unsigned char* out) {
  __ftl_sha256_last(s);
  for (int i = 0; i < 8; ++i) s->h[i] = __builtin_bswap32(s->h[i]);
  memcpy(out, s->h, 32);
}
void __ftl_sha512_finish(struct __ftl_sha512_ctx* s, unsigned char* out, unsigned long size) {
  __ftl_sha512_last(s);
  for (int i = 0; i < 8; ++i) s->h[i] = __builtin_bswap64(s->h[i]);
  memcpy(out, s->h, size);
}
void __ftl_sha256(const void* data, unsigned long len, unsigned char* out) {
  struct __ftl_sha256_ctx s;
  __ftl_sha256_init(&s);
  __ftl_sha256_update(&s, data, len);
  __ftl_sha256_finish(&s, out);
}
int __ftl_ct_equal(const void* a, const void* b, unsigned long n) {
  const unsigned char *x = (const unsigned char*)a, *y = (const unsigned char*)b;
  unsigned d = 0;
  for (unsigned long i = 0; i < n; ++i) d |= x[i] ^ y[i];
  return (int)((d - 1) >> 31);
}
