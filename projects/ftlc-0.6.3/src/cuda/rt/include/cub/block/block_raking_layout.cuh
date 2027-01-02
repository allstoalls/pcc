// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../detail/util.h"

namespace cub {
template <class T, int Threads, int = 0> struct BlockRakingLayout {
  static_assert(Threads > 0);
  static constexpr int SHARED_ELEMENTS = Threads;
  static constexpr int MAX_RAKING_THREADS = Threads < CUB_PTX_WARP_THREADS ? Threads : CUB_PTX_WARP_THREADS;
  static constexpr int SEGMENT_LENGTH = CUB_QUOTIENT_CEILING(Threads, MAX_RAKING_THREADS);
  static constexpr int RAKING_THREADS = CUB_QUOTIENT_CEILING(Threads, SEGMENT_LENGTH);
  static constexpr bool UNGUARDED = SEGMENT_LENGTH * RAKING_THREADS == Threads;
  static constexpr bool HAS_CONFLICTS = CUB_PTX_WARP_THREADS % SEGMENT_LENGTH == 0;
  static constexpr int CONFLICT_DEGREE = HAS_CONFLICTS ? MAX_RAKING_THREADS * SEGMENT_LENGTH / CUB_PTX_WARP_THREADS : 1;
  static constexpr bool USE_SEGMENT_PADDING = SEGMENT_LENGTH > 2 && SEGMENT_LENGTH % 2 == 0;
  static constexpr int GRID_ELEMENTS = RAKING_THREADS * (SEGMENT_LENGTH + USE_SEGMENT_PADDING);

  struct alignas(16) TempStorage : Uninitialized<T[GRID_ELEMENTS]> {};
  __device__ static T* PlacementPtr(TempStorage& storage, int index) {
    return storage.Alias() + index + (USE_SEGMENT_PADDING ? index / SEGMENT_LENGTH : 0);
  }
  __device__ static T* RakingPtr(TempStorage& storage, int index) {
    return PlacementPtr(storage, index * SEGMENT_LENGTH);
  }
};
}
