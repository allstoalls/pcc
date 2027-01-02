// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <map>
#include <mutex>
#include "detail/util.h"

namespace cub {

struct CachingDeviceAllocator {
  static constexpr unsigned INVALID_BIN = ~0u;
  static constexpr size_t INVALID_SIZE = ~(size_t)0;
  static constexpr int INVALID_DEVICE_ORDINAL = -1;
  struct TotalBytes {
    size_t free = 0, live = 0;
  };

  unsigned bin_growth, min_bin, max_bin;
  size_t min_bin_bytes, max_bin_bytes, max_cached_bytes;
  bool skip_cleanup, debug;

  CachingDeviceAllocator(unsigned growth, unsigned low = 1, unsigned high = INVALID_BIN, size_t limit = INVALID_SIZE,
                         bool skip = false)
      : bin_growth(growth), min_bin(low), max_bin(high), min_bin_bytes(power(growth, low)),
        max_bin_bytes(high == INVALID_BIN ? INVALID_SIZE : power(growth, high)), max_cached_bytes(limit),
        skip_cleanup(skip), debug(false) {}
  CachingDeviceAllocator(bool skip = false, bool = false)
      : CachingDeviceAllocator(8, 3, 7, power(8, 7) * 3 - 1, skip) {}
  CachingDeviceAllocator(const CachingDeviceAllocator&) = delete;
  ~CachingDeviceAllocator() { if (!skip_cleanup) FreeAllCached(); }

  cudaError_t SetMaxCachedBytes(size_t n) { return max_cached_bytes = n, cudaSuccess; }
  template <class T> cudaError_t DeviceAllocate(int device, T** p, size_t bytes, cudaStream_t stream = 0) {
    std::lock_guard<std::mutex> guard(lock);
    *p = nullptr;
    if (!bytes) return cudaSuccess;
    size_t size = min_bin_bytes;
    while (size < bytes && size <= max_bin_bytes) size *= bin_growth;
    if (bytes > max_bin_bytes) size = bytes;
    for (auto i = cached.lower_bound(size); i != cached.end() && i->first == size; ++i) {
      block found = i->second;
      if (found.device != device) continue;
      if (found.stream != stream && !(found.ready && cudaEventQuery(found.ready) == cudaSuccess)) continue;
      cached.erase(i);
      free_bytes -= size;
      found.stream = stream;
      *p = (T*)found.address;
      live[found.address] = {size, found};
      return cudaSuccess;
    }
    int before = 0;
    cudaGetDevice(&before);
    if (device != before) cudaSetDevice(device);
    void* address = nullptr;
    cudaError_t e = cudaMalloc(&address, size);
    if (e == cudaErrorMemoryAllocation && !cached.empty()) {
      free_cached();
      e = cudaMalloc(&address, size);
    }
    if (device != before) cudaSetDevice(before);
    if (e == cudaSuccess) {
      *p = (T*)address;
      live[address] = {size, block{address, device, stream, nullptr}};
    }
    return e;
  }
  template <class T> cudaError_t DeviceAllocate(T** p, size_t bytes, cudaStream_t stream = 0) {
    int device = 0;
    if (cudaError_t e = cudaGetDevice(&device)) return e;
    return DeviceAllocate(device, p, bytes, stream);
  }
  cudaError_t DeviceFree(int, void* p) { return DeviceFree(p); }
  cudaError_t DeviceFree(void* p) {
    std::lock_guard<std::mutex> guard(lock);
    auto i = live.find(p);
    if (i == live.end()) return cudaFree(p);
    auto [size, freed] = i->second;
    live.erase(i);
    if (size > max_bin_bytes || free_bytes + size > max_cached_bytes) {
      if (freed.ready) cudaEventDestroy(freed.ready);
      return cudaFree(p);
    }
    if (!freed.ready) cudaEventCreate(&freed.ready);
    cudaEventRecord(freed.ready, freed.stream);
    cached.emplace(size, freed);
    free_bytes += size;
    return cudaSuccess;
  }
  cudaError_t FreeAllCached() {
    std::lock_guard<std::mutex> guard(lock);
    return free_cached();
  }

 private:
  struct block {
    void* address;
    int device;
    cudaStream_t stream;
    cudaEvent_t ready;
  };
  std::multimap<size_t, block> cached;
  std::map<void*, std::pair<size_t, block>> live;
  size_t free_bytes = 0;
  std::mutex lock;

  static size_t power(size_t base, unsigned exponent) {
    size_t result = 1;
    while (exponent--) result *= base;
    return result;
  }
  cudaError_t free_cached() {
    cudaError_t last_error = cudaSuccess;
    for (auto& [size, freed] : cached) {
      if (freed.ready) cudaEventDestroy(freed.ready);
      if (cudaError_t e = cudaFree(freed.address)) last_error = e;
    }
    cached.clear();
    free_bytes = 0;
    return last_error;
  }
};

}
