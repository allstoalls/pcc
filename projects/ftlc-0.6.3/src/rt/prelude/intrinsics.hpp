// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section-c immintrin.h x86intrin.h emmintrin.h xmmintrin.h pmmintrin.h tmmintrin.h smmintrin.h nmmintrin.h wmmintrin.h avxintrin.h avx2intrin.h bmiintrin.h bmi2intrin.h lzcntintrin.h popcntintrin.h ia32intrin.h x86gprintrin.h mmintrin.h
#if defined(__x86_64__)
void __builtin_ftl_vop(long enc, void* d, const void* a, const void* b);
long __builtin_ftl_vtoint(long kind, const void* a);
long __builtin_ftl_vtest(long kind, const void* a, const void* b);
void __builtin_ftl_vsplat(long lanes, void* d, long x);
void __builtin_ftl_vmov(void* d, const void* s);
void __builtin_ftl_vop3(long enc, void* d, const void* a, const void* b, const void* c);
void __builtin_ftl_ymov(void* d, const void* s);
void __builtin_ftl_vsplatf(long lanes, void* d, double x);
double __builtin_ftl_vtof(long kind, const void* a);
long __builtin_ftl_vgop(long enc, long x, long y);
long __builtin_ftl_vstr(long enc, void* d, const void* a, const void* b, long la, long lb);
unsigned long long __builtin_ftl_vopk(long enc, void* d, const void* a, const void* b, const void* c,
                                      unsigned long long k, const void* src);
void __builtin_ftl_zmov(void* d, const void* s);
typedef struct __m128i { _Alignas(16) long long __ftl_v[2]; } __m128i;
typedef struct __m128 { _Alignas(16) float __ftl_v[4]; } __m128;
typedef struct __m128d { _Alignas(16) double __ftl_v[2]; } __m128d;
typedef struct __m256i { _Alignas(32) long long __ftl_vy[4]; } __m256i;
typedef struct __m256 { _Alignas(32) float __ftl_vy[8]; } __m256;
typedef struct __m256d { _Alignas(32) double __ftl_vy[4]; } __m256d;
typedef struct __m512i { _Alignas(64) long long __ftl_vz[8]; } __m512i;
typedef struct __m512 { _Alignas(64) float __ftl_vz[16]; } __m512;
typedef struct __m512d { _Alignas(64) double __ftl_vz[8]; } __m512d;
typedef __m512i __m512i_u;
typedef __m128i __m128i_u;
typedef __m256i __m256i_u;
typedef __m128 __m128_u;
typedef __m128d __m128d_u;
typedef unsigned char __mmask8;
typedef unsigned short __mmask16;
typedef unsigned int __mmask32;
typedef unsigned long long __mmask64;
#define __FTL_E38(op) ((op) | 256)
#define __FTL_E3A(op) ((op) | 512)
#define __FTL_EIMM(i) (4096 | ((long)(unsigned char)(i) << 16))
#define __FTL_EEXT(op, ext) ((op) | 8192 | ((long)(ext) << 24))
#define __FTL_EUN 16384
#define __FTL_L (1L << 15)
#define __FTL_W (1L << 28)
#define __FTL_D256 (1L << 29)
#define __FTL_X256 (1L << 30)
#define __FTL_Y256 (1L << 31)
#define __FTL_Y (__FTL_L | __FTL_D256 | __FTL_X256 | __FTL_Y256)
#define __FTL_REV (1L << 32)
#define __FTL_VEX (1L << 33)
#define __FTL_IS4 (1L << 34)
#define __FTL_XMM0 (1L << 35)
#define __FTL_SSE (1L << 36)
#define __FTL_EV (1L << 37)
#define __FTL_L512 (1L << 38)
#define __FTL_D512 (1L << 39)
#define __FTL_X512 (1L << 40)
#define __FTL_Y512 (1L << 41)
#define __FTL_Z (__FTL_EV | __FTL_L512 | __FTL_D512 | __FTL_X512 | __FTL_Y512)
#define __FTL_KM (1L << 42)
#define __FTL_KZ (1L << 43)
#define __FTL_KD (1L << 44)
#define __FTL_KS (1L << 45)
#define __FTL_DS (1L << 46)
#define __FTL_F3 2048
#define __FTL_F2 1024
#define __FTL_NP 3072
#define __FTLG_S8 char
#define __FTLG_S16 short
#define __FTLG_S32 int
#define __FTLG_S64 long long
#define __FTLG_V1(name, R, A, enc) inline R name(A a) { R r; __builtin_ftl_vop(enc, &r, &a, &a); return r; }
#define __FTLG_V2(name, V, enc) inline V name(V a, V b) { V r; __builtin_ftl_vop(enc, &r, &a, &b); return r; }
#define __FTLG_FY1(n, R, A, R2, A2, enc) __FTLG_V1(_mm_##n, R, A, enc) __FTLG_V1(_mm256_##n, R2, A2, enc | __FTL_Y)
#define __FTLG_K1(name, R, A, enc) inline R name(A a) { R r; __builtin_ftl_vopk(enc, &r, &a, &a, &a, 0, &r); return r; }
#define __FTLG_K2(name, V, enc) inline V name(V a, V b) { V r; __builtin_ftl_vopk(enc, &r, &a, &b, &b, 0, &r); return r; }
#define __FTLG_CAST(name, R, A, mov) inline R name(A a) { R r; mov(&r, &a); return r; }
#define __FTLG_LD(name, V, T, mov) inline V name(const T* p) { V r; mov(&r, p); return r; }
#define __FTLG_ST(name, T, V, mov) inline void name(T* p, V a) { mov(p, &a); }
#define __FTLG_TOINT(name, R, V, k) inline R name(V a) { return (R)__builtin_ftl_vtoint(k, &a); }
#define __FTLG_SPLAT(name, V, T, splat, k) inline V name(T x) { V r; splat(k, &r, x); return r; }
inline __m128i _mm_setzero_si128() { __m128i r; __builtin_ftl_vsplat(8, &r, 0); return r; }
inline __m128i _mm_undefined_si128() { return _mm_setzero_si128(); }
__FTLG_SPLAT(_mm_set1_epi64x, __m128i, long long, __builtin_ftl_vsplat, 8) __FTLG_SPLAT(_mm_set1_epi32, __m128i, int, __builtin_ftl_vsplat, 4)
inline __m128i _mm_set1_epi16(short x) { __m128i r; __builtin_ftl_vsplat(4, &r, (unsigned short)x * 0x10001u); return r; }
inline __m128i _mm_set1_epi8(char x) { __m128i r; __builtin_ftl_vsplat(4, &r, (unsigned char)x * 0x1010101u); return r; }
inline __m128i _mm_set_epi64x(long long hi, long long lo) { __m128i l, h, r; __builtin_ftl_vsplat(8 | 512, &l, lo); __builtin_ftl_vsplat(8 | 512, &h, hi); __builtin_ftl_vop(0x6C, &r, &l, &h); return r; }
inline __m128i _mm_setr_epi64x(long long lo, long long hi) { return _mm_set_epi64x(hi, lo); }
__FTLG_SPLAT(_mm_cvtsi64_si128, __m128i, long long, __builtin_ftl_vsplat, 8 | 512)
__FTLG_SPLAT(_mm_cvtsi64x_si128, __m128i, long long, __builtin_ftl_vsplat, 8 | 512) __FTLG_SPLAT(_mm_cvtsi32_si128, __m128i, int, __builtin_ftl_vsplat, 4 | 512)
inline __m128i _mm_set_epi32(int e3, int e2, int e1, int e0) {
  __m128i a, b, c, d, ab, cd, r;
  __builtin_ftl_vsplat(4 | 512, &a, e0);
  __builtin_ftl_vsplat(4 | 512, &b, e1);
  __builtin_ftl_vsplat(4 | 512, &c, e2);
  __builtin_ftl_vsplat(4 | 512, &d, e3);
  __builtin_ftl_vop(0x62, &ab, &a, &b);
  __builtin_ftl_vop(0x62, &cd, &c, &d);
  __builtin_ftl_vop(0x6C, &r, &ab, &cd);
  return r;
}
inline __m128i _mm_setr_epi32(int e0, int e1, int e2, int e3) { return _mm_set_epi32(e3, e2, e1, e0); }
inline unsigned long long __ftl_pack16(short a, short b, short c, short d) { return (unsigned long long)(unsigned short)a | (unsigned long long)(unsigned short)b << 16 | (unsigned long long)(unsigned short)c << 32 | (unsigned long long)(unsigned short)d << 48; }
inline unsigned long long __ftl_pack8(char a, char b, char c, char d, char e, char f, char g, char h) {
  return (unsigned long long)(unsigned char)a | (unsigned long long)(unsigned char)b << 8
       | (unsigned long long)(unsigned char)c << 16 | (unsigned long long)(unsigned char)d << 24
       | (unsigned long long)(unsigned char)e << 32 | (unsigned long long)(unsigned char)f << 40
       | (unsigned long long)(unsigned char)g << 48 | (unsigned long long)(unsigned char)h << 56;
}
inline __m128i _mm_setr_epi16(short e0, short e1, short e2, short e3, short e4, short e5, short e6, short e7) { return _mm_set_epi64x((long long)__ftl_pack16(e4, e5, e6, e7), (long long)__ftl_pack16(e0, e1, e2, e3)); }
inline __m128i _mm_set_epi16(short e7, short e6, short e5, short e4, short e3, short e2, short e1, short e0) { return _mm_setr_epi16(e0, e1, e2, e3, e4, e5, e6, e7); }
inline __m128i _mm_setr_epi8(char e0, char e1, char e2, char e3, char e4, char e5, char e6, char e7, char e8, char e9, char e10, char e11, char e12, char e13, char e14, char e15) { return _mm_set_epi64x((long long)__ftl_pack8(e8, e9, e10, e11, e12, e13, e14, e15), (long long)__ftl_pack8(e0, e1, e2, e3, e4, e5, e6, e7)); }
inline __m128i _mm_set_epi8(char e15, char e14, char e13, char e12, char e11, char e10, char e9, char e8, char e7, char e6, char e5, char e4, char e3, char e2, char e1, char e0) { return _mm_setr_epi8(e0, e1, e2, e3, e4, e5, e6, e7, e8, e9, e10, e11, e12, e13, e14, e15); }
__FTLG_LD(_mm_loadu_si128, __m128i, void, __builtin_ftl_vmov) __FTLG_LD(_mm_load_si128, __m128i, void, __builtin_ftl_vmov)
__FTLG_LD(_mm_lddqu_si128, __m128i, void, __builtin_ftl_vmov)
inline __m128i _mm_loadu_si64(const void* p) { long long x; memcpy(&x, p, 8); __m128i r; __builtin_ftl_vsplat(8 | 512, &r, x); return r; }
inline __m128i _mm_loadl_epi64(const void* p) { return _mm_loadu_si64(p); }
inline __m128i _mm_loadu_si32(const void* p) { int x; memcpy(&x, p, 4); __m128i r; __builtin_ftl_vsplat(4 | 512, &r, x); return r; }
__FTLG_ST(_mm_storeu_si128, void, __m128i, __builtin_ftl_vmov) __FTLG_ST(_mm_store_si128, void, __m128i, __builtin_ftl_vmov)
__FTLG_ST(_mm_stream_si128, void, __m128i, __builtin_ftl_vmov)
inline long long _mm_cvtsi128_si64(__m128i a) { return __builtin_ftl_vtoint(3, &a); }
inline long long _mm_cvtsi128_si64x(__m128i a) { return __builtin_ftl_vtoint(3, &a); }
__FTLG_TOINT(_mm_cvtsi128_si32, int, __m128i, 4)
inline void _mm_storel_epi64(void* p, __m128i a) { long long x = __builtin_ftl_vtoint(3, &a); memcpy(p, &x, 8); }
inline void _mm_storeu_si64(void* p, __m128i a) { _mm_storel_epi64(p, a); }
__FTLG_TOINT(_mm_movemask_epi8, int, __m128i, 0)

#define __FTL_ZB(name, enc)                                                                                    \
  inline __m512i name(__m512i a, __m512i b) { __m512i r; __builtin_ftl_vopk(__FTL_Z | (enc), &r, &a, &b, &b, 0, &r); return r; }
#define __FTL_ZBM(name, enc)                                                                                   \
  __FTL_ZB(_mm512_##name, enc)                                                                                 \
  inline __m512i _mm512_mask_##name(__m512i s, __mmask64 k, __m512i a, __m512i b) { __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_KM | (enc), &r, &a, &b, &b, k, &s); return r; } \
  inline __m512i _mm512_maskz_##name(__mmask64 k, __m512i a, __m512i b) { __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_KM | __FTL_KZ | (enc), &r, &a, &b, &b, k, &r); return r; }
#define __FTL_VL256 (__FTL_EV | __FTL_L | __FTL_D256 | __FTL_X256 | __FTL_Y256)
#define __FTL_VLBM1(pre, T, L, name, enc)                                                                      \
  inline T pre##_mask_##name(T s, __mmask64 k, T a, T b) { T r; __builtin_ftl_vopk((L) | __FTL_KM | (enc), &r, &a, &b, &b, k, &s); return r; } \
  inline T pre##_maskz_##name(__mmask64 k, T a, T b) { T r; __builtin_ftl_vopk((L) | __FTL_KM | __FTL_KZ | (enc), &r, &a, &b, &b, k, &r); return r; }
#define __FTLG_VLBM(name, enc) __FTL_VLBM1(_mm256, __m256i, __FTL_VL256, name, enc) __FTL_VLBM1(_mm, __m128i, __FTL_EV, name, enc)
#define __FTLG_VOP2(P, V, n, enc) inline V P##_##n(V a, V b) { V r; __builtin_ftl_vop(enc, &r, &a, &b); return r; }
#define __FTLG_VOP1(P, R, A, n, enc) inline R P##_##n(A a) { R r; __builtin_ftl_vop(enc, &r, &a, &a); return r; }
#define __FTLG_VB(n, enc) __FTLG_VOP2(_mm, __m128i, n, enc) __FTLG_VOP2(_mm256, __m256i, n, enc | __FTL_Y)
#define __FTLG_VBZ(n, enc, z) __FTLG_VB(n, enc) __FTL_ZBM(n, z)
#define __FTLG_VBZL(n, enc, z) __FTLG_VB(n, enc) __FTL_ZBM(n, z) __FTLG_VLBM(n, z)
#define __FTLG_VB2(n, enc) __FTLG_VOP2(_mm, __m128i, n##_si128, enc) __FTLG_VOP2(_mm256, __m256i, n##_si256, enc | __FTL_Y)
#define __FTLG_VABS(n, o)                                                                                     \
  __FTLG_VOP1(_mm, __m128i, __m128i, n, __FTL_E38(o) | __FTL_EUN) __FTLG_VOP1(_mm256, __m256i, __m256i, n, __FTL_E38(o) | __FTL_EUN | __FTL_Y)
#define __FTLG_VCVT(n, o, e128)                                                                               \
  __FTLG_VOP1(_mm, __m128i, __m128i, n, __FTL_E38(o) | __FTL_EUN e128) __FTLG_VOP1(_mm256, __m256i, __m128i, n, __FTL_E38(o) | __FTL_EUN | __FTL_L | __FTL_D256)
#define __FTLG_VSH(s, w, o, z)                                                                                 \
  inline __m128i _mm_##s##_##w(__m128i a, __m128i b) { __m128i r; __builtin_ftl_vop(o, &r, &a, &b); return r; } \
  inline __m256i _mm256_##s##_##w(__m256i a, __m128i c) { __m256i r; __builtin_ftl_vop(o | __FTL_L | __FTL_D256 | __FTL_X256, &r, &a, &c); return r; } \
  inline __m128i _mm_##s##i_##w(__m128i a, int n) { return _mm_##s##_##w(a, _mm_cvtsi32_si128(n)); }         \
  inline __m256i _mm256_##s##i_##w(__m256i a, int n) { return _mm256_##s##_##w(a, _mm_cvtsi32_si128(n)); }  \
  __FTLG_ZSH(s, w, z)
#define __FTLG_ZSH(s, w, z)                                                                                   \
  inline __m512i _mm512_##s##_##w(__m512i a, __m128i c) { __m512i r; __builtin_ftl_vopk(__FTL_EV | __FTL_L512 | __FTL_D512 | __FTL_X512 | (z), &r, &a, &c, &c, 0, &r); return r; } \
  inline __m512i _mm512_##s##i_##w(__m512i a, unsigned n) { return _mm512_##s##_##w(a, _mm_cvtsi32_si128(n)); }
__FTLG_VB2(and, 0xDB) __FTLG_VB2(andnot, 0xDF) __FTLG_VB2(or, 0xEB) __FTLG_VB2(xor, 0xEF) __FTLG_VBZL(add_epi8, 0xFC, 0xFC) __FTLG_VBZL(add_epi16, 0xFD, 0xFD)
__FTLG_VBZL(add_epi32, 0xFE, 0xFE) __FTLG_VBZL(add_epi64, 0xD4, 0xD4 | __FTL_W) __FTLG_VBZL(sub_epi8, 0xF8, 0xF8) __FTLG_VBZL(sub_epi16, 0xF9, 0xF9)
__FTLG_VBZL(sub_epi32, 0xFA, 0xFA) __FTLG_VBZL(sub_epi64, 0xFB, 0xFB | __FTL_W) __FTLG_VBZ(adds_epi8, 0xEC, 0xEC) __FTLG_VBZ(adds_epi16, 0xED, 0xED)
__FTLG_VBZ(adds_epu8, 0xDC, 0xDC) __FTLG_VBZ(adds_epu16, 0xDD, 0xDD) __FTLG_VBZ(subs_epi8, 0xE8, 0xE8) __FTLG_VBZ(subs_epi16, 0xE9, 0xE9)
__FTLG_VBZ(subs_epu8, 0xD8, 0xD8) __FTLG_VBZ(subs_epu16, 0xD9, 0xD9) __FTLG_VB(cmpeq_epi8, 0x74) __FTLG_VB(cmpeq_epi16, 0x75) __FTLG_VB(cmpeq_epi32, 0x76)
__FTLG_VB(cmpgt_epi8, 0x64) __FTLG_VB(cmpgt_epi16, 0x65) __FTLG_VB(cmpgt_epi32, 0x66) __FTLG_VBZL(min_epu8, 0xDA, 0xDA) __FTLG_VBZL(max_epu8, 0xDE, 0xDE)
__FTLG_VBZ(min_epi16, 0xEA, 0xEA) __FTLG_VBZ(max_epi16, 0xEE, 0xEE) __FTLG_VBZ(avg_epu8, 0xE0, 0xE0) __FTLG_VBZ(avg_epu16, 0xE3, 0xE3)
__FTLG_VBZ(mullo_epi16, 0xD5, 0xD5) __FTLG_VBZ(mulhi_epi16, 0xE5, 0xE5) __FTLG_VBZ(mulhi_epu16, 0xE4, 0xE4) __FTLG_VBZ(mul_epu32, 0xF4, 0xF4 | __FTL_W)
__FTLG_VBZ(madd_epi16, 0xF5, 0xF5) __FTLG_VB(sad_epu8, 0xF6) __FTLG_VBZ(unpacklo_epi8, 0x60, 0x60) __FTLG_VBZ(unpacklo_epi16, 0x61, 0x61)
__FTLG_VBZ(unpacklo_epi32, 0x62, 0x62) __FTLG_VBZ(unpacklo_epi64, 0x6C, 0x6C | __FTL_W) __FTLG_VBZ(unpackhi_epi8, 0x68, 0x68)
__FTLG_VBZ(unpackhi_epi16, 0x69, 0x69) __FTLG_VBZ(unpackhi_epi32, 0x6A, 0x6A) __FTLG_VBZ(unpackhi_epi64, 0x6D, 0x6D | __FTL_W)
__FTLG_VBZ(packs_epi16, 0x63, 0x63) __FTLG_VBZ(packs_epi32, 0x6B, 0x6B) __FTLG_VBZ(packus_epi16, 0x67, 0x67)
__FTLG_VBZL(shuffle_epi8, __FTL_E38(0x00), __FTL_E38(0x00)) __FTLG_VBZ(maddubs_epi16, __FTL_E38(0x04), __FTL_E38(0x04)) __FTLG_VB(hadd_epi16, __FTL_E38(0x01))
__FTLG_VB(hadd_epi32, __FTL_E38(0x02)) __FTLG_VB(sign_epi8, __FTL_E38(0x08)) __FTLG_VB(sign_epi16, __FTL_E38(0x09)) __FTLG_VB(sign_epi32, __FTL_E38(0x0A))
__FTLG_VB(mulhrs_epi16, __FTL_E38(0x0B)) __FTLG_VBZ(mul_epi32, __FTL_E38(0x28), __FTL_E38(0x28) | __FTL_W) __FTLG_VB(cmpeq_epi64, __FTL_E38(0x29))
__FTLG_VBZ(packus_epi32, __FTL_E38(0x2B), __FTL_E38(0x2B)) __FTLG_VBZ(min_epi8, __FTL_E38(0x38), __FTL_E38(0x38))
__FTLG_VBZL(min_epi32, __FTL_E38(0x39), __FTL_E38(0x39)) __FTLG_VBZ(min_epu16, __FTL_E38(0x3A), __FTL_E38(0x3A))
__FTLG_VBZL(min_epu32, __FTL_E38(0x3B), __FTL_E38(0x3B)) __FTLG_VBZ(max_epi8, __FTL_E38(0x3C), __FTL_E38(0x3C))
__FTLG_VBZL(max_epi32, __FTL_E38(0x3D), __FTL_E38(0x3D)) __FTLG_VBZ(max_epu16, __FTL_E38(0x3E), __FTL_E38(0x3E))
__FTLG_VBZL(max_epu32, __FTL_E38(0x3F), __FTL_E38(0x3F)) __FTLG_VBZ(mullo_epi32, __FTL_E38(0x40), __FTL_E38(0x40)) __FTLG_VB(cmpgt_epi64, __FTL_E38(0x37))
__FTLG_VABS(abs_epi8, 0x1C) __FTLG_VABS(abs_epi16, 0x1D) __FTLG_VABS(abs_epi32, 0x1E) __FTLG_VCVT(cvtepi8_epi16, 0x20, ) __FTLG_VCVT(cvtepi8_epi32, 0x21, )
__FTLG_VCVT(cvtepi8_epi64, 0x22, ) __FTLG_VCVT(cvtepi16_epi32, 0x23, ) __FTLG_VCVT(cvtepi16_epi64, 0x24, ) __FTLG_VCVT(cvtepi32_epi64, 0x25, )
__FTLG_VCVT(cvtepu8_epi16, 0x30, ) __FTLG_VCVT(cvtepu8_epi32, 0x31, ) __FTLG_VCVT(cvtepu8_epi64, 0x32, ) __FTLG_VCVT(cvtepu16_epi32, 0x33, )
__FTLG_VCVT(cvtepu16_epi64, 0x34, ) __FTLG_VCVT(cvtepu32_epi64, 0x35, )
inline __m128i _mm_cmplt_epi8(__m128i a, __m128i b) { return _mm_cmpgt_epi8(b, a); }
inline __m128i _mm_cmplt_epi16(__m128i a, __m128i b) { return _mm_cmpgt_epi16(b, a); }
inline __m128i _mm_cmplt_epi32(__m128i a, __m128i b) { return _mm_cmpgt_epi32(b, a); }
__FTLG_VSH(sll, epi16, 0xF1, 0xF1) __FTLG_VSH(sll, epi32, 0xF2, 0xF2) __FTLG_VSH(sll, epi64, 0xF3, 0xF3 | __FTL_W) __FTLG_VSH(srl, epi16, 0xD1, 0xD1)
__FTLG_VSH(srl, epi32, 0xD2, 0xD2) __FTLG_VSH(srl, epi64, 0xD3, 0xD3 | __FTL_W) __FTLG_VSH(sra, epi16, 0xE1, 0xE1) __FTLG_VSH(sra, epi32, 0xE2, 0xE2)
__FTLG_ZSH(sra, epi64, 0xE2 | __FTL_W)
#define __ftl_psrldq(__ftl_N, __ftl_a_arg) ({ __m128i __ftl_a_ = (__ftl_a_arg); __m128i r; __builtin_ftl_vop(__FTL_EEXT(0x73, 3) | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_pslldq(__ftl_N, __ftl_a_arg) ({ __m128i __ftl_a_ = (__ftl_a_arg); __m128i r; __builtin_ftl_vop(__FTL_EEXT(0x73, 7) | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_palignr(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m128i __ftl_a_ = (__ftl_a_arg); __m128i __ftl_b_ = (__ftl_b_arg); __m128i r; __builtin_ftl_vop(__FTL_E3A(0x0F) | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_pshufd(__ftl_N, __ftl_a_arg) ({ __m128i __ftl_a_ = (__ftl_a_arg); __m128i r; __builtin_ftl_vop(0x70 | __FTL_EUN | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_pshuflw(__ftl_N, __ftl_a_arg) ({ __m128i __ftl_a_ = (__ftl_a_arg); __m128i r; __builtin_ftl_vop(0x70 | 1024 | __FTL_EUN | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_pshufhw(__ftl_N, __ftl_a_arg) ({ __m128i __ftl_a_ = (__ftl_a_arg); __m128i r; __builtin_ftl_vop(0x70 | 2048 | __FTL_EUN | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_pclmul(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m128i __ftl_a_ = (__ftl_a_arg); __m128i __ftl_b_ = (__ftl_b_arg); __m128i r; __builtin_ftl_vop(__FTL_E3A(0x44) | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_pextr(__ftl_B, __ftl_N, __ftl_a_arg) ({ __m128i __ftl_a_ = (__ftl_a_arg); __builtin_ftl_vtoint(11 | (((__ftl_N) & 15L) << 8) | ((long)(__ftl_B) << 16), &__ftl_a_); })
#define __ftl_pblendw(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m128i __ftl_a_ = (__ftl_a_arg); __m128i __ftl_b_ = (__ftl_b_arg); __m128i r; __builtin_ftl_vop(__FTL_E3A(0x0E) | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_b_); r; })
inline long long _mm_extract_epi64(__m128i a, int i) { return _mm_cvtsi128_si64(i & 1 ? _mm_unpackhi_epi64(a, a) : a); }
inline int _mm_extract_epi32(__m128i a, int i) { long long q = _mm_extract_epi64(a, i >> 1 & 1); return (int)(i & 1 ? q >> 32 : q); }
inline int _mm_extract_epi16(__m128i a, int i) { return (unsigned short)(_mm_extract_epi64(a, i >> 2 & 1) >> 16 * (i & 3)); }
inline int _mm_extract_epi8(__m128i a, int i) { return (unsigned char)(_mm_extract_epi64(a, i >> 3 & 1) >> 8 * (i & 7)); }
inline __m128i _mm_insert_epi64(__m128i a, long long x, int i) { long long lo = _mm_cvtsi128_si64(a), hi = _mm_extract_epi64(a, 1); return i & 1 ? _mm_set_epi64x(x, lo) : _mm_set_epi64x(hi, x); }
#define __FTLG_INS(w, sh, lk, msk, UT) inline __m128i _mm_insert_epi##w(__m128i a, int x, int i) { long long q = _mm_extract_epi64(a, i >> sh & 1); unsigned long long m = msk << w * (i & lk); q = (long long)(((unsigned long long)q & ~m) | ((unsigned long long)(UT)x << w * (i & lk))); return _mm_insert_epi64(a, q, i >> sh & 1); }
__FTLG_INS(32, 1, 1, 0xFFFFFFFFull, unsigned) __FTLG_INS(16, 2, 3, 0xFFFFull, unsigned short) __FTLG_INS(8, 3, 7, 0xFFull, unsigned char)
inline int _mm_testz_si128(__m128i a, __m128i b) { if (__builtin_ftl_isa() & 8) return (int)__builtin_ftl_vtest(12, &a, &b); __m128i t = _mm_and_si128(a, b); return _mm_cvtsi128_si64(_mm_or_si128(t, _mm_unpackhi_epi64(t, t))) == 0; }
inline int _mm_testc_si128(__m128i a, __m128i b) { if (__builtin_ftl_isa() & 8) return (int)__builtin_ftl_vtest(13, &a, &b); return _mm_testz_si128(_mm_andnot_si128(a, _mm_set1_epi8(-1)), b); }
inline int _mm_testnzc_si128(__m128i a, __m128i b) { if (__builtin_ftl_isa() & 8) return (int)__builtin_ftl_vtest(14, &a, &b); return !_mm_testz_si128(a, b) && !_mm_testc_si128(a, b); }
inline int _mm_test_all_zeros(__m128i m, __m128i a) { return _mm_testz_si128(m, a); }
inline int _mm_test_all_ones(__m128i a) { return _mm_movemask_epi8(_mm_cmpeq_epi8(a, _mm_set1_epi8(-1))) == 0xFFFF; }
inline __m128i _mm_blendv_epi8(__m128i a, __m128i b, __m128i m) { __m128i z, s, x, y; __builtin_ftl_vsplat(8, &z, 0); __builtin_ftl_vop(0x64, &s, &z, &m); __builtin_ftl_vop(0xDF, &x, &s, &a); __builtin_ftl_vop(0xDB, &y, &s, &b); __builtin_ftl_vop(0xEB, &x, &x, &y); return x; }
__FTLG_V1(_mm_minpos_epu16, __m128i, __m128i, __FTL_E38(0x41) | __FTL_EUN)
__FTLG_CAST(_mm_castsi128_ps, __m128, __m128i, __builtin_ftl_vmov) __FTLG_CAST(_mm_castsi128_pd, __m128d, __m128i, __builtin_ftl_vmov)
__FTLG_CAST(_mm_castps_si128, __m128i, __m128, __builtin_ftl_vmov) __FTLG_CAST(_mm_castpd_si128, __m128i, __m128d, __builtin_ftl_vmov)
__FTLG_CAST(_mm_castps_pd, __m128d, __m128, __builtin_ftl_vmov) __FTLG_CAST(_mm_castpd_ps, __m128, __m128d, __builtin_ftl_vmov)
__FTLG_TOINT(_mm_movemask_ps, int, __m128, 1) __FTLG_TOINT(_mm_movemask_pd, int, __m128d, 2) __FTLG_LD(_mm_loadu_ps, __m128, float, __builtin_ftl_vmov)
__FTLG_LD(_mm_loadu_pd, __m128d, double, __builtin_ftl_vmov) __FTLG_ST(_mm_storeu_ps, float, __m128, __builtin_ftl_vmov)
__FTLG_ST(_mm_storeu_pd, double, __m128d, __builtin_ftl_vmov)
inline __m128d _mm_blendv_pd(__m128d a, __m128d b, __m128d m) { __m128i h = _mm_srai_epi32(_mm_castpd_si128(m), 31), s; __builtin_ftl_vop(0x70 | __FTL_EUN | __FTL_EIMM(0xF5), &s, &h, &h); return _mm_castsi128_pd(_mm_or_si128(_mm_andnot_si128(s, _mm_castpd_si128(a)), _mm_and_si128(s, _mm_castpd_si128(b)))); }
inline __m128 _mm_blendv_ps(__m128 a, __m128 b, __m128 m) { __m128i s = _mm_srai_epi32(_mm_castps_si128(m), 31); return _mm_castsi128_ps(_mm_or_si128(_mm_andnot_si128(s, _mm_castps_si128(a)), _mm_and_si128(s, _mm_castps_si128(b)))); }
inline void _mm_pause() { __builtin_ftl_asm(5); }
inline void _mm_sfence() { __builtin_ftl_asm(8); }
inline void _mm_lfence() { __builtin_ftl_asm(7); }
inline void _mm_mfence() { __builtin_ftl_asm(6); }
inline void _mm_prefetch(const void*, int) {}
inline void _mm256_zeroupper() {}
inline void _mm256_zeroall() {}
#ifdef __cplusplus
inline __m128i operator&(__m128i a, __m128i b) { return _mm_and_si128(a, b); }
inline __m128i operator|(__m128i a, __m128i b) { return _mm_or_si128(a, b); }
inline __m128i operator^(__m128i a, __m128i b) { return _mm_xor_si128(a, b); }
#endif

inline __m256i _mm256_setzero_si256() { __m256i r; __builtin_ftl_vsplat(8 | 256, &r, 0); return r; }
inline __m256i _mm256_undefined_si256() { return _mm256_setzero_si256(); }
inline __m256i _mm256_set1_epi8(char x) { __m256i r; __builtin_ftl_vsplat(4 | 256, &r, (unsigned char)x * 0x1010101u); return r; }
inline __m256i _mm256_set1_epi16(short x) { __m256i r; __builtin_ftl_vsplat(4 | 256, &r, (unsigned short)x * 0x10001u); return r; }
__FTLG_SPLAT(_mm256_set1_epi32, __m256i, int, __builtin_ftl_vsplat, 4 | 256) __FTLG_SPLAT(_mm256_set1_epi64x, __m256i, long long, __builtin_ftl_vsplat, 8 | 256)
__FTLG_LD(_mm256_loadu_si256, __m256i, void, __builtin_ftl_ymov) __FTLG_LD(_mm256_load_si256, __m256i, void, __builtin_ftl_ymov)
__FTLG_LD(_mm256_lddqu_si256, __m256i, void, __builtin_ftl_ymov) __FTLG_LD(_mm256_stream_load_si256, __m256i, void, __builtin_ftl_ymov)
__FTLG_ST(_mm256_storeu_si256, void, __m256i, __builtin_ftl_ymov) __FTLG_ST(_mm256_store_si256, void, __m256i, __builtin_ftl_ymov)
__FTLG_ST(_mm256_stream_si256, void, __m256i, __builtin_ftl_ymov)
__FTLG_V1(_mm256_castsi256_si128, __m128i, __m256i, 0x6F | __FTL_EUN | __FTL_VEX | __FTL_X256)
__FTLG_V1(_mm256_castsi128_si256, __m256i, __m128i, 0x6F | __FTL_EUN | __FTL_VEX | __FTL_D256)
inline __m256i _mm256_zextsi128_si256(__m128i a) { return _mm256_castsi128_si256(a); }
#define __ftl_vextracti128(__ftl_N, __ftl_a_arg) ({ __m256i __ftl_a_ = (__ftl_a_arg); __m128i r; __builtin_ftl_vop(__FTL_E3A(0x39) | __FTL_L | __FTL_X256 | __FTL_REV | __FTL_EUN | __FTL_EIMM((__ftl_N) & 1), &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_vinserti128(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m256i __ftl_a_ = (__ftl_a_arg); __m128i __ftl_b_ = (__ftl_b_arg); __m256i r; __builtin_ftl_vop(__FTL_E3A(0x38) | __FTL_L | __FTL_D256 | __FTL_X256 | __FTL_EIMM((__ftl_N) & 1), &r, &__ftl_a_, &__ftl_b_); r; })
#define __FTL_VEXTRACTI128(n) (__FTL_E3A(0x39) | __FTL_L | __FTL_X256 | __FTL_REV | __FTL_EUN | __FTL_EIMM(n))
#define __FTL_VINSERTI128(n) (__FTL_E3A(0x38) | __FTL_L | __FTL_D256 | __FTL_X256 | __FTL_EIMM(n))
inline __m128i _mm256_extracti128_si256(__m256i a, int i) { __m128i r; if (i & 1) __builtin_ftl_vop(__FTL_VEXTRACTI128(1), &r, &a, &a); else __builtin_ftl_vop(__FTL_VEXTRACTI128(0), &r, &a, &a); return r; }
inline __m128i _mm256_extractf128_si256(__m256i a, int i) { return _mm256_extracti128_si256(a, i); }
inline __m256i _mm256_inserti128_si256(__m256i a, __m128i b, int i) { __m256i r; if (i & 1) __builtin_ftl_vop(__FTL_VINSERTI128(1), &r, &a, &b); else __builtin_ftl_vop(__FTL_VINSERTI128(0), &r, &a, &b); return r; }
inline __m256i _mm256_insertf128_si256(__m256i a, __m128i b, int i) { return _mm256_inserti128_si256(a, b, i); }
inline __m256i __ftl_v256(__m128i lo, __m128i hi) { __m256i r; __builtin_ftl_vop(__FTL_E3A(0x38) | __FTL_L | __FTL_D256 | __FTL_EIMM(1), &r, &lo, &hi); return r; }
inline __m128i __ftl_lo128(__m256i a) { return _mm256_castsi256_si128(a); }
__FTLG_V1(__ftl_hi128, __m128i, __m256i, __FTL_VEXTRACTI128(1))
inline __m256i _mm256_broadcastsi128_si256(__m128i a) { return __ftl_v256(a, a); }
inline __m256i _mm_broadcastsi128_si256(__m128i a) { return __ftl_v256(a, a); }
inline __m256i _mm256_set_m128i(__m128i hi, __m128i lo) { return __ftl_v256(lo, hi); }
inline __m256i _mm256_setr_m128i(__m128i lo, __m128i hi) { return __ftl_v256(lo, hi); }
inline __m256i _mm256_loadu2_m128i(const void* hi, const void* lo) { return __ftl_v256(_mm_loadu_si128(lo), _mm_loadu_si128(hi)); }
inline void _mm256_storeu2_m128i(void* hi, void* lo, __m256i a) { _mm_storeu_si128(lo, __ftl_lo128(a)); _mm_storeu_si128(hi, __ftl_hi128(a)); }
inline __m256i _mm256_set_epi64x(long long e3, long long e2, long long e1, long long e0) { return __ftl_v256(_mm_set_epi64x(e1, e0), _mm_set_epi64x(e3, e2)); }
inline __m256i _mm256_setr_epi64x(long long e0, long long e1, long long e2, long long e3) { return _mm256_set_epi64x(e3, e2, e1, e0); }
inline __m256i _mm256_set_epi32(int e7, int e6, int e5, int e4, int e3, int e2, int e1, int e0) { return __ftl_v256(_mm_set_epi32(e3, e2, e1, e0), _mm_set_epi32(e7, e6, e5, e4)); }
inline __m256i _mm256_setr_epi32(int e0, int e1, int e2, int e3, int e4, int e5, int e6, int e7) { return _mm256_set_epi32(e7, e6, e5, e4, e3, e2, e1, e0); }
inline __m256i _mm256_setr_epi16(short e0, short e1, short e2, short e3, short e4, short e5, short e6, short e7, short e8, short e9, short e10, short e11, short e12, short e13, short e14, short e15) { return __ftl_v256(_mm_setr_epi16(e0, e1, e2, e3, e4, e5, e6, e7), _mm_setr_epi16(e8, e9, e10, e11, e12, e13, e14, e15)); }
inline __m256i _mm256_set_epi16(short e15, short e14, short e13, short e12, short e11, short e10, short e9, short e8, short e7, short e6, short e5, short e4, short e3, short e2, short e1, short e0) { return _mm256_setr_epi16(e0, e1, e2, e3, e4, e5, e6, e7, e8, e9, e10, e11, e12, e13, e14, e15); }
inline __m256i _mm256_setr_epi8(char e0, char e1, char e2, char e3, char e4, char e5, char e6, char e7, char e8,
                                char e9, char e10, char e11, char e12, char e13, char e14, char e15, char e16,
                                char e17, char e18, char e19, char e20, char e21, char e22, char e23, char e24,
                                char e25, char e26, char e27, char e28, char e29, char e30, char e31) {
  return __ftl_v256(_mm_setr_epi8(e0, e1, e2, e3, e4, e5, e6, e7, e8, e9, e10, e11, e12, e13, e14, e15),
                    _mm_setr_epi8(e16, e17, e18, e19, e20, e21, e22, e23, e24, e25, e26, e27, e28, e29, e30, e31));
}
inline __m256i _mm256_set_epi8(char e31, char e30, char e29, char e28, char e27, char e26, char e25, char e24,
                               char e23, char e22, char e21, char e20, char e19, char e18, char e17, char e16,
                               char e15, char e14, char e13, char e12, char e11, char e10, char e9, char e8, char e7,
                               char e6, char e5, char e4, char e3, char e2, char e1, char e0) {
  return _mm256_setr_epi8(e0, e1, e2, e3, e4, e5, e6, e7, e8, e9, e10, e11, e12, e13, e14, e15, e16, e17, e18, e19,
                          e20, e21, e22, e23, e24, e25, e26, e27, e28, e29, e30, e31);
}
__FTLG_TOINT(_mm256_movemask_epi8, int, __m256i, 0 | 16) __FTLG_V2(_mm256_hadds_epi16, __m256i, __FTL_E38(0x03) | __FTL_Y)
__FTLG_V2(_mm256_hsub_epi16, __m256i, __FTL_E38(0x05) | __FTL_Y) __FTLG_V2(_mm256_hsub_epi32, __m256i, __FTL_E38(0x06) | __FTL_Y)
__FTLG_V2(_mm256_sllv_epi32, __m256i, __FTL_E38(0x47) | __FTL_Y) __FTLG_V2(_mm256_sllv_epi64, __m256i, __FTL_E38(0x47) | __FTL_W | __FTL_Y)
__FTLG_V2(_mm256_srlv_epi32, __m256i, __FTL_E38(0x45) | __FTL_Y) __FTLG_V2(_mm256_srlv_epi64, __m256i, __FTL_E38(0x45) | __FTL_W | __FTL_Y)
__FTLG_V2(_mm256_srav_epi32, __m256i, __FTL_E38(0x46) | __FTL_Y) __FTLG_V2(_mm_sllv_epi32, __m128i, __FTL_E38(0x47) | __FTL_VEX)
__FTLG_V2(_mm_sllv_epi64, __m128i, __FTL_E38(0x47) | __FTL_W | __FTL_VEX) __FTLG_V2(_mm_srlv_epi32, __m128i, __FTL_E38(0x45) | __FTL_VEX)
__FTLG_V2(_mm_srlv_epi64, __m128i, __FTL_E38(0x45) | __FTL_W | __FTL_VEX) __FTLG_V2(_mm_srav_epi32, __m128i, __FTL_E38(0x46) | __FTL_VEX)
inline __m256i _mm256_permutevar8x32_epi32(__m256i a, __m256i idx) { __m256i r; __builtin_ftl_vop(__FTL_E38(0x36) | __FTL_Y, &r, &idx, &a); return r; }
inline __m256i _mm256_cmplt_epi8(__m256i a, __m256i b) { return _mm256_cmpgt_epi8(b, a); }
__FTLG_VCVT(broadcastb_epi8, 0x78, | __FTL_VEX) __FTLG_VCVT(broadcastw_epi16, 0x79, | __FTL_VEX) __FTLG_VCVT(broadcastd_epi32, 0x58, | __FTL_VEX)
__FTLG_VCVT(broadcastq_epi64, 0x59, | __FTL_VEX)
#define __ftl_psrldq256(__ftl_N, __ftl_a_arg) ({ __m256i __ftl_a_ = (__ftl_a_arg); __m256i r; __builtin_ftl_vop(__FTL_EEXT(0x73, 3) | __FTL_EIMM((__ftl_N)) | __FTL_Y, &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_pslldq256(__ftl_N, __ftl_a_arg) ({ __m256i __ftl_a_ = (__ftl_a_arg); __m256i r; __builtin_ftl_vop(__FTL_EEXT(0x73, 7) | __FTL_EIMM((__ftl_N)) | __FTL_Y, &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_palignr256(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m256i __ftl_a_ = (__ftl_a_arg); __m256i __ftl_b_ = (__ftl_b_arg); __m256i r; __builtin_ftl_vop(__FTL_E3A(0x0F) | __FTL_EIMM((__ftl_N)) | __FTL_Y, &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_pshufd256(__ftl_N, __ftl_a_arg) ({ __m256i __ftl_a_ = (__ftl_a_arg); __m256i r; __builtin_ftl_vop(0x70 | __FTL_EUN | __FTL_EIMM((__ftl_N)) | __FTL_Y, &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_pshuflw256(__ftl_N, __ftl_a_arg) ({ __m256i __ftl_a_ = (__ftl_a_arg); __m256i r; __builtin_ftl_vop(0x70 | 1024 | __FTL_EUN | __FTL_EIMM((__ftl_N)) | __FTL_Y, &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_pshufhw256(__ftl_N, __ftl_a_arg) ({ __m256i __ftl_a_ = (__ftl_a_arg); __m256i r; __builtin_ftl_vop(0x70 | 2048 | __FTL_EUN | __FTL_EIMM((__ftl_N)) | __FTL_Y, &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_vpermq(__ftl_N, __ftl_a_arg) ({ __m256i __ftl_a_ = (__ftl_a_arg); __m256i r; __builtin_ftl_vop(__FTL_E3A(0x00) | __FTL_W | __FTL_EUN | __FTL_EIMM((__ftl_N)) | __FTL_Y, &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_vperm2i128(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m256i __ftl_a_ = (__ftl_a_arg); __m256i __ftl_b_ = (__ftl_b_arg); __m256i r; __builtin_ftl_vop(__FTL_E3A(0x46) | __FTL_EIMM((__ftl_N)) | __FTL_Y, &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_vpblendd256(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m256i __ftl_a_ = (__ftl_a_arg); __m256i __ftl_b_ = (__ftl_b_arg); __m256i r; __builtin_ftl_vop(__FTL_E3A(0x02) | __FTL_EIMM((__ftl_N)) | __FTL_Y, &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_vpblendd(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m128i __ftl_a_ = (__ftl_a_arg); __m128i __ftl_b_ = (__ftl_b_arg); __m128i r; __builtin_ftl_vop(__FTL_E3A(0x02) | __FTL_EIMM((__ftl_N)) | __FTL_VEX, &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_pblendw256(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m256i __ftl_a_ = (__ftl_a_arg); __m256i __ftl_b_ = (__ftl_b_arg); __m256i r; __builtin_ftl_vop(__FTL_E3A(0x0E) | __FTL_EIMM((__ftl_N)) | __FTL_Y, &r, &__ftl_a_, &__ftl_b_); r; })
inline __m256i _mm256_permute4x64_epi64(__m256i a, int imm) { long long v[4], r[4]; _mm256_storeu_si256(v, a); for (int i = 0; i < 4; i++) r[i] = v[imm >> 2 * i & 3]; return _mm256_loadu_si256(r); }
inline __m256i _mm256_permute2x128_si256(__m256i a, __m256i b, int imm) { __m128i h[4] = {__ftl_lo128(a), __ftl_hi128(a), __ftl_lo128(b), __ftl_hi128(b)}; __m128i z = _mm_setzero_si128(); return __ftl_v256(imm & 8 ? z : h[imm & 3], imm & 0x80 ? z : h[imm >> 4 & 3]); }
inline __m256i _mm256_permute2f128_si256(__m256i a, __m256i b, int imm) { return _mm256_permute2x128_si256(a, b, imm); }
inline __m256i _mm256_blend_epi32(__m256i a, __m256i b, int imm) { __m256i m = _mm256_setr_epi32(imm & 1 ? -1 : 0, imm & 2 ? -1 : 0, imm & 4 ? -1 : 0, imm & 8 ? -1 : 0, imm & 16 ? -1 : 0, imm & 32 ? -1 : 0, imm & 64 ? -1 : 0, imm & 128 ? -1 : 0); return _mm256_or_si256(_mm256_andnot_si256(m, a), _mm256_and_si256(m, b)); }
inline __m128i _mm_blend_epi32(__m128i a, __m128i b, int imm) { __m128i m = _mm_setr_epi32(imm & 1 ? -1 : 0, imm & 2 ? -1 : 0, imm & 4 ? -1 : 0, imm & 8 ? -1 : 0); return _mm_or_si128(_mm_andnot_si128(m, a), _mm_and_si128(m, b)); }
inline __m256i _mm256_blend_epi16(__m256i a, __m256i b, int imm) { short v[16], u[16]; _mm256_storeu_si256(v, a); _mm256_storeu_si256(u, b); for (int i = 0; i < 16; i++) if (imm >> (i & 7) & 1) v[i] = u[i]; return _mm256_loadu_si256(v); }
inline __m256i _mm256_blendv_epi8(__m256i a, __m256i b, __m256i m) { __m256i r; __builtin_ftl_vop3(__FTL_E3A(0x4C) | __FTL_Y | __FTL_IS4, &r, &a, &b, &m); return r; }
__FTLG_V1(__ftl_hi128f, __m128i, __m256i, __FTL_E3A(0x19) | __FTL_L | __FTL_X256 | __FTL_REV | __FTL_EUN | __FTL_EIMM(1))
inline int _mm256_testz_si256(__m256i a, __m256i b) { if (__builtin_ftl_isa() & 128) return (int)__builtin_ftl_vtest(12 | 16, &a, &b); __m128i t = _mm_or_si128(_mm_and_si128(__ftl_lo128(a), __ftl_lo128(b)), _mm_and_si128(__ftl_hi128f(a), __ftl_hi128f(b))); return _mm_testz_si128(t, t); }
inline int _mm256_testc_si256(__m256i a, __m256i b) { if (__builtin_ftl_isa() & 128) return (int)__builtin_ftl_vtest(13 | 16, &a, &b); __m128i t = _mm_or_si128(_mm_andnot_si128(__ftl_lo128(a), __ftl_lo128(b)), _mm_andnot_si128(__ftl_hi128f(a), __ftl_hi128f(b))); return _mm_testz_si128(t, t); }
inline int _mm256_testnzc_si256(__m256i a, __m256i b) { if (__builtin_ftl_isa() & 128) return (int)__builtin_ftl_vtest(14 | 16, &a, &b); return !_mm256_testz_si256(a, b) && !_mm256_testc_si256(a, b); }
void __builtin_ftl_vmaskload(long enc, void* d, const void* p, const void* m);
void __builtin_ftl_vmaskstore(long enc, void* p, const void* m, const void* s);
#define __FTL_MASKLS(sfx, V, T, M, f, enc)                                                                     \
  inline V sfx##maskload_##f(const T* p, M m) { V r; __builtin_ftl_vmaskload(enc, &r, p, &m); return r; }       \
  inline void sfx##maskstore_##f(T* p, M m, V a) { __builtin_ftl_vmaskstore(enc, p, &m, &a); }
__FTL_MASKLS(_mm256_, __m256i, int, __m256i, epi32, 0x8C | __FTL_L) __FTL_MASKLS(_mm256_, __m256i, long long, __m256i, epi64, 0x8C | __FTL_L | __FTL_W)
__FTL_MASKLS(_mm_, __m128i, int, __m128i, epi32, 0x8C) __FTL_MASKLS(_mm_, __m128i, long long, __m128i, epi64, 0x8C | __FTL_W)
#define __FTLG_YEXT(w, T, h, l) inline T _mm256_extract_epi##w(__m256i a, int i) { return _mm_extract_epi##w(i & h ? __ftl_hi128(a) : __ftl_lo128(a), i & l); }
__FTLG_YEXT(64, long long, 2, 1) __FTLG_YEXT(32, int, 4, 3) __FTLG_YEXT(16, int, 8, 7) __FTLG_YEXT(8, int, 16, 15)
__FTLG_CAST(_mm256_castsi256_pd, __m256d, __m256i, __builtin_ftl_ymov) __FTLG_CAST(_mm256_castsi256_ps, __m256, __m256i, __builtin_ftl_ymov)
__FTLG_CAST(_mm256_castpd_si256, __m256i, __m256d, __builtin_ftl_ymov) __FTLG_CAST(_mm256_castps_si256, __m256i, __m256, __builtin_ftl_ymov)
__FTLG_CAST(_mm256_castpd_ps, __m256, __m256d, __builtin_ftl_ymov) __FTLG_CAST(_mm256_castps_pd, __m256d, __m256, __builtin_ftl_ymov)
__FTLG_TOINT(_mm256_movemask_pd, int, __m256d, 2 | 16) __FTLG_TOINT(_mm256_movemask_ps, int, __m256, 1 | 16)
inline __m256d _mm256_blendv_pd(__m256d a, __m256d b, __m256d m) { __m256d r; __builtin_ftl_vop3(__FTL_E3A(0x4B) | __FTL_Y | __FTL_IS4, &r, &a, &b, &m); return r; }
inline __m256 _mm256_blendv_ps(__m256 a, __m256 b, __m256 m) { __m256 r; __builtin_ftl_vop3(__FTL_E3A(0x4A) | __FTL_Y | __FTL_IS4, &r, &a, &b, &m); return r; }
__FTLG_LD(_mm256_loadu_pd, __m256d, double, __builtin_ftl_ymov) __FTLG_LD(_mm256_loadu_ps, __m256, float, __builtin_ftl_ymov)
__FTLG_ST(_mm256_storeu_pd, double, __m256d, __builtin_ftl_ymov) __FTLG_ST(_mm256_storeu_ps, float, __m256, __builtin_ftl_ymov)
#ifdef __cplusplus
inline __m256i operator&(__m256i a, __m256i b) { return _mm256_and_si256(a, b); }
inline __m256i operator|(__m256i a, __m256i b) { return _mm256_or_si256(a, b); }
inline __m256i operator^(__m256i a, __m256i b) { return _mm256_xor_si256(a, b); }
#endif
inline __m128i _mm_sha256rnds2_epu32(__m128i a, __m128i b, __m128i k) { __m128i r; __builtin_ftl_vop3(__FTL_E38(0xCB) | 3072 | __FTL_SSE | __FTL_XMM0, &r, &a, &b, &k); return r; }
__FTLG_V2(_mm_sha256msg1_epu32, __m128i, __FTL_E38(0xCC) | 3072 | __FTL_SSE) __FTLG_V2(_mm_sha256msg2_epu32, __m128i, __FTL_E38(0xCD) | 3072 | __FTL_SSE)
__FTLG_V2(_mm_sha1nexte_epu32, __m128i, __FTL_E38(0xC8) | 3072 | __FTL_SSE) __FTLG_V2(_mm_sha1msg1_epu32, __m128i, __FTL_E38(0xC9) | 3072 | __FTL_SSE)
__FTLG_V2(_mm_sha1msg2_epu32, __m128i, __FTL_E38(0xCA) | 3072 | __FTL_SSE)
#define __ftl_sha1rnds4(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m128i __ftl_a_ = (__ftl_a_arg); __m128i __ftl_b_ = (__ftl_b_arg); __m128i r; __builtin_ftl_vop(__FTL_E3A(0xCC) | 3072 | __FTL_SSE | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_b_); r; })
inline __m128i _mm_sha1rnds4_epu32(__m128i a, __m128i b, int f) {
  __m128i r;
  switch (f & 3) {
    case 0: __builtin_ftl_vop(__FTL_E3A(0xCC) | 3072 | __FTL_SSE | __FTL_EIMM(0), &r, &a, &b); break;
    case 1: __builtin_ftl_vop(__FTL_E3A(0xCC) | 3072 | __FTL_SSE | __FTL_EIMM(1), &r, &a, &b); break;
    case 2: __builtin_ftl_vop(__FTL_E3A(0xCC) | 3072 | __FTL_SSE | __FTL_EIMM(2), &r, &a, &b); break;
    default: __builtin_ftl_vop(__FTL_E3A(0xCC) | 3072 | __FTL_SSE | __FTL_EIMM(3), &r, &a, &b); break;
  }
  return r;
}
#define __FTLG_AES(op, o)                                                                                      \
  inline __m128i _mm_##op##_si128(__m128i a, __m128i k) { __m128i r; __builtin_ftl_vop(__FTL_E38(o), &r, &a, &k); return r; } \
  inline __m256i _mm256_##op##_epi128(__m256i a, __m256i k) { __m256i r; __builtin_ftl_vop(__FTL_E38(o) | __FTL_Y | __FTL_VEX, &r, &a, &k); return r; } \
  inline __m512i _mm512_##op##_epi128(__m512i a, __m512i k) { __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_E38(o), &r, &a, &k, &k, 0, &r); return r; }
__FTLG_AES(aesenc, 0xDC) __FTLG_AES(aesenclast, 0xDD) __FTLG_AES(aesdec, 0xDE) __FTLG_AES(aesdeclast, 0xDF)
__FTLG_V1(_mm_aesimc_si128, __m128i, __m128i, __FTL_E38(0xDB) | __FTL_EUN)
#define __ftl_aeskeygen(__ftl_N, __ftl_a_arg) ({ __m128i __ftl_a_ = (__ftl_a_arg); __m128i r; __builtin_ftl_vop(__FTL_E3A(0xDF) | __FTL_EUN | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_); r; })

#define __FTL_ZU(name, enc)                                                                                    \
  inline __m512i _mm512_##name(__m512i a) { __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_EUN | (enc), &r, &a, &a, &a, 0, &r); return r; } \
  inline __m512i _mm512_mask_##name(__m512i s, __mmask64 k, __m512i a) { __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_EUN | __FTL_KM | (enc), &r, &a, &a, &a, k, &s); return r; } \
  inline __m512i _mm512_maskz_##name(__mmask64 k, __m512i a) { __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_EUN | __FTL_KM | __FTL_KZ | (enc), &r, &a, &a, &a, k, &r); return r; }
#define __FTL_ZKM(name, ty, enc)                                                                               \
  inline ty _mm512_##name##_mask(__m512i a, __m512i b) { return (ty)__builtin_ftl_vopk(__FTL_Z | __FTL_KD | (enc), 0, &a, &b, &b, 0, 0); } \
  inline ty _mm512_mask_##name##_mask(ty k, __m512i a, __m512i b) { return (ty)__builtin_ftl_vopk(__FTL_Z | __FTL_KD | __FTL_KM | (enc), 0, &a, &b, &b, k, 0); }
#define __FTL_ZCMPS(t, ty, enc, eq, gt)                                                                        \
  __FTL_ZKM(cmpeq_##t, ty, eq) __FTL_ZKM(cmplt_##t, ty, (enc) | __FTL_EIMM(1))                                 \
  __FTL_ZKM(cmple_##t, ty, (enc) | __FTL_EIMM(2)) __FTL_ZKM(cmpneq_##t, ty, (enc) | __FTL_EIMM(4))            \
  __FTL_ZKM(cmpge_##t, ty, (enc) | __FTL_EIMM(5)) __FTL_ZKM(cmpgt_##t, ty, gt)
__FTL_ZCMPS(epi8, __mmask64, __FTL_E3A(0x3F), 0x74, 0x64) __FTL_ZCMPS(epu8, __mmask64, __FTL_E3A(0x3E), 0x74, __FTL_E3A(0x3E) | __FTL_EIMM(6))
__FTL_ZCMPS(epi16, __mmask32, __FTL_E3A(0x3F) | __FTL_W, 0x75, 0x65)
__FTL_ZCMPS(epu16, __mmask32, __FTL_E3A(0x3E) | __FTL_W, 0x75, __FTL_E3A(0x3E) | __FTL_W | __FTL_EIMM(6))
__FTL_ZCMPS(epi32, __mmask16, __FTL_E3A(0x1F), 0x76, 0x66) __FTL_ZCMPS(epu32, __mmask16, __FTL_E3A(0x1E), 0x76, __FTL_E3A(0x1E) | __FTL_EIMM(6))
__FTL_ZCMPS(epi64, __mmask8, __FTL_E3A(0x1F) | __FTL_W, __FTL_E38(0x29) | __FTL_W, __FTL_E38(0x37) | __FTL_W)
__FTL_ZCMPS(epu64, __mmask8, __FTL_E3A(0x1E) | __FTL_W, __FTL_E38(0x29) | __FTL_W, __FTL_E3A(0x1E) | __FTL_W | __FTL_EIMM(6))
__FTL_ZKM(test_epi8, __mmask64, __FTL_E38(0x26)) __FTL_ZKM(test_epi16, __mmask32, __FTL_E38(0x26) | __FTL_W) __FTL_ZKM(test_epi32, __mmask16, __FTL_E38(0x27))
__FTL_ZKM(test_epi64, __mmask8, __FTL_E38(0x27) | __FTL_W) __FTL_ZKM(testn_epi8, __mmask64, __FTL_E38(0x26) | __FTL_F3)
__FTL_ZKM(testn_epi16, __mmask32, __FTL_E38(0x26) | __FTL_F3 | __FTL_W) __FTL_ZKM(testn_epi32, __mmask16, __FTL_E38(0x27) | __FTL_F3)
__FTL_ZKM(testn_epi64, __mmask8, __FTL_E38(0x27) | __FTL_F3 | __FTL_W)
enum _MM_CMPINT_ENUM {
  _MM_CMPINT_EQ, _MM_CMPINT_LT, _MM_CMPINT_LE, _MM_CMPINT_UNUSED, _MM_CMPINT_NE, _MM_CMPINT_NLT, _MM_CMPINT_NLE,
  _MM_CMPINT_GE = _MM_CMPINT_NLT, _MM_CMPINT_GT = _MM_CMPINT_NLE
};
typedef enum { __FTL_MM_PERM_DDDD = 0xFF } _MM_PERM_ENUM;
inline __mmask64 _mm512_movepi8_mask(__m512i a) { return __builtin_ftl_vopk(__FTL_Z | __FTL_KD | __FTL_EEXT(0, 0) | __FTL_E38(0x29) | __FTL_F3, 0, &a, &a, &a, 0, 0); }
inline __mmask32 _mm512_movepi16_mask(__m512i a) { return (__mmask32)__builtin_ftl_vopk(__FTL_Z | __FTL_KD | __FTL_EEXT(0, 0) | __FTL_E38(0x29) | __FTL_F3 | __FTL_W, 0, &a, &a, &a, 0, 0); }
inline __mmask16 _mm512_movepi32_mask(__m512i a) { return (__mmask16)__builtin_ftl_vopk(__FTL_Z | __FTL_KD | __FTL_EEXT(0, 0) | __FTL_E38(0x39) | __FTL_F3, 0, &a, &a, &a, 0, 0); }
inline __mmask8 _mm512_movepi64_mask(__m512i a) { return (__mmask8)__builtin_ftl_vopk(__FTL_Z | __FTL_KD | __FTL_EEXT(0, 0) | __FTL_E38(0x39) | __FTL_F3 | __FTL_W, 0, &a, &a, &a, 0, 0); }
inline __m512i _mm512_movm_epi8(__mmask64 k) { __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_KS | __FTL_E38(0x28) | __FTL_F3, &r, &k, &k, &k, 0, &r); return r; }
inline __m512i _mm512_movm_epi16(__mmask32 k) { unsigned long long m = k; __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_KS | __FTL_E38(0x28) | __FTL_F3 | __FTL_W, &r, &m, &m, &m, 0, &r); return r; }
inline __m512i _mm512_movm_epi32(__mmask16 k) { unsigned long long m = k; __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_KS | __FTL_E38(0x38) | __FTL_F3, &r, &m, &m, &m, 0, &r); return r; }
inline __m512i _mm512_movm_epi64(__mmask8 k) { unsigned long long m = k; __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_KS | __FTL_E38(0x38) | __FTL_F3 | __FTL_W, &r, &m, &m, &m, 0, &r); return r; }
__FTLG_LD(_mm512_loadu_si512, __m512i, void, __builtin_ftl_zmov)
#define __FTLG_ZLD(name) inline __m512i name(const void* p) { return _mm512_loadu_si512(p); }
__FTLG_ZLD(_mm512_load_si512) __FTLG_ZLD(_mm512_loadu_epi8) __FTLG_ZLD(_mm512_loadu_epi32) __FTLG_ZLD(_mm512_loadu_epi64) __FTLG_ZLD(_mm512_load_epi32)
__FTLG_ZLD(_mm512_load_epi64) __FTLG_ST(_mm512_storeu_si512, void, __m512i, __builtin_ftl_zmov) __FTLG_ST(_mm512_store_si512, void, __m512i, __builtin_ftl_zmov)
__FTLG_ST(_mm512_storeu_epi8, void, __m512i, __builtin_ftl_zmov) __FTLG_ST(_mm512_storeu_epi32, void, __m512i, __builtin_ftl_zmov)
__FTLG_ST(_mm512_storeu_epi64, void, __m512i, __builtin_ftl_zmov) __FTLG_ST(_mm512_store_epi32, void, __m512i, __builtin_ftl_zmov)
__FTLG_ST(_mm512_store_epi64, void, __m512i, __builtin_ftl_zmov)
inline void _mm512_stream_si512(void* p, __m512i a) { __builtin_ftl_vmstore(__FTL_Z | __FTL_KZ | 0xE7, p, 0, &a); }
__FTLG_ZLD(_mm512_loadu_epi16) __FTLG_ST(_mm512_storeu_epi16, void, __m512i, __builtin_ftl_zmov)
#define __FTLG_VLLS(P, V, mov) __FTLG_LD(P##_loadu_epi8, V, void, mov) __FTLG_LD(P##_loadu_epi16, V, void, mov) \
    __FTLG_LD(P##_loadu_epi32, V, void, mov) __FTLG_LD(P##_loadu_epi64, V, void, mov) __FTLG_LD(P##_load_epi32, V, void, mov) \
    __FTLG_LD(P##_load_epi64, V, void, mov) __FTLG_ST(P##_storeu_epi8, void, V, mov) __FTLG_ST(P##_storeu_epi16, void, V, mov) \
    __FTLG_ST(P##_storeu_epi32, void, V, mov) __FTLG_ST(P##_storeu_epi64, void, V, mov) __FTLG_ST(P##_store_epi32, void, V, mov) \
    __FTLG_ST(P##_store_epi64, void, V, mov)
__FTLG_VLLS(_mm256, __m256i, __builtin_ftl_ymov) __FTLG_VLLS(_mm, __m128i, __builtin_ftl_vmov)
__FTLG_K1(_mm512_zextsi128_si512, __m512i, __m128i, __FTL_EV | __FTL_D512 | __FTL_EUN | 0x6F)
__FTLG_K1(_mm512_zextsi256_si512, __m512i, __m256i, __FTL_EV | __FTL_L | __FTL_D512 | __FTL_X256 | __FTL_EUN | __FTL_W | 0x6F)
inline __m512i _mm512_castsi128_si512(__m128i a) { return _mm512_zextsi128_si512(a); }
inline __m512i _mm512_castsi256_si512(__m256i a) { return _mm512_zextsi256_si512(a); }
__FTLG_K1(_mm512_castsi512_si128, __m128i, __m512i, __FTL_EV | __FTL_X512 | __FTL_EUN | 0x6F)
__FTLG_K1(_mm512_castsi512_si256, __m256i, __m512i, __FTL_EV | __FTL_L | __FTL_D256 | __FTL_X512 | __FTL_EUN | __FTL_W | 0x6F)
inline __m512i _mm512_setzero_si512() { return _mm512_zextsi128_si512(_mm_setzero_si128()); }
inline __m512i _mm512_setzero_epi32() { return _mm512_setzero_si512(); }
inline __m512i _mm512_undefined_epi32() { return _mm512_setzero_si512(); }
inline __m512i _mm512_undefined_si512() { return _mm512_setzero_si512(); }
#define __FTL_ZBCAST(name, enc)                                                                                \
  inline __m512i name(__m128i a) { __m512i r; __builtin_ftl_vopk(__FTL_EV | __FTL_L512 | __FTL_D512 | __FTL_EUN | (enc), &r, &a, &a, &a, 0, &r); return r; }
__FTL_ZBCAST(_mm512_broadcastb_epi8, __FTL_E38(0x78)) __FTL_ZBCAST(_mm512_broadcastw_epi16, __FTL_E38(0x79))
__FTL_ZBCAST(_mm512_broadcastd_epi32, __FTL_E38(0x58)) __FTL_ZBCAST(_mm512_broadcastq_epi64, __FTL_E38(0x59) | __FTL_W)
inline __m512i _mm512_set1_epi8(char x) { return _mm512_broadcastd_epi32(_mm_cvtsi32_si128((unsigned char)x * 0x1010101u)); }
inline __m512i _mm512_set1_epi16(short x) { return _mm512_broadcastd_epi32(_mm_cvtsi32_si128((unsigned short)x * 0x10001u)); }
inline __m512i _mm512_set1_epi32(int x) { return _mm512_broadcastd_epi32(_mm_cvtsi32_si128(x)); }
inline __m512i _mm512_set1_epi64(long long x) { return _mm512_broadcastq_epi64(_mm_cvtsi64_si128(x)); }
#define __ftl_zins128(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m128i __ftl_b_ = (__ftl_b_arg); __m512i r; __builtin_ftl_vopk(__FTL_EV | __FTL_L512 | __FTL_X512 | __FTL_D512 | __FTL_EIMM((__ftl_N)) | __FTL_E3A(0x38), &r, &__ftl_a_, &__ftl_b_, &__ftl_b_, 0, &r); r; })
inline __m512i __ftl_z4(__m128i a, __m128i b, __m128i c, __m128i d) { return __ftl_zins128(3, __ftl_zins128(2, __ftl_zins128(1, _mm512_zextsi128_si512(a), b), c), d); }
inline __m512i _mm512_set_epi64(long long e7, long long e6, long long e5, long long e4, long long e3, long long e2, long long e1, long long e0) { return __ftl_z4(_mm_set_epi64x(e1, e0), _mm_set_epi64x(e3, e2), _mm_set_epi64x(e5, e4), _mm_set_epi64x(e7, e6)); }
inline __m512i _mm512_setr_epi64(long long e0, long long e1, long long e2, long long e3, long long e4, long long e5, long long e6, long long e7) { return _mm512_set_epi64(e7, e6, e5, e4, e3, e2, e1, e0); }
inline __m512i _mm512_set_epi32(int e15, int e14, int e13, int e12, int e11, int e10, int e9, int e8, int e7, int e6, int e5, int e4, int e3, int e2, int e1, int e0) { return __ftl_z4(_mm_set_epi32(e3, e2, e1, e0), _mm_set_epi32(e7, e6, e5, e4), _mm_set_epi32(e11, e10, e9, e8), _mm_set_epi32(e15, e14, e13, e12)); }
inline __m512i _mm512_setr_epi32(int e0, int e1, int e2, int e3, int e4, int e5, int e6, int e7, int e8, int e9, int e10, int e11, int e12, int e13, int e14, int e15) { return _mm512_set_epi32(e15, e14, e13, e12, e11, e10, e9, e8, e7, e6, e5, e4, e3, e2, e1, e0); }
inline __m512i _mm512_set_epi8(char e63, char e62, char e61, char e60, char e59, char e58, char e57, char e56,
                               char e55, char e54, char e53, char e52, char e51, char e50, char e49, char e48,
                               char e47, char e46, char e45, char e44, char e43, char e42, char e41, char e40,
                               char e39, char e38, char e37, char e36, char e35, char e34, char e33, char e32,
                               char e31, char e30, char e29, char e28, char e27, char e26, char e25, char e24,
                               char e23, char e22, char e21, char e20, char e19, char e18, char e17, char e16,
                               char e15, char e14, char e13, char e12, char e11, char e10, char e9, char e8, char e7,
                               char e6, char e5, char e4, char e3, char e2, char e1, char e0) {
  return __ftl_z4(_mm_set_epi8(e15, e14, e13, e12, e11, e10, e9, e8, e7, e6, e5, e4, e3, e2, e1, e0),
                  _mm_set_epi8(e31, e30, e29, e28, e27, e26, e25, e24, e23, e22, e21, e20, e19, e18, e17, e16),
                  _mm_set_epi8(e47, e46, e45, e44, e43, e42, e41, e40, e39, e38, e37, e36, e35, e34, e33, e32),
                  _mm_set_epi8(e63, e62, e61, e60, e59, e58, e57, e56, e55, e54, e53, e52, e51, e50, e49, e48));
}
inline __m512i _mm512_set_epi16(short e31, short e30, short e29, short e28, short e27, short e26, short e25, short e24,
                                short e23, short e22, short e21, short e20, short e19, short e18, short e17, short e16,
                                short e15, short e14, short e13, short e12, short e11, short e10, short e9, short e8,
                                short e7, short e6, short e5, short e4, short e3, short e2, short e1, short e0) {
  return __ftl_z4(_mm_set_epi16(e7, e6, e5, e4, e3, e2, e1, e0), _mm_set_epi16(e15, e14, e13, e12, e11, e10, e9, e8),
                  _mm_set_epi16(e23, e22, e21, e20, e19, e18, e17, e16),
                  _mm_set_epi16(e31, e30, e29, e28, e27, e26, e25, e24));
}
inline __m512i _mm512_set4_epi32(int d, int c, int b, int a) { return _mm512_set_epi32(d, c, b, a, d, c, b, a, d, c, b, a, d, c, b, a); }
inline __m512i _mm512_set4_epi64(long long d, long long c, long long b, long long a) { return _mm512_set_epi64(d, c, b, a, d, c, b, a); }
inline __m512i _mm512_setr4_epi32(int a, int b, int c, int d) { return _mm512_set4_epi32(d, c, b, a); }
inline __m512i _mm512_setr4_epi64(long long a, long long b, long long c, long long d) { return _mm512_set4_epi64(d, c, b, a); }
__FTL_ZBM(and_si512, 0xDB) __FTL_ZBM(and_epi32, 0xDB) __FTL_ZBM(and_epi64, 0xDB | __FTL_W) __FTL_ZBM(andnot_si512, 0xDF) __FTL_ZBM(andnot_epi32, 0xDF)
__FTL_ZBM(andnot_epi64, 0xDF | __FTL_W) __FTL_ZBM(or_si512, 0xEB) __FTL_ZBM(or_epi32, 0xEB) __FTL_ZBM(or_epi64, 0xEB | __FTL_W) __FTL_ZBM(xor_si512, 0xEF)
__FTL_ZBM(xor_epi32, 0xEF) __FTL_ZBM(xor_epi64, 0xEF | __FTL_W)
__FTL_ZBM(min_epu64, __FTL_E38(0x3B) | __FTL_W) __FTL_ZBM(max_epu64, __FTL_E38(0x3F) | __FTL_W) __FTL_ZBM(min_epi64, __FTL_E38(0x39) | __FTL_W)
__FTL_ZBM(max_epi64, __FTL_E38(0x3D) | __FTL_W) __FTL_ZBM(mullo_epi64, __FTL_E38(0x40) | __FTL_W) __FTL_ZB(_mm512_sad_epu8, 0xF6)
__FTL_ZBM(sllv_epi16, __FTL_E38(0x12) | __FTL_W) __FTL_ZBM(srlv_epi16, __FTL_E38(0x10) | __FTL_W) __FTL_ZBM(srav_epi16, __FTL_E38(0x11) | __FTL_W)
__FTL_ZBM(sllv_epi32, __FTL_E38(0x47)) __FTL_ZBM(srlv_epi32, __FTL_E38(0x45)) __FTL_ZBM(srav_epi32, __FTL_E38(0x46))
__FTL_ZBM(sllv_epi64, __FTL_E38(0x47) | __FTL_W) __FTL_ZBM(srlv_epi64, __FTL_E38(0x45) | __FTL_W) __FTL_ZBM(srav_epi64, __FTL_E38(0x46) | __FTL_W)
__FTL_ZBM(rolv_epi32, __FTL_E38(0x15)) __FTL_ZBM(rolv_epi64, __FTL_E38(0x15) | __FTL_W) __FTL_ZBM(rorv_epi32, __FTL_E38(0x14))
__FTL_ZBM(rorv_epi64, __FTL_E38(0x14) | __FTL_W) __FTL_ZBM(multishift_epi64_epi8, __FTL_E38(0x83) | __FTL_W)
#define __FTL_ZPERM(t, enc)                                                                                    \
  inline __m512i _mm512_permutexvar_##t(__m512i idx, __m512i a) { __m512i r; __builtin_ftl_vopk(__FTL_Z | (enc), &r, &idx, &a, &a, 0, &r); return r; } \
  inline __m512i _mm512_mask_permutexvar_##t(__m512i s, __mmask64 k, __m512i idx, __m512i a) { __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_KM | (enc), &r, &idx, &a, &a, k, &s); return r; } \
  inline __m512i _mm512_maskz_permutexvar_##t(__mmask64 k, __m512i idx, __m512i a) { __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_KM | __FTL_KZ | (enc), &r, &idx, &a, &a, k, &r); return r; }
__FTL_ZPERM(epi8, __FTL_E38(0x8D)) __FTL_ZPERM(epi16, __FTL_E38(0x8D) | __FTL_W) __FTL_ZPERM(epi32, __FTL_E38(0x36))
__FTL_ZPERM(epi64, __FTL_E38(0x36) | __FTL_W)
#define __FTL_ZPERM2(t, M, enc)                                                                                \
  inline __m512i _mm512_permutex2var_##t(__m512i a, __m512i idx, __m512i b) { __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_DS | (enc), &r, &a, &idx, &b, 0, &r); return r; } \
  inline __m512i _mm512_maskz_permutex2var_##t(M k, __m512i a, __m512i idx, __m512i b) { __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_DS | __FTL_KM | __FTL_KZ | (enc), &r, &a, &idx, &b, k, &r); return r; }
__FTL_ZPERM2(epi8, __mmask64, __FTL_E38(0x7D)) __FTL_ZPERM2(epi16, __mmask32, __FTL_E38(0x7D) | __FTL_W) __FTL_ZPERM2(epi32, __mmask16, __FTL_E38(0x7E))
__FTL_ZPERM2(epi64, __mmask8, __FTL_E38(0x7E) | __FTL_W)
__FTL_ZU(abs_epi8, __FTL_E38(0x1C)) __FTL_ZU(abs_epi16, __FTL_E38(0x1D)) __FTL_ZU(abs_epi32, __FTL_E38(0x1E)) __FTL_ZU(abs_epi64, __FTL_E38(0x1F) | __FTL_W)
__FTL_ZU(popcnt_epi8, __FTL_E38(0x54)) __FTL_ZU(popcnt_epi16, __FTL_E38(0x54) | __FTL_W) __FTL_ZU(popcnt_epi32, __FTL_E38(0x55))
__FTL_ZU(popcnt_epi64, __FTL_E38(0x55) | __FTL_W) __FTL_ZU(lzcnt_epi32, __FTL_E38(0x44)) __FTL_ZU(lzcnt_epi64, __FTL_E38(0x44) | __FTL_W)
__FTL_ZU(conflict_epi32, __FTL_E38(0xC4)) __FTL_ZU(conflict_epi64, __FTL_E38(0xC4) | __FTL_W)
__FTL_ZU(__ftl_mov8, 0x6F | __FTL_F2) __FTL_ZU(__ftl_mov16, 0x6F | __FTL_F2 | __FTL_W) __FTL_ZU(__ftl_mov32, 0x6F | __FTL_F3)
__FTL_ZU(__ftl_mov64, 0x6F | __FTL_F3 | __FTL_W)
#define __FTL_ZCOMPRESS(t, enc, kt)                                                                            \
  inline __m512i _mm512_maskz_compress_##t(kt k, __m512i a) { __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_REV | __FTL_KM | __FTL_KZ | (enc), &r, &a, &a, &a, k, &r); return r; } \
  inline __m512i _mm512_mask_compress_##t(__m512i s, kt k, __m512i a) { __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_REV | __FTL_KM | (enc), &r, &a, &a, &a, k, &s); return r; }
__FTL_ZCOMPRESS(epi8, __FTL_E38(0x63), __mmask64) __FTL_ZCOMPRESS(epi16, __FTL_E38(0x63) | __FTL_W, __mmask32)
__FTL_ZCOMPRESS(epi32, __FTL_E38(0x8B), __mmask16) __FTL_ZCOMPRESS(epi64, __FTL_E38(0x8B) | __FTL_W, __mmask8) __FTL_ZU(__ftl_expand8, __FTL_E38(0x62))
__FTL_ZU(__ftl_expand16, __FTL_E38(0x62) | __FTL_W) __FTL_ZU(__ftl_expand32, __FTL_E38(0x89)) __FTL_ZU(__ftl_expand64, __FTL_E38(0x89) | __FTL_W)
#define __FTLG_ZMOV(w, M)                                                                                     \
  inline __m512i _mm512_mask_mov_epi##w(__m512i s, M k, __m512i a) { return _mm512_mask___ftl_mov##w(s, k, a); } \
  inline __m512i _mm512_maskz_mov_epi##w(M k, __m512i a) { return _mm512_maskz___ftl_mov##w(k, a); }         \
  inline __m512i _mm512_mask_set1_epi##w(__m512i s, M k, __FTLG_S##w a) { return _mm512_mask_mov_epi##w(s, k, _mm512_set1_epi##w(a)); } \
  inline __m512i _mm512_maskz_set1_epi##w(M k, __FTLG_S##w a) { return _mm512_maskz_mov_epi##w(k, _mm512_set1_epi##w(a)); } \
  inline __m512i _mm512_mask_blend_epi##w(M k, __m512i a, __m512i b) { return _mm512_mask___ftl_mov##w(a, k, b); } \
  inline __m512i _mm512_maskz_expand_epi##w(M k, __m512i a) { return _mm512_maskz___ftl_expand##w(k, a); }   \
  inline __m512i _mm512_mask_expand_epi##w(__m512i s, M k, __m512i a) { return _mm512_mask___ftl_expand##w(s, k, a); }
__FTLG_ZMOV(8, __mmask64) __FTLG_ZMOV(16, __mmask32) __FTLG_ZMOV(32, __mmask16) __FTLG_ZMOV(64, __mmask8)
#define __FTL_ZCVT(name, at, xb, enc)                                                                          \
  inline __m512i name(at a) { __m512i r; __builtin_ftl_vopk(__FTL_EV | __FTL_L512 | __FTL_D512 | (xb) | __FTL_EUN | (enc), &r, &a, &a, &a, 0, &r); return r; }
__FTL_ZCVT(_mm512_cvtepu8_epi32, __m128i, 0, __FTL_E38(0x31)) __FTL_ZCVT(_mm512_cvtepi8_epi32, __m128i, 0, __FTL_E38(0x21))
__FTL_ZCVT(_mm512_cvtepu8_epi64, __m128i, 0, __FTL_E38(0x32)) __FTL_ZCVT(_mm512_cvtepi8_epi64, __m128i, 0, __FTL_E38(0x22))
__FTL_ZCVT(_mm512_cvtepu16_epi64, __m128i, 0, __FTL_E38(0x34)) __FTL_ZCVT(_mm512_cvtepi16_epi64, __m128i, 0, __FTL_E38(0x24))
__FTL_ZCVT(_mm512_cvtepu8_epi16, __m256i, __FTL_X256, __FTL_E38(0x30)) __FTL_ZCVT(_mm512_cvtepi8_epi16, __m256i, __FTL_X256, __FTL_E38(0x20))
__FTL_ZCVT(_mm512_cvtepu16_epi32, __m256i, __FTL_X256, __FTL_E38(0x33)) __FTL_ZCVT(_mm512_cvtepi16_epi32, __m256i, __FTL_X256, __FTL_E38(0x23))
__FTL_ZCVT(_mm512_cvtepu32_epi64, __m256i, __FTL_X256, __FTL_E38(0x35)) __FTL_ZCVT(_mm512_cvtepi32_epi64, __m256i, __FTL_X256, __FTL_E38(0x25))
#define __FTL_VNARROW(name, rt, at, L, enc)  \
  inline rt name(at a) { rt r; __builtin_ftl_vopk((L) | __FTL_REV | (enc) | __FTL_F3, &r, &a, &a, &a, 0, &r); return r; }
#define __FTLG_NRW1(P, A, L, RV, w, d, k)                                                                    \
  __FTL_VNARROW(P##_cvtepi##w##_epi##d, RV, A, L, __FTL_E38(0x30 + (k))) __FTL_VNARROW(P##_cvtsepi##w##_epi##d, RV, A, L, __FTL_E38(0x20 + (k))) \
  __FTL_VNARROW(P##_cvtusepi##w##_epi##d, RV, A, L, __FTL_E38(0x10 + (k)))
#define __FTLG_NRW6(P, A, L, R, D)  \
  __FTLG_NRW1(P, A, (L) | (D), R, 16, 8, 0) __FTLG_NRW1(P, A, L, __m128i, 32, 8, 1) __FTLG_NRW1(P, A, L, __m128i, 64, 8, 2) \
  __FTLG_NRW1(P, A, (L) | (D), R, 32, 16, 3) __FTLG_NRW1(P, A, L, __m128i, 64, 16, 4) __FTLG_NRW1(P, A, (L) | (D), R, 64, 32, 5)
__FTLG_NRW6(_mm512, __m512i, __FTL_EV | __FTL_L512 | __FTL_X512, __m256i, __FTL_D256)
#define __ftl_zpshufd(__ftl_N, __ftl_a_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_EUN | __FTL_EIMM((__ftl_N)) | 0x70, &r, &__ftl_a_, &__ftl_a_, &__ftl_a_, 0, &r); r; })
#define __ftl_zpshuflw(__ftl_N, __ftl_a_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_EUN | __FTL_EIMM((__ftl_N)) | 0x70 | __FTL_F2, &r, &__ftl_a_, &__ftl_a_, &__ftl_a_, 0, &r); r; })
#define __ftl_zpshufhw(__ftl_N, __ftl_a_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_EUN | __FTL_EIMM((__ftl_N)) | 0x70 | __FTL_F3, &r, &__ftl_a_, &__ftl_a_, &__ftl_a_, 0, &r); r; })
#define __ftl_zpermq(__ftl_N, __ftl_a_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_EUN | __FTL_EIMM((__ftl_N)) | __FTL_E3A(0x00) | __FTL_W, &r, &__ftl_a_, &__ftl_a_, &__ftl_a_, 0, &r); r; })
#define __ftl_zpalignr(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m512i __ftl_b_ = (__ftl_b_arg); __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_EIMM((__ftl_N)) | __FTL_E3A(0x0F), &r, &__ftl_a_, &__ftl_b_, &__ftl_b_, 0, &r); r; })
#define __ftl_zalignd(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m512i __ftl_b_ = (__ftl_b_arg); __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_EIMM((__ftl_N)) | __FTL_E3A(0x03), &r, &__ftl_a_, &__ftl_b_, &__ftl_b_, 0, &r); r; })
#define __ftl_zalignq(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m512i __ftl_b_ = (__ftl_b_arg); __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_EIMM((__ftl_N)) | __FTL_E3A(0x03) | __FTL_W, &r, &__ftl_a_, &__ftl_b_, &__ftl_b_, 0, &r); r; })
#define __ftl_zshufi32x4(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m512i __ftl_b_ = (__ftl_b_arg); __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_EIMM((__ftl_N)) | __FTL_E3A(0x43), &r, &__ftl_a_, &__ftl_b_, &__ftl_b_, 0, &r); r; })
#define __ftl_zshufi64x2(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m512i __ftl_b_ = (__ftl_b_arg); __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_EIMM((__ftl_N)) | __FTL_E3A(0x43) | __FTL_W, &r, &__ftl_a_, &__ftl_b_, &__ftl_b_, 0, &r); r; })
#define __ftl_zternlogd(__ftl_N, __ftl_a_arg, __ftl_b_arg, __ftl_c_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m512i __ftl_b_ = (__ftl_b_arg); __m512i __ftl_c_ = (__ftl_c_arg); __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_DS | __FTL_EIMM((__ftl_N)) | __FTL_E3A(0x25), &r, &__ftl_a_, &__ftl_b_, &__ftl_c_, 0, &r); r; })
#define __ftl_zternlogq(__ftl_N, __ftl_a_arg, __ftl_b_arg, __ftl_c_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m512i __ftl_b_ = (__ftl_b_arg); __m512i __ftl_c_ = (__ftl_c_arg); __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_DS | __FTL_EIMM((__ftl_N)) | __FTL_E3A(0x25) | __FTL_W, &r, &__ftl_a_, &__ftl_b_, &__ftl_c_, 0, &r); r; })
#define __ftl_zbsrli(__ftl_N, __ftl_a_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_EEXT(0x73, 3) | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_, &__ftl_a_, 0, &r); r; })
#define __ftl_zbslli(__ftl_N, __ftl_a_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_EEXT(0x73, 7) | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_, &__ftl_a_, 0, &r); r; })
#define __ftl_zrolid(__ftl_N, __ftl_a_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_EEXT(0x72, 1) | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_, &__ftl_a_, 0, &r); r; })
#define __ftl_zrolq(__ftl_N, __ftl_a_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_EEXT(0x72, 1) | __FTL_W | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_, &__ftl_a_, 0, &r); r; })
#define __ftl_zrorid(__ftl_N, __ftl_a_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_EEXT(0x72, 0) | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_, &__ftl_a_, 0, &r); r; })
#define __ftl_zrorq(__ftl_N, __ftl_a_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_EEXT(0x72, 0) | __FTL_W | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_, &__ftl_a_, 0, &r); r; })
#define __ftl_zcmp(__ftl_N, __ftl_P, __ftl_a_arg, __ftl_b_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m512i __ftl_b_ = (__ftl_b_arg); (__mmask64)(__builtin_ftl_vopk(__FTL_Z | __FTL_KD | __FTL_EIMM((__ftl_P)) | __FTL_E3A((0x3F - (((__ftl_N) >> 2) & 1) * 0x20 - ((__ftl_N) & 1)) | ((long)(((__ftl_N) >> 1) & 1) << 28)), 0, &__ftl_a_, &__ftl_b_, &__ftl_b_, 0, 0)); })
#define __ftl_zext128(__ftl_N, __ftl_a_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m128i r; __builtin_ftl_vopk(__FTL_EV | __FTL_L512 | __FTL_X512 | __FTL_REV | __FTL_EIMM((__ftl_N)) | __FTL_E3A(0x39), &r, &__ftl_a_, &__ftl_a_, &__ftl_a_, 0, &r); r; })
#define __ftl_zext256(__ftl_N, __ftl_a_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m256i r; __builtin_ftl_vopk(__FTL_EV | __FTL_L512 | __FTL_X512 | __FTL_D256 | __FTL_REV | __FTL_W | __FTL_EIMM((__ftl_N)) | __FTL_E3A(0x3B), &r, &__ftl_a_, &__ftl_a_, &__ftl_a_, 0, &r); r; })
#define __ftl_zins256(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m256i __ftl_b_ = (__ftl_b_arg); __m512i r; __builtin_ftl_vopk(__FTL_EV | __FTL_L512 | __FTL_X512 | __FTL_D512 | __FTL_Y256 | __FTL_W | __FTL_EIMM((__ftl_N)) | __FTL_E3A(0x3A), &r, &__ftl_a_, &__ftl_b_, &__ftl_b_, 0, &r); r; })
inline __m128i _mm512_extracti32x4_epi32(__m512i a, int i) { switch (i & 3) { case 0: return __ftl_zext128(0, a); case 1: return __ftl_zext128(1, a); case 2: return __ftl_zext128(2, a); default: return __ftl_zext128(3, a); } }
inline __m256i _mm512_extracti64x4_epi64(__m512i a, int i) { return i & 1 ? __ftl_zext256(1, a) : __ftl_zext256(0, a); }
inline __m512i _mm512_inserti32x4(__m512i a, __m128i b, int i) { switch (i & 3) { case 0: return __ftl_zins128(0, a, b); case 1: return __ftl_zins128(1, a, b); case 2: return __ftl_zins128(2, a, b); default: return __ftl_zins128(3, a, b); } }
inline __m512i _mm512_inserti64x4(__m512i a, __m256i b, int i) { return i & 1 ? __ftl_zins256(1, a, b) : __ftl_zins256(0, a, b); }
inline __m512i _mm512_broadcast_i32x4(__m128i a) { __m512i z = _mm512_zextsi128_si512(a); return __ftl_zshufi32x4(0, z, z); }
inline __m512i _mm512_broadcast_i64x4(__m256i a) { __m512i z = _mm512_zextsi256_si512(a); return __ftl_zshufi64x2(0x44, z, z); }
inline int _mm512_reduce_add_epi32(__m512i a) {
  __m256i s = _mm256_add_epi32(_mm512_castsi512_si256(a), _mm512_extracti64x4_epi64(a, 1));
  __m128i t = _mm_add_epi32(_mm256_castsi256_si128(s), _mm256_extracti128_si256(s, 1));
  t = _mm_add_epi32(t, __ftl_pshufd(0x4E, t));
  t = _mm_add_epi32(t, __ftl_pshufd(0xB1, t));
  return _mm_cvtsi128_si32(t);
}
void __builtin_ftl_vmload(long enc, void* d, const void* p, unsigned long long k);
void __builtin_ftl_vmstore(long enc, void* p, unsigned long long k, const void* s);
#define __FTL_MLS(pre, T, L, t, kt, enc)                                                                       \
  inline T pre##_maskz_loadu_##t(kt k, const void* p) { T r; __builtin_ftl_vmload((L) | (enc), &r, p, k); return r; } \
  inline void pre##_mask_storeu_##t(void* p, kt k, T a) { __builtin_ftl_vmstore((L) | (enc), p, k, &a); }
#define __FTL_MLS3(pre, T, L)                                                                                  \
  __FTL_MLS(pre, T, L, epi8, __mmask64, 0x6F | __FTL_F2) __FTL_MLS(pre, T, L, epi16, __mmask32, 0x6F | __FTL_F2 | __FTL_W) \
  __FTL_MLS(pre, T, L, epi32, __mmask16, 0x6F | __FTL_F3) __FTL_MLS(pre, T, L, epi64, __mmask8, 0x6F | __FTL_F3 | __FTL_W)
__FTL_MLS3(_mm512, __m512i, __FTL_Z) __FTL_MLS3(_mm256, __m256i, __FTL_VL256) __FTL_MLS3(_mm, __m128i, __FTL_EV)
#define __FTLG_MLD(P, V, w, M) inline V P##_mask_loadu_epi##w(V s, M k, const void* p) { return P##_mask_mov_epi##w(s, k, P##_maskz_loadu_epi##w(k, p)); }
__FTLG_MLD(_mm512, __m512i, 8, __mmask64) __FTLG_MLD(_mm512, __m512i, 16, __mmask32) __FTLG_MLD(_mm512, __m512i, 32, __mmask16)
__FTLG_MLD(_mm512, __m512i, 64, __mmask8)
#define __FTL_ZMSHI(op, w, kt)                                                                                 \
  inline __m512i _mm512_mask_##op##_epi##w(__m512i s, kt k, __m512i a, unsigned n) { return _mm512_mask_mov_epi##w(s, k, _mm512_##op##_epi##w(a, n)); } \
  inline __m512i _mm512_maskz_##op##_epi##w(kt k, __m512i a, unsigned n) { return _mm512_maskz_mov_epi##w(k, _mm512_##op##_epi##w(a, n)); }
__FTL_ZMSHI(slli, 16, __mmask32) __FTL_ZMSHI(slli, 32, __mmask16) __FTL_ZMSHI(slli, 64, __mmask8) __FTL_ZMSHI(srli, 16, __mmask32)
__FTL_ZMSHI(srli, 32, __mmask16) __FTL_ZMSHI(srli, 64, __mmask8) __FTL_ZMSHI(srai, 16, __mmask32) __FTL_ZMSHI(srai, 32, __mmask16)
__FTL_ZMSHI(srai, 64, __mmask8)
inline void _mm512_mask_cvtepi16_storeu_epi8(void* p, __mmask32 k, __m512i a) { _mm256_mask_storeu_epi8(p, k, _mm512_cvtepi16_epi8(a)); }
inline void _mm512_mask_cvtepi32_storeu_epi16(void* p, __mmask16 k, __m512i a) { _mm256_mask_storeu_epi16(p, k, _mm512_cvtepi32_epi16(a)); }
inline void _mm512_mask_cvtepi32_storeu_epi8(void* p, __mmask16 k, __m512i a) { _mm_mask_storeu_epi8(p, k, _mm512_cvtepi32_epi8(a)); }
#define __FTL_VLB(name, enc)                                                                                   \
  inline __m256i _mm256_##name(__m256i a, __m256i b) { __m256i r; __builtin_ftl_vopk(__FTL_VL256 | (enc), &r, &a, &b, &b, 0, &r); return r; } \
  inline __m128i _mm_##name(__m128i a, __m128i b) { __m128i r; __builtin_ftl_vopk(__FTL_EV | (enc), &r, &a, &b, &b, 0, &r); return r; } \
  __FTLG_VLBM(name, enc)
__FTLG_VLBM(and_epi32, 0xDB) __FTLG_VLBM(and_epi64, 0xDB | __FTL_W) __FTLG_VLBM(or_epi32, 0xEB) __FTLG_VLBM(or_epi64, 0xEB | __FTL_W)
__FTLG_VLBM(xor_epi32, 0xEF) __FTLG_VLBM(xor_epi64, 0xEF | __FTL_W) __FTL_VLB(min_epu64, __FTL_E38(0x3B) | __FTL_W)
__FTL_VLB(max_epu64, __FTL_E38(0x3F) | __FTL_W) __FTL_VLB(min_epi64, __FTL_E38(0x39) | __FTL_W) __FTL_VLB(max_epi64, __FTL_E38(0x3D) | __FTL_W)
__FTL_VLB(mullo_epi64, __FTL_E38(0x40) | __FTL_W) __FTL_VLB(rolv_epi32, __FTL_E38(0x15)) __FTL_VLB(rolv_epi64, __FTL_E38(0x15) | __FTL_W)
__FTL_VLB(rorv_epi32, __FTL_E38(0x14)) __FTL_VLB(rorv_epi64, __FTL_E38(0x14) | __FTL_W)
__FTL_VLB(srav_epi64, __FTL_E38(0x46) | __FTL_W) __FTL_VLB(sllv_epi16, __FTL_E38(0x12) | __FTL_W) __FTL_VLB(srlv_epi16, __FTL_E38(0x10) | __FTL_W)
//@cuda
__FTL_VLB(srav_epi16, __FTL_E38(0x11) | __FTL_W) __FTL_VLB(multishift_epi64_epi8, __FTL_E38(0x83) | __FTL_W)
//@else
__FTL_VLB(srav_epi16, __FTL_E38(0x11) | __FTL_W)
//@end-cuda
#define __FTLG_VLPERM(P, V, L, t, enc) inline V P##_permutexvar_##t(V i, V a) { V r; __builtin_ftl_vopk(L | enc, &r, &i, &a, &a, 0, &r); return r; }
__FTLG_VLPERM(_mm256, __m256i, __FTL_VL256, epi8, __FTL_E38(0x8D)) __FTLG_VLPERM(_mm256, __m256i, __FTL_VL256, epi16, __FTL_E38(0x8D) | __FTL_W)
__FTLG_VLPERM(_mm256, __m256i, __FTL_VL256, epi32, __FTL_E38(0x36)) __FTLG_VLPERM(_mm256, __m256i, __FTL_VL256, epi64, __FTL_E38(0x36) | __FTL_W)
__FTLG_VLPERM(_mm, __m128i, __FTL_EV, epi8, __FTL_E38(0x8D)) __FTLG_VLBM(permutexvar_epi8, __FTL_E38(0x8D))
#define __FTL_VLPERM2(t, V, U, enc) \
  inline V _mm256_permutex2var_##t(V a, __m256i i, V b) { V r; __builtin_ftl_vopk(__FTL_VL256 | __FTL_DS | (enc), &r, &a, &i, &b, 0, &r); return r; } \
  inline U _mm_permutex2var_##t(U a, __m128i i, U b) { U r; __builtin_ftl_vopk(__FTL_EV | __FTL_DS | (enc), &r, &a, &i, &b, 0, &r); return r; }
__FTL_VLPERM2(epi8, __m256i, __m128i, __FTL_E38(0x7D)) __FTL_VLPERM2(epi16, __m256i, __m128i, __FTL_E38(0x7D) | __FTL_W)
__FTL_VLPERM2(epi32, __m256i, __m128i, __FTL_E38(0x7E)) __FTL_VLPERM2(epi64, __m256i, __m128i, __FTL_E38(0x7E) | __FTL_W)
__FTL_VLPERM2(ps, __m256, __m128, __FTL_E38(0x7F)) __FTL_VLPERM2(pd, __m256d, __m128d, __FTL_E38(0x7F) | __FTL_W)
#define __FTL_VLMOV(t, kt, enc)                                                                                \
  inline __m256i _mm256_mask_mov_##t(__m256i s, kt k, __m256i a) { __m256i r; __builtin_ftl_vopk(__FTL_VL256 | __FTL_EUN | __FTL_KM | (enc), &r, &a, &a, &a, k, &s); return r; } \
  inline __m256i _mm256_maskz_mov_##t(kt k, __m256i a) { __m256i r; __builtin_ftl_vopk(__FTL_VL256 | __FTL_EUN | __FTL_KM | __FTL_KZ | (enc), &r, &a, &a, &a, k, &r); return r; } \
  inline __m256i _mm256_mask_blend_##t(kt k, __m256i a, __m256i b) { return _mm256_mask_mov_##t(a, k, b); }      \
  inline __m128i _mm_mask_mov_##t(__m128i s, kt k, __m128i a) { __m128i r; __builtin_ftl_vopk(__FTL_EV | __FTL_EUN | __FTL_KM | (enc), &r, &a, &a, &a, k, &s); return r; } \
  inline __m128i _mm_maskz_mov_##t(kt k, __m128i a) { __m128i r; __builtin_ftl_vopk(__FTL_EV | __FTL_EUN | __FTL_KM | __FTL_KZ | (enc), &r, &a, &a, &a, k, &r); return r; } \
  inline __m128i _mm_mask_blend_##t(kt k, __m128i a, __m128i b) { return _mm_mask_mov_##t(a, k, b); }
__FTL_VLMOV(epi8, __mmask32, 0x6F | __FTL_F2) __FTL_VLMOV(epi16, __mmask16, 0x6F | __FTL_F2 | __FTL_W) __FTL_VLMOV(epi32, __mmask8, 0x6F | __FTL_F3)
__FTL_VLMOV(epi64, __mmask8, 0x6F | __FTL_F3 | __FTL_W)
#define __FTL_VLK1(pre, T, L, name, ty, enc)                                                                   \
  inline ty pre##_##name##_mask(T a, T b) { return (ty)__builtin_ftl_vopk((L) | __FTL_KD | (enc), 0, &a, &b, &b, 0, 0); } \
  inline ty pre##_mask_##name##_mask(ty k, T a, T b) { return (ty)__builtin_ftl_vopk((L) | __FTL_KD | __FTL_KM | (enc), 0, &a, &b, &b, k, 0); }
#define __FTL_VLCMP(t, ty256, ty128, enc, eq, gt)                                                              \
  __FTL_VLK1(_mm256, __m256i, __FTL_VL256, cmpeq_##t, ty256, eq) __FTL_VLK1(_mm, __m128i, __FTL_EV, cmpeq_##t, ty128, eq) \
  __FTL_VLK1(_mm256, __m256i, __FTL_VL256, cmpgt_##t, ty256, gt) __FTL_VLK1(_mm, __m128i, __FTL_EV, cmpgt_##t, ty128, gt) \
  __FTL_VLK1(_mm256, __m256i, __FTL_VL256, cmplt_##t, ty256, (enc) | __FTL_EIMM(1)) __FTL_VLK1(_mm, __m128i, __FTL_EV, cmplt_##t, ty128, (enc) | __FTL_EIMM(1)) \
  __FTL_VLK1(_mm256, __m256i, __FTL_VL256, cmple_##t, ty256, (enc) | __FTL_EIMM(2)) __FTL_VLK1(_mm, __m128i, __FTL_EV, cmple_##t, ty128, (enc) | __FTL_EIMM(2)) \
  __FTL_VLK1(_mm256, __m256i, __FTL_VL256, cmpneq_##t, ty256, (enc) | __FTL_EIMM(4)) __FTL_VLK1(_mm, __m128i, __FTL_EV, cmpneq_##t, ty128, (enc) | __FTL_EIMM(4)) \
  __FTL_VLK1(_mm256, __m256i, __FTL_VL256, cmpge_##t, ty256, (enc) | __FTL_EIMM(5)) __FTL_VLK1(_mm, __m128i, __FTL_EV, cmpge_##t, ty128, (enc) | __FTL_EIMM(5))
__FTL_VLCMP(epi8, __mmask32, __mmask16, __FTL_E3A(0x3F), 0x74, 0x64)
__FTL_VLCMP(epu8, __mmask32, __mmask16, __FTL_E3A(0x3E), 0x74, __FTL_E3A(0x3E) | __FTL_EIMM(6))
__FTL_VLCMP(epi16, __mmask16, __mmask8, __FTL_E3A(0x3F) | __FTL_W, 0x75, 0x65)
__FTL_VLCMP(epu16, __mmask16, __mmask8, __FTL_E3A(0x3E) | __FTL_W, 0x75, __FTL_E3A(0x3E) | __FTL_W | __FTL_EIMM(6))
__FTL_VLCMP(epi32, __mmask8, __mmask8, __FTL_E3A(0x1F), 0x76, 0x66)
__FTL_VLCMP(epu32, __mmask8, __mmask8, __FTL_E3A(0x1E), 0x76, __FTL_E3A(0x1E) | __FTL_EIMM(6))
__FTL_VLCMP(epi64, __mmask8, __mmask8, __FTL_E3A(0x1F) | __FTL_W, __FTL_E38(0x29) | __FTL_W, __FTL_E38(0x37) | __FTL_W)
__FTL_VLCMP(epu64, __mmask8, __mmask8, __FTL_E3A(0x1E) | __FTL_W, __FTL_E38(0x29) | __FTL_W, __FTL_E3A(0x1E) | __FTL_W | __FTL_EIMM(6))
__FTL_VLK1(_mm256, __m256i, __FTL_VL256, test_epi8, __mmask32, __FTL_E38(0x26)) __FTL_VLK1(_mm, __m128i, __FTL_EV, test_epi8, __mmask16, __FTL_E38(0x26))
__FTL_VLK1(_mm256, __m256i, __FTL_VL256, testn_epi8, __mmask32, __FTL_E38(0x26) | __FTL_F3)
__FTL_VLK1(_mm, __m128i, __FTL_EV, testn_epi8, __mmask16, __FTL_E38(0x26) | __FTL_F3)
__FTL_VLK1(_mm256, __m256i, __FTL_VL256, test_epi32, __mmask8, __FTL_E38(0x27)) __FTL_VLK1(_mm, __m128i, __FTL_EV, test_epi32, __mmask8, __FTL_E38(0x27))
inline __mmask32 _mm256_movepi8_mask(__m256i a) { return (__mmask32)__builtin_ftl_vopk(__FTL_VL256 | __FTL_KD | __FTL_EEXT(0, 0) | __FTL_E38(0x29) | __FTL_F3, 0, &a, &a, &a, 0, 0); }
inline __mmask16 _mm_movepi8_mask(__m128i a) { return (__mmask16)__builtin_ftl_vopk(__FTL_EV | __FTL_KD | __FTL_EEXT(0, 0) | __FTL_E38(0x29) | __FTL_F3, 0, &a, &a, &a, 0, 0); }
#define __FTL_MOVM(R, name, M, F) inline R name(M k) { unsigned long long m = k; R r; __builtin_ftl_vopk(F | __FTL_KS | __FTL_F3, &r, &m, &m, &m, 0, &r); return r; }
__FTL_MOVM(__m256i, _mm256_movm_epi16, __mmask16, __FTL_VL256 | __FTL_E38(0x28) | __FTL_W)
__FTL_MOVM(__m256i, _mm256_movm_epi32, __mmask8, __FTL_VL256 | __FTL_E38(0x38))
__FTL_MOVM(__m256i, _mm256_movm_epi64, __mmask8, __FTL_VL256 | __FTL_E38(0x38) | __FTL_W)
__FTL_MOVM(__m128i, _mm_movm_epi16, __mmask8, __FTL_EV | __FTL_E38(0x28) | __FTL_W)
__FTL_MOVM(__m128i, _mm_movm_epi32, __mmask8, __FTL_EV | __FTL_E38(0x38))
__FTL_MOVM(__m128i, _mm_movm_epi64, __mmask8, __FTL_EV | __FTL_E38(0x38) | __FTL_W)
#undef __FTL_MOVM
inline __m256i _mm256_sra_epi64(__m256i a, __m128i n) { __m256i r; __builtin_ftl_vopk(__FTL_EV | __FTL_L | __FTL_D256 | __FTL_X256 | __FTL_W | 0xE2, &r, &a, &n, &n, 0, &r); return r; }
inline __m256i _mm256_movm_epi8(__mmask32 k) { unsigned long long m = k; __m256i r; __builtin_ftl_vopk(__FTL_VL256 | __FTL_KS | __FTL_E38(0x28) | __FTL_F3, &r, &m, &m, &m, 0, &r); return r; }
inline __m128i _mm_movm_epi8(__mmask16 k) { unsigned long long m = k; __m128i r; __builtin_ftl_vopk(__FTL_EV | __FTL_KS | __FTL_E38(0x28) | __FTL_F3, &r, &m, &m, &m, 0, &r); return r; }
inline __m256i _mm256_maskz_compress_epi8(__mmask32 k, __m256i a) { __m256i r; __builtin_ftl_vopk(__FTL_VL256 | __FTL_REV | __FTL_KM | __FTL_KZ | __FTL_E38(0x63), &r, &a, &a, &a, k, &r); return r; }
inline __m256i _mm256_maskz_compress_epi32(__mmask8 k, __m256i a) { __m256i r; __builtin_ftl_vopk(__FTL_VL256 | __FTL_REV | __FTL_KM | __FTL_KZ | __FTL_E38(0x8B), &r, &a, &a, &a, k, &r); return r; }
inline __m128i _mm_maskz_compress_epi8(__mmask16 k, __m128i a) { __m128i r; __builtin_ftl_vopk(__FTL_EV | __FTL_REV | __FTL_KM | __FTL_KZ | __FTL_E38(0x63), &r, &a, &a, &a, k, &r); return r; }
#define __ftl_yternlogd(__ftl_N, __ftl_a_arg, __ftl_b_arg, __ftl_c_arg) ({ __m256i __ftl_a_ = (__ftl_a_arg); __m256i __ftl_b_ = (__ftl_b_arg); __m256i __ftl_c_ = (__ftl_c_arg); __m256i r; __builtin_ftl_vopk(__FTL_VL256 | __FTL_DS | __FTL_EIMM((__ftl_N)) | __FTL_E3A(0x25), &r, &__ftl_a_, &__ftl_b_, &__ftl_c_, 0, &r); r; })
#define __ftl_xternlogd(__ftl_N, __ftl_a_arg, __ftl_b_arg, __ftl_c_arg) ({ __m128i __ftl_a_ = (__ftl_a_arg); __m128i __ftl_b_ = (__ftl_b_arg); __m128i __ftl_c_ = (__ftl_c_arg); __m128i r; __builtin_ftl_vopk(__FTL_EV | __FTL_DS | __FTL_EIMM((__ftl_N)) | __FTL_E3A(0x25), &r, &__ftl_a_, &__ftl_b_, &__ftl_c_, 0, &r); r; })
#define __FTL_ZFB(name, t, enc)                                                                                \
  inline t name(t a, t b) { t r; __builtin_ftl_vopk(__FTL_Z | (enc), &r, &a, &b, &b, 0, &r); return r; }
__FTLG_K1(_mm512_sqrt_ps, __m512, __m512, __FTL_Z | __FTL_EUN | 0x51 | __FTL_NP)
__FTLG_K1(_mm512_sqrt_pd, __m512d, __m512d, __FTL_Z | __FTL_EUN | 0x51 | __FTL_W)
__FTLG_LD(_mm512_loadu_ps, __m512, void, __builtin_ftl_zmov) __FTLG_LD(_mm512_loadu_pd, __m512d, void, __builtin_ftl_zmov)
inline __m512 _mm512_load_ps(const void* p) { return _mm512_loadu_ps(p); }
inline __m512d _mm512_load_pd(const void* p) { return _mm512_loadu_pd(p); }
__FTLG_ST(_mm512_storeu_ps, void, __m512, __builtin_ftl_zmov) __FTLG_ST(_mm512_storeu_pd, void, __m512d, __builtin_ftl_zmov)
__FTLG_ST(_mm512_store_ps, void, __m512, __builtin_ftl_zmov) __FTLG_ST(_mm512_store_pd, void, __m512d, __builtin_ftl_zmov)
__FTLG_CAST(_mm512_castps_si512, __m512i, __m512, __builtin_ftl_zmov) __FTLG_CAST(_mm512_castpd_si512, __m512i, __m512d, __builtin_ftl_zmov)
__FTLG_CAST(_mm512_castsi512_ps, __m512, __m512i, __builtin_ftl_zmov) __FTLG_CAST(_mm512_castsi512_pd, __m512d, __m512i, __builtin_ftl_zmov)
__FTLG_CAST(_mm512_castpd_ps, __m512, __m512d, __builtin_ftl_zmov) __FTLG_CAST(_mm512_castps_pd, __m512d, __m512, __builtin_ftl_zmov)
inline __m512 _mm512_setzero_ps() { return _mm512_castsi512_ps(_mm512_setzero_si512()); }
inline __m512d _mm512_setzero_pd() { return _mm512_castsi512_pd(_mm512_setzero_si512()); }
__FTLG_K1(_mm512_cvtepi32_ps, __m512, __m512i, __FTL_Z | __FTL_EUN | 0x5B | __FTL_NP)
__FTLG_K1(_mm512_cvttps_epi32, __m512i, __m512, __FTL_Z | __FTL_EUN | 0x5B | __FTL_F3)
__FTLG_K1(_mm512_cvtps_epi32, __m512i, __m512, __FTL_Z | __FTL_EUN | 0x5B)
#define __ftl_zcmpps(__ftl_P, __ftl_a_arg, __ftl_b_arg) ({ __m512 __ftl_a_ = (__ftl_a_arg); __m512 __ftl_b_ = (__ftl_b_arg); (__mmask16)((__mmask16)__builtin_ftl_vopk(__FTL_Z | __FTL_KD | __FTL_EIMM((__ftl_P)) | 0xC2 | __FTL_NP, 0, &__ftl_a_, &__ftl_b_, &__ftl_b_, 0, 0)); })
#define __ftl_zcmppd(__ftl_P, __ftl_a_arg, __ftl_b_arg) ({ __m512d __ftl_a_ = (__ftl_a_arg); __m512d __ftl_b_ = (__ftl_b_arg); (__mmask8)((__mmask8)__builtin_ftl_vopk(__FTL_Z | __FTL_KD | __FTL_EIMM((__ftl_P)) | 0xC2 | __FTL_W, 0, &__ftl_a_, &__ftl_b_, &__ftl_b_, 0, 0)); })
#define __FTLG_KMASK(W)                                                                                        \
  inline __mmask##W _kand_mask##W(__mmask##W a, __mmask##W b) { return (__mmask##W)(a & b); }                  \
  inline __mmask##W _kor_mask##W(__mmask##W a, __mmask##W b) { return (__mmask##W)(a | b); }                   \
  inline __mmask##W _kxor_mask##W(__mmask##W a, __mmask##W b) { return (__mmask##W)(a ^ b); }                  \
  inline __mmask##W _kandn_mask##W(__mmask##W a, __mmask##W b) { return (__mmask##W)(~a & b); }                \
  inline __mmask##W _kxnor_mask##W(__mmask##W a, __mmask##W b) { return (__mmask##W)(~(a ^ b)); }              \
  inline __mmask##W _knot_mask##W(__mmask##W a) { return (__mmask##W)~a; }                                     \
  inline __mmask##W _kadd_mask##W(__mmask##W a, __mmask##W b) { return (__mmask##W)(a + b); }                  \
  inline __mmask##W _kshiftli_mask##W(__mmask##W a, unsigned n) { return n >= W ? 0 : (__mmask##W)(a << n); }  \
  inline __mmask##W _kshiftri_mask##W(__mmask##W a, unsigned n) { return n >= W ? 0 : (__mmask##W)(a >> n); }  \
  inline unsigned char _kortestz_mask##W##_u8(__mmask##W a, __mmask##W b) { return (__mmask##W)(a | b) == 0; } \
  inline unsigned char _kortestc_mask##W##_u8(__mmask##W a, __mmask##W b) { return (__mmask##W)(a | b) == (__mmask##W)~(__mmask##W)0; } \
  inline unsigned char _ktestz_mask##W##_u8(__mmask##W a, __mmask##W b) { return (__mmask##W)(a & b) == 0; }   \
  inline unsigned char _ktestc_mask##W##_u8(__mmask##W a, __mmask##W b) { return (__mmask##W)(~a & b) == 0; }  \
  inline __mmask##W _load_mask##W(const __mmask##W* p) { return *p; }                                          \
  inline void _store_mask##W(__mmask##W* p, __mmask##W a) { *p = a; }
#define __FTLG_KCVT(W) inline unsigned _cvtmask##W##_u32(__mmask##W a) { return a; } inline __mmask##W _cvtu32_mask##W(unsigned a) { return (__mmask##W)a; }
__FTLG_KMASK(8) __FTLG_KMASK(16) __FTLG_KMASK(32) __FTLG_KMASK(64) __FTLG_KCVT(8) __FTLG_KCVT(16) __FTLG_KCVT(32)
inline unsigned long long _cvtmask64_u64(__mmask64 a) { return a; }
inline __mmask64 _cvtu64_mask64(unsigned long long a) { return a; }
inline __mmask16 _mm512_kand(__mmask16 a, __mmask16 b) { return a & b; }
inline __mmask16 _mm512_kor(__mmask16 a, __mmask16 b) { return a | b; }
inline __mmask16 _mm512_knot(__mmask16 a) { return (__mmask16)~a; }
#ifdef __cplusplus
inline __m512i operator&(__m512i a, __m512i b) { return _mm512_and_si512(a, b); }
inline __m512i operator|(__m512i a, __m512i b) { return _mm512_or_si512(a, b); }
inline __m512i operator^(__m512i a, __m512i b) { return _mm512_xor_si512(a, b); }
#endif
inline unsigned long long _tzcnt_u64(unsigned long long x) { return x ? __builtin_ctzll(x) : 64; }
inline unsigned _tzcnt_u32(unsigned x) { return x ? __builtin_ctz(x) : 32; }
inline unsigned long long __tzcnt_u64(unsigned long long x) { return _tzcnt_u64(x); }
inline unsigned __tzcnt_u32(unsigned x) { return _tzcnt_u32(x); }
inline unsigned short __tzcnt_u16(unsigned short x) { return x ? __builtin_ctz(x) : 16; }
inline unsigned long long _lzcnt_u64(unsigned long long x) { return x ? __builtin_clzll(x) : 64; }
inline unsigned _lzcnt_u32(unsigned x) { return (unsigned)__builtin_ftl_vgop(5 | 4 << 4, x, 0); }
inline unsigned long long __lzcnt64(unsigned long long x) { return _lzcnt_u64(x); }
inline unsigned __lzcnt32(unsigned x) { return _lzcnt_u32(x); }
inline long long _mm_popcnt_u64(unsigned long long x) { return __builtin_popcountll(x); }
inline int _mm_popcnt_u32(unsigned x) { return __builtin_popcount(x); }
inline long long _popcnt64(long long x) { return __builtin_popcountll((unsigned long long)x); }
inline int _popcnt32(int x) { return __builtin_popcount((unsigned)x); }
#define __FTLG_BMI(p, s, T)                                                                                   \
  inline T p##blsr_##s(T x) { return x & (x - 1); } inline T p##blsi_##s(T x) { return x & (0 - x); }        \
  inline T p##blsmsk_##s(T x) { return x ^ (x - 1); } inline T p##andn_##s(T a, T b) { return ~a & b; }
__FTLG_BMI(_, u64, unsigned long long) __FTLG_BMI(_, u32, unsigned) __FTLG_BMI(__, u64, unsigned long long) __FTLG_BMI(__, u32, unsigned)
inline unsigned long long _bextr_u64(unsigned long long x, unsigned start, unsigned len) { return (unsigned long long)__builtin_ftl_vgop(4 | 8 << 4, (long)x, (start & 255) | (len & 255) << 8); }
inline unsigned _bextr_u32(unsigned x, unsigned start, unsigned len) { return (unsigned)__builtin_ftl_vgop(4 | 4 << 4, x, (start & 255) | (len & 255) << 8); }
inline unsigned long long _bzhi_u64(unsigned long long x, unsigned n) { return (unsigned long long)__builtin_ftl_vgop(3 | 8 << 4, (long)x, n); }
inline unsigned _bzhi_u32(unsigned x, unsigned n) { return (unsigned)__builtin_ftl_vgop(3 | 4 << 4, x, n); }
inline unsigned long long _pdep_u64(unsigned long long x, unsigned long long m) { return (unsigned long long)__builtin_ftl_vgop(1 | 8 << 4, (long)x, (long)m); }
inline unsigned long long _pext_u64(unsigned long long x, unsigned long long m) { return (unsigned long long)__builtin_ftl_vgop(2 | 8 << 4, (long)x, (long)m); }
inline unsigned _pdep_u32(unsigned x, unsigned m) { return (unsigned)__builtin_ftl_vgop(1 | 4 << 4, x, m); }
inline unsigned _pext_u32(unsigned x, unsigned m) { return (unsigned)__builtin_ftl_vgop(2 | 4 << 4, x, m); }
inline unsigned long long _mulx_u64(unsigned long long a, unsigned long long b, unsigned long long* hi) { unsigned __int128 p = (unsigned __int128)a * b; *hi = (unsigned long long)(p >> 64); return (unsigned long long)p; }
inline unsigned long long __rdtsc() { return __builtin_ia32_rdtsc(); }
inline unsigned long long _rdtsc() { return __builtin_ia32_rdtsc(); }
inline unsigned long long __rdtscp(unsigned int* aux) { unsigned a, d, c; __asm__ volatile("rdtscp" : "=a"(a), "=d"(d), "=c"(c)); *aux = c; return (unsigned long long)d << 32 | a; }
inline unsigned _mm_crc32_u8(unsigned c, unsigned char v) { return (unsigned)__builtin_ftl_vgop(0 | 1 << 4, c, v); }
inline unsigned _mm_crc32_u16(unsigned c, unsigned short v) { return (unsigned)__builtin_ftl_vgop(0 | 2 << 4, c, v); }
inline unsigned _mm_crc32_u32(unsigned c, unsigned v) { return (unsigned)__builtin_ftl_vgop(0 | 4 << 4, c, v); }
inline unsigned long long _mm_crc32_u64(unsigned long long c, unsigned long long v) { return (unsigned long long)__builtin_ftl_vgop(0 | 8 << 4, (long)c, (long)v); }
inline unsigned __crc32b(unsigned c, unsigned char v) { return _mm_crc32_u8(c, v); }
inline unsigned __crc32w(unsigned c, unsigned short v) { return _mm_crc32_u16(c, v); }
inline unsigned __crc32d(unsigned c, unsigned v) { return _mm_crc32_u32(c, v); }
inline unsigned long long __crc32q(unsigned long long c, unsigned long long v) { return _mm_crc32_u64(c, v); }
inline int _rdrand16_step(unsigned short* p) { *p = (unsigned short)__ftl_getrandom32(); return 1; }
inline int _rdrand32_step(unsigned int* p) { *p = __ftl_getrandom32(); return 1; }
inline int _rdrand64_step(unsigned long long* p) { *p = (unsigned long long)__ftl_getrandom32() << 32 | __ftl_getrandom32(); return 1; }
inline int _rdseed16_step(unsigned short* p) { return _rdrand16_step(p); }
inline int _rdseed32_step(unsigned int* p) { return _rdrand32_step(p); }
inline int _rdseed64_step(unsigned long long* p) { return _rdrand64_step(p); }
inline unsigned char _addcarry_u32(unsigned char c, unsigned int a, unsigned int b, unsigned int* out) { unsigned long long s = (unsigned long long)a + b + (c != 0); *out = (unsigned int)s; return (unsigned char)(s >> 32); }
inline unsigned char _addcarry_u64(unsigned char c, unsigned long long a, unsigned long long b, unsigned long long* out) { unsigned long long s = a + b, t = s + (c != 0); *out = t; return (unsigned char)((s < a) | (t < s)); }
inline unsigned char _addcarryx_u32(unsigned char c, unsigned int a, unsigned int b, unsigned int* out) { return _addcarry_u32(c, a, b, out); }
inline unsigned char _addcarryx_u64(unsigned char c, unsigned long long a, unsigned long long b, unsigned long long* out) { return _addcarry_u64(c, a, b, out); }
inline unsigned char _subborrow_u32(unsigned char c, unsigned int a, unsigned int b, unsigned int* out) { unsigned long long d = (unsigned long long)a - b - (c != 0); *out = (unsigned int)d; return (unsigned char)(d >> 63); }
inline unsigned char _subborrow_u64(unsigned char c, unsigned long long a, unsigned long long b, unsigned long long* out) { unsigned long long d = a - b, e = d - (c != 0); *out = e; return (unsigned char)((a < b) | (d < e)); }
#define __FTLG_F1(name, T, enc) inline T name(T a) { T r; __builtin_ftl_vop(enc, &r, &a, &a); return r; }
#define __FTLG_FPZ(op, code) __FTL_FP(op, code) __FTL_ZFB(_mm512_##op##_ps, __m512, code | __FTL_NP) __FTL_ZFB(_mm512_##op##_pd, __m512d, code | __FTL_W)
#define __FTL_FP(op, code)                                                                                     \
  __FTLG_V2(_mm_##op##_ps, __m128, (code) | __FTL_NP) __FTLG_V2(_mm_##op##_pd, __m128d, code)                     \
  __FTLG_V2(_mm256_##op##_ps, __m256, (code) | __FTL_NP | __FTL_Y) __FTLG_V2(_mm256_##op##_pd, __m256d, (code) | __FTL_Y)
#define __FTLG_FS(op, code) __FTLG_V2(_mm_##op##_ss, __m128, (code) | 2048) __FTLG_V2(_mm_##op##_sd, __m128d, (code) | 1024)
__FTLG_FPZ(add, 0x58) __FTLG_FPZ(sub, 0x5C) __FTLG_FPZ(mul, 0x59) __FTLG_FPZ(div, 0x5E) __FTLG_FPZ(min, 0x5D) __FTLG_FPZ(max, 0x5F) __FTLG_FPZ(and, 0x54)
__FTL_FP(andnot, 0x55) __FTLG_FPZ(or, 0x56) __FTLG_FPZ(xor, 0x57) __FTL_FP(unpacklo, 0x14) __FTL_FP(unpackhi, 0x15) __FTLG_FS(add, 0x58) __FTLG_FS(sub, 0x5C)
__FTLG_FS(mul, 0x59) __FTLG_FS(div, 0x5E) __FTLG_FS(min, 0x5D) __FTLG_FS(max, 0x5F) __FTLG_V2(_mm_hadd_ps, __m128, 0x7C | 1024)
__FTLG_V2(_mm_hadd_pd, __m128d, 0x7C) __FTLG_V2(_mm256_hadd_ps, __m256, 0x7C | 1024 | __FTL_Y) __FTLG_V2(_mm256_hadd_pd, __m256d, 0x7C | __FTL_Y)
__FTLG_F1(_mm_sqrt_ps, __m128, 0x51 | __FTL_NP | __FTL_EUN) __FTLG_F1(_mm_sqrt_pd, __m128d, 0x51 | __FTL_EUN)
__FTLG_F1(_mm256_sqrt_ps, __m256, 0x51 | __FTL_NP | __FTL_EUN | __FTL_Y) __FTLG_F1(_mm256_sqrt_pd, __m256d, 0x51 | __FTL_EUN | __FTL_Y)
__FTLG_V1(_mm_sqrt_ss, __m128, __m128, 0x51 | 2048) __FTLG_V2(_mm_sqrt_sd, __m128d, 0x51 | 1024)
inline __m128d __builtin_ia32_sqrtsd(__m128d a) { return _mm_sqrt_sd(a, a); }
#define __FTL_FC(name, T, enc, p, swap)                                                                        \
  inline T name(T a, T b) { T r; if (swap) __builtin_ftl_vop((enc) | __FTL_EIMM(p), &r, &b, &a); else __builtin_ftl_vop((enc) | __FTL_EIMM(p), &r, &a, &b); return r; }
#define __FTL_FCMP(op, p, swap)                                                                                \
  __FTL_FC(_mm_cmp##op##_ps, __m128, 0xC2 | __FTL_NP, p, swap) __FTL_FC(_mm_cmp##op##_pd, __m128d, 0xC2, p, swap) \
  __FTL_FC(_mm_cmp##op##_ss, __m128, 0xC2 | 2048, p, swap) __FTL_FC(_mm_cmp##op##_sd, __m128d, 0xC2 | 1024, p, swap)
__FTL_FCMP(eq, 0, 0) __FTL_FCMP(lt, 1, 0) __FTL_FCMP(le, 2, 0) __FTL_FCMP(unord, 3, 0) __FTL_FCMP(neq, 4, 0) __FTL_FCMP(nlt, 5, 0) __FTL_FCMP(nle, 6, 0)
__FTL_FCMP(ord, 7, 0) __FTL_FC(_mm_cmpgt_ps, __m128, 0xC2 | __FTL_NP, 1, 1) __FTL_FC(_mm_cmpgt_pd, __m128d, 0xC2, 1, 1)
__FTL_FC(_mm_cmpge_ps, __m128, 0xC2 | __FTL_NP, 2, 1) __FTL_FC(_mm_cmpge_pd, __m128d, 0xC2, 2, 1)
#define __ftl_cmpps(__ftl_P, __ftl_a_arg, __ftl_b_arg) ({ __m128 __ftl_a_ = (__ftl_a_arg); __m128 __ftl_b_ = (__ftl_b_arg); __m128 r; __builtin_ftl_vop(0xC2 | __FTL_NP | __FTL_VEX | __FTL_EIMM((__ftl_P) & 31), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_cmppd(__ftl_P, __ftl_a_arg, __ftl_b_arg) ({ __m128d __ftl_a_ = (__ftl_a_arg); __m128d __ftl_b_ = (__ftl_b_arg); __m128d r; __builtin_ftl_vop(0xC2 | __FTL_VEX | __FTL_EIMM((__ftl_P) & 31), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_cmpps256(__ftl_P, __ftl_a_arg, __ftl_b_arg) ({ __m256 __ftl_a_ = (__ftl_a_arg); __m256 __ftl_b_ = (__ftl_b_arg); __m256 r; __builtin_ftl_vop(0xC2 | __FTL_NP | __FTL_Y | __FTL_EIMM((__ftl_P) & 31), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_cmppd256(__ftl_P, __ftl_a_arg, __ftl_b_arg) ({ __m256d __ftl_a_ = (__ftl_a_arg); __m256d __ftl_b_ = (__ftl_b_arg); __m256d r; __builtin_ftl_vop(0xC2 | __FTL_Y | __FTL_EIMM((__ftl_P) & 31), &r, &__ftl_a_, &__ftl_b_); r; })
inline __m128 _mm_setzero_ps() { __m128 r; __builtin_ftl_vsplat(8, &r, 0); return r; }
inline __m128d _mm_setzero_pd() { __m128d r; __builtin_ftl_vsplat(8, &r, 0); return r; }
inline __m256 _mm256_setzero_ps() { __m256 r; __builtin_ftl_vsplat(8 | 256, &r, 0); return r; }
inline __m256d _mm256_setzero_pd() { __m256d r; __builtin_ftl_vsplat(8 | 256, &r, 0); return r; }
__FTLG_SPLAT(_mm_set1_ps, __m128, float, __builtin_ftl_vsplatf, 4) __FTLG_SPLAT(_mm_set1_pd, __m128d, double, __builtin_ftl_vsplatf, 8)
__FTLG_SPLAT(_mm256_set1_ps, __m256, float, __builtin_ftl_vsplatf, 4 | 256) __FTLG_SPLAT(_mm256_set1_pd, __m256d, double, __builtin_ftl_vsplatf, 8 | 256)
inline __m128 _mm_set_ps1(float x) { return _mm_set1_ps(x); }
inline __m128d _mm_set_pd1(double x) { return _mm_set1_pd(x); }
__FTLG_SPLAT(__ftl_ss, __m128, float, __builtin_ftl_vsplatf, 4 | 1024) __FTLG_SPLAT(__ftl_sd, __m128d, double, __builtin_ftl_vsplatf, 8 | 1024)
inline __m128 _mm_setr_ps(float a, float b, float c, float d) { __m128 xa = __ftl_ss(a), xb = __ftl_ss(b), xc = __ftl_ss(c), xd = __ftl_ss(d), ab, cd, r; __builtin_ftl_vop(0x14 | 3072, &ab, &xa, &xb); __builtin_ftl_vop(0x14 | 3072, &cd, &xc, &xd); __builtin_ftl_vop(0x14, &r, &ab, &cd); return r; }
inline __m128 _mm_set_ps(float d, float c, float b, float a) { return _mm_setr_ps(a, b, c, d); }
inline __m128d _mm_setr_pd(double a, double b) { __m128d xa = __ftl_sd(a), xb = __ftl_sd(b), r; __builtin_ftl_vop(0x14, &r, &xa, &xb); return r; }
inline __m128d _mm_set_pd(double b, double a) { return _mm_setr_pd(a, b); }
inline __m128 _mm_set_ss(float a) { __m128 r; __builtin_ftl_vsplatf(4 | 512, &r, a); return r; }
inline __m128d _mm_set_sd(double a) { __m128d r; __builtin_ftl_vsplatf(8 | 512, &r, a); return r; }
inline __m256 _mm256_setr_ps(float a, float b, float c, float d, float e, float f, float g, float h) { __m128 lo = _mm_setr_ps(a, b, c, d), hi = _mm_setr_ps(e, f, g, h); __m256 r; __builtin_ftl_vop(__FTL_E3A(0x18) | __FTL_L | __FTL_D256 | __FTL_EIMM(1), &r, &lo, &hi); return r; }
inline __m256 _mm256_set_ps(float h, float g, float f, float e, float d, float c, float b, float a) { return _mm256_setr_ps(a, b, c, d, e, f, g, h); }
inline __m256d _mm256_setr_pd(double a, double b, double c, double d) { __m128d lo = _mm_setr_pd(a, b), hi = _mm_setr_pd(c, d); __m256d r; __builtin_ftl_vop(__FTL_E3A(0x18) | __FTL_L | __FTL_D256 | __FTL_EIMM(1), &r, &lo, &hi); return r; }
inline __m256d _mm256_set_pd(double d, double c, double b, double a) { return _mm256_setr_pd(a, b, c, d); }
inline float _mm_cvtss_f32(__m128 a) { return (float)__builtin_ftl_vtof(4, &a); }
inline __m128 _mm_movehl_ps(__m128 a, __m128 b) { __m128 r; __builtin_ftl_vop(0x15, &r, &b, &a); return r; }
__FTLG_V2(_mm_movelh_ps, __m128, 0x14)
#define __ftl_shufps(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m128 __ftl_a_ = (__ftl_a_arg); __m128 __ftl_b_ = (__ftl_b_arg); __m128 r; __builtin_ftl_vop(0xC6 | __FTL_NP | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_shufpd(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m128d __ftl_a_ = (__ftl_a_arg); __m128d __ftl_b_ = (__ftl_b_arg); __m128d r; __builtin_ftl_vop(0xC6 | __FTL_EIMM((__ftl_N) & 3), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_shufps256(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m256 __ftl_a_ = (__ftl_a_arg); __m256 __ftl_b_ = (__ftl_b_arg); __m256 r; __builtin_ftl_vop(0xC6 | __FTL_NP | __FTL_Y | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_shufpd256(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m256d __ftl_a_ = (__ftl_a_arg); __m256d __ftl_b_ = (__ftl_b_arg); __m256d r; __builtin_ftl_vop(0xC6 | __FTL_Y | __FTL_EIMM((__ftl_N) & 15), &r, &__ftl_a_, &__ftl_b_); r; })
inline double _mm_cvtsd_f64(__m128d a) { return __builtin_ftl_vtof(8, &a); }
inline float __ftl_loadf(const void* p) { float x; __builtin_memcpy(&x, p, 4); return x; }
inline double __ftl_loadd(const void* p) { double x; __builtin_memcpy(&x, p, 8); return x; }
inline void __ftl_storef(void* p, float x) { __builtin_memcpy(p, &x, 4); }
inline void __ftl_stored(void* p, double x) { __builtin_memcpy(p, &x, 8); }
inline __m128 _mm_load_ps(const float* p) { return _mm_loadu_ps(p); }
inline __m128d _mm_load_pd(const double* p) { return _mm_loadu_pd(p); }
inline __m128 _mm_load1_ps(const float* p) { return _mm_set1_ps(__ftl_loadf(p)); }
inline __m128 _mm_load_ps1(const float* p) { return _mm_set1_ps(__ftl_loadf(p)); }
inline __m128d _mm_load1_pd(const double* p) { return _mm_set1_pd(__ftl_loadd(p)); }
inline __m128 _mm_load_ss(const float* p) { return _mm_set_ss(__ftl_loadf(p)); }
inline __m128d _mm_load_sd(const double* p) { return _mm_set_sd(__ftl_loadd(p)); }
inline void _mm_store_ps(float* p, __m128 a) { _mm_storeu_ps(p, a); }
inline void _mm_store_pd(double* p, __m128d a) { _mm_storeu_pd(p, a); }
inline void _mm_store_ss(float* p, __m128 a) { __ftl_storef(p, _mm_cvtss_f32(a)); }
inline void _mm_store_sd(double* p, __m128d a) { __ftl_stored(p, _mm_cvtsd_f64(a)); }
inline __m256 _mm256_load_ps(const float* p) { return _mm256_loadu_ps(p); }
inline __m256d _mm256_load_pd(const double* p) { return _mm256_loadu_pd(p); }
inline void _mm256_store_ps(float* p, __m256 a) { _mm256_storeu_ps(p, a); }
inline void _mm256_store_pd(double* p, __m256d a) { _mm256_storeu_pd(p, a); }
inline __m256 _mm256_broadcast_ss(const float* p) { return _mm256_set1_ps(__ftl_loadf(p)); }
inline __m256d _mm256_broadcast_sd(const double* p) { return _mm256_set1_pd(__ftl_loadd(p)); }
__FTLG_FY1(cvtepi32_ps, __m128, __m128i, __m256, __m256i, 0x5B | __FTL_NP | __FTL_EUN)
__FTLG_FY1(cvtps_epi32, __m128i, __m128, __m256i, __m256, 0x5B | __FTL_EUN) __FTLG_FY1(cvttps_epi32, __m128i, __m128, __m256i, __m256, 0x5B | 2048 | __FTL_EUN)
inline __m128 _mm256_castps256_ps128(__m256 a) { return _mm_castsi128_ps(_mm256_castsi256_si128(_mm256_castps_si256(a))); }
inline __m128d _mm256_castpd256_pd128(__m256d a) { return _mm_castsi128_pd(_mm256_castsi256_si128(_mm256_castpd_si256(a))); }
inline __m256 _mm256_castps128_ps256(__m128 a) { return _mm256_castsi256_ps(_mm256_castsi128_si256(_mm_castps_si128(a))); }
inline __m256d _mm256_castpd128_pd256(__m128d a) { return _mm256_castsi256_pd(_mm256_castsi128_si256(_mm_castpd_si128(a))); }
inline float _mm256_cvtss_f32(__m256 a) { return _mm_cvtss_f32(_mm256_castps256_ps128(a)); }
inline double _mm256_cvtsd_f64(__m256d a) { return _mm_cvtsd_f64(_mm256_castpd256_pd128(a)); }
inline int _mm256_cvtsi256_si32(__m256i a) { return _mm_cvtsi128_si32(_mm256_castsi256_si128(a)); }
inline __m128 _mm256_extractf128_ps(__m256 a, int i) { return _mm_castsi128_ps(_mm256_extracti128_si256(_mm256_castps_si256(a), i)); }
inline __m128d _mm256_extractf128_pd(__m256d a, int i) { return _mm_castsi128_pd(_mm256_extracti128_si256(_mm256_castpd_si256(a), i)); }
#define __FTLG_FMA3(name, T, enc) inline T name(T a, T b, T c) { T r; __builtin_ftl_vop3((enc) | __FTL_VEX | __FTL_DS, &r, &a, &b, &c); return r; }
#define __FTL_FMA(op, code, scode)                                                                             \
  __FTLG_FMA3(_mm_##op##_ps, __m128, __FTL_E38(code)) __FTLG_FMA3(_mm_##op##_pd, __m128d, __FTL_E38(code) | __FTL_W) \
  __FTLG_FMA3(_mm256_##op##_ps, __m256, __FTL_E38(code) | __FTL_Y)                                             \
  __FTLG_FMA3(_mm256_##op##_pd, __m256d, __FTL_E38(code) | __FTL_Y | __FTL_W)                                  \
  __FTLG_FMA3(_mm_##op##_ss, __m128, __FTL_E38(scode)) __FTLG_FMA3(_mm_##op##_sd, __m128d, __FTL_E38(scode) | __FTL_W)
__FTL_FMA(fmadd, 0xA8, 0xA9) __FTL_FMA(fmsub, 0xAA, 0xAB) __FTL_FMA(fnmadd, 0xAC, 0xAD) __FTL_FMA(fnmsub, 0xAE, 0xAF)
__FTLG_FMA3(_mm_fmaddsub_ps, __m128, __FTL_E38(0xA6)) __FTLG_FMA3(_mm_fmaddsub_pd, __m128d, __FTL_E38(0xA6) | __FTL_W)
__FTLG_FMA3(_mm256_fmaddsub_ps, __m256, __FTL_E38(0xA6) | __FTL_Y) __FTLG_FMA3(_mm256_fmaddsub_pd, __m256d, __FTL_E38(0xA6) | __FTL_Y | __FTL_W)
__FTLG_FMA3(_mm_fmsubadd_ps, __m128, __FTL_E38(0xA7)) __FTLG_FMA3(_mm_fmsubadd_pd, __m128d, __FTL_E38(0xA7) | __FTL_W)
__FTLG_FMA3(_mm256_fmsubadd_ps, __m256, __FTL_E38(0xA7) | __FTL_Y) __FTLG_FMA3(_mm256_fmsubadd_pd, __m256d, __FTL_E38(0xA7) | __FTL_Y | __FTL_W)
__FTLG_V1(_mm_cvtph_ps, __m128, __m128i, __FTL_E38(0x13) | __FTL_EUN | __FTL_VEX)
__FTLG_V1(_mm256_cvtph_ps, __m256, __m128i, __FTL_E38(0x13) | __FTL_EUN | __FTL_VEX | __FTL_L | __FTL_D256)
#define __ftl_cvtps_ph(__ftl_N, __ftl_a_arg) ({ __m128 __ftl_a_ = (__ftl_a_arg); __m128i r; __builtin_ftl_vop(__FTL_E3A(0x1D) | __FTL_EUN | __FTL_VEX | __FTL_REV | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_cvtps_ph256(__ftl_N, __ftl_a_arg) ({ __m256 __ftl_a_ = (__ftl_a_arg); __m128i r; __builtin_ftl_vop(__FTL_E3A(0x1D) | __FTL_EUN | __FTL_VEX | __FTL_REV | __FTL_L | __FTL_X256 | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_); r; })
inline float _cvtsh_ss(unsigned short h) { return _mm_cvtss_f32(_mm_cvtph_ps(_mm_cvtsi32_si128(h))); }
inline __m128 _mm_undefined_ps() { return _mm_setzero_ps(); }
inline __m128d _mm_undefined_pd() { return _mm_setzero_pd(); }
inline __m256 _mm256_undefined_ps() { return _mm256_setzero_ps(); }
inline __m256d _mm256_undefined_pd() { return _mm256_setzero_pd(); }
inline __m128 _mm_loadr_ps(const float* p) { return _mm_setr_ps(__ftl_loadf(p + 3), __ftl_loadf(p + 2), __ftl_loadf(p + 1), __ftl_loadf(p)); }
inline void _mm_storer_ps(float* p, __m128 a) { for (int i = 0; i < 4; i++) __ftl_storef(p + i, a.__ftl_v[3 - i]); }
inline void _mm_store1_ps(float* p, __m128 a) { for (int i = 0; i < 4; i++) __ftl_storef(p + i, a.__ftl_v[0]); }
inline void _mm_store_ps1(float* p, __m128 a) { _mm_store1_ps(p, a); }
inline __m128d _mm_loadr_pd(const double* p) { return _mm_setr_pd(__ftl_loadd(p + 1), __ftl_loadd(p)); }
inline void _mm_storer_pd(double* p, __m128d a) { __ftl_stored(p, a.__ftl_v[1]), __ftl_stored(p + 1, a.__ftl_v[0]); }
inline void _mm_store1_pd(double* p, __m128d a) { __ftl_stored(p, a.__ftl_v[0]), __ftl_stored(p + 1, a.__ftl_v[0]); }
inline void _mm_store_pd1(double* p, __m128d a) { _mm_store1_pd(p, a); }
inline __m128 _mm_move_ss(__m128 a, __m128 b) { __m128 t, r; __builtin_ftl_vop(0xC6 | 3072 | __FTL_EIMM(0x50), &t, &b, &a); __builtin_ftl_vop(0xC6 | 3072 | __FTL_EIMM(0xE8), &r, &t, &a); return r; }
inline __m128d _mm_move_sd(__m128d a, __m128d b) { __m128d r; __builtin_ftl_vop(0xC6 | __FTL_EIMM(2), &r, &b, &a); return r; }
inline __m128d _mm_loadh_pd(__m128d a, const double* p) { __m128d h = __ftl_sd(__ftl_loadd(p)), r; __builtin_ftl_vop(0x14, &r, &a, &h); return r; }
inline __m128d _mm_loadl_pd(__m128d a, const double* p) { return _mm_move_sd(a, __ftl_sd(__ftl_loadd(p))); }
inline void _mm_storeh_pd(double* p, __m128d a) { __m128d h; __builtin_ftl_vop(0x15, &h, &a, &a); __ftl_stored(p, _mm_cvtsd_f64(h)); }
inline void _mm_storel_pd(double* p, __m128d a) { __ftl_stored(p, _mm_cvtsd_f64(a)); }
__FTLG_FY1(rcp_ps, __m128, __m128, __m256, __m256, 0x53 | 3072 | __FTL_EUN) __FTLG_V1(_mm_rcp_ss, __m128, __m128, 0x53 | 2048)
__FTLG_V1(_mm_rsqrt_ss, __m128, __m128, 0x52 | 2048)
#define __FTL_CMPS(n, e)                                                                                          \
  inline __m128 _mm_cmp##n##_ss(__m128 a, __m128 b) { float x = a.__ftl_v[0], y = b.__ftl_v[0]; int t = (e); unsigned m = t ? ~0u : 0; __builtin_memcpy(&a.__ftl_v[0], &m, 4); return a; } \
  inline __m128d _mm_cmp##n##_sd(__m128d a, __m128d b) { double x = a.__ftl_v[0], y = b.__ftl_v[0]; int t = (e); unsigned long long m = t ? ~0ull : 0; __builtin_memcpy(&a.__ftl_v[0], &m, 8); return a; }
#define __FTL_CMPP(n, e)                                                                                          \
  inline __m128 _mm_cmp##n##_ps(__m128 a, __m128 b) { for (int i = 0; i < 4; i++) { float x = a.__ftl_v[i], y = b.__ftl_v[i]; unsigned m = (e) ? ~0u : 0; __builtin_memcpy(&a.__ftl_v[i], &m, 4); } return a; } \
  inline __m128d _mm_cmp##n##_pd(__m128d a, __m128d b) { for (int i = 0; i < 2; i++) { double x = a.__ftl_v[i], y = b.__ftl_v[i]; unsigned long long m = (e) ? ~0ull : 0; __builtin_memcpy(&a.__ftl_v[i], &m, 8); } return a; }
#define __FTL_COMI(n, e, q)                                                                                       \
  inline int _mm_comi##n##_ss(__m128 a, __m128 b) { float x = a.__ftl_v[0], y = b.__ftl_v[0]; return (e); }  \
  inline int _mm_ucomi##n##_ss(__m128 a, __m128 b) { float x = a.__ftl_v[0], y = b.__ftl_v[0]; return (q); } \
  inline int _mm_comi##n##_sd(__m128d a, __m128d b) { double x = a.__ftl_v[0], y = b.__ftl_v[0]; return (e); } \
  inline int _mm_ucomi##n##_sd(__m128d a, __m128d b) { double x = a.__ftl_v[0], y = b.__ftl_v[0]; return (q); }
__FTL_CMPS(gt, x > y) __FTL_CMPS(ge, x >= y) __FTL_CMPS(ngt, !(x > y)) __FTL_CMPS(nge, !(x >= y)) __FTL_CMPP(ngt, !(x > y)) __FTL_CMPP(nge, !(x >= y))
__FTL_COMI(eq, x <= y && x >= y, x == y) __FTL_COMI(lt, x < y, __builtin_isless(x, y))
__FTL_COMI(le, x <= y, __builtin_islessequal(x, y)) __FTL_COMI(gt, x > y, __builtin_isgreater(x, y))
__FTL_COMI(ge, x >= y, __builtin_isgreaterequal(x, y)) __FTL_COMI(neq, !(x <= y && x >= y), !(x == y))
__FTLG_TOINT(_mm_cvtss_si32, int, __m128, 7)
inline int _mm_cvt_ss2si(__m128 a) { return _mm_cvtss_si32(a); }
inline int _mm_cvttss_si32(__m128 a) { return (int)_mm_cvtss_f32(a); }
inline int _mm_cvtt_ss2si(__m128 a) { return (int)_mm_cvtss_f32(a); }
__FTLG_TOINT(_mm_cvtss_si64, long long, __m128, 8)
inline long long _mm_cvttss_si64(__m128 a) { return (long long)_mm_cvtss_f32(a); }
#define __FTLG_I2F(name, V, T, f, F) inline V name(V a, T b) { return _mm_move_##f(a, __ftl_##f((F)b)); }
__FTLG_I2F(_mm_cvtsi32_ss, __m128, int, ss, float) __FTLG_I2F(_mm_cvt_si2ss, __m128, int, ss, float) __FTLG_I2F(_mm_cvtsi64_ss, __m128, long long, ss, float)
__FTLG_I2F(_mm_cvtsi32_sd, __m128d, int, sd, double) __FTLG_I2F(_mm_cvtsi64_sd, __m128d, long long, sd, double)
__FTLG_I2F(_mm_cvtsi64x_sd, __m128d, long long, sd, double) __FTLG_TOINT(_mm_cvtsd_si32, int, __m128d, 9)
inline int _mm_cvttsd_si32(__m128d a) { return (int)_mm_cvtsd_f64(a); }
__FTLG_TOINT(_mm_cvtsd_si64, long long, __m128d, 10)
inline long long _mm_cvtsd_si64x(__m128d a) { return _mm_cvtsd_si64(a); }
inline long long _mm_cvttsd_si64(__m128d a) { return (long long)_mm_cvtsd_f64(a); }
inline long long _mm_cvttsd_si64x(__m128d a) { return (long long)_mm_cvtsd_f64(a); }
__FTLG_V1(_mm_cvtpd_ps, __m128, __m128d, 0x5A | __FTL_EUN) __FTLG_V1(_mm_cvtps_pd, __m128d, __m128, 0x5A | 3072 | __FTL_EUN)
inline __m128 _mm_cvtsd_ss(__m128 a, __m128d b) { __m128 r; __builtin_ftl_vop(0x5A | 1024, &r, &a, &b); return r; }
inline __m128d _mm_cvtss_sd(__m128d a, __m128 b) { __m128d r; __builtin_ftl_vop(0x5A | 2048, &r, &a, &b); return r; }
__FTLG_V1(_mm_cvtepi32_pd, __m128d, __m128i, 0xE6 | 2048 | __FTL_EUN) __FTLG_V1(_mm_cvtpd_epi32, __m128i, __m128d, 0xE6 | 1024 | __FTL_EUN)
__FTLG_V1(_mm_cvttpd_epi32, __m128i, __m128d, 0xE6 | __FTL_EUN) __FTLG_V1(_mm256_cvtps_pd, __m256d, __m128, 0x5A | 3072 | __FTL_EUN | __FTL_L | __FTL_D256)
__FTLG_V1(_mm256_cvtpd_ps, __m128, __m256d, 0x5A | __FTL_EUN | __FTL_L | __FTL_X256)
__FTLG_V1(_mm256_cvtepi32_pd, __m256d, __m128i, 0xE6 | 2048 | __FTL_EUN | __FTL_L | __FTL_D256)
__FTLG_V1(_mm256_cvtpd_epi32, __m128i, __m256d, 0xE6 | 1024 | __FTL_EUN | __FTL_L | __FTL_X256)
__FTLG_V1(_mm256_cvttpd_epi32, __m128i, __m256d, 0xE6 | __FTL_EUN | __FTL_L | __FTL_X256)
inline void _mm_stream_ps(float* p, __m128 a) { __builtin_memcpy(p, &a, 16); }
inline void _mm_stream_pd(double* p, __m128d a) { __builtin_memcpy(p, &a, 16); }
inline void _mm256_stream_ps(float* p, __m256 a) { __builtin_memcpy(p, &a, 32); }
inline void _mm256_stream_pd(double* p, __m256d a) { __builtin_memcpy(p, &a, 32); }
inline void _mm_stream_si32(int* p, int a) { __builtin_memcpy(p, &a, 4); }
inline void _mm_stream_si64(long long* p, long long a) { __builtin_memcpy(p, &a, 8); }
inline __m128i _mm_stream_load_si128(void* p) { __m128i r; __builtin_memcpy(&r, p, 16); return r; }
inline void _mm_storeu_si32(void* p, __m128i a) { __builtin_memcpy(p, &a, 4); }
inline void _mm_storeu_si16(void* p, __m128i a) { __builtin_memcpy(p, &a, 2); }
inline __m128i _mm_loadu_si16(const void* p) { unsigned short x; __builtin_memcpy(&x, p, 2); return _mm_cvtsi32_si128(x); }
__FTLG_V1(_mm_move_epi64, __m128i, __m128i, 0x7E | 2048 | __FTL_EUN)
inline void _mm_maskmoveu_si128(__m128i a, __m128i m, char* p) { char x[16], k[16]; __builtin_memcpy(x, &a, 16); __builtin_memcpy(k, &m, 16); for (int i = 0; i < 16; i++) if (k[i] & 0x80) p[i] = x[i]; }
inline void _mm_clflush(const void* p) { (void)p; }
inline void _mm_clflushopt(void* p) { (void)p; }
inline void _mm_clwb(void* p) { (void)p; }
inline void _m_prefetchw(void* p) { __builtin_prefetch(p, 1, 3); }
inline void _m_prefetch(void* p) { __builtin_prefetch(p, 0, 3); }
__FTLG_V2(_mm_addsub_ps, __m128, 0xD0 | 1024) __FTLG_V2(_mm_addsub_pd, __m128d, 0xD0) __FTLG_V2(_mm_hsub_ps, __m128, 0x7D | 1024)
__FTLG_V2(_mm_hsub_pd, __m128d, 0x7D) __FTLG_FY1(movehdup_ps, __m128, __m128, __m256, __m256, 0x16 | 2048 | __FTL_EUN)
__FTLG_FY1(moveldup_ps, __m128, __m128, __m256, __m256, 0x12 | 2048 | __FTL_EUN)
__FTLG_FY1(movedup_pd, __m128d, __m128d, __m256d, __m256d, 0x12 | 1024 | __FTL_EUN)
inline __m128d _mm_loaddup_pd(const double* p) { double x = __ftl_loadd(p); return _mm_setr_pd(x, x); }
#define __ftl_blendps(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m128 __ftl_a_ = (__ftl_a_arg); __m128 __ftl_b_ = (__ftl_b_arg); __m128 r; __builtin_ftl_vop(__FTL_E3A(0x0C) | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_blendpd(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m128d __ftl_a_ = (__ftl_a_arg); __m128d __ftl_b_ = (__ftl_b_arg); __m128d r; __builtin_ftl_vop(__FTL_E3A(0x0D) | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_blendps256(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m256 __ftl_a_ = (__ftl_a_arg); __m256 __ftl_b_ = (__ftl_b_arg); __m256 r; __builtin_ftl_vop(__FTL_E3A(0x0C) | __FTL_Y | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_blendpd256(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m256d __ftl_a_ = (__ftl_a_arg); __m256d __ftl_b_ = (__ftl_b_arg); __m256d r; __builtin_ftl_vop(__FTL_E3A(0x0D) | __FTL_Y | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_roundps(__ftl_N, __ftl_a_arg) ({ __m128 __ftl_a_ = (__ftl_a_arg); __m128 r; __builtin_ftl_vop(__FTL_E3A(0x08) | __FTL_EUN | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_roundpd(__ftl_N, __ftl_a_arg) ({ __m128d __ftl_a_ = (__ftl_a_arg); __m128d r; __builtin_ftl_vop(__FTL_E3A(0x09) | __FTL_EUN | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_roundps256(__ftl_N, __ftl_a_arg) ({ __m256 __ftl_a_ = (__ftl_a_arg); __m256 r; __builtin_ftl_vop(__FTL_E3A(0x08) | __FTL_EUN | __FTL_Y | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_roundpd256(__ftl_N, __ftl_a_arg) ({ __m256d __ftl_a_ = (__ftl_a_arg); __m256d r; __builtin_ftl_vop(__FTL_E3A(0x09) | __FTL_EUN | __FTL_Y | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_roundss(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m128 __ftl_a_ = (__ftl_a_arg); __m128 __ftl_b_ = (__ftl_b_arg); __m128 r; __builtin_ftl_vop(__FTL_E3A(0x0A) | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_roundsd(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m128d __ftl_a_ = (__ftl_a_arg); __m128d __ftl_b_ = (__ftl_b_arg); __m128d r; __builtin_ftl_vop(__FTL_E3A(0x0B) | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_vpermilps256(__ftl_N, __ftl_a_arg) ({ __m256 __ftl_a_ = (__ftl_a_arg); __m256 r; __builtin_ftl_vop(__FTL_E3A(0x04) | __FTL_EUN | __FTL_Y | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_vpermilpd256(__ftl_N, __ftl_a_arg) ({ __m256d __ftl_a_ = (__ftl_a_arg); __m256d r; __builtin_ftl_vop(__FTL_E3A(0x05) | __FTL_EUN | __FTL_Y | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_vpermpd(__ftl_N, __ftl_a_arg) ({ __m256d __ftl_a_ = (__ftl_a_arg); __m256d r; __builtin_ftl_vop(__FTL_E3A(0x01) | __FTL_W | __FTL_EUN | __FTL_Y | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_a_); r; })
#define __ftl_insertps(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m128 __ftl_a_ = (__ftl_a_arg); __m128 __ftl_b_ = (__ftl_b_arg); __m128 r; __builtin_ftl_vop(__FTL_E3A(0x21) | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_dpps(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m128 __ftl_a_ = (__ftl_a_arg); __m128 __ftl_b_ = (__ftl_b_arg); __m128 r; __builtin_ftl_vop(__FTL_E3A(0x40) | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_dppd(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m128d __ftl_a_ = (__ftl_a_arg); __m128d __ftl_b_ = (__ftl_b_arg); __m128d r; __builtin_ftl_vop(__FTL_E3A(0x41) | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_dpps256(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m256 __ftl_a_ = (__ftl_a_arg); __m256 __ftl_b_ = (__ftl_b_arg); __m256 r; __builtin_ftl_vop(__FTL_E3A(0x40) | __FTL_Y | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_cmpss(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m128 __ftl_a_ = (__ftl_a_arg); __m128 __ftl_b_ = (__ftl_b_arg); __m128 r; __builtin_ftl_vop(0xC2 | 2048 | __FTL_VEX | __FTL_EIMM((__ftl_N) & 31), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_cmpsd(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m128d __ftl_a_ = (__ftl_a_arg); __m128d __ftl_b_ = (__ftl_b_arg); __m128d r; __builtin_ftl_vop(0xC2 | 1024 | __FTL_VEX | __FTL_EIMM((__ftl_N) & 31), &r, &__ftl_a_, &__ftl_b_); r; })
#define __FTLG_BLEND(P, V, f, n, v) inline V P##_blend_##f(V a, V b, int m) { for (int i = 0; i < n; i++) if (m >> i & 1) a.v[i] = b.v[i]; return a; }
__FTLG_BLEND(_mm, __m128, ps, 4, __ftl_v) __FTLG_BLEND(_mm, __m128d, pd, 2, __ftl_v) __FTLG_BLEND(_mm256, __m256, ps, 8, __ftl_vy)
__FTLG_BLEND(_mm256, __m256d, pd, 4, __ftl_vy)
inline __m128 _mm_dp_ps(__m128 a, __m128 b, int m) { float t[4]; for (int i = 0; i < 4; i++) t[i] = m >> (4 + i) & 1 ? a.__ftl_v[i] * b.__ftl_v[i] : 0.0f; float s = (t[0] + t[1]) + (t[2] + t[3]); __m128 r; for (int i = 0; i < 4; i++) r.__ftl_v[i] = m >> i & 1 ? s : 0.0f; return r; }
inline __m128d _mm_dp_pd(__m128d a, __m128d b, int m) { double s = (m >> 4 & 1 ? a.__ftl_v[0] * b.__ftl_v[0] : 0.0) + (m >> 5 & 1 ? a.__ftl_v[1] * b.__ftl_v[1] : 0.0); __m128d r; for (int i = 0; i < 2; i++) r.__ftl_v[i] = m >> i & 1 ? s : 0.0; return r; }
inline __m256 _mm256_dp_ps(__m256 a, __m256 b, int m) { __m256 r; for (int h = 0; h < 8; h += 4) { float t[4]; for (int i = 0; i < 4; i++) t[i] = m >> (4 + i) & 1 ? a.__ftl_vy[h + i] * b.__ftl_vy[h + i] : 0.0f; float s = (t[0] + t[1]) + (t[2] + t[3]); for (int i = 0; i < 4; i++) r.__ftl_vy[h + i] = m >> i & 1 ? s : 0.0f; } return r; }
inline int _mm_extract_ps(__m128 a, int i) { int r; __builtin_memcpy(&r, &a.__ftl_v[i & 3], 4); return r; }
inline __m128 _mm_insert_ps(__m128 a, __m128 b, int m) { a.__ftl_v[m >> 4 & 3] = b.__ftl_v[m >> 6 & 3]; for (int i = 0; i < 4; i++) if (m >> i & 1) a.__ftl_v[i] = 0.0f; return a; }
inline double __ftl_round_mode(double x, int m) { switch (m & 4 ? 0 : m & 3) { case 1: return __builtin_floor(x); case 2: return __builtin_ceil(x); case 3: return __builtin_trunc(x); default: return __builtin_rint(x); } }
inline __m128 _mm_round_ps(__m128 a, int m) { for (int i = 0; i < 4; i++) a.__ftl_v[i] = (float)__ftl_round_mode(a.__ftl_v[i], m); return a; }
inline __m128d _mm_round_pd(__m128d a, int m) { for (int i = 0; i < 2; i++) a.__ftl_v[i] = __ftl_round_mode(a.__ftl_v[i], m); return a; }
inline __m128 _mm_round_ss(__m128 a, __m128 b, int m) { a.__ftl_v[0] = (float)__ftl_round_mode(b.__ftl_v[0], m); return a; }
inline __m128d _mm_round_sd(__m128d a, __m128d b, int m) { a.__ftl_v[0] = __ftl_round_mode(b.__ftl_v[0], m); return a; }
inline __m256 _mm256_round_ps(__m256 a, int m) { for (int i = 0; i < 8; i++) a.__ftl_vy[i] = (float)__ftl_round_mode(a.__ftl_vy[i], m); return a; }
inline __m256d _mm256_round_pd(__m256d a, int m) { for (int i = 0; i < 4; i++) a.__ftl_vy[i] = __ftl_round_mode(a.__ftl_vy[i], m); return a; }
#define __FTLG_FLOOR(P, V, f, R)                                                                              \
  inline V P##_floor_##f(V a) { return R(1, a); } inline V P##_ceil_##f(V a) { return R(2, a); }
#define __FTLG_FLOORS(f, V, R) inline V _mm_floor_##f(V a, V b) { return R(1, a, b); } inline V _mm_ceil_##f(V a, V b) { return R(2, a, b); }
__FTLG_FLOOR(_mm, __m128, ps, __ftl_roundps) __FTLG_FLOOR(_mm, __m128d, pd, __ftl_roundpd) __FTLG_FLOORS(ss, __m128, __ftl_roundss)
__FTLG_FLOORS(sd, __m128d, __ftl_roundsd) __FTLG_FLOOR(_mm256, __m256, ps, __ftl_roundps256) __FTLG_FLOOR(_mm256, __m256d, pd, __ftl_roundpd256)
inline __m128i _mm_mpsadbw_epu8(__m128i a, __m128i b, int m) {
  unsigned char x[16], y[16]; unsigned short r[8];
  __builtin_memcpy(x, &a, 16); __builtin_memcpy(y, &b, 16);
  int ao = (m >> 2 & 1) * 4, bo = (m & 3) * 4;
  for (int i = 0; i < 8; i++) {
    int s = 0; for (int j = 0; j < 4; j++) { int d = x[ao + i + j] - y[bo + j]; s += d < 0 ? -d : d; }
    r[i] = (unsigned short)s;
  }
  __m128i v; __builtin_memcpy(&v, r, 16); return v;
}
inline __m256i _mm256_mpsadbw_epu8(__m256i a, __m256i b, int m) {
  __m128i lo = _mm_mpsadbw_epu8(_mm256_castsi256_si128(a), _mm256_castsi256_si128(b), m & 7);
  __m128i ah, bh; __builtin_memcpy(&ah, (char*)&a + 16, 16); __builtin_memcpy(&bh, (char*)&b + 16, 16);
  __m128i hi = _mm_mpsadbw_epu8(ah, bh, m >> 3 & 7);
  return _mm256_set_m128i(hi, lo);
}
inline int _mm_test_mix_ones_zeros(__m128i a, __m128i m) { return !_mm_testz_si128(a, m) && !_mm_testc_si128(a, m); }
inline __m256 _mm256_set_m128(__m128 hi, __m128 lo) { __m256 r; __builtin_ftl_vop(__FTL_E3A(0x18) | __FTL_L | __FTL_D256 | __FTL_EIMM(1), &r, &lo, &hi); return r; }
inline __m256d _mm256_set_m128d(__m128d hi, __m128d lo) { __m256d r; __builtin_ftl_vop(__FTL_E3A(0x18) | __FTL_L | __FTL_D256 | __FTL_EIMM(1), &r, &lo, &hi); return r; }
inline __m256 _mm256_setr_m128(__m128 lo, __m128 hi) { return _mm256_set_m128(hi, lo); }
inline __m256d _mm256_setr_m128d(__m128d lo, __m128d hi) { return _mm256_set_m128d(hi, lo); }
inline __m256 _mm256_loadu2_m128(const float* hi, const float* lo) { return _mm256_set_m128(_mm_loadu_ps(hi), _mm_loadu_ps(lo)); }
inline __m256d _mm256_loadu2_m128d(const double* hi, const double* lo) { return _mm256_set_m128d(_mm_loadu_pd(hi), _mm_loadu_pd(lo)); }
inline void _mm256_storeu2_m128(float* hi, float* lo, __m256 a) { __builtin_memcpy(lo, &a, 16); __builtin_memcpy(hi, (char*)&a + 16, 16); }
inline void _mm256_storeu2_m128d(double* hi, double* lo, __m256d a) { __builtin_memcpy(lo, &a, 16); __builtin_memcpy(hi, (char*)&a + 16, 16); }
__FTLG_V2(_mm256_addsub_ps, __m256, 0xD0 | 1024 | __FTL_Y) __FTLG_V2(_mm256_addsub_pd, __m256d, 0xD0 | __FTL_Y)
__FTLG_V2(_mm256_hsub_ps, __m256, 0x7D | 1024 | __FTL_Y) __FTLG_V2(_mm256_hsub_pd, __m256d, 0x7D | __FTL_Y)
inline __m256 _mm256_permute_ps(__m256 a, int m) { __m256 r; for (int h = 0; h < 8; h += 4) for (int i = 0; i < 4; i++) r.__ftl_vy[h + i] = a.__ftl_vy[h + (m >> (2 * i) & 3)]; return r; }
inline __m256d _mm256_permute_pd(__m256d a, int m) { return _mm256_setr_pd(a.__ftl_vy[m & 1], a.__ftl_vy[m >> 1 & 1], a.__ftl_vy[2 + (m >> 2 & 1)], a.__ftl_vy[2 + (m >> 3 & 1)]); }
inline __m128 _mm_permutevar_ps(__m128 a, __m128i b) { __m128 r; __builtin_ftl_vop(__FTL_E38(0x0C) | __FTL_VEX, &r, &a, &b); return r; }
inline __m128d _mm_permutevar_pd(__m128d a, __m128i b) { __m128d r; __builtin_ftl_vop(__FTL_E38(0x0D) | __FTL_VEX, &r, &a, &b); return r; }
inline __m256 _mm256_permutevar_ps(__m256 a, __m256i b) { __m256 r; __builtin_ftl_vop(__FTL_E38(0x0C) | __FTL_Y, &r, &a, &b); return r; }
inline __m256d _mm256_permutevar_pd(__m256d a, __m256i b) { __m256d r; __builtin_ftl_vop(__FTL_E38(0x0D) | __FTL_Y, &r, &a, &b); return r; }
inline __m256 _mm256_permute2f128_ps(__m256 a, __m256 b, int m) { __m256 r; for (int h = 0; h < 2; h++) { int s = m >> (4 * h); for (int i = 0; i < 4; i++) r.__ftl_vy[4 * h + i] = s & 8 ? 0.0f : (s & 2 ? b : a).__ftl_vy[4 * (s & 1) + i]; } return r; }
inline __m256d _mm256_permute2f128_pd(__m256d a, __m256d b, int m) { __m256d r; for (int h = 0; h < 2; h++) { int s = m >> (4 * h); for (int i = 0; i < 2; i++) r.__ftl_vy[2 * h + i] = s & 8 ? 0.0 : (s & 2 ? b : a).__ftl_vy[2 * (s & 1) + i]; } return r; }
inline __m256 _mm256_insertf128_ps(__m256 a, __m128 b, int i) { __builtin_memcpy((char*)&a + 16 * (i & 1), &b, 16); return a; }
inline __m256d _mm256_insertf128_pd(__m256d a, __m128d b, int i) { __builtin_memcpy((char*)&a + 16 * (i & 1), &b, 16); return a; }
inline __m128 _mm_broadcast_ss(const float* p) { return _mm_set1_ps(__ftl_loadf(p)); }
inline __m256 _mm256_broadcast_ps(const __m128* p) { __m128 x; __builtin_memcpy(&x, p, 16); return _mm256_set_m128(x, x); }
inline __m256d _mm256_broadcast_pd(const __m128d* p) { __m128d x; __builtin_memcpy(&x, p, 16); return _mm256_set_m128d(x, x); }
__FTLG_V1(_mm256_broadcastss_ps, __m256, __m128, __FTL_E38(0x18) | __FTL_EUN | __FTL_L | __FTL_D256)
__FTLG_V1(_mm_broadcastss_ps, __m128, __m128, __FTL_E38(0x18) | __FTL_EUN | __FTL_VEX)
__FTLG_V1(_mm256_broadcastsd_pd, __m256d, __m128d, __FTL_E38(0x19) | __FTL_EUN | __FTL_L | __FTL_D256)
__FTLG_V1(_mm_broadcastsd_pd, __m128d, __m128d, 0x12 | 1024 | __FTL_EUN)
__FTL_MASKLS(_mm_, __m128, float, __m128i, ps, 0x2C) __FTL_MASKLS(_mm_, __m128d, double, __m128i, pd, 0x2D)
__FTL_MASKLS(_mm256_, __m256, float, __m256i, ps, 0x2C | __FTL_L) __FTL_MASKLS(_mm256_, __m256d, double, __m256i, pd, 0x2D | __FTL_L)
#define __FTL_VTEST(sfx, V, n, MT, f, kind)                                                                     \
  inline int sfx##testz_##f(V a, V b) { \
    if (__builtin_ftl_isa() & 128) return (int)__builtin_ftl_vtest(12 | (kind), &a, &b); \
    MT x[n], y[n]; __builtin_memcpy(x, &a, sizeof x); __builtin_memcpy(y, &b, sizeof y); for (int i = 0; i < n; i++) if ((x[i] & y[i]) < 0) return 0; return 1; } \
  inline int sfx##testc_##f(V a, V b) { \
    if (__builtin_ftl_isa() & 128) return (int)__builtin_ftl_vtest(13 | (kind), &a, &b); \
    MT x[n], y[n]; __builtin_memcpy(x, &a, sizeof x); __builtin_memcpy(y, &b, sizeof y); for (int i = 0; i < n; i++) if ((~x[i] & y[i]) < 0) return 0; return 1; } \
  inline int sfx##testnzc_##f(V a, V b) { \
    if (__builtin_ftl_isa() & 128) return (int)__builtin_ftl_vtest(14 | (kind), &a, &b); \
    return !sfx##testz_##f(a, b) && !sfx##testc_##f(a, b); }
__FTL_VTEST(_mm_, __m128, 4, int, ps, 32) __FTL_VTEST(_mm_, __m128d, 2, long long, pd, 64)
__FTL_VTEST(_mm256_, __m256, 8, int, ps, 32 | 16) __FTL_VTEST(_mm256_, __m256d, 4, long long, pd, 64 | 16)
inline __m256i _mm256_insert_epi32(__m256i a, int x, int i) { return _mm256_inserti128_si256(a, _mm_insert_epi32(_mm256_extracti128_si256(a, i >> 2), x, i), i >> 2); }
inline __m256i _mm256_insert_epi64(__m256i a, long long x, int i) { return _mm256_inserti128_si256(a, _mm_insert_epi64(_mm256_extracti128_si256(a, i >> 1), x, i), i >> 1); }
inline __m256i _mm256_insert_epi16(__m256i a, int x, int i) { return _mm256_inserti128_si256(a, _mm_insert_epi16(_mm256_extracti128_si256(a, i >> 3), x, i), i >> 3); }
inline __m256i _mm256_insert_epi8(__m256i a, int x, int i) { return _mm256_inserti128_si256(a, _mm_insert_epi8(_mm256_extracti128_si256(a, i >> 4), x, i), i >> 4); }
inline __m256 _mm256_zextps128_ps256(__m128 a) { return _mm256_castps128_ps256(a); }
inline __m256d _mm256_zextpd128_pd256(__m128d a) { return _mm256_castpd128_pd256(a); }
inline __m256 _mm256_permutevar8x32_ps(__m256 a, __m256i b) { __m256 r; __builtin_ftl_vop(__FTL_E38(0x16) | __FTL_Y, &r, &b, &a); return r; }
inline __m256d _mm256_permute4x64_pd(__m256d a, int m) { return _mm256_setr_pd(a.__ftl_vy[m & 3], a.__ftl_vy[m >> 2 & 3], a.__ftl_vy[m >> 4 & 3], a.__ftl_vy[m >> 6 & 3]); }
__FTLG_V2(_mm_hsub_epi16, __m128i, __FTL_E38(0x05)) __FTLG_V2(_mm_hsub_epi32, __m128i, __FTL_E38(0x06)) __FTLG_V2(_mm_hadds_epi16, __m128i, __FTL_E38(0x03))
__FTLG_V2(_mm_hsubs_epi16, __m128i, __FTL_E38(0x07)) __FTLG_V2(_mm256_hsubs_epi16, __m256i, __FTL_E38(0x07) | __FTL_Y)
#define __FTLG_ROTI(b, T, w, m)                                                                               \
  inline T __rol##b(T x, int n) { n &= m; return (T)(x << n | x >> ((w - n) & m)); }                         \
  inline T __ror##b(T x, int n) { n &= m; return (T)(x >> n | x << ((w - n) & m)); }
__FTLG_ROTI(b, unsigned char, 8, 7) __FTLG_ROTI(w, unsigned short, 16, 15) __FTLG_ROTI(d, unsigned, 32, 31) __FTLG_ROTI(q, unsigned long long, 64, 63)
inline unsigned _rotl(unsigned x, int n) { return __rold(x, n); }
inline unsigned _rotr(unsigned x, int n) { return __rord(x, n); }
inline unsigned long _lrotl(unsigned long x, int n) { return __rolq(x, n); }
inline unsigned long _lrotr(unsigned long x, int n) { return __rorq(x, n); }
inline unsigned short _rotwl(unsigned short x, int n) { return __rolw(x, n); }
inline unsigned short _rotwr(unsigned short x, int n) { return __rorw(x, n); }
inline int __bsfd(int x) { return __builtin_ctz((unsigned)x); }
inline int __bsrd(int x) { return 31 - __builtin_clz((unsigned)x); }
inline int __bsfq(long long x) { return __builtin_ctzll((unsigned long long)x); }
inline int __bsrq(long long x) { return 63 - __builtin_clzll((unsigned long long)x); }
inline int _bit_scan_forward(int x) { return __bsfd(x); }
inline int _bit_scan_reverse(int x) { return __bsrd(x); }
inline int __popcntd(unsigned x) { return __builtin_popcount(x); }
inline int __popcntq(unsigned long long x) { return __builtin_popcountll(x); }
inline int __bswapd(int x) { return (int)__builtin_bswap32((unsigned)x); }
inline long long __bswapq(long long x) { return (long long)__builtin_bswap64((unsigned long long)x); }
inline int _bswap(int x) { return __bswapd(x); }
inline long long _bswap64(long long x) { return __bswapq(x); }
inline unsigned short __lzcnt16(unsigned short x) { return (unsigned short)(x ? __builtin_clz(x) - 16 : 16); }
inline unsigned __bextr_u32(unsigned x, unsigned c) { return (unsigned)__builtin_ftl_vgop(4 | 4 << 4, x, c); }
inline unsigned long long __bextr_u64(unsigned long long x, unsigned long long c) { return (unsigned long long)__builtin_ftl_vgop(4 | 8 << 4, (long)x, (long)c); }
inline int __ftl_sat32(long long x) { return (int)(x > 2147483647LL ? 2147483647LL : x < -2147483648LL ? -2147483648LL : x); }
inline int __ftl_usat32(long long x) { return (int)(unsigned)(x > 4294967295LL ? 4294967295LL : x < 0 ? 0 : x); }
#define __FTLG_VNNI(op, e, enc, M)                                                                            \
  inline __m128i _mm_##op##_avx_##e(__m128i src, __m128i a, __m128i b) { __m128i r; __builtin_ftl_vop3(enc | __FTL_VEX | __FTL_DS, &r, &src, &a, &b); return r; } \
  inline __m256i _mm256_##op##_avx_##e(__m256i src, __m256i a, __m256i b) { __m256i r; __builtin_ftl_vop3(enc | __FTL_Y | __FTL_VEX | __FTL_DS, &r, &src, &a, &b); return r; } \
  inline __m128i _mm_##op##_##e(__m128i src, __m128i a, __m128i b) { __m128i r; __builtin_ftl_vopk(__FTL_EV | enc | __FTL_DS, &r, &src, &a, &b, 0, &r); return r; } \
  inline __m256i _mm256_##op##_##e(__m256i src, __m256i a, __m256i b) { __m256i r; __builtin_ftl_vopk(__FTL_EV | enc | __FTL_Y | __FTL_DS, &r, &src, &a, &b, 0, &r); return r; } \
  inline __m512i _mm512_##op##_##e(__m512i src, __m512i a, __m512i b) { __m512i r; __builtin_ftl_vopk(__FTL_Z | enc | __FTL_DS, &r, &src, &a, &b, 0, &r); return r; } \
  inline __m512i _mm512_mask_##op##_##e(__m512i src, M k, __m512i a, __m512i b) { __m512i r; __builtin_ftl_vopk(__FTL_Z | enc | __FTL_DS | __FTL_KM, &r, &src, &a, &b, k, &src); return r; } \
  inline __m512i _mm512_maskz_##op##_##e(M k, __m512i src, __m512i a, __m512i b) { __m512i r; __builtin_ftl_vopk(__FTL_Z | enc | __FTL_DS | __FTL_KM | __FTL_KZ, &r, &src, &a, &b, k, &r); return r; }
__FTLG_VNNI(dpbusd, epi32, __FTL_E38(0x50), __mmask16) __FTLG_VNNI(dpbusds, epi32, __FTL_E38(0x51), __mmask16)
__FTLG_VNNI(dpwssd, epi32, __FTL_E38(0x52), __mmask16) __FTLG_VNNI(dpwssds, epi32, __FTL_E38(0x53), __mmask16)
#define __FTLG_DOT(P, V, B, n, m, name, XT, YT, k, e, WT) inline V P##_##name(V src, V a, V b) { WT w[n]; XT x[m]; YT y[m]; __builtin_memcpy(w, &src, B); __builtin_memcpy(x, &a, B); __builtin_memcpy(y, &b, B); for (int i = 0; i < n; i++) { long long s = w[i]; for (int j = 0; j < k; j++) s += (long long)x[k * i + j] * y[k * i + j]; w[i] = e; } V r; __builtin_memcpy(&r, w, B); return r; }
#define __FTLG_DOT2(name, XT, YT, k, m, m2, e, WT) __FTLG_DOT(_mm, __m128i, 16, 4, m, name, XT, YT, k, e, WT) __FTLG_DOT(_mm256, __m256i, 32, 8, m2, name, XT, YT, k, e, WT)
#define __FTLG_DOT4(b, sf, XT, YT, k, m, m2, us, WT)                                                          \
  __FTLG_DOT2(dp##b##d##sf, XT, YT, k, m, m2, (int)(unsigned)s, WT) __FTLG_DOT2(dp##b##ds##sf, XT, YT, k, m, m2, us(s), WT)
__FTLG_DOT4(bss, _epi32, signed char, signed char, 4, 16, 32, __ftl_sat32, int) __FTLG_DOT4(bsu, _epi32, signed char, unsigned char, 4, 16, 32, __ftl_sat32, int)
__FTLG_DOT4(buu, _epi32, unsigned char, unsigned char, 4, 16, 32, __ftl_usat32, unsigned) __FTLG_DOT4(wsu, _avx_epi32, short, unsigned short, 2, 8, 16, __ftl_sat32, int)
__FTLG_DOT4(wus, _avx_epi32, unsigned short, short, 2, 8, 16, __ftl_sat32, int) __FTLG_DOT4(wuu, _avx_epi32, unsigned short, unsigned short, 2, 8, 16, __ftl_usat32, unsigned)
__FTLG_VNNI(madd52lo, epu64, __FTL_E38(0xB4) | __FTL_W, __mmask8) __FTLG_VNNI(madd52hi, epu64, __FTL_E38(0xB5) | __FTL_W, __mmask8)
inline int __ftl_cmp_pred(double x, double y, int p) {
  int un = x != x || y != y, r;
  switch (p & 7) {
    case 0: r = !un && x == y; break;
    case 1: r = !un && x < y; break;
    case 2: r = !un && x <= y; break;
    case 3: r = un; break;
    case 4: r = un || x != y; break;
    case 5: r = un || !(x < y); break;
    case 6: r = un || !(x <= y); break;
    default: r = !un; break;
  }
  if (p & 8) r = (p & 7) == 0 ? (un || x == y) : (p & 7) == 3 ? 0 : (p & 7) == 4 ? (!un && x != y) : (p & 7) == 7 ? 1 : (p & 7) == 1 ? un || !(x >= y) : (p & 7) == 2 ? un || !(x > y) : (p & 7) == 5 ? !un && x >= y : !un && x > y;
  return r;
}
inline __m128 _mm_cmp_ss(__m128 a, __m128 b, int p) { unsigned m = __ftl_cmp_pred(a.__ftl_v[0], b.__ftl_v[0], p) ? ~0u : 0; __builtin_memcpy(&a.__ftl_v[0], &m, 4); return a; }
inline __m128d _mm_cmp_sd(__m128d a, __m128d b, int p) { unsigned long long m = __ftl_cmp_pred(a.__ftl_v[0], b.__ftl_v[0], p) ? ~0ull : 0; __builtin_memcpy(&a.__ftl_v[0], &m, 8); return a; }
__FTLG_FY1(rsqrt_ps, __m128, __m128, __m256, __m256, 0x52 | 3072 | __FTL_EUN)
__FTLG_K1(_mm512_getexp_ps, __m512, __m512, __FTL_Z | __FTL_EUN | __FTL_E38(0x42)) __FTLG_K2(_mm512_scalef_ps, __m512, __FTL_Z | __FTL_E38(0x2C))
__FTLG_K1(_mm512_getexp_pd, __m512d, __m512d, __FTL_Z | __FTL_W | __FTL_EUN | __FTL_E38(0x42))
__FTLG_K2(_mm512_scalef_pd, __m512d, __FTL_Z | __FTL_W | __FTL_E38(0x2C))
#define __FTLG_ZRI(op, f, T, last)                                                                            \
  inline T _mm512_reduce_##op##_##f(__m512i a) { a = _mm512_##op##_##f(a, __ftl_zshufi64x2(0x4E, a, a)); a = _mm512_##op##_##f(a, __ftl_zshufi64x2(0xB1, a, a)); a = _mm512_##op##_##f(a, __ftl_zpshufd(0x4E, a)); last; return (T)_mm_cvtsi128_si64(_mm512_castsi512_si128(a)); }
#define __FTLG_ZRI32(op, f, T) __FTLG_ZRI(op, f, T, a = _mm512_##op##_##f(a, __ftl_zpshufd(0xB1, a)))
__FTLG_ZRI32(min, epi32, int) __FTLG_ZRI32(max, epi32, int) __FTLG_ZRI32(min, epu32, unsigned) __FTLG_ZRI32(max, epu32, unsigned)
__FTLG_ZRI32(and, epi32, int) __FTLG_ZRI32(or, epi32, int) __FTLG_ZRI(add, epi64, long long, ) __FTLG_ZRI(and, epi64, long long, )
__FTLG_ZRI(or, epi64, long long, ) __FTLG_ZRI(min, epi64, long long, ) __FTLG_ZRI(max, epi64, long long, )
__FTLG_ZRI(min, epu64, unsigned long long, ) __FTLG_ZRI(max, epu64, unsigned long long, )
#define __FTLG_ZRED(f, T, M, n)                                                                               \
  inline T _mm512_mask_reduce_add_##f(M k, __m512i a) { return _mm512_reduce_add_##f(_mm512_maskz_mov_##f(k, a)); } \
  inline T _mm512_reduce_mul_##f(__m512i a) { T x[n]; __builtin_memcpy(x, &a, 64); unsigned long long s = 1; for (int i = 0; i < n; i++) s *= (unsigned long long)x[i]; return (T)s; }
__FTLG_ZRED(epi32, int, __mmask16, 16) __FTLG_ZRED(epi64, long long, __mmask8, 8)
#define __FTL_MRED(op, T, id)                                                                                  \
  inline T _mm512_mask_reduce_##op(__mmask8 k, __m512i a) { return _mm512_reduce_##op(_mm512_mask_mov_epi64(_mm512_set1_epi64((long long)(id)), k, a)); }
__FTL_MRED(mul_epi64, long long, 1) __FTL_MRED(and_epi64, long long, -1) __FTL_MRED(or_epi64, long long, 0)
__FTL_MRED(min_epi64, long long, 0x7fffffffffffffffLL)
__FTL_MRED(max_epi64, long long, 0x8000000000000000ULL) __FTL_MRED(min_epu64, unsigned long long, ~0ULL) __FTL_MRED(max_epu64, unsigned long long, 0)
#undef __FTL_MRED
inline __m512i _mm512_mask_permutex2var_epi32(__m512i a, __mmask16 m, __m512i idx, __m512i b) { __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_DS | __FTL_KM | __FTL_E38(0x7E), &r, &a, &idx, &b, m, &a); return r; }
inline __m512i _mm512_mask_permutex2var_epi64(__m512i a, __mmask8 m, __m512i idx, __m512i b) { __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_DS | __FTL_KM | __FTL_E38(0x7E) | __FTL_W, &r, &a, &idx, &b, m, &a); return r; }
inline __m512i _mm512_mullox_epi64(__m512i a, __m512i b) { return _mm512_mullo_epi64(a, b); }
inline __m512i _mm512_stream_load_si512(void* p) { __m512i r; __builtin_memcpy(&r, p, 64); return r; }
inline int _mm512_cvtsi512_si32(__m512i a) { int x; __builtin_memcpy(&x, &a, 4); return x; }
inline float _mm512_cvtss_f32(__m512 a) { return a.__ftl_vz[0]; }
inline double _mm512_cvtsd_f64(__m512d a) { return a.__ftl_vz[0]; }
inline unsigned long long __ftl_f2usi(double v, int bits) { return v != v || v <= -1.0 || v >= (bits == 32 ? 4294967296.0 : 18446744073709551616.0) ? ~0ull : (unsigned long long)v; }
#define __FTLG_F2U(n, V, x)                                                                                   \
  inline unsigned _mm_##n##_u32(V a) { return (unsigned)__ftl_f2usi(x, 32); }                                \
  inline unsigned long long _mm_##n##_u64(V a) { return __ftl_f2usi(x, 64); }
__FTLG_F2U(cvtss, __m128, __builtin_rint(_mm_cvtss_f32(a))) __FTLG_F2U(cvtsd, __m128d, __builtin_rint(_mm_cvtsd_f64(a)))
__FTLG_F2U(cvttss, __m128, _mm_cvtss_f32(a)) __FTLG_F2U(cvttsd, __m128d, _mm_cvtsd_f64(a)) __FTLG_I2F(_mm_cvtu32_ss, __m128, unsigned, ss, float)
__FTLG_I2F(_mm_cvtu64_ss, __m128, unsigned long long, ss, float) __FTLG_I2F(_mm_cvtu32_sd, __m128d, unsigned, sd, double)
__FTLG_I2F(_mm_cvtu64_sd, __m128d, unsigned long long, sd, double)
inline __mmask16 _mm512_kxor(__mmask16 a, __mmask16 b) { return (__mmask16)(a ^ b); }
inline __mmask16 _mm512_kandn(__mmask16 a, __mmask16 b) { return (__mmask16)(~a & b); }
inline __mmask16 _mm512_kxnor(__mmask16 a, __mmask16 b) { return (__mmask16)(~(a ^ b)); }
inline int _mm512_kortestz(__mmask16 a, __mmask16 b) { return (__mmask16)(a | b) == 0; }
inline int _mm512_kortestc(__mmask16 a, __mmask16 b) { return (__mmask16)(a | b) == 0xFFFF; }
inline __mmask16 _mm512_kmov(__mmask16 a) { return a; }
inline __mmask16 _mm512_kunpackb(__mmask16 a, __mmask16 b) { return (__mmask16)((a & 0xFF) << 8 | (b & 0xFF)); }
inline int _mm512_mask2int(__mmask16 a) { return a; }
inline __mmask16 _mm512_int2mask(int a) { return (__mmask16)a; }
inline __mmask32 _mm512_kunpackw(__mmask32 a, __mmask32 b) { return (a & 0xFFFF) << 16 | (b & 0xFFFF); }
inline __mmask64 _mm512_kunpackd(__mmask64 a, __mmask64 b) { return (a & 0xFFFFFFFFull) << 32 | (b & 0xFFFFFFFFull); }
#define __FTLG_LEN(B) __FTLG_LEN_##B
#define __FTLG_LEN_64 __FTL_Z
#define __FTLG_LEN_32 __FTL_VL256
#define __FTLG_LEN_16 __FTL_EV
#define __FTLG_CXE(w, bw, dq) __FTLG_CXE_##w(bw, dq)
#define __FTLG_CXE_8(bw, dq) __FTL_E38(bw)
#define __FTLG_CXE_16(bw, dq) (__FTL_E38(bw) | __FTL_W)
#define __FTLG_CXE_32(bw, dq) __FTL_E38(dq)
#define __FTLG_CXE_64(bw, dq) (__FTL_E38(dq) | __FTL_W)
#define __FTLG_VKU(name, V, M, B, flags, enc)  \
  inline V name(V s, M k, V a) { V r; __builtin_ftl_vopk(__FTLG_LEN(B) | (flags) | __FTL_KM | (enc), &r, &a, &a, &a, k, &s); return r; }
#define __FTLG_VKUZ(name, V, M, B, flags, enc)                                                                \
  inline V name(M k, V a) { V r; __builtin_ftl_vopk(__FTLG_LEN(B) | (flags) | __FTL_KM | __FTL_KZ | (enc), &r, &a, &a, &a, k, &r); return r; }
#define __FTLG_CPS(P, V, B, M, w, n) __FTLG_VKU(P##_mask_compress_epi##w, V, M, B, __FTL_REV, __FTLG_CXE(w, 0x63, 0x8B))
#define __FTLG_CPZ(P, V, B, M, w, n) __FTLG_VKUZ(P##_maskz_compress_epi##w, V, M, B, __FTL_REV, __FTLG_CXE(w, 0x63, 0x8B))
#define __FTLG_CST(P, V, B, M, w, n) inline void P##_mask_compressstoreu_epi##w(void* p, M k, V a) { __builtin_ftl_vmstore(__FTLG_LEN(B) | __FTLG_CXE(w, 0x63, 0x8B), p, k, &a); }
#define __FTLG_ELD(P, V, B, M, w, n)                                                                          \
  inline V P##_maskz_expandloadu_epi##w(M k, const void* p) { V r; __builtin_ftl_vmload(__FTLG_LEN(B) | __FTLG_CXE(w, 0x62, 0x89), &r, p, k); return r; } \
  inline V P##_mask_expandloadu_epi##w(V s, M k, const void* p) { return P##_mask_mov_epi##w(s, k, P##_maskz_expandloadu_epi##w(k, p)); }
#define __FTLG_CX(P, V, B, M, w, n)                                                                           \
  __FTLG_CPS(P, V, B, M, w, n) __FTLG_CST(P, V, B, M, w, n) __FTLG_ELD(P, V, B, M, w, n)                     \
  __FTLG_VKU(P##_mask_expand_epi##w, V, M, B, __FTL_EUN, __FTLG_CXE(w, 0x62, 0x89))                           \
  __FTLG_VKUZ(P##_maskz_expand_epi##w, V, M, B, __FTL_EUN, __FTLG_CXE(w, 0x62, 0x89))                         \
  __FTLG_VKU(P##_mask_popcnt_epi##w, V, M, B, __FTL_EUN, __FTLG_CXE(w, 0x54, 0x55))                           \
  __FTLG_VKUZ(P##_maskz_popcnt_epi##w, V, M, B, __FTL_EUN, __FTLG_CXE(w, 0x54, 0x55))                         \
  inline V P##_popcnt_epi##w(V a) { V r; __builtin_ftl_vopk(__FTLG_LEN(B) | __FTL_EUN | __FTLG_CXE(w, 0x54, 0x55), &r, &a, &a, &a, 0, &r); return r; }
#define __FTLG_SHDE(w, op) __FTLG_CXE_##w(op, (op) + 1)
#define __FTLG_SHD(P, V, B, M, w, n)                                                                          \
  inline V P##_shldv_epi##w(V a, V b, V c) { V r; __builtin_ftl_vopk(__FTLG_LEN(B) | __FTL_DS | __FTLG_SHDE(w, 0x70), &r, &a, &b, &c, 0, &r); return r; } \
  inline V P##_shrdv_epi##w(V a, V b, V c) { V r; __builtin_ftl_vopk(__FTLG_LEN(B) | __FTL_DS | __FTLG_SHDE(w, 0x72), &r, &a, &b, &c, 0, &r); return r; } \
  inline V P##_shldi_epi##w(V a, V b, int c) { return P##_shldv_epi##w(a, b, P##_set1_epi16((short)c)); }      \
  inline V P##_shrdi_epi##w(V a, V b, int c) { return P##_shrdv_epi##w(a, b, P##_set1_epi16((short)c)); }
#define __FTLG_CXS(P, V, B, M, w, n) __FTLG_CX(P, V, B, M, w, n) __FTLG_SHD(P, V, B, M, w, n)
__FTLG_CX(_mm, __m128i, 16, __mmask16, 8, 16) __FTLG_CXS(_mm, __m128i, 16, __mmask8, 16, 8) __FTLG_CPZ(_mm, __m128i, 16, __mmask8, 16, 8)
__FTLG_CXS(_mm, __m128i, 16, __mmask8, 32, 4) __FTLG_CPZ(_mm, __m128i, 16, __mmask8, 32, 4) __FTLG_CXS(_mm, __m128i, 16, __mmask8, 64, 2)
__FTLG_CPZ(_mm, __m128i, 16, __mmask8, 64, 2) __FTLG_CX(_mm256, __m256i, 32, __mmask32, 8, 32) __FTLG_CXS(_mm256, __m256i, 32, __mmask16, 16, 16)
__FTLG_CPZ(_mm256, __m256i, 32, __mmask16, 16, 16) __FTLG_CXS(_mm256, __m256i, 32, __mmask8, 32, 8) __FTLG_CXS(_mm256, __m256i, 32, __mmask8, 64, 4)
__FTLG_CPZ(_mm256, __m256i, 32, __mmask8, 64, 4) __FTLG_ELD(_mm512, __m512i, 64, __mmask64, 8, 64) __FTLG_ELD(_mm512, __m512i, 64, __mmask32, 16, 32)
__FTLG_CST(_mm512, __m512i, 64, __mmask64, 8, 64) __FTLG_CST(_mm512, __m512i, 64, __mmask16, 32, 16) __FTLG_CST(_mm512, __m512i, 64, __mmask8, 64, 8)
__FTLG_CST(_mm512, __m512i, 64, __mmask32, 16, 32) __FTLG_SHD(_mm512, __m512i, 64, __mmask32, 16, 32) __FTLG_ELD(_mm512, __m512i, 64, __mmask16, 32, 16)
__FTLG_SHD(_mm512, __m512i, 64, __mmask16, 32, 16) __FTLG_ELD(_mm512, __m512i, 64, __mmask8, 64, 8) __FTLG_SHD(_mm512, __m512i, 64, __mmask8, 64, 8)
__FTLG_NRW6(_mm, __m128i, __FTL_EV, __m128i, 0) __FTLG_NRW6(_mm256, __m256i, __FTL_EV | __FTL_L | __FTL_X256, __m128i, 0)
#define __FTLG_ROT(P, V, B, w, n)  \
  inline V P##_rol_epi##w(V a, int c) { return P##_rolv_epi##w(a, P##_set1_epi16((short)c)); }               \
  inline V P##_ror_epi##w(V a, int c) { return P##_rorv_epi##w(a, P##_set1_epi16((short)c)); }
#define __FTLG_ABS64(P, V, B, n)                                                                              \
  inline V P##_abs_epi64(V a) { V r; __builtin_ftl_vopk(__FTLG_LEN(B) | __FTL_EUN | __FTL_W | __FTL_E38(0x1F), &r, &a, &a, &a, 0, &r); return r; } \
  inline V P##_srai_epi64(V a, int c) { V r, k = P##_set1_epi64x(c); __builtin_ftl_vopk(__FTLG_LEN(B) | __FTL_W | __FTL_E38(0x46), &r, &a, &k, &k, 0, &r); return r; }
#define __FTLG_CMPK(P, V, M, sfx)  \
  inline M P##_cmp_##sfx##_mask(V a, V b, int p) {                                                            \
    switch (p & 7) { case 0: return P##_cmpeq_##sfx##_mask(a, b); case 1: return P##_cmplt_##sfx##_mask(a, b); \
      case 2: return P##_cmple_##sfx##_mask(a, b); case 3: return 0; case 4: return P##_cmpneq_##sfx##_mask(a, b); \
      case 5: return P##_cmpge_##sfx##_mask(a, b); case 6: return P##_cmpgt_##sfx##_mask(a, b); default: return P##_cmpeq_##sfx##_mask(a, a); } \
  }                                                                                                          \
  inline M P##_mask_cmp_##sfx##_mask(M k, V a, V b, int p) { return (M)(k & P##_cmp_##sfx##_mask(a, b, p)); }
#define __FTLG_CMPK2(P, V, M, w) __FTLG_CMPK(P, V, M, epi##w) __FTLG_CMPK(P, V, M, epu##w)
__FTLG_ROT(_mm, __m128i, 16, 32, 4) __FTLG_ROT(_mm, __m128i, 16, 64, 2) __FTLG_ABS64(_mm, __m128i, 16, 2) __FTLG_ROT(_mm256, __m256i, 32, 32, 8)
__FTLG_ROT(_mm256, __m256i, 32, 64, 4) __FTLG_ABS64(_mm256, __m256i, 32, 4) __FTLG_CMPK2(_mm, __m128i, __mmask16, 8)
__FTLG_CMPK2(_mm, __m128i, __mmask8, 16) __FTLG_CMPK2(_mm, __m128i, __mmask8, 32) __FTLG_CMPK2(_mm, __m128i, __mmask8, 64)
__FTLG_CMPK2(_mm256, __m256i, __mmask32, 8) __FTLG_CMPK2(_mm256, __m256i, __mmask16, 16) __FTLG_CMPK2(_mm256, __m256i, __mmask8, 32)
__FTLG_CMPK2(_mm256, __m256i, __mmask8, 64)
inline __m256d _mm256_cvtepi64_pd(__m256i a) { long long x[4]; __builtin_memcpy(x, &a, 32); return _mm256_setr_pd((double)x[0], (double)x[1], (double)x[2], (double)x[3]); }
inline __m128d _mm_cvtepi64_pd(__m128i a) { long long x[2]; __builtin_memcpy(x, &a, 16); return _mm_setr_pd((double)x[0], (double)x[1]); }
#define __FTLG_BCI4 0
#define __FTLG_BCI2 0x44
#define __FTLG_ZPIECE(V, H, HB, k, m, t, s)                                                                   \
  inline V _mm512_insert##t(V a, H b, int i) { __builtin_memcpy((char*)&a + HB * (i & m), &b, HB); return a; } \
  inline H _mm512_extract##t##_##s(V a, int i) { H r; __builtin_memcpy(&r, (char*)&a + HB * (i & m), HB); return r; } \
  inline V _mm512_broadcast_##t(H b) { __m512i z = _mm512_setzero_si512(); __builtin_memcpy(&z, &b, HB); z = __ftl_zshufi32x4(__FTLG_BCI##k, z, z); V r; __builtin_memcpy(&r, &z, 64); return r; }
__FTLG_ZPIECE(__m512d, __m256d, 32, 2, 1, f64x4, pd) __FTLG_ZPIECE(__m512, __m256, 32, 2, 1, f32x8, ps) __FTLG_ZPIECE(__m512i, __m256i, 32, 2, 1, i32x8, epi32)
__FTLG_ZPIECE(__m512, __m128, 16, 4, 3, f32x4, ps) __FTLG_ZPIECE(__m512d, __m128d, 16, 4, 3, f64x2, pd) __FTLG_ZPIECE(__m512i, __m128i, 16, 4, 3, i64x2, epi64)
inline __m512i _mm512_broadcastmb_epi64(__mmask8 k) { return _mm512_set1_epi64(k); }
inline __m512i _mm512_broadcastmw_epi32(__mmask16 k) { return _mm512_set1_epi32(k); }
__FTL_ZBM(mulhrs_epi16, __FTL_E38(0x0B))
inline unsigned char __ftl_gfmul(unsigned char a, unsigned char b) { unsigned char r = 0; while (b) { if (b & 1) r ^= a; a = (unsigned char)(a << 1 ^ (a & 0x80 ? 0x1B : 0)); b >>= 1; } return r; }
inline unsigned char __ftl_gfinv(unsigned char a) { unsigned char r = 1; for (int i = 0; i < 7; i++) { a = __ftl_gfmul(a, a); r = __ftl_gfmul(r, a); } return r; }
inline unsigned char __ftl_gfaffine(unsigned long long m, unsigned char x, unsigned char b) { unsigned char r = 0; for (int i = 0; i < 8; i++) r |= (unsigned char)((__builtin_popcount((unsigned)(m >> (8 * (7 - i)) & 0xFF) & x) & 1) << i); return r ^ b; }
#define __FTLG_GFA(P, V, B, n, nq)                                                                            \
  inline V __ftl##P##_gfa(V s, __mmask64 k, V a, V m, int b, int inv) { unsigned char x[n], y[n]; unsigned long long q[nq]; __builtin_memcpy(x, &a, B); __builtin_memcpy(y, &s, B); __builtin_memcpy(q, &m, B); for (int i = 0; i < n; i++) if (k >> i & 1) y[i] = __ftl_gfaffine(q[i / 8], inv ? __ftl_gfinv(x[i]) : x[i], (unsigned char)b); __builtin_memcpy(&a, y, B); return a; }
__FTLG_GFA(_mm, __m128i, 16, 16, 2) __FTLG_GFA(_mm256, __m256i, 32, 32, 4) __FTLG_GFA(_mm512, __m512i, 64, 64, 8)
inline __m128i _mm_gf2p8affine_epi64_epi8(__m128i a, __m128i m, int n) { return __ftl_mm_gfa(a, -1, a, m, n, 0); }
inline __m128i _mm_gf2p8affineinv_epi64_epi8(__m128i a, __m128i m, int n) { return __ftl_mm_gfa(a, -1, a, m, n, 1); }
inline __m256i _mm256_gf2p8affine_epi64_epi8(__m256i a, __m256i m, int n) { return __ftl_mm256_gfa(a, -1, a, m, n, 0); }
inline __m256i _mm256_gf2p8affineinv_epi64_epi8(__m256i a, __m256i m, int n) { return __ftl_mm256_gfa(a, -1, a, m, n, 1); }
inline __m512i _mm512_gf2p8affine_epi64_epi8(__m512i a, __m512i m, int n) { return __ftl_mm512_gfa(_mm512_setzero_si512(), -1, a, m, n, 0); }
inline __m512i _mm512_gf2p8affineinv_epi64_epi8(__m512i a, __m512i m, int n) { return __ftl_mm512_gfa(_mm512_setzero_si512(), -1, a, m, n, 1); }
inline __m128i _mm_mask_gf2p8affine_epi64_epi8(__m128i s, __mmask16 k, __m128i a, __m128i m, int n) { return __ftl_mm_gfa(s, k, a, m, n, 0); }
inline __m128i _mm_maskz_gf2p8affine_epi64_epi8(__mmask16 k, __m128i a, __m128i m, int n) { return __ftl_mm_gfa(_mm_setzero_si128(), k, a, m, n, 0); }
inline __m128i _mm_mask_gf2p8affineinv_epi64_epi8(__m128i s, __mmask16 k, __m128i a, __m128i m, int n) { return __ftl_mm_gfa(s, k, a, m, n, 1); }
inline __m128i _mm_maskz_gf2p8affineinv_epi64_epi8(__mmask16 k, __m128i a, __m128i m, int n) { return __ftl_mm_gfa(_mm_setzero_si128(), k, a, m, n, 1); }
inline __m256i _mm256_mask_gf2p8affine_epi64_epi8(__m256i s, __mmask32 k, __m256i a, __m256i m, int n) { return __ftl_mm256_gfa(s, k, a, m, n, 0); }
inline __m256i _mm256_maskz_gf2p8affine_epi64_epi8(__mmask32 k, __m256i a, __m256i m, int n) { return __ftl_mm256_gfa(_mm256_setzero_si256(), k, a, m, n, 0); }
inline __m256i _mm256_mask_gf2p8affineinv_epi64_epi8(__m256i s, __mmask32 k, __m256i a, __m256i m, int n) { return __ftl_mm256_gfa(s, k, a, m, n, 1); }
inline __m256i _mm256_maskz_gf2p8affineinv_epi64_epi8(__mmask32 k, __m256i a, __m256i m, int n) { return __ftl_mm256_gfa(_mm256_setzero_si256(), k, a, m, n, 1); }
inline __m512i _mm512_mask_gf2p8affine_epi64_epi8(__m512i s, __mmask64 k, __m512i a, __m512i m, int n) { return __ftl_mm512_gfa(s, k, a, m, n, 0); }
inline __m512i _mm512_maskz_gf2p8affine_epi64_epi8(__mmask64 k, __m512i a, __m512i m, int n) { return __ftl_mm512_gfa(_mm512_setzero_si512(), k, a, m, n, 0); }
inline __m512i _mm512_mask_gf2p8affineinv_epi64_epi8(__m512i s, __mmask64 k, __m512i a, __m512i m, int n) { return __ftl_mm512_gfa(s, k, a, m, n, 1); }
inline __m512i _mm512_maskz_gf2p8affineinv_epi64_epi8(__mmask64 k, __m512i a, __m512i m, int n) { return __ftl_mm512_gfa(_mm512_setzero_si512(), k, a, m, n, 1); }
int __builtin_ftl_gfni(void);
__FTLG_V2(_mm_gf2p8mul_epi8, __m128i, __FTL_E38(0xCF)) __FTLG_V2(_mm256_gf2p8mul_epi8, __m256i, __FTL_E38(0xCF) | __FTL_Y | __FTL_VEX)
__FTL_ZBM(gf2p8mul_epi8, __FTL_E38(0xCF)) __FTLG_VLBM(gf2p8mul_epi8, __FTL_E38(0xCF))
#define __ftl_vpclmul256(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m256i __ftl_a_ = (__ftl_a_arg); __m256i __ftl_b_ = (__ftl_b_arg); __m256i r; __builtin_ftl_vop(__FTL_E3A(0x44) | __FTL_Y | __FTL_VEX | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_b_); r; })
#define __ftl_vpclmul512(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m512i __ftl_a_ = (__ftl_a_arg); __m512i __ftl_b_ = (__ftl_b_arg); __m512i r; __builtin_ftl_vopk(__FTL_Z | __FTL_E3A(0x44) | __FTL_EIMM((__ftl_N)), &r, &__ftl_a_, &__ftl_b_, &__ftl_b_, 0, &r); r; })
inline __m256i _mm256_clmulepi64_epi128(__m256i a, __m256i b, int m) { switch (m & 0x11) { case 0x00: return __ftl_vpclmul256(0x00, a, b); case 0x01: return __ftl_vpclmul256(0x01, a, b); case 0x10: return __ftl_vpclmul256(0x10, a, b); default: return __ftl_vpclmul256(0x11, a, b); } }
inline __m512i _mm512_clmulepi64_epi128(__m512i a, __m512i b, int m) { switch (m & 0x11) { case 0x00: return __ftl_vpclmul512(0x00, a, b); case 0x01: return __ftl_vpclmul512(0x01, a, b); case 0x10: return __ftl_vpclmul512(0x10, a, b); default: return __ftl_vpclmul512(0x11, a, b); } }
#define __FTLG_FCX(P, FV, B, M, f, e)                                                                          \
  inline FV P##_mask_compress_##f(FV src, M k, FV a) { return P##_castsi##B##_##f(P##_mask_compress_##e(P##_cast##f##_si##B(src), k, P##_cast##f##_si##B(a))); } \
  inline FV P##_maskz_compress_##f(M k, FV a) { return P##_castsi##B##_##f(P##_maskz_compress_##e(k, P##_cast##f##_si##B(a))); } \
  inline void P##_mask_compressstoreu_##f(void* d, M k, FV a) { P##_mask_compressstoreu_##e(d, k, P##_cast##f##_si##B(a)); } \
  inline FV P##_mask_expand_##f(FV src, M k, FV a) { return P##_castsi##B##_##f(P##_mask_expand_##e(P##_cast##f##_si##B(src), k, P##_cast##f##_si##B(a))); } \
  inline FV P##_maskz_expand_##f(M k, FV a) { return P##_castsi##B##_##f(P##_maskz_expand_##e(k, P##_cast##f##_si##B(a))); } \
  inline FV P##_mask_expandloadu_##f(FV src, M k, const void* d) { return P##_castsi##B##_##f(P##_mask_expandloadu_##e(P##_cast##f##_si##B(src), k, d)); } \
  inline FV P##_maskz_expandloadu_##f(M k, const void* d) { return P##_castsi##B##_##f(P##_maskz_expandloadu_##e(k, d)); }
__FTLG_FCX(_mm, __m128, 128, __mmask8, ps, epi32) __FTLG_FCX(_mm, __m128d, 128, __mmask8, pd, epi64)
__FTLG_FCX(_mm256, __m256, 256, __mmask8, ps, epi32) __FTLG_FCX(_mm256, __m256d, 256, __mmask8, pd, epi64)
__FTLG_FCX(_mm512, __m512, 512, __mmask16, ps, epi32) __FTLG_FCX(_mm512, __m512d, 512, __mmask8, pd, epi64)
inline unsigned _mm_getcsr() { unsigned x; __asm__ volatile("stmxcsr %0" : "=m"(x)); return x; }
inline void _mm_setcsr(unsigned x) { __asm__ volatile("ldmxcsr %0" : : "m"(x)); }
inline void _fxsave(void* p) { __asm__ volatile("fxsave (%0)" : : "r"(p) : "memory"); }
inline void _fxrstor(void* p) { __asm__ volatile("fxrstor (%0)" : : "r"(p) : "memory"); }
inline void _fxsave64(void* p) { __asm__ volatile("fxsave64 (%0)" : : "r"(p) : "memory"); }
inline void _fxrstor64(void* p) { __asm__ volatile("fxrstor64 (%0)" : : "r"(p) : "memory"); }
#define __FTLG_XSAVE(name, insn) inline void name(void* p, unsigned long long m) { __asm__ volatile(insn " (%0)" : : "r"(p), "a"((unsigned)m), "d"((unsigned)(m >> 32)) : "memory"); }
__FTLG_XSAVE(_xsave, "xsave") __FTLG_XSAVE(_xrstor, "xrstor") __FTLG_XSAVE(_xsave64, "xsave64") __FTLG_XSAVE(_xrstor64, "xrstor64")
__FTLG_XSAVE(_xsaveopt, "xsaveopt") __FTLG_XSAVE(_xsaveopt64, "xsaveopt64") __FTLG_XSAVE(_xsavec, "xsavec") __FTLG_XSAVE(_xsavec64, "xsavec64")
__FTLG_XSAVE(_xsaves, "xsaves") __FTLG_XSAVE(_xsaves64, "xsaves64") __FTLG_XSAVE(_xrstors, "xrstors") __FTLG_XSAVE(_xrstors64, "xrstors64")
inline unsigned long long _xgetbv(unsigned i) { unsigned a, d; __asm__ volatile("xgetbv" : "=a"(a), "=d"(d) : "c"(i)); return (unsigned long long)d << 32 | a; }
inline void _xsetbv(unsigned i, unsigned long long v) { __asm__ volatile("xsetbv" : : "c"(i), "a"((unsigned)v), "d"((unsigned)(v >> 32))); }
inline unsigned long long __readeflags() { unsigned long long f; __asm__ volatile("pushfq\n popq %0" : "=r"(f)); return f; }
inline void __writeeflags(unsigned long long f) { __asm__ volatile("pushq %0\n popfq" : : "r"(f) : "cc"); }
#define __FTLG_FSGS(f, s, T)                                                                                  \
  inline T _read##f##base_##s() { T x; __asm__ volatile("rd" #f "base %0" : "=r"(x)); return x; }            \
  inline void _write##f##base_##s(T x) { __asm__ volatile("wr" #f "base %0" : : "r"(x)); }
__FTLG_FSGS(fs, u64, unsigned long long) __FTLG_FSGS(gs, u64, unsigned long long) __FTLG_FSGS(fs, u32, unsigned) __FTLG_FSGS(gs, u32, unsigned)
inline unsigned _rdpid_u32() { unsigned long long x; __asm__ volatile("rdpid %0" : "=r"(x)); return (unsigned)x; }
inline void _cldemote(void* p) { __asm__ volatile("cldemote (%0)" : : "r"(p)); }
inline void _serialize() { __asm__ volatile("serialize" : : : "memory"); }
inline void _xsusldtrk() { __asm__ volatile("xsusldtrk"); }
inline void _xresldtrk() { __asm__ volatile("xresldtrk"); }
inline unsigned _rdpkru_u32() { unsigned a, d; __asm__ volatile("rdpkru" : "=a"(a), "=d"(d) : "c"(0)); return a; }
inline void _wrpkru(unsigned k) { __asm__ volatile("wrpkru" : : "a"(k), "c"(0), "d"(0)); }
inline unsigned char _tpause(unsigned ctrl, unsigned long long t) { unsigned char r; __asm__ volatile("tpause %1" : "=@ccc"(r) : "r"(ctrl), "a"((unsigned)t), "d"((unsigned)(t >> 32))); return r; }
inline unsigned char _umwait(unsigned ctrl, unsigned long long t) { unsigned char r; __asm__ volatile("umwait %1" : "=@ccc"(r) : "r"(ctrl), "a"((unsigned)t), "d"((unsigned)(t >> 32))); return r; }
inline void _umonitor(void* p) { __asm__ volatile("umonitor %0" : : "r"(p)); }
inline void _directstoreu_u32(void* p, unsigned v) { __asm__ volatile("movdiri %1, (%0)" : : "r"(p), "r"(v) : "memory"); }
inline void _directstoreu_u64(void* p, unsigned long long v) { __asm__ volatile("movdiri %1, (%0)" : : "r"(p), "r"(v) : "memory"); }
inline void _movdir64b(void* d, const void* s) { __asm__ volatile("movdir64b (%1), %0" : : "r"(d), "r"(s) : "memory"); }
inline int _enqcmd(void* d, const void* s) { unsigned char z; __asm__ volatile("enqcmd (%2), %1" : "=@ccz"(z) : "r"(d), "r"(s) : "memory"); return z; }
inline int _enqcmds(void* d, const void* s) { unsigned char z; __asm__ volatile("enqcmds (%2), %1" : "=@ccz"(z) : "r"(d), "r"(s) : "memory"); return z; }
inline unsigned long long _get_ssp() { unsigned long long x; __asm__ volatile("xorl %k0, %k0\n rdsspq %0" : "=r"(x) : : "cc"); return x; }
inline unsigned long long __builtin_ia32_rdsspq() { return _get_ssp(); }
inline void _inc_ssp(unsigned n) { unsigned long long x = n; __asm__ volatile("incsspq %0" : : "r"(x)); }
inline void _saveprevssp() { __asm__ volatile("saveprevssp"); }
inline void _rstorssp(void* p) { __asm__ volatile("rstorssp (%0)" : : "r"(p)); }
inline void _wrssd(unsigned v, void* p) { __asm__ volatile("wrssd %0, (%1)" : : "r"(v), "r"(p) : "memory"); }
inline void _wrssq(unsigned long long v, void* p) { __asm__ volatile("wrssq %0, (%1)" : : "r"(v), "r"(p) : "memory"); }
inline void _wrussd(unsigned v, void* p) { __asm__ volatile("wrussd %0, (%1)" : : "r"(v), "r"(p) : "memory"); }
inline void _wrussq(unsigned long long v, void* p) { __asm__ volatile("wrussq %0, (%1)" : : "r"(v), "r"(p) : "memory"); }
inline void _setssbsy() { __asm__ volatile("setssbsy"); }
inline void _clrssbsy(void* p) { __asm__ volatile("clrssbsy (%0)" : : "r"(p)); }
inline void _clui() { __asm__ volatile("clui"); }
inline void _stui() { __asm__ volatile("stui"); }
inline unsigned char _testui() { unsigned char r; __asm__ volatile("testui" : "=@ccc"(r)); return r; }
inline void _senduipi(unsigned long long x) { __asm__ volatile("senduipi %0" : : "r"(x)); }
inline void _wbnoinvd() { __asm__ volatile("wbnoinvd"); }
inline unsigned _pconfig_u32(unsigned leaf, unsigned long* d) { unsigned a; __asm__ volatile("pconfig" : "=a"(a), "+b"(d[0]), "+c"(d[1]), "+d"(d[2]) : "a"(leaf) : "cc", "memory"); return a; }
inline void _m_prefetchit0(void* p) { __asm__ volatile("prefetchit0 (%0)" : : "r"(p)); }
inline void _m_prefetchit1(void* p) { __asm__ volatile("prefetchit1 (%0)" : : "r"(p)); }
#define __FTLG_RAO(op, w, T, l) inline void _a##op##_i##w(T* p, T v) { __asm__ volatile("a" #op #l " %1, (%0)" : : "r"(p), "r"(v) : "memory"); }
__FTLG_RAO(add, 32, int, l) __FTLG_RAO(and, 32, int, l) __FTLG_RAO(or, 32, int, l) __FTLG_RAO(xor, 32, int, l) __FTLG_RAO(add, 64, long long, q)
__FTLG_RAO(and, 64, long long, q) __FTLG_RAO(or, 64, long long, q) __FTLG_RAO(xor, 64, long long, q)
inline void* _mm_malloc(unsigned long n, unsigned long align) { return aligned_alloc(align, n); }
inline void _mm_free(void* p) { free(p); }
inline unsigned __builtin_ia32_crc32qi(unsigned c, unsigned char v) { return _mm_crc32_u8(c, v); }
inline unsigned __builtin_ia32_crc32hi(unsigned c, unsigned short v) { return _mm_crc32_u16(c, v); }
inline unsigned __builtin_ia32_crc32si(unsigned c, unsigned v) { return _mm_crc32_u32(c, v); }
inline unsigned long long __builtin_ia32_crc32di(unsigned long long c, unsigned long long v) { return _mm_crc32_u64(c, v); }
typedef struct __m64 { long long __ftl_m; } __m64;
inline __m128 _mm_loadh_pi(__m128 a, const __m64* p) { __m128d h = __ftl_sd(__ftl_loadd(p)), r; __builtin_ftl_vop(0x14, &r, &a, &h); return _mm_castpd_ps(r); }
inline __m128 _mm_loadl_pi(__m128 a, const __m64* p) { __m128d l = __ftl_sd(__ftl_loadd(p)), r; __builtin_ftl_vop(0xC6 | __FTL_EIMM(2), &r, &l, &a); return _mm_castpd_ps(r); }
inline void _mm_storeh_pi(__m64* p, __m128 a) { __m128 h; __builtin_ftl_vop(0x15, &h, &a, &a); __builtin_memcpy(p, &h, 8); }
inline void _mm_storel_pi(__m64* p, __m128 a) { __builtin_memcpy(p, &a, 8); }
int __builtin_ftl_avx2(void);
#define __FTLG_VG(enc, i) case i: __builtin_ftl_vmaskload((enc) | __FTL_EIMM(i), &b, base, &mask); break;
#define __FTL_GATHER(pre, w, sfx, R, ET, n, V, IT, enc)                                                        \
  inline R pre##mask_##w##gather_##sfx(R src, const void* base, V idx, R mask, int scale) {                    \
    if (__builtin_ftl_avx2()) {                                                                                \
      struct { R d; V x; } b = {src, idx};                                                                     \
      switch (scale) { __FTLG_VG(enc, 1) __FTLG_VG(enc, 2) __FTLG_VG(enc, 4) default: __FTLG_VG(enc, 8) }      \
      return b.d;                                                                                              \
    }                                                                                                          \
    IT k[sizeof(V) / sizeof(IT)]; ET e[sizeof(R) / sizeof(ET)] = {0}, s[sizeof(R) / sizeof(ET)]; R r;          \
    signed char m[sizeof(R)];                                                                                  \
    __builtin_memcpy(k, &idx, sizeof(V)); __builtin_memcpy(s, &src, sizeof(R)); __builtin_memcpy(m, &mask, sizeof(R)); \
    for (int i = 0; i < n; i++) { if (m[i * sizeof(ET) + sizeof(ET) - 1] < 0) __builtin_memcpy(&e[i], (const char*)base + (long long)k[i] * scale, sizeof(ET)); else e[i] = s[i]; } \
    __builtin_memcpy(&r, e, sizeof(R)); return r;                                                              \
  }                                                                                                            \
  inline R pre##w##gather_##sfx(const void* base, V idx, int scale) {                                          \
    R z, o; __builtin_ftl_vsplat(8 | sizeof(R) * 8, &z, 0); __builtin_ftl_vsplat(8 | sizeof(R) * 8, &o, -1);       \
    return pre##mask_##w##gather_##sfx(z, base, idx, o, scale);                                                \
  }
#define __FTLG_GG(enc, i) case i: __builtin_ftl_vmload((enc) | __FTL_EIMM(i), &b, base, k); break;
#define __FTLG_GT(enc, i) case i: __builtin_ftl_vmstore((enc) | __FTL_EIMM(i), base, k, &b); break;
#define __FTL_KGATHER(name, R, V, enc)                                                                           \
  inline R name(R src, unsigned long long k, V idx, const void* base, int scale) {                             \
    struct { R d; V x; } b = {src, idx};                                                                     \
    switch (scale) { __FTLG_GG(enc, 1) __FTLG_GG(enc, 2) __FTLG_GG(enc, 4) default: __FTLG_GG(enc, 8) }  \
    return b.d;                                                                                                \
  }
#define __FTL_ZGATHER(w, sfx, R, V, enc, z) __FTL_KGATHER(_mm512_mask_##w##gather_##sfx, R, V, __FTL_Z | (enc)) \
  inline R _mm512_##w##gather_##sfx(V idx, const void* base, int scale) { return _mm512_mask_##w##gather_##sfx(z(), ~0ull, idx, base, scale); }
#define __FTL_ZSCATTER(pre, w, sfx, R, V, enc)                                                                   \
  inline void pre##mask_##w##scatter_##sfx(void* base, unsigned long long k, V idx, R v, int scale) {          \
    struct { R d; V x; } b = {v, idx};                                                                       \
    switch (scale) { __FTLG_GT(enc, 1) __FTLG_GT(enc, 2) __FTLG_GT(enc, 4) default: __FTLG_GT(enc, 8) }         \
  }                                                                                                            \
  inline void pre##w##scatter_##sfx(void* base, V idx, R v, int scale) { pre##mask_##w##scatter_##sfx(base, ~0ull, idx, v, scale); }
__FTL_GATHER(_mm_, i32, epi32, __m128i, int, 4, __m128i, int, __FTL_E38(0x90)) __FTL_GATHER(_mm256_, i32, epi32, __m256i, int, 8, __m256i, int, __FTL_E38(0x90) | __FTL_L)
__FTL_GATHER(_mm_, i64, epi32, __m128i, int, 2, __m128i, long long, __FTL_E38(0x91)) __FTL_GATHER(_mm256_, i64, epi32, __m128i, int, 4, __m256i, long long, __FTL_E38(0x91) | __FTL_L)
__FTL_GATHER(_mm_, i32, ps, __m128, float, 4, __m128i, int, __FTL_E38(0x92)) __FTL_GATHER(_mm256_, i32, ps, __m256, float, 8, __m256i, int, __FTL_E38(0x92) | __FTL_L)
__FTL_GATHER(_mm_, i64, ps, __m128, float, 2, __m128i, long long, __FTL_E38(0x93)) __FTL_GATHER(_mm256_, i64, ps, __m128, float, 4, __m256i, long long, __FTL_E38(0x93) | __FTL_L)
__FTL_GATHER(_mm_, i32, epi64, __m128i, long long, 2, __m128i, int, __FTL_E38(0x90) | __FTL_W) __FTL_GATHER(_mm256_, i32, epi64, __m256i, long long, 4, __m128i, int, __FTL_E38(0x90) | __FTL_W | __FTL_L)
__FTL_GATHER(_mm_, i64, epi64, __m128i, long long, 2, __m128i, long long, __FTL_E38(0x91) | __FTL_W) __FTL_GATHER(_mm256_, i64, epi64, __m256i, long long, 4, __m256i, long long, __FTL_E38(0x91) | __FTL_W | __FTL_L)
__FTL_GATHER(_mm_, i32, pd, __m128d, double, 2, __m128i, int, __FTL_E38(0x92) | __FTL_W) __FTL_GATHER(_mm256_, i32, pd, __m256d, double, 4, __m128i, int, __FTL_E38(0x92) | __FTL_W | __FTL_L)
__FTL_GATHER(_mm_, i64, pd, __m128d, double, 2, __m128i, long long, __FTL_E38(0x93) | __FTL_W) __FTL_GATHER(_mm256_, i64, pd, __m256d, double, 4, __m256i, long long, __FTL_E38(0x93) | __FTL_W | __FTL_L)
__FTL_ZGATHER(i32, epi32, __m512i, __m512i, __FTL_E38(0x90), _mm512_setzero_si512) __FTL_ZGATHER(i64, epi32, __m256i, __m512i, __FTL_E38(0x91), _mm256_setzero_si256)
__FTL_ZGATHER(i32, ps, __m512, __m512i, __FTL_E38(0x92), _mm512_setzero_ps) __FTL_ZGATHER(i64, ps, __m256, __m512i, __FTL_E38(0x93), _mm256_setzero_ps)
__FTL_ZGATHER(i32, epi64, __m512i, __m256i, __FTL_E38(0x90) | __FTL_W, _mm512_setzero_si512) __FTL_ZGATHER(i64, epi64, __m512i, __m512i, __FTL_E38(0x91) | __FTL_W, _mm512_setzero_si512)
__FTL_ZGATHER(i32, pd, __m512d, __m256i, __FTL_E38(0x92) | __FTL_W, _mm512_setzero_pd) __FTL_ZGATHER(i64, pd, __m512d, __m512i, __FTL_E38(0x93) | __FTL_W, _mm512_setzero_pd)
__FTL_ZSCATTER(_mm512_, i32, epi32, __m512i, __m512i, __FTL_Z | __FTL_E38(0xA0)) __FTL_ZSCATTER(_mm512_, i64, epi32, __m256i, __m512i, __FTL_Z | __FTL_E38(0xA1))
__FTL_ZSCATTER(_mm512_, i32, ps, __m512, __m512i, __FTL_Z | __FTL_E38(0xA2)) __FTL_ZSCATTER(_mm512_, i64, ps, __m256, __m512i, __FTL_Z | __FTL_E38(0xA3))
__FTL_ZSCATTER(_mm512_, i32, epi64, __m512i, __m256i, __FTL_Z | __FTL_E38(0xA0) | __FTL_W) __FTL_ZSCATTER(_mm512_, i64, epi64, __m512i, __m512i, __FTL_Z | __FTL_E38(0xA1) | __FTL_W)
__FTL_ZSCATTER(_mm512_, i32, pd, __m512d, __m256i, __FTL_Z | __FTL_E38(0xA2) | __FTL_W) __FTL_ZSCATTER(_mm512_, i64, pd, __m512d, __m512i, __FTL_Z | __FTL_E38(0xA3) | __FTL_W)
#define __FTL_VLG(w, sfx, R1, V1, R2, V2, enc)                                                                    \
  __FTL_KGATHER(_mm_mmask_##w##gather_##sfx, R1, V1, __FTL_EV | (enc)) __FTL_KGATHER(_mm256_mmask_##w##gather_##sfx, R2, V2, __FTL_EV | __FTL_L | (enc)) \
  __FTL_ZSCATTER(_mm_, w, sfx, R1, V1, __FTL_EV | ((enc) + 0x10)) __FTL_ZSCATTER(_mm256_, w, sfx, R2, V2, __FTL_EV | __FTL_L | ((enc) + 0x10))
__FTL_VLG(i32, epi32, __m128i, __m128i, __m256i, __m256i, __FTL_E38(0x90)) __FTL_VLG(i64, epi32, __m128i, __m128i, __m128i, __m256i, __FTL_E38(0x91))
__FTL_VLG(i32, ps, __m128, __m128i, __m256, __m256i, __FTL_E38(0x92)) __FTL_VLG(i64, ps, __m128, __m128i, __m128, __m256i, __FTL_E38(0x93))
__FTL_VLG(i32, epi64, __m128i, __m128i, __m256i, __m128i, __FTL_E38(0x90) | __FTL_W) __FTL_VLG(i64, epi64, __m128i, __m128i, __m256i, __m256i, __FTL_E38(0x91) | __FTL_W)
__FTL_VLG(i32, pd, __m128d, __m128i, __m256d, __m128i, __FTL_E38(0x92) | __FTL_W) __FTL_VLG(i64, pd, __m128d, __m128i, __m256d, __m256i, __FTL_E38(0x93) | __FTL_W)
#define __FTL_STR(op, n, cc) (__FTL_E3A(op) | __FTL_EIMM((n)) | (1L << 50) | ((long)(cc) << 51))
#define __ftl_pcmpistr_(op, cc, __ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m128i __ftl_a_ = (__ftl_a_arg); __m128i __ftl_b_ = (__ftl_b_arg); (int)__builtin_ftl_vstr(__FTL_STR(op, (__ftl_N), cc), 0, &__ftl_a_, &__ftl_b_, 0, 0); })
#define __ftl_pcmpestr_(op, cc, __ftl_N, __ftl_a_arg, __ftl_la, __ftl_b_arg, __ftl_lb) ({ __m128i __ftl_a_ = (__ftl_a_arg); __m128i __ftl_b_ = (__ftl_b_arg); (int)__builtin_ftl_vstr(__FTL_STR(op, (__ftl_N), cc), 0, &__ftl_a_, &__ftl_b_, (int)(__ftl_la), (int)(__ftl_lb)); })
#define __ftl_pcmpistri(__ftl_N, __ftl_a_arg, __ftl_b_arg) __ftl_pcmpistr_(0x63, 0, __ftl_N, __ftl_a_arg, __ftl_b_arg)
#define __ftl_pcmpistrm(__ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __m128i __ftl_a_ = (__ftl_a_arg); __m128i __ftl_b_ = (__ftl_b_arg); __m128i r; __builtin_ftl_vstr(__FTL_STR(0x62, (__ftl_N), 0), &r, &__ftl_a_, &__ftl_b_, 0, 0); r; })
#define __ftl_pcmpistra(__ftl_N, __ftl_a_arg, __ftl_b_arg) __ftl_pcmpistr_(0x63, 8, __ftl_N, __ftl_a_arg, __ftl_b_arg)
#define __ftl_pcmpistrc(__ftl_N, __ftl_a_arg, __ftl_b_arg) __ftl_pcmpistr_(0x63, 3, __ftl_N, __ftl_a_arg, __ftl_b_arg)
#define __ftl_pcmpistro(__ftl_N, __ftl_a_arg, __ftl_b_arg) __ftl_pcmpistr_(0x63, 1, __ftl_N, __ftl_a_arg, __ftl_b_arg)
#define __ftl_pcmpistrs(__ftl_N, __ftl_a_arg, __ftl_b_arg) __ftl_pcmpistr_(0x63, 9, __ftl_N, __ftl_a_arg, __ftl_b_arg)
#define __ftl_pcmpistrz(__ftl_N, __ftl_a_arg, __ftl_b_arg) __ftl_pcmpistr_(0x63, 5, __ftl_N, __ftl_a_arg, __ftl_b_arg)
#define __ftl_pcmpestri(__ftl_N, __ftl_a_arg, __ftl_la, __ftl_b_arg, __ftl_lb) __ftl_pcmpestr_(0x61, 0, __ftl_N, __ftl_a_arg, __ftl_la, __ftl_b_arg, __ftl_lb)
#define __ftl_pcmpestrm(__ftl_N, __ftl_a_arg, __ftl_la, __ftl_b_arg, __ftl_lb) ({ __m128i __ftl_a_ = (__ftl_a_arg); __m128i __ftl_b_ = (__ftl_b_arg); __m128i r; __builtin_ftl_vstr(__FTL_STR(0x60, (__ftl_N), 0), &r, &__ftl_a_, &__ftl_b_, (int)(__ftl_la), (int)(__ftl_lb)); r; })
#define __ftl_pcmpestra(__ftl_N, __ftl_a_arg, __ftl_la, __ftl_b_arg, __ftl_lb) __ftl_pcmpestr_(0x61, 8, __ftl_N, __ftl_a_arg, __ftl_la, __ftl_b_arg, __ftl_lb)
#define __ftl_pcmpestrc(__ftl_N, __ftl_a_arg, __ftl_la, __ftl_b_arg, __ftl_lb) __ftl_pcmpestr_(0x61, 3, __ftl_N, __ftl_a_arg, __ftl_la, __ftl_b_arg, __ftl_lb)
#define __ftl_pcmpestro(__ftl_N, __ftl_a_arg, __ftl_la, __ftl_b_arg, __ftl_lb) __ftl_pcmpestr_(0x61, 1, __ftl_N, __ftl_a_arg, __ftl_la, __ftl_b_arg, __ftl_lb)
#define __ftl_pcmpestrs(__ftl_N, __ftl_a_arg, __ftl_la, __ftl_b_arg, __ftl_lb) __ftl_pcmpestr_(0x61, 9, __ftl_N, __ftl_a_arg, __ftl_la, __ftl_b_arg, __ftl_lb)
#define __ftl_pcmpestrz(__ftl_N, __ftl_a_arg, __ftl_la, __ftl_b_arg, __ftl_lb) __ftl_pcmpestr_(0x61, 5, __ftl_N, __ftl_a_arg, __ftl_la, __ftl_b_arg, __ftl_lb)
inline __m512i _mm512_maskz_load_epi32(__mmask16 k, const void* p) { return _mm512_maskz_loadu_epi32(k, p); }
inline __m512i _mm512_mask_load_epi32(__m512i s, __mmask16 k, const void* p) { return _mm512_mask_loadu_epi32(s, k, p); }
inline void _mm512_mask_store_epi32(void* p, __mmask16 k, __m512i a) { _mm512_mask_storeu_epi32(p, k, a); }
inline __m512i _mm512_maskz_load_epi64(__mmask8 k, const void* p) { return _mm512_maskz_loadu_epi64(k, p); }
inline __m512i _mm512_mask_load_epi64(__m512i s, __mmask8 k, const void* p) { return _mm512_mask_loadu_epi64(s, k, p); }
inline void _mm512_mask_store_epi64(void* p, __mmask8 k, __m512i a) { _mm512_mask_storeu_epi64(p, k, a); }
#define __FTL_MRED(op, T, id)                                                                                  \
  inline T _mm512_mask_reduce_##op(__mmask16 k, __m512i a) { return _mm512_reduce_##op(_mm512_mask_mov_epi32(_mm512_set1_epi32((int)(id)), k, a)); }
__FTL_MRED(mul_epi32, int, 1) __FTL_MRED(and_epi32, int, -1) __FTL_MRED(or_epi32, int, 0) __FTL_MRED(min_epi32, int, 0x7fffffff)
__FTL_MRED(max_epi32, int, 0x80000000u) __FTL_MRED(min_epu32, unsigned, 0xffffffffu) __FTL_MRED(max_epu32, unsigned, 0)
#undef __FTL_MRED
inline __m512i _mm512_mask2_permutex2var_epi32(__m512i a, __m512i idx, __mmask16 k, __m512i b) { return _mm512_mask_mov_epi32(idx, k, _mm512_permutex2var_epi32(a, idx, b)); }
inline __m256i _mm256_shuffle_i32x4(__m256i a, __m256i b, int m) { __m256i r; __builtin_memcpy(&r, (char*)&a + 16 * (m & 1), 16); __builtin_memcpy((char*)&r + 16, (char*)&b + 16 * (m >> 1 & 1), 16); return r; }
inline __m256i _mm256_shuffle_i64x2(__m256i a, __m256i b, int m) { return _mm256_shuffle_i32x4(a, b, m); }
inline __m256 _mm256_shuffle_f32x4(__m256 a, __m256 b, int m) { return _mm256_castsi256_ps(_mm256_shuffle_i32x4(_mm256_castps_si256(a), _mm256_castps_si256(b), m)); }
inline __m256d _mm256_shuffle_f64x2(__m256d a, __m256d b, int m) { return _mm256_castsi256_pd(_mm256_shuffle_i32x4(_mm256_castpd_si256(a), _mm256_castpd_si256(b), m)); }
__FTLG_MLD(_mm256, __m256i, 32, __mmask8) __FTLG_MLD(_mm, __m128i, 32, __mmask8)
inline __m128 _mm_mask_mov_ps(__m128 s, __mmask8 k, __m128 a) { return _mm_castsi128_ps(_mm_mask_mov_epi32(_mm_castps_si128(s), k, _mm_castps_si128(a))); }
inline __m128 _mm_maskz_mov_ps(__mmask8 k, __m128 a) { return _mm_castsi128_ps(_mm_maskz_mov_epi32(k, _mm_castps_si128(a))); }
inline __m256 _mm256_mask_mov_ps(__m256 s, __mmask8 k, __m256 a) { return _mm256_castsi256_ps(_mm256_mask_mov_epi32(_mm256_castps_si256(s), k, _mm256_castps_si256(a))); }
inline __m256 _mm256_maskz_mov_ps(__mmask8 k, __m256 a) { return _mm256_castsi256_ps(_mm256_maskz_mov_epi32(k, _mm256_castps_si256(a))); }
inline __m256 _mm256_mask_fmadd_ps(__m256 a, __mmask8 k, __m256 b, __m256 c) { return _mm256_mask_mov_ps(a, k, _mm256_fmadd_ps(a, b, c)); }
#define __FTLG_VLZFMA(op, e) \
  inline __m256 _mm256_maskz_##op##_ps(__mmask8 k, __m256 a, __m256 b, __m256 c) { __m256 r; __builtin_ftl_vopk(__FTL_VL256 | __FTL_DS | __FTL_KM | __FTL_KZ | __FTL_E38(e), &r, &c, &a, &b, k, &r); return r; } \
  inline __m256d _mm256_maskz_##op##_pd(__mmask8 k, __m256d a, __m256d b, __m256d c) { __m256d r; __builtin_ftl_vopk(__FTL_VL256 | __FTL_DS | __FTL_KM | __FTL_KZ | __FTL_W | __FTL_E38(e), &r, &c, &a, &b, k, &r); return r; }
__FTLG_VLZFMA(fmadd, 0xB8) __FTLG_VLZFMA(fmsub, 0xBA) __FTLG_VLZFMA(fnmadd, 0xBC) __FTLG_VLZFMA(fnmsub, 0xBE)
inline __m256 _mm256_mask3_fmadd_ps(__m256 a, __m256 b, __m256 c, __mmask8 k) { return _mm256_mask_mov_ps(c, k, _mm256_fmadd_ps(a, b, c)); }
inline __m128i _mm_mask_mullo_epi32(__m128i s, __mmask8 k, __m128i a, __m128i b) { return _mm_mask_mov_epi32(s, k, _mm_mullo_epi32(a, b)); }
inline __m128i _mm_maskz_mullo_epi32(__mmask8 k, __m128i a, __m128i b) { return _mm_maskz_mov_epi32(k, _mm_mullo_epi32(a, b)); }
#define __FTLG_M64(name, T, n, expr) inline __m64 name(__m64 a, __m64 b) { T x[n], y[n], r[n]; __m64 m; __builtin_memcpy(x, &a, 8); __builtin_memcpy(y, &b, 8); for (int i = 0; i < n; i++) r[i] = (T)(expr); __builtin_memcpy(&m, r, 8); return m; }
#define __FTLG_M64S(name, T, n, expr) inline __m64 name(__m64 a, int c) { T x[n], r[n]; __m64 m; __builtin_memcpy(x, &a, 8); for (int i = 0; i < n; i++) r[i] = (T)(expr); __builtin_memcpy(&m, r, 8); return m; }
inline int __ftl_clamp(int v, int lo, int hi) { return v < lo ? lo : v > hi ? hi : v; }
__FTLG_M64(_mm_add_pi8, unsigned char, 8, x[i] + y[i]) __FTLG_M64(_mm_add_pi16, unsigned short, 4, x[i] + y[i])
__FTLG_M64(_mm_add_pi32, unsigned, 2, x[i] + y[i]) __FTLG_M64(_mm_sub_pi8, unsigned char, 8, x[i] - y[i])
__FTLG_M64(_mm_sub_pi16, unsigned short, 4, x[i] - y[i]) __FTLG_M64(_mm_sub_pi32, unsigned, 2, x[i] - y[i])
__FTLG_M64(_mm_adds_pi8, signed char, 8, __ftl_clamp(x[i] + y[i], -128, 127)) __FTLG_M64(_mm_adds_pi16, short, 4, __ftl_clamp(x[i] + y[i], -32768, 32767))
__FTLG_M64(_mm_adds_pu8, unsigned char, 8, __ftl_clamp(x[i] + y[i], 0, 255)) __FTLG_M64(_mm_adds_pu16, unsigned short, 4, __ftl_clamp(x[i] + y[i], 0, 65535))
__FTLG_M64(_mm_subs_pi8, signed char, 8, __ftl_clamp(x[i] - y[i], -128, 127)) __FTLG_M64(_mm_subs_pi16, short, 4, __ftl_clamp(x[i] - y[i], -32768, 32767))
__FTLG_M64(_mm_subs_pu8, unsigned char, 8, __ftl_clamp(x[i] - y[i], 0, 255)) __FTLG_M64(_mm_subs_pu16, unsigned short, 4, __ftl_clamp(x[i] - y[i], 0, 65535))
__FTLG_M64(_mm_mullo_pi16, short, 4, x[i] * y[i]) __FTLG_M64(_mm_mulhi_pi16, short, 4, (x[i] * y[i]) >> 16)
__FTLG_M64(_mm_avg_pu8, unsigned char, 8, (x[i] + y[i] + 1) >> 1) __FTLG_M64(_mm_avg_pu16, unsigned short, 4, (x[i] + y[i] + 1) >> 1)
__FTLG_M64(_mm_mulhi_pu16, unsigned short, 4, ((unsigned)x[i] * y[i]) >> 16) __FTLG_M64(_mm_max_pu8, unsigned char, 8, x[i] > y[i] ? x[i] : y[i])
__FTLG_M64(_mm_min_pu8, unsigned char, 8, x[i] < y[i] ? x[i] : y[i]) __FTLG_M64(_mm_max_pi16, short, 4, x[i] > y[i] ? x[i] : y[i])
__FTLG_M64(_mm_min_pi16, short, 4, x[i] < y[i] ? x[i] : y[i])
inline __m64 _mm_shuffle_pi16(__m64 a, int n) { unsigned short x[4], r[4]; __builtin_memcpy(x, &a, 8); for (int i = 0; i < 4; i++) r[i] = x[n >> (2 * i) & 3]; __m64 m; __builtin_memcpy(&m, r, 8); return m; }
inline int _mm_movemask_pi8(__m64 a) { unsigned char x[8]; __builtin_memcpy(x, &a, 8); int r = 0; for (int i = 0; i < 8; i++) r |= (x[i] >> 7) << i; return r; }
inline int _mm_extract_pi16(__m64 a, int n) { unsigned short x[4]; __builtin_memcpy(x, &a, 8); return x[n & 3]; }
inline __m64 _mm_insert_pi16(__m64 a, int v, int n) { unsigned short x[4]; __builtin_memcpy(x, &a, 8); x[n & 3] = (unsigned short)v; __builtin_memcpy(&a, x, 8); return a; }
inline __m64 _mm_sad_pu8(__m64 a, __m64 b) { unsigned char x[8], y[8]; __builtin_memcpy(x, &a, 8); __builtin_memcpy(y, &b, 8); long long s = 0; for (int i = 0; i < 8; i++) s += x[i] > y[i] ? x[i] - y[i] : y[i] - x[i]; __m64 m; __builtin_memcpy(&m, &s, 8); return m; }
__FTLG_M64(_mm_cmpeq_pi8, signed char, 8, -(x[i] == y[i])) __FTLG_M64(_mm_cmpeq_pi16, short, 4, -(x[i] == y[i]))
__FTLG_M64(_mm_cmpeq_pi32, int, 2, -(x[i] == y[i])) __FTLG_M64(_mm_cmpgt_pi8, signed char, 8, -(x[i] > y[i]))
__FTLG_M64(_mm_cmpgt_pi16, short, 4, -(x[i] > y[i])) __FTLG_M64(_mm_cmpgt_pi32, int, 2, -(x[i] > y[i]))
__FTLG_M64S(_mm_slli_pi16, unsigned short, 4, (unsigned)c > 15 ? 0 : x[i] << c) __FTLG_M64S(_mm_srli_pi16, unsigned short, 4, (unsigned)c > 15 ? 0 : x[i] >> c)
__FTLG_M64S(_mm_srai_pi16, short, 4, x[i] >> ((unsigned)c > 15 ? 15 : c)) __FTLG_M64S(_mm_slli_pi32, unsigned, 2, (unsigned)c > 31 ? 0 : x[i] << c)
__FTLG_M64S(_mm_srli_pi32, unsigned, 2, (unsigned)c > 31 ? 0 : x[i] >> c) __FTLG_M64S(_mm_srai_pi32, int, 2, x[i] >> ((unsigned)c > 31 ? 31 : c))
__FTLG_M64S(_mm_slli_si64, unsigned long long, 1, (unsigned)c > 63 ? 0 : x[i] << c)
__FTLG_M64S(_mm_srli_si64, unsigned long long, 1, (unsigned)c > 63 ? 0 : x[i] >> c)
inline __m64 _mm_madd_pi16(__m64 a, __m64 b) { short x[4], y[4]; int r[2]; __m64 m; __builtin_memcpy(x, &a, 8); __builtin_memcpy(y, &b, 8); for (int i = 0; i < 2; i++) r[i] = x[2 * i] * y[2 * i] + x[2 * i + 1] * y[2 * i + 1]; __builtin_memcpy(&m, r, 8); return m; }
inline __m64 _mm_and_si64(__m64 a, __m64 b) { a.__ftl_m &= b.__ftl_m; return a; }
inline __m64 _mm_add_si64(__m64 a, __m64 b) { a.__ftl_m = (long long)((unsigned long long)a.__ftl_m + (unsigned long long)b.__ftl_m); return a; }
inline __m64 _mm_sub_si64(__m64 a, __m64 b) { a.__ftl_m = (long long)((unsigned long long)a.__ftl_m - (unsigned long long)b.__ftl_m); return a; }
inline __m64 _mm_mul_su32(__m64 a, __m64 b) { a.__ftl_m = (long long)((unsigned long long)(unsigned)a.__ftl_m * (unsigned)b.__ftl_m); return a; }
inline __m64 _mm_andnot_si64(__m64 a, __m64 b) { a.__ftl_m = ~a.__ftl_m & b.__ftl_m; return a; }
inline __m64 _mm_or_si64(__m64 a, __m64 b) { a.__ftl_m |= b.__ftl_m; return a; }
inline __m64 _mm_xor_si64(__m64 a, __m64 b) { a.__ftl_m ^= b.__ftl_m; return a; }
inline __m64 _mm_packs_pi16(__m64 a, __m64 b) { short x[8]; signed char r[8]; __m64 m; __builtin_memcpy(x, &a, 8); __builtin_memcpy(x + 4, &b, 8); for (int i = 0; i < 8; i++) r[i] = (signed char)__ftl_clamp(x[i], -128, 127); __builtin_memcpy(&m, r, 8); return m; }
inline __m64 _mm_packs_pu16(__m64 a, __m64 b) { short x[8]; unsigned char r[8]; __m64 m; __builtin_memcpy(x, &a, 8); __builtin_memcpy(x + 4, &b, 8); for (int i = 0; i < 8; i++) r[i] = (unsigned char)__ftl_clamp(x[i], 0, 255); __builtin_memcpy(&m, r, 8); return m; }
inline __m64 _mm_packs_pi32(__m64 a, __m64 b) { int x[4]; short r[4]; __m64 m; __builtin_memcpy(x, &a, 8); __builtin_memcpy(x + 2, &b, 8); for (int i = 0; i < 4; i++) r[i] = (short)__ftl_clamp(x[i], -32768, 32767); __builtin_memcpy(&m, r, 8); return m; }
#define __FTL_M64UNPACK(sfx, T, n) \
  inline __m64 _mm_unpacklo_##sfx(__m64 a, __m64 b) { T x[n], y[n], r[n]; __m64 m; __builtin_memcpy(x, &a, 8); __builtin_memcpy(y, &b, 8); for (int i = 0; i < n / 2; i++) r[2 * i] = x[i], r[2 * i + 1] = y[i]; __builtin_memcpy(&m, r, 8); return m; } \
  inline __m64 _mm_unpackhi_##sfx(__m64 a, __m64 b) { T x[n], y[n], r[n]; __m64 m; __builtin_memcpy(x, &a, 8); __builtin_memcpy(y, &b, 8); for (int i = 0; i < n / 2; i++) r[2 * i] = x[n / 2 + i], r[2 * i + 1] = y[n / 2 + i]; __builtin_memcpy(&m, r, 8); return m; }
__FTL_M64UNPACK(pi8, unsigned char, 8) __FTL_M64UNPACK(pi16, unsigned short, 4) __FTL_M64UNPACK(pi32, unsigned, 2)
inline __m64 _mm_cvtsi64_m64(long long x) { __m64 m; m.__ftl_m = x; return m; }
inline __m64 _mm_set_pi64x(long long x) { return _mm_cvtsi64_m64(x); }
inline long long _mm_cvtm64_si64(__m64 a) { return a.__ftl_m; }
inline __m64 _mm_cvtsi32_si64(int x) { return _mm_cvtsi64_m64((unsigned)x); }
inline int _mm_cvtsi64_si32(__m64 a) { return (int)a.__ftl_m; }
inline __m64 _mm_setzero_si64() { return _mm_cvtsi64_m64(0); }
inline __m128i _mm_set_epi64(__m64 hi, __m64 lo) { return _mm_set_epi64x(hi.__ftl_m, lo.__ftl_m); }
inline __m64 _mm_setr_pi32(int a, int b) { return _mm_cvtsi64_m64((long long)((unsigned long long)(unsigned)b << 32 | (unsigned)a)); }
inline __m64 _mm_set_pi32(int b, int a) { return _mm_setr_pi32(a, b); }
inline __m64 _mm_set1_pi32(int a) { return _mm_setr_pi32(a, a); }
inline __m64 _mm_setr_pi16(short a, short b, short c, short d) { short r[4] = {a, b, c, d}; __m64 m; __builtin_memcpy(&m, r, 8); return m; }
inline __m64 _mm_set_pi16(short d, short c, short b, short a) { return _mm_setr_pi16(a, b, c, d); }
inline __m64 _mm_set1_pi16(short a) { return _mm_setr_pi16(a, a, a, a); }
inline __m64 _mm_setr_pi8(char a, char b, char c, char d, char e, char f, char g, char h) { char r[8] = {a, b, c, d, e, f, g, h}; __m64 m; __builtin_memcpy(&m, r, 8); return m; }
inline __m64 _mm_set_pi8(char h, char g, char f, char e, char d, char c, char b, char a) { return _mm_setr_pi8(a, b, c, d, e, f, g, h); }
inline __m64 _mm_set1_pi8(char a) { return _mm_setr_pi8(a, a, a, a, a, a, a, a); }
#define __FTLG_M64C(op, t) inline __m64 _mm_##op##_##t(__m64 a, __m64 c) { unsigned long long n = (unsigned long long)c.__ftl_m; return _mm_##op##i_##t(a, n > 64 ? 64 : (int)n); }
__FTLG_M64C(sll, pi16) __FTLG_M64C(sll, pi32) __FTLG_M64C(sll, si64) __FTLG_M64C(srl, pi16) __FTLG_M64C(srl, pi32)
__FTLG_M64C(srl, si64) __FTLG_M64C(sra, pi16) __FTLG_M64C(sra, pi32)
inline int _m_to_int(__m64 a) { return _mm_cvtsi64_si32(a); }
inline __m64 _mm_cvtps_pi32(__m128 a) { float f[4]; __builtin_memcpy(f, &a, 16); return _mm_setr_pi32(_mm_cvtss_si32(a), _mm_cvtss_si32(_mm_set_ss(f[1]))); }
inline __m64 _mm_cvttps_pi32(__m128 a) { float f[4]; __builtin_memcpy(f, &a, 16); return _mm_setr_pi32(_mm_cvttss_si32(a), _mm_cvttss_si32(_mm_set_ss(f[1]))); }
inline __m128 _mm_cvtpi32_ps(__m128 a, __m64 b) { float f[4]; int x[2]; __builtin_memcpy(f, &a, 16); __builtin_memcpy(x, &b, 8); f[0] = (float)x[0], f[1] = (float)x[1]; __builtin_memcpy(&a, f, 16); return a; }
inline __m128 _mm_cvtpi32x2_ps(__m64 a, __m64 b) { int x[4]; __builtin_memcpy(x, &a, 8); __builtin_memcpy(x + 2, &b, 8); return _mm_setr_ps((float)x[0], (float)x[1], (float)x[2], (float)x[3]); }
#define __FTLG_M64CVT(name, T) inline __m128 name(__m64 a) { T x[8 / sizeof(T)]; __builtin_memcpy(x, &a, 8); return _mm_setr_ps((float)x[0], (float)x[1], (float)x[2], (float)x[3]); }
__FTLG_M64CVT(_mm_cvtpi16_ps, short) __FTLG_M64CVT(_mm_cvtpu16_ps, unsigned short) __FTLG_M64CVT(_mm_cvtpi8_ps, signed char)
__FTLG_M64CVT(_mm_cvtpu8_ps, unsigned char)
inline __m64 _mm_cvtps_pi16(__m128 a) { float f[4]; __builtin_memcpy(f, &a, 16); return _mm_packs_pi32(_mm_cvtps_pi32(a), _mm_cvtps_pi32(_mm_setr_ps(f[2], f[3], 0, 0))); }
inline __m64 _mm_cvtps_pi8(__m128 a) { return _mm_packs_pi16(_mm_cvtps_pi16(a), _mm_setzero_si64()); }
inline __m64 _mm_cvt_ps2pi(__m128 a) { return _mm_cvtps_pi32(a); }
inline __m64 _mm_cvtt_ps2pi(__m128 a) { return _mm_cvttps_pi32(a); }
inline __m128 _mm_cvt_pi2ps(__m128 a, __m64 b) { return _mm_cvtpi32_ps(a, b); }
inline void _mm_empty() {}
inline __m64 _mm_movepi64_pi64(__m128i a) { return _mm_cvtsi64_m64(_mm_cvtsi128_si64(a)); }
inline __m128i _mm_movpi64_epi64(__m64 a) { return _mm_cvtsi64_si128(a.__ftl_m); }
#define __FTL_ER(r) ((long)(~(r) >> 2 & 1) << 47 | (long)((r) & 3 & -(~(r) >> 2 & 1)) << 48)
#define __ftl_vk1(__ftl_RT, __ftl_AT, __ftl_E, __ftl_a_arg) ({ __ftl_AT __ftl_a_ = (__ftl_a_arg); __ftl_RT r; __builtin_ftl_vopk(__FTL_EUN | (__ftl_E), &r, &__ftl_a_, &__ftl_a_, &__ftl_a_, 0, &r); r; })
#define __ftl_vk1r(__ftl_RT, __ftl_AT, __ftl_E, __ftl_a_arg) ({ __ftl_AT __ftl_a_ = (__ftl_a_arg); __ftl_RT r; __builtin_ftl_vopk(__FTL_REV | (__ftl_E), &r, &__ftl_a_, &__ftl_a_, &__ftl_a_, 0, &r); r; })
#define __ftl_vk2(__ftl_RT, __ftl_AT, __ftl_E, __ftl_a_arg, __ftl_b_arg) ({ __ftl_AT __ftl_a_ = (__ftl_a_arg); __ftl_AT __ftl_b_ = (__ftl_b_arg); __ftl_RT r; __builtin_ftl_vopk((__ftl_E), &r, &__ftl_a_, &__ftl_b_, &__ftl_b_, 0, &r); r; })
#define __ftl_vk3(__ftl_RT, __ftl_CT, __ftl_E, __ftl_a_arg, __ftl_b_arg, __ftl_c_arg) ({ __ftl_RT __ftl_a_ = (__ftl_a_arg); __ftl_RT __ftl_b_ = (__ftl_b_arg); __ftl_CT __ftl_c_ = (__ftl_c_arg); __ftl_RT r; __builtin_ftl_vopk(__FTL_DS | (__ftl_E), &r, &__ftl_a_, &__ftl_b_, &__ftl_c_, 0, &r); r; })
#define __ftl_vkm1(__ftl_AT, __ftl_E, __ftl_a_arg) ({ __ftl_AT __ftl_a_ = (__ftl_a_arg); __builtin_ftl_vopk(__FTL_KD | __FTL_EUN | (__ftl_E), 0, &__ftl_a_, &__ftl_a_, &__ftl_a_, 0, 0); })
typedef enum { _MM_MANT_NORM_1_2, _MM_MANT_NORM_p5_2, _MM_MANT_NORM_p5_1, _MM_MANT_NORM_p75_1p5 } _MM_MANTISSA_NORM_ENUM;
typedef enum { _MM_MANT_SIGN_src, _MM_MANT_SIGN_zero, _MM_MANT_SIGN_nan } _MM_MANTISSA_SIGN_ENUM;
inline __m512 _mm512_setr_ps(float e0, float e1, float e2, float e3, float e4, float e5, float e6, float e7, float e8, float e9, float e10, float e11, float e12, float e13, float e14, float e15) { float x[16] = {e0, e1, e2, e3, e4, e5, e6, e7, e8, e9, e10, e11, e12, e13, e14, e15}; __m512 r; __builtin_memcpy(&r, x, 64); return r; }
inline __m512 _mm512_set_ps(float e15, float e14, float e13, float e12, float e11, float e10, float e9, float e8, float e7, float e6, float e5, float e4, float e3, float e2, float e1, float e0) { return _mm512_setr_ps(e0, e1, e2, e3, e4, e5, e6, e7, e8, e9, e10, e11, e12, e13, e14, e15); }
inline __m512d _mm512_setr_pd(double e0, double e1, double e2, double e3, double e4, double e5, double e6, double e7) { double x[8] = {e0, e1, e2, e3, e4, e5, e6, e7}; __m512d r; __builtin_memcpy(&r, x, 64); return r; }
inline __m512d _mm512_set_pd(double e7, double e6, double e5, double e4, double e3, double e2, double e1, double e0) { return _mm512_setr_pd(e0, e1, e2, e3, e4, e5, e6, e7); }
inline __m512 _mm512_set4_ps(float d, float c, float b, float a) { return _mm512_setr_ps(a, b, c, d, a, b, c, d, a, b, c, d, a, b, c, d); }
inline __m512 _mm512_setr4_ps(float a, float b, float c, float d) { return _mm512_set4_ps(d, c, b, a); }
inline __m512d _mm512_set4_pd(double d, double c, double b, double a) { return _mm512_setr_pd(a, b, c, d, a, b, c, d); }
inline __m512d _mm512_setr4_pd(double a, double b, double c, double d) { return _mm512_set4_pd(d, c, b, a); }
#define __FTL_ZCVTF(name, rt, at, flags, enc)                                                                   \
  inline rt name(at a) { rt r; __builtin_ftl_vopk(__FTL_EV | __FTL_L512 | (flags) | __FTL_EUN | (enc), &r, &a, &a, &a, 0, &r); return r; }
__FTL_ZCVTF(_mm512_cvtps_epi64, __m512i, __m256, __FTL_D512 | __FTL_X256, 0x7B) __FTL_ZCVTF(_mm512_cvtps_epu64, __m512i, __m256, __FTL_D512 | __FTL_X256, 0x79)
__FTL_ZCVTF(_mm512_cvttps_epi64, __m512i, __m256, __FTL_D512 | __FTL_X256, 0x7A)
__FTL_ZCVTF(_mm512_cvttps_epu64, __m512i, __m256, __FTL_D512 | __FTL_X256, 0x78)
__FTL_ZCVTF(_mm512_cvtph_ps, __m512, __m256i, __FTL_D512 | __FTL_X256, __FTL_E38(0x13))
__FTLG_K2(_mm_scalef_ss, __m128, __FTL_EV | __FTL_E38(0x2D)) __FTLG_K2(_mm_scalef_sd, __m128d, __FTL_EV | __FTL_W | __FTL_E38(0x2D))
inline __mmask64 _mm512_bitshuffle_epi64_mask(__m512i b, __m512i c) { return (__mmask64)__builtin_ftl_vopk(__FTL_Z | __FTL_KD | __FTL_E38(0x8F), 0, &b, &c, &c, 0, 0); }
inline __mmask64 _mm512_mask_bitshuffle_epi64_mask(__mmask64 k, __m512i b, __m512i c) { return (__mmask64)__builtin_ftl_vopk(__FTL_Z | __FTL_KD | __FTL_KM | __FTL_E38(0x8F), 0, &b, &c, &c, k, 0); }
inline __mmask32 _mm256_bitshuffle_epi64_mask(__m256i b, __m256i c) { return (__mmask32)__builtin_ftl_vopk(__FTL_VL256 | __FTL_KD | __FTL_E38(0x8F), 0, &b, &c, &c, 0, 0); }
inline __mmask16 _mm_bitshuffle_epi64_mask(__m128i b, __m128i c) { return (__mmask16)__builtin_ftl_vopk(__FTL_EV | __FTL_KD | __FTL_E38(0x8F), 0, &b, &c, &c, 0, 0); }
typedef struct __m128bh { unsigned short __ftl_v[8]; } __m128bh;
typedef struct __m256bh { unsigned short __ftl_vy[16]; } __m256bh;
typedef struct __m512bh { unsigned short __ftl_vz[32]; } __m512bh;
inline __m512bh _mm512_cvtne2ps_pbh(__m512 a, __m512 b) { __m512bh r; __builtin_ftl_vopk(__FTL_Z | __FTL_F2 | __FTL_E38(0x72), &r, &a, &b, &b, 0, &r); return r; }
inline __m256bh _mm256_cvtne2ps_pbh(__m256 a, __m256 b) { __m256bh r; __builtin_ftl_vopk(__FTL_VL256 | __FTL_F2 | __FTL_E38(0x72), &r, &a, &b, &b, 0, &r); return r; }
inline __m128bh _mm_cvtne2ps_pbh(__m128 a, __m128 b) { __m128bh r; __builtin_ftl_vopk(__FTL_EV | __FTL_F2 | __FTL_E38(0x72), &r, &a, &b, &b, 0, &r); return r; }
__FTLG_K1(_mm512_cvtneps_pbh, __m256bh, __m512, __FTL_EV | __FTL_L512 | __FTL_X512 | __FTL_D256 | __FTL_EUN | __FTL_F3 | __FTL_E38(0x72))
__FTLG_K1(_mm256_cvtneps_pbh, __m128bh, __m256, __FTL_EV | __FTL_L | __FTL_X256 | __FTL_EUN | __FTL_F3 | __FTL_E38(0x72))
__FTLG_K1(_mm_cvtneps_pbh, __m128bh, __m128, __FTL_EV | __FTL_EUN | __FTL_F3 | __FTL_E38(0x72))
inline __m512 _mm512_dpbf16_ps(__m512 s, __m512bh a, __m512bh b) { __m512 r; __builtin_ftl_vopk(__FTL_Z | __FTL_DS | __FTL_F3 | __FTL_E38(0x52), &r, &s, &a, &b, 0, &r); return r; }
inline __m256 _mm256_dpbf16_ps(__m256 s, __m256bh a, __m256bh b) { __m256 r; __builtin_ftl_vopk(__FTL_VL256 | __FTL_DS | __FTL_F3 | __FTL_E38(0x52), &r, &s, &a, &b, 0, &r); return r; }
inline __m128 _mm_dpbf16_ps(__m128 s, __m128bh a, __m128bh b) { __m128 r; __builtin_ftl_vopk(__FTL_EV | __FTL_DS | __FTL_F3 | __FTL_E38(0x52), &r, &s, &a, &b, 0, &r); return r; }
inline __m512 _mm512_mask_dpbf16_ps(__m512 s, __mmask16 k, __m512bh a, __m512bh b) { __m512 r; __builtin_ftl_vopk(__FTL_Z | __FTL_DS | __FTL_KM | __FTL_F3 | __FTL_E38(0x52), &r, &s, &a, &b, k, &s); return r; }
inline __m512 _mm512_maskz_dpbf16_ps(__mmask16 k, __m512 s, __m512bh a, __m512bh b) { __m512 r; __builtin_ftl_vopk(__FTL_Z | __FTL_DS | __FTL_KM | __FTL_KZ | __FTL_F3 | __FTL_E38(0x52), &r, &s, &a, &b, k, &r); return r; }
inline __m512 _mm512_cvtpbh_ps(__m256bh a) { __m256i t; __builtin_memcpy(&t, &a, 32); return _mm512_castsi512_ps(_mm512_slli_epi32(_mm512_cvtepu16_epi32(t), 16)); }
inline __m256 _mm256_cvtpbh_ps(__m128bh a) { __m128i t; __builtin_memcpy(&t, &a, 16); return _mm256_castsi256_ps(_mm256_slli_epi32(_mm256_cvtepu16_epi32(t), 16)); }
inline __m128 _mm_cvtpbh_ps(__m128bh a) { __m128i t; __builtin_memcpy(&t, &a, 16); return _mm_castsi128_ps(_mm_slli_epi32(_mm_cvtepu16_epi32(t), 16)); }
inline __bf16 _mm_cvtness_sbh(float a) { __m128bh r = _mm_cvtneps_pbh(_mm_set_ss(a)); __bf16 h; __builtin_memcpy(&h, &r, 2); return h; }
inline float _mm_cvtsbh_ss(__bf16 a) { return a; }
#define __FTLG_ZFK2(f, V, M, op, enc)                                                                         \
  inline V _mm512_mask_##op##_##f(V s, M k, V a, V b) { V r; __builtin_ftl_vopk(__FTL_Z | __FTL_KM | (enc), &r, &a, &b, &b, k, &s); return r; } \
  inline V _mm512_maskz_##op##_##f(M k, V a, V b) { V r; __builtin_ftl_vopk(__FTL_Z | __FTL_KM | __FTL_KZ | (enc), &r, &a, &b, &b, k, &r); return r; }
#define __FTLG_ZFU(f, V, op, enc) inline V _mm512_##op##_##f(V a) { V r; __builtin_ftl_vopk(__FTL_Z | __FTL_EUN | (enc), &r, &a, &a, &a, 0, &r); return r; }
#define __FTLG_ZFK1(f, V, M, op, enc)                                                                         \
  inline V _mm512_mask_##op##_##f(V s, M k, V a) { V r; __builtin_ftl_vopk(__FTL_Z | __FTL_EUN | __FTL_KM | (enc), &r, &a, &a, &a, k, &s); return r; } \
  inline V _mm512_maskz_##op##_##f(M k, V a) { V r; __builtin_ftl_vopk(__FTL_Z | __FTL_EUN | __FTL_KM | __FTL_KZ | (enc), &r, &a, &a, &a, k, &r); return r; }
#define __FTLG_ZFMA(f, V, M, W, op, e)                                                                        \
  inline V _mm512_mask_##op##_##f(V a, M k, V b, V c) { V r; __builtin_ftl_vopk(__FTL_Z | __FTL_DS | __FTL_KM | (W) | __FTL_E38((e) - 0x20), &r, &a, &c, &b, k, &a); return r; } \
  inline V _mm512_mask3_##op##_##f(V a, V b, V c, M k) { V r; __builtin_ftl_vopk(__FTL_Z | __FTL_DS | __FTL_KM | (W) | __FTL_E38(e), &r, &c, &a, &b, k, &c); return r; } \
  inline V _mm512_maskz_##op##_##f(M k, V a, V b, V c) { V r; __builtin_ftl_vopk(__FTL_Z | __FTL_DS | __FTL_KM | __FTL_KZ | (W) | __FTL_E38(e), &r, &c, &a, &b, k, &r); return r; }
#define __FTLG_ZFMAP(f, V, M, W, op, e)                                                                       \
  inline V _mm512_##op##_##f(V a, V b, V c) { V r; __builtin_ftl_vopk(__FTL_Z | __FTL_DS | (W) | __FTL_E38(e), &r, &c, &a, &b, 0, &r); return r; } \
  __FTLG_ZFMA(f, V, M, W, op, e)
#define __FTLG_ZFC(f, V, M, NP, W, op, p)                                                                     \
  inline M _mm512_##op##_##f##_mask(V a, V b) { return (M)__builtin_ftl_vopk(__FTL_Z | __FTL_KD | __FTL_EIMM(p) | 0xC2 | (NP) | (W), 0, &a, &b, &b, 0, 0); } \
  inline M _mm512_mask_##op##_##f##_mask(M k, V a, V b) { return (M)__builtin_ftl_vopk(__FTL_Z | __FTL_KD | __FTL_KM | __FTL_EIMM(p) | 0xC2 | (NP) | (W), 0, &a, &b, &b, k, 0); }
#define __FTLG_ZF(f, V, T, M, n, NP, W, absmask)                                                              \
  __FTLG_ZFU(f, V, rcp14, (W) | __FTL_E38(0x4C)) __FTLG_ZFU(f, V, rsqrt14, (W) | __FTL_E38(0x4E))             \
  __FTLG_ZFK1(f, V, M, rcp14, (W) | __FTL_E38(0x4C)) __FTLG_ZFK1(f, V, M, rsqrt14, (W) | __FTL_E38(0x4E))     \
  __FTLG_ZFK1(f, V, M, getexp, (W) | __FTL_E38(0x42)) __FTLG_ZFK1(f, V, M, sqrt, (NP) | (W) | 0x51)            \
  __FTLG_ZFMAP(f, V, M, W, fmadd, 0xB8) __FTLG_ZFMAP(f, V, M, W, fmsub, 0xBA) __FTLG_ZFMAP(f, V, M, W, fnmadd, 0xBC) \
  __FTLG_ZFMAP(f, V, M, W, fnmsub, 0xBE) __FTLG_ZFMAP(f, V, M, W, fmaddsub, 0xB6) __FTLG_ZFMAP(f, V, M, W, fmsubadd, 0xB7) \
  __FTLG_ZFK2(f, V, M, add, (NP) | (W) | 0x58) __FTLG_ZFK2(f, V, M, sub, (NP) | (W) | 0x5C)                    \
  __FTLG_ZFK2(f, V, M, mul, (NP) | (W) | 0x59) __FTLG_ZFK2(f, V, M, div, (NP) | (W) | 0x5E)                    \
  __FTLG_ZFK2(f, V, M, min, (NP) | (W) | 0x5D) __FTLG_ZFK2(f, V, M, max, (NP) | (W) | 0x5F)                    \
  __FTLG_ZFK2(f, V, M, and, (NP) | (W) | 0x54) __FTLG_ZFK2(f, V, M, or, (NP) | (W) | 0x56)                     \
  __FTLG_ZFK2(f, V, M, xor, (NP) | (W) | 0x57) __FTLG_ZFK2(f, V, M, andnot, (NP) | (W) | 0x55)                 \
  __FTL_ZFB(_mm512_andnot_##f, V, (NP) | (W) | 0x55)                                                          \
  inline V _mm512_abs_##f(V a) { return _mm512_and_##f(a, absmask); }                                        \
  inline V _mm512_mask_abs_##f(V s, M k, V a) { return _mm512_mask_and_##f(s, k, a, absmask); }              \
  inline V _mm512_maskz_abs_##f(M k, V a) { return _mm512_maskz_and_##f(k, a, absmask); }                     \
  __FTLG_ZFK2(f, V, M, unpacklo, (NP) | (W) | 0x14) __FTLG_ZFK2(f, V, M, unpackhi, (NP) | (W) | 0x15)          \
  __FTL_ZFB(_mm512_unpacklo_##f, V, (NP) | (W) | 0x14) __FTL_ZFB(_mm512_unpackhi_##f, V, (NP) | (W) | 0x15)    \
  inline V _mm512_permutexvar_##f(__m512i idx, V a) { V r; __builtin_ftl_vopk(__FTL_Z | (W) | __FTL_E38(0x16), &r, &idx, &a, &a, 0, &r); return r; } \
  inline V _mm512_permutex2var_##f(V a, __m512i idx, V b) { V r; __builtin_ftl_vopk(__FTL_Z | __FTL_DS | (W) | __FTL_E38(0x7F), &r, &a, &idx, &b, 0, &r); return r; } \
  inline V _mm512_mask_mov_##f(V s, M k, V a) { V r; __builtin_ftl_vopk(__FTL_Z | __FTL_EUN | __FTL_KM | (NP) | (W) | 0x28, &r, &a, &a, &a, k, &s); return r; } \
  inline V _mm512_maskz_mov_##f(M k, V a) { V r; __builtin_ftl_vopk(__FTL_Z | __FTL_EUN | __FTL_KM | __FTL_KZ | (NP) | (W) | 0x28, &r, &a, &a, &a, k, &r); return r; } \
  inline V _mm512_mask_blend_##f(M k, V a, V b) { return _mm512_mask_mov_##f(a, k, b); }                     \
  __FTLG_ZFC(f, V, M, NP, W, cmpeq, 0) __FTLG_ZFC(f, V, M, NP, W, cmplt, 1) __FTLG_ZFC(f, V, M, NP, W, cmple, 2) \
  __FTLG_ZFC(f, V, M, NP, W, cmpunord, 3) __FTLG_ZFC(f, V, M, NP, W, cmpneq, 4) __FTLG_ZFC(f, V, M, NP, W, cmpnlt, 5) \
  __FTLG_ZFC(f, V, M, NP, W, cmpnle, 6) __FTLG_ZFC(f, V, M, NP, W, cmpord, 7)                                  \
  inline void _mm512_stream_##f(T* p, V a) { __builtin_ftl_vmstore(__FTL_Z | __FTL_KZ | (NP) | (W) | 0x2B, p, 0, &a); }
__FTLG_ZF(ps, __m512, float, __mmask16, 16, __FTL_NP, 0, _mm512_castsi512_ps(_mm512_set1_epi32(0x7fffffff)))
__FTLG_ZF(pd, __m512d, double, __mmask8, 8, 0, __FTL_W, _mm512_castsi512_pd(_mm512_set1_epi64(0x7fffffffffffffffLL)))
#define __FTLG_VLFU(P, V, L, op, enc)                                                                         \
  inline V P##_##op(V a) { V r; __builtin_ftl_vopk((L) | __FTL_EUN | (enc), &r, &a, &a, &a, 0, &r); return r; } \
  inline V P##_mask_##op(V s, __mmask8 k, V a) { V r; __builtin_ftl_vopk((L) | __FTL_EUN | __FTL_KM | (enc), &r, &a, &a, &a, k, &s); return r; } \
  inline V P##_maskz_##op(__mmask8 k, V a) { V r; __builtin_ftl_vopk((L) | __FTL_EUN | __FTL_KM | __FTL_KZ | (enc), &r, &a, &a, &a, k, &r); return r; }
#define __FTLG_VLF14(op, e)                                                                                   \
  __FTLG_VLFU(_mm256, __m256, __FTL_VL256, op##_ps, __FTL_E38(e)) __FTLG_VLFU(_mm, __m128, __FTL_EV, op##_ps, __FTL_E38(e)) \
  __FTLG_VLFU(_mm256, __m256d, __FTL_VL256, op##_pd, __FTL_W | __FTL_E38(e)) __FTLG_VLFU(_mm, __m128d, __FTL_EV, op##_pd, __FTL_W | __FTL_E38(e))
__FTLG_K2(_mm_rcp14_sd, __m128d, __FTL_EV | __FTL_W | __FTL_E38(0x4D))
__FTLG_K2(_mm_rsqrt14_sd, __m128d, __FTL_EV | __FTL_W | __FTL_E38(0x4F))
__FTLG_K2(_mm256_scalef_ps, __m256, __FTL_VL256 | __FTL_E38(0x2C))
__FTLG_K2(_mm256_scalef_pd, __m256d, __FTL_VL256 | __FTL_W | __FTL_E38(0x2C))
inline __m256d _mm256_permutexvar_pd(__m256i i, __m256d a) { __m256d r; __builtin_ftl_vopk(__FTL_VL256 | __FTL_W | __FTL_E38(0x16), &r, &i, &a, &a, 0, &r); return r; }
__FTLG_VLF14(rcp14, 0x4C) __FTLG_VLF14(rsqrt14, 0x4E)
#define __FTLG_ZRPS(op, v256, v128, last)                                                                     \
  inline float _mm512_reduce_##op##_ps(__m512 a) {                                                            \
    __m512i b = _mm512_castps_si512(a);                                                                       \
    __m256 t = v256(_mm256_castsi256_ps(_mm512_extracti64x4_epi64(b, 1)), _mm256_castsi256_ps(_mm512_castsi512_si256(b))); \
    __m128 u = v128(_mm256_extractf128_ps(t, 1), _mm256_castps256_ps128(t));                                  \
    u = v128(u, _mm_movehl_ps(u, u));                                                                         \
    last; }
#define __FTLG_ZRPD(op, v256, v128, last)                                                                     \
  inline double _mm512_reduce_##op##_pd(__m512d a) {                                                          \
    __m512i b = _mm512_castpd_si512(a);                                                                       \
    __m256d t = v256(_mm256_castsi256_pd(_mm512_extracti64x4_epi64(b, 1)), _mm256_castsi256_pd(_mm512_castsi512_si256(b))); \
    __m128d u = v128(_mm256_extractf128_pd(t, 1), _mm256_castpd256_pd128(t));                                 \
    last; }
__FTLG_ZRPS(add, _mm256_add_ps, _mm_add_ps, return _mm_cvtss_f32(u) + _mm_cvtss_f32(_mm_movehdup_ps(u)))
__FTLG_ZRPS(mul, _mm256_mul_ps, _mm_mul_ps, return _mm_cvtss_f32(u) * _mm_cvtss_f32(_mm_movehdup_ps(u)))
__FTLG_ZRPS(min, _mm256_min_ps, _mm_min_ps, return _mm_cvtss_f32(_mm_min_ps(u, _mm_movehdup_ps(u))))
__FTLG_ZRPS(max, _mm256_max_ps, _mm_max_ps, return _mm_cvtss_f32(_mm_max_ps(u, _mm_movehdup_ps(u))))
__FTLG_ZRPD(add, _mm256_add_pd, _mm_add_pd, return _mm_cvtsd_f64(u) + _mm_cvtsd_f64(_mm_unpackhi_pd(u, u)))
__FTLG_ZRPD(mul, _mm256_mul_pd, _mm_mul_pd, return _mm_cvtsd_f64(u) * _mm_cvtsd_f64(_mm_unpackhi_pd(u, u)))
__FTLG_ZRPD(min, _mm256_min_pd, _mm_min_pd, return _mm_cvtsd_f64(_mm_min_pd(u, _mm_unpackhi_pd(u, u))))
__FTLG_ZRPD(max, _mm256_max_pd, _mm_max_pd, return _mm_cvtsd_f64(_mm_max_pd(u, _mm_unpackhi_pd(u, u))))
#define __FTLG_MREDF(f, V, T, M, n)  \
  inline T _mm512_mask_reduce_add_##f(M k, V a) { return _mm512_reduce_add_##f(_mm512_maskz_mov_##f(k, a)); } \
  inline T _mm512_mask_reduce_mul_##f(M k, V a) { return _mm512_reduce_mul_##f(_mm512_mask_mov_##f(_mm512_set1_##f(1), k, a)); } \
  inline T _mm512_mask_reduce_min_##f(M k, V a) { return _mm512_reduce_min_##f(_mm512_mask_mov_##f(_mm512_set1_##f(__builtin_inf()), k, a)); } \
  inline T _mm512_mask_reduce_max_##f(M k, V a) { return _mm512_reduce_max_##f(_mm512_mask_mov_##f(_mm512_set1_##f(-__builtin_inf()), k, a)); }
__FTLG_MREDF(ps, __m512, float, __mmask16, 16) __FTLG_MREDF(pd, __m512d, double, __mmask8, 8)
__FTLG_K1(_mm512_movehdup_ps, __m512, __m512, __FTL_Z | __FTL_EUN | __FTL_F3 | 0x16) __FTLG_K1(_mm512_moveldup_ps, __m512, __m512, __FTL_Z | __FTL_EUN | __FTL_F3 | 0x12)
__FTLG_K1(_mm512_movedup_pd, __m512d, __m512d, __FTL_Z | __FTL_EUN | __FTL_F2 | __FTL_W | 0x12)
__FTLG_K1(_mm512_broadcastss_ps, __m512, __m128, __FTL_EV | __FTL_L512 | __FTL_D512 | __FTL_EUN | __FTL_E38(0x18))
__FTLG_K1(_mm512_broadcastsd_pd, __m512d, __m128d, __FTL_EV | __FTL_L512 | __FTL_D512 | __FTL_EUN | __FTL_W | __FTL_E38(0x19))
inline __m512d _mm512_mask_broadcastsd_pd(__m512d s, __mmask8 k, __m128d a) { return _mm512_mask_mov_pd(s, k, _mm512_broadcastsd_pd(a)); }
inline __m512d _mm512_maskz_broadcastsd_pd(__mmask8 k, __m128d a) { return _mm512_maskz_mov_pd(k, _mm512_broadcastsd_pd(a)); }
inline __m512 _mm512_mask_broadcastss_ps(__m512 s, __mmask16 k, __m128 a) { return _mm512_mask_mov_ps(s, k, _mm512_broadcastss_ps(a)); }
inline __m512 _mm512_maskz_broadcastss_ps(__mmask16 k, __m128 a) { return _mm512_maskz_mov_ps(k, _mm512_broadcastss_ps(a)); }
inline __m512 _mm512_set1_ps(float x) { return _mm512_broadcastss_ps(__ftl_ss(x)); }
inline __m512d _mm512_set1_pd(double x) { return _mm512_broadcastsd_pd(__ftl_sd(x)); }
inline __m512i _mm512_broadcast_i32x2(__m128i a) { return _mm512_set1_epi64(_mm_cvtsi128_si64(a)); }
inline __m512 _mm512_permutevar_ps(__m512 a, __m512i c) { __m512 r; __builtin_ftl_vopk(__FTL_Z | __FTL_E38(0x0C), &r, &a, &c, &c, 0, &r); return r; }
inline __m512d _mm512_permutevar_pd(__m512d a, __m512i c) { __m512d r; __builtin_ftl_vopk(__FTL_Z | __FTL_W | __FTL_E38(0x0D), &r, &a, &c, &c, 0, &r); return r; }
__FTL_ZCVTF(_mm512_cvtepi32_pd, __m512d, __m256i, __FTL_D512 | __FTL_X256 | __FTL_F3, 0xE6) __FTL_ZCVTF(_mm512_cvtpd_epi32, __m256i, __m512d, __FTL_D256 | __FTL_X512 | __FTL_F2 | __FTL_W, 0xE6)
__FTL_ZCVTF(_mm512_cvttpd_epi32, __m256i, __m512d, __FTL_D256 | __FTL_X512 | __FTL_W, 0xE6) __FTL_ZCVTF(_mm512_cvtpd_ps, __m256, __m512d, __FTL_D256 | __FTL_X512 | __FTL_W, 0x5A)
__FTL_ZCVTF(_mm512_cvtps_pd, __m512d, __m256, __FTL_D512 | __FTL_X256 | __FTL_NP, 0x5A) __FTL_ZCVTF(_mm512_cvtepu32_ps, __m512, __m512i, __FTL_D512 | __FTL_X512 | __FTL_F2, 0x7A)
__FTL_ZCVTF(_mm512_cvtps_epu32, __m512i, __m512, __FTL_D512 | __FTL_X512 | __FTL_NP, 0x79) __FTL_ZCVTF(_mm512_cvttps_epu32, __m512i, __m512, __FTL_D512 | __FTL_X512 | __FTL_NP, 0x78)
__FTL_ZCVTF(_mm512_cvtepi64_pd, __m512d, __m512i, __FTL_D512 | __FTL_X512 | __FTL_F3 | __FTL_W, 0xE6) __FTL_ZCVTF(_mm512_cvtepu64_pd, __m512d, __m512i, __FTL_D512 | __FTL_X512 | __FTL_F3 | __FTL_W, 0x7A)
__FTL_ZCVTF(_mm512_cvtpd_epi64, __m512i, __m512d, __FTL_D512 | __FTL_X512 | __FTL_W, 0x7B) __FTL_ZCVTF(_mm512_cvtpd_epu64, __m512i, __m512d, __FTL_D512 | __FTL_X512 | __FTL_W, 0x79)
__FTL_ZCVTF(_mm512_cvttpd_epi64, __m512i, __m512d, __FTL_D512 | __FTL_X512 | __FTL_W, 0x7A) __FTL_ZCVTF(_mm512_cvtepi64_ps, __m256, __m512i, __FTL_D256 | __FTL_X512 | __FTL_NP | __FTL_W, 0x5B)
__FTL_ZCVTF(_mm512_cvtepu64_ps, __m256, __m512i, __FTL_D256 | __FTL_X512 | __FTL_F2 | __FTL_W, 0x7A)
__FTL_ZCVTF(_mm512_cvtepu32_pd, __m512d, __m256i, __FTL_D512 | __FTL_X256 | __FTL_F3, 0x7A) __FTL_ZCVTF(_mm512_cvttpd_epu32, __m256i, __m512d, __FTL_D256 | __FTL_X512 | __FTL_NP | __FTL_W, 0x78)
#define __FTLX_FCAST(f, Z, Y, X)                                                                              \
  inline Y _mm512_cast##f##512_##f##256(Z a) { return _mm256_castsi256_##f(_mm512_castsi512_si256(_mm512_cast##f##_si512(a))); } \
  inline X _mm512_cast##f##512_##f##128(Z a) { return _mm_castsi128_##f(_mm512_castsi512_si128(_mm512_cast##f##_si512(a))); } \
  inline Z _mm512_zext##f##256_##f##512(Y a) { return _mm512_castsi512_##f(_mm512_zextsi256_si512(_mm256_cast##f##_si256(a))); } \
  inline Z _mm512_zext##f##128_##f##512(X a) { return _mm512_castsi512_##f(_mm512_zextsi128_si512(_mm_cast##f##_si128(a))); } \
  inline Z _mm512_cast##f##256_##f##512(Y a) { return _mm512_zext##f##256_##f##512(a); }                        \
  inline Z _mm512_cast##f##128_##f##512(X a) { return _mm512_zext##f##128_##f##512(a); }
__FTLX_FCAST(ps, __m512, __m256, __m128) __FTLX_FCAST(pd, __m512d, __m256d, __m128d)
inline __m512 _mm512_undefined_ps() { return _mm512_setzero_ps(); }
inline __m512d _mm512_undefined_pd() { return _mm512_setzero_pd(); }
inline __m512 _mm512_setzero() { return _mm512_setzero_ps(); }
inline __m512 _mm512_undefined() { return _mm512_setzero_ps(); }
#define __FTLX_FMLS(V, M, f, enc)                                                                               \
  __FTL_MLS(_mm512, V, __FTL_Z, f, M, enc)                                                                     \
  inline V _mm512_mask_loadu_##f(V s, M k, const void* p) { return _mm512_mask_mov_##f(s, k, _mm512_maskz_loadu_##f(k, p)); }
__FTLX_FMLS(__m512, __mmask16, ps, 0x6F | __FTL_F3) __FTLX_FMLS(__m512d, __mmask8, pd, 0x6F | __FTL_F3 | __FTL_W)
__FTLG_MLD(_mm256, __m256i, 8, __mmask32) __FTLG_MLD(_mm256, __m256i, 16, __mmask16) __FTLG_MLD(_mm, __m128i, 8, __mmask16) __FTLG_MLD(_mm, __m128i, 16, __mmask8)
inline __m256d _mm256_mask_blend_pd(__mmask8 k, __m256d a, __m256d b) { return _mm256_castsi256_pd(_mm256_mask_blend_epi64(k, _mm256_castpd_si256(a), _mm256_castpd_si256(b))); }
inline __mmask8 _mm256_testn_epi64_mask(__m256i a, __m256i b) { return (__mmask8)__builtin_ftl_vopk(__FTL_VL256 | __FTL_KD | __FTL_E38(0x27) | __FTL_F3 | __FTL_W, 0, &a, &b, &b, 0, 0); }
//@cuda
//@else
inline __m128i _mm_multishift_epi64_epi8(__m128i a, __m128i b) { __m128i r; __builtin_ftl_vopk(__FTL_EV | __FTL_W | __FTL_E38(0x83), &r, &a, &b, &b, 0, &r); return r; }
//@end-cuda
inline void _mm256_mask_cvtepi32_storeu_epi8(void* p, __mmask8 k, __m256i a) { _mm_mask_storeu_epi8(p, k, _mm256_cvtepi32_epi8(a)); }
inline void _mm256_mask_cvtepi32_storeu_epi16(void* p, __mmask8 k, __m256i a) { _mm_mask_storeu_epi16(p, k, _mm256_cvtepi32_epi16(a)); }
inline void _mm_mask_cvtepi32_storeu_epi8(void* p, __mmask8 k, __m128i a) { _mm_mask_storeu_epi8(p, k & 15, _mm_cvtepi32_epi8(a)); }
inline void _mm_mask_cvtepi32_storeu_epi16(void* p, __mmask8 k, __m128i a) { _mm_mask_storeu_epi16(p, k & 15, _mm_cvtepi32_epi16(a)); }
#define __FTLX_VLM(name, enc)                                                                                 \
  inline __m256i _mm256_mask_##name(__m256i s, __mmask64 k, __m256i a, __m256i b) { __m256i r; __builtin_ftl_vopk(__FTL_VL256 | __FTL_KM | (enc), &r, &a, &b, &b, k, &s); return r; } \
  inline __m256i _mm256_maskz_##name(__mmask64 k, __m256i a, __m256i b) { __m256i r; __builtin_ftl_vopk(__FTL_VL256 | __FTL_KM | __FTL_KZ | (enc), &r, &a, &b, &b, k, &r); return r; } \
  inline __m128i _mm_mask_##name(__m128i s, __mmask64 k, __m128i a, __m128i b) { __m128i r; __builtin_ftl_vopk(__FTL_EV | __FTL_KM | (enc), &r, &a, &b, &b, k, &s); return r; } \
  inline __m128i _mm_maskz_##name(__mmask64 k, __m128i a, __m128i b) { __m128i r; __builtin_ftl_vopk(__FTL_EV | __FTL_KM | __FTL_KZ | (enc), &r, &a, &b, &b, k, &r); return r; }
__FTLX_VLM(min_epi8, __FTL_E38(0x38)) __FTLX_VLM(max_epi8, __FTL_E38(0x3C))
__FTLX_VLM(min_epi16, 0xEA) __FTLX_VLM(max_epi16, 0xEE) __FTLX_VLM(min_epu16, __FTL_E38(0x3A)) __FTLX_VLM(max_epu16, __FTL_E38(0x3E))
#define __FTLX_PERM_M(f, V, M, W)                                                                             \
  inline V _mm512_mask_permutexvar_##f(V s, M k, __m512i idx, V a) { V r; __builtin_ftl_vopk(__FTL_Z | __FTL_KM | (W) | __FTL_E38(0x16), &r, &idx, &a, &a, k, &s); return r; } \
  inline V _mm512_maskz_permutexvar_##f(M k, __m512i idx, V a) { V r; __builtin_ftl_vopk(__FTL_Z | __FTL_KM | __FTL_KZ | (W) | __FTL_E38(0x16), &r, &idx, &a, &a, k, &r); return r; }
__FTLX_PERM_M(ps, __m512, __mmask16, 0) __FTLX_PERM_M(pd, __m512d, __mmask8, __FTL_W)
#define __FTLX_P2M(f, V, M, W)                                                                                \
  inline V _mm512_mask_permutex2var_##f(V a, M k, __m512i idx, V b) { V r; __builtin_ftl_vopk(__FTL_Z | __FTL_DS | __FTL_KM | (W) | __FTL_E38(0x7F), &r, &a, &idx, &b, k, &a); return r; } \
  inline V _mm512_maskz_permutex2var_##f(M k, V a, __m512i idx, V b) { V r; __builtin_ftl_vopk(__FTL_Z | __FTL_DS | __FTL_KM | __FTL_KZ | (W) | __FTL_E38(0x7F), &r, &a, &idx, &b, k, &r); return r; }
__FTLX_P2M(ps, __m512, __mmask16, 0) __FTLX_P2M(pd, __m512d, __mmask8, __FTL_W)
#define __FTLX_NRWM(t, RV, D, M, op)  \
  inline RV _mm512_mask_##t(RV s, M k, __m512i a) { RV r; __builtin_ftl_vopk(__FTL_EV | __FTL_L512 | __FTL_X512 | (D) | __FTL_REV | __FTL_KM | __FTL_F3 | __FTL_E38(op), &r, &a, &a, &a, k, &s); return r; } \
  inline RV _mm512_maskz_##t(M k, __m512i a) { RV r; __builtin_ftl_vopk(__FTL_EV | __FTL_L512 | __FTL_X512 | (D) | __FTL_REV | __FTL_KM | __FTL_KZ | __FTL_F3 | __FTL_E38(op), &r, &a, &a, &a, k, &r); return r; }
#define __FTLX_NRWM3(w, d, RV, D, M, k) __FTLX_NRWM(cvtepi##w##_epi##d, RV, D, M, 0x30 + (k)) __FTLX_NRWM(cvtsepi##w##_epi##d, RV, D, M, 0x20 + (k)) __FTLX_NRWM(cvtusepi##w##_epi##d, RV, D, M, 0x10 + (k))
__FTLX_NRWM3(16, 8, __m256i, __FTL_D256, __mmask32, 0) __FTLX_NRWM3(32, 8, __m128i, 0, __mmask16, 1) __FTLX_NRWM3(64, 8, __m128i, 0, __mmask8, 2)
__FTLX_NRWM3(32, 16, __m256i, __FTL_D256, __mmask16, 3) __FTLX_NRWM3(64, 16, __m128i, 0, __mmask8, 4)
__FTLX_NRWM3(64, 32, __m256i, __FTL_D256, __mmask8, 5)
inline void _mm512_mask_cvtsepi32_storeu_epi8(void* p, __mmask16 k, __m512i a) { _mm_mask_storeu_epi8(p, k, _mm512_cvtsepi32_epi8(a)); }
inline void _mm512_mask_cvtusepi32_storeu_epi8(void* p, __mmask16 k, __m512i a) { _mm_mask_storeu_epi8(p, k, _mm512_cvtusepi32_epi8(a)); }
inline void _mm512_mask_cvtusepi64_storeu_epi8(void* p, __mmask8 k, __m512i a) { _mm_mask_storeu_epi8(p, k, _mm512_cvtusepi64_epi8(a)); }
inline void _mm512_mask_cvtsepi32_storeu_epi16(void* p, __mmask16 k, __m512i a) { _mm256_mask_storeu_epi16(p, k, _mm512_cvtsepi32_epi16(a)); }
inline void _mm512_mask_cvtusepi32_storeu_epi16(void* p, __mmask16 k, __m512i a) { _mm256_mask_storeu_epi16(p, k, _mm512_cvtusepi32_epi16(a)); }
#define __FTLX_VLU(P, V, B, name, enc)                                                                        \
  inline V P##_##name(V a) { V r; __builtin_ftl_vopk(__FTLG_LEN(B) | __FTL_EUN | (enc), &r, &a, &a, &a, 0, &r); return r; } \
  __FTLG_VKU(P##_mask_##name, V, __mmask8, B, __FTL_EUN, enc) __FTLG_VKUZ(P##_maskz_##name, V, __mmask8, B, __FTL_EUN, enc)
#define __FTLX_VLU2(name, enc) __FTLX_VLU(_mm256, __m256i, 32, name, enc) __FTLX_VLU(_mm, __m128i, 16, name, enc)
#define __FTLX_BL1(P, V, A, t, op)  \
  inline V P##_mask_##op(V s, __mmask64 k, A a) { return P##_mask_mov_##t(s, k, P##_##op(a)); }                 \
  inline V P##_maskz_##op(__mmask64 k, A a) { return P##_maskz_mov_##t(k, P##_##op(a)); }
#define __FTLX_BL2(P, V, A, t, op)                                                                            \
  inline V P##_mask_##op(V s, __mmask64 k, V a, A b) { return P##_mask_mov_##t(s, k, P##_##op(a, b)); }        \
  inline V P##_maskz_##op(__mmask64 k, V a, A b) { return P##_maskz_mov_##t(k, P##_##op(a, b)); }
#define __FTLX_BL3(P, V, t, op)  \
  inline V P##_mask_##op(V a, __mmask64 k, V b, V c) { return P##_mask_mov_##t(a, k, P##_##op(a, b, c)); }     \
  inline V P##_maskz_##op(__mmask64 k, V a, V b, V c) { return P##_maskz_mov_##t(k, P##_##op(a, b, c)); }      \
  inline V P##_mask3_##op(V a, V b, V c, __mmask64 k) { return P##_mask_mov_##t(c, k, P##_##op(a, b, c)); }
#define __FTLX_BLF(B, op) B(_mm, __m128, ps, op##_ps) B(_mm256, __m256, ps, op##_ps) B(_mm, __m128d, pd, op##_pd) B(_mm256, __m256d, pd, op##_pd)
#define __FTLX_BLF2(P, V, t, op) __FTLX_BL2(P, V, V, t, op)
#define __FTLX_BLF1(P, V, t, op) __FTLX_BL1(P, V, V, t, op)
#define __FTLX_BLI(w, op) __FTLX_BL2(_mm256, __m256i, int, epi##w, op##_epi##w) __FTLX_BL2(_mm, __m128i, int, epi##w, op##_epi##w)
#define __FTLX_BLS(w, op) __FTLX_BL2(_mm256, __m256i, __m128i, epi##w, op##_epi##w) __FTLX_BL2(_mm, __m128i, __m128i, epi##w, op##_epi##w)
#define __FTLX_BLU(w, op) __FTLX_BL1(_mm256, __m256i, __m256i, epi##w, op) __FTLX_BL1(_mm, __m128i, __m128i, epi##w, op)
#define __FTLX_BLX(w, op) __FTLX_BL1(_mm256, __m256i, __m128i, epi##w, op) __FTLX_BL1(_mm, __m128i, __m128i, epi##w, op)
#define __FTLX_MLA(P, V, M, f)  \
  inline V P##_maskz_load_##f(M k, const void* p) { return P##_maskz_loadu_##f(k, p); }                        \
  inline V P##_mask_load_##f(V s, M k, const void* p) { return P##_mask_loadu_##f(s, k, p); }                  \
  inline void P##_mask_store_##f(void* p, M k, V a) { P##_mask_storeu_##f(p, k, a); }
#define __FTLX_VCVT(P, R, A, F, n, enc)                                                                        \
  inline R P##_##n(A a) { R r; __builtin_ftl_vopk(__FTL_EV | (F) | __FTL_EUN | (enc), &r, &a, &a, &a, 0, &r); return r; }
#define __FTLX_VCVT2(n, R, A, F, R1, A1, F1, enc) __FTLX_VCVT(_mm256, R, A, __FTL_L | (F), n, enc) __FTLX_VCVT(_mm, R1, A1, F1, n, enc)
#define __FTLX_VCVTQ(n, enc) __FTLX_VCVT2(n, __m256i, __m256d, __FTL_D256 | __FTL_X256 | __FTL_W, __m128i, __m128d, __FTL_W, enc)
#define __FTLX_VCVTSQ(n, enc) __FTLX_VCVT2(n, __m256i, __m128, __FTL_D256, __m128i, __m128, 0, enc)
__FTLG_VLBM(mulhrs_epi16, __FTL_E38(0x0B))
__FTLX_VLU2(lzcnt_epi32, __FTL_E38(0x44))
__FTLX_BL2(_mm, __m128, __m128, ps, mul_ps)
__FTLX_MLA(_mm512, __m512, __mmask16, ps)
__FTLX_VCVTQ(cvtpd_epi64, 0x7B)
__FTL_ZCVTF(_mm512_cvttpd_epu64, __m512i, __m512d, __FTL_D512 | __FTL_X512 | __FTL_W, 0x78)
__FTLX_VCVT2(cvtps_epu32, __m256i, __m256, __FTL_D256 | __FTL_X256 | __FTL_NP, __m128i, __m128, __FTL_NP, 0x79)
__FTLX_VCVT2(cvttps_epu32, __m256i, __m256, __FTL_D256 | __FTL_X256 | __FTL_NP, __m128i, __m128, __FTL_NP, 0x78)
__FTLX_VCVT2(cvtepu32_ps, __m256, __m256i, __FTL_D256 | __FTL_X256 | __FTL_F2, __m128, __m128i, __FTL_F2, 0x7A)
__FTLX_VCVT2(cvtepu32_pd, __m256d, __m128i, __FTL_D256 | __FTL_F3, __m128d, __m128i, __FTL_F3, 0x7A)
#define __FTLX_SET1(P, V, M, w, x)                                                                              \
  inline V P##_mask_set1_epi##w(V s, M k, __FTLG_S##w a) { return P##_mask_mov_epi##w(s, k, P##_set1_epi##x(a)); } \
  inline V P##_maskz_set1_epi##w(M k, __FTLG_S##w a) { return P##_maskz_mov_epi##w(k, P##_set1_epi##x(a)); }
__FTLX_SET1(_mm, __m128i, __mmask16, 8, 8) __FTLX_SET1(_mm256, __m256i, __mmask32, 8, 8) __FTLX_SET1(_mm, __m128i, __mmask8, 16, 16)
__FTLX_SET1(_mm256, __m256i, __mmask16, 16, 16) __FTLX_SET1(_mm, __m128i, __mmask8, 32, 32) __FTLX_SET1(_mm256, __m256i, __mmask8, 32, 32)
__FTLX_SET1(_mm, __m128i, __mmask8, 64, 64x) __FTLX_SET1(_mm256, __m256i, __mmask8, 64, 64x)
inline __m512i _mm512_cvtt_roundps_epi32(__m512 a, int) { return _mm512_cvttps_epi32(a); }
inline __m128i _mm256_extracti32x4_epi32(__m256i a, int n) { __m128i r; __builtin_memcpy(&r, (const char*)&a + 16 * (n & 1), 16); return r; }
inline __m256i _mm256_ternarylogic_epi64(__m256i a, __m256i b, __m256i c, int imm) {
  unsigned long long x[4], y[4], z[4], r[4] = {0, 0, 0, 0};
  __builtin_memcpy(x, &a, 32); __builtin_memcpy(y, &b, 32); __builtin_memcpy(z, &c, 32);
  for (int i = 0; i < 4; i++)
    for (int t = 0; t < 8; t++)
      if (imm >> t & 1) r[i] |= (t & 4 ? x[i] : ~x[i]) & (t & 2 ? y[i] : ~y[i]) & (t & 1 ? z[i] : ~z[i]);
  __m256i v; __builtin_memcpy(&v, r, 32); return v;
}
inline __m256i _mm256_alignr_epi32(__m256i a, __m256i b, int n) {
  unsigned t[16], r[8]; __builtin_memcpy(t, &b, 32); __builtin_memcpy(t + 8, &a, 32);
  for (int i = 0; i < 8; i++) r[i] = t[i + (n & 7)];
  __m256i v; __builtin_memcpy(&v, r, 32); return v;
}
inline __mmask8 _mm256_cmp_ps_mask(__m256 a, __m256 b, int p) {
  float x[8], y[8]; __builtin_memcpy(x, &a, 32); __builtin_memcpy(y, &b, 32);
  int k = 0; for (int i = 0; i < 8; i++) k |= __ftl_cmp_pred(x[i], y[i], p) << i;
  return (__mmask8)k;
}
inline __mmask8 _mm_cmp_ps_mask(__m128 a, __m128 b, int p) {
  float x[4], y[4]; __builtin_memcpy(x, &a, 16); __builtin_memcpy(y, &b, 16);
  int k = 0; for (int i = 0; i < 4; i++) k |= __ftl_cmp_pred(x[i], y[i], p) << i;
  return (__mmask8)k;
}
#define __FTL_UP(...) __VA_ARGS__
#define __FTLV_K(R, Q, P, M, op, T, PS, AS) inline R P##_mask_##op(R w, M k, __FTL_UP PS) { return Q##_mask_mov_##T(w, k, P##_##op AS); }
#define __FTLV_Z(R, Q, P, M, op, T, PS, AS) inline R P##_maskz_##op(M k, __FTL_UP PS) { return Q##_maskz_mov_##T(k, P##_##op AS); }
#define __FTLV_KZ(R, Q, P, M, op, T, PS, AS) __FTLV_K(R, Q, P, M, op, T, PS, AS) __FTLV_Z(R, Q, P, M, op, T, PS, AS)
#define __FTLX_VLMOV(P, B, V, f, w)                                                                             \
  inline V P##_mask_mov_##f(V s, __mmask8 k, V a) { return P##_castsi##B##_##f(P##_mask_mov_epi##w(P##_cast##f##_si##B(s), k, P##_cast##f##_si##B(a))); } \
  inline V P##_maskz_mov_##f(__mmask8 k, V a) { return P##_castsi##B##_##f(P##_maskz_mov_epi##w(k, P##_cast##f##_si##B(a))); }
#define __FTLX_VLMLS(P, B, V, f, w)                                                                             \
  inline V P##_maskz_loadu_##f(__mmask8 k, const void* p) { return P##_castsi##B##_##f(P##_maskz_loadu_epi##w(k, p)); } \
  inline V P##_mask_loadu_##f(V s, __mmask8 k, const void* p) { return P##_mask_mov_##f(s, k, P##_maskz_loadu_##f(k, p)); } \
  inline void P##_mask_storeu_##f(void* p, __mmask8 k, V a) { P##_mask_storeu_epi##w(p, k, P##_cast##f##_si##B(a)); } \
  inline V P##_maskz_load_##f(__mmask8 k, const void* p) { return P##_maskz_loadu_##f(k, p); }                  \
  inline V P##_mask_load_##f(V s, __mmask8 k, const void* p) { return P##_mask_loadu_##f(s, k, p); }            \
  inline void P##_mask_store_##f(void* p, __mmask8 k, V a) { P##_mask_storeu_##f(p, k, a); }
#define __FTLX_VLMLI(P, V, w)                                                                                   \
  inline V P##_maskz_load_epi##w(__mmask8 k, const void* p) { return P##_maskz_loadu_epi##w(k, p); }            \
  inline V P##_mask_load_epi##w(V s, __mmask8 k, const void* p) { return P##_mask_loadu_epi##w(s, k, p); }      \
  inline void P##_mask_store_epi##w(void* p, __mmask8 k, V a) { P##_mask_storeu_epi##w(p, k, a); }
__FTLX_VLMOV(_mm, 128, __m128d, pd, 64) __FTLX_VLMOV(_mm256, 256, __m256d, pd, 64)
inline __m128 _mm_mask_blend_ps(__mmask8 k, __m128 a, __m128 b) { return _mm_mask_mov_ps(a, k, b); }
inline __m128d _mm_mask_blend_pd(__mmask8 k, __m128d a, __m128d b) { return _mm_mask_mov_pd(a, k, b); }
inline __m256 _mm256_mask_blend_ps(__mmask8 k, __m256 a, __m256 b) { return _mm256_mask_mov_ps(a, k, b); }
__FTLG_MLD(_mm256, __m256i, 64, __mmask8) __FTLG_MLD(_mm, __m128i, 64, __mmask8)
__FTLX_VLMLS(_mm, 128, __m128, ps, 32) __FTLX_VLMLS(_mm256, 256, __m256, ps, 32) __FTLX_VLMLS(_mm, 128, __m128d, pd, 64)
__FTLX_VLMLS(_mm256, 256, __m256d, pd, 64) __FTLX_VLMLI(_mm, __m128i, 32) __FTLX_VLMLI(_mm, __m128i, 64)
__FTLX_VLMLI(_mm256, __m256i, 32) __FTLX_VLMLI(_mm256, __m256i, 64)
inline __m512d _mm512_maskz_load_pd(__mmask8 k, const void* p) { return _mm512_maskz_loadu_pd(k, p); }
inline __m512d _mm512_mask_load_pd(__m512d s, __mmask8 k, const void* p) { return _mm512_mask_loadu_pd(s, k, p); }
inline void _mm512_mask_store_pd(void* p, __mmask8 k, __m512d a) { _mm512_mask_storeu_pd(p, k, a); }
#define __FTLV_B2(op, T, X, Y, MX, MY) __FTLV_KZ(X, _mm, _mm, MX, op, T, (X a, X b), (a, b)) __FTLV_KZ(Y, _mm256, _mm256, MY, op, T, (Y a, Y b), (a, b))
#define __FTLV_U2(op, T, X, Y, MX, MY) __FTLV_KZ(X, _mm, _mm, MX, op, T, (X a), (a)) __FTLV_KZ(Y, _mm256, _mm256, MY, op, T, (Y a), (a))
#define __FTLV_Bps(op) __FTLV_B2(op, ps, __m128, __m256, __mmask8, __mmask8)
#define __FTLV_Bpd(op) __FTLV_B2(op, pd, __m128d, __m256d, __mmask8, __mmask8)
#define __FTLV_Bepi8(op) __FTLV_B2(op, epi8, __m128i, __m256i, __mmask16, __mmask32)
#define __FTLV_Bepi16(op) __FTLV_B2(op, epi16, __m128i, __m256i, __mmask8, __mmask16)
#define __FTLV_Bepi32(op) __FTLV_B2(op, epi32, __m128i, __m256i, __mmask8, __mmask8)
#define __FTLV_Bepi64(op) __FTLV_B2(op, epi64, __m128i, __m256i, __mmask8, __mmask8)
#define __FTLV_Ups(op) __FTLV_U2(op, ps, __m128, __m256, __mmask8, __mmask8)
#define __FTLV_Upd(op) __FTLV_U2(op, pd, __m128d, __m256d, __mmask8, __mmask8)
#define __FTLV_Uepi8(op) __FTLV_U2(op, epi8, __m128i, __m256i, __mmask16, __mmask32)
#define __FTLV_Uepi16(op) __FTLV_U2(op, epi16, __m128i, __m256i, __mmask8, __mmask16)
#define __FTLV_Uepi32(op) __FTLV_U2(op, epi32, __m128i, __m256i, __mmask8, __mmask8)
#define __FTLV_Uepi64(op) __FTLV_U2(op, epi64, __m128i, __m256i, __mmask8, __mmask8)
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask8, cvttps_epi32, epi32, (__m256 a), (a))
__FTLV_KZ(__m128i, _mm, _mm, __mmask8, cvttps_epi32, epi32, (__m128 a), (a))
__FTLV_KZ(__m128i, _mm, _mm256, __mmask8, cvttpd_epi32, epi32, (__m256d a), (a))
__FTLV_KZ(__m128i, _mm, _mm256, __mmask8, cvtpd_epi32, epi32, (__m256d a), (a))
__FTLV_KZ(__m256d, _mm256, _mm256, __mmask8, cvtepi32_pd, pd, (__m128i a), (a))
__FTLV_KZ(__m256, _mm256, _mm256, __mmask8, cvtepi32_ps, ps, (__m256i a), (a))
__FTLV_KZ(__m128, _mm, _mm, __mmask8, cvtepi32_ps, ps, (__m128i a), (a))
__FTLV_KZ(__m256d, _mm256, _mm256, __mmask8, cvtps_pd, pd, (__m128 a), (a))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask8, cvtepi16_epi32, epi32, (__m128i a), (a))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask8, cvtepi32_epi64, epi64, (__m128i x), (x))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask8, cvtepu16_epi32, epi32, (__m128i a), (a))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask8, cvtepu32_epi64, epi64, (__m128i x), (x))
__FTLV_KZ(__m128, _mm, _mm256, __mmask8, cvtpd_ps, ps, (__m256d a), (a))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask8, cvtps_epi32, epi32, (__m256 a), (a))
__FTLV_KZ(__m128i, _mm, _mm, __mmask8, cvtps_epi32, epi32, (__m128 a), (a))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask8, cvtps_epu32, epi32, (__m256 a), (a))
__FTLV_KZ(__m128i, _mm, _mm, __mmask8, cvtps_epu32, epi32, (__m128 a), (a))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask8, sllv_epi32, epi32, (__m256i x, __m256i y), (x, y))
__FTLV_KZ(__m128i, _mm, _mm, __mmask8, sllv_epi32, epi32, (__m128i x, __m128i y), (x, y))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask8, sllv_epi64, epi64, (__m256i x, __m256i y), (x, y))
__FTLV_KZ(__m128i, _mm, _mm, __mmask8, sllv_epi64, epi64, (__m128i x, __m128i y), (x, y))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask8, srav_epi32, epi32, (__m256i x, __m256i y), (x, y))
__FTLV_KZ(__m128i, _mm, _mm, __mmask8, srav_epi32, epi32, (__m128i x, __m128i y), (x, y))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask8, srlv_epi32, epi32, (__m256i x, __m256i y), (x, y))
__FTLV_KZ(__m128i, _mm, _mm, __mmask8, srlv_epi32, epi32, (__m128i x, __m128i y), (x, y))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask8, srlv_epi64, epi64, (__m256i x, __m256i y), (x, y))
__FTLV_KZ(__m128i, _mm, _mm, __mmask8, srlv_epi64, epi64, (__m128i x, __m128i y), (x, y))
__FTLV_KZ(__m256, _mm256, _mm256, __mmask8, cvtph_ps, ps, (__m128i a), (a))
__FTLV_KZ(__m256d, _mm256, _mm256, __mmask8, permutevar_pd, pd, (__m256d a, __m256i c), (a, c))
__FTLV_KZ(__m256, _mm256, _mm256, __mmask8, permutevar_ps, ps, (__m256 a, __m256i c), (a, c))
__FTLV_KZ(__m128d, _mm, _mm, __mmask8, permutevar_pd, pd, (__m128d a, __m128i c), (a, c))
__FTLV_KZ(__m128, _mm, _mm, __mmask8, permutevar_ps, ps, (__m128 a, __m128i c), (a, c))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask8, srli_epi32, epi32, (__m256i a, const unsigned int imm), (a, imm))
__FTLV_KZ(__m128i, _mm, _mm, __mmask8, srli_epi32, epi32, (__m128i a, const unsigned int imm), (a, imm))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask8, srli_epi64, epi64, (__m256i a, const unsigned int imm), (a, imm))
__FTLV_KZ(__m128i, _mm, _mm, __mmask8, srli_epi64, epi64, (__m128i a, const unsigned int imm), (a, imm))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask8, srai_epi32, epi32, (__m256i a, const unsigned int imm), (a, imm))
__FTLV_KZ(__m128i, _mm, _mm, __mmask8, srai_epi32, epi32, (__m128i a, const unsigned int imm), (a, imm))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask8, srai_epi64, epi64, (__m256i a, const unsigned int imm), (a, imm))
__FTLV_KZ(__m128i, _mm, _mm, __mmask8, srai_epi64, epi64, (__m128i a, const unsigned int imm), (a, imm))
__FTLV_KZ(__m128i, _mm, _mm, __mmask8, slli_epi32, epi32, (__m128i a, unsigned int b), (a, b))
__FTLV_KZ(__m128i, _mm, _mm, __mmask8, slli_epi64, epi64, (__m128i a, unsigned int b), (a, b))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask8, slli_epi32, epi32, (__m256i a, unsigned int b), (a, b))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask8, slli_epi64, epi64, (__m256i a, unsigned int b), (a, b))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask16, maddubs_epi16, epi16, (__m256i x, __m256i y), (x, y))
__FTLV_KZ(__m128i, _mm, _mm, __mmask8, maddubs_epi16, epi16, (__m128i x, __m128i y), (x, y))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask16, srli_epi16, epi16, (__m256i a, const int imm), (a, imm))
__FTLV_KZ(__m128i, _mm, _mm, __mmask8, srli_epi16, epi16, (__m128i a, const int imm), (a, imm))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask16, srai_epi16, epi16, (__m256i a, const unsigned int imm), (a, imm))
__FTLV_KZ(__m128i, _mm, _mm, __mmask8, srai_epi16, epi16, (__m128i a, const unsigned int imm), (a, imm))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask16, slli_epi16, epi16, (__m256i a, unsigned int b), (a, b))
__FTLV_KZ(__m128i, _mm, _mm, __mmask8, slli_epi16, epi16, (__m128i a, unsigned int b), (a, b))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask16, cvtepi8_epi16, epi16, (__m128i a), (a))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask16, cvtepu8_epi16, epi16, (__m128i a), (a))
__FTLV_KZ(__m256i, _mm256, _mm256, __mmask8, cvtpd_epi64, epi64, (__m256d a), (a))
__FTLV_KZ(__m128i, _mm, _mm, __mmask8, cvtpd_epi64, epi64, (__m128d a), (a))
__FTLV_KZ(__m256d, _mm256, _mm256, __mmask8, cvtepi64_pd, pd, (__m256i a), (a))
__FTLV_KZ(__m128d, _mm, _mm, __mmask8, cvtepi64_pd, pd, (__m128i a), (a))
__FTLV_Bpd(add_pd) __FTLV_Bps(add_ps) __FTLV_Bpd(sub_pd) __FTLV_Bps(sub_ps) __FTLV_Uepi32(abs_epi32)
__FTLV_Uepi64(abs_epi64) __FTLV_Upd(sqrt_pd) __FTLV_Ups(sqrt_ps) __FTLV_Bpd(max_pd) __FTLV_Bps(max_ps)
__FTLV_KZ(__m256, _mm256, _mm256, __mmask8, mul_ps, ps, (__m256 a, __m256 b), (a, b))
__FTLV_Bps(div_ps) __FTLV_Bpd(div_pd) __FTLV_Bpd(min_pd) __FTLV_Bps(min_ps) __FTLV_Bpd(mul_pd) __FTLV_Bepi32(madd_epi16)
__FTLV_Bepi16(mulhi_epu16) __FTLV_Bepi16(mulhi_epi16) __FTLV_Bepi16(mullo_epi16) __FTLV_Bepi8(avg_epu8)
__FTLV_Bepi16(avg_epu16) __FTLV_Bepi8(adds_epi8) __FTLV_Bepi16(adds_epi16) __FTLV_Bepi8(adds_epu8) __FTLV_Bepi16(adds_epu16)
__FTLV_Bepi8(subs_epi8) __FTLV_Bepi16(subs_epi16) __FTLV_Bepi8(subs_epu8) __FTLV_Bepi16(subs_epu16) __FTLV_Uepi8(abs_epi8)
__FTLV_Uepi16(abs_epi16) __FTLV_Bpd(andnot_pd) __FTLV_Bps(andnot_ps) __FTLV_Bpd(and_pd) __FTLV_Bps(and_ps)
__FTLV_Bpd(xor_pd) __FTLV_Bps(xor_ps) __FTLV_Bpd(or_pd) __FTLV_Bps(or_ps)
#endif
