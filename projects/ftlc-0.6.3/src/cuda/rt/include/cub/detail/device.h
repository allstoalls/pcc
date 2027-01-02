// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "util.h"

namespace cub {
namespace detail {

typedef unsigned long long u64;
typedef long long i64;
struct no_value { char unused; };

struct stream_argument {
  cudaStream_t handle = 0;
  stream_argument() = default;
  stream_argument(cudaStream_t stream) : handle(stream) {}
  template <class E> requires(std::is_class_v<E>) stream_argument(const E& environment) {
    if constexpr (std::is_convertible_v<const E&, cudaStream_t>) handle = environment;
  }
};

inline cudaError_t launch_status() { return cudaPeekAtLastError(); }
inline unsigned block_count(u64 items, unsigned items_per, unsigned limit = 1u << 20) {
  const u64 blocks = (items + items_per - 1) / items_per;
  return blocks > limit ? limit : (unsigned)blocks;
}
template <class I> auto raw(I i) {
  if constexpr (requires { __ftl_raw(i); }) return __ftl_raw(i);
  else return i;
}
template <class I> using raw_t = decltype(raw(std::declval<I>()));
template <class T> struct slot {
  alignas(T) unsigned char bytes[sizeof(T)];
  __device__ __forceinline__ T& get() { return *(T*)bytes; }
};

constexpr int tile_items(size_t size) { return size <= 4 ? 23 : size <= 8 ? 15 : size <= 16 ? 7 : size <= 32 ? 3 : 1; }
template <int N, class F> __device__ __forceinline__ void repeat(int n, F f) {
  if (n == N) {
    #pragma unroll
    for (int k = 0; k < N; ++k) f(k);
  } else for (int k = 0; k < n; ++k) f(k);
}
template <int N, class F> __device__ __forceinline__ void repeat_unrolled(int n, F f) {
  #pragma unroll
  for (int k = 0; k < N; ++k) if (k < n) f(k);
}

template <class F> static __global__ void for_kernel(F f, u64 n) {
  const u64 total = (u64)gridDim.x * blockDim.x;
  for (u64 i = (u64)blockIdx.x * blockDim.x + threadIdx.x; i < n; i += total) f(i);
}
template <class F> cudaError_t for_n(u64 n, F f, cudaStream_t stream) {
  if (n) for_kernel<F><<<block_count(n, 256, 4096), 256, 0, stream>>>(f, n);
  return launch_status();
}

template <class I> struct read_item {
  I it;
  __device__ __forceinline__ auto operator()(u64 i) { return it[i]; }
};
template <class A, class I> struct read_converted {
  I it;
  __device__ __forceinline__ A operator()(u64 i) { return (A)it[i]; }
};
template <class In> constexpr int items_per_load = 1;
template <class T> requires(std::is_arithmetic_v<T> && !std::is_volatile_v<T> && sizeof(T) <= 8)
constexpr int items_per_load<read_item<T*>> = 16 / sizeof(T);
template <class In> __FTL_CUB unsigned items_before_loads(const In& in) {
  if constexpr (items_per_load<In> > 1) return (unsigned)(-(size_t)in.it % 16 / sizeof(*in.it));
  else return 0;
}
template <class In, class A> __device__ __forceinline__ void load_items(In& in, u64 i, A* v) {
  if constexpr (items_per_load<In> > 1) {
    std::remove_cvref_t<decltype(*in.it)> item[items_per_load<In>];
    const uint4 all = *(const uint4*)(in.it + i);
    __builtin_memcpy(item, &all, 16);
    #pragma unroll
    for (int k = 0; k < items_per_load<In>; ++k) v[k] = item[k];
  } else *v = in(i);
}
template <class A, class I, class Other = read_item<I>> using reduction_input = std::conditional_t<
    std::is_arithmetic_v<A> && (__is_same(I, A*) || __is_same(I, const A*)), read_item<const A*>, Other>;
enum { REDUCE_THREADS = 256, REDUCE_ITEMS = 16, REDUCE_BLOCKS = 2048, REDUCE_TILE = REDUCE_THREADS * REDUCE_ITEMS };
template <class A> struct maybe { A v; bool has; };
template <class A> __FTL_CUB A converted(A value) { return value; }
template <class A, class Op> __device__ maybe<A> join(const maybe<A>& a, const maybe<A>& b, Op& op) {
  if (!a.has) return b;
  if (!b.has) return a;
  return {converted<A>(op(a.v, b.v)), true};
}
template <class A, class V, class Op> __device__ __forceinline__ void add(maybe<A>& x, const V& v, Op& op) {
  if (x.has) x.v = op(x.v, v);
  else x.v = v, x.has = true;
}
template <class A, class Op> __device__ maybe<A> reduce_block(maybe<A> x, Op& op) {
#if __CUDA_ARCH__ >= 800
  if constexpr ((__is_same(A, int) || __is_same(A, unsigned)) &&
                (__is_same(Op, cub::Sum) || __is_same(Op, std::plus<>) || __is_same(Op, std::plus<A>))) {
    __shared__ A sums[REDUCE_THREADS / 32];
    const unsigned thread = threadIdx.x;
    const A sum = __reduce_add_sync(~0u, x.has ? x.v : A{});
    if (thread % 32 == 0) sums[thread / 32] = sum;
    const bool any = __syncthreads_or(x.has);
    if (thread < 32) x.v = __reduce_add_sync(~0u, thread < REDUCE_THREADS / 32 ? sums[thread] : A{});
    return {x.v, any};
  }
#endif
  __shared__ slot<maybe<A>> warps[REDUCE_THREADS / 32];
  for (int d = 1; d < 32; d <<= 1) x = join(x, shift_down(x, d, ~0u), op);
  if (threadIdx.x % 32 == 0) warps[threadIdx.x / 32].get() = x;
  __syncthreads();
  if (threadIdx.x == 0) for (int w = 1; w < REDUCE_THREADS / 32; ++w) x = join(x, warps[w].get(), op);
  return x;
}
template <class A, class In, class Op> __device__ maybe<A> reduce_tile(In& in, Op& op, u64 first, u64 n) {
  maybe<A> x{A{}, false};
  u64 i = first + threadIdx.x * REDUCE_ITEMS;
  for (const u64 end = i + REDUCE_ITEMS < n ? i + REDUCE_ITEMS : n; i < end; ++i) add(x, in(i), op);
  return reduce_block(x, op);
}
__FTL_CUB u64 items_per_block(u64 n, u64 blocks, u64 tile) { return (n + blocks * tile - 1) / (blocks * tile) * tile; }
template <bool Ordered, class A, class In, class Op>
static __global__ void reduce_kernel(In in, Op op, u64 n, u64 block_items, A* parts) {
  const unsigned thread = threadIdx.x, skip = Ordered ? 0 : items_before_loads(in);
  u64 first = skip + blockIdx.x * block_items;
  const u64 end = first + block_items < n ? first + block_items : n;
  maybe<A> sum{A{}, false};
  if constexpr (Ordered) {
    for (; first < end; first += REDUCE_TILE) {
      const maybe<A> v = reduce_tile<A>(in, op, first, n);
      if (thread == 0) sum = join(sum, v, op);
      __syncthreads();
    }
  } else {
    if (blockIdx.x == 0 && thread < skip) sum.v = in(thread), sum.has = true;
    for (; first + REDUCE_TILE <= end; first += REDUCE_TILE) {
      std::remove_cvref_t<decltype(in(first))> v[REDUCE_ITEMS];
      #pragma unroll
      for (int k = 0; k < REDUCE_ITEMS; k += items_per_load<In>)
        load_items(in, first + k * REDUCE_THREADS + thread * items_per_load<In>, v + k);
      add(sum, v[0], op);
      #pragma unroll
      for (int k = 1; k < REDUCE_ITEMS; ++k) sum.v = op(sum.v, v[k]);
    }
    for (first += thread; first < end; first += REDUCE_THREADS) add(sum, in(first), op);
    sum = reduce_block(sum, op);
  }
  if (threadIdx.x == 0) parts[blockIdx.x] = sum.v;
}
template <class A, class In, class Op, class Out, class T>
static __global__ void reduce_end_kernel(In in, Op op, Out out, u64 n, maybe<T> init) {
  const maybe<A> sum = reduce_tile<A>(in, op, 0, n);
  if (threadIdx.x) return;
  if (!init.has) out(sum.v, sum.has);
  else if (sum.has) out(op(init.v, sum.v), true);
  else out(init.v, true);
}
template <class A, bool Ordered = false, class In, class Op, class Out, class T>
cudaError_t reduce(void* temp, size_t& bytes, In in, Out out, u64 n, Op op, maybe<T> init, cudaStream_t stream) {
  const u64 block_items = items_per_block(n, REDUCE_BLOCKS, REDUCE_TILE);
  const u64 parts = block_items ? (n + block_items - 1) / block_items : 0;
  void* areas[1];
  if (cudaError_t e = AliasTemporaries(temp, bytes, areas, {parts * sizeof(A)}); e || !temp) return e;
  if (parts > 1) {
    const unsigned blocks = (unsigned)((n - (Ordered ? 0 : items_before_loads(in)) + block_items - 1) / block_items);
    reduce_kernel<Ordered, A, In, Op><<<blocks, REDUCE_THREADS, 0, stream>>>(in, op, n, block_items, (A*)areas[0]);
    reduce_end_kernel<A><<<1, REDUCE_THREADS, 0, stream>>>(read_item<const A*>{(const A*)areas[0]}, op, out, blocks,
                                                           init);
  } else reduce_end_kernel<A><<<1, REDUCE_THREADS, 0, stream>>>(in, op, out, n, init);
  return launch_status();
}
template <class O> struct write_result {
  O out;
  template <class A> __device__ __forceinline__ void operator()(const A& v, bool any) {
    if (any) *out = v;
  }
};

enum { SCAN_THREADS = 256 };
template <class A, class Op> __device__ A scan_block(const A& value, bool mine, Op& op, A& total) {
  __shared__ slot<A> warps[SCAN_THREADS / 32];
  const int lane = threadIdx.x & 31, warp = threadIdx.x >> 5;
  A sum = value;
  for (int d = 1; d < 32; d <<= 1) {
    const A shifted = shift_up(sum, d, ~0u);
    if (mine && lane >= d) sum = op(shifted, sum);
  }
  if (lane == 31) warps[warp].get() = sum;
  __syncthreads();
  A before = shift_up(sum, 1, ~0u);
  if (mine && warp) {
    A warps_before = warps[0].get();
    for (int other = 1; other < warp; ++other) warps_before = op(warps_before, warps[other].get());
    before = lane ? converted<A>(op(warps_before, before)) : warps_before;
    if (lane == 31) total = op(warps_before, sum);
  }
  return before;
}
enum { SCAN_OWN = 1, SCAN_ALL = 2 };
template <class A> struct scan_tile {
  enum { WORDS = (sizeof(A) + 3) / 4 };
  u64 word[WORDS];
  __device__ void publish(const A& v, unsigned status) {
    unsigned w[WORDS] = {};
    __builtin_memcpy(w, &v, sizeof(A));
    for (int k = 0; k < WORDS; ++k) __atomic_store_n(&word[k], (u64)status << 32 | w[k], __ATOMIC_RELAXED);
  }
  __device__ unsigned await(A& v) const {
    unsigned w[WORDS], status;
    bool whole;
    do {
      whole = true;
      for (int k = 0; k < WORDS; ++k) {
        const u64 x = __atomic_load_n(&word[k], __ATOMIC_RELAXED);
        w[k] = (unsigned)x;
        if (!k) status = x >> 32;
        whole &= status && status == x >> 32;
      }
    } while (!whole);
    __builtin_memcpy(&v, w, sizeof(A));
    return status;
  }
};
template <class A, class T, class In, class Op, class Out, class Init>
static __global__ void scan_kernel(In in, Op op, Out out, u64 n, maybe<Init> init, unsigned* ticket,
                                   scan_tile<A>* status) {
  constexpr int thread_items = tile_items(sizeof(T)), tile = thread_items * SCAN_THREADS;
  __shared__ slot<T> items[tile];
  __shared__ slot<A> shared_carry;
  __shared__ unsigned tile_number;
  const int thread = threadIdx.x, lane = thread & 31, first_item = thread * thread_items;
  if (thread == 0) tile_number = ticket ? atomicAdd(ticket, 1u) : 0;
  __syncthreads();
  const u64 first = (u64)tile_number * tile;
  const int tile_count = n - first < (u64)tile ? (int)(n - first) : tile;
  const int rows = (tile_count - thread + SCAN_THREADS - 1) / SCAN_THREADS;
  const int own_count = tile_count <= first_item ? 0
      : tile_count - first_item < thread_items ? tile_count - first_item : thread_items;
  repeat<thread_items>(rows, [&](int k) {
    items[thread + k * SCAN_THREADS].get() = in(first + thread + k * SCAN_THREADS);
  });
  __syncthreads();
  T sum{}, total;
  repeat<thread_items>(own_count, [&](int k) {
    sum = k ? converted<T>(op(sum, items[first_item + k].get())) : items[first_item + k].get();
  });
  sum = scan_block(sum, own_count > 0, op, total);
  if (thread == SCAN_THREADS - 1 && tile_number && tile_count == tile) status[tile_number].publish(total, SCAN_OWN);
  repeat<thread_items>(own_count, [&](int k) {
    T& item = items[first_item + k].get();
    sum = k || thread ? converted<T>(op(sum, item)) : item;
    item = sum;
  });
  if (thread >= SCAN_THREADS - 32) {
    maybe<A> before{A{}, false};
    if (!tile_number) before = {(A)init.v, init.has};
    else {
      for (i64 position = (i64)tile_number - 1 - lane;; position -= 32) {
        maybe<A> window{A{}, position >= 0};
        const unsigned all = __ballot_sync(~0u, window.has && status[position].await(window.v) == SCAN_ALL);
        if (all & ((1u << lane) - 1)) window.has = false;
        for (int d = 1; d < 32; d <<= 1) window = join(window, shift_up(window, d, ~0u), op);
        before = join(window, before, op);
        if (all) break;
      }
    }
    if (lane == 31) {
      if (ticket && tile_count == tile)
        status[tile_number].publish(before.has ? converted<A>(op(before.v, (A)total)) : (A)total, SCAN_ALL);
      shared_carry.get() = before.v;
    }
  }
  __syncthreads();
  const maybe<A> carry{shared_carry.get(), tile_number || init.has};
  if constexpr (requires { out.write_tile(first, tile_count, rows, items, carry, op); }) {
    out.write_tile(first, tile_count, rows, items, carry, op);
  } else repeat<thread_items>(rows, [&](int k) {
    const int i = thread + k * SCAN_THREADS;
    const maybe<A> before = i ? join(carry, maybe<A>{(A)items[i - 1].get(), true}, op) : carry;
    out(first + i, before.v, before.has, join(carry, maybe<A>{(A)items[i].get(), true}, op).v);
  });
}
template <class A, class T = A, class In, class Op, class Out, class Init>
cudaError_t scan(void* temp, size_t& bytes, In in, Out out, u64 n, Op op, maybe<Init> init, cudaStream_t stream) {
  constexpr int tile = tile_items(sizeof(T)) * SCAN_THREADS;
  const u64 tiles = (n + tile - 1) / tile;
  if (tiles >> 31) return cudaErrorInvalidValue;
  void* areas[1];
  const size_t shared_bytes = tiles > 1 ? 8 + tiles * sizeof(scan_tile<A>) : 0;
  if (cudaError_t e = AliasTemporaries(temp, bytes, areas, {shared_bytes}); e || !temp) return e;
  if (tiles > 1) if (cudaError_t e = cudaMemsetAsync(areas[0], 0, shared_bytes, stream)) return e;
  unsigned* const ticket = tiles > 1 ? (unsigned*)areas[0] : nullptr;
  scan_tile<A>* const status = (scan_tile<A>*)((u64*)areas[0] + 1);
  if (n) scan_kernel<A, T><<<(unsigned)tiles, SCAN_THREADS, 0, stream>>>(in, op, out, n, init, ticket, status);
  return launch_status();
}
template <class O> struct write_before {
  O out;
  template <class A> __device__ __forceinline__ void operator()(u64 i, const A& b, bool, const A&) { out[i] = b; }
};
template <class O> struct write_after {
  O out;
  template <class A> __device__ __forceinline__ void operator()(u64 i, const A&, bool, const A& v) { out[i] = v; }
};

template <class T, class N = i64> struct keyed {
  T v;
  N heads;
  __device__ operator keyed<T>() const requires(!__is_same(N, i64)) { return {v, heads}; }
};
template <class T> using keyed_item = keyed<T, unsigned>;
template <class Op> struct keyed_op {
  Op op;
  template <class T, class N> __device__ keyed<T, N> operator()(const keyed<T, N>& a, const keyed<T, N>& b) {
    return {b.heads ? b.v : converted<T>(op(a.v, b.v)), a.heads + b.heads};
  }
};
template <class T, class K, class V, class E> struct keyed_in {
  K keys;
  V values;
  E eq;
  __device__ bool head(u64 i) { return i == 0 || !eq(keys[i - 1], keys[i]); }
  __device__ keyed_item<T> operator()(u64 i) { return {converted<T>(values[i]), head(i)}; }
};
template <class T, class Op, class O, class Init = T> struct keyed_scan_out {
  Op op;
  O out;
  Init init;
  bool inclusive;
  __device__ void operator()(u64 i, const keyed<T>& b, bool, const keyed<T>& a) {
    const bool head = a.heads != b.heads;
    if (inclusive) out[i] = a.v;
    else if constexpr (std::is_arithmetic_v<Init> && std::is_arithmetic_v<decltype(op(init, b.v))>)
      out[i] = head ? converted<T>(init) : op(init, b.v);
    else if (head) out[i] = converted<T>(init);
    else out[i] = op(init, b.v);
  }
};
template <class T, class In, class Op, class O, class Init>
cudaError_t scan_by_key(void* temp, size_t& bytes, In in, keyed_scan_out<T, Op, O, Init> write, u64 n,
                        cudaStream_t stream) {
  constexpr int tile = tile_items(sizeof(keyed_item<T>)) * SCAN_THREADS;
  auto run = [&](void* work, size_t& size, const bool* heads) {
    auto read = [=] __device__(u64 i) mutable {
      const bool head = heads && i && i % tile == 0 ? heads[i / tile - 1] : in.head(i);
      return keyed_item<T>{converted<T>(in.values[i]), head};
    };
    return scan<keyed<T>, keyed_item<T>>(work, size, read, write, n, keyed_op<Op>{write.op}, maybe<keyed<T>>{{}, false},
                                         stream);
  };
  if (n <= tile) return run(temp, bytes, nullptr);
  if constexpr (std::is_pointer_v<decltype(in.keys)> && std::is_pointer_v<O>) {
    if (temp && static_cast<const volatile void*>(in.keys) != static_cast<const volatile void*>(write.out))
      return run(temp, bytes, nullptr);
  }
  const u64 boundaries = (n - 1) / tile;
  size_t inner = 0;
  if (cudaError_t error = run(nullptr, inner, nullptr)) return error;
  void* storage[2];
  if (cudaError_t error = AliasTemporaries(temp, bytes, storage, {inner, boundaries * sizeof(bool)}); error || !temp)
    return error;
  auto* heads = static_cast<bool*>(storage[1]);
  if (cudaError_t error = for_n(boundaries, [=] __device__(u64 i) mutable {
    heads[i] = in.head((i + 1) * tile);
  }, stream))
    return error;
  return run(storage[0], inner, heads);
}
template <class T, class In, class U, class O, class N> struct keyed_reduce_out {
  In in;
  U unique;
  O out;
  N count;
  u64 n;
  template <class Local, class Op>
  __device__ void write_tile(u64 first, int own, int rows, slot<Local>* sums, const maybe<keyed<T>>& carry, Op& op) {
    using A = keyed<T>;
    if (threadIdx.x == 0 && first + own == n) {
      const A last = join(carry, maybe<A>{(A)sums[own - 1].get(), true}, op).v;
      out[last.heads - 1] = last.v;
      *count = last.heads;
    }
    if (!sums[own - 1].get().heads) return;
    repeat<tile_items(sizeof(Local))>(rows, [&](int k) {
      const int i = threadIdx.x + k * SCAN_THREADS;
      const Local before = i ? sums[i - 1].get() : Local{};
      if (sums[i].get().heads != before.heads) {
        const A previous = i ? join(carry, maybe<A>{(A)before, true}, op).v : carry.v;
        unique[previous.heads] = in.keys[first + i];
        if (previous.heads) out[previous.heads - 1] = previous.v;
      }
    });
  }
};

template <class F> struct flag_in {
  F flag;
  __device__ unsigned operator()(u64 i) { return flag(i) ? 1 : 0; }
};
template <class I, class O, class R, class N> struct select_out {
  I in;
  O out;
  R rejects;
  N count;
  u64 n;
  __device__ void operator()(u64 i, i64 before, bool, i64 after) {
    if (after != before) out[before] = in[i];
    else if constexpr (!__is_same(R, no_value)) rejects[n - 1 - (i - before)] = in[i];
    if (i + 1 == n) *count = after;
  }
};
template <class I, class P> struct flag_if {
  I in;
  P p;
  __device__ bool operator()(u64 i) { return (bool)p(in[i]); }
};
template <class I> struct flag_at {
  I flags;
  __device__ bool operator()(u64 i) { return (bool)flags[i]; }
};
template <class I, class P> struct flag_if_at {
  I flags;
  P p;
  __device__ bool operator()(u64 i) { return (bool)p(flags[i]); }
};
template <class I, class E> struct flag_head {
  I in;
  E eq;
  __device__ bool operator()(u64 i) { return i == 0 || !eq(in[i - 1], in[i]); }
};
template <class N> cudaError_t write_count(N count, i64 v, cudaStream_t stream) {
  return for_n(1, [=] __device__(u64) mutable { *count = v; }, stream);
}
template <class I, class O, class R, class N, class F>
cudaError_t select(void* temp, size_t& bytes, I in, O out, R rejects, N count, u64 n, F flag, cudaStream_t stream) {
  if (temp && !n) return write_count(count, 0, stream);
  return scan<i64, unsigned>(temp, bytes, flag_in<F>{flag}, select_out<I, O, R, N>{in, out, rejects, count, n}, n,
                             Sum{}, maybe<i64>{0, true}, stream);
}

enum { SORT_THREADS = 256, SORT_WARPS = SORT_THREADS / 32, SORT_DIGITS = 256, SORT_COUNTERS = 4096 };
template <class K, class V> constexpr int sort_items() {
  constexpr bool pairs = !__is_same(V, NullType);
  constexpr size_t size = pairs && sizeof(V) <= 32 && sizeof(V) > sizeof(K) ? sizeof(V) : sizeof(K);
  return size <= 4 ? (pairs ? 26 : 32) : size <= 8 ? (pairs ? 16 : 20) : size <= 16 ? 8 : 4;
}
template <class K> struct sort_pass {
  const K* in;
  u64 n;
  int shift;
  unsigned mask;
  bool descending;
  __device__ __forceinline__ unsigned digit(const K& k) const {
    return (unsigned)(RadixBits<K>::get(k, descending) >> shift) & mask;
  }
};
template <class K> constexpr int sort_loads = sizeof(K) == 1 ? 16 : 8;
template <class K> struct sort_counts {
  read_item<const K*> in;
  u64 n, part;
  int begin, end, passes, copies;
  bool descending;
  u64* total;
};
template <class K> static __global__ void sort_count_kernel(sort_counts<K> args) {
  __shared__ unsigned count[SORT_COUNTERS];
  const unsigned thread = threadIdx.x, skip = items_before_loads(args.in), copy = thread & ((1u << args.copies) - 1);
  for (unsigned i = thread; i < (unsigned)(args.passes * SORT_DIGITS) << args.copies; i += SORT_THREADS) count[i] = 0;
  __syncthreads();
  const auto tally = [&](const K& key) {
    auto bits = (typename RadixBits<K>::U)(RadixBits<K>::get(key, args.descending) >> args.begin);
    #pragma unroll 1
    for (int k = 0, left = args.end - args.begin; k < args.passes; ++k, left -= 8, bits >>= 7, bits >>= 1) {
      const unsigned counter = k * SORT_DIGITS + ((unsigned)bits & (left < 8 ? (1u << left) - 1 : 255u));
      atomicAdd(&count[(counter << args.copies) + copy], 1u);
    }
  };
  u64 first = skip + blockIdx.x * args.part;
  const u64 end = min(first + args.part, args.n);
  if (blockIdx.x == 0 && thread < skip && thread < args.n) tally(args.in(thread));
  for (; first + sort_loads<K> * SORT_THREADS <= end; first += sort_loads<K> * SORT_THREADS) {
    K key[sort_loads<K>];
    #pragma unroll
    for (int k = 0; k < sort_loads<K>; k += items_per_load<read_item<const K*>>)
      load_items(args.in, first + k * SORT_THREADS + thread * items_per_load<read_item<const K*>>, key + k);
    #pragma unroll
    for (int k = 0; k < sort_loads<K>; ++k) tally(key[k]);
  }
  for (first += thread; first < end; first += SORT_THREADS) tally(args.in(first));
  __syncthreads();
  for (int k = 0; k < args.passes; ++k) {
    unsigned sum = 0;
    for (int c = 0; c < 1 << args.copies; ++c) sum += count[((k * SORT_DIGITS + thread) << args.copies) + c];
    if (sum) atomicAdd(&args.total[k * SORT_DIGITS + thread], (u64)sum);
  }
}
template <class T> __device__ __forceinline__ T sum_before(T mine, T* warps) {
  const int lane = threadIdx.x & 31, warp = threadIdx.x >> 5;
  T sum = mine;
  for (int d = 1; d < 32; d <<= 1) {
    const T v = __shfl_up_sync(~0u, sum, d);
    if (lane >= d) sum += v;
  }
  if (lane == 31) warps[warp] = sum;
  __syncthreads();
  sum -= mine;
  for (int w = 0; w < SORT_WARPS - 1; ++w) if (w < warp) sum += warps[w];
  return sum;
}
template <class Count> static __global__ void sort_starts_kernel(Count* total, int passes) {
  __shared__ Count warps[SORT_WARPS];
  for (int k = 0; k < passes; ++k) {
    Count& t = total[k * SORT_DIGITS + threadIdx.x];
    t = sum_before(t, warps);
    __syncthreads();
  }
}
constexpr u64 sort_own = 1ull << 62, sort_all = 2ull << 62, sort_number = sort_own - 1;
template <class K, class V>
static __launch_bounds__(SORT_THREADS, 4) __global__ void __ftl_lazy_sort_tile_kernel(
    sort_pass<K> pass, K* keys_out, const V* values_in, V* values_out, const u64* starts, unsigned* ticket,
    u64* status) {
  constexpr bool pairs = !__is_same(V, NullType), together = pairs && sizeof(V) <= 32;
  constexpr int items = sort_items<K, V>(), tile = items * SORT_THREADS;
  constexpr size_t widest = together && sizeof(V) > sizeof(K) ? sizeof(V) : sizeof(K);
  __shared__ unsigned short count[SORT_WARPS][SORT_DIGITS];
  __shared__ unsigned tile_number, warps[SORT_WARPS];
  __shared__ u64 destination[SORT_DIGITS];
  constexpr size_t lanes_size = SORT_WARPS * SORT_DIGITS * sizeof(unsigned);
  __shared__ alignas(16) unsigned char room[tile * widest > lanes_size ? tile * widest : lanes_size];
  __shared__ unsigned char digits[together ? tile : 1];
  const int thread = threadIdx.x, lane = thread & 31, warp = thread >> 5;
  if (thread == 0) tile_number = status ? atomicAdd(ticket, 1u) : 0;
  for (int w = 0; w < SORT_WARPS; ++w) {
    count[w][thread] = 0;
    ((unsigned*)room)[w * SORT_DIGITS + thread] = 0;
  }
  __syncthreads();
  const u64 base = (u64)tile_number * tile;
  const int tile_count = pass.n - base < (u64)tile ? (int)(pass.n - base) : tile;
  const int rounds = (tile_count + SORT_THREADS - 1) / SORT_THREADS;
  const int offset = warp * (32 * rounds) + lane;
  const int own_count = tile_count > offset ? min((tile_count - offset + 31) / 32, rounds) : 0;
  const u64 first = base + offset;
  K key[items] = {};
  unsigned places[(items + 1) / 2] = {};
  const auto place = [&](int k) { return places[k / 2] >> k % 2 * 16 & 0xffff; };
  #pragma unroll
  for (int k = 0; k < items; ++k) if (k < own_count) key[k] = pass.in[first + k * 32];
  #pragma unroll
  for (int k = 0; k < items; ++k) {
    if (k % 8 == 0 && k >= rounds) break;
    const unsigned digit = pass.digit(key[k]);
    unsigned& lanes = ((unsigned*)room)[warp * SORT_DIGITS + digit];
    if (k < own_count) atomicOr(&lanes, 1u << lane);
    __syncwarp();
    const unsigned lanes_alike = __atomic_load_n(&lanes, __ATOMIC_RELAXED);
    unsigned short& in_warp = count[warp][digit];
    const unsigned before = in_warp;
    __syncwarp();
    places[k / 2] |= (before + __popc(lanes_alike & ((1u << lane) - 1))) << k % 2 * 16;
    if (k < own_count && !(lanes_alike >> lane >> 1))
      in_warp = (unsigned short)(before + __popc(lanes_alike)), lanes = 0;
    __syncwarp();
  }
  __syncthreads();
  unsigned digit_count = 0;
  for (int w = 0; w < SORT_WARPS; ++w) {
    const unsigned in_warp = count[w][thread];
    count[w][thread] = (unsigned short)digit_count;
    digit_count += in_warp;
  }
  u64* const own_status = status + (u64)tile_number * SORT_DIGITS + thread;
  if (tile_number) __atomic_store_n(own_status, sort_own | digit_count, __ATOMIC_RELAXED);
  const unsigned keys_below = sum_before(digit_count, warps);
  for (int w = 0; w < SORT_WARPS; ++w) count[w][thread] = (unsigned short)(count[w][thread] + keys_below);
  __syncthreads();
  #pragma unroll
  for (int k = 0; k < items; ++k) {
    if (k >= own_count) break;
    const unsigned digit = pass.digit(key[k]);
    places[k / 2] += (unsigned)count[warp][digit] << k % 2 * 16;
    ((K*)room)[place(k)] = key[k];
    if constexpr (together) digits[place(k)] = (unsigned char)digit;
  }
  u64 before = 0;
  constexpr unsigned near = 4;
  for (unsigned left = tile_number; left;) {
    u64 heard[near];
    #pragma unroll
    for (unsigned k = 0; k < near; ++k)
      heard[k] = k < left
          ? __atomic_load_n(own_status - (size_t)(tile_number - left + k + 1) * SORT_DIGITS, __ATOMIC_RELAXED)
          : sort_all;
    #pragma unroll
    for (unsigned k = 0; k < near; ++k) {
      if (!(heard[k] >> 62)) break;
      before += heard[k] & sort_number;
      left = heard[k] & sort_all ? 0 : left - 1;
      if (!left) break;
    }
  }
  if (status) __atomic_store_n(own_status, sort_all | (before + digit_count), __ATOMIC_RELAXED);
  destination[thread] = status ? starts[thread] + before - keys_below : 0;
  __syncthreads();
  const int rows = (tile_count - thread + SORT_THREADS - 1) / SORT_THREADS;
  repeat<items>(rows, [&](int k) {
    const int i = thread + k * SORT_THREADS;
    const K x = ((K*)room)[i];
    keys_out[destination[pass.digit(x)] + i] = x;
  });
  if constexpr (together) {
    __syncthreads();
    #pragma unroll
    for (int k = 0; k < items; ++k) if (k < own_count) ((V*)room)[place(k)] = values_in[first + k * 32];
    __syncthreads();
    repeat<items>(rows, [&](int k) {
      const int i = thread + k * SORT_THREADS;
      values_out[destination[digits[i]] + i] = ((V*)room)[i];
    });
  } else if constexpr (pairs) {
    for (int k = 0; k < items; ++k)
      if (k < own_count) values_out[destination[pass.digit(key[k])] + place(k)] = values_in[first + k * 32];
  }
}
template <class K, class V>
cudaError_t sort(void* temp, size_t& bytes, const K* keys_in, K* keys_out, K* keys_other, const V* values_in,
                 V* values_out, V* values_other, u64 n, int begin, int end, bool descending, bool own_other,
                 bool* swapped, cudaStream_t stream) {
  constexpr bool pairs = !__is_same(V, NullType);
  constexpr int tile = sort_items<K, V>() * SORT_THREADS;
  if (end > (int)sizeof(K) * 8) end = sizeof(K) * 8;
  const int passes = end > begin ? (end - begin + 7) / 8 : 0;
  const u64 tiles = (n + tile - 1) / tile;
  if (tiles >> 31) return cudaErrorInvalidValue;
  const size_t shared = (size_t)passes * (SORT_DIGITS + 1 + tiles * SORT_DIGITS) * sizeof(u64);
  void* areas[3];
  const size_t key_bytes = own_other ? n * sizeof(K) : 0, value_bytes = own_other && pairs ? n * sizeof(V) : 0;
  if (cudaError_t e = AliasTemporaries(temp, bytes, areas, {shared, key_bytes, value_bytes}); e || !temp) return e;
  if (own_other) keys_other = (K*)areas[1], values_other = (V*)areas[2];
  if (swapped) *swapped = passes & 1;
  if (!n) return launch_status();
  if (!passes) {
    if (own_other && keys_in != keys_out)
      for_n(n, [=] __device__(u64 i) {
        keys_out[i] = keys_in[i];
        if constexpr (pairs) values_out[i] = values_in[i];
      }, stream);
    return launch_status();
  }
  u64* const total = (u64*)areas[0];
  u64* const tickets = total + passes * SORT_DIGITS;
  u64* status = tiles > 1 ? tickets + passes : nullptr;
  if (status) {
    if (cudaError_t e = cudaMemsetAsync(total, 0, shared, stream)) return e;
    int copies = 0;
    while (copies < 5 && passes * SORT_DIGITS << (copies + 1) <= SORT_COUNTERS) ++copies;
    const u64 part = items_per_block(n, 1024, sort_loads<K> * SORT_THREADS);
    const sort_counts<K> counts{{keys_in}, n, part, begin, end, passes, copies, descending, total};
    sort_count_kernel<K><<<(unsigned)((n + part - 1) / part), SORT_THREADS, 0, stream>>>(counts);
    sort_starts_kernel<<<1, SORT_THREADS, 0, stream>>>(total, passes);
  }
  for (int k = 0; k < passes; ++k, status += status ? tiles * SORT_DIGITS : 0) {
    const bool to_out = own_other ? ((passes - 1 - k) & 1) == 0 : (k & 1) == 0;
    K* keys_to = to_out ? keys_out : keys_other;
    V* values_to = to_out ? values_out : values_other;
    const int shift = begin + k * 8, bits = end - shift < 8 ? end - shift : 8;
    if (own_other && k == 0 && keys_in == keys_to) {
      for_n(n, [=] __device__(u64 i) {
        keys_other[i] = keys_in[i];
        if constexpr (pairs) values_other[i] = values_in[i];
      }, stream);
      keys_in = keys_other, values_in = values_other;
    }
    const sort_pass<K> pass{keys_in, n, shift, (1u << bits) - 1, descending};
    __ftl_lazy_sort_tile_kernel<K, V><<<(unsigned)tiles, SORT_THREADS, 0, stream>>>(
        pass, keys_to, values_in, values_to, total + k * SORT_DIGITS, (unsigned*)(tickets + k), status);
    keys_in = keys_to, values_in = values_to;
  }
  return launch_status();
}

template <class V> constexpr size_t value_size = __is_same(V, NullType) ? 0 : sizeof(V);
template <class K, class V>
constexpr int merge_items =
    tile_items(sizeof(K) > value_size<V> && sizeof(K) > 4 ? sizeof(K) : value_size<V> > 8 ? value_size<V> : 8);
template <class A, class B, class N, class C> __device__ N merge_split(A a, N na, B b, N nb, N diagonal, C& less) {
  N low = diagonal > nb ? diagonal - nb : 0, high = diagonal < na ? diagonal : na;
  while (low < high) {
    const N middle = (low + high) >> 1;
    if (less(b[diagonal - 1 - middle], a[middle])) high = middle;
    else low = middle + 1;
  }
  return low;
}
struct number_less {
  template <class T> __device__ bool operator()(const T& a, const T& b) const { return a < b; }
};
template <class K, int items, bool pairs> struct merge_tile {
  enum {
    THREADS = sizeof(K) <= 128 ? 256 : sizeof(K) <= 256 ? 128 : sizeof(K) <= 512 ? 64 : 32,
    ITEMS = items,
    SIZE = items * THREADS,
    PAIRS = pairs
  };
  alignas(16) unsigned char room[(SIZE + 1) * sizeof(K)];
  unsigned short order[pairs ? SIZE : 1];
  __device__ __forceinline__ K* keys() { return (K*)room; }
  template <class F> __device__ __forceinline__ static void each(int own, F f) {
    const int t = threadIdx.x;
    repeat<items>((own - t + THREADS - 1) / THREADS, [&](int r) { f(t + r * THREADS); });
  }
  template <class In, class Out, class S, class P>
  __device__ __forceinline__ static void move(int own, In from, S source, Out to, P place) {
    std::remove_cvref_t<decltype(from[u64{}])> x[items] = {};
    const int t = threadIdx.x, rows = (own - t + THREADS - 1) / THREADS;
    repeat_unrolled<items>(rows, [&](int r) { x[r] = from[source(t + r * THREADS)]; });
    repeat_unrolled<items>(rows, [&](int r) { to[place(t + r * THREADS)] = x[r]; });
  }
  template <class C>
  __device__ __forceinline__ void merge(int base, int na, int nb, int mine, int run, bool known, C& less) {
    const K* const s = keys() + base;
    K key[items] = {};
    int from[items] = {};
    __syncthreads();
    if (run > 0) {
      int a = merge_split(s, na, s + na, nb, mine - base, less), b = na + mine - base - a;
      const int end = na + nb;
      K x = s[a < na ? a : b], y = s[b < end ? b : a];
      repeat_unrolled<items>(run, [&](int k) {
        const bool second = a >= na || (b < end && less(y, x));
        key[k] = second ? y : x, from[k] = base + (second ? b : a);
        const K& next = s[second ? ++b : ++a];
        if (second) y = next;
        else x = next;
      });
      if constexpr (pairs) if (known) repeat_unrolled<items>(run, [&](int k) { from[k] = order[from[k]]; });
    }
    __syncthreads();
    repeat_unrolled<items>(run, [&](int k) {
      keys()[mine + k] = key[k];
      if constexpr (pairs) order[mine + k] = from[k];
    });
  }
  __device__ __forceinline__ static void sort_run(K* key, int run, int longest = items) {
    #pragma unroll
    for (int k = 0; k < items; ++k) if (k >= run) key[k] = ~(K)0;
    #pragma unroll
    for (int p = 1; p < items; p *= 2) if (p < longest)
      #pragma unroll
      for (int d = p; d; d /= 2)
        #pragma unroll
        for (int k = d % p; k + d < items; ++k) if ((k - d % p) / d % 2 == 0 && k / (2 * p) == (k + d) / (2 * p)) {
          const K x = key[k], y = key[k + d];
          const bool swap = y < x;
          key[k] = swap ? y : x, key[k + d] = swap ? x : y;
        }
  }
  template <class C> __device__ void sort(int own, C& less) {
    K* const s = keys();
    const int mine = threadIdx.x * items, run = own - mine < items ? own - mine : items;
    K key[items] = {};
    unsigned from[items] = {};
    repeat_unrolled<items>(run, [&](int k) { key[k] = s[mine + k], from[k] = mine + k; });
    if constexpr (__is_same(C, number_less) && !pairs) sort_run(key, run);
    else
    #pragma unroll
    for (int step = 0; step < items; ++step) {
      #pragma unroll
      for (int k = step & 1; k + 1 < items; k += 2) if (k + 1 < run && less(key[k + 1], key[k])) {
        const K x = key[k];
        key[k] = key[k + 1], key[k + 1] = x;
        const unsigned i = from[k];
        from[k] = from[k + 1], from[k + 1] = i;
      }
    }
    repeat_unrolled<items>(run, [&](int k) {
      s[mine + k] = key[k];
      if constexpr (pairs) order[mine + k] = from[k];
    });
    merge_runs(own, less, SIZE);
  }
  template <class C> __device__ void merge_runs(int own, C& less, int group) {
    const int mine = threadIdx.x * items, run = own - mine < items ? own - mine : items;
    const int t = threadIdx.x;
    const auto pass = [&](int threads, int shift) {
      const int first = t < shift ? 0 : shift + ((t - shift) & -(2 * threads));
      const int width = threads * items, base = first * items, left = own - base;
      const int na = left < width ? left : width, nb = t < shift ? 0 : left - na < width ? left - na : width;
      merge(base, na, nb, mine, run, true, less);
    };
    const int active = (own + items - 1) / items;
    for (int threads = 1; threads < active; threads *= 2) {
      pass(threads, 0);
      if (group == SIZE || group > threads * items) continue;
      pass(threads, threads);
      break;
    }
    __syncthreads();
  }
};
template <class K, class V> using merge_tile_of = merge_tile<K, merge_items<K, V>, !__is_same(V, NullType)>;
template <class K, class V, class C>
static __global__ void __ftl_lazy_merge_sort_kernel(const K* keys_in, const V* values_in, K* keys_out, V* values_out,
                                                    u64 n, C less) {
  typedef merge_tile_of<K, V> Tile;
  __shared__ Tile tile;
  const u64 first = (u64)blockIdx.x * Tile::SIZE;
  const int tile_count = n - first < (u64)Tile::SIZE ? (int)(n - first) : (int)Tile::SIZE;
  tile.each(tile_count, [&](int i) { tile.keys()[i] = keys_in[first + i]; });
  __syncthreads();
  tile.sort(tile_count, less);
  tile.each(tile_count, [&](int i) { keys_out[first + i] = tile.keys()[i]; });
  if constexpr (!__is_same(V, NullType)) {
    V value[Tile::ITEMS];
    const int t = threadIdx.x, rows = (tile_count - t + Tile::THREADS - 1) / Tile::THREADS;
    repeat_unrolled<Tile::ITEMS>(rows, [&](int row) {
      value[row] = values_in[first + tile.order[t + row * Tile::THREADS]];
    });
    __syncthreads();
    repeat_unrolled<Tile::ITEMS>(rows, [&](int row) { values_out[first + t + row * Tile::THREADS] = value[row]; });
  }
}
struct merge_runs { u64 base, na, nb; };
struct merge_pass {
  u64 n, width;
  bool one_pair;
  __device__ merge_runs at(u64 i) const {
    const u64 base = one_pair ? 0 : i / (2 * width) * (2 * width), left = n - base;
    const u64 na = left < width ? left : width, rest = left - na;
    return {base, na, one_pair || rest < width ? rest : width};
  }
  template <class A, class B, class C> __device__ u64 split(A a, B b, u64 first, C& less) const {
    const merge_runs r = at(first);
    return merge_split(a + r.base, r.na, b + (r.base + r.na), r.nb, first - r.base, less);
  }
};
struct merged {
  u64 a0, b0;
  int na, own;
  template <class Tile> __device__ __forceinline__ u64 from(const Tile& tile, int i) const {
    const int place = tile.order[Tile::PAIRS ? i : 0];
    return place < na ? a0 + place : b0 + (place - na);
  }
};
template <class Tile, class A, class B, class C, class Read>
__device__ merged merge_step(Tile& tile, const merge_pass& pass, A a, B b, u64 first, u64 split, u64 next, C& less,
                             Read read) {
  const merge_runs runs = pass.at(first);
  const u64 end = runs.base + runs.na + runs.nb, a0 = runs.base + split, b0 = first + runs.na - split;
  const int tile_count = end - first < (u64)Tile::SIZE ? (int)(end - first) : (int)Tile::SIZE;
  const int first_item = threadIdx.x * Tile::ITEMS;
  const int na = (int)((first + tile_count < end ? next : runs.na) - split), left = tile_count - first_item;
  tile.each(tile_count, [&](int i) {
    if (i < na) tile.keys()[i] = read(a[a0 + i]);
    else tile.keys()[i] = read(b[b0 + (i - na)]);
  });
  tile.merge(0, na, tile_count - na, first_item, left < Tile::ITEMS ? left : (int)Tile::ITEMS, false, less);
  __syncthreads();
  return {a0, b0, na, tile_count};
}
template <class K, class V, class A, class B, class O, class C>
static __global__ void merge_kernel(merge_pass pass, A a, B b, const V* values_in, O keys_out, V* values_out,
                                    const u64* splits, C less) {
  typedef merge_tile_of<K, V> Tile;
  __shared__ Tile tile;
  const auto same = [](const K& x) -> const K& { return x; };
  const u64 first = (u64)blockIdx.x * Tile::SIZE;
  const merged result = merge_step(tile, pass, a, b, first, splits[blockIdx.x],
                                   first + Tile::SIZE < pass.n ? splits[blockIdx.x + 1] : 0, less, same);
  tile.each(result.own, [&](int i) { keys_out[first + i] = tile.keys()[i]; });
  if constexpr (Tile::PAIRS) {
    const auto source = [&](int i) { return result.from(tile, i); };
    const auto place = [&](int i) { return first + i; };
    tile.move(result.own, values_in, source, values_out, place);
  }
}
template <class K, class V> u64 merge_tiles(u64 n) {
  return (n + merge_tile_of<K, V>::SIZE - 1) / merge_tile_of<K, V>::SIZE;
}
template <class K, class V, class A, class B, class O, class C>
void merge(merge_pass pass, A a, B b, const V* values_in, O keys_out, V* values_out, u64* splits, C less,
           cudaStream_t stream) {
  typedef merge_tile_of<K, V> Tile;
  const u64 tiles = merge_tiles<K, V>(pass.n);
  for_n(tiles, [=] __device__(u64 i) mutable { splits[i] = pass.split(a, b, i * Tile::SIZE, less); }, stream);
  if (tiles)
    merge_kernel<K, V><<<(unsigned)tiles, Tile::THREADS, 0, stream>>>(pass, a, b, values_in, keys_out, values_out,
                                                                      splits, less);
}
template <class K, class V, class C>
cudaError_t merge_sort(void* temp, size_t& bytes, K* keys, V* values, u64 n, C less, cudaStream_t stream) {
  typedef merge_tile_of<K, V> Tile;
  const u64 tiles = merge_tiles<K, V>(n), copied = tiles < 2 ? 0 : n, splits = tiles < 2 ? 0 : tiles;
  void* areas[3];
  if (tiles >> 31) return cudaErrorInvalidValue;
  const size_t sizes[3] = {copied * sizeof(K), copied * value_size<V>, splits * sizeof(u64)};
  if (cudaError_t e = AliasTemporaries(temp, bytes, areas, sizes); e || !temp) return e;
  if (!n) return launch_status();
  K* other_keys = (K*)areas[0];
  V* other_values = (V*)areas[1];
  bool to_input = true;
  for (u64 width = 1; width < tiles; width *= 2) to_input = !to_input;
  __ftl_lazy_merge_sort_kernel<K, V, C><<<(unsigned)tiles, Tile::THREADS, 0, stream>>>(
      keys, values, to_input ? keys : other_keys, to_input ? values : other_values, n, less);
  for (u64 width = 1; width < tiles; width *= 2, to_input = !to_input) {
    const K* from = to_input ? keys : other_keys;
    merge<K, V>({n, width * Tile::SIZE, false}, from, from, to_input ? values : other_values,
                to_input ? other_keys : keys, to_input ? other_values : values, (u64*)areas[2], less, stream);
  }
  return launch_status();
}

template <class Tile, class A, class B, class C, class P>
static __global__ void merge_put_kernel(merge_pass pass, A a, B b, const u64* splits, C less, P put) {
  __shared__ Tile tile;
  const u64 first = (u64)blockIdx.x * Tile::SIZE;
  const auto same = [](const auto& x) -> const auto& { return x; };
  const merged result = merge_step(tile, pass, a, b, first, splits[blockIdx.x],
                                   first + Tile::SIZE < pass.n ? splits[blockIdx.x + 1] : 0, less, same);
  tile.each(result.own, [&](int i) { put(first + i, tile.keys()[i], result.from(tile, i)); });
}
template <class A, class B, class C, class P>
cudaError_t merge_put(void* temp, size_t& bytes, A a, u64 na, B b, u64 nb, C less, P put, cudaStream_t stream) {
  typedef merge_tile<it_value_t<A>, tile_items(sizeof(it_value_t<A>)), true> Tile;
  const u64 n = na + nb, tiles = (n + Tile::SIZE - 1) / Tile::SIZE;
  void* areas[1];
  if (cudaError_t e = AliasTemporaries(temp, bytes, areas, {tiles * sizeof(u64)}); e || !temp || !n) return e;
  const merge_pass pass{n, na, true};
  const auto second = b - na;
  u64* const splits = (u64*)areas[0];
  for_n(tiles, [=] __device__(u64 i) mutable { splits[i] = pass.split(a, second, i * Tile::SIZE, less); }, stream);
  merge_put_kernel<Tile><<<(unsigned)tiles, Tile::THREADS, 0, stream>>>(pass, a, second, (const u64*)splits, less, put);
  return launch_status();
}
template <class I, class J, class KO, class VO> struct put_pair {
  I first;
  J second;
  KO keys;
  VO values;
  u64 na;
  template <class K> __device__ void operator()(u64 i, const K& key, u64 from) {
    keys[i] = key;
    if (from < na) values[i] = first[from];
    else values[i] = second[from - na];
  }
};

template <class I, class J, class C>
cudaError_t merge_sort_at(void* temp, size_t& bytes, I keys, J values, u64 n, C less, cudaStream_t stream) {
  typedef it_value_t<I> K;
  typedef it_value_t<J> V;
  if constexpr (std::is_pointer_v<I> && std::is_pointer_v<J>)
    return merge_sort<K, V>(temp, bytes, keys, values, n, less, stream);
  else {
    constexpr bool pairs = !__is_same(V, NullType);
    size_t inner = 0;
    merge_sort(nullptr, inner, (K*)nullptr, (V*)nullptr, n, less, stream);
    void* areas[3];
    if (cudaError_t e = AliasTemporaries(temp, bytes, areas, {inner, n * sizeof(K), n * value_size<V>}); e || !temp)
      return e;
    K* key_copy = (K*)areas[1];
    V* value_copy = (V*)areas[2];
    for_n(n, [=] __device__(u64 i) mutable {
      key_copy[i] = keys[i];
      if constexpr (pairs) value_copy[i] = values[i];
    }, stream);
    if (cudaError_t e = merge_sort(areas[0], inner, key_copy, value_copy, n, less, stream)) return e;
    return for_n(n, [=] __device__(u64 i) mutable {
      keys[i] = key_copy[i];
      if constexpr (pairs) values[i] = value_copy[i];
    }, stream);
  }
}

}

#define __FTL_TEMPORARY_STORAGE void *temp, size_t &bytes
#define __FTL_STREAM detail::stream_argument stream = {}

struct DeviceFor {
  template <class N, class Op> requires(std::is_integral_v<N>) static cudaError_t Bulk(N n, Op op, __FTL_STREAM) {
    return detail::for_n(n, [=] __device__(detail::u64 i) mutable { op((N)i); }, stream.handle);
  }
  template <class N, class Op> static cudaError_t Bulk(__FTL_TEMPORARY_STORAGE, N n, Op op, __FTL_STREAM) {
    return temp ? Bulk(n, op, stream) : (bytes = 1, cudaSuccess);
  }
  template <class I, class N, class Op> requires(std::is_integral_v<N>)
  static cudaError_t ForEachN(I first, N n, Op op, __FTL_STREAM) {
    return detail::for_n(n, [op, it = detail::raw(first)] __device__(detail::u64 i) mutable { op(it[i]); },
                         stream.handle);
  }
  template <class I, class N, class Op>
  static cudaError_t ForEachN(__FTL_TEMPORARY_STORAGE, I first, N n, Op op, __FTL_STREAM) {
    return temp ? ForEachN(first, n, op, stream) : (bytes = 1, cudaSuccess);
  }
  template <class I, class Op>
  static cudaError_t ForEach(I first, I last, Op op, __FTL_STREAM) { return ForEachN(first, last - first, op, stream); }
  template <class I, class Op>
  static cudaError_t ForEach(__FTL_TEMPORARY_STORAGE, I first, I last, Op op, __FTL_STREAM) {
    return temp ? ForEach(first, last, op, stream) : (bytes = 1, cudaSuccess);
  }
  template <class I, class N, class Op>
  static cudaError_t ForEachCopyN(I first, N n, Op op, __FTL_STREAM) { return ForEachN(first, n, op, stream); }
  template <class I, class Op> static cudaError_t ForEachCopy(I first, I last, Op op, __FTL_STREAM) {
    return ForEachN(first, last - first, op, stream);
  }
};

struct DeviceTransform {
  template <class... I, class... O, class N, class Op>
  static cudaError_t Transform(std::tuple<I...> in, std::tuple<O...> out, N n, Op op, __FTL_STREAM) {
    return detail::for_n(n, [=] __device__(detail::u64 i) mutable {
      auto r = std::apply([&](auto&... it) { return op(it[i]...); }, in);
      [&]<size_t... K>(std::index_sequence<K...>) {
        ((std::get<K>(out)[i] = std::get<K>(r)), ...);
      }(std::index_sequence_for<O...>{});
    }, stream.handle);
  }
  template <class... I, class O, class N, class Op>
  static cudaError_t Transform(std::tuple<I...> in, O out, N n, Op op, __FTL_STREAM) {
    return detail::for_n(n, [=] __device__(detail::u64 i) mutable {
      out[i] = std::apply([&](auto&... it) { return op(it[i]...); }, in);
    }, stream.handle);
  }
  template <class I, class O, class N, class Op> static cudaError_t Transform(I in, O out, N n, Op op, __FTL_STREAM) {
    return detail::for_n(n, [op, out, it = detail::raw(in)] __device__(detail::u64 i) mutable { out[i] = op(it[i]); },
                         stream.handle);
  }
  template <class I, class O, class N, class P, class Op>
  static cudaError_t TransformIf(I in, O out, N n, P p, Op op, __FTL_STREAM) {
    return detail::for_n(n, [=] __device__(detail::u64 i) mutable { if (p(in[i])) out[i] = op(in[i]); }, stream.handle);
  }
  template <class... I, class O, class N, class Op>
  static cudaError_t TransformStableArgumentAddresses(std::tuple<I...> in, O out, N n, Op op, __FTL_STREAM) {
    return detail::for_n(n, [=] __device__(detail::u64 i) mutable {
      out[i] = std::apply([&](auto&... it) { return op(it[i]...); }, in);
    }, stream.handle);
  }
  template <class O, class N, class G> static cudaError_t Generate(O out, N n, G g, __FTL_STREAM) {
    return detail::for_n(n, [=] __device__(detail::u64 i) mutable { out[i] = g(); }, stream.handle);
  }
  template <class O, class N, class T> static cudaError_t Fill(O out, N n, T v, __FTL_STREAM) {
    return detail::for_n(n, [=] __device__(detail::u64 i) mutable { out[i] = v; }, stream.handle);
  }
};

namespace detail {
template <class I, class S> struct index_in {
  I in;
  S op;
  __device__ auto operator()(u64 i) { return KeyValuePair<i64, it_value_t<I>>{(i64)i, in[i]}; }
};
template <class O, class A> struct write_arg {
  O out;
  A empty;
  __device__ void operator()(const A& x, bool any) {
    const A& v = any ? x : empty;
    auto& o = *out;
    if constexpr (requires { o.key = v.key; o.value = v.value; }) o.key = v.key, o.value = v.value;
    else o.first = v.key, o.second = v.value;
  }
};
template <class E, class X, class A> struct write_arg_apart {
  E extremum;
  X index;
  A empty;
  __device__ void operator()(const A& x, bool any) {
    const A& v = any ? x : empty;
    *extremum = v.value, *index = v.key;
  }
};
}

struct DeviceReduce {
  template <class I, class O, class N, class Op, class T>
  static cudaError_t Reduce(__FTL_TEMPORARY_STORAGE, I in, O out, N n, Op op, T init, __FTL_STREAM) {
    typedef accumulator_t<Op, it_value_t<I>, T> A;
    using Read = detail::reduction_input<A, detail::raw_t<I>>;
    return detail::reduce<A>(temp, bytes, Read{detail::raw(in)}, detail::write_result<O>{out}, n, op,
                             detail::maybe<T>{init, true}, stream.handle);
  }
  template <class I, class O, class N> static cudaError_t Sum(__FTL_TEMPORARY_STORAGE, I in, O out, N n, __FTL_STREAM) {
    typedef it_value_t<O> R;
    typedef std::conditional_t<std::is_void_v<R>, it_value_t<I>, R> A;
    return Reduce(temp, bytes, in, out, n, cub::Sum{}, A{}, stream);
  }
  template <class I, class O, class N> static cudaError_t Min(__FTL_TEMPORARY_STORAGE, I in, O out, N n, __FTL_STREAM) {
    typedef it_value_t<I> T;
    return Reduce(temp, bytes, in, out, n, cub::Min{}, std::numeric_limits<T>::max(), stream);
  }
  template <class I, class O, class N> static cudaError_t Max(__FTL_TEMPORARY_STORAGE, I in, O out, N n, __FTL_STREAM) {
    typedef it_value_t<I> T;
    return Reduce(temp, bytes, in, out, n, cub::Max{}, std::numeric_limits<T>::lowest(), stream);
  }
#define __FTL_ARG(Name, Limit) \
  template <class I, class O, class N> requires(std::is_integral_v<N>) \
  static cudaError_t Name(__FTL_TEMPORARY_STORAGE, I in, O out, N n, __FTL_STREAM) { \
    typedef KeyValuePair<detail::i64, it_value_t<I>> A; \
    const detail::write_arg<O, A> write{out, {1, std::numeric_limits<it_value_t<I>>::Limit()}}; \
    return detail::reduce<A>(temp, bytes, detail::index_in<I, detail::no_value>{in}, write, n, cub::Name{}, \
                             detail::maybe<A>{A{}, false}, stream.handle); \
  } \
  template <class I, class E, class X, class N> requires(std::is_integral_v<N>) \
  static cudaError_t Name(__FTL_TEMPORARY_STORAGE, I in, E extremum, X index, N n, __FTL_STREAM) { \
    typedef KeyValuePair<detail::i64, it_value_t<I>> A; \
    const detail::write_arg_apart<E, X, A> write{extremum, index, \
                                                 {1, std::numeric_limits<it_value_t<I>>::Limit()}}; \
    return detail::reduce<A>(temp, bytes, detail::index_in<I, detail::no_value>{in}, write, n, cub::Name{}, \
                             detail::maybe<A>{A{}, false}, stream.handle); \
  }
  __FTL_ARG(ArgMin, max)
  __FTL_ARG(ArgMax, lowest)
#undef __FTL_ARG
  template <class I, class O, class N, class Op, class F, class T>
  static cudaError_t TransformReduce(__FTL_TEMPORARY_STORAGE, I in, O out, N n, Op op, F f, T init, __FTL_STREAM) {
    return Reduce(temp, bytes, TransformInputIterator<std::remove_cvref_t<decltype(f(in[0]))>, F, I>(in, f), out, n, op,
                  init, stream);
  }
  template <class K, class U, class V, class O, class C, class Op, class N>
  static cudaError_t ReduceByKey(__FTL_TEMPORARY_STORAGE, K keys, U unique, V values, O out, C count, Op op, N n,
                                 __FTL_STREAM) {
    typedef accumulator_t<Op, it_value_t<V>> T;
    typedef detail::keyed<T> A;
    typedef detail::keyed_in<T, detail::raw_t<K>, detail::raw_t<V>, Equality> In;
    const In in{detail::raw(keys), detail::raw(values), {}};
    const detail::keyed_reduce_out<T, In, U, O, C> write{in, unique, out, count, (detail::u64)n};
    if (temp && !n) return detail::write_count(count, 0, stream.handle);
    return detail::scan<A, detail::keyed_item<T>>(temp, bytes, in, write, n, detail::keyed_op<Op>{op},
                                                  detail::maybe<A>{A{}, false}, stream.handle);
  }
};

struct DeviceScan {
#define __FTL_SCAN(Before, A, Init, Has) \
  detail::scan<A>(temp, bytes, detail::read_converted<A, detail::raw_t<I>>{detail::raw(in)}, Before<O>{out}, n, op, \
                  detail::maybe<A>{Init, Has}, stream.handle)
  template <class I, class O, class Op, class T, class N> requires(std::is_integral_v<N>)
  static cudaError_t ExclusiveScan(__FTL_TEMPORARY_STORAGE, I in, O out, Op op, T init, N n, __FTL_STREAM) {
    typedef accumulator_t<Op, it_value_t<I>, T> A;
    return __FTL_SCAN(detail::write_before, A, detail::converted<A>(init), true);
  }
  template <class I, class O, class Op, class T, class Iterator, class N> requires(std::is_integral_v<N>)
  static cudaError_t ExclusiveScan(__FTL_TEMPORARY_STORAGE, I in, O out, Op op, FutureValue<T, Iterator> init, N n,
                                   __FTL_STREAM) {
    typedef accumulator_t<Op, it_value_t<I>, T> A;
    return detail::scan<A>(temp, bytes, detail::read_converted<A, detail::raw_t<I>>{detail::raw(in)},
                           detail::write_before<O>{out}, n, op,
                           detail::maybe<FutureValue<T, Iterator>>{init, true}, stream.handle);
  }
  template <class I, class O, class Op, class N> requires(std::is_integral_v<N>)
  static cudaError_t InclusiveScan(__FTL_TEMPORARY_STORAGE, I in, O out, Op op, N n, __FTL_STREAM) {
    typedef accumulator_t<Op, it_value_t<I>> A;
    return __FTL_SCAN(detail::write_after, A, A{}, false);
  }
  template <class I, class O, class Op, class T, class N> requires(std::is_integral_v<N>)
  static cudaError_t InclusiveScanInit(__FTL_TEMPORARY_STORAGE, I in, O out, Op op, T init, N n, __FTL_STREAM) {
    typedef accumulator_t<Op, it_value_t<I>, T> A;
    return __FTL_SCAN(detail::write_after, A, detail::converted<A>(init), true);
  }
#undef __FTL_SCAN
  template <class I, class O, class N> requires(std::is_integral_v<N>)
  static cudaError_t ExclusiveSum(__FTL_TEMPORARY_STORAGE, I in, O out, N n, __FTL_STREAM) {
    return ExclusiveScan(temp, bytes, in, out, Sum{}, it_value_t<I>{}, n, stream);
  }
  template <class I, class O, class N> requires(std::is_integral_v<N>)
  static cudaError_t InclusiveSum(__FTL_TEMPORARY_STORAGE, I in, O out, N n, __FTL_STREAM) {
    return InclusiveScan(temp, bytes, in, out, Sum{}, n, stream);
  }
  template <class I, class Op, class T, class N> requires(std::is_integral_v<N> && !std::is_integral_v<Op>)
  static cudaError_t ExclusiveScan(__FTL_TEMPORARY_STORAGE, I io, Op op, T init, N n, __FTL_STREAM) {
    return ExclusiveScan(temp, bytes, io, io, op, init, n, stream);
  }
  template <class I, class Op, class N> requires(std::is_integral_v<N> && std::is_class_v<Op>)
  static cudaError_t InclusiveScan(__FTL_TEMPORARY_STORAGE, I io, Op op, N n, __FTL_STREAM) {
    return InclusiveScan(temp, bytes, io, io, op, n, stream);
  }
  template <class I, class N> requires(std::is_integral_v<N>)
  static cudaError_t ExclusiveSum(__FTL_TEMPORARY_STORAGE, I io, N n, __FTL_STREAM) {
    return ExclusiveSum(temp, bytes, io, io, n, stream);
  }
  template <class I, class N> requires(std::is_integral_v<N>)
  static cudaError_t InclusiveSum(__FTL_TEMPORARY_STORAGE, I io, N n, __FTL_STREAM) {
    return InclusiveSum(temp, bytes, io, io, n, stream);
  }
  template <bool Inclusive, class K, class V, class O, class Op, class T, class N, class E>
  static cudaError_t ByKey(__FTL_TEMPORARY_STORAGE, K keys, V in, O out, Op op, T init, N n, E eq,
                           cudaStream_t stream) {
    typedef accumulator_t<Op, it_value_t<V>, T> A;
    typedef detail::keyed_in<A, detail::raw_t<K>, detail::raw_t<V>, E> In;
    const In r{detail::raw(keys), detail::raw(in), eq};
    return detail::scan_by_key(temp, bytes, r, detail::keyed_scan_out<A, Op, O, T>{op, out, init, Inclusive}, n,
                               stream);
  }
  template <class K, class V, class O, class Op, class T, class N, class E = Equality>
  static cudaError_t ExclusiveScanByKey(__FTL_TEMPORARY_STORAGE, K keys, V in, O out, Op op, T init, N n, E eq = {},
                                        __FTL_STREAM) {
    return ByKey<false>(temp, bytes, keys, in, out, op, init, n, eq, stream.handle);
  }
  template <class K, class V, class O, class Op, class N, class E = Equality>
  static cudaError_t InclusiveScanByKey(__FTL_TEMPORARY_STORAGE, K keys, V in, O out, Op op, N n, E eq = {},
                                        __FTL_STREAM) {
    return ByKey<true>(temp, bytes, keys, in, out, op, it_value_t<V>{}, n, eq, stream.handle);
  }
  template <class K, class V, class O, class N, class E = Equality>
  static cudaError_t ExclusiveSumByKey(__FTL_TEMPORARY_STORAGE, K keys, V in, O out, N n, E eq = {}, __FTL_STREAM) {
    return ByKey<false>(temp, bytes, keys, in, out, Sum{}, it_value_t<V>{}, n, eq, stream.handle);
  }
  template <class K, class V, class O, class N, class E = Equality>
  static cudaError_t InclusiveSumByKey(__FTL_TEMPORARY_STORAGE, K keys, V in, O out, N n, E eq = {}, __FTL_STREAM) {
    return ByKey<true>(temp, bytes, keys, in, out, Sum{}, it_value_t<V>{}, n, eq, stream.handle);
  }
};

struct DeviceSelect {
#define __FTL_SELECT(Flag) detail::select(temp, bytes, in, out, detail::no_value{}, count, n, Flag, stream.handle)
  template <class I, class F, class O, class C, class N> requires(std::is_integral_v<N> && !std::is_integral_v<C>)
  static cudaError_t Flagged(__FTL_TEMPORARY_STORAGE, I in, F flags, O out, C count, N n, __FTL_STREAM) {
    return __FTL_SELECT(detail::flag_at{detail::raw(flags)});
  }
  template <class I, class O, class C, class N, class P> requires(std::is_integral_v<N>)
  static cudaError_t If(__FTL_TEMPORARY_STORAGE, I in, O out, C count, N n, P p, __FTL_STREAM) {
    return __FTL_SELECT((detail::flag_if{detail::raw(in), p}));
  }
  template <class I, class F, class O, class C, class N, class P> requires(std::is_integral_v<N>)
  static cudaError_t FlaggedIf(__FTL_TEMPORARY_STORAGE, I in, F flags, O out, C count, N n, P p, __FTL_STREAM) {
    return __FTL_SELECT((detail::flag_if_at{detail::raw(flags), p}));
  }
  template <class I, class O, class C, class N, class E = Equality> requires(std::is_integral_v<N>)
  static cudaError_t Unique(__FTL_TEMPORARY_STORAGE, I in, O out, C count, N n, E eq = {}, __FTL_STREAM) {
    return __FTL_SELECT((detail::flag_head{detail::raw(in), eq}));
  }
#undef __FTL_SELECT
  template <class IO, class C, class N, class Make>
  static cudaError_t in_place(__FTL_TEMPORARY_STORAGE, IO io, C count, N n, Make make, cudaStream_t stream) {
    typedef it_value_t<IO> T;
    size_t inner = 0;
    T* copy = nullptr;
    detail::select(nullptr, inner, copy, io, detail::no_value{}, count, n, make(copy), stream);
    void* areas[2];
    if (cudaError_t e = AliasTemporaries(temp, bytes, areas, {inner, n * sizeof(T)}); e || !temp) return e;
    copy = (T*)areas[1];
    detail::for_n(n, [=] __device__(detail::u64 i) { copy[i] = io[i]; }, stream);
    return detail::select(areas[0], inner, copy, io, detail::no_value{}, count, n, make(copy), stream);
  }
  template <class IO, class F, class C, class N> requires(std::is_integral_v<N>)
  static cudaError_t Flagged(__FTL_TEMPORARY_STORAGE, IO io, F flags, C count, N n, __FTL_STREAM) {
    return in_place(temp, bytes, io, count, n, [=](auto*) {
      return detail::flag_at{detail::raw(flags)};
    }, stream.handle);
  }
  template <class IO, class F, class C, class N, class P> requires(std::is_integral_v<N>)
  static cudaError_t FlaggedIf(__FTL_TEMPORARY_STORAGE, IO io, F flags, C count, N n, P p, __FTL_STREAM) {
    return in_place(temp, bytes, io, count, n, [=](auto*) {
      return detail::flag_if_at{detail::raw(flags), p};
    }, stream.handle);
  }
  template <class IO, class C, class N, class P> requires(std::is_integral_v<N> && !std::is_integral_v<P>)
  static cudaError_t If(__FTL_TEMPORARY_STORAGE, IO io, C count, N n, P p, __FTL_STREAM) {
    return in_place(temp, bytes, io, count, n, [=](auto* c) { return detail::flag_if{c, p}; }, stream.handle);
  }
  template <class K, class V, class KO, class VO, class C, class N, class E = Equality>
  static cudaError_t UniqueByKey(__FTL_TEMPORARY_STORAGE, K keys, V values, KO keys_out, VO values_out, C count, N n,
                                 E eq = {}, __FTL_STREAM) {
    const detail::flag_head flag{detail::raw(keys), eq};
    if (temp && !n) return detail::write_count(count, 0, stream.handle);
    const auto write = [=] __device__(detail::u64 i, detail::i64 before, bool, detail::i64 after) mutable {
      if (after != before) keys_out[before] = keys[i], values_out[before] = values[i];
      if (i + 1 == (detail::u64)n) *count = after;
    };
    return detail::scan<detail::i64, unsigned>(temp, bytes, detail::flag_in{flag}, write, n, Sum{},
                                               detail::maybe<detail::i64>{0, true}, stream.handle);
  }
};

struct DevicePartition {
  template <class I, class F, class O, class C, class N>
  static cudaError_t Flagged(__FTL_TEMPORARY_STORAGE, I in, F flags, O out, C count, N n, __FTL_STREAM) {
    return detail::select(temp, bytes, in, out, out, count, n, detail::flag_at{detail::raw(flags)}, stream.handle);
  }
  template <class I, class O, class C, class N, class P> requires(std::is_integral_v<N>)
  static cudaError_t If(__FTL_TEMPORARY_STORAGE, I in, O out, C count, N n, P p, __FTL_STREAM) {
    return detail::select(temp, bytes, in, out, out, count, n, detail::flag_if{detail::raw(in), p}, stream.handle);
  }
  template <class I, class A, class B, class U, class C, class N, class P, class Q> requires(std::is_integral_v<N>)
  static cudaError_t If(__FTL_TEMPORARY_STORAGE, I in, A first, B second, U rest, C counts, N n, P p, Q q,
                        __FTL_STREAM) {
    typedef KeyValuePair<detail::i64, detail::i64> T;
    if (temp && !n) return detail::for_n(2, [=] __device__(detail::u64 i) mutable { counts[i] = 0; }, stream.handle);
    const auto read = [=] __device__(detail::u64 i) mutable -> T {
      const bool a = p(in[i]);
      return {a, !a && q(in[i])};
    };
    const auto write = [=] __device__(detail::u64 i, const T& before, bool, const T& after) mutable {
      if (after.key != before.key) first[before.key] = in[i];
      else if (after.value != before.value) second[before.value] = in[i];
      else rest[i - before.key - before.value] = in[i];
      if (i + 1 == (detail::u64)n) counts[0] = after.key, counts[1] = after.value;
    };
    const auto add = [] __device__(const T& a, const T& b) -> T { return {a.key + b.key, a.value + b.value}; };
    return detail::scan<T>(temp, bytes, read, write, n, add, detail::maybe<T>{{0, 0}, true}, stream.handle);
  }
};

struct DeviceRunLengthEncode {
  template <class I, class U, class L, class C, class N>
  static cudaError_t Encode(__FTL_TEMPORARY_STORAGE, I in, U unique, L lengths, C count, N n, __FTL_STREAM) {
    using Total = detail::keyed<detail::i64>;
    struct local_run {
      unsigned short v, heads;
      __device__ operator Total() const { return {v, heads}; }
    };
    static_assert(detail::tile_items(sizeof(local_run)) * detail::SCAN_THREADS <= 65535);
    struct input {
      detail::raw_t<I> keys;
      __device__ local_run operator()(detail::u64 i) { return {1, !i || !Equality{}(keys[i - 1], keys[i])}; }
    };
    const auto add = [] __device__(auto a, auto b) {
      if (!b.heads) b.v += a.v;
      b.heads += a.heads;
      return b;
    };
    if (temp && !n) return detail::write_count(count, 0, stream.handle);
    using Out = detail::keyed_reduce_out<detail::i64, input, U, L, C>;
    const input source{detail::raw(in)};
    const Out write{source, unique, lengths, count, (detail::u64)n};
    return detail::scan<Total, local_run>(temp, bytes, source, write, n, add, detail::maybe<Total>{}, stream.handle);
  }
  template <class I, class S, class L, class C, class N>
  static cudaError_t NonTrivialRuns(__FTL_TEMPORARY_STORAGE, I in, S starts, L lengths, C count, N n, __FTL_STREAM) {
    struct run { detail::i64 start, count; };
    if (temp && !n) return detail::write_count(count, 0, stream.handle);
    const auto read = [=] __device__(detail::u64 i) mutable -> run {
      const bool head = i == 0 || !(in[i - 1] == in[i]), last = i + 1 == (detail::u64)n || !(in[i] == in[i + 1]);
      return {head ? (detail::i64)i : -1, last && !head};
    };
    const auto write = [=] __device__(detail::u64 i, const run& before, bool any, const run& after) mutable {
      if (after.count != (any ? before.count : 0)) {
        starts[after.count - 1] = after.start;
        lengths[after.count - 1] = i + 1 - after.start;
      }
      if (i + 1 == (detail::u64)n) *count = after.count;
    };
    const auto add = [] __device__(const run& a, const run& b) -> run {
      return {a.start > b.start ? a.start : b.start, a.count + b.count};
    };
    return detail::scan<run>(temp, bytes, read, write, n, add, detail::maybe<run>{{-1, 0}, false}, stream.handle);
  }
};

struct DeviceRadixSort {
#define __FTL_SORT(Suffix, Descending) \
  template <class K, class N> \
  static cudaError_t SortKeys##Suffix(__FTL_TEMPORARY_STORAGE, const K* in, K* out, N n, int begin = 0, \
                                      int end = sizeof(K) * 8, __FTL_STREAM) { \
    return detail::sort<K, NullType>(temp, bytes, in, out, nullptr, nullptr, nullptr, nullptr, n, begin, end, \
                                     Descending, true, nullptr, stream.handle); \
  } \
  template <class K, class V, class N> \
  static cudaError_t SortPairs##Suffix(__FTL_TEMPORARY_STORAGE, const K* keys_in, K* keys_out, const V* values_in, \
                                       V* values_out, N n, int begin = 0, int end = sizeof(K) * 8, __FTL_STREAM) { \
    return detail::sort<K, V>(temp, bytes, keys_in, keys_out, nullptr, values_in, values_out, nullptr, n, begin, end, \
                              Descending, true, nullptr, stream.handle); \
  } \
  template <class K, class N> \
  static cudaError_t SortKeys##Suffix(__FTL_TEMPORARY_STORAGE, DoubleBuffer<K>& k, N n, int begin = 0, \
                                      int end = sizeof(K) * 8, __FTL_STREAM) { \
    bool swap = false; \
    const cudaError_t e = detail::sort<K, NullType>(temp, bytes, k.Current(), k.Alternate(), k.Current(), nullptr, \
                                                    nullptr, nullptr, n, begin, end, Descending, false, &swap, \
                                                    stream.handle); \
    if (temp && swap) k.selector ^= 1; \
    return e; \
  } \
  template <class K, class V, class N> \
  static cudaError_t SortPairs##Suffix(__FTL_TEMPORARY_STORAGE, DoubleBuffer<K>& k, DoubleBuffer<V>& v, N n, \
                                       int begin = 0, int end = sizeof(K) * 8, __FTL_STREAM) { \
    bool swap = false; \
    const cudaError_t e = detail::sort<K, V>(temp, bytes, k.Current(), k.Alternate(), k.Current(), v.Current(), \
                                             v.Alternate(), v.Current(), n, begin, end, Descending, false, &swap, \
                                             stream.handle); \
    if (temp && swap) k.selector ^= 1, v.selector ^= 1; \
    return e; \
  }
  __FTL_SORT(, false)
  __FTL_SORT(Descending, true)
#undef __FTL_SORT
};

struct DeviceMergeSort {
#define __FTL_MERGE_SORTS(Prefix) \
  template <class K, class N, class C> \
  static cudaError_t Prefix##SortKeys(__FTL_TEMPORARY_STORAGE, K keys, N n, C less, __FTL_STREAM) { \
    return detail::merge_sort_at(temp, bytes, detail::raw(keys), (NullType*)nullptr, n, less, stream.handle); \
  } \
  template <class K, class V, class N, class C> \
  static cudaError_t Prefix##SortPairs(__FTL_TEMPORARY_STORAGE, K keys, V values, N n, C less, __FTL_STREAM) { \
    return detail::merge_sort_at(temp, bytes, detail::raw(keys), detail::raw(values), n, less, stream.handle); \
  } \
  template <class I, class K, class N, class C> \
  static cudaError_t Prefix##SortKeysCopy(__FTL_TEMPORARY_STORAGE, I in, K out, N n, C less, __FTL_STREAM) { \
    if (temp) detail::for_n(n, [=] __device__(detail::u64 i) mutable { out[i] = in[i]; }, stream.handle); \
    return Prefix##SortKeys(temp, bytes, out, n, less, stream); \
  }
  __FTL_MERGE_SORTS()
  __FTL_MERGE_SORTS(Stable)
#undef __FTL_MERGE_SORTS
  template <class I, class J, class K, class V, class N, class C>
  static cudaError_t SortPairsCopy(__FTL_TEMPORARY_STORAGE, I keys_in, J values_in, K keys_out, V values_out, N n,
                                   C less, __FTL_STREAM) {
    if (temp)
      detail::for_n(n, [=] __device__(detail::u64 i) mutable {
        keys_out[i] = keys_in[i], values_out[i] = values_in[i];
      }, stream.handle);
    return SortPairs(temp, bytes, keys_out, values_out, n, less, stream);
  }
};

struct DeviceMerge {
  template <class A, class B, class O, class C = std::less<>>
  static cudaError_t MergeKeys(__FTL_TEMPORARY_STORAGE, A a, detail::i64 na, B b, detail::i64 nb, O out, C less = {},
                               __FTL_STREAM) {
    typedef it_value_t<A> K;
    const detail::u64 n = na + nb, tiles = detail::merge_tiles<K, NullType>(n);
    void* areas[1];
    if (cudaError_t e = AliasTemporaries(temp, bytes, areas, {tiles * sizeof(detail::u64)}); e || !temp) return e;
    detail::merge<K, NullType>({n, (detail::u64)na, true}, detail::raw(a), detail::raw(b) - na, nullptr, out, nullptr,
                               (detail::u64*)areas[0], less, stream.handle);
    return detail::launch_status();
  }
  template <class A, class V, class B, class W, class KO, class VO, class C = std::less<>>
  static cudaError_t MergePairs(__FTL_TEMPORARY_STORAGE, A a, V va, detail::i64 na, B b, W vb, detail::i64 nb, KO keys,
                                VO values, C less = {}, __FTL_STREAM) {
    const detail::put_pair put{detail::raw(va), detail::raw(vb), keys, values, (detail::u64)na};
    return detail::merge_put(temp, bytes, detail::raw(a), na, detail::raw(b), nb, less, put, stream.handle);
  }
};

namespace detail {
template <class S, class L> struct even_bins {
  L lower, upper;
  int bins;
  u64 up = 0, down = 1;
  even_bins() = default;
  even_bins(L low, L high, int n) : lower(low), upper(high), bins(n) {
    if constexpr (std::is_integral_v<L>) if (lower < upper) {
      const u64 range = (u64)(upper - lower), divisor = std::gcd((u64)bins, range);
      up = bins / divisor, down = range / divisor;
    }
  }
  __device__ int operator()(const S& s) const {
    if (!(s >= lower && s < upper)) return -1;
    if constexpr (std::is_integral_v<L> && std::is_integral_v<S>) {
      const u64 x = (u64)(s - lower);
      return (upper - lower) * up >> 32 ? (int)(x * up / down) : (int)((unsigned)x * (unsigned)up / (unsigned)down);
    } else {
      const int b = (int)((s - lower) * ((std::conditional_t<sizeof(L) == 8, double, float>)bins / (upper - lower)));
      return b < bins ? b : bins - 1;
    }
  }
};
template <class S, class L> struct range_bins {
  const L* levels;
  int bins;
  __device__ int operator()(const S& s) const {
    if (!(s >= levels[0] && s < levels[bins])) return -1;
    int low = 0, high = bins;
    while (low + 1 < high) {
      const int middle = (low + high) / 2;
      if (levels[middle] <= s) low = middle;
      else high = middle;
    }
    return low;
  }
};
enum { HISTOGRAM_BATCH = 16 };
template <bool Cached> struct histogram_size {
  enum {
    THREADS = Cached ? 1024 : 256,
    COUNTERS = Cached ? 12288 : 4096,
    TILE = HISTOGRAM_BATCH * THREADS,
    BLOCKS = Cached ? 512 : 1024
  };
};
template <class S, int Channels, int Active, class C, class B> struct histogram_args {
  typedef it_value_t<S> T;
  enum {
    CHANNELS = Channels,
    BYTES = sizeof(T) == 1,
    WORDS = std::is_pointer_v<S> && std::is_integral_v<T> && sizeof(T) < 4 && 4 % (Channels * sizeof(T)) == 0,
    PIXELS = WORDS ? 4 / (Channels * sizeof(T)) : 1
  };
  S samples;
  C* out[Active];
  B bins[Active];
  u64 columns, rows, stride;
  unsigned first[Active + 1];
  int copies;
  u64 part;
  bool alone;
  __device__ __forceinline__ void add(int c, int b, unsigned n) {
    if constexpr (std::is_floating_point_v<C>) atomicAdd(&out[c][b], static_cast<C>(n));
    else if constexpr (sizeof(C) == 8) atomicAdd((u64*)&out[c][b], (u64)n);
    else atomicAdd((unsigned*)&out[c][b], n);
  }
};
__device__ __forceinline__ unsigned load_word(const void* p) {
  const unsigned* const w = (const unsigned*)((size_t)p & ~(size_t)3);
  const unsigned shift = (unsigned)(size_t)p % 4 * 8;
  return shift ? __funnelshift_r(w[0], w[1], shift) : w[0];
}
template <bool Cached, class Args>
static __launch_bounds__(histogram_size<Cached>::THREADS) __global__ void histogram_kernel(Args args) {
  typedef typename Args::T T;
  typedef histogram_size<Cached> Size;
  constexpr int active = sizeof(args.bins) / sizeof(args.bins[0]), channels = Args::CHANNELS;
  constexpr int THREADS = Size::THREADS, COUNTERS = Size::COUNTERS;
  constexpr unsigned free = Cached ? 255u << 24 : 0;
  __shared__ unsigned count[COUNTERS];
  const unsigned thread = threadIdx.x, used = Cached ? COUNTERS : args.first[active] << args.copies;
  const unsigned copy = thread & ((1u << args.copies) - 1);
  for (unsigned i = thread; i < used; i += THREADS) count[i] = free;
  if (args.alone)
    for (int c = 0; c < active; ++c) for (int i = thread; i < args.bins[c].bins; i += THREADS) args.out[c][i] = 0;
  __syncthreads();
  const auto tally = [&](int c, const T& loaded) {
    int bin;
    if constexpr (Args::BYTES) bin = (unsigned char)loaded;
    else if ((bin = args.bins[c](loaded)) < 0) return;
    const unsigned position = args.first[c] + bin;
    if constexpr (Cached) {
      unsigned* const mine = &count[position % COUNTERS];
      const unsigned which = position / COUNTERS;
      unsigned owner = ~0u;
      if (which < 255) {
        unsigned now = __atomic_load_n(mine, __ATOMIC_RELAXED);
        if (now == free && (now = atomicCAS(mine, free, which << 24)) == free) now = which << 24;
        owner = now >> 24;
      }
      if (owner == which) atomicAdd(mine, 1u);
      else args.add(c, bin, 1);
    } else atomicAdd(&count[(position << args.copies) + copy], 1u);
  };
  const u64 end = min((blockIdx.x + 1) * args.part, args.columns * args.rows);
  for (u64 position = blockIdx.x * args.part; position < end;) {
    const u64 row = position / args.columns, stop = min((row + 1) * args.columns, end);
    auto in = args.samples + (row * args.stride + (position - row * args.columns) * channels);
    const u64 pixels = stop - position, batches = pixels / (HISTOGRAM_BATCH * THREADS);
    for (u64 k = 0; k < batches; ++k, in += HISTOGRAM_BATCH * THREADS * channels) {
      constexpr int each = Args::PIXELS, loads = HISTOGRAM_BATCH / each;
      if constexpr (Args::WORDS) {
        unsigned loaded_words[loads];
        #pragma unroll
        for (int j = 0; j < loads; ++j) loaded_words[j] = load_word(in + (thread + j * THREADS) * (each * channels));
        #pragma unroll
        for (int j = 0; j < loads; ++j)
          #pragma unroll
          for (int e = 0; e < each; ++e)
            #pragma unroll
            for (int c = 0; c < active; ++c) tally(c, (T)(loaded_words[j] >> (e * channels + c) * 8 * sizeof(T)));
      } else {
        T loaded[loads][active];
        #pragma unroll
        for (int j = 0; j < loads; ++j)
          #pragma unroll
          for (int c = 0; c < active; ++c) loaded[j][c] = in[(thread + j * THREADS) * channels + c];
        #pragma unroll
        for (int j = 0; j < loads; ++j)
          #pragma unroll
          for (int c = 0; c < active; ++c) tally(c, loaded[j][c]);
      }
    }
    for (unsigned i = thread, left = pixels % (HISTOGRAM_BATCH * THREADS); i < left; i += THREADS)
      #pragma unroll
      for (int c = 0; c < active; ++c) tally(c, in[i * channels + c]);
    position = stop;
  }
  __syncthreads();
  for (int c = 0; c < active; ++c) {
    if constexpr (Cached) {
      for (unsigned i = thread; i < used; i += THREADS) {
        const unsigned position = (count[i] >> 24) * COUNTERS + i, sum = count[i] & ~free;
        if (sum && position >= args.first[c] && position < args.first[c + 1])
          args.add(c, position - args.first[c], sum);
      }
    } else for (unsigned i = thread; i < args.first[c + 1] - args.first[c]; i += THREADS) {
      unsigned sum = 0;
      for (int k = 0; k < 1 << args.copies; ++k) sum += count[((args.first[c] + i) << args.copies) + k];
      const int bin = Args::BYTES && sum ? args.bins[c]((T)i) : (int)i;
      if (sum && bin >= 0) args.add(c, bin, sum);
    }
  }
}
template <class S, int Channels, int Active, class C, class B>
cudaError_t histogram(void* temp, size_t& bytes, histogram_args<S, Channels, Active, C, B> args, cudaStream_t stream) {
  typedef histogram_args<S, Channels, Active, C, B> Args;
  static_assert(sizeof(C) == 4 || sizeof(C) == 8);
  if (!temp) return bytes = 1, cudaSuccess;
  int most_bins = 0;
  for (int channel = 0; channel < Active; ++channel) {
    most_bins = max(most_bins, args.bins[channel].bins);
    args.first[channel + 1] = args.first[channel] + (Args::BYTES ? 256 : args.bins[channel].bins);
  }
  if (args.stride == args.columns * Channels) args.columns *= args.rows, args.rows = 1;
  const u64 n = args.columns * args.rows;
  const auto run = [&]<bool Cached>() {
    typedef histogram_size<Cached> Size;
    args.part = min(items_per_block(n, Size::BLOCKS, Size::TILE), 1ull << 23);
    const u64 blocks = n ? (n + args.part - 1) / args.part : 0;
    args.alone = blocks == 1;
    if (!args.alone)
      for_n(most_bins, [=] __device__(u64 i) {
        for (int channel = 0; channel < Active; ++channel) if (i < args.bins[channel].bins) args.out[channel][i] = 0;
      }, stream);
    if (blocks) histogram_kernel<Cached><<<(unsigned)blocks, Size::THREADS, 0, stream>>>(args);
  };
  const unsigned counters = args.first[Active], room = histogram_size<false>::COUNTERS;
  while (args.copies < 5 && counters << (args.copies + 1) <= room) ++args.copies;
  if constexpr (!Args::BYTES) if (counters > room) return run.template operator()<true>(), launch_status();
  run.template operator()<false>();
  return launch_status();
}
}

struct DeviceHistogram {
  template <int Channels, int Active, class S, class C, class L, class N>
  static cudaError_t MultiHistogramEven(__FTL_TEMPORARY_STORAGE, S samples, C* const* hist, const int* levels,
                                        const L* lower, const L* upper, N columns, N rows, size_t row_bytes,
                                        __FTL_STREAM) {
    typedef it_value_t<S> T;
    detail::histogram_args<S, Channels, Active, C, detail::even_bins<T, L>> args{
        samples, {}, {}, (detail::u64)columns, (detail::u64)rows, row_bytes / sizeof(T)};
    for (int c = 0; c < Active; ++c) args.out[c] = hist[c], args.bins[c] = {lower[c], upper[c], levels[c] - 1};
    return detail::histogram(temp, bytes, args, stream.handle);
  }
  template <int Channels, int Active, class S, class C, class L, class N>
  static cudaError_t MultiHistogramRange(__FTL_TEMPORARY_STORAGE, S samples, C* const* hist, const int* num,
                                         const L* const* levels, N columns, N rows, size_t row_bytes, __FTL_STREAM) {
    typedef it_value_t<S> T;
    detail::histogram_args<S, Channels, Active, C, detail::range_bins<T, L>> args{
        samples, {}, {}, (detail::u64)columns, (detail::u64)rows, row_bytes / sizeof(T)};
    for (int c = 0; c < Active; ++c) args.out[c] = hist[c], args.bins[c] = {levels[c], num[c] - 1};
    return detail::histogram(temp, bytes, args, stream.handle);
  }
  template <int Channels, int Active, class S, class CA, class NA, class LA, class N>
  static cudaError_t MultiHistogramEven(__FTL_TEMPORARY_STORAGE, S samples, const CA& hist, const NA& levels,
                                        const LA& lower, const LA& upper, N pixels, __FTL_STREAM) {
    return MultiHistogramEven<Channels, Active>(temp, bytes, samples, &hist[0], &levels[0], &lower[0], &upper[0],
                                                pixels, (N)1, (size_t)0, stream);
  }
  template <int Channels, int Active, class S, class CA, class NA, class LA, class N>
  static cudaError_t MultiHistogramRange(__FTL_TEMPORARY_STORAGE, S samples, const CA& hist, const NA& num,
                                         const LA& levels, N pixels, __FTL_STREAM) {
    return MultiHistogramRange<Channels, Active>(temp, bytes, samples, &hist[0], &num[0], &levels[0], pixels, (N)1,
                                                 (size_t)0, stream);
  }
  template <class S, class C, class L, class N>
  static cudaError_t HistogramEven(__FTL_TEMPORARY_STORAGE, S samples, C* hist, int levels, L lower, L upper, N n,
                                   __FTL_STREAM) {
    return MultiHistogramEven<1, 1>(temp, bytes, samples, &hist, &levels, &lower, &upper, n, (N)1, (size_t)0, stream);
  }
  template <class S, class C, class L, class N>
  static cudaError_t HistogramEven(__FTL_TEMPORARY_STORAGE, S samples, C* hist, int levels, L lower, L upper, N columns,
                                   N rows, size_t row_bytes, __FTL_STREAM) {
    return MultiHistogramEven<1, 1>(temp, bytes, samples, &hist, &levels, &lower, &upper, columns, rows, row_bytes,
                                    stream);
  }
  template <class S, class C, class L, class N>
  static cudaError_t HistogramRange(__FTL_TEMPORARY_STORAGE, S samples, C* hist, int num, const L* levels, N n,
                                    __FTL_STREAM) {
    return MultiHistogramRange<1, 1>(temp, bytes, samples, &hist, &num, &levels, n, (N)1, (size_t)0, stream);
  }
  template <class S, class C, class L, class N>
  static cudaError_t HistogramRange(__FTL_TEMPORARY_STORAGE, S samples, C* hist, int num, const L* levels, N columns,
                                    N rows, size_t row_bytes, __FTL_STREAM) {
    return MultiHistogramRange<1, 1>(temp, bytes, samples, &hist, &num, &levels, columns, rows, row_bytes, stream);
  }
};

namespace detail {

enum { SEGMENT_THREADS = 256, SEGMENT_SMALL = 128 };
__FTL_CUB unsigned segments_per_block(u64 segments) {
  return segments < 4096 * SEGMENT_THREADS ? (unsigned)((segments + 4095) / 4096) : SEGMENT_THREADS;
}
inline unsigned segment_blocks(u64 segments) { return block_count(segments, segments_per_block(segments), 1u << 30); }
template <class A, class I, class B, class E, class Op, class Out> struct segment_args {
  I in;
  B begin;
  E end;
  Op op;
  Out out;
  maybe<A> init;
  u64 segments;
  unsigned cuts;
  maybe<A>* parts;
  __device__ __forceinline__ void done(u64 piece, const maybe<A>& x) {
    if (parts) parts[piece] = x;
    else if (const maybe<A> all = join(init, x, op); true) out(piece, all.v, all.has);
  }
};
template <class A, class I, class B, class E, class Op, class Out>
static __global__ void segment_reduce_kernel(segment_args<A, I, B, E, Op, Out> args) {
  __shared__ i64 bound[SEGMENT_THREADS][3];
  const u64 pieces = args.segments * args.cuts;
  const unsigned each = segments_per_block(pieces), thread = threadIdx.x;
  const u64 first = (u64)blockIdx.x * each;
  if (thread < each) {
    i64 from = 0, at = 0, to = 0;
    if (const u64 piece = first + thread; piece < pieces) {
      const u64 segment = piece / args.cuts;
      from = at = args.begin[segment], to = args.end[segment];
      if (args.cuts > 1 && to > from) {
        const i64 step = ((to - from) / args.cuts / REDUCE_TILE + 1) * REDUCE_TILE;
        at = from + (i64)(piece % args.cuts) * step;
        if (at + step < to) to = at + step;
      }
      if (to - at <= SEGMENT_SMALL) {
        maybe<A> sum{A{}, false};
        for (; at < to; ++at) sum = join(sum, maybe<A>{args.in(at, from), true}, args.op);
        args.done(piece, sum);
      }
    }
    bound[thread][0] = from, bound[thread][1] = at, bound[thread][2] = to;
  }
  __syncthreads();
  for (unsigned k = 0; k < each; ++k) {
    const i64 from = bound[k][0], to = bound[k][2];
    if (bound[k][1] >= to) continue;
    maybe<A> sum{A{}, false};
    for (i64 i = bound[k][1] + thread; i < to; i += SEGMENT_THREADS)
      sum = join(sum, maybe<A>{args.in(i, from), true}, args.op);
    sum = reduce_block(sum, args.op);
    if (thread == 0) args.done(first + k, sum);
    __syncthreads();
  }
}
template <class A, class Op, class Out>
static __global__ void segment_end_kernel(const maybe<A>* parts, unsigned cuts, Op op, Out out, maybe<A> init) {
  maybe<A> x{A{}, false};
  for (unsigned i = threadIdx.x; i < cuts; i += SEGMENT_THREADS) x = join(x, parts[(u64)blockIdx.x * cuts + i], op);
  x = join(init, reduce_block(x, op), op);
  if (threadIdx.x == 0) out(blockIdx.x, x.v, x.has);
}
template <class A, class I> struct segment_read {
  I in;
  __device__ A operator()(i64 i, i64) { return (A)in[i]; }
};
template <class I> struct segment_read_arg {
  I in;
  __device__ auto operator()(i64 i, i64 first) { return KeyValuePair<int, it_value_t<I>>{(int)(i - first), in[i]}; }
};
template <class O> struct segment_write {
  O out;
  template <class A> __device__ void operator()(u64 g, const A& v, bool any) { if (any) out[g] = v; }
};
template <class O, class A> struct segment_write_arg {
  O out;
  A empty;
  __device__ void operator()(u64 g, const A& v, bool any) { write_arg<O, A>{out + g, empty}(v, any); }
};
template <class A, class In, class B, class E, class Op, class Out>
cudaError_t segment_reduce(void* temp, size_t& bytes, In in, Out out, B begin, E end, u64 segments, Op op,
                           maybe<A> init, cudaStream_t stream) {
  const unsigned cuts = segments && segments <= 512 ? 1024 / (unsigned)segments : 1;
  const size_t part_bytes = cuts > 1 ? segments * cuts * sizeof(maybe<A>) : 0;
  void* areas[1];
  if (cudaError_t e = AliasTemporaries(temp, bytes, areas, {part_bytes}); e || !temp || !segments) return e;
  maybe<A>* const parts = cuts > 1 ? (maybe<A>*)areas[0] : nullptr;
  segment_reduce_kernel<A, In, B, E, Op, Out><<<segment_blocks(segments * cuts), SEGMENT_THREADS, 0, stream>>>(
      {in, begin, end, op, out, init, segments, cuts, parts});
  if (parts)
    segment_end_kernel<A, Op, Out><<<(unsigned)segments, SEGMENT_THREADS, 0, stream>>>(parts, cuts, op, out, init);
  return launch_status();
}
template <class A, class I, class O, class B, class E, class Op> struct segment_scan_args {
  I in;
  O out;
  B begin;
  E end;
  Op op;
  maybe<A> init;
  u64 segments;
  bool inclusive;
};
template <class A, class I, class O, class B, class E, class Op>
static __global__ void segment_scan_kernel(segment_scan_args<A, I, O, B, E, Op> args) {
  constexpr int items = 8, tile = items * SCAN_THREADS;
  __shared__ slot<A> shared_total;
  const unsigned each = segments_per_block(args.segments), thread = threadIdx.x;
  const u64 mine = (u64)blockIdx.x * each;
  const auto write = [&](i64 i, maybe<A> before, const A& v) {
    const maybe<A> after = join(before, maybe<A>{v, true}, args.op);
    args.out[i] = args.inclusive ? after.v : before.v;
    return after;
  };
  if (thread < each && mine + thread < args.segments) {
    i64 i = args.begin[mine + thread];
    const i64 end = args.end[mine + thread];
    maybe<A> x = args.init;
    if (end - i <= SEGMENT_SMALL) for (; i < end; ++i) x = write(i, x, args.in[i]);
  }
  for (u64 segment = mine; segment < mine + each && segment < args.segments; ++segment) {
    const i64 begin = args.begin[segment], end = args.end[segment];
    if (end - begin <= SEGMENT_SMALL) continue;
    maybe<A> carry = args.init;
    for (i64 at = begin; at < end; at += tile) {
      const i64 first = at + thread * items;
      const int run = first >= end ? 0 : end - first < items ? (int)(end - first) : items;
      A item[items], sum{}, total;
      repeat_unrolled<items>(run, [&](int k) {
        item[k] = args.in[first + k];
        sum = k ? (A)args.op(sum, item[k]) : item[k];
      });
      maybe<A> x{scan_block(sum, run > 0, args.op, total), thread != 0};
      if (thread == SCAN_THREADS - 1) shared_total.get() = total;
      if (run) x = join(carry, x, args.op);
      repeat_unrolled<items>(run, [&](int k) { x = write(first + k, x, item[k]); });
      __syncthreads();
      if (at + tile < end) carry = join(carry, maybe<A>{shared_total.get(), true}, args.op);
      __syncthreads();
    }
  }
}

template <class K> __device__ auto sort_bits(K k, int begin, int end) {
  typedef std::conditional_t<sizeof(K) == 4, unsigned, u64> Word;
  typedef std::conditional_t<sizeof(K) == 1, unsigned char,
                             std::conditional_t<sizeof(K) == 2, unsigned short, Word>> U;
  U bits = __builtin_bit_cast(U, k);
  constexpr U top = (U)((U)1 << (sizeof(U) * 8 - 1));
  if constexpr (!std::is_integral_v<K>) bits = bits == top ? top : bits & top ? (U)~bits : (U)(bits | top);
  else if constexpr (std::is_signed_v<K>) bits ^= top;
  if (end < (int)sizeof(U) * 8) bits = (U)(bits & (((U)1 << end) - 1));
  return (U)(bits >> begin);
}
template <class T> __device__ u64 first_above(const T* sums, u64 n, u64 x) {
  u64 low = 0, high = n;
  while (low < high) {
    const u64 middle = (low + high) / 2;
    if (sums[middle] <= x) low = middle + 1;
    else high = middle;
  }
  return low;
}
struct segment_order {
  int begin, end;
  bool descending;
  template <class K> __device__ auto operator()(unsigned segment, const K& key) const {
    typedef std::conditional_t<sizeof(K) <= 4, u64, unsigned __int128> Item;
    const auto bits = sort_bits(key, begin, end);
    return (Item)segment << sizeof(K) * 8 | (descending ? (decltype(bits))~bits : bits);
  }
};
template <class K> using segment_number = decltype(segment_order()(0u, K()));
template <class K> using segment_tile = merge_tile<segment_number<K>, tile_items(sizeof(segment_number<K>)), true>;
enum { SEGMENT_POSITION = 12 };
template <class K> using segment_positions = merge_tile<segment_number<K>, segment_tile<K>::ITEMS, false>;
template <class K, class V, class B, class E>
static __launch_bounds__(SEGMENT_THREADS, 4) __global__ void segment_sort_kernel(
    const K* keys_in, K* keys_out, const V* values_in, V* values_out, u64 segments, unsigned each, B from, E to,
    segment_order number, u64* ends) {
  constexpr bool pairs = !__is_same(V, NullType);
  typedef segment_positions<K> Tile;
  typedef decltype(sort_bits(K(), 0, 0)) Bits;
  __shared__ Tile tile;
  __shared__ i64 bound[SEGMENT_THREADS][2];
  __shared__ unsigned before[SEGMENT_THREADS + 1], warps[SEGMENT_THREADS / 32];
  __shared__ unsigned longest;
  const unsigned thread = threadIdx.x;
  const u64 own_segment = (u64)blockIdx.x * each + thread;
  const i64 own_begin = thread < each && own_segment < segments ? from[own_segment] : 0;
  const i64 own_end = thread < each && own_segment < segments ? to[own_segment] : 0;
  const bool in_tile = own_end > own_begin && own_end - own_begin <= Tile::SIZE;
  const unsigned own_length = in_tile ? (unsigned)(own_end - own_begin) : 0;
  if (ends && thread < each && own_segment < segments) {
    const u64 tiles = own_end - own_begin > Tile::SIZE ? (own_end - own_begin + Tile::SIZE - 1) / Tile::SIZE : 0;
    ends[own_segment] = tiles;
    if (tiles) atomicMax(&ends[segments], tiles);
  }
  number_less less;
  if (thread == 0) longest = 0;
  bound[thread][0] = own_begin, bound[thread][1] = own_end;
  before[thread] = sum_before(own_length, warps);
  atomicMax(&longest, own_length);
  if (thread == SEGMENT_THREADS - 1) before[SEGMENT_THREADS] = before[thread] + own_length;
  __syncthreads();
  if (!longest) return;
  const auto last_at_most = [&](unsigned x) { return (unsigned)first_above(before, each + 1, x) - 1; };
  const auto position = [](const segment_number<K>& x) { return (int)(x & ((1 << SEGMENT_POSITION) - 1)); };
  const bool alone = longest <= Tile::ITEMS;
  for (unsigned k = 0; k < each;) {
    const unsigned start = alone ? 0 : before[k], next = alone ? each : last_at_most(start + Tile::SIZE);
    const int own = (int)(before[next] - start);
    k = next;
    if (!own) continue;
    const int mine = thread * Tile::ITEMS;
    const int run = alone ? (int)own_length : own - mine < Tile::ITEMS ? own - mine : Tile::ITEMS;
    unsigned segment_index = alone ? thread : run > 0 ? last_at_most(start + mine) : 0;
    segment_number<K> key[Tile::ITEMS] = {};
    i64 begin = own_begin;
    int below = alone ? 0 : mine;
    asm volatile("" : "+r"(begin), "+r"(below));
    #pragma unroll
    for (int r = 0; r < Tile::ITEMS; ++r) if (r < run) {
      i64 from = begin + r;
      if (!alone) {
        while (before[segment_index + 1] <= start + mine + r) ++segment_index;
        from = bound[segment_index][0] + (start + mine + r - before[segment_index]);
      }
      key[r] = (segment_number<K>)segment_index << sizeof(K) * 8 | __builtin_bit_cast(Bits, keys_in[from]);
    }
    #pragma unroll
    for (int r = 0; r < Tile::ITEMS; ++r) if (r < run) {
      const unsigned segment = (unsigned)(key[r] >> sizeof(K) * 8);
      key[r] = number(segment, __builtin_bit_cast(K, (Bits)key[r])) << SEGMENT_POSITION | (below + r);
    }
    Tile::sort_run(key, run, alone ? longest : Tile::ITEMS);
    if (alone) {
      const auto move = [&](const auto* in, auto* out) {
        std::remove_cvref_t<decltype(*in)> x[Tile::ITEMS] = {};
        #pragma unroll
        for (int r = 0; r < Tile::ITEMS; ++r) if (r < run) x[r] = in[own_begin + position(key[r])];
        #pragma unroll
        for (int r = 0; r < Tile::ITEMS; ++r) if (r < run) out[own_begin + r] = x[r];
      };
      move(keys_in, keys_out);
      if constexpr (pairs) move(values_in, values_out);
      return;
    }
    #pragma unroll
    for (int r = 0; r < Tile::ITEMS; ++r) if (r < run) tile.keys()[mine + r] = key[r];
    tile.merge_runs(own, less, longest);
    tile.each(own, [&](int i) {
      const unsigned segment = (unsigned)(tile.keys()[i] >> (sizeof(K) * 8 + SEGMENT_POSITION));
      const i64 shift = bound[segment][0] + start - before[segment], from = shift + position(tile.keys()[i]);
      keys_out[shift + i] = keys_in[from];
      if constexpr (pairs) values_out[shift + i] = values_in[from];
    });
    __syncthreads();
  }
}
template <class K, class V, class B, class E>
static __launch_bounds__(SEGMENT_THREADS, 4) __global__ void long_segment_kernel(
    const K* keys_in, K* keys_out, const V* values_in, V* values_out, K* keys_other, V* values_other, u64 segments,
    B from, E to, segment_order number, const u64* ends, u64 width) {
  constexpr bool pairs = !__is_same(V, NullType);
  typedef segment_tile<K> Tile;
  __shared__ Tile shared_tile;
  __shared__ u64 segment, split[2];
  number_less less;
  if (width >= ends[segments] * Tile::SIZE) return;
  for (u64 tile = blockIdx.x; tile < ends[segments - 1]; tile += gridDim.x) {
    __syncthreads();
    if (threadIdx.x == 0) segment = first_above(ends, segments, tile);
    __syncthreads();
    const u64 current = segment, first = (tile - (current ? ends[current - 1] : 0)) * Tile::SIZE;
    const u64 length = to[current] - from[current];
    if (width >= length) continue;
    const i64 segment_begin = from[current];
    bool here = true;
    for (u64 w = width ? width : Tile::SIZE; w < length; w *= 2) here = !here;
    K* const keys_from = (here ? keys_out : keys_other) + segment_begin;
    V* const values_from = pairs ? (here ? values_out : values_other) + segment_begin : nullptr;
    if (!width) {
      const int own = length - first < (u64)Tile::SIZE ? (int)(length - first) : (int)Tile::SIZE;
      shared_tile.each(own, [&](int i) {
        shared_tile.keys()[i] = number(0, keys_in[segment_begin + first + i]) << SEGMENT_POSITION | i;
      });
      __syncthreads();
      ((segment_positions<K>&)shared_tile).sort(own, less);
      const auto source = [&](int i) {
        return segment_begin + first + (int)(shared_tile.keys()[i] & ((1 << SEGMENT_POSITION) - 1));
      };
      const auto place = [&](int i) { return first + i; };
      shared_tile.move(own, keys_in, source, keys_from, place);
      if constexpr (pairs) shared_tile.move(own, values_in, source, values_from, place);
      continue;
    }
    K* const keys_to = (here ? keys_other : keys_out) + segment_begin;
    V* const values_to = pairs ? (here ? values_other : values_out) + segment_begin : nullptr;
    const merge_pass pass{length, width, false};
    const auto item = [&](const K& key) { return number(0, key); };
    const auto key_less = [&](const K& a, const K& b) { return item(a) < item(b); };
    if (threadIdx.x < 2) {
      const u64 cut = first + threadIdx.x * Tile::SIZE;
      split[threadIdx.x] = cut < length ? pass.split(keys_from, keys_from, cut, key_less) : 0;
    }
    __syncthreads();
    const merged result = merge_step(shared_tile, pass, keys_from, keys_from, first, split[0], split[1], less, item);
    const auto source = [&](int i) { return result.from(shared_tile, i); };
    const auto place = [&](int i) { return first + i; };
    shared_tile.move(result.own, keys_from, source, keys_to, place);
    if constexpr (pairs) shared_tile.move(result.own, values_from, source, values_to, place);
  }
}
template <class K, class V, class N, class S, class B, class E>
cudaError_t sort_segments(void* temp, size_t& bytes, const K* keys_in, K* keys_out, const V* values_in, V* values_out,
                          N items, S segments, B from, E to, int begin, int end, bool descending, cudaStream_t stream) {
  enum { SIZE = segment_tile<K>::SIZE };
  const bool one_tile = (u64)items <= SIZE;
  void* areas[4];
  size_t scan_bytes = 0;
  const auto count = [&](void* t, u64* ends) {
    return scan<u64>(t, scan_bytes, read_item<u64*>{ends}, write_after<u64*>{ends}, segments, Sum{},
                     maybe<u64>{0, true}, stream);
  };
  if (!one_tile) count(nullptr, nullptr);
  const size_t key_bytes = one_tile ? 0 : items * sizeof(K), value_bytes = one_tile ? 0 : items * value_size<V>;
  const size_t end_bytes = one_tile ? 0 : (segments + 1) * sizeof(u64);
  if (cudaError_t e = AliasTemporaries(temp, bytes, areas, {key_bytes, value_bytes, end_bytes, scan_bytes}); e || !temp)
    return e;
  if (segments <= 0) return cudaSuccess;
  u64* const ends = one_tile ? nullptr : (u64*)areas[2];
  if (ends)
    if (cudaError_t e = cudaMemsetAsync(ends + segments, 0, sizeof(u64), stream)) return e;
  const u64 each = std::max((u64)1, std::min({(u64)SEGMENT_THREADS, ((u64)segments + 255) / 256,
                                              (u64)segments * SIZE / std::max((u64)items, (u64)1)}));
  segment_sort_kernel<K, V, B, E><<<block_count(segments, each, 1u << 30), SEGMENT_THREADS, 0, stream>>>(
      keys_in, keys_out, values_in, values_out, (u64)segments, (unsigned)each, from, to, {begin, end, descending},
      ends);
  if (one_tile) return launch_status();
  if (cudaError_t e = count(areas[3], ends)) return e;
  const u64 most_tiles = (u64)items / SIZE + std::min((u64)segments, (u64)items / SIZE);
  if (most_tiles >> 31) return cudaErrorInvalidValue;
  const u64 blocks = std::min(most_tiles, (u64)(items / segments < 128 ? 2048 : 8192));
  for (u64 width = 0; width < (u64)items; width = width ? width * 2 : SIZE)
    long_segment_kernel<K, V, B, E><<<(unsigned)blocks, SEGMENT_THREADS, 0, stream>>>(
        keys_in, keys_out, values_in, values_out, (K*)areas[0], (V*)areas[1], (u64)segments, from, to,
        {begin, end, descending}, ends, width);
  return launch_status();
}
}

struct DeviceSegmentedRadixSort {
#define __FTL_SORT(Suffix, Descending) \
  template <class K, class V, class N, class S, class B, class E> \
  static cudaError_t SortPairs##Suffix(__FTL_TEMPORARY_STORAGE, const K* keys_in, K* keys_out, const V* values_in, \
      V* values_out, N items, S segments, B from, E to, int begin = 0, int end = sizeof(K) * 8, __FTL_STREAM) { \
    return detail::sort_segments(temp, bytes, keys_in, keys_out, values_in, values_out, items, segments, from, to, \
                                 begin, end, Descending, stream.handle); \
  } \
  template <class K, class N, class S, class B, class E> \
  static cudaError_t SortKeys##Suffix(__FTL_TEMPORARY_STORAGE, const K* keys_in, K* keys_out, N items, S segments, \
                                      B from, E to, int begin = 0, int end = sizeof(K) * 8, __FTL_STREAM) { \
    return detail::sort_segments(temp, bytes, keys_in, keys_out, (const NullType*)nullptr, (NullType*)nullptr, items, \
                                 segments, from, to, begin, end, Descending, stream.handle); \
  } \
  template <class K, class V, class N, class S, class B, class E> \
  static cudaError_t SortPairs##Suffix(__FTL_TEMPORARY_STORAGE, DoubleBuffer<K>& k, DoubleBuffer<V>& v, N items, \
      S segments, B from, E to, int begin = 0, int end = sizeof(K) * 8, __FTL_STREAM) { \
    const cudaError_t e = detail::sort_segments(temp, bytes, k.Current(), k.Alternate(), v.Current(), v.Alternate(), \
                                                items, segments, from, to, begin, end, Descending, stream.handle); \
    if (temp && !e) k.selector ^= 1, v.selector ^= 1; \
    return e; \
  } \
  template <class K, class N, class S, class B, class E> \
  static cudaError_t SortKeys##Suffix(__FTL_TEMPORARY_STORAGE, DoubleBuffer<K>& k, N items, S segments, B from, E to, \
                                      int begin = 0, int end = sizeof(K) * 8, __FTL_STREAM) { \
    const cudaError_t e = detail::sort_segments(temp, bytes, k.Current(), k.Alternate(), (const NullType*)nullptr, \
        (NullType*)nullptr, items, segments, from, to, begin, end, Descending, stream.handle); \
    if (temp && !e) k.selector ^= 1; \
    return e; \
  }
  __FTL_SORT(, false)
  __FTL_SORT(Descending, true)
#undef __FTL_SORT
};

struct DeviceSegmentedSort {
#define __FTL_SORT(Name, Of) \
  template <class K, class V, class N, class S, class B, class E> \
  static cudaError_t Name(__FTL_TEMPORARY_STORAGE, const K* keys_in, K* keys_out, const V* values_in, V* values_out, \
                          N items, S segments, B from, E to, __FTL_STREAM) { \
    return DeviceSegmentedRadixSort::Of(temp, bytes, keys_in, keys_out, values_in, values_out, items, segments, from, \
                                        to, 0, sizeof(K) * 8, stream); \
  } \
  template <class K, class V, class N, class S, class B, class E> \
  static cudaError_t Name(__FTL_TEMPORARY_STORAGE, DoubleBuffer<K>& k, DoubleBuffer<V>& v, N items, S segments, \
                          B from, E to, __FTL_STREAM) { \
    return DeviceSegmentedRadixSort::Of(temp, bytes, k, v, items, segments, from, to, 0, sizeof(K) * 8, stream); \
  }
#define __FTL_KEYS(Name, Of) \
  template <class K, class N, class S, class B, class E> \
  static cudaError_t Name(__FTL_TEMPORARY_STORAGE, const K* keys_in, K* keys_out, N items, S segments, B from, E to, \
                          __FTL_STREAM) { \
    return DeviceSegmentedRadixSort::Of(temp, bytes, keys_in, keys_out, items, segments, from, to, 0, sizeof(K) * 8, \
                                        stream); \
  } \
  template <class K, class N, class S, class B, class E> \
  static cudaError_t Name(__FTL_TEMPORARY_STORAGE, DoubleBuffer<K>& k, N items, S segments, B from, E to, \
                          __FTL_STREAM) { \
    return DeviceSegmentedRadixSort::Of(temp, bytes, k, items, segments, from, to, 0, sizeof(K) * 8, stream); \
  }
  __FTL_SORT(SortPairs, SortPairs) __FTL_SORT(SortPairsDescending, SortPairsDescending)
  __FTL_SORT(StableSortPairs, SortPairs) __FTL_SORT(StableSortPairsDescending, SortPairsDescending)
  __FTL_KEYS(SortKeys, SortKeys) __FTL_KEYS(SortKeysDescending, SortKeysDescending)
  __FTL_KEYS(StableSortKeys, SortKeys) __FTL_KEYS(StableSortKeysDescending, SortKeysDescending)
#undef __FTL_SORT
#undef __FTL_KEYS
};

struct DeviceSegmentedReduce {
  template <class I, class O, class B, class E, class N, class Op, class T>
  static cudaError_t Reduce(__FTL_TEMPORARY_STORAGE, I in, O out, N segments, B begin, E end, Op op, T init,
                            __FTL_STREAM) {
    typedef accumulator_t<Op, it_value_t<I>, T> A;
    return detail::segment_reduce<A>(temp, bytes, detail::segment_read<A, detail::raw_t<I>>{detail::raw(in)},
                                     detail::segment_write<O>{out}, begin, end, segments, op,
                                     detail::maybe<A>{(A)init, true}, stream.handle);
  }
  template <class I, class O, class B, class E, class N>
  static cudaError_t Sum(__FTL_TEMPORARY_STORAGE, I in, O out, N segments, B begin, E end, __FTL_STREAM) {
    return Reduce(temp, bytes, in, out, segments, begin, end, cub::Sum{}, it_value_t<O>{}, stream);
  }
  template <class I, class O, class B, class E, class N>
  static cudaError_t Min(__FTL_TEMPORARY_STORAGE, I in, O out, N segments, B begin, E end, __FTL_STREAM) {
    return Reduce(temp, bytes, in, out, segments, begin, end, cub::Min{}, std::numeric_limits<it_value_t<I>>::max(),
                  stream);
  }
  template <class I, class O, class B, class E, class N>
  static cudaError_t Max(__FTL_TEMPORARY_STORAGE, I in, O out, N segments, B begin, E end, __FTL_STREAM) {
    return Reduce(temp, bytes, in, out, segments, begin, end, cub::Max{}, std::numeric_limits<it_value_t<I>>::lowest(),
                  stream);
  }
#define __FTL_SEGMENTED_ARG(Name, Limit) \
  template <class I, class O, class B, class E, class N> \
  static cudaError_t Name(__FTL_TEMPORARY_STORAGE, I in, O out, N segments, B begin, E end, __FTL_STREAM) { \
    typedef KeyValuePair<int, it_value_t<I>> A; \
    const detail::segment_write_arg<O, A> write{out, {1, std::numeric_limits<it_value_t<I>>::Limit()}}; \
    return detail::segment_reduce<A>(temp, bytes, detail::segment_read_arg<I>{in}, write, begin, end, segments, \
                                     cub::Name{}, detail::maybe<A>{A{}, false}, stream.handle); \
  }
  __FTL_SEGMENTED_ARG(ArgMin, max)
  __FTL_SEGMENTED_ARG(ArgMax, lowest)
#undef __FTL_SEGMENTED_ARG
};

struct DeviceSegmentedScan {
  template <class A, class I, class O, class B, class E, class N, class Op>
  static cudaError_t run(__FTL_TEMPORARY_STORAGE, I in, O out, B begin, E end, N segments, Op op, detail::maybe<A> init,
                         bool inclusive, cudaStream_t stream) {
    if (!temp) return bytes = 1, cudaSuccess;
    if (segments)
      detail::segment_scan_kernel<A, I, O, B, E, Op><<<detail::segment_blocks(segments), detail::SCAN_THREADS, 0,
                                                       stream>>>(
          {in, out, begin, end, op, init, (detail::u64)segments, inclusive});
    return detail::launch_status();
  }
  template <class I, class O, class B, class E, class N, class Op, class T>
  static cudaError_t ExclusiveSegmentedScan(__FTL_TEMPORARY_STORAGE, I in, O out, B begin, E end, N segments, Op op,
                                            T init, __FTL_STREAM) {
    typedef accumulator_t<Op, it_value_t<I>, T> A;
    return run<A>(temp, bytes, in, out, begin, end, segments, op, {(A)init, true}, false, stream.handle);
  }
  template <class I, class O, class B, class E, class N, class Op>
  static cudaError_t InclusiveSegmentedScan(__FTL_TEMPORARY_STORAGE, I in, O out, B begin, E end, N segments, Op op,
                                            __FTL_STREAM) {
    typedef accumulator_t<Op, it_value_t<I>> A;
    return run<A>(temp, bytes, in, out, begin, end, segments, op, {A{}, false}, true, stream.handle);
  }
  template <class I, class O, class B, class E, class N, class Op, class T>
  static cudaError_t InclusiveSegmentedScanInit(__FTL_TEMPORARY_STORAGE, I in, O out, B begin, E end, N segments, Op op,
                                                T init, __FTL_STREAM) {
    typedef accumulator_t<Op, it_value_t<I>, T> A;
    return run<A>(temp, bytes, in, out, begin, end, segments, op, {(A)init, true}, true, stream.handle);
  }
  template <class I, class O, class B, class E, class N>
  static cudaError_t ExclusiveSegmentedSum(__FTL_TEMPORARY_STORAGE, I in, O out, B begin, E end, N segments,
                                           __FTL_STREAM) {
    return ExclusiveSegmentedScan(temp, bytes, in, out, begin, end, segments, Sum{}, it_value_t<I>{}, stream);
  }
  template <class I, class O, class B, class E, class N>
  static cudaError_t InclusiveSegmentedSum(__FTL_TEMPORARY_STORAGE, I in, O out, B begin, E end, N segments,
                                           __FTL_STREAM) {
    return InclusiveSegmentedScan(temp, bytes, in, out, begin, end, segments, Sum{}, stream);
  }
};

struct DeviceFind {
  template <class I, class O, class P, class N>
  static cudaError_t FindIf(__FTL_TEMPORARY_STORAGE, I in, O out, P p, N n, __FTL_STREAM) {
    typedef detail::i64 A;
    const auto read = [=] __device__(detail::u64 i) mutable -> A { return p(in[i]) ? (A)i : (A)n; };
    return detail::reduce<A>(temp, bytes, read, detail::write_result<O>{out}, n, cub::Min{},
                             detail::maybe<A>{(A)n, true}, stream.handle);
  }
  template <bool Upper, class R, class V, class O, class C>
  static cudaError_t bound(__FTL_TEMPORARY_STORAGE, R range, detail::u64 nr, V values, detail::u64 nv, O out, C less,
                           cudaStream_t stream) {
    if (!temp) return bytes = 1, cudaSuccess;
    return detail::for_n(nv, [=] __device__(detail::u64 i) mutable {
      const auto v = values[i];
      detail::u64 low = 0, high = nr;
      while (low < high) {
        const detail::u64 middle = (low + high) / 2;
        if (Upper ? !less(v, range[middle]) : (bool)less(range[middle], v)) low = middle + 1;
        else high = middle;
      }
      out[i] = low;
    }, stream);
  }
  template <class R, class NR, class V, class NV, class O, class C>
  static cudaError_t LowerBound(__FTL_TEMPORARY_STORAGE, R range, NR nr, V values, NV nv, O out, C less, __FTL_STREAM) {
    return bound<false>(temp, bytes, range, nr, values, nv, out, less, stream.handle);
  }
  template <class R, class NR, class V, class NV, class O, class C>
  static cudaError_t UpperBound(__FTL_TEMPORARY_STORAGE, R range, NR nr, V values, NV nv, O out, C less, __FTL_STREAM) {
    return bound<true>(temp, bytes, range, nr, values, nv, out, less, stream.handle);
  }
};

struct DeviceAdjacentDifference {
  template <class I, class O, class N, class Op = Difference>
  static cudaError_t SubtractLeftCopy(__FTL_TEMPORARY_STORAGE, I in, O out, N n, Op op = {}, __FTL_STREAM) {
    if (!temp) return bytes = 1, cudaSuccess;
    return detail::for_n(n, [=] __device__(detail::u64 i) mutable {
      if (i) out[i] = op(in[i], in[i - 1]);
      else out[i] = in[i];
    }, stream.handle);
  }
  template <class I, class O, class N, class Op = Difference>
  static cudaError_t SubtractRightCopy(__FTL_TEMPORARY_STORAGE, I in, O out, N n, Op op = {}, __FTL_STREAM) {
    if (!temp) return bytes = 1, cudaSuccess;
    return detail::for_n(n, [=] __device__(detail::u64 i) mutable {
      if (i + 1 < (detail::u64)n) out[i] = op(in[i], in[i + 1]);
      else out[i] = in[i];
    }, stream.handle);
  }
  template <bool Left, class I, class N, class Op>
  static cudaError_t in_place(__FTL_TEMPORARY_STORAGE, I io, N n, Op op, detail::stream_argument stream) {
    typedef it_value_t<I> T;
    void* areas[1];
    if (cudaError_t e = AliasTemporaries(temp, bytes, areas, {n * sizeof(T)}); e || !temp) return e;
    T* copy = (T*)areas[0];
    detail::for_n(n, [=] __device__(detail::u64 i) mutable { copy[i] = io[i]; }, stream.handle);
    return Left ? SubtractLeftCopy(temp, bytes, copy, io, n, op, stream)
                : SubtractRightCopy(temp, bytes, copy, io, n, op, stream);
  }
  template <class I, class N, class Op = Difference>
  static cudaError_t SubtractLeft(__FTL_TEMPORARY_STORAGE, I io, N n, Op op = {}, __FTL_STREAM) {
    return in_place<true>(temp, bytes, io, n, op, stream);
  }
  template <class I, class N, class Op = Difference>
  static cudaError_t SubtractRight(__FTL_TEMPORARY_STORAGE, I io, N n, Op op = {}, __FTL_STREAM) {
    return in_place<false>(temp, bytes, io, n, op, stream);
  }
};

}
