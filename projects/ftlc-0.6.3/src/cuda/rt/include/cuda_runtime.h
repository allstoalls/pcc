// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#define __CUDA_RUNTIME_H__
#define __DRIVER_TYPES_H__
#define __VECTOR_TYPES_H__
#include "host_defines.h"
#include "vector_types.h"
#include "driver_types.h"
#include "library_types.h"
#ifndef __cplusplus
#include "cuda_runtime_api.h"
typedef unsigned int uint;
typedef unsigned short ushort;
typedef unsigned long ulong;
#else
#ifdef __FTL_NAMES_GLIBCXX__
#include "__ftl_host_std.h"
#endif
#undef __FTL_NAMES_GLIBCXX__
#include "vector_functions.h"
#include "common_functions.h"
#include "device_functions.h"
#include "cache_hints.h"
#include "math_functions.h"
#include "channel_descriptor.h"
#include "cuda_runtime_api.h"
#include "texture_functions.h"

typedef unsigned int uint;
typedef unsigned short ushort;
typedef unsigned long ulong;

template <class T> inline cudaError_t cudaMalloc(T** p, size_t size) { return ::cudaMalloc((void**)p, size); }
template <class T> inline cudaError_t cudaMallocHost(T** p, size_t size, unsigned int flags = 0) {
  return ::cudaHostAlloc((void**)p, size, flags);
}
inline cudaError_t cudaMallocHost(void** p, size_t size, unsigned int flags) { return ::cudaHostAlloc(p, size, flags); }
template <class T> inline cudaError_t cudaHostAlloc(T** p, size_t size, unsigned int flags) {
  return ::cudaHostAlloc((void**)p, size, flags);
}
template <class T> inline cudaError_t cudaHostGetDevicePointer(T** d, void* h, unsigned int flags) {
  return ::cudaHostGetDevicePointer((void**)d, h, flags);
}
template <class T> inline cudaError_t cudaMallocManaged(T** p, size_t size, unsigned int flags = cudaMemAttachGlobal) {
  return ::cudaMallocManaged((void**)p, size, flags);
}
template <class T> inline cudaError_t cudaMallocPitch(T** p, size_t* pitch, size_t w, size_t h) {
  return ::cudaMallocPitch((void**)p, pitch, w, h);
}
template <class T> inline cudaError_t cudaMallocAsync(T** p, size_t size, cudaStream_t s) {
  return ::cudaMallocAsync((void**)p, size, s);
}
inline cudaError_t cudaMallocAsync(void** p, size_t size, cudaMemPool_t pool, cudaStream_t s) {
  return ::cudaMallocFromPoolAsync(p, size, pool, s);
}
template <class T> inline cudaError_t cudaMallocAsync(T** p, size_t size, cudaMemPool_t pool, cudaStream_t s) {
  return ::cudaMallocFromPoolAsync((void**)p, size, pool, s);
}
template <class T> inline cudaError_t cudaMallocFromPoolAsync(T** p, size_t size, cudaMemPool_t pool, cudaStream_t s) {
  return ::cudaMallocFromPoolAsync((void**)p, size, pool, s);
}
template <class T> inline cudaError_t cudaMemcpyToSymbol(T& symbol, const void* src, size_t count, size_t offset = 0,
                                                         enum cudaMemcpyKind kind = cudaMemcpyHostToDevice) {
  return ::cudaMemcpyToSymbol((const void*)&symbol, src, count, offset, kind);
}
template <class T> inline cudaError_t cudaMemcpyFromSymbol(void* dst, T& symbol, size_t count, size_t offset = 0,
                                                           enum cudaMemcpyKind kind = cudaMemcpyDeviceToHost) {
  return ::cudaMemcpyFromSymbol(dst, (const void*)&symbol, count, offset, kind);
}
template <class T>
inline cudaError_t cudaMemcpyToSymbolAsync(T& symbol, const void* src, size_t count, size_t offset = 0,
                                           enum cudaMemcpyKind kind = cudaMemcpyHostToDevice, cudaStream_t s = 0) {
  return ::cudaMemcpyToSymbolAsync((const void*)&symbol, src, count, offset, kind, s);
}
template <class T>
inline cudaError_t cudaMemcpyFromSymbolAsync(void* dst, T& symbol, size_t count, size_t offset = 0,
                                             enum cudaMemcpyKind kind = cudaMemcpyDeviceToHost, cudaStream_t s = 0) {
  return ::cudaMemcpyFromSymbolAsync(dst, (const void*)&symbol, count, offset, kind, s);
}
template <class T> inline cudaError_t cudaGetSymbolAddress(void** p, T& symbol) {
  return ::cudaGetSymbolAddress(p, (const void*)&symbol);
}
template <class U, class T> inline cudaError_t cudaGetSymbolAddress(U** p, T& symbol) {
  return ::cudaGetSymbolAddress((void**)p, (const void*)&symbol);
}
template <class T> inline cudaError_t cudaGetSymbolSize(size_t* size, T& symbol) {
  return ::cudaGetSymbolSize(size, (const void*)&symbol);
}
inline cudaError_t cudaEventCreate(cudaEvent_t* event, unsigned int flags) {
  return ::cudaEventCreateWithFlags(event, flags);
}
inline cudaError_t cudaCreateTextureObject(cudaTextureObject_t* object, const cudaResourceDesc* res,
                                           const cudaTextureDesc* tex) {
  return ::cudaCreateTextureObject(object, res, tex, nullptr);
}
inline cudaError_t cudaMemPrefetchAsync(const void* p, size_t count, int device, cudaStream_t s = 0) {
  cudaMemLocation l = {device < 0 ? cudaMemLocationTypeHost : cudaMemLocationTypeDevice, device < 0 ? 0 : device};
  return ::cudaMemPrefetchAsync(p, count, l, 0, s);
}
inline cudaError_t cudaMemAdvise(const void* p, size_t count, enum cudaMemoryAdvise advice, int device) {
  cudaMemLocation l = {device < 0 ? cudaMemLocationTypeHost : cudaMemLocationTypeDevice, device < 0 ? 0 : device};
  return ::cudaMemAdvise(p, count, advice, l);
}
template <class R, class... A> inline cudaError_t cudaLaunchKernel(R (*f)(A...), dim3 grid, dim3 block, void** args,
                                                                   size_t shmem = 0, cudaStream_t s = 0) {
  return ::cudaLaunchKernel((const void*)f, grid, block, args, shmem, s);
}
template <class R, class... A>
inline cudaError_t cudaLaunchCooperativeKernel(R (*f)(A...), dim3 grid, dim3 block, void** args, size_t shmem = 0,
                                               cudaStream_t s = 0) {
  return ::cudaLaunchCooperativeKernel((const void*)f, grid, block, args, shmem, s);
}
inline cudaError_t cudaGraphInstantiate(cudaGraphExec_t* exec, cudaGraph_t graph, cudaGraphNode_t* errorNode, char* log,
                                        size_t logSize) {
  if (errorNode) *errorNode = nullptr;
  if (log && logSize) *log = 0;
  return ::cudaGraphInstantiate(exec, graph, 0u);
}
inline cudaError_t cudaGraphExecUpdate(cudaGraphExec_t exec, cudaGraph_t graph, cudaGraphNode_t* errorNode,
                                       cudaGraphExecUpdateResult* result) {
  cudaGraphExecUpdateResultInfo info = {};
  cudaError_t e = ::cudaGraphExecUpdate(exec, graph, &info);
  if (errorNode) *errorNode = info.errorNode;
  if (result) *result = info.result;
  return e;
}
inline cudaError_t cudaMemcpyBatchAsync(void* const* to, void* const* from, const size_t* sizes, size_t count,
                                        cudaMemcpyAttributes* attributes, size_t* indices, size_t n, cudaStream_t s) {
  return ::__ftl_cudaMemcpyBatchAsync(to, from, sizes, count, attributes, indices, n, s);
}
inline cudaError_t cudaMemcpyBatchAsync(void** to, void** from, size_t* sizes, size_t count,
                                        cudaMemcpyAttributes* attributes, size_t* indices, size_t n, size_t* failed,
                                        cudaStream_t s) {
  if (failed) *failed = ~(size_t)0;
  return cudaMemcpyBatchAsync(to, from, sizes, count, attributes, indices, n, s);
}
inline cudaError_t cudaMemPrefetchBatchAsync(void** ptrs, size_t* sizes, size_t count, cudaMemLocation* locations,
                                             size_t* indices, size_t n, unsigned long long flags, cudaStream_t stream) {
  if (flags || (count && (!ptrs || !sizes || !locations || !indices || !n || indices[0] != 0)))
    return cudaErrorInvalidValue;
  for (size_t i = 0, k = 0; i < count; ++i) {
    while (k + 1 < n && indices[k + 1] <= i) ++k;
    if (cudaError_t e = cudaMemPrefetchAsync(ptrs[i], sizes[i], locations[k], 0, stream)) return e;
  }
  return cudaSuccess;
}
inline cudaError_t cudaGraphAddDependencies(cudaGraph_t g, const cudaGraphNode_t* from, const cudaGraphNode_t* to,
                                            const cudaGraphEdgeData*, size_t n) {
  return cudaGraphAddDependencies(g, from, to, n);
}
inline cudaError_t cudaGraphRemoveDependencies(cudaGraph_t g, const cudaGraphNode_t* from, const cudaGraphNode_t* to,
                                               const cudaGraphEdgeData*, size_t n) {
  return cudaGraphRemoveDependencies(g, from, to, n);
}
inline cudaError_t __ftl_plain_edges(cudaError_t e, cudaGraphEdgeData* edges, const size_t* n) {
  for (size_t i = 0; !e && edges && i < *n; ++i) edges[i] = {};
  return e;
}
inline cudaError_t cudaGraphGetEdges(cudaGraph_t g, cudaGraphNode_t* from, cudaGraphNode_t* to,
                                     cudaGraphEdgeData* edges, size_t* n) {
  return __ftl_plain_edges(cudaGraphGetEdges(g, from, to, n), edges, n);
}
inline cudaError_t cudaGraphNodeGetDependencies(cudaGraphNode_t node, cudaGraphNode_t* nodes, cudaGraphEdgeData* edges,
                                                size_t* n) {
  return __ftl_plain_edges(cudaGraphNodeGetDependencies(node, nodes, n), edges, n);
}
inline cudaError_t cudaGraphNodeGetDependentNodes(cudaGraphNode_t node, cudaGraphNode_t* nodes,
                                                  cudaGraphEdgeData* edges, size_t* n) {
  return __ftl_plain_edges(cudaGraphNodeGetDependentNodes(node, nodes, n), edges, n);
}
inline cudaError_t cudaGraphAddNode(cudaGraphNode_t* node, cudaGraph_t graph, const cudaGraphNode_t* deps, size_t n,
                                    cudaGraphNodeParams* params) {
  return ::cudaGraphAddNode(node, graph, deps, nullptr, n, params);
}
inline cudaError_t cudaStreamGetCaptureInfo(cudaStream_t stream, cudaStreamCaptureStatus* status,
                                            unsigned long long* id, cudaGraph_t* graph,
                                            const cudaGraphNode_t** dependencies, const cudaGraphEdgeData** edges,
                                            size_t* count) {
  return ::cudaStreamGetCaptureInfo_v3(stream, status, id, graph, dependencies, edges, count);
}
inline cudaError_t cudaStreamUpdateCaptureDependencies(cudaStream_t s, cudaGraphNode_t* deps, size_t n,
                                                       unsigned int flags = 0) {
  return ::cudaStreamUpdateCaptureDependencies(s, deps, nullptr, n, flags);
}
template <class T>
inline cudaError_t cudaGraphAddMemcpyNodeToSymbol(cudaGraphNode_t* node, cudaGraph_t graph, const cudaGraphNode_t* deps,
                                                  size_t n, const T& symbol, const void* src, size_t count,
                                                  size_t offset, cudaMemcpyKind kind) {
  return ::cudaGraphAddMemcpyNodeToSymbol(node, graph, deps, n, (const void*)&symbol, src, count, offset, kind);
}
template <class T>
inline cudaError_t cudaGraphAddMemcpyNodeFromSymbol(cudaGraphNode_t* node, cudaGraph_t graph,
                                                    const cudaGraphNode_t* deps, size_t n, void* dst, const T& symbol,
                                                    size_t count, size_t offset, cudaMemcpyKind kind) {
  return ::cudaGraphAddMemcpyNodeFromSymbol(node, graph, deps, n, dst, (const void*)&symbol, count, offset, kind);
}
template <class T>
inline cudaError_t cudaGraphMemcpyNodeSetParamsToSymbol(cudaGraphNode_t node, const T& symbol, const void* src,
                                                        size_t count, size_t offset, cudaMemcpyKind kind) {
  return ::cudaGraphMemcpyNodeSetParamsToSymbol(node, (const void*)&symbol, src, count, offset, kind);
}
template <class T>
inline cudaError_t cudaGraphMemcpyNodeSetParamsFromSymbol(cudaGraphNode_t node, void* dst, const T& symbol,
                                                          size_t count, size_t offset, cudaMemcpyKind kind) {
  return ::cudaGraphMemcpyNodeSetParamsFromSymbol(node, dst, (const void*)&symbol, count, offset, kind);
}
template <class T>
inline cudaError_t cudaGraphExecMemcpyNodeSetParamsToSymbol(cudaGraphExec_t exec, cudaGraphNode_t node, const T& symbol,
                                                            const void* src, size_t count, size_t offset,
                                                            cudaMemcpyKind kind) {
  return ::cudaGraphExecMemcpyNodeSetParamsToSymbol(exec, node, (const void*)&symbol, src, count, offset, kind);
}
template <class T>
inline cudaError_t cudaGraphExecMemcpyNodeSetParamsFromSymbol(cudaGraphExec_t exec, cudaGraphNode_t node, void* dst,
                                                              const T& symbol, size_t count, size_t offset,
                                                              cudaMemcpyKind kind) {
  return ::cudaGraphExecMemcpyNodeSetParamsFromSymbol(exec, node, dst, (const void*)&symbol, count, offset, kind);
}
template <class R, class... A>
inline cudaError_t cudaOccupancyAvailableDynamicSMemPerBlock(size_t* bytes, R (*f)(A...), int blocks, int size) {
  return ::cudaOccupancyAvailableDynamicSMemPerBlock(bytes, (const void*)f, blocks, size);
}
template <class R, class... A> inline cudaError_t cudaFuncSetSharedMemConfig(R (*f)(A...), cudaSharedMemConfig c) {
  return ::cudaFuncSetSharedMemConfig((const void*)f, c);
}
__device__ inline void cudaGraphSetConditional(cudaGraphConditionalHandle handle, unsigned int value) {
  *(volatile unsigned int*)handle = value;
}
template <class T>
inline cudaError_t cudaLibraryGetGlobal(T** address, size_t* size, cudaLibrary_t library, const char* name) {
  return ::cudaLibraryGetGlobal(reinterpret_cast<void**>(address), size, library, name);
}
template <class T>
inline cudaError_t cudaLibraryGetManaged(T** address, size_t* size, cudaLibrary_t library, const char* name) {
  return ::cudaLibraryGetManaged(reinterpret_cast<void**>(address), size, library, name);
}
template <class T>
inline cudaError_t cudaLibraryGetUnifiedFunction(T** function, cudaLibrary_t library, const char* name) {
  return ::cudaLibraryGetUnifiedFunction(reinterpret_cast<void**>(function), library, name);
}
template <class R, class... A> inline cudaError_t cudaGetKernel(cudaKernel_t* kernel, R (*symbol)(A...)) {
  return ::cudaGetKernel(kernel, reinterpret_cast<const void*>(symbol));
}
template <class R, class... A> inline cudaError_t cudaFuncGetName(const char** name, R (*function)(A...)) {
  return ::cudaFuncGetName(name, reinterpret_cast<const void*>(function));
}
template <class R, class... A> inline cudaError_t cudaFuncGetAttributes(cudaFuncAttributes* a, R (*f)(A...)) {
  return ::cudaFuncGetAttributes(a, (const void*)f);
}
template <class R, class... A> inline cudaError_t cudaFuncSetAttribute(R (*f)(A...), enum cudaFuncAttribute a, int v) {
  return ::cudaFuncSetAttribute((const void*)f, a, v);
}
template <class R, class... A> inline cudaError_t cudaFuncSetCacheConfig(R (*f)(A...), enum cudaFuncCache c) {
  return ::cudaFuncSetCacheConfig((const void*)f, c);
}
template <class R, class... A>
inline cudaError_t cudaOccupancyMaxActiveBlocksPerMultiprocessor(int* blocks, R (*f)(A...), int size, size_t shmem) {
  return ::cudaOccupancyMaxActiveBlocksPerMultiprocessor(blocks, (const void*)f, size, shmem);
}
template <class R, class... A>
inline cudaError_t cudaOccupancyMaxPotentialBlockSizeWithFlags(int* grid, int* block, R (*f)(A...), size_t shmem = 0,
                                                               int limit = 0, unsigned int flags = 0) {
  return ::__ftl_cudaOccupancyMaxPotentialBlockSize(grid, block, (const void*)f, shmem, limit, flags);
}
template <class R, class... A>
inline cudaError_t cudaOccupancyMaxPotentialBlockSize(int* grid, int* block, R (*f)(A...), size_t shmem = 0,
                                                      int limit = 0) {
  return cudaOccupancyMaxPotentialBlockSizeWithFlags(grid, block, f, shmem, limit);
}
inline cudaError_t cudaOccupancyMaxPotentialBlockSize(int* grid, int* block, const void* f, size_t shmem = 0,
                                                      int limit = 0) {
  return ::__ftl_cudaOccupancyMaxPotentialBlockSize(grid, block, f, shmem, limit, 0);
}
template <class R, class... A>
inline cudaError_t cudaOccupancyMaxPotentialBlockSizeVariableSMemWithFlags(int* grid, int* block, R (*f)(A...),
                                                                           size_t (*shmem)(int), int limit = 0,
                                                                           unsigned int flags = 0) {
  if (!grid || !block) return cudaErrorInvalidValue;
  cudaFuncAttributes a;
  int device, processors, full, best = 0, best_grid = 0, best_size = 0;
  if (cudaError_t e = cudaFuncGetAttributes(&a, (const void*)f)) return e;
  if (cudaError_t e = cudaGetDevice(&device)) return e;
  if (cudaError_t e = cudaDeviceGetAttribute(&processors, cudaDevAttrMultiProcessorCount, device)) return e;
  if (cudaError_t e = cudaDeviceGetAttribute(&full, cudaDevAttrMaxThreadsPerMultiProcessor, device)) return e;
  for (int size = limit && limit < a.maxThreadsPerBlock ? limit : a.maxThreadsPerBlock;
       size > 0 && best < full; size = (size - 1) / 32 * 32) {
    int n = 0;
    if (cudaError_t e =
            ::cudaOccupancyMaxActiveBlocksPerMultiprocessorWithFlags(&n, (const void*)f, size, shmem(size), flags))
      return e;
    if (n * size > best) best = n * size, best_size = size, best_grid = n * processors;
  }
  *grid = best_grid, *block = best_size;
  return cudaSuccess;
}
template <class R, class... A>
inline cudaError_t cudaOccupancyMaxPotentialBlockSizeVariableSMem(int* grid, int* block, R (*f)(A...),
                                                                  size_t (*shmem)(int), int limit = 0) {
  return cudaOccupancyMaxPotentialBlockSizeVariableSMemWithFlags(grid, block, f, shmem, limit);
}
template <class... P, class... A>
inline cudaError_t cudaLaunchKernelEx(const cudaLaunchConfig_t* config, void (*kernel)(P...), A&&... args) {
  return [&](P... p) {
    void* v[] = {(void*)__builtin_addressof(p)..., nullptr};
    return ::cudaLaunchKernelExC(config, (const void*)kernel, v);
  }((A&&)args...);
}
template <class... A>
inline cudaError_t cudaLaunchKernelEx(const cudaLaunchConfig_t* config, cudaKernel_t kernel, A&&... args) {
  void* v[] = {(void*)__builtin_addressof(args)..., nullptr};
  return ::cudaLaunchKernelExC(config, kernel, v);
}
#endif
