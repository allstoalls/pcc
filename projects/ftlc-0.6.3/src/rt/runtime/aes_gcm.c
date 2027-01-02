// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

struct __ftl_aes_gcm_key {
  struct __ftl_w k[15];
  struct __ftl_v h[32];
  int rounds, vec;
};
static unsigned long __ftl_be64(const void* p) {
  unsigned long x;
  memcpy(&x, p, 8);
  return __builtin_bswap64(x);
}
static void __ftl_aes_swap_planes(unsigned long* q) {
  static const unsigned long mask[3] = {0x00FF00FF00FF00FFUL, 0x0000FFFF0000FFFFUL, 0x00000000FFFFFFFFUL};
  for (int j = 0; j < 3; ++j)
    for (int i = 0; i < 8; ++i) {
      if (i >> j & 1) continue;
      unsigned long t = (q[i] >> (8 << j) ^ q[i + (1 << j)]) & mask[j];
      q[i + (1 << j)] ^= t, q[i] ^= t << (8 << j);
    }
}
static void __ftl_aes_swap_bits(unsigned long* q) {
  for (int i = 0; i < 8; ++i) {
    unsigned long x = q[i], t;
    t = (x ^ x >> 7) & 0x00AA00AA00AA00AAUL, x ^= t ^ t << 7;
    t = (x ^ x >> 14) & 0x0000CCCC0000CCCCUL, x ^= t ^ t << 14;
    t = (x ^ x >> 28) & 0x00000000F0F0F0F0UL, q[i] = x ^ t ^ t << 28;
  }
}
static void __ftl_aes_sbox(unsigned long* q) {
  unsigned long x0 = q[7], x1 = q[6], x2 = q[5], x3 = q[4], x4 = q[3], x5 = q[2], x6 = q[1], x7 = q[0];
  unsigned long y14 = x3 ^ x5, y13 = x0 ^ x6, y9 = x0 ^ x3, y8 = x0 ^ x5, t0 = x1 ^ x2, y1 = t0 ^ x7, y4 = y1 ^ x3,
                y12 = y13 ^ y14, y2 = y1 ^ x0, y5 = y1 ^ x6, y3 = y5 ^ y8, t1 = x4 ^ y12, y15 = t1 ^ x5, y20 = t1 ^ x1,
                y6 = y15 ^ x7, y10 = y15 ^ t0, y11 = y20 ^ y9, y7 = x7 ^ y11, y17 = y10 ^ y11, y19 = y10 ^ y8,
                y16 = t0 ^ y11, y21 = y13 ^ y16, y18 = x0 ^ y16, t2 = y12 & y15, t3 = y3 & y6, t4 = t3 ^ t2,
                t5 = y4 & x7, t6 = t5 ^ t2, t7 = y13 & y16, t8 = y5 & y1, t9 = t8 ^ t7, t10 = y2 & y7, t11 = t10 ^ t7,
                t12 = y9 & y11, t13 = y14 & y17, t14 = t13 ^ t12, t15 = y8 & y10, t16 = t15 ^ t12, t17 = t4 ^ t14,
                t18 = t6 ^ t16, t19 = t9 ^ t14, t20 = t11 ^ t16, t21 = t17 ^ y20, t22 = t18 ^ y19, t23 = t19 ^ y21,
                t24 = t20 ^ y18, t25 = t21 ^ t22, t26 = t21 & t23, t27 = t24 ^ t26, t28 = t25 & t27, t29 = t28 ^ t22,
                t30 = t23 ^ t24, t31 = t22 ^ t26, t32 = t31 & t30, t33 = t32 ^ t24, t34 = t23 ^ t33, t35 = t27 ^ t33,
                t36 = t24 & t35, t37 = t36 ^ t34, t38 = t27 ^ t36, t39 = t29 & t38, t40 = t25 ^ t39, t41 = t40 ^ t37,
                t42 = t29 ^ t33, t43 = t29 ^ t40, t44 = t33 ^ t37, t45 = t42 ^ t41, z0 = t44 & y15, z1 = t37 & y6,
                z2 = t33 & x7, z3 = t43 & y16, z4 = t40 & y1, z5 = t29 & y7, z6 = t42 & y11, z7 = t45 & y17,
                z8 = t41 & y10, z9 = t44 & y12, z10 = t37 & y3, z11 = t33 & y4, z12 = t43 & y13, z13 = t40 & y5,
                z14 = t29 & y2, z15 = t42 & y9, z16 = t45 & y14, z17 = t41 & y8, t46 = z15 ^ z16, t47 = z10 ^ z11,
                t48 = z5 ^ z13, t49 = z9 ^ z10, t50 = z2 ^ z12, t51 = z2 ^ z5, t52 = z7 ^ z8, t53 = z0 ^ z3,
                t54 = z6 ^ z7, t55 = z16 ^ z17, t56 = z12 ^ t48, t57 = t50 ^ t53, t58 = z4 ^ t46, t59 = z3 ^ t54,
                t60 = t46 ^ t57, t61 = z14 ^ t57, t62 = t52 ^ t58, t63 = t49 ^ t58, t64 = z4 ^ t59, t65 = t61 ^ t62,
                t66 = z1 ^ t63, s0 = t59 ^ t63, s6 = t56 ^ ~t62, s7 = t48 ^ ~t60, t67 = t64 ^ t65, s3 = t53 ^ t66,
                s4 = t51 ^ t66, s5 = t47 ^ t65, s1 = t64 ^ ~s3, s2 = t55 ^ ~t67;
  q[0] = s7, q[1] = s6, q[2] = s5, q[3] = s4, q[4] = s3, q[5] = s2, q[6] = s1, q[7] = s0;
}
static void __ftl_aes_add_key(unsigned long* q, const struct __ftl_w* k) {
  unsigned short p[8];
  memcpy(p, k, 16);
  for (int i = 0; i < 8; ++i) q[i] ^= p[i] * 0x0001000100010001UL;
}
static void __ftl_aes_linear(unsigned long* q, int mix) {
  unsigned long r[8], t[8];
  for (int i = 0; i < 8; ++i) {
    unsigned long x = q[i];
    q[i] = (x & 0x1111111111111111UL) | (x >> 4 & 0x0222022202220222UL) | (x << 12 & 0x2000200020002000UL)
           | (x >> 8 & 0x0044004400440044UL) | (x << 8 & 0x4400440044004400UL) | (x >> 12 & 0x0008000800080008UL)
           | (x << 4 & 0x8880888088808880UL);
  }
  if (!mix) return;
  for (int i = 0; i < 8; ++i) {
    unsigned long x = q[i], one = (x >> 1 & 0x7777777777777777UL) | (x << 3 & 0x8888888888888888UL);
    t[i] = x ^ one;
    r[i] = one ^ (t[i] >> 2 & 0x3333333333333333UL) ^ (t[i] << 2 & 0xCCCCCCCCCCCCCCCCUL);
  }
  q[0] = r[0] ^ t[7], q[1] = r[1] ^ t[0] ^ t[7], q[2] = r[2] ^ t[1], q[3] = r[3] ^ t[2] ^ t[7];
  q[4] = r[4] ^ t[3] ^ t[7], q[5] = r[5] ^ t[4], q[6] = r[6] ^ t[5], q[7] = r[7] ^ t[6];
}
static void __ftl_aes_64(const struct __ftl_aes_gcm_key* g, unsigned long* q) {
  __ftl_aes_swap_bits(q), __ftl_aes_swap_planes(q);
  __ftl_aes_add_key(q, g->k);
  for (int r = 1; r <= g->rounds; ++r) {
    __ftl_aes_sbox(q);
    __ftl_aes_linear(q, r < g->rounds);
    __ftl_aes_add_key(q, g->k + r);
  }
  __ftl_aes_swap_planes(q), __ftl_aes_swap_bits(q);
}
static unsigned long __ftl_clmul_lo(unsigned long a, unsigned long b) {
  const unsigned long m = 0x1111111111111111UL;
  unsigned long a0 = a & m, a1 = a & m << 1, a2 = a & m << 2, a3 = a & m << 3;
  unsigned long b0 = b & m, b1 = b & m << 1, b2 = b & m << 2, b3 = b & m << 3;
  return ((a0 * b0 ^ a1 * b3 ^ a2 * b2 ^ a3 * b1) & m) | ((a0 * b1 ^ a1 * b0 ^ a2 * b3 ^ a3 * b2) & m << 1)
         | ((a0 * b2 ^ a1 * b1 ^ a2 * b0 ^ a3 * b3) & m << 2) | ((a0 * b3 ^ a1 * b2 ^ a2 * b1 ^ a3 * b0) & m << 3);
}
static unsigned long __ftl_reverse64(unsigned long x) {
  x = (x >> 1 & 0x5555555555555555UL) | (x & 0x5555555555555555UL) << 1;
  x = (x >> 2 & 0x3333333333333333UL) | (x & 0x3333333333333333UL) << 2;
  x = (x >> 4 & 0x0F0F0F0F0F0F0F0FUL) | (x & 0x0F0F0F0F0F0F0F0FUL) << 4;
  return __builtin_bswap64(x);
}
static struct __ftl_v __ftl_gcm_mul(struct __ftl_v a, struct __ftl_v b) {
  unsigned long a0 = a.v[0], a1 = a.v[1], b0 = b.v[0], b1 = b.v[1];
  unsigned long ra0 = __ftl_reverse64(a0), ra1 = __ftl_reverse64(a1);
  unsigned long rb0 = __ftl_reverse64(b0), rb1 = __ftl_reverse64(b1);
  unsigned long l = __ftl_clmul_lo(a0, b0), h = __ftl_clmul_lo(a1, b1);
  unsigned long m = __ftl_clmul_lo(a0 ^ a1, b0 ^ b1) ^ l ^ h;
  unsigned long rl = __ftl_clmul_lo(ra0, rb0), rh = __ftl_clmul_lo(ra1, rb1);
  unsigned long rm = __ftl_clmul_lo(ra0 ^ ra1, rb0 ^ rb1) ^ rl ^ rh;
  rl = __ftl_reverse64(rl) >> 1, rh = __ftl_reverse64(rh) >> 1, rm = __ftl_reverse64(rm) >> 1;
  unsigned long v0 = l, v1 = rl ^ m, v2 = h ^ rm, v3 = rh;
  v3 = v3 << 1 | v2 >> 63, v2 = v2 << 1 | v1 >> 63, v1 = v1 << 1 | v0 >> 63, v0 <<= 1;
  v2 ^= v0 ^ v0 >> 1 ^ v0 >> 2 ^ v0 >> 7, v1 ^= v0 << 63 ^ v0 << 62 ^ v0 << 57;
  v3 ^= v1 ^ v1 >> 1 ^ v1 >> 2 ^ v1 >> 7, v2 ^= v1 << 63 ^ v1 << 62 ^ v1 << 57;
  return (struct __ftl_v){{v2, v3}};
}
#if defined(__FTL_CRYPTO_VEC)
__FTL_V_OP(__ftl_v, __ftl_v_up8, 0x73 | 8192 | 7L << 24 | 4096 | 8L << 16)
__FTL_V_OP(__ftl_v, __ftl_v_down8, 0x73 | 8192 | 3L << 24 | 4096 | 8L << 16)
static struct __ftl_v __ftl_gcm_reduce(struct __ftl_v lo, struct __ftl_v mid, struct __ftl_v hi) {
  static const struct __ftl_v poly = {{0xC200000000000000UL, 0xC200000000000000UL}};
  lo = __ftl_v_xor(lo, __ftl_v_up8(mid, mid)), hi = __ftl_v_xor(hi, __ftl_v_down8(mid, mid));
  lo = __ftl_v_xor(__ftl_v_swap64(lo, lo), __ftl_v_mul_lo(lo, poly));
  lo = __ftl_v_xor(__ftl_v_swap64(lo, lo), __ftl_v_mul_lo(lo, poly));
  return __ftl_v_xor(lo, hi);
}
#define __FTL_GCM_START(V_, i) s##i = V_##begin(V_##bytes(n, reverse), k), n = V_##add32(n, step);
#define __FTL_GCM_STEP(V_, i) s##i = V_##step(s##i, k);
#define __FTL_GCM_END(V_, i, size) V_##store(out + size * i, V_##xor(V_##end(s##i, k), V_##load(in + size * i)));
#define __FTL_GCM_KERNEL(T, V_, N) \
  static struct __ftl_v V_##hash(const struct __ftl_aes_gcm_key* g, struct __ftl_v x, const unsigned char* p, \
                                 long blocks) { \
    const struct T reverse = V_##load(__ftl_gcm_reverse); \
    const struct __ftl_v* h = g->h + 32 - blocks; \
    struct T d = V_##xor(V_##bytes(V_##load(p), reverse), V_##widen(x)), k = V_##load(h); \
    struct T lo = V_##mul_lo(d, k), hi = V_##mul_hi(d, k), mid = V_##mul_mid(d, k); \
    for (long i = N; i < blocks; i += N) { \
      d = V_##bytes(V_##load(p + 16 * i), reverse), k = V_##load(h + i); \
      lo = V_##xor(lo, V_##mul_lo(d, k)), hi = V_##xor(hi, V_##mul_hi(d, k)), mid = V_##xor(mid, V_##mul_mid(d, k)); \
    } \
    return __ftl_gcm_reduce(V_##fold(lo), V_##fold(mid), V_##fold(hi)); \
  } \
  static struct T V_##ctr(const struct __ftl_aes_gcm_key* g, struct T n, unsigned char* out, \
                          const unsigned char* in) { \
    const struct T reverse = V_##load(__ftl_gcm_reverse), step = V_##load(__ftl_gcm_step[N]); \
    const struct __ftl_w* k = g->k; \
    struct T s0, s1, s2, s3, s4, s5, s6, s7; \
    __FTL_V_8(__FTL_GCM_START_##N) \
    for (int r = g->rounds - 1; r; --r, ++k) { __FTL_V_8(__FTL_GCM_STEP_##N) } \
    __FTL_V_8(__FTL_GCM_END_##N) \
    return n; \
  } \
  __attribute__((noinline)) void V_##gcm(const struct __ftl_aes_gcm_key* g, struct __ftl_v* xp, struct __ftl_v* cp, \
                                         unsigned char* out, const unsigned char* in, unsigned long n, int mode) { \
    struct __ftl_v x = __ftl_v_load(xp); \
    struct T c = V_##add32(V_##twice(__ftl_v_load(cp)), V_##load(__ftl_gcm_step[0])); \
    for (; n >= 128 * N; n -= 128 * N, in += 128 * N, out += 128 * N) { \
      if (mode == 1) x = V_##hash(g, x, in, 8 * N); \
      c = V_##ctr(g, c, out, in); \
      if (!mode) x = V_##hash(g, x, out, 8 * N); \
    } \
    __ftl_v_store(xp, x), __ftl_v_store(cp, V_##low(c)); \
  }
static const _Alignas(32) unsigned long __ftl_gcm_reverse[4] = {0x08090A0B0C0D0E0FUL, 0x0001020304050607UL,
                                                                0x08090A0B0C0D0E0FUL, 0x0001020304050607UL};
static const _Alignas(32) unsigned long __ftl_gcm_step[3][4] = {{0, 0, 1, 0}, {1, 0, 1, 0}, {2, 0, 2, 0}};
#define __FTL_GCM_START_1(i) __FTL_GCM_START(__ftl_v_, i)
#define __FTL_GCM_STEP_1(i) __FTL_GCM_STEP(__ftl_v_, i)
#define __FTL_GCM_END_1(i) __FTL_GCM_END(__ftl_v_, i, 16)
__FTL_GCM_KERNEL(__ftl_v, __ftl_v_, 1)
#if defined(__x86_64__)
#define __FTL_GCM_START_2(i) __FTL_GCM_START(__ftl_w_, i)
#define __FTL_GCM_STEP_2(i) __FTL_GCM_STEP(__ftl_w_, i)
#define __FTL_GCM_END_2(i) __FTL_GCM_END(__ftl_w_, i, 32)
__FTL_GCM_KERNEL(__ftl_w, __ftl_w_, 2)
#define __FTL_VEC_CLOBBERS \
  "xmm0", "xmm1", "xmm2", "xmm3", "xmm4", "xmm5", "xmm6", "xmm7", "xmm8", "xmm9", "xmm10", "xmm11", "xmm12", "xmm13", \
      "xmm14", "xmm15", "cc", "memory"
#define __FTL_GCM_START_Z(i) \
  "vpshufb %%zmm31,%%zmm8,%%zmm" #i "\n vpaddd %%zmm30,%%zmm8,%%zmm8\n vpxorq %%zmm15,%%zmm" #i ",%%zmm" #i "\n"
#define __FTL_GCM_STEP_Z(i) "vaesenc %%zmm15,%%zmm" #i ",%%zmm" #i "\n"
#define __FTL_GCM_END_Z(i) \
  "vaesenclast %%zmm27,%%zmm" #i ",%%zmm" #i "\n vpxorq 64*" #i "(%[in]),%%zmm" #i ",%%zmm" #i "\n" \
  "vmovdqu64 %%zmm" #i ",64*" #i "(%[out])\n"
#define __FTL_GCM_ROUND_Z(r) "vbroadcasti32x4 32*" #r "(%[k]),%%zmm15\n" __FTL_V_8(__FTL_GCM_STEP_Z)
#define __FTL_GCM_HASH_Z(j, with) \
  "vmovdqu64 480+64*" #j "(%[k]),%%zmm16\n vmovdqu64 544+64*" #j "(%[k]),%%zmm17\n" \
  "vmovdqu64 64*" #j "(%[from]),%%zmm13\n vpshufb %%zmm31,%%zmm13,%%zmm13\n" with \
  "vmovdqu64 64*" #j "+64(%[from]),%%zmm20\n vpshufb %%zmm31,%%zmm20,%%zmm20\n" \
  "vpclmulqdq $0x00,%%zmm16,%%zmm13,%%zmm9\n vpclmulqdq $0x11,%%zmm16,%%zmm13,%%zmm14\n" \
  "vpclmulqdq $0x00,%%zmm17,%%zmm20,%%zmm21\n vpclmulqdq $0x11,%%zmm17,%%zmm20,%%zmm22\n" \
  "vpternlogq $0x96,%%zmm9,%%zmm21,%%zmm10\n vpternlogq $0x96,%%zmm14,%%zmm22,%%zmm12\n" \
  "vpclmulqdq $0x01,%%zmm16,%%zmm13,%%zmm9\n vpclmulqdq $0x10,%%zmm16,%%zmm13,%%zmm14\n" \
  "vpclmulqdq $0x01,%%zmm17,%%zmm20,%%zmm21\n vpclmulqdq $0x10,%%zmm17,%%zmm20,%%zmm22\n" \
  "vpternlogq $0x96,%%zmm9,%%zmm14,%%zmm11\n vpternlogq $0x96,%%zmm21,%%zmm22,%%zmm11\n"
#define __FTL_GCM_BEGIN_Z \
  "vpxorq %%zmm28,%%zmm13,%%zmm13\n vpxorq %%zmm10,%%zmm10,%%zmm10\n vpxorq %%zmm11,%%zmm11,%%zmm11\n" \
  "vpxorq %%zmm12,%%zmm12,%%zmm12\n"
#define __FTL_GCM_REDUCE_Z \
  "vpslldq $8,%%zmm11,%%zmm9\n vpsrldq $8,%%zmm11,%%zmm14\n vpxorq %%zmm9,%%zmm10,%%zmm10\n" \
  "vpxorq %%zmm14,%%zmm12,%%zmm12\n vpclmulqdq $0,%%zmm29,%%zmm10,%%zmm9\n vpshufd $0x4e,%%zmm10,%%zmm10\n" \
  "vpxorq %%zmm9,%%zmm10,%%zmm10\n vpclmulqdq $0,%%zmm29,%%zmm10,%%zmm9\n vpshufd $0x4e,%%zmm10,%%zmm10\n" \
  "vpternlogq $0x96,%%zmm9,%%zmm12,%%zmm10\n vextracti64x4 $1,%%zmm10,%%ymm9\n vpxor %%ymm9,%%ymm10,%%ymm10\n" \
  "vextracti128 $1,%%ymm10,%%xmm9\n vpxor %%xmm9,%%xmm10,%%xmm10\n vmovdqa64 %%zmm10,%%zmm28\n"
__attribute__((noinline)) static void __ftl_z_gcm(const struct __ftl_aes_gcm_key* g, struct __ftl_v* x,
                                                  struct __ftl_v* c, unsigned char* out, const unsigned char* in,
                                                  const unsigned char* from, unsigned long n) {
  static const _Alignas(64) unsigned long consts[13] = {0, 0, 1, 0, 2, 0, 3, 0, 4, 0, 0x08090A0B0C0D0E0FUL,
                                                        0x0001020304050607UL, 0xC200000000000000UL};
  _Static_assert(__builtin_offsetof(struct __ftl_aes_gcm_key, h) == 480, "");
  _Static_assert(__builtin_offsetof(struct __ftl_aes_gcm_key, rounds) == 992, "");
  __asm__ volatile(
      "vbroadcasti32x4 (%[c]),%%zmm8\n vpaddd (%[consts]),%%zmm8,%%zmm8\n vbroadcasti32x4 64(%[consts]),%%zmm30\n"
      "vbroadcasti32x4 80(%[consts]),%%zmm31\n vpbroadcastq 96(%[consts]),%%zmm29\n vmovdqu (%[x]),%%xmm9\n"
      "vmovdqa64 %%zmm9,%%zmm28\n vbroadcasti32x4 (%[last]),%%zmm27\n"
      "1:\n vbroadcasti32x4 (%[k]),%%zmm15\n" __FTL_V_8(__FTL_GCM_START_Z)
      __FTL_GCM_ROUND_Z(1) __FTL_GCM_HASH_Z(0, __FTL_GCM_BEGIN_Z) __FTL_GCM_ROUND_Z(2) __FTL_GCM_ROUND_Z(3)
      __FTL_GCM_HASH_Z(2, "") __FTL_GCM_ROUND_Z(4) __FTL_GCM_ROUND_Z(5) __FTL_GCM_HASH_Z(4, "") __FTL_GCM_ROUND_Z(6)
      __FTL_GCM_ROUND_Z(7) __FTL_GCM_HASH_Z(6, "") __FTL_GCM_REDUCE_Z __FTL_GCM_ROUND_Z(8)
      __FTL_GCM_ROUND_Z(9)
      "cmpl $10,992(%[k])\n je 2f\n" __FTL_GCM_ROUND_Z(10) __FTL_GCM_ROUND_Z(11)
      "cmpl $12,992(%[k])\n je 2f\n" __FTL_GCM_ROUND_Z(12) __FTL_GCM_ROUND_Z(13)
      "2:\n" __FTL_V_8(__FTL_GCM_END_Z)
      "addq $512,%[in]\n addq $512,%[out]\n addq $512,%[from]\n decq %[n]\n jne 1b\n"
      "vmovdqa64 %%zmm28,%%zmm9\n vmovdqu %%xmm9,(%[x])\n vmovdqu %%xmm8,(%[c])\n vzeroupper\n"
      : [in] "+r"(in), [out] "+r"(out), [from] "+r"(from), [n] "+r"(n)
      : [c] "r"(c), [x] "r"(x), [k] "r"(g), [last] "r"(g->k + g->rounds), [consts] "r"(consts)
      : __FTL_VEC_CLOBBERS);
}
#endif
#endif
#if defined(__x86_64__)
__attribute__((noinline)) static struct __ftl_v __ftl_w_hash_call(const struct __ftl_aes_gcm_key* g, struct __ftl_v x,
                                                                  const unsigned char* p, long blocks) {
  return __ftl_w_hash(g, x, p, blocks);
}
#endif
static struct __ftl_v __ftl_gcm_hash(const struct __ftl_aes_gcm_key* g, struct __ftl_v x, const unsigned char* p,
                                     unsigned long n) {
  while (n) {
    unsigned char last[16] = {0};
    unsigned long blocks = n >= 256 ? 16 : n / 16;
    const unsigned char* from = p;
    if (!blocks) memcpy(last, p, n), from = last, blocks = 1;
#if defined(__FTL_CRYPTO_VEC)
#if defined(__x86_64__)
    if (g->vec & __FTL_CPU_VAES && !(blocks & 1)) x = __ftl_w_hash_call(g, x, from, (long)blocks);
    else
#endif
    if (g->vec) x = __ftl_v_hash(g, x, from, (long)blocks);
    else
#endif
      for (unsigned long i = 0; i < blocks; ++i) {
        x.v[0] ^= __ftl_be64(from + 16 * i + 8), x.v[1] ^= __ftl_be64(from + 16 * i);
        x = __ftl_gcm_mul(x, g->h[31]);
      }
    n -= n < 16 * blocks ? n : 16 * blocks, p += 16 * blocks;
  }
  return x;
}
static void __ftl_gcm_batches(const struct __ftl_aes_gcm_key* g, struct __ftl_v* x, struct __ftl_v* c,
                              unsigned char* out, const unsigned char* in, unsigned long n, int mode) {
#if defined(__FTL_CRYPTO_VEC)
#if defined(__x86_64__)
  if (g->vec & __FTL_CPU_VAES) {
    unsigned long whole = n & ~255UL;
    if (mode < 2 && n >= 1024 && g->vec & __FTL_CPU_AVX512) {
      unsigned long ahead = mode ? 0 : 512;
      whole = n & ~511UL;
      __ftl_w_gcm(g, x, c, out, in, ahead, 2);
      __ftl_z_gcm(g, x, c, out + ahead, in + ahead, mode ? in : out, (whole - ahead) / 512);
      if (ahead) *x = __ftl_gcm_hash(g, *x, out + whole - 512, 512);
    } else __ftl_w_gcm(g, x, c, out, in, whole, mode);
    out += whole, in += whole, n -= whole;
  }
#endif
  if (g->vec) {
    __ftl_v_gcm(g, x, c, out, in, n, mode);
    return;
  }
#endif
  for (; n; n -= 64, in += 64, out += 64) {
    unsigned long q[8], t;
    for (int i = 0; i < 4; ++i) {
      q[2 * i] = __builtin_bswap64(c->v[1]), q[2 * i + 1] = __builtin_bswap64(c->v[0]);
      c->v[0] = (c->v[0] & 0xFFFFFFFF00000000UL) | (unsigned)(c->v[0] + 1);
    }
    __ftl_aes_64(g, q);
    if (mode == 1) *x = __ftl_gcm_hash(g, *x, in, 64);
    for (int i = 0; i < 8; ++i) memcpy(&t, in + 8 * i, 8), t ^= q[i], memcpy(out + 8 * i, &t, 8);
    if (!mode) *x = __ftl_gcm_hash(g, *x, out, 64);
  }
}
static unsigned int __ftl_aes_subword(const struct __ftl_aes_gcm_key* g, unsigned int w) {
#if defined(__FTL_CRYPTO_VEC)
  if (g->vec) {
    static const struct __ftl_w zero[2] = {{{0}}};
    struct __ftl_v s = __ftl_v_end(__ftl_v_all32(w), zero);
    return (unsigned int)s.v[0];
  }
#endif
  unsigned long q[8] = {w};
  __ftl_aes_swap_bits(q), __ftl_aes_swap_planes(q);
  __ftl_aes_sbox(q);
  __ftl_aes_swap_planes(q), __ftl_aes_swap_bits(q);
  return (unsigned int)q[0];
}
__attribute__((noinline)) void __ftl_aes_gcm_init(struct __ftl_aes_gcm_key* g, const unsigned char* key,
                                                  unsigned long size) {
  unsigned int w[60], nk = (unsigned)size / 4, rcon = 1;
  g->rounds = (int)nk + 6, g->vec = __FTL_CPU_HAS(__FTL_CPU_AES | __FTL_CPU_VAES | __FTL_CPU_AVX512);
  memcpy(w, key, size);
  for (unsigned i = nk; i < 4 * (nk + 7); ++i) {
    unsigned int t = w[i - 1];
    if (i % nk == 0) t = __ftl_aes_subword(g, t >> 8 | t << 24) ^ rcon, rcon = rcon << 1 ^ (rcon >> 7) * 0x11B;
    else if (nk == 8 && i % 8 == 4) t = __ftl_aes_subword(g, t);
    w[i] = w[i - nk] ^ t;
  }
  for (int r = 0; r <= g->rounds; ++r) {
    memcpy(g->k + r, w + 4 * r, 16), memcpy((char*)(g->k + r) + 16, w + 4 * r, 16);
    if (!g->vec) {
      unsigned long q[8] = {0};
      memcpy(q, w + 4 * r, 16);
      __ftl_aes_swap_bits(q), __ftl_aes_swap_planes(q);
      for (int b = 0; b < 8; ++b) ((unsigned short*)(g->k + r))[b] = (unsigned short)q[b];
    }
  }
  unsigned char b[128] = {0};
  struct __ftl_v c = {{0, 0}}, h = c;
  __ftl_gcm_batches(g, &h, &c, b, b, 128, 2);
  h.v[0] = __ftl_be64(b + 8), h.v[1] = __ftl_be64(b);
#if defined(__FTL_CRYPTO_VEC)
  if (g->vec) {
    unsigned long carry = 0 - (h.v[1] >> 63);
    h.v[1] = (h.v[1] << 1 | h.v[0] >> 63) ^ (carry & 0xC200000000000000UL), h.v[0] = h.v[0] << 1 ^ (carry & 1);
    g->h[31] = h;
    for (int half = 1; half < (g->vec & __FTL_CPU_AVX512 ? 32 : 16); half *= 2)
      for (int i = 0; i < half; ++i) {
        struct __ftl_v a = g->h[32 - half], b = g->h[31 - i];
        g->h[31 - half - i] = __ftl_gcm_reduce(__ftl_v_mul_lo(a, b), __ftl_v_mul_mid(a, b), __ftl_v_mul_hi(a, b));
      }
  } else
#endif
    g->h[31] = h;
  explicit_bzero(w, sizeof w), explicit_bzero(b, sizeof b);
}
int __ftl_aes_is_fast(void) { return __FTL_CPU_HAS(__FTL_CPU_AES) != 0; }
void __ftl_aes_gcm_run(const struct __ftl_aes_gcm_key* g, const unsigned char* nonce, const unsigned char* ad,
                       unsigned long adn, unsigned char* out, const unsigned char* in, unsigned long n,
                       unsigned char* tag, int open) {
  unsigned char buf[512];
  unsigned int last;
  memcpy(&last, nonce + 8, 4);
  struct __ftl_v x = {{0, 0}}, c = {{(unsigned long)__builtin_bswap32(last) << 32 | 1, __ftl_be64(nonce)}};
  unsigned long total = n, mask[2], t, first = n <= 496 ? n : n & 496, batch = (first + 143) & ~127UL, whole;
  memset(buf, 0, 16), memset(buf + 16 + first, 0, batch - 16 - first);
  if (first) memcpy(buf + 16, in, first);
  __ftl_gcm_batches(g, &x, &c, buf, buf, batch, 2);
  memcpy(mask, buf, 16);
  x = __ftl_gcm_hash(g, x, ad, adn);
  if (open) x = __ftl_gcm_hash(g, x, in, first);
  if (first) memcpy(out, buf + 16, first);
  if (!open) x = __ftl_gcm_hash(g, x, out, first);
  c.v[0] -= (batch - first) / 16 - 1;
  in += first, out += first, n -= first, whole = n & ~127UL;
  __ftl_gcm_batches(g, &x, &c, out, in, whole, open);
  in += whole, out += whole, n -= whole;
  if (n) {
    if (open) x = __ftl_gcm_hash(g, x, in, n);
    memcpy(buf, in, n);
    __ftl_gcm_batches(g, &x, &c, buf, buf, 128, 2);
    memcpy(out, buf, n);
    if (!open) x = __ftl_gcm_hash(g, x, out, n);
  }
  unsigned long lens[2] = {__builtin_bswap64((unsigned long)adn << 3), __builtin_bswap64(total << 3)};
  x = __ftl_gcm_hash(g, x, (const unsigned char*)lens, 16);
  t = __builtin_bswap64(x.v[1]) ^ mask[0], memcpy(tag, &t, 8);
  t = __builtin_bswap64(x.v[0]) ^ mask[1], memcpy(tag + 8, &t, 8);
  explicit_bzero(buf, batch), explicit_bzero(mask, sizeof mask);
}
