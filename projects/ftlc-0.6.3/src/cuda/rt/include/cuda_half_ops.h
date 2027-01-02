// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include "device_functions.h"

#ifdef __CUDA_ARCH__
#define __FTL_N1(N, OP) \
  __FTL_PTXC(unsigned, __ftl_##N, (unsigned a), "{ .reg .b16 a; mov.b32 {a, _}, %1; " OP " a, a; mov.b32 %0, {a, 0}; }")
#define __FTL_N2(N, OP) \
  __FTL_PTXC(unsigned, __ftl_##N, (unsigned a, unsigned b), \
             "{ .reg .b16 a, b; mov.b32 {a, _}, %1; mov.b32 {b, _}, %2; " OP " a, a, b; mov.b32 %0, {a, 0}; }")
#define __FTL_N3(N, OP) \
  __FTL_PTXC(unsigned, __ftl_##N, (unsigned a, unsigned b, unsigned c), \
             "{ .reg .b16 a, b, c; mov.b32 {a, _}, %1; mov.b32 {b, _}, %2; mov.b32 {c, _}, %3; " \
             OP " a, a, b, c; mov.b32 %0, {a, 0}; }")
#define __FTL_P2(N, OP) \
  __FTL_PTXC(unsigned, __ftl_##N, (unsigned a, unsigned b), \
             "{ .reg .b32 a, b; mov.b32 a, %1; mov.b32 b, %2; " OP " %0, a, b; }")
#define __FTL_P3(N, OP) \
  __FTL_PTXC(unsigned, __ftl_##N, (unsigned a, unsigned b, unsigned c), \
             "{ .reg .b32 a, b, c; mov.b32 a, %1; mov.b32 b, %2; mov.b32 c, %3; " OP " %0, a, b, c; }")
#define __FTL_NCMP(P, T, C) \
  __FTL_PTXC(bool, __ftl_##P##_##C, (unsigned a, unsigned b), \
             "{ .reg .b16 a, b; .reg .pred p; mov.b32 {a, _}, %1; mov.b32 {b, _}, %2; " \
             "setp." #C "." T " p, a, b; selp.b32 %0, 1, 0, p; }") \
  __FTL_P2(P##2_##C, "set." #C "." T "x2." T "x2") \
  __FTL_P2(P##m_##C, "set." #C ".u32." T "x2") \
  __FTL_PTXC(bool, __ftl_##P##b_##C, (unsigned a, unsigned b), \
             "{ .reg .b32 a, b; .reg .pred p, q; mov.b32 a, %1; mov.b32 b, %2; " \
             "setp." #C "." T "x2 p|q, a, b; and.pred p, p, q; selp.b32 %0, 1, 0, p; }")
#define __FTL_NCMPS(P, T) \
  __FTL_NCMP(P, T, eq) __FTL_NCMP(P, T, ne) __FTL_NCMP(P, T, lt) \
  __FTL_NCMP(P, T, le) __FTL_NCMP(P, T, gt) __FTL_NCMP(P, T, ge) \
  __FTL_NCMP(P, T, equ) __FTL_NCMP(P, T, neu) __FTL_NCMP(P, T, ltu) \
  __FTL_NCMP(P, T, leu) __FTL_NCMP(P, T, gtu) __FTL_NCMP(P, T, geu) \
  __FTL_NCMP(P, T, nan)
#define __FTL_WCMP(P, C) \
  __FTL_PTXC(bool, __ftl_##P##_##C, (unsigned a, unsigned b), \
             "{ .reg .b16 a, b; .reg .b32 x, y; .reg .pred p; mov.b32 {a, _}, %1; mov.b32 {b, _}, %2; " \
             "mov.b32 x, {0, a}; mov.b32 y, {0, b}; setp." #C ".f32 p, x, y; selp.b32 %0, 1, 0, p; }") \
  __FTL_WCMP2(P##2_##C, "set." #C ".f32.f32") \
  __FTL_WCMP2(P##m_##C, "set." #C ".u32.f32") \
  __FTL_PTXC(bool, __ftl_##P##b_##C, (unsigned a, unsigned b), \
             "{ .reg .b32 x, y; .reg .pred p; shl.b32 x, %1, 16; shl.b32 y, %2, 16; setp." #C ".f32 p, x, y; " \
             "and.b32 x, %1, 0xffff0000; and.b32 y, %2, 0xffff0000; " \
             "setp." #C ".and.f32 p, x, y, p; selp.b32 %0, 1, 0, p; }")
#define __FTL_WCMP2(N, OP) \
  __FTL_PTXC(unsigned, __ftl_##N, (unsigned a, unsigned b), \
             "{ .reg .b32 x, y, z; .reg .b16 l, h; " \
             "shl.b32 x, %1, 16; shl.b32 y, %2, 16; " OP " z, x, y; mov.b32 {_, l}, z; " \
             "and.b32 x, %1, 0xffff0000; and.b32 y, %2, 0xffff0000; " OP " z, x, y; mov.b32 {_, h}, z; " \
             "mov.b32 %0, {l, h}; }")
#define __FTL_WCMPS(P) \
  __FTL_WCMP(P, eq) __FTL_WCMP(P, ne) __FTL_WCMP(P, lt) __FTL_WCMP(P, le) __FTL_WCMP(P, gt) __FTL_WCMP(P, ge) \
  __FTL_WCMP(P, equ) __FTL_WCMP(P, neu) __FTL_WCMP(P, ltu) __FTL_WCMP(P, leu) __FTL_WCMP(P, gtu) __FTL_WCMP(P, geu) \
  __FTL_WCMP(P, nan)
#define __FTL_NCMADD(N, T) \
  __FTL_PTXC(unsigned, __ftl_##N, (unsigned a, unsigned b, unsigned c), \
             "{ .reg .b16 a, i, b, j, c, k; mov.b32 {a, i}, %1; mov.b32 {b, j}, %2; mov.b32 {c, k}, %3; " \
             "fma.rn." T " c, a, b, c; fma.rn." T " k, a, j, k; fma.rn." T " k, i, b, k; " \
             "neg." T " i, i; fma.rn." T " c, i, j, c; mov.b32 %0, {c, k}; }")
#define __FTL_N2I(M, R) \
  __FTL_PTXC(int, __ftl_f2i_##M, (float v), "cvt." R ".s32.f32 %0, %1;") \
  __FTL_PTXC(unsigned, __ftl_f2u_##M, (float v), "cvt." R ".u32.f32 %0, %1;") \
  __FTL_PTXC(int, __ftl_h2i_##M, (unsigned v), "{ .reg .b16 h; mov.b32 {h, _}, %1; cvt." R ".s32.f16 %0, h; }") \
  __FTL_PTXC(unsigned, __ftl_h2u_##M, (unsigned v), "{ .reg .b16 h; mov.b32 {h, _}, %1; cvt." R ".u32.f16 %0, h; }")
__FTL_N2I(rn, "rni") __FTL_N2I(rz, "rzi") __FTL_N2I(ru, "rpi") __FTL_N2I(rd, "rmi")
#undef __FTL_N2I
__ftl_hd int __ftl_clamp(int v, int low, int high) { return v < low ? low : v > high ? high : v; }
__FTL_PTXC(float, __ftl_n_lg2, (float a), "lg2.approx.f32 %0, %1;")
__FTL_PTXC(float, __ftl_n_ex2, (float a), "ex2.approx.f32 %0, %1;")
__FTL_PTXC(float, __ftl_n_sqrt, (float a), "sqrt.approx.f32 %0, %1;")
__FTL_PTXC(float, __ftl_n_rsqrt, (float a), "rsqrt.approx.f32 %0, %1;")
__FTL_PTXC(float, __ftl_n_rcp, (float a), "rcp.approx.f32 %0, %1;")
__FTL_PTXC(float, __ftl_n_ex2_ftz, (float a), "ex2.approx.ftz.f32 %0, %1;")
__FTL_PTXC(float, __ftl_n_sqrt_ftz, (float a), "sqrt.approx.ftz.f32 %0, %1;")
__FTL_PTXC(float, __ftl_n_rsqrt_ftz, (float a), "rsqrt.approx.ftz.f32 %0, %1;")
__FTL_PTXC(float, __ftl_n_rcp_ftz, (float a), "rcp.approx.ftz.f32 %0, %1;")
#if __CUDA_ARCH__ >= 750
__FTL_PTXC(float, __ftl_n_tanh, (float a), "tanh.approx.f32 %0, %1;")
#endif
__FTL_PTXC(float, __ftl_i2f_rz, (int v), "cvt.rz.f32.s32 %0, %1;")
__FTL_PTXC(float, __ftl_u2f_rz, (unsigned v), "cvt.rz.f32.u32 %0, %1;")
__FTL_PTXC(float, __ftl_d2f_rz, (double v), "cvt.rz.f32.f64 %0, %1;")
#endif
