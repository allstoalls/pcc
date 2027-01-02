// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include "cuda_runtime.h"
#include <cuda/atomic>

#define __FTL_CG __device__ __attribute__((always_inline))

template <class T, class F> __ftl_d T __ftl_by_words(const T& v, F shuffle) {
  constexpr int n = (sizeof(T) + 3) / 4;
  if constexpr (sizeof(T) == 4 && (__is_same(T, float) || __is_same(T, int) || __is_same(T, unsigned))) {
    return __builtin_bit_cast(T, shuffle(__builtin_bit_cast(unsigned, v)));
  } else {
    unsigned words[n];
    words[n - 1] = 0;
    __builtin_memcpy(words, &v, sizeof(T));
    for (int i = 0; i < n; ++i) words[i] = shuffle(words[i]);
    struct {
      alignas(T) char bytes[sizeof(T)];
    } result;
    __builtin_memcpy(&result, words, sizeof(T));
    return __builtin_bit_cast(T, result);
  }
}

namespace cooperative_groups { namespace __v1 {

typedef unsigned int thread_rank_t;

struct thread_block {
  static __FTL_CG void sync() { __syncthreads(); }
  static __FTL_CG thread_rank_t thread_rank() {
    return (threadIdx.z * blockDim.y + threadIdx.y) * blockDim.x + threadIdx.x;
  }
  static __FTL_CG thread_rank_t size() { return blockDim.x * blockDim.y * blockDim.z; }
  static __FTL_CG thread_rank_t num_threads() { return size(); }
  static __FTL_CG thread_rank_t get_num_threads() { return size(); }
  static __FTL_CG thread_rank_t get_thread_rank() { return thread_rank(); }
  static __FTL_CG dim3 group_index() { return blockIdx; }
  static __FTL_CG dim3 thread_index() { return threadIdx; }
  static __FTL_CG dim3 group_dim() { return blockDim; }
  static __FTL_CG dim3 dim_threads() { return blockDim; }
  static __FTL_CG bool is_valid() { return true; }
};
__ftl_d thread_block this_thread_block() { return {}; }

inline __device__ unsigned __ftl_grid_gate[2];

struct grid_group {
  static __FTL_CG void sync() {
    __syncthreads();
    if (num_blocks() > 1) {
      if (thread_block::thread_rank() == 0) {
        volatile unsigned* gate = &__ftl_grid_gate[0];
        const unsigned before = atomicAdd(&__ftl_grid_gate[0], 0u);
        __threadfence();
        if (atomicAdd(&__ftl_grid_gate[1], 1u) + 1u == (unsigned)num_blocks()) {
          atomicExch(&__ftl_grid_gate[1], 0u);
          __threadfence();
          atomicAdd(&__ftl_grid_gate[0], 1u);
        } else {
          while (*gate == before) __nanosleep(64);
        }
        __threadfence();
      }
      __syncthreads();
    }
  }
  static __FTL_CG unsigned long long block_rank() {
    return ((unsigned long long)blockIdx.z * gridDim.y + blockIdx.y) * gridDim.x + blockIdx.x;
  }
  static __FTL_CG unsigned long long num_blocks() { return (unsigned long long)gridDim.x * gridDim.y * gridDim.z; }
  static __FTL_CG unsigned long long thread_rank() {
    return block_rank() * thread_block::size() + thread_block::thread_rank();
  }
  static __FTL_CG unsigned long long size() { return num_blocks() * thread_block::size(); }
  static __FTL_CG unsigned long long num_threads() { return size(); }
  static __FTL_CG dim3 block_index() { return blockIdx; }
  static __FTL_CG dim3 group_dim() { return gridDim; }
  static __FTL_CG dim3 dim_blocks() { return gridDim; }
  static __FTL_CG unsigned long long cluster_rank() {
    const dim3 i = __clusterIdx(), n = __clusterGridDimInClusters();
    return ((unsigned long long)i.z * n.y + i.y) * n.x + i.x;
  }
  static __FTL_CG unsigned long long num_clusters() {
    const dim3 n = __clusterGridDimInClusters();
    return (unsigned long long)n.x * n.y * n.z;
  }
  static __FTL_CG dim3 cluster_index() { return __clusterIdx(); }
  static __FTL_CG dim3 dim_clusters() { return __clusterGridDimInClusters(); }
  static __FTL_CG bool is_valid() {
    unsigned low, high;
    asm volatile("mov.b32 %0, %%envreg1; mov.b32 %1, %%envreg2;" : "=r"(low), "=r"(high));
    return (low | high) != 0;
  }
};
__ftl_d grid_group this_grid() { return {}; }

struct cluster_group {
  static __FTL_CG void arrive() { __cluster_barrier_arrive(); }
  static __FTL_CG void wait() { __cluster_barrier_wait(); }
  static __FTL_CG void sync() { arrive(), wait(); }
  struct arrival_token {};
  static __FTL_CG arrival_token barrier_arrive() { return arrive(), arrival_token{}; }
  static __FTL_CG void barrier_wait(arrival_token&& = arrival_token{}) { wait(); }
  static __FTL_CG unsigned int block_rank() { return __clusterRelativeBlockRank(); }
  static __FTL_CG unsigned int num_blocks() { return __clusterSizeInBlocks(); }
  static __FTL_CG dim3 block_index() { return __clusterRelativeBlockIdx(); }
  static __FTL_CG dim3 dim_blocks() { return __clusterDim(); }
  static __FTL_CG thread_rank_t thread_rank() {
    return block_rank() * thread_block::size() + thread_block::thread_rank();
  }
  static __FTL_CG thread_rank_t num_threads() { return num_blocks() * thread_block::size(); }
  static __FTL_CG thread_rank_t size() { return num_threads(); }
  static __FTL_CG dim3 thread_index() {
    const dim3 b = block_index();
    return dim3(b.x * blockDim.x + threadIdx.x, b.y * blockDim.y + threadIdx.y, b.z * blockDim.z + threadIdx.z);
  }
  static __FTL_CG dim3 dim_threads() {
    const dim3 n = dim_blocks();
    return dim3(n.x * blockDim.x, n.y * blockDim.y, n.z * blockDim.z);
  }
  static __FTL_CG bool is_valid() { return true; }
  template <class T>
  static __FTL_CG T* map_shared_rank(T* p, int rank) { return (T*)__cluster_map_shared_rank(p, rank); }
  static __FTL_CG int query_shared_rank(const void* p) { return __cluster_query_shared_rank(p); }
};
__ftl_d cluster_group this_cluster() { return {}; }

struct __ftl_lanes {
  unsigned mask;
  __FTL_CG thread_rank_t thread_rank() const { return (thread_rank_t)__popc(mask & __ftl_lanemask_lt()); }
  __FTL_CG thread_rank_t size() const { return (thread_rank_t)__popc(mask); }
  __FTL_CG thread_rank_t num_threads() const { return size(); }
  __FTL_CG thread_rank_t get_num_threads() const { return size(); }
  __FTL_CG bool is_valid() const { return true; }
  __FTL_CG void sync() const { __syncwarp(mask); }
  __FTL_CG unsigned __lane(int rank) const {
    if (rank == 0) return (unsigned)__ffs((int)mask) - 1u;
    return mask == 0xffffffffu ? (unsigned)rank & 31u : __fns(mask, 0, rank + 1);
  }
  __FTL_CG unsigned __pack(unsigned lanes) const {
    if (mask == 0xffffffffu) return lanes;
    unsigned r = 0, m = mask;
    for (int i = 0; m; ++i, m &= m - 1) r |= ((lanes >> (__ffs((int)m) - 1)) & 1u) << i;
    return r;
  }
  __FTL_CG int any(int p) const { return __any_sync(mask, p); }
  __FTL_CG int all(int p) const { return __all_sync(mask, p); }
  __FTL_CG unsigned ballot(int p) const { return __pack(__ballot_sync(mask, p)); }
  template <class T> __FTL_CG T shfl(T v, int rank) const {
    const unsigned lane = __lane((int)((unsigned)rank % size())), m = mask;
    return __ftl_by_words(v, [=](unsigned w) { return __ftl_shfl_idx(w, lane, 31, m); });
  }
  template <class T> __FTL_CG T shfl_up(T v, int delta) const {
    const int r = (int)thread_rank() - delta;
    const unsigned lane = r >= 0 ? __lane(r) : __ftl_laneid(), m = mask;
    return __ftl_by_words(v, [=](unsigned w) { return __ftl_shfl_idx(w, lane, 31, m); });
  }
  template <class T> __FTL_CG T shfl_down(T v, int delta) const {
    const int r = (int)thread_rank() + delta;
    const unsigned lane = r < (int)size() ? __lane(r) : __ftl_laneid(), m = mask;
    return __ftl_by_words(v, [=](unsigned w) { return __ftl_shfl_idx(w, lane, 31, m); });
  }
  template <class T> __FTL_CG unsigned match_any(T v) const { return __pack(__match_any_sync(mask, v)); }
  template <class T>
  __FTL_CG unsigned match_all(T v, int& pred) const { return __pack(__match_all_sync(mask, v, &pred)); }
};

struct coalesced_group : __ftl_lanes {
  thread_rank_t __rank = 0, __count = 1;
  __FTL_CG thread_rank_t meta_group_rank() const { return __rank; }
  __FTL_CG thread_rank_t meta_group_size() const { return __count; }
};
__ftl_d coalesced_group coalesced_threads() { return {{__activemask()}}; }

template <unsigned N, class Parent> struct __ftl_tile_place {
  static __FTL_CG thread_rank_t meta_group_rank() { return Parent::thread_rank() / N; }
  static __FTL_CG thread_rank_t meta_group_size() { return (Parent::size() + N - 1) / N; }
};
template <unsigned N> struct __ftl_tile_place<N, void> {
  thread_rank_t __rank, __count;
  __FTL_CG thread_rank_t meta_group_rank() const { return __rank; }
  __FTL_CG thread_rank_t meta_group_size() const { return __count; }
};

template <unsigned N, class Parent = void> struct thread_block_tile : __ftl_tile_place<N, Parent> {
  static_assert(N && (N & (N - 1)) == 0 && N <= 32, "tiled_partition<N>: N must be a power of two up to 32");
  static constexpr unsigned numThreads = N;
  template <class Q> requires __is_void(Q) __FTL_CG operator thread_block_tile<N, Q>() const {
    return {{this->meta_group_rank(), this->meta_group_size()}};
  }
  static __FTL_CG unsigned __base() { return __ftl_laneid() & ~(N - 1); }
  static __FTL_CG unsigned __full() { return N == 32 ? 0xffffffffu : ((1u << (N & 31)) - 1u) << __base(); }
  static __FTL_CG unsigned __mask() { return __full(); }
  static __FTL_CG __ftl_lanes __present() { return {__ballot_sync(__full(), 1)}; }
  static __FTL_CG thread_rank_t thread_rank() { return __ftl_laneid() & (N - 1); }
  static constexpr __FTL_CG thread_rank_t size() { return N; }
  static constexpr __FTL_CG thread_rank_t num_threads() { return N; }
  static constexpr __FTL_CG thread_rank_t get_num_threads() { return N; }
  static __FTL_CG bool is_valid() { return true; }
  static __FTL_CG void sync() { __syncwarp(__mask()); }
  static __FTL_CG int any(int p) { return __any_sync(__mask(), p); }
  static __FTL_CG int all(int p) { return __all_sync(__mask(), p); }
  static __FTL_CG unsigned ballot(int p) { return __rel(__ballot_sync(__mask(), p)); }
  static __FTL_CG unsigned __rel(unsigned lanes) {
    return N == 32 ? lanes : (lanes >> __base()) & ((1u << (N & 31)) - 1u);
  }
  template <class T> static __FTL_CG T shfl(T v, int rank) {
    const unsigned lane = __base() + ((unsigned)rank & (N - 1)), m = __mask();
    return __ftl_by_words(v, [=](unsigned w) { return __ftl_shfl_idx(w, lane, 31, m); });
  }
  template <class T> static __FTL_CG T shfl_up(T v, int delta) {
    const unsigned m = __mask();
    return __ftl_by_words(v, [=](unsigned w) { return __ftl_shfl_up(w, (unsigned)delta, (32 - N) << 8, m); });
  }
  template <class T> static __FTL_CG T shfl_down(T v, int delta) {
    const unsigned m = __mask();
    return __ftl_by_words(v, [=](unsigned w) { return __ftl_shfl_down(w, (unsigned)delta, (32 - N) << 8 | 31, m); });
  }
  template <class T> static __FTL_CG T shfl_xor(T v, int bits) {
    const unsigned m = __mask();
    return __ftl_by_words(v, [=](unsigned w) { return __ftl_shfl_xor(w, (unsigned)bits, (32 - N) << 8 | 31, m); });
  }
  template <class T> static __FTL_CG unsigned match_any(T v) { return __rel(__match_any_sync(__mask(), v)); }
  template <class T>
  static __FTL_CG unsigned match_all(T v, int& pred) { return __rel(__match_all_sync(__mask(), v, &pred)); }
};

struct multi_warp_scratch {
  struct warp_slot {
    unsigned arrived[5];
    alignas(8) char data[32];
  };
  __FTL_CG warp_slot* slots() { return (warp_slot*)this; }
};
template <unsigned MaxBlockSize> struct block_tile_memory : multi_warp_scratch {
  char __storage[(MaxBlockSize + 31) / 32 * sizeof(multi_warp_scratch::warp_slot)];
};
struct scratched_thread_block : thread_block {
  multi_warp_scratch* __memory;
};
template <class G> __ftl_d multi_warp_scratch* __ftl_clear(multi_warp_scratch* m, const G& users) {
  if (__ftl_laneid() == 0)
    for (unsigned& n : m->slots()[thread_block::thread_rank() / 32].arrived) n = 0;
  users.sync();
  return m;
}
template <unsigned S> __ftl_d scratched_thread_block this_thread_block(block_tile_memory<S>& m) {
  scratched_thread_block b;
  b.__memory = __ftl_clear(&m, b);
  return b;
}
template <unsigned N, class Parent> requires(N > 32) struct thread_block_tile<N, Parent> : __ftl_tile_place<N, Parent> {
  static_assert((N & (N - 1)) == 0, "tiled_partition<N>: N must be a power of two");
  static constexpr unsigned numThreads = N, __warps = N / 32;
  multi_warp_scratch* __memory;
  template <class Q> requires __is_void(Q) __FTL_CG operator thread_block_tile<N, Q>() const {
    return {{this->meta_group_rank(), this->meta_group_size()}, __memory};
  }
  __FTL_CG multi_warp_scratch::warp_slot* __slots() const {
    return __memory->slots() + thread_block::thread_rank() / N * (N / 32);
  }
  static __FTL_CG unsigned __warp() { return thread_rank() / 32; }
  static __FTL_CG thread_rank_t thread_rank() { return thread_block::thread_rank() & (N - 1); }
  static constexpr __FTL_CG thread_rank_t size() { return N; }
  static constexpr __FTL_CG thread_rank_t num_threads() { return N; }
  static constexpr __FTL_CG thread_rank_t get_num_threads() { return N; }
  static __FTL_CG bool is_valid() { return true; }
  __FTL_CG void sync() const {
    if (thread_block::size() == N) return __syncthreads();
    __syncwarp();
    if (__ftl_laneid() == 0) {
      unsigned* arrived = &__slots()->arrived[__builtin_ctz(N) - 6];
      __threadfence_block();
      const unsigned round = atomicAdd(arrived, 1u) / __warps;
      while (*(volatile unsigned*)arrived / __warps == round) __nanosleep(16);
      __threadfence_block();
    }
    __syncwarp();
  }
  template <class T, unsigned First, unsigned Step, class F>
  static __FTL_CG T __fold(const multi_warp_scratch::warp_slot* s, F& f) {
    if constexpr (Step == N / 32) return *(const T*)s[First].data;
    else return f(__fold<T, First, Step * 2>(s, f), __fold<T, First + Step, Step * 2>(s, f));
  }
  template <class T, class F> __FTL_CG T __exchange(T mine, F f) const {
    static_assert(sizeof(T) <= 32, "the values of a multi-warp tile are at most 32 bytes");
    multi_warp_scratch::warp_slot* s = __slots();
    if (__ftl_laneid() == 0) *(T*)s[__warp()].data = mine;
    sync();
    T r = __fold<T, 0, 1>(s, f);
    sync();
    return r;
  }
  __FTL_CG int any(int p) const {
    return __exchange(__any_sync(0xffffffffu, p), [](int a, int b) { return a | b; });
  }
  __FTL_CG int all(int p) const {
    return __exchange(__all_sync(0xffffffffu, p), [](int a, int b) { return a & b; });
  }
};
template <unsigned N> requires(N > 32)
__ftl_d thread_block_tile<N, thread_block> tiled_partition(const scratched_thread_block& b) { return {{}, b.__memory}; }
inline constexpr unsigned __ftl_max_block_size = 1024;
template <unsigned N> requires(N > 32)
__ftl_d thread_block_tile<N, thread_block> tiled_partition(const thread_block& b) {
  __shared__ block_tile_memory<__ftl_max_block_size> own;
  b.sync();
  return {{}, __ftl_clear(&own, b)};
}
template <unsigned N, unsigned M, class P> requires(N > 32)
__ftl_d thread_block_tile<N, thread_block_tile<M, P>> tiled_partition(const thread_block_tile<M, P>& t) {
  static_assert(N <= M, "a tile cannot be larger than the tile it is made from");
  __shared__ block_tile_memory<__ftl_max_block_size> own;
  t.sync();
  return {{}, __ftl_clear(&own, t)};
}

struct thread_group {
  unsigned __mask;
  __FTL_CG thread_group(thread_block) : __mask(0) {}
  __FTL_CG thread_group(coalesced_group g) : __mask(g.mask) {}
  template <unsigned N, class P> __FTL_CG thread_group(thread_block_tile<N, P> t) : __mask(t.__mask()) {}
  explicit __FTL_CG thread_group(unsigned m) : __mask(m) {}
  __FTL_CG void sync() const {
    if (__mask) __syncwarp(__mask);
    else __syncthreads();
  }
  __FTL_CG thread_rank_t thread_rank() const {
    return __mask ? __ftl_lanes{__mask}.thread_rank() : thread_block::thread_rank();
  }
  __FTL_CG thread_rank_t size() const { return __mask ? (thread_rank_t)__popc(__mask) : thread_block::size(); }
  __FTL_CG thread_rank_t num_threads() const { return size(); }
  __FTL_CG bool is_valid() const { return true; }
};

template <unsigned N> requires(N <= 32)
__ftl_d thread_block_tile<N, thread_block> tiled_partition(const thread_block&) { return {}; }
template <unsigned N, unsigned M, class P> requires(N <= 32)
__ftl_d thread_block_tile<N, thread_block_tile<M, P>> tiled_partition(const thread_block_tile<M, P>&) {
  static_assert(N <= M, "a tile cannot be larger than the tile it is made from");
  return {};
}
__ftl_d void __ftl_check_tile_width(unsigned width) {
  if (width - 1 >= warpSize || (width & (width - 1))) __trap();
}

__ftl_d coalesced_group tiled_partition(const coalesced_group& g, unsigned n) {
  __ftl_check_tile_width(n);
  if (n >= g.size()) return g;
  const unsigned rank = g.thread_rank() / n, first = rank * n;
  unsigned remaining = g.mask, members = 0;
  for (unsigned i = 0; remaining; ++i, remaining &= remaining - 1)
    if (i >= first && i < first + n) members |= remaining & (0u - remaining);
  return {{members}, rank, (g.size() + n - 1) / n};
}
template <unsigned N>
__ftl_d coalesced_group tiled_partition(const coalesced_group& g) { return tiled_partition(g, N); }
__ftl_d thread_group tiled_partition(const thread_group& g, unsigned n) {
  if (g.__mask) return thread_group(tiled_partition(coalesced_group{{g.__mask}}, n).mask);
  __ftl_check_tile_width(n);
  if (n >= thread_block::size()) return g;
  const unsigned left = thread_block::size() - (thread_block::thread_rank() & ~31u);
  const unsigned present = left < 32 ? (1u << left) - 1u : 0xffffffffu;
  return thread_group((0xffffffffu >> (32 - n) << (__ftl_laneid() & ~(n - 1))) & present);
}

__ftl_d coalesced_group binary_partition(const coalesced_group& g, bool p) {
  const unsigned votes = __ballot_sync(g.mask, p);
  if (!votes || votes == g.mask) return {{g.mask}};
  return {{p ? votes : g.mask & ~votes}, unsigned(p), 2};
}
template <unsigned N, class P> __ftl_d coalesced_group binary_partition(const thread_block_tile<N, P>& t, bool p) {
  return binary_partition(coalesced_group{t.__present()}, p);
}
template <class L> __ftl_d coalesced_group labeled_partition(const coalesced_group& g, L label) {
  const unsigned members = __match_any_sync(g.mask, label);
  const unsigned first = members & (0u - members);
  const unsigned leaders = __ballot_sync(g.mask, first == __ftl_lanemask_eq());
  return {{members}, unsigned(__popc(leaders & (first - 1))), unsigned(__popc(leaders))};
}
template <unsigned N, class P, class L>
__ftl_d coalesced_group labeled_partition(const thread_block_tile<N, P>& t, L label) {
  return labeled_partition(coalesced_group{t.__present()}, label);
}

template <class G> __ftl_d void sync(const G& g) { g.sync(); }
template <class G> __ftl_d auto thread_rank(const G& g) { return g.thread_rank(); }
template <class G> __ftl_d auto group_size(const G& g) { return g.size(); }

template <unsigned N, class P>
__ftl_d __ftl_lanes __ftl_members(const thread_block_tile<N, P>& t) { return t.__present(); }
__ftl_d __ftl_lanes __ftl_members(const coalesced_group& g) { return g; }

template <class T> struct plus {
  __host__ __device__ __attribute__((always_inline)) T operator()(const T& a, const T& b) const { return a + b; }
};
template <class T> struct less {
  __host__ __device__ __attribute__((always_inline)) T operator()(const T& a, const T& b) const {
    return b < a ? b : a;
  }
};
template <class T> struct greater {
  __host__ __device__ __attribute__((always_inline)) T operator()(const T& a, const T& b) const {
    return a < b ? b : a;
  }
};
template <class T> struct bit_and {
  __host__ __device__ __attribute__((always_inline)) T operator()(const T& a, const T& b) const { return a & b; }
};
template <class T> struct bit_or {
  __host__ __device__ __attribute__((always_inline)) T operator()(const T& a, const T& b) const { return a | b; }
};
template <class T> struct bit_xor {
  __host__ __device__ __attribute__((always_inline)) T operator()(const T& a, const T& b) const { return a ^ b; }
};

} using namespace __v1; }
#undef __FTL_CG
