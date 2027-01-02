// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include "device_functions.h"
#include "driver_types.h"

extern "C" __device__ float __ftl_res1_f(float) __asm__("ptx-res1:") __FTL_PURE;
extern "C" __device__ float __ftl_res2_f(float) __asm__("ptx-res2:") __FTL_PURE;
extern "C" __device__ float __ftl_res3_f(float) __asm__("ptx-res3:") __FTL_PURE;
extern "C" __device__ int __ftl_res1_i(int) __asm__("ptx-res1:") __FTL_PURE;
extern "C" __device__ int __ftl_res2_i(int) __asm__("ptx-res2:") __FTL_PURE;
extern "C" __device__ int __ftl_res3_i(int) __asm__("ptx-res3:") __FTL_PURE;
extern "C" __device__ unsigned __ftl_res1_u(unsigned) __asm__("ptx-res1:") __FTL_PURE;
extern "C" __device__ unsigned __ftl_res2_u(unsigned) __asm__("ptx-res2:") __FTL_PURE;
extern "C" __device__ unsigned __ftl_res3_u(unsigned) __asm__("ptx-res3:") __FTL_PURE;

template <class T> struct __ftl_texel;
#define __FTL_TEXEL(T, C, B, ...) \
  template <> struct __ftl_texel<T> { \
    typedef C comp; \
    static __device__ __attribute__((always_inline)) T make(C a, C b, C c, C d) { return __VA_ARGS__; } \
  };
#define __FTL_TEXELS(N, B, C) \
  __FTL_TEXEL(B, C, B, (B)a) \
  __FTL_TEXEL(N##1, C, B, N##1{(B)a}) \
  __FTL_TEXEL(N##2, C, B, N##2{(B)a, (B)b}) \
  __FTL_TEXEL(N##4, C, B, N##4{(B)a, (B)b, (B)c, (B)d})
__FTL_TEXELS(char, signed char, int)
__FTL_TEXELS(uchar, unsigned char, unsigned)
__FTL_TEXELS(short, short, int)
__FTL_TEXELS(ushort, unsigned short, unsigned)
__FTL_TEXELS(int, int, int)
__FTL_TEXELS(uint, unsigned, unsigned)
__FTL_TEXELS(float, float, float)
__FTL_TEXEL(char, int, char, (char)a)
#undef __FTL_TEXELS
#undef __FTL_TEXEL

#define __FTL_TEX1(NAME, S, C, TY, OP, P, A, COORD, TAIL) \
  extern "C" __device__ C __ftl_##NAME##_##S P __asm__("ptx:" OP ".v4." TY " {%0, %r1, %r2, %r3}, [%1, {" COORD \
                                                       "}]" TAIL ";") __FTL_PURE; \
  __ftl_d void __ftl_##NAME(C* r, __FTL_UNPAREN P) { \
    r[0] = __ftl_##NAME##_##S A; \
    r[1] = __ftl_res1_##S(r[0]), r[2] = __ftl_res2_##S(r[0]), r[3] = __ftl_res3_##S(r[0]); \
  }
#define __FTL_UNPAREN(...) __VA_ARGS__
#define __FTL_TEX(NAME, OP, CT, P, A, COORD, TAIL) \
  __FTL_TEX1(NAME, f, float, "f32." CT, OP, P, A, COORD, TAIL) \
  __FTL_TEX1(NAME, i, int, "s32." CT, OP, P, A, COORD, TAIL) \
  __FTL_TEX1(NAME, u, unsigned, "u32." CT, OP, P, A, COORD, TAIL)
#define __FTL_FETCH(CALL) \
  typename __ftl_texel<T>::comp r[4]; \
  CALL; \
  return __ftl_texel<T>::make(r[0], r[1], r[2], r[3]);

typedef unsigned long long __ftl_tex;
__FTL_TEX(tex1Df, "tex.1d", "s32", (__ftl_tex t, int x), (t, x), "%2", "")
__FTL_TEX(tex1D, "tex.1d", "f32", (__ftl_tex t, float x), (t, x), "%2", "")
__FTL_TEX(tex2D, "tex.2d", "f32", (__ftl_tex t, float x, float y), (t, x, y), "%2, %3", "")
__FTL_TEX(tex3D, "tex.3d", "f32", (__ftl_tex t, float x, float y, float z), (t, x, y, z), "%2, %3, %4, %4", "")
__FTL_TEX(tex1DL, "tex.a1d", "f32", (__ftl_tex t, int l, float x), (t, l, x), "%2, %3", "")
__FTL_TEX(tex2DL, "tex.a2d", "f32", (__ftl_tex t, int l, float x, float y), (t, l, x, y), "%2, %3, %4, %4", "")
__FTL_TEX(texC, "tex.cube", "f32", (__ftl_tex t, float x, float y, float z), (t, x, y, z), "%2, %3, %4, %4", "")
__FTL_TEX(texCL, "tex.acube", "f32", (__ftl_tex t, int l, float x, float y, float z), (t, l, x, y, z),
          "%2, %3, %4, %5", "")
__FTL_TEX(tex1Dv, "tex.level.1d", "f32", (__ftl_tex t, float x, float v), (t, x, v), "%2", ", %3")
__FTL_TEX(tex2Dv, "tex.level.2d", "f32", (__ftl_tex t, float x, float y, float v), (t, x, y, v), "%2, %3", ", %4")
__FTL_TEX(tex3Dv, "tex.level.3d", "f32", (__ftl_tex t, float x, float y, float z, float v), (t, x, y, z, v),
          "%2, %3, %4, %4", ", %5")
__FTL_TEX(tex1DLv, "tex.level.a1d", "f32", (__ftl_tex t, int l, float x, float v), (t, l, x, v), "%2, %3", ", %4")
__FTL_TEX(tex2DLv, "tex.level.a2d", "f32", (__ftl_tex t, int l, float x, float y, float v), (t, l, x, y, v),
          "%2, %3, %4, %4", ", %5")
__FTL_TEX(texCv, "tex.level.cube", "f32", (__ftl_tex t, float x, float y, float z, float v), (t, x, y, z, v),
          "%2, %3, %4, %4", ", %5")
__FTL_TEX(texCLv, "tex.level.acube", "f32", (__ftl_tex t, int l, float x, float y, float z, float v),
          (t, l, x, y, z, v), "%2, %3, %4, %5", ", %6")
__FTL_TEX(tex1Dg, "tex.grad.1d", "f32", (__ftl_tex t, float x, float a, float b), (t, x, a, b), "%2", ", {%3}, {%4}")
__FTL_TEX(tex2Dg, "tex.grad.2d", "f32", (__ftl_tex t, float x, float y, float a, float b, float c, float d),
          (t, x, y, a, b, c, d), "%2, %3", ", {%4, %5}, {%6, %7}")
__FTL_TEX(tex2DLg, "tex.grad.a2d", "f32", (__ftl_tex t, int l, float x, float y, float a, float b, float c, float d),
          (t, l, x, y, a, b, c, d), "%2, %3, %4, %4", ", {%5, %6}, {%7, %8}")
__FTL_TEX(tex1DLg, "tex.grad.a1d", "f32", (__ftl_tex t, int l, float x, float a, float b), (t, l, x, a, b), "%2, %3",
          ", {%4}, {%5}")
__FTL_TEX(tex3Dg, "tex.grad.3d", "f32",
          (__ftl_tex t, float x, float y, float z, float a, float b, float c, float d, float e, float f),
          (t, x, y, z, a, b, c, d, e, f), "%2, %3, %4, %4", ", {%5, %6, %7, %7}, {%8, %9, %{10}, %{10}}")
__FTL_TEX(texCg, "tex.grad.cube", "f32",
          (__ftl_tex t, float x, float y, float z, float a, float b, float c, float d, float e, float f),
          (t, x, y, z, a, b, c, d, e, f), "%2, %3, %4, %4", ", {%5, %6, %7, %7}, {%8, %9, %{10}, %{10}}")
__FTL_TEX(texCLg, "tex.grad.acube", "f32",
          (__ftl_tex t, int l, float x, float y, float z, float a, float b, float c, float d, float e, float f),
          (t, l, x, y, z, a, b, c, d, e, f), "%2, %3, %4, %5", ", {%6, %7, %8, %8}, {%9, %{10}, %{11}, %{11}}")
__FTL_TEX(tld4r, "tld4.r.2d", "f32", (__ftl_tex t, float x, float y), (t, x, y), "%2, %3", "")
__FTL_TEX(tld4g, "tld4.g.2d", "f32", (__ftl_tex t, float x, float y), (t, x, y), "%2, %3", "")
__FTL_TEX(tld4b, "tld4.b.2d", "f32", (__ftl_tex t, float x, float y), (t, x, y), "%2, %3", "")
__FTL_TEX(tld4a, "tld4.a.2d", "f32", (__ftl_tex t, float x, float y), (t, x, y), "%2, %3", "")

template <class T> __ftl_d T tex1Dfetch(cudaTextureObject_t t, int x) { __FTL_FETCH(__ftl_tex1Df(r, t, x)) }
template <class T> __ftl_d T tex1D(cudaTextureObject_t t, float x) { __FTL_FETCH(__ftl_tex1D(r, t, x)) }
template <class T> __ftl_d T tex2D(cudaTextureObject_t t, float x, float y) { __FTL_FETCH(__ftl_tex2D(r, t, x, y)) }
template <class T> __ftl_d T tex3D(cudaTextureObject_t t, float x, float y, float z) {
  __FTL_FETCH(__ftl_tex3D(r, t, x, y, z))
}
template <class T> __ftl_d T tex1DLayered(cudaTextureObject_t t, float x, int layer) {
  __FTL_FETCH(__ftl_tex1DL(r, t, layer, x))
}
template <class T> __ftl_d T tex2DLayered(cudaTextureObject_t t, float x, float y, int layer) {
  __FTL_FETCH(__ftl_tex2DL(r, t, layer, x, y))
}
template <class T> __ftl_d T texCubemap(cudaTextureObject_t t, float x, float y, float z) {
  __FTL_FETCH(__ftl_texC(r, t, x, y, z))
}
template <class T> __ftl_d T texCubemapLayered(cudaTextureObject_t t, float x, float y, float z, int layer) {
  __FTL_FETCH(__ftl_texCL(r, t, layer, x, y, z))
}
template <class T> __ftl_d T tex1DLod(cudaTextureObject_t t, float x, float level) {
  __FTL_FETCH(__ftl_tex1Dv(r, t, x, level))
}
template <class T> __ftl_d T tex2DLod(cudaTextureObject_t t, float x, float y, float level) {
  __FTL_FETCH(__ftl_tex2Dv(r, t, x, y, level))
}
template <class T> __ftl_d T tex3DLod(cudaTextureObject_t t, float x, float y, float z, float level) {
  __FTL_FETCH(__ftl_tex3Dv(r, t, x, y, z, level))
}
template <class T> __ftl_d T tex1DLayeredLod(cudaTextureObject_t t, float x, int layer, float level) {
  __FTL_FETCH(__ftl_tex1DLv(r, t, layer, x, level))
}
template <class T> __ftl_d T tex2DLayeredLod(cudaTextureObject_t t, float x, float y, int layer, float level) {
  __FTL_FETCH(__ftl_tex2DLv(r, t, layer, x, y, level))
}
template <class T> __ftl_d T texCubemapLod(cudaTextureObject_t t, float x, float y, float z, float level) {
  __FTL_FETCH(__ftl_texCv(r, t, x, y, z, level))
}
template <class T>
__ftl_d T texCubemapLayeredLod(cudaTextureObject_t t, float x, float y, float z, int layer, float level) {
  __FTL_FETCH(__ftl_texCLv(r, t, layer, x, y, z, level))
}
template <class T> __ftl_d T tex1DGrad(cudaTextureObject_t t, float x, float dx, float dy) {
  __FTL_FETCH(__ftl_tex1Dg(r, t, x, dx, dy))
}
template <class T> __ftl_d T tex2DGrad(cudaTextureObject_t t, float x, float y, float2 dx, float2 dy) {
  __FTL_FETCH(__ftl_tex2Dg(r, t, x, y, dx.x, dx.y, dy.x, dy.y))
}
template <class T>
__ftl_d T tex2DLayeredGrad(cudaTextureObject_t t, float x, float y, int layer, float2 dx, float2 dy) {
  __FTL_FETCH(__ftl_tex2DLg(r, t, layer, x, y, dx.x, dx.y, dy.x, dy.y))
}
template <class T> __ftl_d T tex1DLayeredGrad(cudaTextureObject_t t, float x, int layer, float dx, float dy) {
  __FTL_FETCH(__ftl_tex1DLg(r, t, layer, x, dx, dy))
}
template <class T> __ftl_d T tex3DGrad(cudaTextureObject_t t, float x, float y, float z, float4 dx, float4 dy) {
  __FTL_FETCH(__ftl_tex3Dg(r, t, x, y, z, dx.x, dx.y, dx.z, dy.x, dy.y, dy.z))
}
template <class T> __ftl_d T texCubemapGrad(cudaTextureObject_t t, float x, float y, float z, float4 dx, float4 dy) {
  __FTL_FETCH(__ftl_texCg(r, t, x, y, z, dx.x, dx.y, dx.z, dy.x, dy.y, dy.z))
}
template <class T>
__ftl_d T texCubemapLayeredGrad(cudaTextureObject_t t, float x, float y, float z, int layer, float4 dx, float4 dy) {
  __FTL_FETCH(__ftl_texCLg(r, t, layer, x, y, z, dx.x, dx.y, dx.z, dy.x, dy.y, dy.z))
}
template <class T> __ftl_d T tex2Dgather(cudaTextureObject_t t, float x, float y, int comp = 0) {
  __FTL_FETCH(comp == 0 ? __ftl_tld4r(r, t, x, y)
              : comp == 1 ? __ftl_tld4g(r, t, x, y)
              : comp == 2 ? __ftl_tld4b(r, t, x, y)
              : __ftl_tld4a(r, t, x, y))
}
template <class T> __ftl_d void tex1Dfetch(T* p, cudaTextureObject_t t, int x) { *p = tex1Dfetch<T>(t, x); }
template <class T> __ftl_d void tex1D(T* p, cudaTextureObject_t t, float x) { *p = tex1D<T>(t, x); }
template <class T> __ftl_d void tex2D(T* p, cudaTextureObject_t t, float x, float y) { *p = tex2D<T>(t, x, y); }
template <class T> __ftl_d void tex3D(T* p, cudaTextureObject_t t, float x, float y, float z) {
  *p = tex3D<T>(t, x, y, z);
}
template <class T, class... A> __ftl_d void tex1DLod(T* p, cudaTextureObject_t t, A... a) { *p = tex1DLod<T>(t, a...); }
template <class T, class... A> __ftl_d void tex2DLod(T* p, cudaTextureObject_t t, A... a) { *p = tex2DLod<T>(t, a...); }
template <class T, class... A> __ftl_d void tex3DLod(T* p, cudaTextureObject_t t, A... a) { *p = tex3DLod<T>(t, a...); }
template <class T, class... A> __ftl_d void tex1DLayered(T* p, cudaTextureObject_t t, A... a) {
  *p = tex1DLayered<T>(t, a...);
}
template <class T, class... A> __ftl_d void tex2DLayered(T* p, cudaTextureObject_t t, A... a) {
  *p = tex2DLayered<T>(t, a...);
}
template <class T, class... A> __ftl_d void texCubemap(T* p, cudaTextureObject_t t, A... a) {
  *p = texCubemap<T>(t, a...);
}
template <class T, class... A> __ftl_d void texCubemapLayered(T* p, cudaTextureObject_t t, A... a) {
  *p = texCubemapLayered<T>(t, a...);
}
template <class T, class... A> __ftl_d void tex1DLayeredLod(T* p, cudaTextureObject_t t, A... a) {
  *p = tex1DLayeredLod<T>(t, a...);
}
template <class T, class... A> __ftl_d void tex2DLayeredLod(T* p, cudaTextureObject_t t, A... a) {
  *p = tex2DLayeredLod<T>(t, a...);
}
template <class T, class... A> __ftl_d void texCubemapLod(T* p, cudaTextureObject_t t, A... a) {
  *p = texCubemapLod<T>(t, a...);
}
template <class T, class... A> __ftl_d void texCubemapLayeredLod(T* p, cudaTextureObject_t t, A... a) {
  *p = texCubemapLayeredLod<T>(t, a...);
}
template <class T, class... A> __ftl_d void tex1DGrad(T* p, cudaTextureObject_t t, A... a) {
  *p = tex1DGrad<T>(t, a...);
}
template <class T, class... A> __ftl_d void tex2DGrad(T* p, cudaTextureObject_t t, A... a) {
  *p = tex2DGrad<T>(t, a...);
}
template <class T, class... A> __ftl_d void tex3DGrad(T* p, cudaTextureObject_t t, A... a) {
  *p = tex3DGrad<T>(t, a...);
}
template <class T, class... A> __ftl_d void tex1DLayeredGrad(T* p, cudaTextureObject_t t, A... a) {
  *p = tex1DLayeredGrad<T>(t, a...);
}
template <class T, class... A> __ftl_d void tex2DLayeredGrad(T* p, cudaTextureObject_t t, A... a) {
  *p = tex2DLayeredGrad<T>(t, a...);
}
template <class T, class... A> __ftl_d void texCubemapGrad(T* p, cudaTextureObject_t t, A... a) {
  *p = texCubemapGrad<T>(t, a...);
}
template <class T, class... A> __ftl_d void texCubemapLayeredGrad(T* p, cudaTextureObject_t t, A... a) {
  *p = texCubemapLayeredGrad<T>(t, a...);
}
template <class T, class... A> __ftl_d void tex2Dgather(T* p, cudaTextureObject_t t, A... a) {
  *p = tex2Dgather<T>(t, a...);
}

template <class T> struct __ftl_surfel;
#define __FTL_SURFELS(N, B, R, W) \
  template <> struct __ftl_surfel<B> { typedef B base; typedef R reg; static constexpr int n = 1, bits = W; }; \
  template <> struct __ftl_surfel<N##1> { typedef B base; typedef R reg; static constexpr int n = 1, bits = W; }; \
  template <> struct __ftl_surfel<N##2> { typedef B base; typedef R reg; static constexpr int n = 2, bits = W; }; \
  template <> struct __ftl_surfel<N##4> { typedef B base; typedef R reg; static constexpr int n = 4, bits = W; };
__FTL_SURFELS(char, signed char, unsigned, 8)
__FTL_SURFELS(uchar, unsigned char, unsigned, 8)
__FTL_SURFELS(short, short, unsigned, 16)
__FTL_SURFELS(ushort, unsigned short, unsigned, 16)
__FTL_SURFELS(int, int, unsigned, 32)
__FTL_SURFELS(uint, unsigned, unsigned, 32)
__FTL_SURFELS(float, float, unsigned, 32)
__FTL_SURFELS(longlong, long long, unsigned long long, 64)
__FTL_SURFELS(ulonglong, unsigned long long, unsigned long long, 64)
template <> struct __ftl_surfel<char> {
  typedef char base;
  typedef unsigned reg;
  static constexpr int n = 1, bits = 8;
};
#undef __FTL_SURFELS

#define __FTL_SURF_RW(NAME, GEO, P, COORD, V, W, RT, MODE) \
  __FTL_PTX(__ftl_surfreg_##W, __ftl_suld_##NAME##_##V##_##W##_##MODE, \
            (int, int, int, int, __ftl_tex s, __FTL_UNPAREN P), __FTL_LD_##V(W, RT, "suld.b." GEO, COORD, #MODE)) \
  __FTL_PTX(void, __ftl_sust_##NAME##_##V##_##W##_##MODE, \
            (__ftl_surfreg_##W a, __ftl_surfreg_##W b, __ftl_surfreg_##W c, __ftl_surfreg_##W d, __ftl_tex s, \
             __FTL_UNPAREN P), \
            __FTL_ST_##V(W, RT, "sust.b." GEO, COORD, #MODE))
typedef unsigned __ftl_surfreg_8;
typedef unsigned __ftl_surfreg_16;
typedef unsigned __ftl_surfreg_32;
typedef unsigned long long __ftl_surfreg_64;
extern "C" __device__ unsigned long long __ftl_res1_l(unsigned long long r) __asm__("ptx-res1:") __FTL_PURE;
__ftl_d unsigned long long __ftl_res1_u(unsigned long long r) { return __ftl_res1_l(r); }
__ftl_d unsigned long long __ftl_res2_u(unsigned long long) { return 0; }
__ftl_d unsigned long long __ftl_res3_u(unsigned long long) { return 0; }
#define __FTL_SO_8(R, A) "cvt.u32.u16 " R ", " A "; "
#define __FTL_SO_16(R, A) "cvt.u32.u16 " R ", " A "; "
#define __FTL_SO_32(R, A) "mov.b32 " R ", " A "; "
#define __FTL_SO_64(R, A) "mov.b64 " R ", " A "; "
#define __FTL_SI_8(A, R) "mov.b32 {" A ", _}, " R "; "
#define __FTL_SI_16(A, R) "mov.b32 {" A ", _}, " R "; "
#define __FTL_SI_32(A, R) "mov.b32 " A ", " R "; "
#define __FTL_SI_64(A, R) "mov.b64 " A ", " R "; "
#define __FTL_LD_1(W, RT, OP, COORD, M) \
  "{ .reg ." RT " a; " OP ".b" #W "." M " {a}, [%5, {" COORD "}]; " __FTL_SO_##W("%0", "a") "}"
#define __FTL_ST_1(W, RT, OP, COORD, M) \
  "{ .reg ." RT " a; " __FTL_SI_##W("a", "%1") OP ".b" #W "." M " [%5, {" COORD "}], {a}; }"
#define __FTL_LD_2(W, RT, OP, COORD, M) \
  "{ .reg ." RT " a, b; " OP ".v2.b" #W "." M " {a, b}, [%5, {" COORD "}]; " __FTL_SO_##W("%0", "a") \
      __FTL_SO_##W("%r1", "b") "}"
#define __FTL_ST_2(W, RT, OP, COORD, M) \
  "{ .reg ." RT " a, b; " __FTL_SI_##W("a", "%1") __FTL_SI_##W("b", "%2") OP ".v2.b" #W "." M " [%5, {" COORD \
                                                                             "}], {a, b}; }"
#define __FTL_LD_4(W, RT, OP, COORD, M) \
  "{ .reg ." RT " a, b, c, d; " OP ".v4.b" #W "." M " {a, b, c, d}, [%5, {" COORD "}]; " \
  __FTL_SO_##W("%0", "a") __FTL_SO_##W("%r1", "b") __FTL_SO_##W("%r2", "c") __FTL_SO_##W("%r3", "d") "}"
#define __FTL_ST_4(W, RT, OP, COORD, M) \
  "{ .reg ." RT " a, b, c, d; " __FTL_SI_##W("a", "%1") __FTL_SI_##W("b", "%2") __FTL_SI_##W("c", "%3") \
      __FTL_SI_##W("d", "%4") OP ".v4.b" #W "." M " [%5, {" COORD "}], {a, b, c, d}; }"
template <class T> struct __ftl_surfparts {
  typedef typename __ftl_surfel<T>::base base;
  base c[__ftl_surfel<T>::n];
};
template <int W, class B> __ftl_d auto __ftl_to_surf(B v) {
  if constexpr (W == 8) return (unsigned)__builtin_bit_cast(unsigned char, v);
  else if constexpr (W == 16) return (unsigned)__builtin_bit_cast(unsigned short, v);
  else if constexpr (W == 32) return __builtin_bit_cast(unsigned, v);
  else return __builtin_bit_cast(unsigned long long, v);
}
template <int W, class B, class R> __ftl_d B __ftl_from_surf(R v) {
  if constexpr (W == 8) return __builtin_bit_cast(B, (unsigned char)v);
  else if constexpr (W == 16) return __builtin_bit_cast(B, (unsigned short)v);
  else if constexpr (W == 32) return __builtin_bit_cast(B, (unsigned)v);
  else return __builtin_bit_cast(B, (unsigned long long)v);
}
#define __FTL_SURF_WIDTHS(NAME, GEO, P, COORD, MODE) \
  __FTL_SURF_RW(NAME, GEO, P, COORD, 1, 8, "b16", MODE) __FTL_SURF_RW(NAME, GEO, P, COORD, 1, 16, "b16", MODE) \
  __FTL_SURF_RW(NAME, GEO, P, COORD, 1, 32, "b32", MODE) __FTL_SURF_RW(NAME, GEO, P, COORD, 1, 64, "b64", MODE) \
  __FTL_SURF_RW(NAME, GEO, P, COORD, 2, 8, "b16", MODE) __FTL_SURF_RW(NAME, GEO, P, COORD, 2, 16, "b16", MODE) \
  __FTL_SURF_RW(NAME, GEO, P, COORD, 2, 32, "b32", MODE) __FTL_SURF_RW(NAME, GEO, P, COORD, 2, 64, "b64", MODE) \
  __FTL_SURF_RW(NAME, GEO, P, COORD, 4, 8, "b16", MODE) __FTL_SURF_RW(NAME, GEO, P, COORD, 4, 16, "b16", MODE) \
  __FTL_SURF_RW(NAME, GEO, P, COORD, 4, 32, "b32", MODE)
#define __FTL_SURF_PICK(OP, NAME, ...) \
  constexpr int n = __ftl_surfel<T>::n, w = __ftl_surfel<T>::bits; \
  if (mode == cudaBoundaryModeTrap) { __FTL_SURF_PICK1(OP, NAME, trap, __VA_ARGS__) } \
  else if (mode == cudaBoundaryModeClamp) { __FTL_SURF_PICK1(OP, NAME, clamp, __VA_ARGS__) } \
  else { __FTL_SURF_PICK1(OP, NAME, zero, __VA_ARGS__) }
#define __FTL_SURF_CASE(OP, NAME, V, W, MODE, ...) \
  if constexpr (n == V && w == W) { __FTL_SURF_##OP(V, W, __ftl_##OP##_##NAME##_##V##_##W##_##MODE, __VA_ARGS__) }
#define __FTL_SURF_suld(V, W, CALL, ...) \
  const auto r = CALL(0, 0, 0, 0, __VA_ARGS__); \
  p.c[0] = __ftl_from_surf<W, base>(r); \
  if constexpr (V > 1) p.c[1] = __ftl_from_surf<W, base>(__ftl_res1_u(r)); \
  if constexpr (V > 2) \
    p.c[2] = __ftl_from_surf<W, base>(__ftl_res2_u(r)), p.c[3] = __ftl_from_surf<W, base>(__ftl_res3_u(r));
#define __FTL_SURF_sust(V, W, CALL, ...) \
  CALL(__ftl_to_surf<W>(p.c[0]), __ftl_to_surf<W>(p.c[V > 1 ? 1 : 0]), __ftl_to_surf<W>(p.c[V > 2 ? 2 : 0]), \
       __ftl_to_surf<W>(p.c[V > 2 ? 3 : 0]), __VA_ARGS__);
#define __FTL_SURF_PICK1(OP, NAME, MODE, ...) \
  __FTL_SURF_CASE(OP, NAME, 1, 8, MODE, __VA_ARGS__) __FTL_SURF_CASE(OP, NAME, 1, 16, MODE, __VA_ARGS__) \
  __FTL_SURF_CASE(OP, NAME, 1, 32, MODE, __VA_ARGS__) __FTL_SURF_CASE(OP, NAME, 1, 64, MODE, __VA_ARGS__) \
  __FTL_SURF_CASE(OP, NAME, 2, 8, MODE, __VA_ARGS__) __FTL_SURF_CASE(OP, NAME, 2, 16, MODE, __VA_ARGS__) \
  __FTL_SURF_CASE(OP, NAME, 2, 32, MODE, __VA_ARGS__) __FTL_SURF_CASE(OP, NAME, 2, 64, MODE, __VA_ARGS__) \
  __FTL_SURF_CASE(OP, NAME, 4, 8, MODE, __VA_ARGS__) __FTL_SURF_CASE(OP, NAME, 4, 16, MODE, __VA_ARGS__) \
  __FTL_SURF_CASE(OP, NAME, 4, 32, MODE, __VA_ARGS__)
#define __FTL_SURF(NAME, PUBLIC, GEO, P, A, COORD, ORDER) \
  __FTL_SURF_WIDTHS(NAME, GEO, P, COORD, trap) \
  __FTL_SURF_WIDTHS(NAME, GEO, P, COORD, clamp) \
  __FTL_SURF_WIDTHS(NAME, GEO, P, COORD, zero) \
  template <class T> __ftl_d T PUBLIC##read(cudaSurfaceObject_t s, __FTL_UNPAREN A, \
                                            cudaSurfaceBoundaryMode mode = cudaBoundaryModeTrap) { \
    typedef typename __ftl_surfel<T>::base base; \
    __ftl_surfparts<T> p; \
    __FTL_SURF_PICK(suld, NAME, s, __FTL_UNPAREN ORDER) \
    return __builtin_bit_cast(T, p); \
  } \
  template <class T> __ftl_d void PUBLIC##read(T* p, cudaSurfaceObject_t s, __FTL_UNPAREN A, \
                                               cudaSurfaceBoundaryMode mode = cudaBoundaryModeTrap) { \
    *p = PUBLIC##read<T>(s, __FTL_UNPAREN ORDER, mode); \
  } \
  template <class T> __ftl_d void PUBLIC##write(T v, cudaSurfaceObject_t s, __FTL_UNPAREN A, \
                                                cudaSurfaceBoundaryMode mode = cudaBoundaryModeTrap) { \
    const __ftl_surfparts<T> p = __builtin_bit_cast(__ftl_surfparts<T>, v); \
    __FTL_SURF_PICK(sust, NAME, s, __FTL_UNPAREN ORDER) \
  }
__FTL_SURF(s1d, surf1D, "1d", (int x), (int x), "%6", (x))
__FTL_SURF(s2d, surf2D, "2d", (int x, int y), (int x, int y), "%6, %7", (x, y))
__FTL_SURF(s3d, surf3D, "3d", (int x, int y, int z), (int x, int y, int z), "%6, %7, %8, %8", (x, y, z))
__FTL_SURF(a1d, surf1DLayered, "a1d", (int x, int layer), (int x, int layer), "%7, %6", (x, layer))
__FTL_SURF(a2d, surf2DLayered, "a2d", (int x, int y, int layer), (int x, int y, int layer), "%8, %6, %7, %7",
           (x, y, layer))
__FTL_SURF(aCube, surfCubemapLayered, "a2d", (int x, int y, int layerface), (int x, int y, int layerface),
           "%8, %6, %7, %7", (x, y, layerface))
template <class T> __ftl_d T surfCubemapread(cudaSurfaceObject_t s, int x, int y, int face,
                                             cudaSurfaceBoundaryMode m = cudaBoundaryModeTrap) {
  return surf2DLayeredread<T>(s, x, y, face, m);
}
template <class Pixel>
__ftl_d void surfCubemapread(Pixel* pixel, cudaSurfaceObject_t surface, int column, int row, int face,
                             cudaSurfaceBoundaryMode mode = cudaBoundaryModeTrap) {
  *pixel = surfCubemapread<Pixel>(surface, column, row, face, mode);
}
template <class T> __ftl_d void surfCubemapwrite(T v, cudaSurfaceObject_t s, int x, int y, int face,
                                                 cudaSurfaceBoundaryMode m = cudaBoundaryModeTrap) {
  surf2DLayeredwrite<T>(v, s, x, y, face, m);
}
#undef __FTL_SURF
#undef __FTL_TEX
#undef __FTL_TEX1
