// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include "device_functions.h"

#define __NV_ATOMIC_RELAXED 0
#define __NV_ATOMIC_CONSUME 1
#define __NV_ATOMIC_ACQUIRE 2
#define __NV_ATOMIC_RELEASE 3
#define __NV_ATOMIC_ACQ_REL 4
#define __NV_ATOMIC_SEQ_CST 5
#define __NV_THREAD_SCOPE_THREAD 0
#define __NV_THREAD_SCOPE_BLOCK 1
#define __NV_THREAD_SCOPE_CLUSTER 2
#define __NV_THREAD_SCOPE_DEVICE 3
#define __NV_THREAD_SCOPE_SYSTEM 4

__ftl_d void __ftl_nv_fence(int scope) {
  if (scope == __NV_THREAD_SCOPE_THREAD) return;
  if (scope == __NV_THREAD_SCOPE_BLOCK) __threadfence_block();
  else if (scope == __NV_THREAD_SCOPE_SYSTEM) __threadfence_system();
  else __threadfence();
}
__ftl_d void __ftl_nv_before(int order, int scope) { if (order >= __NV_ATOMIC_RELEASE) __ftl_nv_fence(scope); }
__ftl_d void __ftl_nv_after(int order, int scope) { if (order && order != __NV_ATOMIC_RELEASE) __ftl_nv_fence(scope); }
__ftl_d void __nv_atomic_thread_fence(int order, int scope = __NV_THREAD_SCOPE_SYSTEM) {
  if (order) __ftl_nv_fence(scope);
}
__ftl_d void __nv_atomic_signal_fence(int, int = 0) {}

template <int N> struct __ftl_nv_word { typedef unsigned type; };
template <> struct __ftl_nv_word<1> { typedef unsigned char type; };
template <> struct __ftl_nv_word<2> { typedef unsigned short type; };
template <> struct __ftl_nv_word<8> { typedef unsigned long long type; };
template <> struct __ftl_nv_word<16> { typedef unsigned __int128 type; };
template <class T> struct __ftl_nv_id { typedef T type; };
template <class T> using __ftl_nv_t = typename __ftl_nv_id<T>::type;

template <class T> __ftl_d T __ftl_nv_cas(T* p, T c, T v, int scope) {
  const bool sys = scope == __NV_THREAD_SCOPE_SYSTEM;
  if constexpr (sizeof(T) > 1) {
    typedef typename __ftl_nv_word<sizeof(T)>::type U;
    const U want = __builtin_bit_cast(U, c), next = __builtin_bit_cast(U, v);
    return __builtin_bit_cast(T, sys ? atomicCAS_system((U*)p, want, next) : atomicCAS((U*)p, want, next));
  } else {
    const unsigned at = 8u * ((unsigned)(unsigned long)p & 3u), m = 255u << at;
    unsigned* w = (unsigned*)((unsigned long)p & ~3ul);
    const unsigned vc = __builtin_bit_cast(unsigned char, c), vv = __builtin_bit_cast(unsigned char, v);
    for (unsigned old = *(volatile unsigned*)w;;) {
      if ((old >> at & 255u) != vc) return __builtin_bit_cast(T, (unsigned char)(old >> at));
      const unsigned next = (old & ~m) | vv << at, was = sys ? atomicCAS_system(w, old, next) : atomicCAS(w, old, next);
      if (was == old) return c;
      old = was;
    }
  }
}
template <class T> __ftl_d T __ftl_nv_read(const T* p) {
  typedef typename __ftl_nv_word<sizeof(T)>::type U;
  U r;
  if constexpr (sizeof(T) == 16) asm volatile("ld.relaxed.sys%S1.b128 %0, [%R1];" : "=q"(r) : "l"(p) : "memory");
  else r = *(const volatile U*)p;
  return __builtin_bit_cast(T, r);
}
template <class T, class F> __ftl_d T __ftl_nv_loop(T* p, int scope, F f) {
  for (T old = __ftl_nv_read(p);;) {
    const T was = __ftl_nv_cas(p, old, f(old), scope);
    if (__builtin_memcmp(&was, &old, sizeof(T)) == 0) return old;
    old = was;
  }
}
template <class T> __ftl_d T __nv_atomic_load_n(const T* p, int order, int scope = __NV_THREAD_SCOPE_SYSTEM) {
  if (order == __NV_ATOMIC_SEQ_CST) __ftl_nv_fence(scope);
  const T v = __ftl_nv_read(p);
  __ftl_nv_after(order, scope);
  return v;
}
template <class T> __ftl_d void __nv_atomic_load(const T* p, T* r, int order, int scope = __NV_THREAD_SCOPE_SYSTEM) {
  *r = __nv_atomic_load_n(p, order, scope);
}
template <class T>
__ftl_d void __nv_atomic_store_n(T* p, __ftl_nv_t<T> v, int order, int scope = __NV_THREAD_SCOPE_SYSTEM) {
  __ftl_nv_before(order, scope);
  typedef typename __ftl_nv_word<sizeof(T)>::type U;
  const U next = __builtin_bit_cast(U, v);
  if constexpr (sizeof(T) == 16) asm volatile("st.relaxed.sys%S0.b128 [%R0], %1;" :: "l"(p), "q"(next) : "memory");
  else __atomic_store_n((U*)p, next, __ATOMIC_RELAXED);
}
template <class T> __ftl_d void __nv_atomic_store(T* p, T* v, int order, int scope = __NV_THREAD_SCOPE_SYSTEM) {
  __nv_atomic_store_n(p, *v, order, scope);
}
template <class T>
__ftl_d T __nv_atomic_exchange_n(T* p, __ftl_nv_t<T> v, int order, int scope = __NV_THREAD_SCOPE_SYSTEM) {
  T r;
  __ftl_nv_before(order, scope);
  if constexpr (sizeof(T) >= 4) {
    typedef typename __ftl_nv_word<sizeof(T)>::type U;
    const U next = __builtin_bit_cast(U, v);
    const bool sys = scope == __NV_THREAD_SCOPE_SYSTEM;
    r = __builtin_bit_cast(T, sys ? atomicExch_system((U*)p, next) : atomicExch((U*)p, next));
  } else {
    r = __ftl_nv_loop(p, scope, [=](T) { return v; });
  }
  __ftl_nv_after(order, scope);
  return r;
}
template <class T>
__ftl_d void __nv_atomic_exchange(T* p, T* v, T* r, int order, int scope = __NV_THREAD_SCOPE_SYSTEM) {
  *r = __nv_atomic_exchange_n(p, *v, order, scope);
}
template <class Order> __ftl_hd Order __ftl_nv_cas_order(Order success, Order failure) {
  const bool failure_acquires = failure == Order(__NV_ATOMIC_ACQUIRE) || failure == Order(__NV_ATOMIC_CONSUME);
  if (success == Order(__NV_ATOMIC_RELEASE) && failure_acquires) return Order(__NV_ATOMIC_ACQ_REL);
  return success < failure ? failure : success;
}
template <class T>
__ftl_d bool __nv_atomic_compare_exchange_n(T* p, T* c, __ftl_nv_t<T> v, bool, int order, int fail,
                                            int scope = __NV_THREAD_SCOPE_SYSTEM) {
  order = __ftl_nv_cas_order(order, fail);
  __ftl_nv_before(order, scope);
  const T want = *c, was = __ftl_nv_cas(p, want, (T)v, scope);
  const bool ok = __builtin_memcmp(&was, &want, sizeof(T)) == 0;
  if (!ok) *c = was;
  __ftl_nv_after(order, scope);
  return ok;
}
template <class T>
__ftl_d bool __nv_atomic_compare_exchange(T* p, T* c, T* v, bool weak, int order, int fail,
                                          int scope = __NV_THREAD_SCOPE_SYSTEM) {
  return __nv_atomic_compare_exchange_n(p, c, *v, weak, order, fail, scope);
}
#define __FTL_NVA(NAME, FAST, FN, E) \
  template <class T> \
  __ftl_d T __nv_atomic_fetch_##NAME(T* p, __ftl_nv_t<T> v, int order, int scope = __NV_THREAD_SCOPE_SYSTEM) { \
    T r; \
    __ftl_nv_before(order, scope); \
    if constexpr (FAST) r = scope == __NV_THREAD_SCOPE_SYSTEM ? FN##_system(p, v) : FN(p, v); \
    else r = __ftl_nv_loop(p, scope, [=](T a) { return (T)(E); }); \
    __ftl_nv_after(order, scope); \
    return r; \
  } \
  template <class T> \
  __ftl_d void __nv_atomic_##NAME(T* p, __ftl_nv_t<T> v, int order, int scope = __NV_THREAD_SCOPE_SYSTEM) { \
    __nv_atomic_fetch_##NAME(p, v, order, scope); \
  }
template <class T> constexpr bool __ftl_nv_int = __is_integral(T) && sizeof(T) >= 4;
template <class T> constexpr bool __ftl_nv_sum = __ftl_nv_int<T> || __is_same(T, float) || __is_same(T, double);
__FTL_NVA(add, __ftl_nv_sum<T>, atomicAdd, a + v)
__FTL_NVA(sub, __ftl_nv_sum<T>, atomicSub, a - v)
__FTL_NVA(min, __ftl_nv_int<T>, atomicMin, v < a ? v : a)
__FTL_NVA(max, __ftl_nv_int<T>, atomicMax, v > a ? v : a)
__FTL_NVA(and, __ftl_nv_int<T>, atomicAnd, a & v)
__FTL_NVA(or, __ftl_nv_int<T>, atomicOr, a | v)
__FTL_NVA(xor, __ftl_nv_int<T>, atomicXor, a ^ v)
#undef __FTL_NVA
