// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "driver_types.h"

extern "C" struct cudaChannelFormatDesc cudaCreateChannelDesc(int x, int y, int z, int w, enum cudaChannelFormatKind f);

template <class T> inline cudaChannelFormatDesc cudaCreateChannelDesc() {
  return cudaCreateChannelDesc(0, 0, 0, 0, cudaChannelFormatKindNone);
}
#define __FTL_CD(T, X, Y, Z, W, K) \
  template <> inline cudaChannelFormatDesc cudaCreateChannelDesc<T>() { \
    return cudaCreateChannelDesc(X, Y, Z, W, cudaChannelFormatKind##K); \
  }
#define __FTL_CDS(N, T, B, K) \
  __FTL_CD(T, B, 0, 0, 0, K) __FTL_CD(N##1, B, 0, 0, 0, K) __FTL_CD(N##2, B, B, 0, 0, K) __FTL_CD(N##4, B, B, B, B, K)
__FTL_CD(char, 8, 0, 0, 0, Signed)
__FTL_CDS(char, signed char, 8, Signed)
__FTL_CDS(uchar, unsigned char, 8, Unsigned)
__FTL_CDS(short, short, 16, Signed)
__FTL_CDS(ushort, unsigned short, 16, Unsigned)
__FTL_CDS(int, int, 32, Signed)
__FTL_CDS(uint, unsigned, 32, Unsigned)
__FTL_CDS(float, float, 32, Float)
#undef __FTL_CD
#undef __FTL_CDS
inline cudaChannelFormatDesc cudaCreateChannelDescNV12() {
  return cudaCreateChannelDesc(8, 8, 8, 0, cudaChannelFormatKindNV12);
}
inline cudaChannelFormatDesc cudaCreateChannelDescHalf() {
  return cudaCreateChannelDesc(16, 0, 0, 0, cudaChannelFormatKindFloat);
}
inline cudaChannelFormatDesc cudaCreateChannelDescHalf1() {
  return cudaCreateChannelDesc(16, 0, 0, 0, cudaChannelFormatKindFloat);
}
inline cudaChannelFormatDesc cudaCreateChannelDescHalf2() {
  return cudaCreateChannelDesc(16, 16, 0, 0, cudaChannelFormatKindFloat);
}
inline cudaChannelFormatDesc cudaCreateChannelDescHalf4() {
  return cudaCreateChannelDesc(16, 16, 16, 16, cudaChannelFormatKindFloat);
}
