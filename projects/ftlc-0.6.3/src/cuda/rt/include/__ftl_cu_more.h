// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <stdint.h>
#include <string.h>

#include "cuda_runtime_api.h"

typedef struct CUmemPoolHandle_st* CUmemoryPool;
typedef struct cudaGraph* CUgraph;
typedef struct cudaGraphNode* CUgraphNode;
typedef struct cudaGraphExec* CUgraphExec;
typedef struct CUkern_st* CUkernel;
typedef struct CUlib_st* CUlibrary;
typedef struct CUgreenCtx_st* CUgreenCtx;
typedef struct CUdevResourceDesc_st* CUdevResourceDesc;
#define CUDA_CB
#define CU_STREAM_LEGACY ((CUstream)0x1)
#define CU_STREAM_PER_THREAD ((CUstream)0x2)

typedef enum CUpointer_attribute_enum {
  CU_POINTER_ATTRIBUTE_CONTEXT = 1,
  CU_POINTER_ATTRIBUTE_MEMORY_TYPE = 2,
  CU_POINTER_ATTRIBUTE_DEVICE_POINTER = 3,
  CU_POINTER_ATTRIBUTE_HOST_POINTER = 4,
  CU_POINTER_ATTRIBUTE_P2P_TOKENS = 5,
  CU_POINTER_ATTRIBUTE_SYNC_MEMOPS = 6,
  CU_POINTER_ATTRIBUTE_BUFFER_ID = 7,
  CU_POINTER_ATTRIBUTE_IS_MANAGED = 8,
  CU_POINTER_ATTRIBUTE_DEVICE_ORDINAL = 9,
  CU_POINTER_ATTRIBUTE_IS_LEGACY_CUDA_IPC_CAPABLE = 10,
  CU_POINTER_ATTRIBUTE_RANGE_START_ADDR = 11,
  CU_POINTER_ATTRIBUTE_RANGE_SIZE = 12,
  CU_POINTER_ATTRIBUTE_MAPPED = 13,
  CU_POINTER_ATTRIBUTE_ALLOWED_HANDLE_TYPES = 14,
  CU_POINTER_ATTRIBUTE_IS_GPU_DIRECT_RDMA_CAPABLE = 15,
  CU_POINTER_ATTRIBUTE_ACCESS_FLAGS = 16,
  CU_POINTER_ATTRIBUTE_MEMPOOL_HANDLE = 17,
  CU_POINTER_ATTRIBUTE_MAPPING_SIZE = 18,
  CU_POINTER_ATTRIBUTE_MAPPING_BASE_ADDR = 19,
  CU_POINTER_ATTRIBUTE_MEMORY_BLOCK_ID = 20
} CUpointer_attribute;
typedef enum CUmemPool_attribute_enum {
  CU_MEMPOOL_ATTR_REUSE_FOLLOW_EVENT_DEPENDENCIES = 1,
  CU_MEMPOOL_ATTR_REUSE_ALLOW_OPPORTUNISTIC = 2,
  CU_MEMPOOL_ATTR_REUSE_ALLOW_INTERNAL_DEPENDENCIES = 3,
  CU_MEMPOOL_ATTR_RELEASE_THRESHOLD = 4,
  CU_MEMPOOL_ATTR_RESERVED_MEM_CURRENT = 5,
  CU_MEMPOOL_ATTR_RESERVED_MEM_HIGH = 6,
  CU_MEMPOOL_ATTR_USED_MEM_CURRENT = 7,
  CU_MEMPOOL_ATTR_USED_MEM_HIGH = 8
} CUmemPool_attribute;
typedef struct CUmemPoolProps_st {
  CUmemAllocationType allocType;
  CUmemAllocationHandleType handleTypes;
  CUmemLocation location;
  void* win32SecurityAttributes;
  size_t maxSize;
  unsigned short usage;
  unsigned char reserved[54];
} CUmemPoolProps;
typedef enum CUstreamCaptureStatus_enum {
  CU_STREAM_CAPTURE_STATUS_NONE = 0, CU_STREAM_CAPTURE_STATUS_ACTIVE = 1, CU_STREAM_CAPTURE_STATUS_INVALIDATED = 2
} CUstreamCaptureStatus;
typedef enum CUstreamCaptureMode_enum {
  CU_STREAM_CAPTURE_MODE_GLOBAL = 0, CU_STREAM_CAPTURE_MODE_THREAD_LOCAL = 1, CU_STREAM_CAPTURE_MODE_RELAXED = 2
} CUstreamCaptureMode;
typedef void (*CUstreamCallback)(CUstream stream, CUresult status, void* userData);
typedef enum CUdriverProcAddress_flags_enum {
  CU_GET_PROC_ADDRESS_DEFAULT = 0,
  CU_GET_PROC_ADDRESS_LEGACY_STREAM = 1,
  CU_GET_PROC_ADDRESS_PER_THREAD_DEFAULT_STREAM = 2
} CUdriverProcAddress_flags;
typedef enum CUevent_record_flags_enum {
  CU_EVENT_RECORD_DEFAULT = 0,
  CU_EVENT_RECORD_EXTERNAL = 1
} CUevent_record_flags;
typedef enum CUevent_wait_flags_enum { CU_EVENT_WAIT_DEFAULT = 0, CU_EVENT_WAIT_EXTERNAL = 1 } CUevent_wait_flags;
typedef struct CUmemcpyAttributes_st {
  CUmemcpySrcAccessOrder srcAccessOrder;
  CUmemLocation srcLocHint, dstLocHint;
  unsigned int flags;
} CUmemcpyAttributes;
typedef struct CUDA_KERNEL_NODE_PARAMS_v2_st {
  CUfunction func;
  unsigned int gridDimX, gridDimY, gridDimZ;
  unsigned int blockDimX, blockDimY, blockDimZ;
  unsigned int sharedMemBytes;
  void** kernelParams;
  void** extra;
  CUkernel kern;
  CUcontext ctx;
} CUDA_KERNEL_NODE_PARAMS;
typedef CUDA_KERNEL_NODE_PARAMS CUDA_KERNEL_NODE_PARAMS_v3;
typedef struct CUDA_MEMCPY_NODE_PARAMS_st {
  int flags, reserved;
  CUcontext copyCtx;
  CUDA_MEMCPY3D copyParams;
} CUDA_MEMCPY_NODE_PARAMS;
typedef struct CUDA_MEM_ALLOC_NODE_PARAMS_v2_st {
  CUmemPoolProps poolProps;
  const CUmemAccessDesc* accessDescs;
  size_t accessDescCount, bytesize;
  CUdeviceptr dptr;
} CUDA_MEM_ALLOC_NODE_PARAMS_v2;
typedef CUDA_MEM_ALLOC_NODE_PARAMS_v2 CUDA_MEM_ALLOC_NODE_PARAMS;
typedef enum CUkernelNodeAttrID_enum {
  CU_KERNEL_NODE_ATTRIBUTE_CACHE_ACCESS = 1,
  CU_KERNEL_NODE_ATTRIBUTE_PRIORITY = 8
} CUkernelNodeAttrID;
typedef union CUkernelNodeAttrValue_union { int cooperative, priority; uint64_t raw[8]; } CUkernelNodeAttrValue;
typedef enum CUlibraryOption_enum {
  CU_LIBRARY_HOST_UNIVERSAL_FUNCTION_AND_DATA_TABLE = 0, CU_LIBRARY_BINARY_IS_PRESERVED = 1, CU_LIBRARY_NUM_OPTIONS
} CUlibraryOption;
typedef enum CUdevResourceType_enum { CU_DEV_RESOURCE_TYPE_INVALID = 0, CU_DEV_RESOURCE_TYPE_SM = 1 } CUdevResourceType;
typedef struct CUdevSmResource_st {
  unsigned int smCount, minSmPartitionSize, smCoscheduledAlignment, flags;
} CUdevSmResource;
typedef struct CUdevResource_st {
  CUdevResourceType type;
  unsigned char _internal_padding[92];
  union { CUdevSmResource sm; unsigned char _oversize[40]; };
  struct CUdevResource_st* nextResource;
} CUdevResource;
typedef struct CU_DEV_SM_RESOURCE_GROUP_PARAMS_st {
  unsigned int smCount, coscheduledSmCount, preferredCoscheduledSmCount, flags, reserved[12];
} CU_DEV_SM_RESOURCE_GROUP_PARAMS;
enum { CU_GREEN_CTX_DEFAULT_STREAM = 1 };

extern "C" void __ftl_cuda_restore_error(cudaError_t error);
extern "C" cudaError_t cudaProfilerStart(void);
extern "C" cudaError_t cudaProfilerStop(void);
struct __ftl_driver_call {
  cudaError_t previous = cudaPeekAtLastError();
  CUresult translate(cudaError_t error) const {
    if (error) __ftl_cuda_restore_error(previous);
    switch (error) {
    case cudaErrorInvalidConfiguration:
    case cudaErrorInvalidPitchValue:
    case cudaErrorInvalidMemcpyDirection: return CUDA_ERROR_INVALID_VALUE;
    default: return static_cast<CUresult>(error);
    }
  }
};
#define __ftl_cu(...) __ftl_driver_call{}.translate(__VA_ARGS__)
inline CUresult cuStreamCreateWithPriority(CUstream* s, unsigned int flags, int priority) {
  return __ftl_cu(cudaStreamCreateWithPriority(s, flags, priority));
}
inline CUresult cuStreamGetPriority(CUstream s, int* priority) { return __ftl_cu(cudaStreamGetPriority(s, priority)); }
inline CUresult cuStreamGetFlags(CUstream s, unsigned int* flags) { return __ftl_cu(cudaStreamGetFlags(s, flags)); }
inline CUresult cuStreamGetId(CUstream s, unsigned long long* id) { return __ftl_cu(cudaStreamGetId(s, id)); }
inline CUresult cuStreamGetDevice(CUstream s, CUdevice* device) { return __ftl_cu(cudaStreamGetDevice(s, device)); }
inline CUresult cuStreamGetCtx_v2(CUstream s, CUcontext* ctx, CUgreenCtx* green) {
  return *green = nullptr, cuStreamGetCtx(s, ctx);
}
inline CUresult cuStreamIsCapturing(CUstream s, CUstreamCaptureStatus* status) {
  return __ftl_cu(cudaStreamIsCapturing(s, (cudaStreamCaptureStatus*)status));
}
inline CUresult cuStreamAddCallback(CUstream stream, CUstreamCallback callback, void* data, unsigned int flags) {
  if (!callback || flags) return CUDA_ERROR_INVALID_VALUE;
  struct Call { CUstreamCallback callback; void* data; };
  auto* call = new Call{callback, data};
  const auto error = __ftl_cu(cudaStreamAddCallback(stream, [](cudaStream_t on, cudaError_t status, void* user) {
    auto* pending = static_cast<Call*>(user);
    pending->callback(on, static_cast<CUresult>(status), pending->data);
    delete pending;
  }, call, flags));
  if (error) delete call;
  return error;
}
inline CUresult cuThreadExchangeStreamCaptureMode(CUstreamCaptureMode* mode) {
  if (!mode) return CUDA_ERROR_INVALID_VALUE;
  auto requested = static_cast<cudaStreamCaptureMode>(*mode);
  const auto error = __ftl_cu(cudaThreadExchangeStreamCaptureMode(&requested));
  *mode = static_cast<CUstreamCaptureMode>(requested);
  return error;
}
typedef enum CUstreamUpdateCaptureDependencies_flags_enum {
  CU_STREAM_ADD_CAPTURE_DEPENDENCIES = 0, CU_STREAM_SET_CAPTURE_DEPENDENCIES = 1
} CUstreamUpdateCaptureDependencies_flags;
typedef enum CUgraphNodeType_enum {
  CU_GRAPH_NODE_TYPE_KERNEL = 0,
  CU_GRAPH_NODE_TYPE_MEMCPY = 1,
  CU_GRAPH_NODE_TYPE_MEMSET = 2,
  CU_GRAPH_NODE_TYPE_HOST = 3,
  CU_GRAPH_NODE_TYPE_GRAPH = 4,
  CU_GRAPH_NODE_TYPE_EMPTY = 5,
  CU_GRAPH_NODE_TYPE_WAIT_EVENT = 6,
  CU_GRAPH_NODE_TYPE_EVENT_RECORD = 7,
  CU_GRAPH_NODE_TYPE_EXT_SEMAS_SIGNAL = 8,
  CU_GRAPH_NODE_TYPE_EXT_SEMAS_WAIT = 9,
  CU_GRAPH_NODE_TYPE_MEM_ALLOC = 10,
  CU_GRAPH_NODE_TYPE_MEM_FREE = 11,
  CU_GRAPH_NODE_TYPE_BATCH_MEM_OP = 12,
  CU_GRAPH_NODE_TYPE_CONDITIONAL = 13
} CUgraphNodeType;
typedef enum CUgraphConditionalNodeType_enum {
  CU_GRAPH_COND_TYPE_IF = 0,
  CU_GRAPH_COND_TYPE_WHILE = 1,
  CU_GRAPH_COND_TYPE_SWITCH = 2
} CUgraphConditionalNodeType;
typedef cudaGraphConditionalHandle CUgraphConditionalHandle;
typedef struct CUgraphEdgeData_st { unsigned char from_port, to_port, type, reserved[5]; } CUgraphEdgeData;
typedef struct CUDA_CONDITIONAL_NODE_PARAMS {
  CUgraphConditionalHandle handle;
  CUgraphConditionalNodeType type;
  unsigned int size;
  CUgraph* phGraph_out;
  CUcontext ctx;
} CUDA_CONDITIONAL_NODE_PARAMS;
typedef struct CUgraphNodeParams_st {
  CUgraphNodeType type;
  int reserved0[3];
  union {
    long long reserved1[29];
    CUDA_KERNEL_NODE_PARAMS_v3 kernel;
    CUDA_MEMCPY_NODE_PARAMS memcpy;
    CUDA_MEM_ALLOC_NODE_PARAMS_v2 alloc;
    struct {
      CUdeviceptr dst;
      size_t pitch;
      unsigned int value, elementSize;
      size_t width, height;
      CUcontext ctx;
    } memset;
    struct { CUhostFn fn; void* userData; } host;
    struct { CUgraph graph; int ownership; } graph;
    struct { CUevent event; } eventWait, eventRecord;
    struct { CUdeviceptr dptr; } free;
    CUDA_CONDITIONAL_NODE_PARAMS conditional;
  };
  long long reserved2;
} CUgraphNodeParams;
extern "C" CUresult cuGraphAddNode_v2(CUgraphNode* node, CUgraph graph, const CUgraphNode* after,
                                      const CUgraphEdgeData* edges, size_t n, CUgraphNodeParams* p);
inline CUresult __ftl_cuGraphAddNode(CUgraphNode* node, CUgraph graph, const CUgraphNode* after, size_t n,
                                     CUgraphNodeParams* p) {
  return cuGraphAddNode_v2(node, graph, after, nullptr, n, p);
}
inline CUresult cuGraphAddNode(CUgraphNode* node, CUgraph graph, const CUgraphNode* after, const CUgraphEdgeData* edges,
                               size_t n, CUgraphNodeParams* p) {
  return cuGraphAddNode_v2(node, graph, after, edges, n, p);
}
#define __FTL_GRAPH_ADD_PICK(a,b,c,d,e,f,fn,...) fn
#define cuGraphAddNode(...) __FTL_GRAPH_ADD_PICK(__VA_ARGS__, cuGraphAddNode_v2, __ftl_cuGraphAddNode)(__VA_ARGS__)
inline CUresult cuGraphNodeGetType(CUgraphNode node, CUgraphNodeType* type) {
  return __ftl_cu(cudaGraphNodeGetType(node, (cudaGraphNodeType*)type));
}
inline CUresult __ftl_cuGraphNodeGetDependentNodes(CUgraphNode node, CUgraphNode* nodes, size_t* n) {
  return __ftl_cu(cudaGraphNodeGetDependentNodes(node, nodes, n));
}
inline CUresult cuGraphNodeGetDependentNodes(CUgraphNode node, CUgraphNode* nodes, CUgraphEdgeData* edges, size_t* n) {
  const CUresult e = __ftl_cuGraphNodeGetDependentNodes(node, nodes, n);
  if (!e && edges) memset(edges, 0, *n * sizeof *edges);
  return e;
}
inline CUresult __ftl_cuStreamGetCaptureInfo(CUstream s, CUstreamCaptureStatus* status, cuuint64_t* id, CUgraph* graph,
                                             const CUgraphNode** after, size_t* n) {
  return __ftl_cu(cudaStreamGetCaptureInfo_v3(s, (cudaStreamCaptureStatus*)status, (unsigned long long*)id, graph,
                                              after, nullptr, n));
}
inline CUresult cuStreamGetCaptureInfo(CUstream s, CUstreamCaptureStatus* status, cuuint64_t* id, CUgraph* graph,
                                       const CUgraphNode** after, const CUgraphEdgeData** edges, size_t* n) {
  return __ftl_cu(cudaStreamGetCaptureInfo_v3(s, (cudaStreamCaptureStatus*)status, (unsigned long long*)id, graph,
                                              after, (const cudaGraphEdgeData**)edges, n));
}
inline CUresult cuStreamUpdateCaptureDependencies(CUstream s, CUgraphNode* after, const CUgraphEdgeData* edges,
                                                  size_t n, unsigned int flags) {
  return __ftl_cu(cudaStreamUpdateCaptureDependencies(s, after, (const cudaGraphEdgeData*)edges, n, flags));
}
inline CUresult __ftl_cuStreamUpdateCaptureDependencies(CUstream s, CUgraphNode* after, size_t n, unsigned int flags) {
  return cuStreamUpdateCaptureDependencies(s, after, nullptr, n, flags);
}
inline CUresult cuMemcpyPeerAsync(CUdeviceptr to, CUcontext, CUdeviceptr from, CUcontext, size_t n, CUstream s) {
  return __ftl_cu(cudaMemcpyPeerAsync((void*)to, 0, (const void*)from, 0, n, s));
}
typedef enum CUsharedconfig_enum {
  CU_SHARED_MEM_CONFIG_DEFAULT_BANK_SIZE = 0,
  CU_SHARED_MEM_CONFIG_FOUR_BYTE_BANK_SIZE = 1,
  CU_SHARED_MEM_CONFIG_EIGHT_BYTE_BANK_SIZE = 2
} CUsharedconfig;
typedef enum CUlimit_enum {
  CU_LIMIT_STACK_SIZE = 0,
  CU_LIMIT_PRINTF_FIFO_SIZE = 1,
  CU_LIMIT_MALLOC_HEAP_SIZE = 2
} CUlimit;
typedef struct CUdevprop_st {
  int maxThreadsPerBlock, maxThreadsDim[3], maxGridSize[3], sharedMemPerBlock, totalConstantMemory, SIMDWidth, memPitch,
      regsPerBlock, clockRate, textureAlign;
} CUdevprop;
inline CUresult cuCtxGetSharedMemConfig(CUsharedconfig* c) {
  return __ftl_cu(cudaDeviceGetSharedMemConfig((cudaSharedMemConfig*)c));
}
inline CUresult cuCtxSetSharedMemConfig(CUsharedconfig c) {
  return __ftl_cu(cudaDeviceSetSharedMemConfig((cudaSharedMemConfig)c));
}
inline CUresult cuFuncSetSharedMemConfig(CUfunction, CUsharedconfig c) { return cuCtxSetSharedMemConfig(c); }
inline CUresult cuCtxGetCacheConfig(CUfunc_cache* c) { return __ftl_cu(cudaDeviceGetCacheConfig((cudaFuncCache*)c)); }
inline CUresult cuCtxSetCacheConfig(CUfunc_cache c) { return __ftl_cu(cudaDeviceSetCacheConfig((cudaFuncCache)c)); }
inline CUresult cuCtxGetLimit(size_t* v, CUlimit limit) { return __ftl_cu(cudaDeviceGetLimit(v, (cudaLimit)limit)); }
inline CUresult cuCtxSetLimit(CUlimit limit, size_t v) { return __ftl_cu(cudaDeviceSetLimit((cudaLimit)limit, v)); }
inline CUresult cuCtxAttach(CUcontext* ctx, unsigned int flags) {
  if (!ctx || flags) return CUDA_ERROR_INVALID_VALUE;
  const CUresult error = cuCtxGetCurrent(ctx);
  return error || *ctx ? error : CUDA_ERROR_INVALID_CONTEXT;
}
inline CUresult cuCtxDetach(CUcontext ctx) {
  CUcontext current = nullptr;
  const CUresult error = cuCtxGetCurrent(&current);
  return error || (ctx && ctx == current) ? error : CUDA_ERROR_INVALID_CONTEXT;
}
inline CUresult cuDeviceGetProperties(CUdevprop* p, CUdevice d) {
  cudaDeviceProp q;
  if (const auto error = __ftl_cu(cudaGetDeviceProperties(&q, d))) return error;
  *p = {q.maxThreadsPerBlock, {q.maxThreadsDim[0], q.maxThreadsDim[1], q.maxThreadsDim[2]},
        {q.maxGridSize[0], q.maxGridSize[1], q.maxGridSize[2]}, (int)q.sharedMemPerBlock, (int)q.totalConstMem,
        q.warpSize, (int)q.memPitch, q.regsPerBlock, q.clockRate, (int)q.textureAlignment};
  return CUDA_SUCCESS;
}
inline CUresult cuProfilerInitialize(const char*, const char*, int) { return CUDA_ERROR_PROFILER_DISABLED; }
inline CUresult cuProfilerStart(void) { return __ftl_cu(cudaProfilerStart()); }
inline CUresult cuProfilerStop(void) { return __ftl_cu(cudaProfilerStop()); }
inline CUresult cuOccupancyMaxActiveBlocksPerMultiprocessorWithFlags(int* n, CUfunction f, int size, size_t shared,
                                                                     unsigned int) {
  return cuOccupancyMaxActiveBlocksPerMultiprocessor(n, f, size, shared);
}
inline CUresult cuOccupancyMaxPotentialBlockSizeWithFlags(int* grid, int* block, CUfunction f,
                                                          CUoccupancyB2DSize to_size, size_t shared, int limit,
                                                          unsigned int flags) {
  return flags & ~(unsigned)CU_OCCUPANCY_DISABLE_CACHING_OVERRIDE
      ? CUDA_ERROR_INVALID_VALUE
      : cuOccupancyMaxPotentialBlockSize(grid, block, f, to_size, shared, limit);
}
inline CUresult cuArrayGetDescriptor(CUDA_ARRAY_DESCRIPTOR* d, CUarray a) {
  CUDA_ARRAY3D_DESCRIPTOR e;
  if (CUresult r = cuArray3DGetDescriptor(&e, a)) return r;
  return *d = {e.Width, e.Height, e.Format, e.NumChannels}, CUDA_SUCCESS;
}
inline CUresult __ftl_cu_bytes(CUDA_MEMCPY2D c, size_t n) { return c.WidthInBytes = n, c.Height = 1, cuMemcpy2D(&c); }
inline CUresult cuMemcpyHtoA(CUarray to, size_t at, const void* from, size_t n) {
  CUDA_MEMCPY2D c = {};
  c.srcMemoryType = CU_MEMORYTYPE_HOST, c.srcHost = from, c.dstMemoryType = CU_MEMORYTYPE_ARRAY, c.dstArray = to,
  c.dstXInBytes = at;
  return __ftl_cu_bytes(c, n);
}
inline CUresult cuMemcpyAtoH(void* to, CUarray from, size_t at, size_t n) {
  CUDA_MEMCPY2D c = {};
  c.srcMemoryType = CU_MEMORYTYPE_ARRAY, c.srcArray = from, c.srcXInBytes = at, c.dstMemoryType = CU_MEMORYTYPE_HOST,
  c.dstHost = to;
  return __ftl_cu_bytes(c, n);
}
inline CUresult cuMemcpyDtoA(CUarray to, size_t at, CUdeviceptr from, size_t n) {
  CUDA_MEMCPY2D c = {};
  c.srcMemoryType = CU_MEMORYTYPE_DEVICE, c.srcDevice = from, c.dstMemoryType = CU_MEMORYTYPE_ARRAY, c.dstArray = to,
  c.dstXInBytes = at;
  return __ftl_cu_bytes(c, n);
}
inline CUresult cuMemcpyAtoD(CUdeviceptr to, CUarray from, size_t at, size_t n) {
  CUDA_MEMCPY2D c = {};
  c.srcMemoryType = CU_MEMORYTYPE_ARRAY, c.srcArray = from, c.srcXInBytes = at, c.dstMemoryType = CU_MEMORYTYPE_DEVICE,
  c.dstDevice = to;
  return __ftl_cu_bytes(c, n);
}
inline CUresult cuMemcpyAtoA(CUarray to, size_t to_at, CUarray from, size_t from_at, size_t n) {
  CUDA_MEMCPY2D c = {};
  c.srcMemoryType = CU_MEMORYTYPE_ARRAY, c.srcArray = from, c.srcXInBytes = from_at,
  c.dstMemoryType = CU_MEMORYTYPE_ARRAY, c.dstArray = to, c.dstXInBytes = to_at;
  return __ftl_cu_bytes(c, n);
}
inline CUresult cuMemcpyPeer(CUdeviceptr to, CUcontext, CUdeviceptr from, CUcontext, size_t n) {
  return cuMemcpy(to, from, n);
}
#define __FTL_CU_V2(NAME) inline constexpr auto& NAME##_v2 = NAME;
inline CUresult cuCtxCreate_v2(CUcontext* ctx, unsigned int flags, CUdevice d) { return cuCtxCreate(ctx, flags, d); }
inline CUresult __ftl_cuGetProcAddress(const char* symbol, void** address, int version, unsigned long long flags) {
  if (!address) return CUDA_ERROR_INVALID_VALUE;
  void* target = nullptr;
  if (const auto error = cuGetProcAddress(symbol, &target, version, flags, nullptr)) return error;
  if (!target) return CUDA_ERROR_NOT_FOUND;
  *address = target;
  return CUDA_SUCCESS;
}
__FTL_CU_V2(cuGetProcAddress)
__FTL_CU_V2(cuCtxDestroy)
__FTL_CU_V2(cuCtxPushCurrent)
__FTL_CU_V2(cuCtxPopCurrent)
__FTL_CU_V2(cuDeviceGetUuid)
__FTL_CU_V2(cuDeviceTotalMem)
__FTL_CU_V2(cuModuleGetGlobal)
__FTL_CU_V2(cuMemAlloc)
__FTL_CU_V2(cuMemFree)
__FTL_CU_V2(cuMemcpyHtoD)
__FTL_CU_V2(cuMemcpyDtoH)
__FTL_CU_V2(cuMemcpyDtoD)
__FTL_CU_V2(cuMemcpyHtoDAsync)
__FTL_CU_V2(cuMemcpyDtoHAsync)
__FTL_CU_V2(cuMemcpy2D)
__FTL_CU_V2(cuMemsetD8)
__FTL_CU_V2(cuMemsetD32)
__FTL_CU_V2(cuStreamDestroy)
__FTL_CU_V2(cuEventDestroy)
#undef __FTL_CU_V2
inline CUresult cuDeviceGetDefaultMemPool(CUmemoryPool* pool, CUdevice device) {
  return __ftl_cu(cudaDeviceGetDefaultMemPool(pool, device));
}
inline CUresult cuMemGetDefaultMemPool(CUmemoryPool* pool, CUmemLocation* at, int) {
  return __ftl_cu(cudaDeviceGetDefaultMemPool(pool, at->id));
}
inline CUresult cuMemPoolCreate(CUmemoryPool* pool, const CUmemPoolProps* props) {
  return __ftl_cu(cudaMemPoolCreate(pool, (const cudaMemPoolProps*)props));
}
inline CUresult cuMemPoolDestroy(CUmemoryPool pool) { return __ftl_cu(cudaMemPoolDestroy(pool)); }
inline CUresult cuMemPoolTrimTo(CUmemoryPool pool, size_t keep) { return __ftl_cu(cudaMemPoolTrimTo(pool, keep)); }
inline CUresult cuMemPoolSetAttribute(CUmemoryPool pool, CUmemPool_attribute a, void* v) {
  return __ftl_cu(cudaMemPoolSetAttribute(pool, (cudaMemPoolAttr)a, v));
}
inline CUresult cuMemPoolGetAttribute(CUmemoryPool pool, CUmemPool_attribute a, void* v) {
  return __ftl_cu(cudaMemPoolGetAttribute(pool, (cudaMemPoolAttr)a, v));
}
inline CUresult cuMemPoolSetAccess(CUmemoryPool pool, const CUmemAccessDesc* map, size_t n) {
  return __ftl_cu(cudaMemPoolSetAccess(pool, (const cudaMemAccessDesc*)map, n));
}
inline CUresult cuMemPoolGetAccess(CUmemAccess_flags* flags, CUmemoryPool pool, CUmemLocation* at) {
  return __ftl_cu(cudaMemPoolGetAccess((cudaMemAccessFlags*)flags, pool, (cudaMemLocation*)at));
}
inline CUresult cuMemAllocAsync(CUdeviceptr* p, size_t n, CUstream s) {
  return __ftl_cu(cudaMallocAsync((void**)p, n, s));
}
inline CUresult cuMemAllocFromPoolAsync(CUdeviceptr* p, size_t n, CUmemoryPool pool, CUstream s) {
  return __ftl_cu(cudaMallocFromPoolAsync((void**)p, n, pool, s));
}
inline CUresult cuMemFreeAsync(CUdeviceptr p, CUstream s) { return __ftl_cu(cudaFreeAsync((void*)p, s)); }
inline CUresult cuMemcpyAsync(CUdeviceptr to, CUdeviceptr from, size_t n, CUstream s) {
  return __ftl_cu(cudaMemcpyAsync((void*)to, (const void*)from, n, cudaMemcpyDefault, s));
}
inline CUresult cuMemcpyBatchAsync(CUdeviceptr* to, CUdeviceptr* from, size_t* sizes, size_t n, CUmemcpyAttributes* how,
                                   size_t* first, size_t kinds, CUstream s) {
  return __ftl_cu(__ftl_cudaMemcpyBatchAsync((void* const*)to, (void* const*)from, sizes, n,
                                             (const cudaMemcpyAttributes*)how, first, kinds, s));
}
inline CUresult __ftl_cuMemcpyBatchAsync(CUdeviceptr* to, CUdeviceptr* from, size_t* sizes, size_t n,
                                         CUmemcpyAttributes* how, size_t* first, size_t kinds, size_t* failed,
                                         CUstream s) {
  if (failed) *failed = (size_t)-1;
  return cuMemcpyBatchAsync(to, from, sizes, n, how, first, kinds, s);
}
inline CUresult cuMemsetD16Async(CUdeviceptr p, unsigned short v, size_t n, CUstream s) {
  if ((v & 255) == v >> 8) return cuMemsetD8Async(p, (unsigned char)v, 2 * n, s);
  CUresult e = cuStreamSynchronize(s);
  return e ? e : cuMemsetD16(p, v, n);
}
extern "C" CUresult cuPointerGetAttribute(void* data, CUpointer_attribute attribute, CUdeviceptr p);
extern "C" CUresult cuPointerGetAttributes(unsigned int n, CUpointer_attribute* attributes, void** data, CUdeviceptr p);
inline CUresult __ftl_cu_rows(CUdeviceptr p, size_t pitch, size_t rows, CUresult (*fill)(CUdeviceptr, unsigned, size_t),
                              unsigned v, size_t width) {
  for (size_t y = 0; y < rows; ++y)
    if (CUresult e = fill(p + y * pitch, v, width)) return e;
  return CUDA_SUCCESS;
}
inline CUresult cuMemsetD2D8(CUdeviceptr p, size_t pitch, unsigned char v, size_t w, size_t h) {
  return __ftl_cu(cudaMemset2D((void*)p, pitch, v, w, h));
}
inline CUresult cuMemsetD2D16(CUdeviceptr p, size_t pitch, unsigned short v, size_t w, size_t h) {
  return __ftl_cu_rows(
      p, pitch, h, [](CUdeviceptr q, unsigned x, size_t n) { return cuMemsetD16(q, (unsigned short)x, n); }, v, w);
}
inline CUresult cuMemsetD2D32(CUdeviceptr p, size_t pitch, unsigned int v, size_t w, size_t h) {
  return __ftl_cu_rows(p, pitch, h, [](CUdeviceptr q, unsigned x, size_t n) { return cuMemsetD32(q, x, n); }, v, w);
}
inline CUresult cuMemsetD2D8Async(CUdeviceptr p, size_t pitch, unsigned char v, size_t w, size_t h, CUstream s) {
  return __ftl_cu(cudaMemset2DAsync((void*)p, pitch, v, w, h, s));
}
inline CUresult cuMemsetD2D16Async(CUdeviceptr p, size_t pitch, unsigned short v, size_t w, size_t h, CUstream s) {
  const CUresult e = cuStreamSynchronize(s);
  return e ? e : cuMemsetD2D16(p, pitch, v, w, h);
}
inline CUresult cuMemsetD2D32Async(CUdeviceptr p, size_t pitch, unsigned int v, size_t w, size_t h, CUstream s) {
  const CUresult e = cuStreamSynchronize(s);
  return e ? e : cuMemsetD2D32(p, pitch, v, w, h);
}
inline CUresult cuDeviceGetPCIBusId(char* id, int n, CUdevice d) { return __ftl_cu(cudaDeviceGetPCIBusId(id, n, d)); }
inline CUresult cuDeviceGetByPCIBusId(CUdevice* d, const char* id) { return __ftl_cu(cudaDeviceGetByPCIBusId(d, id)); }
inline CUresult cuMemHostGetFlags(unsigned int* flags, void* p) { return __ftl_cu(cudaHostGetFlags(flags, p)); }
inline CUresult cuEventRecordWithFlags(CUevent e, CUstream s, unsigned int flags) {
  return __ftl_cu(cudaEventRecordWithFlags(e, s, flags));
}
inline CUresult cuCtxGetApiVersion(CUcontext, unsigned int* version) { return *version = 3020, CUDA_SUCCESS; }
inline CUresult cuCtxGetFlags(unsigned int* flags) { return *flags = 0, CUDA_SUCCESS; }
inline CUresult cuLibraryLoadData(CUlibrary* lib, const void* code, CUjit_option*, void**, unsigned int,
                                  CUlibraryOption*, void**, unsigned int) {
  return cuModuleLoadData((CUmodule*)lib, code);
}
inline CUresult cuLibraryLoadFromFile(CUlibrary* lib, const char* name, CUjit_option*, void**, unsigned int,
                                      CUlibraryOption*, void**, unsigned int) {
  return cuModuleLoad((CUmodule*)lib, name);
}
inline CUresult cuLibraryUnload(CUlibrary lib) { return cuModuleUnload((CUmodule)lib); }
inline CUresult cuLibraryGetModule(CUmodule* m, CUlibrary lib) { return *m = (CUmodule)lib, CUDA_SUCCESS; }
inline CUresult cuLibraryGetKernel(CUkernel* k, CUlibrary lib, const char* name) {
  return cuModuleGetFunction((CUfunction*)k, (CUmodule)lib, name);
}
inline CUresult cuLibraryGetGlobal(CUdeviceptr* p, size_t* n, CUlibrary lib, const char* name) {
  return cuModuleGetGlobal(p, n, (CUmodule)lib, name);
}
inline CUresult cuLibraryGetKernelCount(unsigned int* count, CUlibrary lib) {
  return cuModuleGetFunctionCount(count, (CUmodule)lib);
}
inline CUresult cuLibraryEnumerateKernels(CUkernel* kernels, unsigned int n, CUlibrary lib) {
  return cuModuleEnumerateFunctions((CUfunction*)kernels, n, (CUmodule)lib);
}
extern "C" CUresult cuKernelGetFunction(CUfunction* function, CUkernel kernel);
extern "C" CUresult cuKernelGetName(const char** name, CUkernel kernel);
inline CUresult cuKernelGetAttribute(int* value, CUfunction_attribute attribute, CUkernel kernel, CUdevice) {
  CUfunction function;
  if (const CUresult error = cuKernelGetFunction(&function, kernel)) return error;
  return cuFuncGetAttribute(value, attribute, function);
}
inline CUresult cuKernelSetAttribute(CUfunction_attribute attribute, int value, CUkernel kernel, CUdevice) {
  CUfunction function;
  if (const CUresult error = cuKernelGetFunction(&function, kernel)) return error;
  return cuFuncSetAttribute(function, attribute, value);
}
#define __FTL_CU_NO(NAME, ...) inline CUresult NAME(__VA_ARGS__) { return CUDA_ERROR_NOT_SUPPORTED; }
__FTL_CU_NO(cuGraphAddKernelNode, CUgraphNode*, CUgraph, const CUgraphNode*, size_t, const CUDA_KERNEL_NODE_PARAMS*)
__FTL_CU_NO(cuGraphKernelNodeSetAttribute, CUgraphNode, CUkernelNodeAttrID, const CUkernelNodeAttrValue*)
__FTL_CU_NO(cuLibraryGetManaged, CUdeviceptr*, size_t*, CUlibrary, const char*)
__FTL_CU_NO(cuKernelGetLibrary, CUlibrary*, CUkernel)
__FTL_CU_NO(cuGreenCtxCreate, CUgreenCtx*, CUdevResourceDesc, CUdevice, unsigned int)
__FTL_CU_NO(cuGreenCtxDestroy, CUgreenCtx)
__FTL_CU_NO(cuGreenCtxStreamCreate, CUstream*, CUgreenCtx, unsigned int, int)
__FTL_CU_NO(cuGreenCtxGetId, CUgreenCtx, unsigned long long*)
__FTL_CU_NO(cuCtxFromGreenCtx, CUcontext*, CUgreenCtx)
__FTL_CU_NO(cuCtxGetDevResource, CUcontext, CUdevResource*, CUdevResourceType)
__FTL_CU_NO(cuDeviceGetDevResource, CUdevice, CUdevResource*, CUdevResourceType)
__FTL_CU_NO(cuDevResourceGenerateDesc, CUdevResourceDesc*, CUdevResource*, unsigned int)
__FTL_CU_NO(cuDevSmResourceSplit, CUdevResource*, unsigned int, const CUdevResource*, CUdevResource*, unsigned int,
            CU_DEV_SM_RESOURCE_GROUP_PARAMS*)
#undef __FTL_CU_NO
#undef __ftl_cu
