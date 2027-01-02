// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "block.h"
#include "device.h"

namespace cub {

template <class T, class O = ptrdiff_t> class TexObjInputIterator {
  const T* at_ = nullptr;

 public:
  typedef T value_type;
  typedef O difference_type;
  typedef const T* pointer;
  typedef T reference;
  __FTL_CUB TexObjInputIterator() {}
  template <class Q> cudaError_t BindTexture(Q* p, size_t = (size_t)-1, size_t offset = 0) {
    return at_ = (const T*)((const char*)p + offset), cudaSuccess;
  }
  cudaError_t UnbindTexture() { return at_ = nullptr, cudaSuccess; }
  __FTL_CUB T operator*() const { return *at_; }
  template <class D> __FTL_CUB T operator[](D n) const { return at_[n]; }
  __FTL_CUB_ITERATOR(TexObjInputIterator, at_)
};

template <class O = ptrdiff_t> class DiscardOutputIterator {
  O at_;
  struct Nowhere {
    template <class T> __FTL_CUB const Nowhere& operator=(const T&) const { return *this; }
  };

 public:
  typedef void value_type;
  typedef O difference_type;
  typedef void* pointer;
  typedef Nowhere reference;
  __FTL_CUB DiscardOutputIterator(O at = 0) : at_(at) {}
  __FTL_CUB Nowhere operator*() const { return {}; }
  template <class D> __FTL_CUB Nowhere operator[](D) const { return {}; }
  __FTL_CUB_ITERATOR(DiscardOutputIterator, at_)
};

template <CacheStoreModifier M, class T, class O = ptrdiff_t> class CacheModifiedOutputIterator {
  T* at_;

 public:
  typedef void value_type;
  typedef O difference_type;
  typedef void pointer;
  typedef T& reference;
  template <class Q> __FTL_CUB CacheModifiedOutputIterator(Q* p) : at_((T*)p) {}
  __FTL_CUB T& operator*() const { return *at_; }
  template <class D> __FTL_CUB T& operator[](D n) const { return at_[n]; }
  __FTL_CUB_ITERATOR(CacheModifiedOutputIterator, at_)
};

template <class A, class B, class Offset, class Point>
__FTL_CUB void MergePathSearch(Offset diagonal, A a, B b, Offset a_len, Offset b_len, Point& at) {
  Offset low = diagonal > b_len ? diagonal - b_len : 0, high = diagonal < a_len ? diagonal : a_len;
  while (low < high) {
    const Offset middle = (low + high) >> 1;
    if (a[middle] <= b[diagonal - middle - 1]) low = middle + 1;
    else high = middle;
  }
  at.x = low, at.y = diagonal - low;
}
template <class I, class Offset, class T> __device__ __forceinline__ Offset LowerBound(I in, Offset n, T v) {
  Offset at = 0;
  while (n > 0) {
    const Offset half = n >> 1;
    if (in[at + half] < v) at += half + 1, n -= half + 1;
    else n = half;
  }
  return at;
}
template <class I, class Offset, class T> __device__ __forceinline__ Offset UpperBound(I in, Offset n, T v) {
  Offset at = 0;
  while (n > 0) {
    const Offset half = n >> 1;
    if (v < in[at + half]) n = half;
    else at += half + 1, n -= half + 1;
  }
  return at;
}

template <class K, class V, class Less, int N>
__device__ __forceinline__ void StableOddEvenSort(K (&k)[N], V (&v)[N], Less less) {
  for (int round = 0; round < N; ++round)
    for (int i = round & 1; i + 1 < N; i += 2)
      if (less(k[i + 1], k[i])) {
        const K key = k[i];
        k[i] = k[i + 1], k[i + 1] = key;
        if constexpr (!std::is_same_v<V, NullType>) {
          const V value = v[i];
          v[i] = v[i + 1], v[i + 1] = value;
        }
      }
}

template <class T, int X, int Runs, int M, class Offset = unsigned, int Y = 1, int Z = 1> class BlockRunLengthDecode {
  enum { N = X * Y * Z * Runs };
  typedef BlockScan<Offset, X, BLOCK_SCAN_RAKING, Y, Z> Scan;
  struct runs {
    T value[N];
    Offset start[N];
  };
  union workspace {
    typename Scan::TempStorage scan;
    runs decoded;
  };

 public:
  __FTL_CUB_STORAGE({ workspace work; })
  template <class L, class Total>
  __device__ BlockRunLengthDecode(TempStorage& storage, T (&values)[Runs], L (&lengths)[Runs], Total& total)
      : memory(storage.Alias()), tid(RowMajorTid(X, Y, Z)) {
    scan(values, lengths, total);
  }
  template <class L, class Total>
  __device__ BlockRunLengthDecode(T (&values)[Runs], L (&lengths)[Runs], Total& total)
      : memory(detail::private_storage<_TempStorage>::get()), tid(RowMajorTid(X, Y, Z)) {
    scan(values, lengths, total);
  }
  template <class O>
  __device__ BlockRunLengthDecode(TempStorage& storage, T (&values)[Runs], O (&starts)[Runs])
      : memory(storage.Alias()), tid(RowMajorTid(X, Y, Z)) {
    put(values, starts);
  }
  template <class O>
  __device__ BlockRunLengthDecode(T (&values)[Runs], O (&starts)[Runs])
      : memory(detail::private_storage<_TempStorage>::get()), tid(RowMajorTid(X, Y, Z)) {
    put(values, starts);
  }
  template <class Relative> __device__ void RunLengthDecode(T (&out)[M], Relative (&offsets)[M], Offset from = 0) {
    const runs& r = memory.work.decoded;
    Offset at = from + (Offset)(tid * M);
    int run = UpperBound(r.start, (int)N, at) - 1;
    for (int i = 0; i < M; ++i, ++at) {
      while (run + 1 < N && r.start[run + 1] <= at) ++run;
      out[i] = r.value[run], offsets[i] = (Relative)(at - r.start[run]);
    }
  }
  __device__ void RunLengthDecode(T (&out)[M], Offset from = 0) {
    Offset unused[M];
    RunLengthDecode(out, unused, from);
  }

 private:
  template <class L, class Total> __device__ void scan(T (&values)[Runs], L (&lengths)[Runs], Total& total) {
    Offset starts[Runs], sum;
    for (int i = 0; i < Runs; ++i) starts[i] = (Offset)lengths[i];
    Scan(memory.work.scan).ExclusiveSum(starts, starts, sum);
    total = (Total)sum;
    __syncthreads();
    put(values, starts);
  }
  template <class O> __device__ void put(T (&values)[Runs], O (&starts)[Runs]) {
    runs& r = memory.work.decoded;
    for (int i = 0; i < Runs; ++i) r.value[tid * Runs + i] = values[i], r.start[tid * Runs + i] = (Offset)starts[i];
    __syncthreads();
  }
};

class DeviceSpmv {
  template <class T> struct product {
    const T *a, *x;
    const int* column;
    __device__ T operator()(int i) const { return a[i] * x[column[i]]; }
  };

 public:
  template <class T>
  static cudaError_t CsrMV(void* temp, size_t& bytes, const T* values, const int* row_offsets, const int* columns,
                           const T* x, T* y, int rows, int, int, cudaStream_t stream = 0) {
    const TransformInputIterator<T, product<T>, CountingInputIterator<int>> products(
        CountingInputIterator<int>(0), product<T>{values, x, columns});
    return DeviceSegmentedReduce::Sum(temp, bytes, products, y, rows, row_offsets, row_offsets + 1, stream);
  }
};

}
