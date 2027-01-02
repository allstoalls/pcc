// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include "cuda_bf16.h"
#include "cuda_fp16.h"

namespace nvcuda {
namespace wmma {
struct row_major;
struct col_major;
struct matrix_a;
struct matrix_b;
struct accumulator;
enum layout_t { mem_row_major, mem_col_major };
namespace precision { struct tf32; }
namespace experimental {
namespace precision { struct u4; struct s4; struct b1; }
enum bmmaBitOp { bmmaBitOpXOR, bmmaBitOpAND };
enum bmmaAccumulateOp { bmmaAccumulateOpPOPC };
}

namespace __ftl {
template <class A, class B> struct same { static constexpr bool v = false; };
template <class A> struct same<A, A> { static constexpr bool v = true; };
template <class T> struct mem { using x = T; };
template <> struct mem<precision::tf32> { using x = float; };
template <> struct mem<experimental::precision::u4> { using x = unsigned; };
template <> struct mem<experimental::precision::s4> { using x = int; };
template <> struct mem<experimental::precision::b1> { using x = unsigned; };
template <class T> struct ty { static constexpr int bits = sizeof(T) * 8; };
template <> struct ty<precision::tf32> { static constexpr int bits = 32; };
template <> struct ty<experimental::precision::u4> { static constexpr int bits = 4; };
template <> struct ty<experimental::precision::s4> { static constexpr int bits = 4; };
template <> struct ty<experimental::precision::b1> { static constexpr int bits = 1; };
template <class U, int M, int N, int K> struct dim;
template <int M, int N, int K> struct dim<matrix_a, M, N, K> { static constexpr int size = M * K, id = 0; };
template <int M, int N, int K> struct dim<matrix_b, M, N, K> { static constexpr int size = N * K, id = 1; };
template <int M, int N, int K> struct dim<accumulator, M, N, K> { static constexpr int size = M * N, id = 2; };
template <class T, int M, int N, int K> constexpr bool operand_shape() {
  if constexpr (same<T, half>::v || same<T, __nv_bfloat16>::v || same<T, signed char>::v || same<T, unsigned char>::v
                || same<T, char>::v)
    return K == 16 && ((M == 16 && N == 16) || (M == 32 && N == 8) || (M == 8 && N == 32));
  else if constexpr (same<T, precision::tf32>::v) return M == 16 && N == 16 && K == 8;
  else if constexpr (same<T, double>::v) return M == 8 && N == 8 && K == 4;
  else if constexpr (same<T, experimental::precision::u4>::v || same<T, experimental::precision::s4>::v)
    return M == 8 && N == 8 && K == 32;
  else if constexpr (same<T, experimental::precision::b1>::v) return M == 8 && N == 8 && K == 128;
  else return false;
}
template <class T, int M, int N, int K> constexpr bool result_shape() {
  if constexpr (same<T, half>::v) return operand_shape<half, M, N, K>();
  else if constexpr (same<T, float>::v)
    return operand_shape<half, M, N, K>() || operand_shape<precision::tf32, M, N, K>();
  else if constexpr (same<T, int>::v)
    return operand_shape<half, M, N, K>() || operand_shape<experimental::precision::s4, M, N, K>()
        || operand_shape<experimental::precision::b1, M, N, K>();
  else return same<T, double>::v && operand_shape<double, M, N, K>();
}
}

template <typename Use, int m, int n, int k, typename T, typename Layout = void> class fragment {
  static constexpr int __id = __ftl::dim<Use, m, n, k>::id;
  static constexpr bool __f16 = __ftl::same<T, half>::v && __id < 2;
  static_assert(__id < 2 ? __ftl::operand_shape<T, m, n, k>() : __ftl::result_shape<T, m, n, k>(),
                "this tile size does not exist for this element type");
  static_assert((__id == 2) == __ftl::same<Layout, void>::v,
                "matrix_a and matrix_b need row_major or col_major, an accumulator has no layout");

 public:
  using element_type = T;
  using storage_type = typename __ftl::mem<T>::x;
  static constexpr int __bits = __ftl::ty<T>::bits;
  static constexpr int __regs = __f16 ? 8 : __ftl::dim<Use, m, n, k>::size * __bits / 32 / (__bits == 64 ? 64 : 32);
  static constexpr int num_elements = __regs * (__bits == 64 ? 1 : 32 / __bits);
  alignas(sizeof(storage_type) < 4 ? 4 : sizeof(storage_type)) storage_type x[__bits < 8 ? __regs : num_elements];
};

namespace __ftl {
template <class T> struct reg { using t = unsigned; };
template <> struct reg<float> { using t = float; };
template <> struct reg<double> { using t = double; };
template <class F> struct regs {
  typename reg<typename F::element_type>::t r[F::__regs];
  static constexpr bool __half = same<typename F::element_type, half>::v && F::__regs == 4;
  __device__ __forceinline__ void put(F& f) const {
    if constexpr (__half) {
      for (int i = 0; i < 4; ++i) {
        f.x[2 * i] = __builtin_bit_cast(half, (unsigned short)r[i]);
        f.x[2 * i + 1] = __builtin_bit_cast(half, (unsigned short)(r[i] >> 16));
      }
    } else {
      __builtin_memcpy(f.x, r, sizeof r);
    }
  }
  __device__ __forceinline__ void get(const F& f) {
    if constexpr (__half) {
      for (int i = 0; i < 4; ++i) {
        const unsigned low = __builtin_bit_cast(unsigned short, f.x[2 * i]);
        const unsigned high = __builtin_bit_cast(unsigned short, f.x[2 * i + 1]);
        r[i] = low | high << 16;
      }
    } else {
      __builtin_memcpy(r, f.x, sizeof r);
    }
  }
};
consteval unsigned long word(const char* s) {
  unsigned long w = 0;
  for (int i = 0; s[i]; ++i) w |= (unsigned long)s[i] << 8 * i;
  return w;
}
template <class T> consteval unsigned long type_word() {
  return word(same<T, half>::v ? "f16"
              : same<T, __nv_bfloat16>::v ? "bf16"
              : same<T, float>::v ? "f32"
              : same<T, double>::v ? "f64"
              : same<T, precision::tf32>::v ? "tf32"
              : same<T, int>::v ? "s32"
              : same<T, unsigned char>::v ? "u8"
              : same<T, experimental::precision::u4>::v ? "u4"
              : same<T, experimental::precision::s4>::v ? "s4"
              : same<T, experimental::precision::b1>::v ? "b1"
              : "s8");
}
template <class L> constexpr unsigned long layout_word = word(same<L, row_major>::v ? "row" : "col");

#define __FTL_N1(P) "{%[" #P "0]}"
#define __FTL_N2(P) "{%[" #P "0], %[" #P "1]}"
#define __FTL_N4(P) "{%[" #P "0], %[" #P "1], %[" #P "2], %[" #P "3]}"
#define __FTL_N8(P) "{%[" #P "0], %[" #P "1], %[" #P "2], %[" #P "3], %[" #P "4], %[" #P "5], %[" #P "6], %[" #P "7]}"
#define __FTL_V1(P, C, V) [P##0] C(V[0])
#define __FTL_V2(P, C, V) __FTL_V1(P, C, V), [P##1] C(V[1])
#define __FTL_V4(P, C, V) __FTL_V2(P, C, V), [P##2] C(V[2]), [P##3] C(V[3])
#define __FTL_V8(P, C, V) __FTL_V4(P, C, V), [P##4] C(V[4]), [P##5] C(V[5]), [P##6] C(V[6]), [P##7] C(V[7])
#define __FTL_SHAPE [m] "n"(m), [n] "n"(n), [k] "n"(k)

template <class T, class U, int m, int n, int k, class L>
__device__ __forceinline__ void load(fragment<U, m, n, k, T, L>& f, const void* p, unsigned stride,
                                     unsigned long layout) {
  constexpr int N = fragment<U, m, n, k, T, L>::__regs;
  regs<fragment<U, m, n, k, T, L>> d;
#define __FTL_LOAD(N) \
  asm volatile("wmma.load.%W[u].sync.aligned.%W[l].m%[m]n%[n]k%[k]%S[p].%W[t] " __FTL_N##N(d) ", [%R[p]], %[s];" \
               : __FTL_V##N(d, "=g", d.r) \
               : [p] "l"(p), [s] "r"(stride), [l] "n"(layout), [t] "n"(type_word<T>()), __FTL_SHAPE, \
                 [u] "n"(word(same<U, matrix_a>::v ? "a" : same<U, matrix_b>::v ? "b" : "c")) \
               : "memory")
  if constexpr (N == 8) __FTL_LOAD(8);
  else if constexpr (N == 4) __FTL_LOAD(4);
  else if constexpr (N == 2) __FTL_LOAD(2);
  else __FTL_LOAD(1);
#undef __FTL_LOAD
  d.put(f);
}
template <class T, int m, int n, int k>
__device__ __forceinline__ void store(void* p, const fragment<accumulator, m, n, k, T>& f, unsigned stride,
                                      unsigned long layout) {
  constexpr int N = fragment<accumulator, m, n, k, T>::__regs;
  regs<fragment<accumulator, m, n, k, T>> d;
  d.get(f);
#define __FTL_STORE(N) \
  asm volatile("wmma.store.d.sync.aligned.%W[l].m%[m]n%[n]k%[k]%S[p].%W[t] [%R[p]], " __FTL_N##N(d) ", %[s];" \
               :: __FTL_V##N(d, "g", d.r), [p] "l"(p), [s] "r"(stride), [l] "n"(layout), [t] "n"(type_word<T>()), \
                  __FTL_SHAPE \
               : "memory")
  if constexpr (N == 8) __FTL_STORE(8);
  else if constexpr (N == 4) __FTL_STORE(4);
  else __FTL_STORE(2);
#undef __FTL_STORE
}
template <class R, class T, class LA, class LB, int m, int n, int k>
__device__ __forceinline__ void multiply(fragment<accumulator, m, n, k, R>& out,
                                         const fragment<matrix_a, m, n, k, T, LA>& fa,
                                         const fragment<matrix_b, m, n, k, T, LB>& fb,
                                         const fragment<accumulator, m, n, k, R>& fc,
                                         unsigned long op, bool sat) {
  regs<fragment<matrix_a, m, n, k, T, LA>> a;
  regs<fragment<matrix_b, m, n, k, T, LB>> b;
  regs<fragment<accumulator, m, n, k, R>> c, d;
  a.get(fa);
  b.get(fb);
  c.get(fc);
  constexpr int A = fragment<matrix_a, m, n, k, T, LA>::__regs;
  constexpr int B = fragment<matrix_b, m, n, k, T, LB>::__regs;
  constexpr int C = fragment<accumulator, m, n, k, R>::__regs;
  constexpr bool is_half = same<T, half>::v;
  constexpr unsigned long tr = type_word<R>(), dot = is_half ? 0 : word("."), t = is_half ? 0 : type_word<T>();
  constexpr unsigned long popc = same<T, experimental::precision::b1>::v ? word(".popc") : 0;
  const unsigned long e0 = same<R, double>::v ? word(".rn") : sat ? word(".satfini") : 0, e1 = sat ? word("te") : 0;
#define __FTL_MMA(NA, NB, NC) \
  asm volatile("wmma.mma%W[op]%W[popc].sync.aligned.%W[la].%W[lb].m%[m]n%[n]k%[k]" \
               ".%W[r]%W[dot]%W[t]%W[dot]%W[t].%W[r]%W[e0]%W[e1] " \
               __FTL_N##NC(d) ", " __FTL_N##NA(a) ", " __FTL_N##NB(b) ", " __FTL_N##NC(c) ";" \
               : __FTL_V##NC(d, "=g", d.r) \
               : __FTL_V##NA(a, "g", a.r), __FTL_V##NB(b, "g", b.r), __FTL_V##NC(c, "g", c.r), __FTL_SHAPE, \
                 [op] "n"(op), [popc] "n"(popc), [e0] "n"(e0), [e1] "n"(e1), \
                 [la] "n"(layout_word<LA>), [lb] "n"(layout_word<LB>), [r] "n"(tr), [dot] "n"(dot), [t] "n"(t))
  if constexpr (A == 8 && B == 8 && C == 8) __FTL_MMA(8, 8, 8);
  else if constexpr (A == 8 && B == 8) __FTL_MMA(8, 8, 4);
  else if constexpr (A == 4 && B == 4) __FTL_MMA(4, 4, 8);
  else if constexpr (A == 8) __FTL_MMA(8, 2, 8);
  else if constexpr (B == 8) __FTL_MMA(2, 8, 8);
  else if constexpr (A == 2) __FTL_MMA(2, 2, 8);
  else if constexpr (A == 4) __FTL_MMA(4, 1, 8);
  else if constexpr (B == 4) __FTL_MMA(1, 4, 8);
  else __FTL_MMA(1, 1, 2);
#undef __FTL_MMA
  d.put(out);
}
#undef __FTL_N1
#undef __FTL_N2
#undef __FTL_N4
#undef __FTL_N8
#undef __FTL_V1
#undef __FTL_V2
#undef __FTL_V4
#undef __FTL_V8
#undef __FTL_SHAPE
template <class T> struct plain { using t = T; };
}

template <typename Use, int m, int n, int k, typename T, typename Layout>
__device__ __forceinline__ void load_matrix_sync(fragment<Use, m, n, k, T, Layout>& f, const T* p, unsigned stride) {
  __ftl::load(f, p, stride, __ftl::layout_word<Layout>);
}
template <int m, int n, int k, typename T>
__device__ __forceinline__ void load_matrix_sync(fragment<accumulator, m, n, k, T>& f, const T* p, unsigned stride,
                                                 layout_t layout) {
  if (layout == mem_row_major) __ftl::load(f, p, stride, __ftl::word("row"));
  else __ftl::load(f, p, stride, __ftl::word("col"));
}
template <typename Use, int m, int n, int k, typename Layout>
__device__ __forceinline__ void load_matrix_sync(fragment<Use, m, n, k, precision::tf32, Layout>& f, const float* p,
                                                 unsigned stride) {
  __ftl::load(f, p, stride, __ftl::layout_word<Layout>);
}
template <int m, int n, int k, typename T>
__device__ __forceinline__ void store_matrix_sync(T* p, const fragment<accumulator, m, n, k, T>& f, unsigned stride,
                                                  layout_t layout) {
  if (layout == mem_row_major) __ftl::store(p, f, stride, __ftl::word("row"));
  else __ftl::store(p, f, stride, __ftl::word("col"));
}
template <typename Use, int m, int n, int k, typename T, typename Layout>
__device__ __forceinline__ void fill_fragment(fragment<Use, m, n, k, T, Layout>& f,
    const typename __ftl::plain<typename fragment<Use, m, n, k, T, Layout>::storage_type>::t& v) {
  for (auto& x : f.x) x = v;
}
template <int m, int n, int k, typename R, typename T, typename LA, typename LB>
__device__ __forceinline__ void mma_sync(fragment<accumulator, m, n, k, R>& d,
                                         const fragment<matrix_a, m, n, k, T, LA>& a,
                                         const fragment<matrix_b, m, n, k, T, LB>& b,
                                         const fragment<accumulator, m, n, k, R>& c, bool saturate = false) {
  static_assert(!__ftl::same<T, experimental::precision::b1>::v, "single-bit matrices are multiplied with bmma_sync");
  static_assert(__ftl::same<R, int>::v == (__ftl::ty<T>::bits < 16),
                "8-bit and smaller operands go with an int accumulator, others with a floating-point one");
  static_assert(!__ftl::same<R, half>::v || __ftl::same<T, half>::v, "a half accumulator needs half operands");
  static_assert(__ftl::same<R, double>::v == __ftl::same<T, double>::v, "double goes with double");
  if (__ftl::same<R, int>::v && saturate) __ftl::multiply(d, a, b, c, 0, true);
  else __ftl::multiply(d, a, b, c, 0, false);
}
template <int m, int n, int k, typename LA, typename LB>
__device__ __forceinline__ void bmma_sync(fragment<accumulator, m, n, k, int>& d,
                                          const fragment<matrix_a, m, n, k, experimental::precision::b1, LA>& a,
                                          const fragment<matrix_b, m, n, k, experimental::precision::b1, LB>& b,
                                          const fragment<accumulator, m, n, k, int>& c,
                                          experimental::bmmaBitOp op = experimental::bmmaBitOpXOR,
                                          experimental::bmmaAccumulateOp = experimental::bmmaAccumulateOpPOPC) {
  if (op == experimental::bmmaBitOpXOR) __ftl::multiply(d, a, b, c, __ftl::word(".xor"), false);
  else __ftl::multiply(d, a, b, c, __ftl::word(".and"), false);
}
__host__ __device__ __forceinline__ float __float_to_tf32(float v) {
  unsigned u = __builtin_bit_cast(unsigned, v);
  if ((u & 0x7f800000u) != 0x7f800000u) u = (u + 0xfffu + (u >> 13 & 1u)) & ~0x1fffu;
  return __builtin_bit_cast(float, u);
}
}
}
