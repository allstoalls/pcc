// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include "thrust.h"

namespace thrust {

enum __ftl_set { __ftl_union, __ftl_intersection, __ftl_difference, __ftl_symmetric_difference };
template <__ftl_set Op> __FTL_T_HD constexpr bool __ftl_keeps(bool first, bool second) {
  return Op == __ftl_union || (Op == __ftl_intersection ? first && second
                               : Op == __ftl_difference ? first && !second
                                                        : first != second);
}

namespace __ftl_host {
template <__ftl_set Op, class I, class J, class F, class P> void __ftl_set_loop(I a, I b, J c, J d, F less, P put) {
  for (ptrdiff_t i = 0, j = 0, m = b - a, n = d - c; i < m || j < n;) {
    const bool first = j == n || (i < m && !less(c[j], a[i])), second = i == m || (j < n && !less(a[i], c[j]));
    if (__ftl_keeps<Op>(first, second)) put(first, first ? i : j);
    i += first, j += second;
  }
}
}

namespace __ftl_dev {
template <class N> struct set_cut {
  N a, b;
};
template <class N, class F> __device__ N run_of(N limit, F same) {
  N found = 0, step = 1;
  for (; found + step <= limit && same(found + step - 1); step *= 2) found += step;
  while (step /= 2)
    if (found + step <= limit && same(found + step - 1)) found += step;
  return found;
}
template <class A, class B, class N, class C> __device__ set_cut<N> balance(A a, N na, B b, N nb, N diagonal, C& less) {
  typedef std::remove_cvref_t<decltype(a[0])> K;
  const N i = cd::merge_split(a, na, b, nb, diagonal, less), j = diagonal - i;
  if (i >= na && j >= nb) return {i, j};
  const bool next_b = i >= na || (j < nb && less(b[j], a[i]));
  const K x = next_b ? (K)b[j] : (K)a[i];
  const N before_a = run_of(i, [&](N k) { return !less(a[i - 1 - k], x); });
  const N before_b = next_b ? run_of(j, [&](N k) { return !less(b[j - 1 - k], x); }) : 0;
  const N before = before_a + before_b;
  if (!before) return {i, j};
  const N all_a = before_a + (next_b ? 0 : run_of(na - i, [&](N k) { return !less(x, a[i + k]); }));
  const N all_b = before_b + run_of(nb - j, [&](N k) { return !less(x, b[j + k]); });
  const N pairs = all_a < all_b ? all_a : all_b;
  if (before <= 2 * pairs) return {i - before_a + (before + 1) / 2, j - before_b + (before + 1) / 2};
  return {i - before_a + (all_a > all_b ? before - pairs : pairs),
          j - before_b + (all_a > all_b ? pairs : before - pairs)};
}
template <class K, class I> struct keys_as {
  I in;
  __device__ K operator[](u64 i) { return in[i]; }
};
template <class K, bool Values> using set_tile = cd::merge_tile<K, cd::tile_items(sizeof(K)), Values>;
template <__ftl_set Op, bool Write, class Tile, class K, class A, class B, class C, class P>
static __global__ void set_kernel(A a, B b, C less, const set_cut<u64>* cuts, const u64* at, u64* counts, P put) {
  __shared__ Tile tile;
  __shared__ set_cut<int> cut[Tile::THREADS + 1];
  __shared__ int warps[cd::SORT_WARPS], total;
  const set_cut<u64> from = cuts[blockIdx.x], to = cuts[blockIdx.x + 1];
  const int na = (int)(to.a - from.a), nb = (int)(to.b - from.b), own = na + nb, thread = threadIdx.x;
  tile.each(own, [&](int i) {
    if (i < na) tile.keys()[i] = a[from.a + i];
    else tile.keys()[i] = b[from.b + (i - na)];
  });
  __syncthreads();

  const K *const keys_a = tile.keys(), *const keys_b = keys_a + na;
  const int mine = thread * Tile::ITEMS;
  cut[thread] = balance(keys_a, na, keys_b, nb, mine < own ? mine : own, less);
  if (thread == 0) cut[Tile::THREADS] = {na, nb};
  __syncthreads();

  int i = cut[thread].a, j = cut[thread].b;
  const int end_a = cut[thread + 1].a, end_b = cut[thread + 1].b;
  K key[Tile::ITEMS + 1];
  int source[Tile::ITEMS + 1];
  unsigned kept = 0;
  #pragma unroll
  for (int k = 0; k <= Tile::ITEMS; ++k)
    if (i < end_a || j < end_b) {
      const bool first = j >= end_b || (i < end_a && !less(keys_b[j], keys_a[i]));
      const bool second = i >= end_a || (j < end_b && !less(keys_a[i], keys_b[j]));
      if (__ftl_keeps<Op>(first, second)) {
        kept |= 1u << k;
        source[k] = first ? i : na + j;
        key[k] = keys_a[source[k]];
      }
      i += first, j += second;
    }
  const int number = __popc(kept), before = cd::sum_before(number, warps);
  if (thread == Tile::THREADS - 1) {
    total = before + number;
    if (counts) counts[blockIdx.x] = total;
  }

  if constexpr (Write) {
    #pragma unroll
    for (int k = 0; k <= Tile::ITEMS; ++k)
      if (kept >> k & 1) {
        const int to_item = before + __popc(kept & ((1u << k) - 1));
        tile.keys()[to_item] = key[k];
        if constexpr (Tile::PAIRS) tile.order[to_item] = source[k];
      }
    __syncthreads();
    const u64 base = at ? at[blockIdx.x] : 0;
    tile.each(total, [&](int i) {
      const int from_item = tile.order[Tile::PAIRS ? i : 0];
      put(base + i, tile.keys()[i], from_item < na, from_item < na ? from.a + from_item : from.b + (from_item - na));
    });
  }
}
template <__ftl_set Op, bool Values, class K, class A, class B, class C, class P>
u64 set_operation(const run& c, A a, u64 na, B b, u64 nb, C less, P put) {
  typedef set_tile<K, Values> Tile;
  const u64 n = na + nb, tiles = (n + Tile::SIZE - 1) / Tile::SIZE;
  if (!n) return 0;
  return result_of<u64>(c, [&](void* temp, size_t& bytes, u64* result) {
    size_t sums = 0;
    const auto sum = [&](void* sum_temp, u64* counts) {
      auto count = [=] __device__(u64 i) { return i < tiles ? counts[i] : 0; };
      return cd::scan<u64>(sum_temp, sums, count, cd::write_before<u64*>{counts}, tiles + 1, cub::Sum{},
                           cd::maybe<u64>{0, true}, c.stream);
    };
    sum(nullptr, nullptr);
    void* areas[3];
    const size_t sizes[3] = {(tiles + 1) * sizeof(set_cut<u64>), (tiles + 1) * sizeof(u64), sums};
    if (cudaError_t e = cub::AliasTemporaries(temp, bytes, areas, sizes); e || !temp) return e;
    set_cut<u64>* const cuts = (set_cut<u64>*)areas[0];
    u64* const counts = (u64*)areas[1];
    const keys_as<K, B> second{b};
    cd::for_n(tiles + 1, [=] __device__(u64 r) mutable {
      cuts[r] = balance(a, na, second, nb, r < tiles ? r * Tile::SIZE : n, less);
    }, c.stream);
    if (tiles == 1) {
      set_kernel<Op, true, Tile, K><<<1, Tile::THREADS, 0, c.stream>>>(
          a, b, less, cuts, (const u64*)nullptr, result, put);
    } else {
      set_kernel<Op, false, Tile, K><<<(unsigned)tiles, Tile::THREADS, 0, c.stream>>>(
          a, b, less, cuts, (const u64*)nullptr, counts, put);
      if (cudaError_t e = sum(areas[2], counts)) return e;
      set_kernel<Op, true, Tile, K><<<(unsigned)tiles, Tile::THREADS, 0, c.stream>>>(
          a, b, less, cuts, (const u64*)counts, (u64*)nullptr, put);
      return cd::for_n(1, [=] __device__(u64) { *result = counts[tiles]; }, c.stream);
    }
    return cd::launch_status();
  });
}
template <__ftl_set Op, class I, class J, class O, class F> O set_items(const run& c, I a, I b, J a2, J b2, O o, F f) {
  typedef value_t<I> K;
  auto q = raw(o);
  auto put = [=] __device__(u64 i, const K& x, bool, u64) mutable { q[i] = x; };
  return o + set_operation<Op, false, K>(c, raw(a), b - a, raw(a2), b2 - a2, f, put);
}
template <__ftl_set Op, class K, class L, class V, class W, class KO, class VO, class F>
pair<KO, VO> set_items_by_key(const run& c, K a, K b, L a2, L b2, V v, W w, KO ko, VO vo, F f) {
  typedef value_t<K> Key;
  auto keys_out = raw(ko);
  auto values_out = raw(vo);
  auto values = raw(v);
  auto values2 = raw(w);
  auto put = [=] __device__(u64 i, const Key& k, bool first, u64 from) mutable {
    keys_out[i] = k;
    if (first) values_out[i] = values[from];
    else values_out[i] = values2[from];
  };
  const u64 n = set_operation<Op, true, Key>(c, raw(a), b - a, raw(a2), b2 - a2, f, put);
  return {ko + n, vo + n};
}
}

#define __FTL_T_SET(NAME) \
  namespace __ftl_host { \
  template <class I, class J, class O, class F = less<iterator_value_t<I>>> \
  O set_##NAME(I a, I b, J c, J d, O o, F f = {}) { \
    __ftl_set_loop<__ftl_##NAME>(a, b, c, d, f, [&](bool first, ptrdiff_t i) { \
      if (first) *o = a[i]; \
      else *o = c[i]; \
      ++o; \
    }); \
    return o; \
  } \
  } \
  namespace __ftl_dev { \
  template <class I, class J, class O, class F = less<iterator_value_t<I>>> \
  O set_##NAME(const run& c, I a, I b, J a2, J b2, O o, F f = {}) { \
    return set_items<__ftl_##NAME>(c, a, b, a2, b2, o, f); \
  } \
  } \
  __FTL_T_ALGORITHM(set_##NAME, __ftl_dev::need<0, less<>>)
#define __FTL_T_SET_BY_KEY(NAME) \
  namespace __ftl_host { \
  template <class K, class L, class V, class W, class KO, class VO, class F = less<iterator_value_t<K>>> \
  pair<KO, VO> set_##NAME##_by_key(K a, K b, L c, L d, V v, W w, KO ko, VO vo, F f = {}) { \
    __ftl_set_loop<__ftl_##NAME>(a, b, c, d, f, [&](bool first, ptrdiff_t i) { \
      if (first) *ko = a[i], *vo = v[i]; \
      else *ko = c[i], *vo = w[i]; \
      ++ko, ++vo; \
    }); \
    return {ko, vo}; \
  } \
  } \
  namespace __ftl_dev { \
  template <class K, class L, class V, class W, class KO, class VO, class F = less<iterator_value_t<K>>> \
  pair<KO, VO> set_##NAME##_by_key(const run& c, K a, K b, L a2, L b2, V v, W w, KO ko, VO vo, F f = {}) { \
    return set_items_by_key<__ftl_##NAME>(c, a, b, a2, b2, v, w, ko, vo, f); \
  } \
  } \
  __FTL_T_ALGORITHM(set_##NAME##_by_key, __ftl_dev::need<0, less<>>)
__FTL_T_SET(union)
__FTL_T_SET(intersection)
__FTL_T_SET(difference)
__FTL_T_SET(symmetric_difference)
__FTL_T_SET_BY_KEY(union)
__FTL_T_SET_BY_KEY(difference)
__FTL_T_SET_BY_KEY(symmetric_difference)
#undef __FTL_T_SET
#undef __FTL_T_SET_BY_KEY
namespace __ftl_host {
template <class K, class L, class V, class KO, class VO, class F = less<iterator_value_t<K>>>
pair<KO, VO> set_intersection_by_key(K a, K b, L c, L d, V v, KO ko, VO vo, F f = {}) {
  __ftl_set_loop<__ftl_intersection>(a, b, c, d, f, [&](bool, ptrdiff_t i) { *ko = a[i], *vo = v[i], ++ko, ++vo; });
  return {ko, vo};
}
}
namespace __ftl_dev {
template <class K, class L, class V, class KO, class VO, class F = less<iterator_value_t<K>>>
pair<KO, VO> set_intersection_by_key(const run& c, K a, K b, L a2, L b2, V v, KO ko, VO vo, F f = {}) {
  return set_items_by_key<__ftl_intersection>(c, a, b, a2, b2, v, v, ko, vo, f);
}
}
__FTL_T_ALGORITHM(set_intersection_by_key, __ftl_dev::need<0, less<>>)

}
