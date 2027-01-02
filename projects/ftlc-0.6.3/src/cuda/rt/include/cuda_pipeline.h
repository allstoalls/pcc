// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include "device_functions.h"
#include "math_functions.h"

#if defined(__CUDA_ARCH__) && __CUDA_ARCH__ >= 800
__ftl_d void __pipeline_memcpy_async(void* __restrict__ to, const void* __restrict__ from, size_t bytes,
                                     size_t zero_fill = 0) {
  const unsigned at = (unsigned)__cvta_generic_to_shared(to), read = (unsigned)(bytes - zero_fill);
  if (bytes == 16)
    asm volatile("cp.async.cg.shared.global [%0], [%1], 16, %2;" ::"r"(at), "l"(from), "r"(read) : "memory");
  else if (bytes == 8)
    asm volatile("cp.async.ca.shared.global [%0], [%1], 8, %2;" ::"r"(at), "l"(from), "r"(read) : "memory");
  else if (bytes == 4)
    asm volatile("cp.async.ca.shared.global [%0], [%1], 4, %2;" ::"r"(at), "l"(from), "r"(read) : "memory");
}
__ftl_d void __pipeline_commit() { asm volatile("cp.async.commit_group;" ::: "memory"); }
__ftl_d void __pipeline_wait_prior(unsigned open) {
  switch (open) {
    case 0: asm volatile("cp.async.wait_group 0;" ::: "memory"); break;
    case 1: asm volatile("cp.async.wait_group 1;" ::: "memory"); break;
    case 2: asm volatile("cp.async.wait_group 2;" ::: "memory"); break;
    case 3: asm volatile("cp.async.wait_group 3;" ::: "memory"); break;
    default: asm volatile("cp.async.wait_group 4;" ::: "memory");
  }
}
__ftl_d void __ftl_pipeline_wait_all() { asm volatile("cp.async.wait_all;" ::: "memory"); }
#else
__ftl_d void __pipeline_memcpy_async(void* __restrict__ to, const void* __restrict__ from, size_t bytes,
                                     size_t zero_fill = 0) {
  const size_t read = bytes - zero_fill;
  if (bytes == 16 && !zero_fill) {
    *(uint4*)to = *(const uint4*)from;
  } else if (!(read & 3u)) {
    for (size_t i = 0; i < bytes / 4; ++i) ((unsigned*)to)[i] = i < read / 4 ? ((const unsigned*)from)[i] : 0;
  } else {
    for (size_t i = 0; i < bytes; ++i) ((char*)to)[i] = i < read ? ((const char*)from)[i] : 0;
  }
}
__ftl_d void __pipeline_commit() {}
__ftl_d void __pipeline_wait_prior(unsigned) { __threadfence_block(); }
__ftl_d void __ftl_pipeline_wait_all() {}
#endif

typedef unsigned long __mbarrier_t;
typedef unsigned long __mbarrier_token_t;
#if !defined(__CUDA_ARCH__) || __CUDA_ARCH__ >= 800
#define __FTL_MB(b) (unsigned)__cvta_generic_to_shared(b)
__ftl_d void __mbarrier_init(__mbarrier_t* b, unsigned count) {
  asm volatile("mbarrier.init.shared.b64 [%0], %1;" ::"r"(__FTL_MB(b)), "r"(count) : "memory");
}
__ftl_d void __mbarrier_inval(__mbarrier_t* b) {
  asm volatile("mbarrier.inval.shared.b64 [%0];" ::"r"(__FTL_MB(b)) : "memory");
}
__ftl_d __mbarrier_token_t __mbarrier_arrive(__mbarrier_t* b) {
  __mbarrier_token_t phase;
  asm volatile("mbarrier.arrive.shared.b64 %0, [%1];" : "=l"(phase) : "r"(__FTL_MB(b)) : "memory");
  return phase;
}
__ftl_d __mbarrier_token_t __mbarrier_arrive_and_drop(__mbarrier_t* b) {
  __mbarrier_token_t phase;
  asm volatile("mbarrier.arrive_drop.shared.b64 %0, [%1];" : "=l"(phase) : "r"(__FTL_MB(b)) : "memory");
  return phase;
}
__ftl_d unsigned __mbarrier_token_pending_count(__mbarrier_token_t phase) {
  unsigned count;
  asm("mbarrier.pending_count.b64 %0, %1;" : "=r"(count) : "l"(phase));
  return count;
}
__ftl_d bool __mbarrier_test_wait(__mbarrier_t* b, __mbarrier_token_t phase) {
  unsigned done;
  asm volatile("{ .reg .pred p; mbarrier.test_wait.shared.b64 p, [%1], %2; selp.b32 %0, 1, 0, p; }"
               : "=r"(done) : "r"(__FTL_MB(b)), "l"(phase) : "memory");
  return done;
}
__ftl_d bool __mbarrier_test_wait_parity(__mbarrier_t* b, bool odd) {
  unsigned done;
  asm volatile("{ .reg .pred p; mbarrier.test_wait.parity.shared.b64 p, [%1], %2; selp.b32 %0, 1, 0, p; }"
               : "=r"(done) : "r"(__FTL_MB(b)), "r"((unsigned)odd) : "memory");
  return done;
}
__ftl_d bool __mbarrier_try_wait(__mbarrier_t* b, __mbarrier_token_t phase, unsigned nanoseconds) {
#if __CUDA_ARCH__ >= 900
  unsigned done;
  asm volatile("{ .reg .pred p; mbarrier.try_wait.shared.b64 p, [%1], %2, %3; selp.b32 %0, 1, 0, p; }"
               : "=r"(done) : "r"(__FTL_MB(b)), "l"(phase), "r"(nanoseconds) : "memory");
  return done;
#else
  return __mbarrier_test_wait(b, phase);
#endif
}
__ftl_d bool __mbarrier_try_wait_parity(__mbarrier_t* b, bool odd, unsigned nanoseconds) {
#if __CUDA_ARCH__ >= 900
  unsigned done;
  asm volatile("{ .reg .pred p; mbarrier.try_wait.parity.shared.b64 p, [%1], %2, %3; selp.b32 %0, 1, 0, p; }"
               : "=r"(done) : "r"(__FTL_MB(b)), "r"((unsigned)odd), "r"(nanoseconds) : "memory");
  return done;
#else
  return __mbarrier_test_wait_parity(b, odd);
#endif
}
__ftl_d void __pipeline_arrive_on(__mbarrier_t* b) {
  asm volatile("cp.async.mbarrier.arrive.shared.b64 [%0];" ::"r"(__FTL_MB(b)) : "memory");
}
#undef __FTL_MB
#endif

namespace nvcuda::experimental {
class pipeline {
  size_t __batches = 0;

 public:
  __device__ pipeline() {}
  pipeline(const pipeline&) = delete;
  pipeline& operator=(const pipeline&) = delete;
  __device__ size_t commit() { return __pipeline_commit(), __batches++; }
  __device__ void wait(size_t batch) {
    __pipeline_wait_prior(batch < __batches ? (unsigned)(__batches - batch - 1) : 0u);
  }
  template <unsigned Open> __device__ void wait_prior() { __pipeline_wait_prior(Open); }
  __device__ void commit_and_wait() { wait(commit()); }
};
template <class T> __ftl_d void memcpy_async(T& to, const T& from, pipeline&) {
  constexpr size_t part = alignof(T) < 16 ? alignof(T) : 16;
  if constexpr (part < 4) {
    to = from;
  } else {
    for (size_t i = 0; i < sizeof(T); i += part)
      __pipeline_memcpy_async((char*)&to + i, (const char*)&from + i, part);
  }
}
}
