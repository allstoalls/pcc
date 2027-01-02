// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../util_ptx.cuh"

namespace cub {

enum BlockReduceAlgorithm { BLOCK_REDUCE_RAKING, BLOCK_REDUCE_RAKING_COMMUTATIVE_ONLY, BLOCK_REDUCE_WARP_REDUCTIONS };
enum BlockScanAlgorithm { BLOCK_SCAN_RAKING, BLOCK_SCAN_RAKING_MEMOIZE, BLOCK_SCAN_WARP_SCANS };
enum BlockHistogramAlgorithm { BLOCK_HISTO_SORT, BLOCK_HISTO_ATOMIC };
enum BlockLoadAlgorithm {
  BLOCK_LOAD_DIRECT, BLOCK_LOAD_STRIPED, BLOCK_LOAD_VECTORIZE,
  BLOCK_LOAD_TRANSPOSE, BLOCK_LOAD_WARP_TRANSPOSE, BLOCK_LOAD_WARP_TRANSPOSE_TIMESLICED
};
enum BlockStoreAlgorithm {
  BLOCK_STORE_DIRECT, BLOCK_STORE_STRIPED, BLOCK_STORE_VECTORIZE,
  BLOCK_STORE_TRANSPOSE, BLOCK_STORE_WARP_TRANSPOSE, BLOCK_STORE_WARP_TRANSPOSE_TIMESLICED
};
enum WarpLoadAlgorithm { WARP_LOAD_DIRECT, WARP_LOAD_STRIPED, WARP_LOAD_VECTORIZE, WARP_LOAD_TRANSPOSE };
enum WarpStoreAlgorithm { WARP_STORE_DIRECT, WARP_STORE_STRIPED, WARP_STORE_VECTORIZE, WARP_STORE_TRANSPOSE };
enum RadixSortStoreAlgorithm { RADIX_SORT_STORE_DIRECT };

namespace detail {
template <class Storage> struct private_storage {
  __device__ static Storage& get() {
    __shared__ alignas(16) unsigned char bytes[sizeof(Storage)];
    return *(Storage*)bytes;
  }
};
#define __FTL_CUB_STORAGE(...) \
  struct _TempStorage __VA_ARGS__; \
  struct TempStorage { \
    alignas(16) unsigned char bytes[sizeof(_TempStorage)]; \
    __device__ __forceinline__ _TempStorage& Alias() { return *(_TempStorage*)bytes; } \
  }; \
  _TempStorage& memory; \
  int tid;
#define __FTL_CUB_BLOCK(Self) \
  __device__ Self() : memory(detail::private_storage<_TempStorage>::get()), tid(RowMajorTid(X, Y, Z)) {} \
  __device__ Self(TempStorage& storage) : memory(storage.Alias()), tid(RowMajorTid(X, Y, Z)) {}
#define __FTL_CUB_WARP(Self) \
  __device__ Self(TempStorage& storage) : memory(storage.Alias()), tid((int)__ftl_laneid() % Lanes) {}

template <class T> __device__ __forceinline__ T shuffle(T v, int lane) {
  return words(v, [=](unsigned w) { return __shfl_sync(~0u, w, lane); });
}
template <class T> inline constexpr bool shuffles = sizeof(T) % 4 == 0 || sizeof(T) < 4;
template <int N, class T, class Op> __device__ __forceinline__ T warp_reduce(T x, Op& op) {
  const unsigned lanes = N >= 32 ? ~0u : (1u << (N & 31)) - 1;
#if __CUDA_ARCH__ >= 800
  if constexpr (std::is_same_v<T, int> || std::is_same_v<T, unsigned>) {
    if constexpr (std::is_same_v<Op, cub::Sum>) return __reduce_add_sync(lanes, x);
    if constexpr (std::is_same_v<Op, cub::Max>) return __reduce_max_sync(lanes, x);
    if constexpr (std::is_same_v<Op, cub::Min>) return __reduce_min_sync(lanes, x);
  }
#endif
  for (int d = 1; d < N; d <<= 1) x = op(x, shift_down(x, d, lanes));
  return x;
}
}

template <class T, int X, BlockReduceAlgorithm = BLOCK_REDUCE_WARP_REDUCTIONS, int Y = 1, int Z = 1, int = 0>
class BlockReduce {
  enum { N = X * Y * Z };

 public:
  __FTL_CUB_STORAGE({ alignas(T) unsigned char v[N][sizeof(T)]; })
  __FTL_CUB_BLOCK(BlockReduce)
  template <class Op> __device__ T Reduce(T x, Op op) {
    T* v = (T*)memory.v;
    if constexpr (detail::shuffles<T> && (N % 32 == 0 || (N < 32 && (N & (N - 1)) == 0))) {
      x = detail::warp_reduce<(N < 32 ? N : 32)>(x, op);
      if constexpr (N > 32) {
        if (tid % 32 == 0) v[tid / 32] = x;
        __syncthreads();
        if (tid == 0)
          for (int w = 1; w < N / 32; ++w) x = op(x, v[w]);
        __syncthreads();
      }
      return x;
    }
    for (int d = 1; d < N; d <<= 1) {
      if (tid % d == 0) v[tid] = x;
      __syncthreads();
      if (tid % (2 * d) == 0 && tid + d < N) x = op(x, v[tid + d]);
      __syncthreads();
    }
    return x;
  }
  template <class Op, int K> __device__ T Reduce(T (&in)[K], Op op) {
    T x = in[0];
    for (int i = 1; i < K; ++i) x = op(x, in[i]);
    return Reduce(x, op);
  }
  template <class Op> __device__ T Reduce(T x, Op op, int valid) {
    T* v = (T*)memory.v;
    if constexpr (detail::shuffles<T> && N % 32 == 0) {
      for (int d = 1; d < 32; d <<= 1) {
        const T y = detail::shift_down(x, d, ~0u);
        if (tid % 32 + d < 32 && tid + d < valid) x = op(x, y);
      }
      if constexpr (N > 32) {
        if (tid % 32 == 0) v[tid / 32] = x;
        __syncthreads();
        if (tid == 0)
          for (int w = 1; w < N / 32 && w * 32 < valid; ++w) x = op(x, v[w]);
        __syncthreads();
      }
      return x;
    }
    for (int d = 1; d < N; d <<= 1) {
      if (tid % d == 0 && tid < valid) v[tid] = x;
      __syncthreads();
      if (tid % (2 * d) == 0 && tid + d < valid) x = op(x, v[tid + d]);
      __syncthreads();
    }
    return x;
  }
  __device__ T Sum(T x) { return Reduce(x, cub::Sum{}); }
  __device__ T Sum(T x, int valid) { return Reduce(x, cub::Sum{}, valid); }
  template <int K> __device__ T Sum(T (&in)[K]) { return Reduce(in, cub::Sum{}); }
};

namespace detail {
template <class T, int N> struct scan_core {
  struct storage { alignas(T) unsigned char v[2][N][sizeof(T)]; };
  template <class Op, class Sync> __device__ static T run(storage& memory, int tid, T x, Op& op, Sync sync, T& total) {
    T *from = (T*)memory.v[0], *to = (T*)memory.v[1];
    if constexpr (Sync::block && shuffles<T> && N % 32 == 0) {
      const int lane = tid % 32;
      T sum = x;
      for (int d = 1; d < 32; d <<= 1) {
        const T other = shift_up(sum, d, ~0u);
        if (lane >= d) sum = op(other, sum);
      }
      T before_lane = shift_up(sum, 1, ~0u);
      if constexpr (N == 32) {
        total = shuffle(sum, 31);
      } else {
        if (lane == 31) from[tid / 32] = sum;
        sync();
        T warps_before = from[0];
        const int own = tid / 32;
        T before = warps_before;
        for (int warp = 1; warp < N / 32; ++warp) {
          if (warp == own) before = warps_before;
          warps_before = op(warps_before, from[warp]);
        }
        total = warps_before;
        if (own) before_lane = lane ? (T)op(before, before_lane) : before;
        sync();
      }
      return before_lane;
    }
    from[tid] = x;
    sync();
    for (int d = 1; d < N; d <<= 1) {
      to[tid] = tid >= d ? (T)op(from[tid - d], from[tid]) : from[tid];
      T* swapped = from;
      from = to, to = swapped;
      sync();
    }
    total = from[N - 1];
    const T before_lane = tid ? from[tid - 1] : from[0];
    sync();
    return before_lane;
  }
};
struct block_sync {
  static constexpr bool block = true;
  __device__ __forceinline__ void operator()() const { __syncthreads(); }
};
struct warp_sync {
  static constexpr bool block = false;
  __device__ __forceinline__ void operator()() const { __syncwarp(); }
};
template <class F, class T> concept scan_prefix = !std::is_convertible_v<F, T> && requires(F& f, T total) {
  { f(total) } -> std::convertible_to<T>;
};
template <class Self, class T> struct scan_api {
  __device__ __forceinline__ Self& self() { return *(Self*)this; }
  template <int K, class Op> __device__ T items(const T (&in)[K], Op& op) {
    T x = in[0];
    for (int i = 1; i < K; ++i) x = op(x, in[i]);
    return x;
  }
  template <int K, class Op> __device__ void InclusiveScan(T (&in)[K], T (&out)[K], Op op, T& total) {
    T x = self().before(items(in, op), op, total);
    for (int i = 0; i < K; ++i) x = i == 0 && self().tid == 0 ? in[0] : (T)op(x, in[i]), out[i] = x;
  }
  template <int K, class Op> __device__ void InclusiveScan(T (&in)[K], T (&out)[K], T init, Op op, T& total) {
    T x = self().before(items(in, op), op, total);
    x = self().tid ? (T)op(init, x) : init;
    for (int i = 0; i < K; ++i) x = op(x, in[i]), out[i] = x;
  }
  template <int K, class Op> __device__ void ExclusiveScan(T (&in)[K], T (&out)[K], T init, Op op, T& total) {
    T x = self().before(items(in, op), op, total);
    x = self().tid ? (T)op(init, x) : init;
    for (int i = 0; i < K; ++i) {
      const T v = in[i];
      out[i] = x, x = op(x, v);
    }
  }
  template <int K, class Op> __device__ void ExclusiveScan(T (&in)[K], T (&out)[K], Op op, T& total) {
    T x = self().before(items(in, op), op, total);
    for (int i = 0; i < K; ++i) {
      const T v = in[i];
      out[i] = x, x = i == 0 && self().tid == 0 ? v : (T)op(x, v);
    }
  }
  template <int K, class Op>
  __device__ void InclusiveScan(T (&in)[K], T (&out)[K], Op op) { T t; InclusiveScan(in, out, op, t); }
  template <int K, class Op> requires(!std::is_same_v<Op, T>)
  __device__ void InclusiveScan(T (&in)[K], T (&out)[K], T init, Op op) { T t; InclusiveScan(in, out, init, op, t); }
  template <int K, class Op>
  __device__ void ExclusiveScan(T (&in)[K], T (&out)[K], T init, Op op) { T t; ExclusiveScan(in, out, init, op, t); }
  template <int K, class Op>
  __device__ void ExclusiveScan(T (&in)[K], T (&out)[K], Op op) { T t; ExclusiveScan(in, out, op, t); }
  template <int K> __device__ void InclusiveSum(T (&in)[K], T (&out)[K]) { InclusiveScan(in, out, cub::Sum{}); }
  template <int K>
  __device__ void InclusiveSum(T (&in)[K], T (&out)[K], T& total) { InclusiveScan(in, out, cub::Sum{}, total); }
  template <int K> __device__ void ExclusiveSum(T (&in)[K], T (&out)[K]) { ExclusiveScan(in, out, T{}, cub::Sum{}); }
  template <int K>
  __device__ void ExclusiveSum(T (&in)[K], T (&out)[K], T& total) { ExclusiveScan(in, out, T{}, cub::Sum{}, total); }
  template <class Op> __device__ T inclusive(T in, Op& op, T& total) {
    const T x = self().before(in, op, total);
    return self().tid ? (T)op(x, in) : in;
  }
  template <class Op>
  __device__ void InclusiveScan(T in, T& out, Op op, T& total) { out = self().inclusive(in, op, total); }
  template <class Op> __device__ void InclusiveScan(T in, T& out, T init, Op op, T& total) {
    out = op(init, self().inclusive(in, op, total));
  }
  template <class Op> __device__ void ExclusiveScan(T in, T& out, T init, Op op, T& total) {
    const T x = self().before(in, op, total);
    out = self().tid ? (T)op(init, x) : init;
  }
  template <class Op> requires(!std::is_convertible_v<Op, T>)
  __device__ void ExclusiveScan(T in, T& out, Op op, T& total) { out = self().before(in, op, total); }
  template <class Op> __device__ void InclusiveScan(T in, T& out, Op op) { T t; InclusiveScan(in, out, op, t); }
  template <class Op> requires(!std::is_same_v<Op, T>)
  __device__ void InclusiveScan(T in, T& out, T init, Op op) { T t; InclusiveScan(in, out, init, op, t); }
  template <class Op>
  __device__ void ExclusiveScan(T in, T& out, T init, Op op) { T t; ExclusiveScan(in, out, init, op, t); }
  template <class Op> requires(!std::is_convertible_v<Op, T>)
  __device__ void ExclusiveScan(T in, T& out, Op op) { T t; ExclusiveScan(in, out, op, t); }
  __device__ void InclusiveSum(T in, T& out) { InclusiveScan(in, out, cub::Sum{}); }
  __device__ void InclusiveSum(T in, T& out, T& total) { InclusiveScan(in, out, cub::Sum{}, total); }
  __device__ void ExclusiveSum(T in, T& out) { ExclusiveScan(in, out, T{}, cub::Sum{}); }
  __device__ void ExclusiveSum(T in, T& out, T& total) { ExclusiveScan(in, out, T{}, cub::Sum{}, total); }
  template <class Op> __device__ void Scan(T in, T& inclusive, T& exclusive, Op op) {
    T t;
    exclusive = self().before(in, op, t);
    inclusive = self().tid ? (T)op(exclusive, in) : in;
  }
  template <class Op> __device__ void Scan(T in, T& inclusive, T& exclusive, T init, Op op) {
    ExclusiveScan(in, exclusive, init, op);
    inclusive = op(exclusive, in);
  }
  __device__ void Sum(T in, T& inclusive, T& exclusive) { Scan(in, inclusive, exclusive, T{}, cub::Sum{}); }
};
}

template <class T, int X, BlockScanAlgorithm A = BLOCK_SCAN_RAKING, int Y = 1, int Z = 1, int P = 0>
class BlockScan : public detail::scan_api<BlockScan<T, X, A, Y, Z, P>, T> {
  typedef detail::scan_core<T, X * Y * Z> core;

 public:
  __FTL_CUB_STORAGE(: core::storage {})
  __FTL_CUB_BLOCK(BlockScan)
  template <class Op>
  __device__ T before(T x, Op& op, T& total) { return core::run(memory, tid, x, op, detail::block_sync{}, total); }

  using detail::scan_api<BlockScan, T>::InclusiveScan;
  using detail::scan_api<BlockScan, T>::ExclusiveScan;
  using detail::scan_api<BlockScan, T>::InclusiveSum;
  using detail::scan_api<BlockScan, T>::ExclusiveSum;
  template <int K, class Op, class F> requires detail::scan_prefix<F, T>
  __device__ void ExclusiveScan(T (&in)[K], T (&out)[K], Op op, F& prefix) {
    T x = after_prefix(this->items(in, op), op, prefix);
    for (int i = 0; i < K; ++i) {
      const T v = in[i];
      out[i] = x, x = op(x, v);
    }
  }
  template <int K, class Op, class F> requires detail::scan_prefix<F, T>
  __device__ void InclusiveScan(T (&in)[K], T (&out)[K], Op op, F& prefix) {
    T x = after_prefix(this->items(in, op), op, prefix);
    for (int i = 0; i < K; ++i) x = op(x, in[i]), out[i] = x;
  }
  template <class Op, class F> requires detail::scan_prefix<F, T>
  __device__ void ExclusiveScan(T in, T& out, Op op, F& prefix) { out = after_prefix(in, op, prefix); }
  template <class Op, class F> requires detail::scan_prefix<F, T>
  __device__ void InclusiveScan(T in, T& out, Op op, F& prefix) { out = op(after_prefix(in, op, prefix), in); }
  template <int K, class F> requires detail::scan_prefix<F, T>
  __device__ void ExclusiveSum(T (&in)[K], T (&out)[K], F& prefix) { ExclusiveScan(in, out, cub::Sum{}, prefix); }
  template <int K, class F> requires detail::scan_prefix<F, T>
  __device__ void InclusiveSum(T (&in)[K], T (&out)[K], F& prefix) { InclusiveScan(in, out, cub::Sum{}, prefix); }
  template <class F> requires detail::scan_prefix<F, T>
  __device__ void ExclusiveSum(T in, T& out, F& prefix) { ExclusiveScan(in, out, cub::Sum{}, prefix); }
  template <class F> requires detail::scan_prefix<F, T>
  __device__ void InclusiveSum(T in, T& out, F& prefix) { InclusiveScan(in, out, cub::Sum{}, prefix); }

 private:
  template <class Op, class F> __device__ T after_prefix(T x, Op& op, F& prefix) {
    T total, r = before(x, op, total), *shared = (T*)memory.v[0];
    if (tid < CUB_PTX_WARP_THREADS) {
      const T seed = prefix(total);
      if (tid == 0) *shared = seed;
    }
    __syncthreads();
    const T first = *shared;
    __syncthreads();
    return tid ? (T)op(first, r) : first;
  }
};

template <class T, int Lanes = 32, int = 0> class WarpReduce {
 public:
  __FTL_CUB_STORAGE({ char unused; })
  __FTL_CUB_WARP(WarpReduce)
  template <class Op> __device__ T Reduce(T x, Op op, int valid = Lanes) {
    const int lane = (int)__ftl_laneid();
    if constexpr (Lanes == 32 && detail::shuffles<T>)
      if (valid == Lanes) return detail::warp_reduce<32>(x, op);
    for (int d = 1; d < Lanes; d <<= 1) {
      const T y = detail::shuffle(x, lane - tid + (tid + d < Lanes ? tid + d : tid));
      if (tid % (2 * d) == 0 && tid + d < valid) x = op(x, y);
    }
    return x;
  }
  template <class Op, int K> __device__ T Reduce(T (&in)[K], Op op) {
    T x = in[0];
    for (int i = 1; i < K; ++i) x = op(x, in[i]);
    return Reduce(x, op);
  }
  __device__ T Sum(T x) { return Reduce(x, cub::Sum{}); }
  __device__ T Sum(T x, int valid) { return Reduce(x, cub::Sum{}, valid); }
  template <class F> __device__ T HeadSegmentedReduce(T x, F head, cub::Sum op) { return segmented(x, head, op, true); }
  template <class F, class Op>
  __device__ T HeadSegmentedReduce(T x, F head, Op op) { return segmented(x, head, op, true); }
  template <class F, class Op>
  __device__ T TailSegmentedReduce(T x, F tail, Op op) { return segmented(x, tail, op, false); }
  template <class F> __device__ T HeadSegmentedSum(T x, F head) { return segmented(x, head, cub::Sum{}, true); }
  template <class F> __device__ T TailSegmentedSum(T x, F tail) { return segmented(x, tail, cub::Sum{}, false); }

 private:
  template <class F, class Op> __device__ T segmented(T x, F flag, Op op, bool heads) {
    const int lane = (int)__ftl_laneid(), base = lane - tid;
    const unsigned flags = (__ballot_sync(~0u, (bool)flag) >> base);
    int last = Lanes - 1;
    for (int i = heads ? tid + 1 : tid; i < Lanes; ++i) if (flags >> i & 1) { last = heads ? i - 1 : i; break; }
    int first = 0;
    for (int i = heads ? tid : tid - 1; i >= 0; --i) if (flags >> i & 1) { first = heads ? i : i + 1; break; }
    const int place = tid - first;
    for (int d = 1; d < Lanes; d <<= 1) {
      const T y = detail::shuffle(x, base + (tid + d <= last ? tid + d : tid));
      if (place % (2 * d) == 0 && tid + d <= last) x = op(x, y);
    }
    return x;
  }
};

template <class T, int Lanes = 32, int P = 0> class WarpScan : public detail::scan_api<WarpScan<T, Lanes, P>, T> {
 public:
  __FTL_CUB_STORAGE({ char unused; })
  __FTL_CUB_WARP(WarpScan)
  template <class Op> __device__ T inclusive(T x, Op& op, T& total) {
    for (int d = 1; d < Lanes; d <<= 1) {
      const T y = detail::shift_up(x, d, ~0u);
      if (tid >= d) x = op(y, x);
    }
    total = Broadcast(x, Lanes - 1);
    return x;
  }
  template <class Op>
  __device__ T before(T x, Op& op, T& total) { return detail::shift_up(inclusive(x, op, total), 1, ~0u); }
  __device__ T Broadcast(T x, int from) { return detail::shuffle(x, (int)__ftl_laneid() - tid + from); }
};

namespace detail {
template <class T, int K, int N, class Sync> struct exchange {
  struct storage { alignas(T) unsigned char v[N * K][sizeof(T)]; };
  template <class To, class From>
  __device__ __forceinline__ static void move(storage& memory, const T (&in)[K], T (&out)[K], To to, From from) {
    T* v = (T*)memory.v;
    for (int i = 0; i < K; ++i) if (const int r = to(i); r >= 0) v[r] = in[i];
    Sync{}();
    for (int i = 0; i < K; ++i) out[i] = v[from(i)];
    Sync{}();
  }
};
#define __FTL_EXCHANGE(N) \
  __device__ void StripedToBlocked(const T (&in)[K], T (&out)[K]) { \
    Exchange::move(memory, in, out, [&](int i) { return tid + i * N; }, [&](int i) { return tid * K + i; }); \
  } \
  __device__ void BlockedToStriped(const T (&in)[K], T (&out)[K]) { \
    Exchange::move(memory, in, out, [&](int i) { return tid * K + i; }, [&](int i) { return tid + i * N; }); \
  } \
  template <class R> __device__ void ScatterToBlocked(const T (&in)[K], T (&out)[K], R (&rank)[K]) { \
    Exchange::move(memory, in, out, [&](int i) { return (int)rank[i]; }, [&](int i) { return tid * K + i; }); \
  } \
  template <class R> __device__ void ScatterToStriped(const T (&in)[K], T (&out)[K], R (&rank)[K]) { \
    Exchange::move(memory, in, out, [&](int i) { return (int)rank[i]; }, [&](int i) { return tid + i * N; }); \
  } \
  template <class R> __device__ void ScatterToStripedGuarded(const T (&in)[K], T (&out)[K], R (&rank)[K]) { \
    ScatterToStriped(in, out, rank); \
  } \
  template <class R, class V> \
  __device__ void ScatterToStripedFlagged(const T (&in)[K], T (&out)[K], R (&rank)[K], V (&valid)[K]) { \
    const auto to = [&](int i) { return valid[i] ? (int)rank[i] : -1; }; \
    Exchange::move(memory, in, out, to, [&](int i) { return tid + i * N; }); \
  } \
  template <class R> \
  __device__ void ScatterToStripedGuarded(T (&io)[K], R (&rank)[K]) { ScatterToStriped(io, io, rank); } \
  template <class R, class V> __device__ void ScatterToStripedFlagged(T (&io)[K], R (&rank)[K], V (&valid)[K]) { \
    ScatterToStripedFlagged(io, io, rank, valid); \
  } \
  __device__ void StripedToBlocked(T (&io)[K]) { StripedToBlocked(io, io); } \
  __device__ void BlockedToStriped(T (&io)[K]) { BlockedToStriped(io, io); } \
  template <class R> __device__ void ScatterToBlocked(T (&io)[K], R (&rank)[K]) { ScatterToBlocked(io, io, rank); } \
  template <class R> __device__ void ScatterToStriped(T (&io)[K], R (&rank)[K]) { ScatterToStriped(io, io, rank); }
}

template <class T, int X, int K, bool = false, int Y = 1, int Z = 1, int = 0> class BlockExchange {
  typedef detail::exchange<T, K, X * Y * Z, detail::block_sync> Exchange;

 public:
  __FTL_CUB_STORAGE(: Exchange::storage {})
  __FTL_CUB_BLOCK(BlockExchange)
  __FTL_EXCHANGE((X * Y * Z))
  __device__ void BlockedToWarpStriped(const T (&in)[K], T (&out)[K]) {
    Exchange::move(memory, in, out, [&](int i) { return tid * K + i; }, [&](int i) { return in_warp(i); });
  }
  __device__ void WarpStripedToBlocked(const T (&in)[K], T (&out)[K]) {
    Exchange::move(memory, in, out, [&](int i) { return in_warp(i); }, [&](int i) { return tid * K + i; });
  }
  __device__ void BlockedToWarpStriped(T (&io)[K]) { BlockedToWarpStriped(io, io); }
  __device__ void WarpStripedToBlocked(T (&io)[K]) { WarpStripedToBlocked(io, io); }

 private:
  __device__ int in_warp(int i) const {
    const int first = tid / 32 * 32, lanes = X * Y * Z - first < 32 ? X * Y * Z - first : 32;
    return first * K + (tid - first) + i * lanes;
  }
};
template <class T, int K, int Lanes = 32, int = 0> class WarpExchange {
  typedef detail::exchange<T, K, Lanes, detail::warp_sync> Exchange;

 public:
  __FTL_CUB_STORAGE(: Exchange::storage {})
  __FTL_CUB_WARP(WarpExchange)
  __FTL_EXCHANGE(Lanes)
};

template <class T, int X, int Y = 1, int Z = 1, int = 0> class BlockShuffle {
  enum { N = X * Y * Z };

 public:
  __FTL_CUB_STORAGE({ alignas(T) unsigned char v[N][2][sizeof(T)]; })
  __FTL_CUB_BLOCK(BlockShuffle)
  __device__ void Offset(T in, T& out, int distance = 1) {
    T* v = (T*)memory.v;
    v[tid] = in;
    __syncthreads();
    if (tid + distance >= 0 && tid + distance < N) out = v[tid + distance];
    __syncthreads();
  }
  __device__ void Rotate(T in, T& out, unsigned distance = 1) {
    T* v = (T*)memory.v;
    v[tid] = in;
    __syncthreads();
    out = v[(tid + distance) % N];
    __syncthreads();
  }
  template <int K> __device__ void Up(T (&in)[K], T (&out)[K]) {
    T last = in[K - 1], from = in[0];
    Offset(last, from, -1);
    for (int i = K - 1; i > 0; --i) out[i] = in[i - 1];
    out[0] = from;
  }
  template <int K> __device__ void Down(T (&in)[K], T (&out)[K]) {
    T first = in[0], from = in[K - 1];
    Offset(first, from, 1);
    for (int i = 0; i < K - 1; ++i) out[i] = in[i + 1];
    out[K - 1] = from;
  }
};

template <class T, int X, int Y = 1, int Z = 1, int = 0> class BlockDiscontinuity {
  typedef BlockShuffle<T, X, Y, Z> Shuffle;
  enum { N = X * Y * Z };

 public:
  __FTL_CUB_STORAGE({ typename Shuffle::TempStorage shuffle; })
  __FTL_CUB_BLOCK(BlockDiscontinuity)
  template <int K, class F, class Op>
  __device__ void FlagHeads(F (&flags)[K], T (&in)[K], Op differ) { heads(flags, in, differ, nullptr); }
  template <int K, class F, class Op>
  __device__ void FlagHeads(F (&flags)[K], T (&in)[K], Op differ, T before) { heads(flags, in, differ, &before); }
  template <int K, class F, class Op>
  __device__ void FlagTails(F (&flags)[K], T (&in)[K], Op differ) { tails(flags, in, differ, nullptr); }
  template <int K, class F, class Op>
  __device__ void FlagTails(F (&flags)[K], T (&in)[K], Op differ, T after) { tails(flags, in, differ, &after); }
  template <int K, class F, class Op>
  __device__ void FlagHeadsAndTails(F (&head)[K], F (&tail)[K], T (&in)[K], Op differ) {
    heads(head, in, differ, nullptr), tails(tail, in, differ, nullptr);
  }

 private:
  template <int K, class F, class Op> __device__ void heads(F (&flags)[K], T (&in)[K], Op& differ, const T* before) {
    T p = in[0];
    Shuffle(memory.shuffle).Offset(in[K - 1], p, -1);
    if (tid == 0 && before) p = *before;
    flags[0] = tid == 0 && !before ? 1 : (F)(differ(p, in[0]) ? 1 : 0);
    for (int i = 1; i < K; ++i) flags[i] = (F)(differ(in[i - 1], in[i]) ? 1 : 0);
  }
  template <int K, class F, class Op> __device__ void tails(F (&flags)[K], T (&in)[K], Op& differ, const T* after) {
    T p = in[0];
    Shuffle(memory.shuffle).Offset(in[0], p, 1);
    if (tid == N - 1 && after) p = *after;
    flags[K - 1] = tid == N - 1 && !after ? 1 : (F)(differ(in[K - 1], p) ? 1 : 0);
    for (int i = 0; i < K - 1; ++i) flags[i] = (F)(differ(in[i], in[i + 1]) ? 1 : 0);
  }
};

template <class T, int X, int Y = 1, int Z = 1, int = 0> class BlockAdjacentDifference {
  typedef BlockShuffle<T, X, Y, Z> Shuffle;
  enum { N = X * Y * Z };

 public:
  __FTL_CUB_STORAGE({ typename Shuffle::TempStorage shuffle; })
  __FTL_CUB_BLOCK(BlockAdjacentDifference)
  template <int K, class O, class Op>
  __device__ void SubtractLeft(T (&in)[K], O (&out)[K], Op op) { left(in, out, op, nullptr); }
  template <int K, class O, class Op>
  __device__ void SubtractLeft(T (&in)[K], O (&out)[K], Op op, T before) { left(in, out, op, &before); }
  template <int K, class O, class Op>
  __device__ void SubtractRight(T (&in)[K], O (&out)[K], Op op) { right(in, out, op, nullptr); }
  template <int K, class O, class Op>
  __device__ void SubtractRight(T (&in)[K], O (&out)[K], Op op, T after) { right(in, out, op, &after); }

 private:
  template <int K, class O, class Op> __device__ void left(T (&in)[K], O (&out)[K], Op& op, const T* before) {
    T p = in[0];
    Shuffle(memory.shuffle).Offset(in[K - 1], p, -1);
    for (int i = K - 1; i > 0; --i) out[i] = op(in[i], in[i - 1]);
    if (!tid && before) p = *before;
    out[0] = tid || before ? (O)op(in[0], p) : (O)in[0];
  }
  template <int K, class O, class Op> __device__ void right(T (&in)[K], O (&out)[K], Op& op, const T* after) {
    T p = in[0];
    Shuffle(memory.shuffle).Offset(in[0], p, 1);
    for (int i = 0; i < K - 1; ++i) out[i] = op(in[i], in[i + 1]);
    const bool last = tid == N - 1;
    if (last && after) p = *after;
    out[K - 1] = !last || after ? (O)op(in[K - 1], p) : (O)in[K - 1];
  }
};

template <class K, int X, int M, class V = NullType, int = 4, bool = true, BlockScanAlgorithm = BLOCK_SCAN_WARP_SCANS,
          cudaSharedMemConfig = cudaSharedMemBankSizeFourByte, int Y = 1, int Z = 1, int = 0>
class BlockRadixSort {
  enum { N = X * Y * Z };
  static constexpr bool pairs = !__is_same(V, NullType);
  typedef std::conditional_t<pairs, V, char> StoredValue;
  typedef detail::exchange<K, M, N, detail::block_sync> KeyExchange;
  typedef detail::exchange<StoredValue, M, N, detail::block_sync> ValueExchange;
  enum { digit_bits = 4, half = 8, rows = half + 1 };
  static_assert(N * M < 1 << 16, "too many items for counters of 16 bits");
  typedef unsigned short half_word;
  typedef detail::scan_core<unsigned, N> CounterScan;
  struct counters {
    unsigned words[N * rows];
    typename CounterScan::storage sums;
  };
  union workspace {
    typename KeyExchange::storage keys;
    typename ValueExchange::storage values;
    counters digits;
  };

 public:
  __FTL_CUB_STORAGE({ workspace work; })
  __FTL_CUB_BLOCK(BlockRadixSort)
#define __FTL_RADIX_SORT(Name, Desc, Striped) \
  __device__ void Name(K (&k)[M], int begin = 0, int end = sizeof(K) * 8) { \
    sort(k, (V*)nullptr, begin, end, Desc, Striped); \
  } \
  __device__ void Name(K (&k)[M], V (&v)[M], int begin = 0, int end = sizeof(K) * 8) { \
    sort(k, &v[0], begin, end, Desc, Striped); \
  }
  __FTL_RADIX_SORT(Sort, false, false)
  __FTL_RADIX_SORT(SortDescending, true, false)
  __FTL_RADIX_SORT(SortBlockedToStriped, false, true)
  __FTL_RADIX_SORT(SortDescendingBlockedToStriped, true, true)
#undef __FTL_RADIX_SORT

 private:
  __device__ void sort(K (&keys)[M], V* values, int begin, int end, bool descending, bool striped) {
    for (int bit = begin; bit < end || (bit == begin && striped); bit += digit_bits) {
      const int bits = end - bit < digit_bits ? end - bit : digit_bits;
      int rank[M];
      half_word* counter[M];
      for (int row = 0; row < rows; ++row) memory.work.digits.words[row * N + tid] = 0;
      for (int i = 0; i < M; ++i) {
        const unsigned digit = (unsigned)(RadixBits<K>::get(keys[i], descending) >> bit) & (1u << bits) - 1;
        counter[i] = (half_word*)&memory.work.digits.words[digit % half * N + tid] + digit / half;
        rank[i] = (*counter[i])++;
      }
      __syncthreads();
      add_up(memory.work.digits);
      __syncthreads();
      for (int i = 0; i < M; ++i) rank[i] += *counter[i];
      __syncthreads();
      const bool last = striped && bit + digit_bits >= end;
      const auto to = [&](int i) { return rank[i]; };
      const auto from = [&](int i) { return last ? tid + i * N : tid * M + i; };
      KeyExchange::move(memory.work.keys, keys, keys, to, from);
      if constexpr (pairs)
        if (values) ValueExchange::move(memory.work.values, *(V(*)[M])values, *(V(*)[M])values, to, from);
    }
  }
  __device__ void add_up(counters& digits) {
    unsigned* own = digits.words + tid * rows;
    unsigned count[rows], sum = 0, total;
    for (int i = 0; i < rows; ++i) count[i] = own[i], sum += count[i];
    Sum op;
    unsigned next = CounterScan::run(digits.sums, tid, sum, op, detail::block_sync{}, total);
    if (tid == 0) next = 0;
    next += total << 16;
    for (int i = 0; i < rows; ++i) own[i] = next, next += count[i];
  }
};

namespace detail {
template <class K, class V, int M, int N, class Sync> struct merge_sorter {
  static constexpr bool pairs = !__is_same(V, NullType);
  struct storage {
    alignas(K) unsigned char keys[N * M][sizeof(K)];
    alignas(V) unsigned char values[pairs ? N * M : 1][sizeof(V)];
  };
  template <class C> __device__ static void run(storage& memory, int tid, K (&keys)[M], V* values, C& less, int valid) {
    const bool full = valid == N * M;
    int own_count = valid - tid * M;
    own_count = full || own_count > M ? M : own_count < 0 ? 0 : own_count;
    for (int round = 0; round < M; ++round)
      for (int i = round & 1; i + 1 < M; i += 2)
        if (i + 1 < own_count && less(keys[i + 1], keys[i])) {
          const K key = keys[i];
          keys[i] = keys[i + 1], keys[i + 1] = key;
          if constexpr (pairs) {
            const V value = values[i];
            values[i] = values[i + 1], values[i + 1] = value;
          }
        }
    K* shared_keys = (K*)memory.keys;
    V* shared_values = (V*)memory.values;
    for (int threads = 1; threads < N; threads *= 2) {
      for (int i = 0; i < M; ++i)
        if (i < own_count) {
          shared_keys[tid * M + i] = keys[i];
          if constexpr (pairs) shared_values[tid * M + i] = values[i];
        }
      Sync{}();
      const int width = threads * M, first_item = tid * M, base = (tid & -2 * threads) * M;
      const int mid = base + width < valid ? base + width : valid;
      const int end = base + 2 * width < valid ? base + 2 * width : valid;
      if (full || first_item < end) {
        const int diagonal = first_item - base, first_count = mid - base, second_count = end - mid;
        int low = diagonal > second_count ? diagonal - second_count : 0;
        int high = diagonal < first_count ? diagonal : first_count;
        while (low < high) {
          const int middle = (low + high) / 2;
          if (less(shared_keys[mid + diagonal - 1 - middle], shared_keys[base + middle])) high = middle;
          else low = middle + 1;
        }
        int i = base + low, j = mid + diagonal - low;
        K left = shared_keys[i < mid ? i : first_item], right = shared_keys[j < end ? j : first_item];
        for (int place = 0; place < M; ++place)
          if (full || first_item + place < end) {
            const bool second = i >= mid || (j < end && less(right, left));
            keys[place] = second ? right : left;
            if constexpr (pairs) values[place] = shared_values[second ? j : i];
            const int next = second ? ++j : ++i;
            const K key = shared_keys[next < (second ? end : mid) ? next : first_item];
            (second ? right : left) = key;
          }
      }
      Sync{}();
    }
  }
};
#define __FTL_MERGE_SORT(Total) \
  template <class C> \
  __device__ void Sort(K (&k)[M], C less) { Sorter::run(memory, tid, k, (V*)nullptr, less, Total); } \
  template <class C> \
  __device__ void Sort(K (&k)[M], V (&v)[M], C less) { Sorter::run(memory, tid, k, &v[0], less, Total); } \
  template <class C> \
  __device__ void Sort(K (&k)[M], C less, int valid, K) { Sorter::run(memory, tid, k, (V*)nullptr, less, valid); } \
  template <class C> \
  __device__ void Sort(K (&k)[M], V (&v)[M], C less, int valid, K) { \
    Sorter::run(memory, tid, k, &v[0], less, valid); \
  } \
  template <class C> __device__ void StableSort(K (&k)[M], C less) { Sort(k, less); } \
  template <class C> __device__ void StableSort(K (&k)[M], V (&v)[M], C less) { Sort(k, v, less); } \
  template <class C> __device__ void StableSort(K (&k)[M], C less, int valid, K none) { Sort(k, less, valid, none); } \
  template <class C> \
  __device__ void StableSort(K (&k)[M], V (&v)[M], C less, int valid, K none) { Sort(k, v, less, valid, none); }
}

template <class K, int X, int M, class V = NullType, int Y = 1, int Z = 1> class BlockMergeSort {
  typedef detail::merge_sorter<K, V, M, X * Y * Z, detail::block_sync> Sorter;

 public:
  __FTL_CUB_STORAGE(: Sorter::storage {})
  __FTL_CUB_BLOCK(BlockMergeSort)
  __FTL_MERGE_SORT((X * Y * Z * M))
};
template <class K, int M, int Lanes = 32, class V = NullType, int = 0> class WarpMergeSort {
  typedef detail::merge_sorter<K, V, M, Lanes, detail::warp_sync> Sorter;

 public:
  __FTL_CUB_STORAGE(: Sorter::storage {})
  __FTL_CUB_WARP(WarpMergeSort)
  __FTL_MERGE_SORT((Lanes * M))
};

template <class T, int X, int K, int Bins, BlockHistogramAlgorithm = BLOCK_HISTO_SORT, int Y = 1, int Z = 1, int = 0>
class BlockHistogram {
 public:
  __FTL_CUB_STORAGE({ char unused; })
  __FTL_CUB_BLOCK(BlockHistogram)
  template <class C> __device__ void InitHistogram(C (&h)[Bins]) {
    for (int i = tid; i < Bins; i += X * Y * Z) h[i] = 0;
    __syncthreads();
  }
  template <class C> __device__ void Composite(T (&in)[K], C (&h)[Bins]) {
    static_assert(sizeof(C) == 4 || sizeof(C) == 8, "BlockHistogram counters are 32 or 64 bits wide");
    for (int i = 0; i < K; ++i) {
      if constexpr (std::is_floating_point_v<C>) atomicAdd(&h[(unsigned)in[i]], C{1});
      else if constexpr (sizeof(C) == 4) atomicAdd((unsigned*)&h[(unsigned)in[i]], 1u);
      else atomicAdd((unsigned long long*)&h[(unsigned)in[i]], 1ull);
    }
    __syncthreads();
  }
  template <class C> __device__ void Histogram(T (&in)[K], C (&h)[Bins]) { InitHistogram(h), Composite(in, h); }
};

template <class T, int K, class I>
__device__ void LoadDirectBlocked(int tid, I in, T (&out)[K]) { for (int i = 0; i < K; ++i) out[i] = in[tid * K + i]; }
template <class T, int K, class I> __device__ void LoadDirectBlocked(int tid, I in, T (&out)[K], int valid) {
  for (int i = 0; i < K; ++i) if (tid * K + i < valid) out[i] = in[tid * K + i];
}
template <int N, class T, int K, class I>
__device__ void LoadDirectStriped(int tid, I in, T (&out)[K]) { for (int i = 0; i < K; ++i) out[i] = in[tid + i * N]; }
template <int N, class T, int K, class I> __device__ void LoadDirectStriped(int tid, I in, T (&out)[K], int valid) {
  for (int i = 0; i < K; ++i) if (tid + i * N < valid) out[i] = in[tid + i * N];
}
template <class T, int K, class O>
__device__ void StoreDirectBlocked(int tid, O out, T (&in)[K]) { for (int i = 0; i < K; ++i) out[tid * K + i] = in[i]; }
template <class T, int K, class O> __device__ void StoreDirectBlocked(int tid, O out, T (&in)[K], int valid) {
  for (int i = 0; i < K; ++i) if (tid * K + i < valid) out[tid * K + i] = in[i];
}
template <int N, class T, int K, class O>
__device__ void StoreDirectStriped(int tid, O out, T (&in)[K]) { for (int i = 0; i < K; ++i) out[tid + i * N] = in[i]; }
template <int N, class T, int K, class O> __device__ void StoreDirectStriped(int tid, O out, T (&in)[K], int valid) {
  for (int i = 0; i < K; ++i) if (tid + i * N < valid) out[tid + i * N] = in[i];
}

namespace detail {
constexpr int exchange_threads(int count, BlockLoadAlgorithm algorithm) {
  if (algorithm == BLOCK_LOAD_WARP_TRANSPOSE_TIMESLICED) return CUB_PTX_WARP_THREADS;
  return algorithm == BLOCK_LOAD_WARP_TRANSPOSE ? count : 0;
}
constexpr int exchange_threads(int count, BlockStoreAlgorithm algorithm) {
  if (algorithm == BLOCK_STORE_WARP_TRANSPOSE_TIMESLICED) return CUB_PTX_WARP_THREADS;
  return algorithm == BLOCK_STORE_WARP_TRANSPOSE ? count : 0;
}
constexpr int exchange_threads(int, WarpLoadAlgorithm) { return 0; }
constexpr int exchange_threads(int, WarpStoreAlgorithm) { return 0; }

template <class T, int K, int N, auto Algorithm> struct warp_transfer {
  static constexpr int width = CUB_PTX_WARP_THREADS;
  static constexpr int threads = K == 1 ? 0 : exchange_threads(N, Algorithm);
  using Slot = std::conditional_t<threads != 0, Uninitialized<T>, char>;
  Slot tile[threads ? threads * K : 1];

  __device__ __forceinline__ T& at(unsigned index) {
    constexpr unsigned bank_bytes = 4;
    constexpr unsigned mask = sizeof(T) * K <= bank_bytes ? 0 : ((K & -K) - 1) & (width - 1);
    return tile[index ^ ((index / width) & mask)].Alias();
  }

  template <bool Store, class Iterator>
  __device__ __forceinline__ void move(int tid, Iterator memory, T (&items)[K], int valid) {
    const int first = tid / width * width;
    const int lanes = N % width && N - first < width ? N - first : width;
    const bool full = valid == N * K;
    for (int base = 0; base < N; base += threads) {
      if constexpr (threads < N) {
        if (base) __syncthreads();
        if (first != base) continue;
      }
      const auto blocked = [&] {
        for (int i = 0; i < K; ++i) {
          const int index = tid * K + i;
          if (!full && index >= valid) break;
          T& slot = at(index - base * K);
          if constexpr (Store) slot = items[i];
          else items[i] = slot;
        }
      };
      const auto striped = [&] {
        for (int i = 0; i < K; ++i) {
          const int index = first * K + (tid - first) + i * lanes;
          if (full || index < valid) {
            T& slot = at(index - base * K);
            if constexpr (Store) memory[index] = slot;
            else slot = memory[index];
          }
        }
      };
      if constexpr (Store) blocked();
      else striped();
      __syncwarp();
      if constexpr (Store) striped();
      else blocked();
    }
  }
};
}

#define __FTL_LOAD(Name, Algorithm, Params, Default, Dims, Striped, Threads, Tid) \
  template <class T, Params, Algorithm A = Default, Dims> class Name { \
   public: \
    __FTL_CUB_STORAGE(: detail::warp_transfer<T, K, Threads, A> {}) \
    __device__ Name() : memory(detail::private_storage<_TempStorage>::get()), tid(Tid) {} \
    __device__ Name(TempStorage& storage) : memory(storage.Alias()), tid(Tid) {} \
    template <class I> __device__ void Load(I in, T (&out)[K]) { \
      if constexpr (_TempStorage::threads) Load(in, out, (Threads) * K); \
      else if constexpr (A == Striped) LoadDirectStriped<Threads>(tid, in, out); \
      else LoadDirectBlocked(tid, in, out); \
    } \
    template <class I> __device__ void Load(I in, T (&out)[K], int valid) { \
      if constexpr (_TempStorage::threads) memory.template move<false>(tid, in, out, valid); \
      else if constexpr (A == Striped) LoadDirectStriped<Threads>(tid, in, out, valid); \
      else LoadDirectBlocked(tid, in, out, valid); \
    } \
    template <class I, class D> __device__ void Load(I in, T (&out)[K], int valid, D fill) { \
      for (T& value : out) value = fill; \
      Load(in, out, valid); \
    } \
  };
#define __FTL_STORE(Name, Algorithm, Params, Default, Dims, Striped, Threads, Tid) \
  template <class T, Params, Algorithm A = Default, Dims> class Name { \
   public: \
    __FTL_CUB_STORAGE(: detail::warp_transfer<T, K, Threads, A> {}) \
    __device__ Name() : memory(detail::private_storage<_TempStorage>::get()), tid(Tid) {} \
    __device__ Name(TempStorage& storage) : memory(storage.Alias()), tid(Tid) {} \
    template <class O> __device__ void Store(O out, T (&in)[K]) { \
      if constexpr (_TempStorage::threads) Store(out, in, (Threads) * K); \
      else if constexpr (A == Striped) StoreDirectStriped<Threads>(tid, out, in); \
      else StoreDirectBlocked(tid, out, in); \
    } \
    template <class O> __device__ void Store(O out, T (&in)[K], int valid) { \
      if constexpr (_TempStorage::threads) memory.template move<true>(tid, out, in, valid); \
      else if constexpr (A == Striped) StoreDirectStriped<Threads>(tid, out, in, valid); \
      else StoreDirectBlocked(tid, out, in, valid); \
    } \
  };
#define __FTL_COMMA ,
__FTL_LOAD(BlockLoad, BlockLoadAlgorithm, int X __FTL_COMMA int K, BLOCK_LOAD_DIRECT,
           int Y = 1 __FTL_COMMA int Z = 1 __FTL_COMMA int = 0, BLOCK_LOAD_STRIPED, X * Y * Z, RowMajorTid(X, Y, Z))
__FTL_STORE(BlockStore, BlockStoreAlgorithm, int X __FTL_COMMA int K, BLOCK_STORE_DIRECT,
            int Y = 1 __FTL_COMMA int Z = 1 __FTL_COMMA int = 0, BLOCK_STORE_STRIPED, X * Y * Z, RowMajorTid(X, Y, Z))
__FTL_LOAD(WarpLoad, WarpLoadAlgorithm, int K, WARP_LOAD_DIRECT, int Lanes = CUB_PTX_WARP_THREADS __FTL_COMMA int = 0,
           WARP_LOAD_STRIPED, Lanes, (int)__ftl_laneid() % Lanes)
__FTL_STORE(WarpStore, WarpStoreAlgorithm, int K, WARP_STORE_DIRECT,
            int Lanes = CUB_PTX_WARP_THREADS __FTL_COMMA int = 0, WARP_STORE_STRIPED, Lanes,
            (int)__ftl_laneid() % Lanes)
#undef __FTL_LOAD
#undef __FTL_STORE
#undef __FTL_COMMA
}
