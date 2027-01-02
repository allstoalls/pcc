// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

struct __ftl_v { _Alignas(16) unsigned long v[2]; };
struct __ftl_w { _Alignas(32) unsigned long v[4]; };
#define __FTL_V_8(f) f(0) f(1) f(2) f(3) f(4) f(5) f(6) f(7)
#if defined(__x86_64__) || defined(__aarch64__)
#define __FTL_CRYPTO_VEC 1
void __builtin_ftl_vop(long enc, void* d, const void* a, const void* b);
void __builtin_ftl_vmov(void* d, const void* s);
#define __FTL_V_OP(T, name, enc) \
  static struct T name(struct T a, struct T b) { \
    struct T r; \
    __builtin_ftl_vop(enc, &r, &a, &b); \
    return r; \
  }
static struct __ftl_v __ftl_v_load(const void* p) {
  struct __ftl_v r;
  __builtin_ftl_vmov(&r, p);
  return r;
}
static void __ftl_v_store(void* p, struct __ftl_v a) { __builtin_ftl_vmov(p, &a); }
__FTL_V_OP(__ftl_v, __ftl_v_xor, 0xEF)
__FTL_V_OP(__ftl_v, __ftl_v_and, 0xDB)
__FTL_V_OP(__ftl_v, __ftl_v_add32, 0xFE)
__FTL_V_OP(__ftl_v, __ftl_v_bytes, 0x00 | 256)
__FTL_V_OP(__ftl_v, __ftl_v_swap64, 0x70 | 16384 | 4096 | 0x4EL << 16)
#define __FTL_V_LANES(T, V_, W) \
  __FTL_V_OP(T, V_##shl12, 0x72 | 8192 | 6L << 24 | 4096 | 12L << 16 | W) \
  __FTL_V_OP(T, V_##shr20, 0x72 | 8192 | 2L << 24 | 4096 | 20L << 16 | W) \
  __FTL_V_OP(T, V_##shl7, 0x72 | 8192 | 6L << 24 | 4096 | 7L << 16 | W) \
  __FTL_V_OP(T, V_##shr25, 0x72 | 8192 | 2L << 24 | 4096 | 25L << 16 | W) \
  __FTL_V_OP(T, V_##or, 0xEB | W) \
  __FTL_V_OP(T, V_##low32, 0x62 | W) \
  __FTL_V_OP(T, V_##high32, 0x6A | W) \
  __FTL_V_OP(T, V_##low64, 0x6C | W) \
  __FTL_V_OP(T, V_##high64, 0x6D | W)
__FTL_V_LANES(__ftl_v, __ftl_v_, 0)
void __builtin_ftl_vsplat(long lanes, void* d, long x);
static struct __ftl_v __ftl_v_all32(unsigned int x) {
  struct __ftl_v r;
  __builtin_ftl_vsplat(4, &r, (long)x);
  return r;
}
#endif
#if defined(__FTL_CRYPTO_VEC)
static struct __ftl_v __ftl_v_fold(struct __ftl_v a) { return a; }
static struct __ftl_v __ftl_v_low(struct __ftl_v a) { return a; }
static struct __ftl_v __ftl_v_widen(struct __ftl_v a) { return a; }
static struct __ftl_v __ftl_v_twice(struct __ftl_v a) { return a; }
#endif
#if defined(__x86_64__)
__FTL_V_OP(__ftl_v, __ftl_v_mul_lo, 0x44 | 512 | 4096)
__FTL_V_OP(__ftl_v, __ftl_v_mul_hi, 0x44 | 512 | 4096 | 0x11L << 16)
__FTL_V_OP(__ftl_v, __ftl_v_mul_a, 0x44 | 512 | 4096 | 0x01L << 16)
__FTL_V_OP(__ftl_v, __ftl_v_mul_b, 0x44 | 512 | 4096 | 0x10L << 16)
__FTL_V_OP(__ftl_v, __ftl_v_aesenc, 0xDC | 256)
__FTL_V_OP(__ftl_v, __ftl_v_aesenclast, 0xDD | 256)
static struct __ftl_v __ftl_v_mul_mid(struct __ftl_v a, struct __ftl_v b) {
  return __ftl_v_xor(__ftl_v_mul_a(a, b), __ftl_v_mul_b(a, b));
}
static struct __ftl_v __ftl_v_begin(struct __ftl_v s, const struct __ftl_w* k) {
  return __ftl_v_xor(s, __ftl_v_load(k));
}
static struct __ftl_v __ftl_v_step(struct __ftl_v s, const struct __ftl_w* k) {
  return __ftl_v_aesenc(s, __ftl_v_load(k + 1));
}
static struct __ftl_v __ftl_v_end(struct __ftl_v s, const struct __ftl_w* k) {
  return __ftl_v_aesenclast(s, __ftl_v_load(k + 1));
}
void __builtin_ftl_ymov(void* d, const void* s);
#define __FTL_W_YMM (1L << 15 | 1L << 29 | 1L << 30 | 1L << 31 | 1L << 33)
static struct __ftl_w __ftl_w_load(const void* p) {
  struct __ftl_w r;
  __builtin_ftl_ymov(&r, p);
  return r;
}
static void __ftl_w_store(void* p, struct __ftl_w a) { __builtin_ftl_ymov(p, &a); }
__FTL_V_OP(__ftl_w, __ftl_w_xor, 0xEF | __FTL_W_YMM)
__FTL_V_OP(__ftl_w, __ftl_w_add32, 0xFE | __FTL_W_YMM)
__FTL_V_OP(__ftl_w, __ftl_w_bytes, 0x00 | 256 | __FTL_W_YMM)
__FTL_V_OP(__ftl_w, __ftl_w_mul_lo, 0x44 | 512 | 4096 | __FTL_W_YMM)
__FTL_V_OP(__ftl_w, __ftl_w_mul_hi, 0x44 | 512 | 4096 | 0x11L << 16 | __FTL_W_YMM)
__FTL_V_OP(__ftl_w, __ftl_w_mul_a, 0x44 | 512 | 4096 | 0x01L << 16 | __FTL_W_YMM)
__FTL_V_OP(__ftl_w, __ftl_w_mul_b, 0x44 | 512 | 4096 | 0x10L << 16 | __FTL_W_YMM)
__FTL_V_OP(__ftl_w, __ftl_w_aesenc, 0xDC | 256 | __FTL_W_YMM)
__FTL_V_OP(__ftl_w, __ftl_w_aesenclast, 0xDD | 256 | __FTL_W_YMM)
__FTL_V_LANES(__ftl_w, __ftl_w_, __FTL_W_YMM)
static struct __ftl_w __ftl_w_all32(unsigned int x) {
  struct __ftl_w r;
  __builtin_ftl_vsplat(4 | 256, &r, (long)x);
  return r;
}
#define __ftl_w_shift(op, x, by, k) ({ \
  struct __ftl_w shifted; \
  __builtin_ftl_vop(op | 8192 | (by) << 24 | 4096 | (long)(k) << 16 | __FTL_W_YMM, &shifted, &x, &x); \
  shifted; })
__FTL_V_OP(__ftl_w, __ftl_w_halves0, 0x46 | 512 | 4096 | 0x20L << 16 | __FTL_W_YMM)
__FTL_V_OP(__ftl_w, __ftl_w_halves1, 0x46 | 512 | 4096 | 0x31L << 16 | __FTL_W_YMM)
static struct __ftl_w __ftl_w_mul_mid(struct __ftl_w a, struct __ftl_w b) {
  return __ftl_w_xor(__ftl_w_mul_a(a, b), __ftl_w_mul_b(a, b));
}
static struct __ftl_w __ftl_w_begin(struct __ftl_w s, const struct __ftl_w* k) {
  return __ftl_w_xor(s, __ftl_w_load(k));
}
static struct __ftl_w __ftl_w_step(struct __ftl_w s, const struct __ftl_w* k) {
  return __ftl_w_aesenc(s, __ftl_w_load(k + 1));
}
static struct __ftl_w __ftl_w_end(struct __ftl_w s, const struct __ftl_w* k) {
  return __ftl_w_aesenclast(s, __ftl_w_load(k + 1));
}
static struct __ftl_w __ftl_w_widen(struct __ftl_v a) {
  struct __ftl_w r;
  __builtin_ftl_vop(0x6F | 16384 | 1L << 33 | 1L << 29, &r, &a, &a);
  return r;
}
static struct __ftl_w __ftl_w_twice(struct __ftl_v a) {
  struct __ftl_w r = __ftl_w_widen(a);
  return __ftl_w_halves0(r, r);
}
static struct __ftl_v __ftl_w_low(struct __ftl_w a) {
  struct __ftl_v r;
  __builtin_ftl_vop(0x6F | 16384 | 1L << 33 | 1L << 30, &r, &a, &a);
  return r;
}
static struct __ftl_v __ftl_w_high(struct __ftl_w a) {
  struct __ftl_v r;
  __builtin_ftl_vop(0x19 | 512 | 4096 | 16384 | 1L << 15 | 1L << 30 | 1L << 32 | 1L << 16, &r, &a, &a);
  return r;
}
static struct __ftl_v __ftl_w_fold(struct __ftl_w a) { return __ftl_v_xor(__ftl_w_low(a), __ftl_w_high(a)); }
#elif defined(__aarch64__)
void __builtin_ftl_vop3(long enc, void* d, const void* a, const void* b, const void* c);
#define __FTL_V_NEON(uns, lane, opc) (1L << 37 | 1L << 34 | (long)(uns) << 7 | (lane) << 5 | (opc) | 3L << 8)
__FTL_V_OP(__ftl_v, __ftl_v_aese, __FTL_V_NEON(0, 0, 30))
__FTL_V_OP(__ftl_v, __ftl_v_aesmc, __FTL_V_NEON(0, 1, 30))
__FTL_V_OP(__ftl_v, __ftl_v_mul_lo, __FTL_V_NEON(0, 3, 31))
__FTL_V_OP(__ftl_v, __ftl_v_mul_hi, __FTL_V_NEON(1, 3, 31))
static struct __ftl_v __ftl_v_mul_mid(struct __ftl_v a, struct __ftl_v b) {
  b = __ftl_v_swap64(b, b);
  return __ftl_v_xor(__ftl_v_mul_lo(a, b), __ftl_v_mul_hi(a, b));
}
static struct __ftl_v __ftl_v_begin(struct __ftl_v s, const struct __ftl_w* k) { return s; }
static struct __ftl_v __ftl_v_step(struct __ftl_v s, const struct __ftl_w* k) {
  s = __ftl_v_aese(s, __ftl_v_load(k));
  return __ftl_v_aesmc(s, s);
}
static struct __ftl_v __ftl_v_end(struct __ftl_v s, const struct __ftl_w* k) {
  return __ftl_v_xor(__ftl_v_aese(s, __ftl_v_load(k)), __ftl_v_load(k + 1));
}
#endif
