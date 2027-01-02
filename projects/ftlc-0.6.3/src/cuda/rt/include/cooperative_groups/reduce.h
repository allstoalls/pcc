// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include <type_traits>
#include "../cooperative_groups.h"

namespace cooperative_groups { namespace __v1 {

template <class Op, class T> inline constexpr bool __ftl_any_order = false;
template <class T> requires std::is_arithmetic_v<T> inline constexpr bool __ftl_any_order<plus<T>, T> = true;
template <class T> requires std::is_arithmetic_v<T> inline constexpr bool __ftl_any_order<less<T>, T> = true;
template <class T> requires std::is_arithmetic_v<T> inline constexpr bool __ftl_any_order<greater<T>, T> = true;
template <class T> requires std::is_arithmetic_v<T> inline constexpr bool __ftl_any_order<bit_and<T>, T> = true;
template <class T> requires std::is_arithmetic_v<T> inline constexpr bool __ftl_any_order<bit_or<T>, T> = true;
template <class T> requires std::is_arithmetic_v<T> inline constexpr bool __ftl_any_order<bit_xor<T>, T> = true;

#if defined(__CUDA_ARCH__) && __CUDA_ARCH__ < 800
template <class Op, class T> inline constexpr bool __ftl_at_once = false;
#else
template <class Op, class T>
inline constexpr bool __ftl_at_once = std::is_integral_v<T> && sizeof(T) <= 4 && __ftl_any_order<Op, T>;
#endif
template <class T, class Op> __ftl_d T __ftl_reduce_at_once(unsigned mask, T v, Op) {
  const auto promoted = +v;
  if constexpr (__is_same(Op, plus<T>)) return (T)__reduce_add_sync(mask, promoted);
  else if constexpr (__is_same(Op, less<T>)) return (T)__reduce_min_sync(mask, promoted);
  else if constexpr (__is_same(Op, greater<T>)) return (T)__reduce_max_sync(mask, promoted);
  else if constexpr (__is_same(Op, bit_and<T>)) return (T)__reduce_and_sync(mask, promoted);
  else if constexpr (__is_same(Op, bit_or<T>)) return (T)__reduce_or_sync(mask, promoted);
  else return (T)__reduce_xor_sync(mask, promoted);
}
template <class T, class Op> __ftl_d T __ftl_reduce_lanes(__ftl_lanes g, T v, Op op) {
  constexpr bool to_first = std::is_integral_v<T> && __ftl_any_order<Op, T>;
  const int n = (int)g.size(), rank = (int)g.thread_rank();
  for (int d = 1; d < n; d *= 2) {
    T other = to_first ? g.shfl_down(v, d) : g.shfl_up(v, d);
    if (to_first ? rank + d < n : rank >= d) v = op(v, other);
  }
  return g.shfl(v, to_first ? 0 : n - 1);
}
template <unsigned N, class P, class T, class Op> requires(N <= 32)
__ftl_d T reduce(const thread_block_tile<N, P>& g, T v, Op op) {
  if constexpr (N == 32 && __ftl_at_once<Op, T>) return __ftl_reduce_at_once(0xffffffffu, v, op);
  else if constexpr (__ftl_any_order<Op, T>) {
    for (unsigned d = N / 2; d; d /= 2) v = op(v, g.shfl_xor(v, (int)d));
  } else {
    for (unsigned d = 1; d < N; d *= 2) {
      T other = g.shfl_xor(v, (int)d);
      v = (g.thread_rank() & d) ? op(other, v) : op(v, other);
    }
  }
  return v;
}
template <class T, class Op> __ftl_d T reduce(const coalesced_group& g, T v, Op op) {
  if constexpr (__ftl_at_once<Op, T>) return __ftl_reduce_at_once(g.mask, v, op);
  else return __ftl_reduce_lanes((__ftl_lanes)g, v, op);
}

template <unsigned N, class P, class T, class Op> requires(N > 32)
__ftl_d T reduce(const thread_block_tile<N, P>& g, T v, Op op) {
  return g.__exchange(reduce(thread_block_tile<32, thread_block>{}, v, op), op);
}

template <class G, class T, class Op> __ftl_d void reduce_store_async(const G& g, T* dst, T v, Op op) {
  v = reduce(g, v, op);
  if (g.thread_rank() == 0) *dst = v;
}
template <class G, class A, class T, class Op> requires requires(A&& a, T v) { a.store(v, {}); }
__ftl_d void reduce_store_async(const G& g, A&& atom, T v, Op op) {
  v = reduce(g, v, op);
  if (g.thread_rank() == 0) atom.store(v, {});
}
template <class A, class T, class Op> __ftl_d T __ftl_update(A& a, T v, Op op) {
  T old = a.load({});
  while (!a.compare_exchange_weak(old, op(old, v), {})) {}
  return old;
}
template <class A, class T> __ftl_d T __ftl_update(A& a, T v, plus<T>) { return a.fetch_add(v, {}); }
template <class A, class T> __ftl_d T __ftl_update(A& a, T v, less<T>) { return a.fetch_min(v, {}); }
template <class A, class T> __ftl_d T __ftl_update(A& a, T v, greater<T>) { return a.fetch_max(v, {}); }
template <class A, class T> __ftl_d T __ftl_update(A& a, T v, bit_and<T>) { return a.fetch_and(v, {}); }
template <class A, class T> __ftl_d T __ftl_update(A& a, T v, bit_or<T>) { return a.fetch_or(v, {}); }
template <class A, class T> __ftl_d T __ftl_update(A& a, T v, bit_xor<T>) { return a.fetch_xor(v, {}); }
template <class G, class A, class T, class Op> __ftl_d void reduce_update_async(const G& g, A&& atom, T v, Op op) {
  v = reduce(g, v, op);
  if (g.thread_rank() == 0) __ftl_update(atom, v, op);
}

} using namespace __v1; }
