// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "host_defines.h"
extern "C" {
__device__ unsigned __ftl_ldcg4(const void*) __asm__("ptx:ld.cg.b32 %0, [%1];");
__device__ unsigned long long __ftl_ldcg8(const void*) __asm__("ptx:ld.cg.b64 %0, [%1];");
__device__ unsigned __ftl_ldcv4(const void*) __asm__("ptx:ld.cv.b32 %0, [%1];");
__device__ unsigned long long __ftl_ldcv8(const void*) __asm__("ptx:ld.cv.b64 %0, [%1];");
__device__ unsigned __ftl_ldcg1(const void*) __asm__("ptx:ld.cg.u8 %0, [%1];");
__device__ unsigned __ftl_ldcg2(const void*) __asm__("ptx:ld.cg.u16 %0, [%1];");
__device__ unsigned __ftl_ldcv1(const void*) __asm__("ptx:ld.cv.u8 %0, [%1];");
__device__ unsigned __ftl_ldcv2(const void*) __asm__("ptx:ld.cv.u16 %0, [%1];");
__device__ void __ftl_stcg1(void*, unsigned) __asm__("ptx:st.cg.b8 [%1], %2;");
__device__ void __ftl_stcg2(void*, unsigned) __asm__("ptx:st.cg.b16 [%1], %2;");
__device__ void __ftl_stcg4(void*, unsigned) __asm__("ptx:st.cg.b32 [%1], %2;");
__device__ void __ftl_stcg8(void*, unsigned long long) __asm__("ptx:st.cg.b64 [%1], %2;");
__device__ const void* __ftl_streamed(const void*) __asm__("ptx:mov.b64 %0, %1;") __attribute__((const));
}
template <class T, bool Volatile> __ftl_d T __ftl_ld_hint(const T* p) {
  if constexpr (sizeof(T) == 1)
    return __builtin_bit_cast(T, (unsigned char)(Volatile ? __ftl_ldcv1(p) : __ftl_ldcg1(p)));
  else if constexpr (sizeof(T) == 2)
    return __builtin_bit_cast(T, (unsigned short)(Volatile ? __ftl_ldcv2(p) : __ftl_ldcg2(p)));
  else if constexpr (sizeof(T) == 4) return __builtin_bit_cast(T, Volatile ? __ftl_ldcv4(p) : __ftl_ldcg4(p));
  else if constexpr (sizeof(T) == 8) return __builtin_bit_cast(T, Volatile ? __ftl_ldcv8(p) : __ftl_ldcg8(p));
  else {
    struct words { alignas(T) unsigned w[sizeof(T) / 4]; } r;
    for (int i = 0; i < (int)(sizeof(T) / 4); ++i)
      r.w[i] = Volatile ? __ftl_ldcv4((const unsigned*)p + i) : __ftl_ldcg4((const unsigned*)p + i);
    return __builtin_bit_cast(T, r);
  }
}
template <class T> __ftl_d T __ldcg(const T* p) { return __ftl_ld_hint<T, false>(p); }
template <class T> __ftl_d T __ldcv(const T* p) { return __ftl_ld_hint<T, true>(p); }
template <class T> __ftl_d T __ldg(const T* p) { return *p; }
template <class T> __ftl_d T __ldca(const T* p) { return *p; }
template <class T> __ftl_d T __ldcs(const T* p) { return *(const T*)__ftl_streamed(p); }
template <class T> __ftl_d T __ldlu(const T* p) { return *p; }
template <class T, class U> __ftl_d void __stcg(T* p, U v) {
  const T t = v;
  if constexpr (sizeof(T) == 4) __ftl_stcg4(p, __builtin_bit_cast(unsigned, t));
  else if constexpr (sizeof(T) == 8) __ftl_stcg8(p, __builtin_bit_cast(unsigned long long, t));
  else if constexpr (sizeof(T) == 1) __ftl_stcg1(p, __builtin_bit_cast(unsigned char, t));
  else if constexpr (sizeof(T) == 2) __ftl_stcg2(p, __builtin_bit_cast(unsigned short, t));
  else if constexpr (sizeof(T) == 16 && alignof(T) >= 16) {
    struct halves { unsigned long long low, high; } h = __builtin_bit_cast(halves, t);
    asm volatile("st.cg.v2.b64 [%0], {%1, %2};" ::"l"(p), "l"(h.low), "l"(h.high) : "memory");
  } else *p = t;
}
template <class T, class U> __ftl_d void __stwb(T* p, U v) { *p = v; }
template <class T, class U> __ftl_d void __stcs(T* p, U v) { *(T*)__ftl_streamed(p) = v; }
template <class T, class U> __ftl_d void __stwt(T* p, U v) { *p = v; }
