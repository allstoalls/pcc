// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include "host_defines.h"

#ifdef __CUDA_ARCH__
extern "C" __device__ unsigned __ftl_pick_signs(unsigned v, unsigned zero, unsigned which)
    __asm__("ptx-pick:") __attribute__((const));
#endif

template <int N, bool Signed, class F> __ftl_hd unsigned __ftl_lanes(unsigned a, unsigned b, F f) {
  constexpr int w = 32 / N;
  constexpr unsigned m = (1u << w) - 1;
  unsigned r = 0;
  for (int i = 0; i < 32; i += w) {
    int x = (int)(a >> i & m), y = (int)(b >> i & m);
    if constexpr (Signed) {
      x = (int)(a << (32 - w - i)) >> (32 - w);
      y = (int)(b << (32 - w - i)) >> (32 - w);
    }
    r |= ((unsigned)f(x, y) & m) << i;
  }
  return r;
}
template <int N> inline constexpr unsigned __ftl_tops = N == 2 ? 0x80008000u : 0x80808080u;
template <int N> __ftl_hd unsigned __ftl_spread(unsigned v) {
#ifdef __CUDA_ARCH__
  return __ftl_pick_signs(v, 0u, N == 2 ? 0xbb99u : 0xba98u);
#else
  const unsigned m = v & __ftl_tops<N>;
  return m | (m - (m >> (32 / N - 1)));
#endif
}
__ftl_hd unsigned __ftl_choose(unsigned m, unsigned a, unsigned b) { return (a & m) | (b & ~m); }
template <int N> __ftl_hd unsigned __ftl_vadd(unsigned a, unsigned b) {
  constexpr unsigned H = __ftl_tops<N>;
  return ((a & ~H) + (b & ~H)) ^ ((a ^ b) & H);
}
template <int N> __ftl_hd unsigned __ftl_vsub(unsigned a, unsigned b) {
  constexpr unsigned H = __ftl_tops<N>;
  return ((a | H) - (b & ~H)) ^ ((a ^ ~b) & H);
}
template <int N> __ftl_hd unsigned __ftl_vge(unsigned a, unsigned b) {
  constexpr unsigned H = __ftl_tops<N>;
  const unsigned t = (a | H) - (b & ~H);
  return (a & ~b) | (~(a ^ b) & t);
}
template <int N> __ftl_hd unsigned __ftl_vne(unsigned a, unsigned b) {
  constexpr unsigned H = __ftl_tops<N>;
  const unsigned x = a ^ b;
  return ((x & ~H) + ~H) | x;
}
template <int N, bool S> __ftl_hd unsigned __ftl_vgem(unsigned a, unsigned b) {
  constexpr unsigned F = S ? __ftl_tops<N> : 0u;
  return __ftl_spread<N>(__ftl_vge<N>(a ^ F, b ^ F));
}
template <int N, bool S>
__ftl_hd unsigned __ftl_vmax(unsigned a, unsigned b) { return __ftl_choose(__ftl_vgem<N, S>(a, b), a, b); }
template <int N, bool S>
__ftl_hd unsigned __ftl_vmin(unsigned a, unsigned b) { return __ftl_choose(__ftl_vgem<N, S>(a, b), b, a); }
template <int N> __ftl_hd unsigned __ftl_vaddus(unsigned a, unsigned b) {
  const unsigned s = __ftl_vadd<N>(a, b);
  return s | __ftl_spread<N>((a & b) | ((a | b) & ~s));
}
template <int N>
__ftl_hd unsigned __ftl_vsubus(unsigned a, unsigned b) { return __ftl_vsub<N>(a, b) & __ftl_vgem<N, false>(a, b); }
template <int N> __ftl_hd unsigned __ftl_vends(unsigned a, unsigned r, unsigned over) {
  return __ftl_choose(__ftl_spread<N>(over), __ftl_spread<N>(a) ^ ~__ftl_tops<N>, r);
}
template <int N> __ftl_hd unsigned __ftl_vaddss(unsigned a, unsigned b) {
  const unsigned s = __ftl_vadd<N>(a, b);
  return __ftl_vends<N>(a, s, ~(a ^ b) & (a ^ s));
}
template <int N> __ftl_hd unsigned __ftl_vsubss(unsigned a, unsigned b) {
  const unsigned s = __ftl_vsub<N>(a, b);
  return __ftl_vends<N>(a, s, (a ^ b) & (a ^ s));
}
template <int N> __ftl_hd unsigned __ftl_vabsdiffu(unsigned a, unsigned b) {
  const unsigned m = __ftl_vgem<N, false>(a, b);
  return __ftl_choose(m, a, b) - __ftl_choose(m, b, a);
}
template <int N> __ftl_hd unsigned __ftl_vabsdiffs(unsigned a, unsigned b) {
  constexpr unsigned H = __ftl_tops<N>;
  return __ftl_vabsdiffu<N>(a ^ H, b ^ H);
}
#define __FTL_VT(NAME, F) \
  __ftl_hd unsigned NAME##2(unsigned a, unsigned b) { \
    constexpr int N = 2; \
    return F; \
  } \
  __ftl_hd unsigned NAME##4(unsigned a, unsigned b) { \
    constexpr int N = 4; \
    return F; \
  }
#define __FTL_V(NAME, S, E) \
  __ftl_hd unsigned NAME##2(unsigned a, unsigned b) { \
    return __ftl_lanes<2, S>(a, b, [](int x, int y) { return E; }); \
  } \
  __ftl_hd unsigned NAME##4(unsigned a, unsigned b) { return __ftl_lanes<4, S>(a, b, [](int x, int y) { return E; }); }
#define __FTL_VU(NAME, OF, A, B) \
  __ftl_hd unsigned NAME##2(unsigned a) { return OF##2(A, B); } \
  __ftl_hd unsigned NAME##4(unsigned a) { return OF##4(A, B); }
__FTL_VT(__vadd, __ftl_vadd<N>(a, b))
__FTL_VT(__vsub, __ftl_vsub<N>(a, b))
__FTL_VT(__vaddss, __ftl_vaddss<N>(a, b))
__FTL_VT(__vaddus, __ftl_vaddus<N>(a, b))
__FTL_VT(__vsubss, __ftl_vsubss<N>(a, b))
__FTL_VT(__vsubus, __ftl_vsubus<N>(a, b))
__FTL_VT(__vabsdiffs, __ftl_vabsdiffs<N>(a, b))
__FTL_VT(__vabsdiffu, __ftl_vabsdiffu<N>(a, b))
__FTL_V(__vavgs, true, (x + y + (x + y >= 0)) >> 1)
__ftl_hd unsigned __vavgu2(unsigned a, unsigned b) { return (a | b) - ((a ^ b) >> 1 & 0x7fff7fffu); }
__ftl_hd unsigned __vavgu4(unsigned a, unsigned b) { return (a | b) - ((a ^ b) >> 1 & 0x7f7f7f7fu); }
__ftl_hd unsigned __vhaddu2(unsigned a, unsigned b) { return (a & b) + ((a ^ b) >> 1 & 0x7fff7fffu); }
__ftl_hd unsigned __vhaddu4(unsigned a, unsigned b) { return (a & b) + ((a ^ b) >> 1 & 0x7f7f7f7fu); }
__FTL_VT(__vmaxs, (__ftl_vmax<N, true>(a, b)))
__FTL_VT(__vmaxu, (__ftl_vmax<N, false>(a, b)))
__FTL_VT(__vmins, (__ftl_vmin<N, true>(a, b)))
__FTL_VT(__vminu, (__ftl_vmin<N, false>(a, b)))
__FTL_VU(__vneg, __vsub, 0u, a)
__FTL_VU(__vnegss, __vsubss, 0u, a)
__ftl_hd unsigned __vabs2(unsigned a) {
  const unsigned m = __ftl_spread<2>(a);
  return (a ^ m) + (m & 0x00010001u);
}
__ftl_hd unsigned __vabs4(unsigned a) {
  const unsigned m = __ftl_spread<4>(a);
  return (a ^ m) + (m & 0x01010101u);
}
__ftl_hd unsigned __vabsss2(unsigned a) {
  const unsigned r = __vabs2(a);
  return r - (r >> 15 & 0x00010001u);
}
__ftl_hd unsigned __vabsss4(unsigned a) {
  const unsigned r = __vabs4(a);
  return r - (r >> 7 & 0x01010101u);
}
#define __FTL_VC(NAME, M) __FTL_VT(__vcmp##NAME, M) __FTL_VT(__vset##NAME, (M) & (N == 2 ? 0x00010001u : 0x01010101u))
__FTL_VC(eq, ~__ftl_spread<N>(__ftl_vne<N>(a, b)))
__FTL_VC(ne, __ftl_spread<N>(__ftl_vne<N>(a, b)))
__FTL_VC(ges, (__ftl_vgem<N, true>(a, b)))
__FTL_VC(geu, (__ftl_vgem<N, false>(a, b)))
__FTL_VC(gts, ~(__ftl_vgem<N, true>(b, a)))
__FTL_VC(gtu, ~(__ftl_vgem<N, false>(b, a)))
__FTL_VC(les, (__ftl_vgem<N, true>(b, a)))
__FTL_VC(leu, (__ftl_vgem<N, false>(b, a)))
__FTL_VC(lts, ~(__ftl_vgem<N, true>(a, b)))
__FTL_VC(ltu, ~(__ftl_vgem<N, false>(a, b)))
#undef __FTL_VC
#undef __FTL_VT
#undef __FTL_VU
#undef __FTL_V
__ftl_hd unsigned __ftl_lane_sum(unsigned v, int n) {
  if (n == 4) v = (v & 0x00ff00ffu) + (v >> 8 & 0x00ff00ffu);
  return (v & 0xffffu) + (v >> 16);
}
__ftl_hd unsigned __vsads2(unsigned a, unsigned b) { return __ftl_lane_sum(__vabsdiffs2(a, b), 2); }
__ftl_hd unsigned __vsads4(unsigned a, unsigned b) { return __ftl_lane_sum(__vabsdiffs4(a, b), 4); }
__ftl_hd unsigned __vsadu2(unsigned a, unsigned b) { return __ftl_lane_sum(__vabsdiffu2(a, b), 2); }
__ftl_hd unsigned __vsadu4(unsigned a, unsigned b) { return __ftl_lane_sum(__vabsdiffu4(a, b), 4); }

#define __FTL_VI(M, OP) \
  __ftl_hd int __vi##M##_s32_relu(int a, int b) { \
    const int r = a OP b ? a : b; \
    return r < 0 ? 0 : r; \
  } \
  __ftl_hd unsigned __vi##M##_s16x2_relu(unsigned a, unsigned b) { return __vmaxs2(__v##M##s2(a, b), 0); } \
  __ftl_hd int __vi##M##3_s32(int a, int b, int c) { \
    const int r = a OP b ? a : b; \
    return r OP c ? r : c; \
  } \
  __ftl_hd int __vi##M##3_s32_relu(int a, int b, int c) { return __vi##M##_s32_relu(a OP b ? a : b, c); } \
  __ftl_hd unsigned __vi##M##3_u32(unsigned a, unsigned b, unsigned c) { \
    const unsigned r = a OP b ? a : b; \
    return r OP c ? r : c; \
  } \
  __ftl_hd unsigned __vi##M##3_s16x2(unsigned a, unsigned b, unsigned c) { return __v##M##s2(__v##M##s2(a, b), c); } \
  __ftl_hd unsigned __vi##M##3_s16x2_relu(unsigned a, unsigned b, unsigned c) { \
    return __vmaxs2(__vi##M##3_s16x2(a, b, c), 0); \
  } \
  __ftl_hd unsigned __vi##M##3_u16x2(unsigned a, unsigned b, unsigned c) { return __v##M##u2(__v##M##u2(a, b), c); } \
  __ftl_hd int __viadd##M##_s32(int a, int b, int c) { \
    const int r = (int)((unsigned)a + (unsigned)b); \
    return r OP c ? r : c; \
  } \
  __ftl_hd int __viadd##M##_s32_relu(int a, int b, int c) { \
    return __vi##M##_s32_relu((int)((unsigned)a + (unsigned)b), c); \
  } \
  __ftl_hd unsigned __viadd##M##_u32(unsigned a, unsigned b, unsigned c) { return a + b OP c ? a + b : c; } \
  __ftl_hd unsigned __viadd##M##_s16x2(unsigned a, unsigned b, unsigned c) { return __v##M##s2(__vadd2(a, b), c); } \
  __ftl_hd unsigned __viadd##M##_s16x2_relu(unsigned a, unsigned b, unsigned c) { \
    return __vmaxs2(__viadd##M##_s16x2(a, b, c), 0); \
  } \
  __ftl_hd unsigned __viadd##M##_u16x2(unsigned a, unsigned b, unsigned c) { return __v##M##u2(__vadd2(a, b), c); } \
  __ftl_hd int __vib##M##_s32(int a, int b, bool* p) { return (*p = a OP##= b) ? a : b; } \
  __ftl_hd unsigned __vib##M##_u32(unsigned a, unsigned b, bool* p) { return (*p = a OP##= b) ? a : b; } \
  __ftl_hd unsigned __vib##M##_s16x2(unsigned a, unsigned b, bool* hi, bool* lo) { \
    *hi = (short)(a >> 16) OP##= (short)(b >> 16); \
    *lo = (short)a OP##= (short)b; \
    return __v##M##s2(a, b); \
  } \
  __ftl_hd unsigned __vib##M##_u16x2(unsigned a, unsigned b, bool* hi, bool* lo) { \
    *hi = (a >> 16) OP##= (b >> 16); \
    *lo = (a & 0xffffu) OP##= (b & 0xffffu); \
    return __v##M##u2(a, b); \
  }
__FTL_VI(max, >)
__FTL_VI(min, <)
#undef __FTL_VI
