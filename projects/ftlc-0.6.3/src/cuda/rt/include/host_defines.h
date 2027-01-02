// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#ifndef CUDARTAPI
#define CUDARTAPI
#define CUDARTAPI_CDECL
#define CUDAAPI
#endif
#ifndef __cuda_builtin_vector_align
#define __cuda_builtin_vector_align(n) __attribute__((aligned(n)))
#endif
#ifndef __align__
#define __align__(n) __attribute__((aligned(n)))
#endif
#define __builtin_align__(n) __align__(n)
#define __CUDA_ALIGN__(n) __align__(n)
#define __cdecl
#define __cudart_builtin__
#define __device_builtin__
#define __device_builtin_surface_type__
#define __device_builtin_texture_type__
#define __CUDA_API_VER_MAJOR__ 13
#define __CUDA_API_VER_MINOR__ 0
#define __CUDA_ARCH_HAS_FEATURE__(feature) __CUDA_ARCH_FEAT_##feature
#define __NV_SILENCE_DEPRECATION_BEGIN
#define __NV_SILENCE_DEPRECATION_END
#ifndef __restrict
#define __restrict __restrict__
#endif
#ifndef __thread__
#define __thread__ __thread
#endif
#define __ftl_hd static inline __host__ __device__ __attribute__((always_inline))
#define __ftl_d static inline __device__ __attribute__((always_inline))
#ifndef __cplusplus
#undef __ftl_hd
#define __ftl_hd static inline __attribute__((always_inline))
#endif
#ifdef __cplusplus
extern "C" __device__ void __ftl_launch_bounds(int threads, int blocks, int cluster) __asm__("ptx-limit:launch");
extern "C" __device__ void __ftl_cluster_dims(int x, int y, int z) __asm__("ptx-limit:cluster");
extern "C" __device__ void __ftl_maxnreg(int registers) __asm__("ptx-limit:registers");
template <int Threads, int Blocks = 0, int Cluster = 0>
__ftl_d void __ftl__launch_bounds__() { __ftl_launch_bounds(Threads, Blocks, Cluster); }
template <int X, int Y = 1, int Z = 1> __ftl_d void __ftl__cluster_dims__() { __ftl_cluster_dims(X, Y, Z); }
template <int N> __ftl_d void __ftl__maxnreg__() { __ftl_maxnreg(N); }
template <int... N> __ftl_d void __ftl__block_size__() {
  static_assert(sizeof...(N) == 0, "FTLC does not support __block_size__: give the block at the launch");
}
#endif
