// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "detail/util.h"

namespace cub {

template <int Width> __device__ __forceinline__ unsigned WarpMask(unsigned group) {
  static_assert(Width > 0 && Width <= CUB_PTX_WARP_THREADS);
  constexpr unsigned mask = ~0u >> (CUB_PTX_WARP_THREADS - Width);
  if constexpr (Width == CUB_PTX_WARP_THREADS || (Width & (Width - 1))) return mask;
  return mask << (group * Width);
}

template <int Width = CUB_PTX_WARP_THREADS, class T>
__device__ __forceinline__ T ShuffleIndex(T input, int source, unsigned mask) {
  return detail::words(input, [=](unsigned word) { return __shfl_sync(mask, word, source, Width); });
}

template <int Width = CUB_PTX_WARP_THREADS, class T>
__device__ __forceinline__ T ShuffleDown(T input, int offset, int last, unsigned mask) {
  const int lane = __ftl_laneid() % Width;
  return ShuffleIndex<Width>(input, lane + offset > last ? lane : lane + offset, mask);
}

template <int Width = CUB_PTX_WARP_THREADS, class T>
__device__ __forceinline__ T ShuffleUp(T input, int offset, int first, unsigned mask) {
  const int lane = __ftl_laneid() % Width;
  return ShuffleIndex<Width>(input, lane - offset < first ? lane : lane - offset, mask);
}

}
