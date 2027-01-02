// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "detail/thrust.h"

namespace thrust {
template <class T, __ftl_is_policy P> auto malloc(const P&, size_t n) {
  if constexpr (std::is_base_of_v<__ftl_device_policy, P>) return device_malloc<T>(n);
  else return (T*)::malloc(n * sizeof(T));
}
template <__ftl_is_policy P> auto malloc(const P& p, size_t bytes) {
  if constexpr (std::is_base_of_v<__ftl_device_policy, P>) return device_malloc(bytes);
  else return ::malloc(bytes);
}
template <__ftl_is_policy P, class I> void free(const P&, I p) {
  if constexpr (std::is_base_of_v<__ftl_device_policy, P>) ::cudaFree((void*)thrust::raw_pointer_cast(p));
  else ::free((void*)p);
}
template <class T, __ftl_is_policy P>
auto get_temporary_buffer(const P& p, ptrdiff_t n) { return thrust::make_pair(thrust::malloc<T>(p, n), n); }
template <__ftl_is_policy P, class I>
void return_temporary_buffer(const P& p, I buffer, ptrdiff_t = 0) { thrust::free(p, buffer); }
}
