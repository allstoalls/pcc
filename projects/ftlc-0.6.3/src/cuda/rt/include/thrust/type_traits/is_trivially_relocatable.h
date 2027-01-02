// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "is_contiguous_iterator.h"

namespace thrust {
template <class T> struct proclaim_trivially_relocatable : std::false_type {};
template <class T>
struct is_trivially_relocatable
    : std::bool_constant<std::is_trivially_copyable_v<T> || proclaim_trivially_relocatable<T>::value> {};
template <class T> inline constexpr bool is_trivially_relocatable_v = is_trivially_relocatable<T>::value;
template <class A, class B>
struct is_trivially_relocatable_to : std::bool_constant<std::is_same_v<A, B> && is_trivially_relocatable_v<B>> {};
template <class A, class B>
inline constexpr bool is_trivially_relocatable_to_v = is_trivially_relocatable_to<A, B>::value;
template <class I, class O>
struct is_indirectly_trivially_relocatable_to
    : std::bool_constant<is_contiguous_iterator_v<I> && is_contiguous_iterator_v<O> &&
                         is_trivially_relocatable_to_v<iterator_value_t<I>, iterator_value_t<O>>> {};
template <class I, class O>
inline constexpr bool is_indirectly_trivially_relocatable_to_v = is_indirectly_trivially_relocatable_to<I, O>::value;
}
#define THRUST_PROCLAIM_TRIVIALLY_RELOCATABLE(...) \
  THRUST_NAMESPACE_BEGIN \
  template <> struct proclaim_trivially_relocatable<__VA_ARGS__> : ::std::true_type {}; \
  THRUST_NAMESPACE_END
