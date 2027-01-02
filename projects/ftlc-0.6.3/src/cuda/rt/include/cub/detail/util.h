// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <cstddef>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <iterator>
#include <limits>
#include <tuple>
#include <type_traits>
#include <utility>
#include "../../cuda_runtime.h"
#include "../../__ftl_cuda_std.h"
#include "../../cuda/cmath"

#define CUB_VERSION 300300
#define CUB_MAJOR_VERSION 3
#define CUB_MINOR_VERSION 3
#define CUB_SUBMINOR_VERSION 0
#define CUB_PATCH_NUMBER 0
#define CUB_NAMESPACE_BEGIN namespace cub {
#define CUB_NAMESPACE_END }
#define CUB_NS_QUALIFIER ::cub
#define CUB_MIN(a, b) (((b) < (a)) ? (b) : (a))
#define CUB_MAX(a, b) (((a) < (b)) ? (b) : (a))
#define CUB_ABS(a) (((a) < 0) ? -(a) : (a))
#define CUB_QUOTIENT_CEILING(x, y) (((x) + (y) - 1) / (y))
#define CUB_ROUND_UP_NEAREST(x, y) (CUB_QUOTIENT_CEILING(x, y) * (y))
#define CUB_ROUND_DOWN_NEAREST(x, y) (((x) / (y)) * (y))
#define CUB_PTX_WARP_THREADS 32
#define CUB_PTX_LOG_WARP_THREADS 5
#define CUB_LOG_WARP_THREADS(unused) 5
#define CUB_WARP_THREADS(unused) 32
#define CUB_STATIC_ASSERT(cond, msg) static_assert(cond, msg)
#define CubDebug(e) cub::Debug((cudaError_t)(e), __FILE__, __LINE__)
#define CubDebugExit(e) do { if (cub::Debug((cudaError_t)(e), __FILE__, __LINE__)) exit(1); } while (0)
#define _CubLog(format, ...) printf(format, __VA_ARGS__)
#ifndef CCCL_VERSION
#define CCCL_VERSION 3003000
#endif
#ifndef _CCCL_HOST_DEVICE
#define _CCCL_HOST_DEVICE __host__ __device__
#define _CCCL_DEVICE __device__
#define _CCCL_HOST __host__
#define _CCCL_FORCEINLINE __forceinline__
#define _CCCL_KERNEL_ATTRIBUTES __global__
#endif
#define __FTL_CUB __host__ __device__ __forceinline__

namespace cub {

inline cudaError_t Debug(cudaError_t e, const char* file, int line) {
  if (e != cudaSuccess) fprintf(stderr, "CUDA error %d [%s, %d]: %s\n", (int)e, file, line, cudaGetErrorString(e));
  return e;
}

template <class T> struct Uninitialized {
  alignas(T) unsigned char bytes[sizeof(T)];
  __FTL_CUB T& Alias() { return *reinterpret_cast<T*>(bytes); }
};

struct NullType {
  template <class T> __FTL_CUB NullType& operator=(const T&) { return *this; }
  __FTL_CUB bool operator==(const NullType&) const { return true; }
};
template <int A> struct Int2Type { enum { VALUE = A }; };
template <auto V> using constant_t = std::integral_constant<decltype(V), V>;
template <class I> struct it_value { typedef std::remove_cvref_t<decltype(*std::declval<I&>())> type; };
template <class T> struct it_value<T*> { typedef std::remove_cv_t<T> type; };
template <class I> requires(std::is_class_v<I> && !std::is_void_v<typename std::iterator_traits<I>::value_type>)
struct it_value<I> {
  typedef std::remove_cv_t<typename std::iterator_traits<I>::value_type> type;
};
template <class I> using it_value_t = typename it_value<I>::type;
template <class Op, class T, class Init = T>
using accumulator_t = std::remove_cvref_t<decltype(std::declval<Op&>()(std::declval<Init&>(), std::declval<T&>()))>;
template <int N, int Current = N, int Count = 0>
struct Log2 { enum { VALUE = Log2<N, (Current >> 1), Count + 1>::VALUE }; };
template <int N, int Count> struct Log2<N, 0, Count> { enum { VALUE = (1 << (Count - 1) < N) ? Count : Count - 1 }; };
template <int N> struct PowerOfTwo { enum { VALUE = (N & (N - 1)) == 0 }; };
enum Category { NOT_A_NUMBER, SIGNED_INTEGER, UNSIGNED_INTEGER, FLOATING_POINT };

template <class T, class Iterator = T*> struct FutureValue {
  Iterator source;
  __FTL_CUB explicit FutureValue(Iterator it) : source(it) {}
  __device__ operator T() const { return *source; }
};

template <class T> struct DoubleBuffer {
  T* d_buffers[2];
  int selector;
  __FTL_CUB DoubleBuffer() : d_buffers{nullptr, nullptr}, selector(0) {}
  __FTL_CUB DoubleBuffer(T* current, T* alternate) : d_buffers{current, alternate}, selector(0) {}
  __FTL_CUB T* Current() const { return d_buffers[selector]; }
  __FTL_CUB T* Alternate() const { return d_buffers[selector ^ 1]; }
};

struct Equality {
  template <class T, class U> __FTL_CUB bool operator()(const T& a, const U& b) const { return a == b; }
};
struct Inequality {
  template <class T, class U> __FTL_CUB bool operator()(const T& a, const U& b) const { return a != b; }
};
template <class E> struct InequalityWrapper {
  E op;
  __FTL_CUB InequalityWrapper(E e) : op(e) {}
  template <class T> __FTL_CUB bool operator()(const T& a, const T& b) { return !op(a, b); }
};
#define __FTL_CUB_MIXED(E) \
  template <class T, class U> requires(!__is_same(T, U)) __FTL_CUB auto operator()(const T& x, const U& y) const { \
    typedef decltype(true ? x : y) C; \
    const C a = x, b = y; \
    return E; \
  }
struct Sum {
  template <class T, class U>
  __FTL_CUB auto operator()(const T& a, const U& b) const -> decltype(a + b) { return a + b; }
};
struct Difference {
  template <class T, class U>
  __FTL_CUB auto operator()(const T& a, const U& b) const -> decltype(a - b) { return a - b; }
};
struct Max {
  template <class T> __FTL_CUB T operator()(const T& a, const T& b) const { return a < b ? b : a; }
  __FTL_CUB_MIXED(a < b ? b : a)
};
struct Min {
  template <class T> __FTL_CUB T operator()(const T& a, const T& b) const { return b < a ? b : a; }
  __FTL_CUB_MIXED(b < a ? b : a)
};
#undef __FTL_CUB_MIXED
template <class K, class V> struct KeyValuePair {
  typedef K Key;
  typedef V Value;
  K key;
  V value;
  __FTL_CUB bool operator!=(const KeyValuePair& b) const { return value != b.value || key != b.key; }
};
struct ArgMax {
  template <class O, class T>
  __FTL_CUB KeyValuePair<O, T> operator()(const KeyValuePair<O, T>& a, const KeyValuePair<O, T>& b) const {
    return b.value > a.value || (a.value == b.value && b.key < a.key) ? b : a;
  }
};
struct ArgMin {
  template <class O, class T>
  __FTL_CUB KeyValuePair<O, T> operator()(const KeyValuePair<O, T>& a, const KeyValuePair<O, T>& b) const {
    return b.value < a.value || (a.value == b.value && b.key < a.key) ? b : a;
  }
};
template <class B> struct CastOp { template <class A> __FTL_CUB B operator()(A&& a) const { return (B)a; } };
struct Mul { template <class T> __FTL_CUB T operator()(const T& a, const T& b) const { return a * b; } };

#define __FTL_CUB_ITERATOR(Self, Index) \
  typedef std::random_access_iterator_tag iterator_category; \
  __FTL_CUB Self& operator++() { \
    ++Index; \
    return *this; \
  } \
  __FTL_CUB Self operator++(int) { \
    Self r = *this; \
    ++Index; \
    return r; \
  } \
  __FTL_CUB Self& operator--() { \
    --Index; \
    return *this; \
  } \
  __FTL_CUB Self operator--(int) { \
    Self r = *this; \
    --Index; \
    return r; \
  } \
  template <class D> __FTL_CUB Self operator+(D n) const { \
    Self r = *this; \
    r.Index += n; \
    return r; \
  } \
  template <class D> \
  __FTL_CUB Self operator-(D n) const requires(!__is_same(D, Self)) { \
    Self r = *this; \
    r.Index -= n; \
    return r; \
  } \
  template <class D> __FTL_CUB Self& operator+=(D n) { \
    Index += n; \
    return *this; \
  } \
  template <class D> __FTL_CUB Self& operator-=(D n) { \
    Index -= n; \
    return *this; \
  } \
  __FTL_CUB ptrdiff_t operator-(const Self& b) const { return Index - b.Index; } \
  __FTL_CUB bool operator==(const Self& b) const { return Index == b.Index; } \
  __FTL_CUB bool operator!=(const Self& b) const { return !(Index == b.Index); }

template <class T, class O = ptrdiff_t> class ConstantInputIterator {
  T value_;
  O at_;

 public:
  typedef T value_type;
  typedef O difference_type;
  typedef T* pointer;
  typedef T reference;
  __FTL_CUB ConstantInputIterator(T v, O at = 0) : value_(v), at_(at) {}
  __FTL_CUB T operator*() const { return value_; }
  template <class D> __FTL_CUB T operator[](D) const { return value_; }
  __FTL_CUB_ITERATOR(ConstantInputIterator, at_)
};
template <class T, class O = ptrdiff_t> class CountingInputIterator {
  T at_;

 public:
  typedef T value_type;
  typedef O difference_type;
  typedef T* pointer;
  typedef T reference;
  __FTL_CUB CountingInputIterator(const T& v) : at_(v) {}
  __FTL_CUB T operator*() const { return at_; }
  template <class D> __FTL_CUB T operator[](D n) const { return at_ + (T)n; }
  __FTL_CUB_ITERATOR(CountingInputIterator, at_)
};
template <class T, class Op, class I, class O = ptrdiff_t> class TransformInputIterator {
  Op op_;
  I at_;

 public:
  typedef T value_type;
  typedef O difference_type;
  typedef T* pointer;
  typedef T reference;
  __FTL_CUB TransformInputIterator(I it, Op op) : op_(op), at_(it) {}
  __FTL_CUB T operator*() const { Op op = op_; return op(*at_); }
  template <class D> __FTL_CUB T operator[](D n) const { Op op = op_; return op(at_[n]); }
  __FTL_CUB_ITERATOR(TransformInputIterator, at_)
};
template <class I, class O = ptrdiff_t, class T = it_value_t<I>> class ArgIndexInputIterator {
  I it_;
  O at_;

 public:
  typedef KeyValuePair<O, T> value_type;
  typedef O difference_type;
  typedef value_type* pointer;
  typedef value_type reference;
  __FTL_CUB ArgIndexInputIterator(I it, O at = 0) : it_(it), at_(at) {}
  __FTL_CUB value_type operator*() const { return {at_, it_[at_]}; }
  template <class D> __FTL_CUB value_type operator[](D n) const { return {(O)(at_ + n), it_[at_ + n]}; }
  __FTL_CUB_ITERATOR(ArgIndexInputIterator, at_)
};

enum CacheLoadModifier { LOAD_DEFAULT, LOAD_CA, LOAD_CG, LOAD_CS, LOAD_CV, LOAD_LDCU, LOAD_VOLATILE };
enum CacheStoreModifier { STORE_DEFAULT, STORE_WB, STORE_CG, STORE_CS, STORE_WT, STORE_VOLATILE };
template <CacheLoadModifier M, class I> __device__ __forceinline__ it_value_t<I> ThreadLoad(I it) { return *it; }
template <CacheStoreModifier M, class I, class T> __device__ __forceinline__ void ThreadStore(I it, T v) { *it = v; }
template <CacheLoadModifier M, class T, class O = ptrdiff_t> class CacheModifiedInputIterator {
  T* at_;

 public:
  typedef T value_type;
  typedef O difference_type;
  typedef T* pointer;
  typedef T reference;
  template <class Q> __FTL_CUB CacheModifiedInputIterator(Q* p) : at_((T*)p) {}
  __FTL_CUB T operator*() const { return *at_; }
  template <class D> __FTL_CUB T operator[](D n) const { return at_[n]; }
  __FTL_CUB_ITERATOR(CacheModifiedInputIterator, at_)
};

struct CudaStreamPlaceholder {};
__device__ __forceinline__ int RowMajorTid(int bx, int by, int bz) {
  return (int)((bz == 1 ? 0 : threadIdx.z * bx * by) + (by == 1 ? 0 : threadIdx.y * bx) + threadIdx.x);
}
extern "C" const char __ftl_cuda_ptx[];
inline cudaError_t PtxVersion(int& v) { return v = atoi(strstr(__ftl_cuda_ptx, ".target sm_") + 11) * 10, cudaSuccess; }
inline cudaError_t PtxVersion(int& v, int) { return PtxVersion(v); }
inline cudaError_t SmVersion(int& v, int device = 0) {
  int major_version = 0, minor_version = 0;
  cudaDeviceGetAttribute(&major_version, cudaDevAttrComputeCapabilityMajor, device);
  cudaDeviceGetAttribute(&minor_version, cudaDevAttrComputeCapabilityMinor, device);
  return v = major_version * 100 + minor_version * 10, cudaSuccess;
}
inline cudaError_t SyncStream(cudaStream_t s) { return cudaStreamSynchronize(s); }
inline int DeviceCountUncached() { int n = 0; return cudaGetDeviceCount(&n), n; }
inline int DeviceCount() { return DeviceCountUncached(); }
inline int CurrentDevice() { int d = -1; return cudaGetDevice(&d), d; }

template <int N> cudaError_t AliasTemporaries(void* temp, size_t& bytes, void* (&out)[N], const size_t (&sizes)[N]) {
  size_t at = 0;
  for (int i = 0; i < N; ++i) {
    out[i] = (char*)(((size_t)temp + 255) & ~(size_t)255) + at;
    at += (sizes[i] + 255) & ~(size_t)255;
  }
  at += 255;
  if (!temp) return bytes = at, cudaSuccess;
  return bytes < at ? cudaErrorInvalidValue : cudaSuccess;
}

template <class K> using KeyBits = std::conditional_t<
    sizeof(K) == 1, unsigned char, std::conditional_t<
    sizeof(K) == 2, unsigned short, std::conditional_t<
    sizeof(K) == 4, unsigned int, unsigned long long>>>;
template <Category C, bool Primitive, bool Null, class Bits, class T> struct BaseTraits {
  typedef Bits UnsignedBits;
  static constexpr Category CATEGORY = C;
  static constexpr bool PRIMITIVE = Primitive;
  static constexpr bool NULL_TYPE = Null;
  static constexpr UnsignedBits HIGH_BIT = (UnsignedBits)((UnsignedBits)1 << (sizeof(UnsignedBits) * 8 - 1));
  static __FTL_CUB UnsignedBits TwiddleIn(UnsignedBits u) {
    if constexpr (C == FLOATING_POINT) return u & HIGH_BIT ? (UnsignedBits)~u : (UnsignedBits)(u | HIGH_BIT);
    else return C == SIGNED_INTEGER ? (UnsignedBits)(u ^ HIGH_BIT) : u;
  }
  static __FTL_CUB UnsignedBits TwiddleOut(UnsignedBits u) {
    if constexpr (C == FLOATING_POINT) return u & HIGH_BIT ? (UnsignedBits)(u ^ HIGH_BIT) : (UnsignedBits)~u;
    else return TwiddleIn(u);
  }
};
template <class K> constexpr Category key_category = !std::is_same_v<K, std::remove_cv_t<K>> ? NOT_A_NUMBER
    : std::is_floating_point_v<K> || requires(K k) { k.__x; } ? FLOATING_POINT
    : std::is_signed_v<K> ? SIGNED_INTEGER
    : std::is_integral_v<K> ? UNSIGNED_INTEGER : NOT_A_NUMBER;
template <class K> struct NumericTraits
    : BaseTraits<key_category<K>, std::is_arithmetic_v<K>, std::is_same_v<K, NullType>, KeyBits<K>, K> {};
template <class K> struct Traits : NumericTraits<std::remove_cv_t<K>> {};

template <class K> struct RadixBits {
  typedef KeyBits<K> U;
  static constexpr bool real = Traits<K>::CATEGORY == FLOATING_POINT;
  static constexpr bool sign = Traits<K>::CATEGORY == SIGNED_INTEGER;
  static constexpr U top = (U)((U)1 << (sizeof(K) * 8 - 1));
  __FTL_CUB static U get(const K& k, bool descending) {
    U u = __builtin_bit_cast(U, k);
    if constexpr (real) {
      if (u == top) u = 0;
      u = u & top ? (U)~u : (U)(u | top);
    } else if constexpr (sign) u ^= top;
    return descending ? (U)~u : u;
  }
};

namespace detail {
template <class T, class F> __device__ __forceinline__ T words(T v, F f) {
  unsigned w[(sizeof(T) + 3) / 4] = {};
  __builtin_memcpy(w, &v, sizeof(T));
  for (unsigned& x : w) x = f(x);
  __builtin_memcpy(&v, w, sizeof(T));
  return v;
}
template <class T> __device__ __forceinline__ T shift_down(T v, int d, unsigned lanes) {
  return words(v, [=](unsigned w) { return __shfl_down_sync(lanes, w, d); });
}
template <class T> __device__ __forceinline__ T shift_up(T v, int d, unsigned lanes) {
  return words(v, [=](unsigned w) { return __shfl_up_sync(lanes, w, d); });
}
}

}
