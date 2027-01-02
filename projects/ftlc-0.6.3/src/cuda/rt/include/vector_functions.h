// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "vector_types.h"
#ifdef __cplusplus

#define __FTL_MAKE(N, T) \
  __ftl_hd constexpr N##1 make_##N##1(T x) { return N##1{x}; } \
  __ftl_hd constexpr N##2 make_##N##2(T x, T y) { return N##2{x, y}; } \
  __ftl_hd constexpr N##3 make_##N##3(T x, T y, T z) { return N##3{x, y, z}; } \
  __ftl_hd constexpr N##4 make_##N##4(T x, T y, T z, T w) { return N##4{x, y, z, w}; }
__FTL_MAKE(char, signed char)
__FTL_MAKE(uchar, unsigned char)
__FTL_MAKE(short, short)
__FTL_MAKE(ushort, unsigned short)
__FTL_MAKE(int, int)
__FTL_MAKE(uint, unsigned int)
__FTL_MAKE(long, long)
__FTL_MAKE(ulong, unsigned long)
__FTL_MAKE(longlong, long long)
__FTL_MAKE(ulonglong, unsigned long long)
__FTL_MAKE(float, float)
__FTL_MAKE(double, double)
#undef __FTL_MAKE
#define __FTL_MAKE32(N, T) \
  __ftl_hd constexpr N##4_32a make_##N##4_32a(T x, T y, T z, T w) { return N##4_32a{x, y, z, w}; } \
  __ftl_hd constexpr N##4_16a make_##N##4_16a(T x, T y, T z, T w) { return N##4_16a{x, y, z, w}; }
__FTL_MAKE32(long, long)
__FTL_MAKE32(ulong, unsigned long)
__FTL_MAKE32(longlong, long long)
__FTL_MAKE32(ulonglong, unsigned long long)
__FTL_MAKE32(double, double)
#undef __FTL_MAKE32
#endif
