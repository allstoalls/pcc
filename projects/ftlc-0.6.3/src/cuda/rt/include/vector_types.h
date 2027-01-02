// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "host_defines.h"

#ifdef __cplusplus
#define __FTL_VDEF(N)
#else
#define __FTL_VDEF(N) typedef struct N N;
#endif
#define __FTL_VEC(N, T, A2, A4) \
  __FTL_VDEF(N##1) struct N##1 { T x; }; \
  __FTL_VDEF(N##2) struct __attribute__((aligned(A2))) N##2 { T x, y; }; \
  __FTL_VDEF(N##3) struct N##3 { T x, y, z; }; \
  __FTL_VDEF(N##4) struct __attribute__((aligned(A4))) N##4 { T x, y, z, w; };
__FTL_VEC(char, signed char, 2, 4)
__FTL_VEC(uchar, unsigned char, 2, 4)
__FTL_VEC(short, short, 4, 8)
__FTL_VEC(ushort, unsigned short, 4, 8)
__FTL_VEC(int, int, 8, 16)
__FTL_VEC(uint, unsigned int, 8, 16)
__FTL_VEC(long, long, 16, 16)
__FTL_VEC(ulong, unsigned long, 16, 16)
__FTL_VEC(longlong, long long, 16, 16)
__FTL_VEC(ulonglong, unsigned long long, 16, 16)
__FTL_VEC(float, float, 8, 16)
__FTL_VEC(double, double, 16, 16)
#undef __FTL_VEC
#define __FTL_V32(N, T) \
  __FTL_VDEF(N##4_16a) struct __attribute__((aligned(16))) N##4_16a { T x, y, z, w; }; \
  __FTL_VDEF(N##4_32a) struct __attribute__((aligned(32))) N##4_32a { T x, y, z, w; };
__FTL_V32(long, long)
__FTL_V32(ulong, unsigned long)
__FTL_V32(longlong, long long)
__FTL_V32(ulonglong, unsigned long long)
__FTL_V32(double, double)
#undef __FTL_V32

struct dim3 {
  unsigned int x, y, z;
#ifdef __cplusplus
  __host__ __device__ constexpr dim3(unsigned int vx = 1, unsigned int vy = 1, unsigned int vz = 1)
      : x(vx), y(vy), z(vz) {}
  __host__ __device__ constexpr dim3(uint3 v) : x(v.x), y(v.y), z(v.z) {}
  __host__ __device__ constexpr operator uint3() const { return uint3{x, y, z}; }
#endif
};
#ifndef __cplusplus
typedef struct dim3 dim3;
#endif
