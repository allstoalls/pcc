// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../detail/thrust.h"

namespace thrust {
template <class I> struct proclaim_contiguous_iterator : std::false_type {};
template <class I>
struct is_contiguous_iterator : std::bool_constant<__ftl_plain<I>::is || proclaim_contiguous_iterator<I>::value> {};
template <class I> inline constexpr bool is_contiguous_iterator_v = is_contiguous_iterator<I>::value;
template <class I> requires is_contiguous_iterator_v<I> __FTL_T_HD auto unwrap_contiguous_iterator(I i) {
  if constexpr (std::is_pointer_v<I>) return i;
  else if constexpr (requires { i.get(); }) return i.get();
  else return std::to_address(i);
}
template <class I> __FTL_T_HD auto try_unwrap_contiguous_iterator(I i) {
  if constexpr (is_contiguous_iterator_v<I>) return unwrap_contiguous_iterator(i);
  else return i;
}
template <class I> using unwrap_contiguous_iterator_t = decltype(thrust::unwrap_contiguous_iterator(std::declval<I>()));
template <class I>
using try_unwrap_contiguous_iterator_t = decltype(thrust::try_unwrap_contiguous_iterator(std::declval<I>()));
}
#define THRUST_PROCLAIM_CONTIGUOUS_ITERATOR(...) \
  THRUST_NAMESPACE_BEGIN \
  template <> struct proclaim_contiguous_iterator<__VA_ARGS__> : ::std::true_type {}; \
  THRUST_NAMESPACE_END
