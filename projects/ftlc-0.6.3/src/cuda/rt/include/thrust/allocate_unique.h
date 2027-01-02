// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "detail/thrust.h"

namespace thrust {
template <class T, class A> struct __ftl_unique_delete {
  using pointer = typename std::allocator_traits<A>::pointer;
  [[no_unique_address]] A a;
  size_t n = 1;
  void operator()(pointer p) { a.deallocate(p, n); }
};
template <class T, class A> auto uninitialized_allocate_unique(const A& a) {
  using B = typename std::allocator_traits<A>::template rebind_alloc<T>;
  B b(a);
  return std::unique_ptr<T, __ftl_unique_delete<T, B>>(b.allocate(1), {b, 1});
}
template <class T, class A, class... X> auto allocate_unique(const A& a, X&&... x) {
  auto p = thrust::uninitialized_allocate_unique<T>(a);
  const T v((X&&)x...);
  thrust::__ftl_bytes((void*)thrust::raw_pointer_cast(p.get()), &v, sizeof v);
  return p;
}
template <class T, class A> auto uninitialized_allocate_unique_n(const A& a, size_t n) {
  using B = typename std::allocator_traits<A>::template rebind_alloc<T>;
  B b(a);
  return std::unique_ptr<T[], __ftl_unique_delete<T, B>>(b.allocate(n), {b, n});
}
template <class T, class A, class... X> auto allocate_unique_n(const A& a, size_t n, X&&... x) {
  auto p = thrust::uninitialized_allocate_unique_n<T>(a, n);
  const std::vector<T> v(n, T((X&&)x...));
  thrust::__ftl_bytes((void*)thrust::raw_pointer_cast(p.get()), v.data(), n * sizeof(T));
  return p;
}
}
