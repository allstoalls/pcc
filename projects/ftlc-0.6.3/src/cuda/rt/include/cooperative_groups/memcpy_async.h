// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include "../cooperative_groups.h"

namespace cooperative_groups { namespace __v1 {

enum class async_status { success, error };

template <class G, class T> __ftl_d async_status memcpy_async(const G& g, T* dst, const T* src, size_t bytes) {
  const size_t n = g.size(), count = bytes / sizeof(T);
  for (size_t i = g.thread_rank(); i < count; i += n) dst[i] = src[i];
  return async_status::success;
}
template <class G> __ftl_d async_status memcpy_async(const G& g, void* dst, const void* src, size_t bytes) {
  return memcpy_async(g, (char*)dst, (const char*)src, bytes);
}
template <class G, class T, class D, class S>
__ftl_d async_status memcpy_async(const G& g, T* dst, const D& dst_count, const T* src, const S& src_count) {
  const size_t a = dst_count, b = src_count;
  return memcpy_async(g, dst, src, (a < b ? a : b) * sizeof(T));
}
template <class G> __ftl_d async_status wait(const G& g) {
  g.sync();
  return async_status::success;
}
template <int N, class G> __ftl_d async_status wait_prior(const G& g) { return wait(g); }

} using namespace __v1; }
