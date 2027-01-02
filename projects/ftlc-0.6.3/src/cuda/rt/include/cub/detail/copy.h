// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "device.h"

namespace cub {
namespace detail {

enum { COPY_THREADS = 256, COPY_TILE = 16 * COPY_THREADS, COPY_BLOCKS = 1024 };

template <class F> static __global__ void ranges_kernel(const u64* ends, u64 ranges, F f) {
  __shared__ u64 bound[2];
  const u64 total = ends[ranges - 1];
  for (u64 first = (u64)blockIdx.x * COPY_TILE; first < total; first += (u64)gridDim.x * COPY_TILE) {
    const u64 end = first + COPY_TILE < total ? first + COPY_TILE : total;
    if (threadIdx.x < 2) bound[threadIdx.x] = first_above(ends, ranges, threadIdx.x ? end - 1 : first);
    __syncthreads();
    for (u64 i = first + threadIdx.x; i < end; i += COPY_THREADS) {
      const u64 range = bound[0] + first_above(ends + bound[0], bound[1] - bound[0], i);
      f(range, i - (range ? ends[range - 1] : 0));
    }
    __syncthreads();
  }
}

template <class S, class F>
cudaError_t for_ranges(void* temp, size_t& bytes, S items, u64 ranges, F f, cudaStream_t stream) {
  size_t inner = 0;
  const auto sum = [&](void* work, u64* ends) {
    return scan<u64>(work, inner, items, write_after<u64*>{ends}, ranges, Sum{}, maybe<u64>{0, false}, stream);
  };
  sum(nullptr, nullptr);
  void* areas[2];
  if (cudaError_t e = AliasTemporaries(temp, bytes, areas, {ranges * sizeof(u64), inner}); e || !temp || !ranges)
    return e;
  if (cudaError_t e = sum(areas[1], (u64*)areas[0])) return e;
  ranges_kernel<<<COPY_BLOCKS, COPY_THREADS, 0, stream>>>((const u64*)areas[0], ranges, f);
  return launch_status();
}

__device__ inline void copy_word(char* to, const char* from, u64 left) {
  const unsigned low = (unsigned)((size_t)to | (size_t)from);
  if (left >= 8 && low % 8 == 0) *(u64*)to = *(const u64*)from;
  else if (left >= 8 && low % 4 == 0) {
    *(unsigned*)to = *(const unsigned*)from;
    *(unsigned*)(to + 4) = *(const unsigned*)(from + 4);
  } else for (int k = 0; k < 8 && k < left; ++k) to[k] = from[k];
}

}

struct DeviceMemcpy {
  template <class I, class O, class S, class N>
  static cudaError_t Batched(__FTL_TEMPORARY_STORAGE, I from, O to, S sizes, N n, __FTL_STREAM) {
    const auto words = [=] __device__(detail::u64 r) mutable { return ((detail::u64)sizes[r] + 7) / 8; };
    const auto copy = [=] __device__(detail::u64 r, detail::u64 i) mutable {
      detail::copy_word((char*)to[r] + i * 8, (const char*)from[r] + i * 8, sizes[r] - i * 8);
    };
    return detail::for_ranges(temp, bytes, words, n, copy, stream.handle);
  }
};

struct DeviceCopy {
  template <class I, class O, class S, class N>
  static cudaError_t Batched(__FTL_TEMPORARY_STORAGE, I from, O to, S sizes, N n, __FTL_STREAM) {
    const auto items = [=] __device__(detail::u64 r) mutable { return (detail::u64)sizes[r]; };
    const auto copy = [=] __device__(detail::u64 r, detail::u64 i) mutable { to[r][i] = from[r][i]; };
    return detail::for_ranges(temp, bytes, items, n, copy, stream.handle);
  }
};

}
