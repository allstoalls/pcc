// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include <stdio.h>
#include <stdlib.h>
#include "host_defines.h"

extern "C" __device__ int __ftl_vprintf(const char* format, void* args);
extern "C" __device__ void __ftl_assertfail(const char* msg, const char* file, unsigned line, const char* func,
                                            size_t charsize);
extern "C" __device__ void* __ftl_dev_malloc(size_t);
extern "C" __device__ void __ftl_dev_free(void*);

#ifdef __CUDA_ARCH__
extern "C" __host__ __device__ inline void __assert_fail(const char* what, const char* file, unsigned line,
                                                         const char* function) noexcept {
  __ftl_assertfail(what, file, line, function, 1);
}
#else
extern "C" [[noreturn]] __host__ __device__ inline void __assert_fail(const char* what, const char* file, unsigned line,
                                                                      const char* function) noexcept {
  fprintf(stderr, "%s:%u: %s: Assertion `%s' failed.\n", file, line, function, what);
  abort();
}
#endif

#ifdef __CUDA_ARCH__
template <class A> constexpr size_t __ftl_va_size = __is_same(A, float) ? 8 : sizeof(A) < 4 ? 4 : sizeof(A);
constexpr size_t __ftl_va_at(size_t at, size_t size) {
  return size >= 8 ? (at + 7) & ~(size_t)7 : (at + 3) & ~(size_t)3;
}
template <class... A> constexpr size_t __ftl_va_bytes() {
  size_t at = 0;
  ((at = __ftl_va_at(at, __ftl_va_size<A>) + __ftl_va_size<A>), ...);
  return at;
}
template <size_t At> __ftl_d void __ftl_va_put(char*) {}
template <size_t At, class A, class... R> __ftl_d void __ftl_va_put(char* buf, A a, R... rest) {
  constexpr size_t at = __ftl_va_at(At, __ftl_va_size<A>);
  if constexpr (__is_same(A, float)) *(double*)(buf + at) = (double)a;
  else if constexpr (sizeof(A) < 4) *(int*)(buf + at) = (int)a;
  else *(A*)(buf + at) = a;
  __ftl_va_put<at + __ftl_va_size<A>>(buf, rest...);
}
extern "C" int printf(const char*, ...) __asm__("__ftl_printf0");
extern "C" __device__ inline int __ftl_printf0(const char* format, ...) { return __ftl_vprintf(format, nullptr); }
namespace std {
template <class... A> __ftl_d int __ftl_device_printf(const char* format, A... a) {
  if constexpr (!sizeof...(A)) return __ftl_vprintf(format, nullptr);
  else {
    alignas(8) char buf[__ftl_va_bytes<A...>()];
    __ftl_va_put<0>(buf, a...);
    return __ftl_vprintf(format, buf);
  }
}
}
template <class A, class... R>
__ftl_d int printf(const char* format, A a, R... rest) { return std::__ftl_device_printf(format, a, rest...); }
#endif
