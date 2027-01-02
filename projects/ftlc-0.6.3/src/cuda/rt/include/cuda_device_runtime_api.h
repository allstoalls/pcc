// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include "host_defines.h"
#include "driver_types.h"
#ifdef __cplusplus

#if defined(CUDA_FORCE_CDP1_IF_SUPPORTED) && !(defined(__CUDA_ARCH__) && __CUDA_ARCH__ >= 900)
#define __FTL_CDP "cuda"
#else
#define __FTL_CDP "__cudaCDP2"
#define cudaStreamTailLaunch ((cudaStream_t)3)
#define cudaStreamFireAndForget ((cudaStream_t)4)
#endif
#ifdef __CUDA_ARCH__
#define __FTL_DEV(KINDS, NAME) __asm__("ptx-call:" KINDS ":" __FTL_CDP #NAME)
extern "C" {
cudaError_t cudaGetLastError(void) __FTL_DEV("", GetLastError);
cudaError_t cudaPeekAtLastError(void) __FTL_DEV("", PeekAtLastError);
const char* cudaGetErrorName(cudaError_t error) __FTL_DEV(".", GetErrorName);
const char* cudaGetErrorString(cudaError_t error) __FTL_DEV(".", GetErrorString);
cudaError_t cudaGetDeviceCount(int* count) __FTL_DEV(".", GetDeviceCount);
cudaError_t cudaGetDevice(int* device) __FTL_DEV(".", GetDevice);
cudaError_t cudaDeviceGetAttribute(int* value, enum cudaDeviceAttr attr, int device)
    __FTL_DEV("...", DeviceGetAttribute);
cudaError_t cudaDeviceGetLimit(size_t* value, enum cudaLimit limit) __FTL_DEV("..", DeviceGetLimit);
cudaError_t cudaDeviceGetCacheConfig(enum cudaFuncCache* config) __FTL_DEV(".", DeviceGetCacheConfig);
cudaError_t cudaRuntimeGetVersion(int* version) __FTL_DEV(".", RuntimeGetVersion);
cudaError_t cudaFuncGetAttributes(struct cudaFuncAttributes* attr, const void* func) __FTL_DEV(".k", FuncGetAttributes);
cudaError_t cudaOccupancyMaxActiveBlocksPerMultiprocessor(int* blocks, const void* func, int blockSize,
                                                          size_t dynamicSMemSize)
    __FTL_DEV(".k..", OccupancyMaxActiveBlocksPerMultiprocessor);
cudaError_t cudaOccupancyMaxActiveBlocksPerMultiprocessorWithFlags(int* blocks, const void* func, int blockSize,
                                                                   size_t dynamicSMemSize, unsigned int flags)
    __FTL_DEV(".k...", OccupancyMaxActiveBlocksPerMultiprocessorWithFlags);
cudaError_t cudaStreamCreateWithFlags(cudaStream_t* stream, unsigned int flags) __FTL_DEV("..", StreamCreateWithFlags);
cudaError_t cudaStreamDestroy(cudaStream_t stream) __FTL_DEV(".", StreamDestroy);
cudaError_t cudaStreamWaitEvent(cudaStream_t stream, cudaEvent_t event, unsigned int flags)
    __FTL_DEV("...", StreamWaitEvent);
cudaError_t cudaEventCreateWithFlags(cudaEvent_t* event, unsigned int flags) __FTL_DEV("..", EventCreateWithFlags);
cudaError_t cudaEventRecord(cudaEvent_t event, cudaStream_t stream) __FTL_DEV("..", EventRecord);
cudaError_t cudaEventRecordWithFlags(cudaEvent_t event, cudaStream_t stream, unsigned int flags)
    __FTL_DEV("...", EventRecordWithFlags);
cudaError_t cudaEventDestroy(cudaEvent_t event) __FTL_DEV(".", EventDestroy);
cudaError_t cudaMalloc(void** devPtr, size_t size) __FTL_DEV("..", Malloc);
cudaError_t cudaFree(void* devPtr) __FTL_DEV(".", Free);
cudaError_t cudaMemcpyAsync(void* dst, const void* src, size_t count, enum cudaMemcpyKind kind, cudaStream_t stream)
    __FTL_DEV(".....", MemcpyAsync);
cudaError_t cudaMemcpy2DAsync(void* dst, size_t dpitch, const void* src, size_t spitch, size_t width, size_t height,
                              enum cudaMemcpyKind kind, cudaStream_t stream) __FTL_DEV("........", Memcpy2DAsync);
cudaError_t cudaMemcpy3DAsync(const struct cudaMemcpy3DParms* p, cudaStream_t stream) __FTL_DEV("..", Memcpy3DAsync);
cudaError_t cudaMemsetAsync(void* devPtr, int value, size_t count, cudaStream_t stream) __FTL_DEV("....", MemsetAsync);
cudaError_t cudaMemset2DAsync(void* devPtr, size_t pitch, int value, size_t width, size_t height, cudaStream_t stream)
    __FTL_DEV("......", Memset2DAsync);
cudaError_t cudaMemset3DAsync(struct cudaPitchedPtr p, int value, struct cudaExtent extent, cudaStream_t stream)
    __FTL_DEV("p.e.", Memset3DAsync);
#if defined(CUDA_FORCE_CDP1_IF_SUPPORTED) && __CUDA_ARCH__ < 900
cudaError_t cudaDeviceSynchronize(void) __FTL_DEV("", DeviceSynchronize);
#else
cudaError_t cudaDeviceSynchronize(void)
    __asm__("ptx-error:'cudaDeviceSynchronize' in device code needs -DCUDA_FORCE_CDP1_IF_SUPPORTED "
            "and an -arch below sm_90");
#endif
__device__ void __ftl_launch_config(unsigned gx, unsigned gy, unsigned gz, unsigned bx, unsigned by, unsigned bz,
                                    unsigned shared, cudaStream_t s)
    __asm__("ptx-config:" __FTL_CDP);
}
#else
#define __FTL_DEV(KINDS, NAME) __asm__("ptx:")
#endif

#ifdef __CUDA_ARCH__
extern "C" __device__ void cudaTriggerProgrammaticLaunchCompletion(void)
    __asm__("ptx:griddepcontrol.launch_dependents;");
extern "C" __device__ void cudaGridDependencySynchronize(void) __asm__("ptx:griddepcontrol.wait;");
#else
extern "C" __device__ void cudaTriggerProgrammaticLaunchCompletion(void) __asm__("ptx:");
extern "C" __device__ void cudaGridDependencySynchronize(void) __asm__("ptx:");
#endif

extern "C" {
__device__ void* cudaGetParameterBufferV2(void* func, dim3 grid, dim3 block, unsigned int sharedMemSize)
    __FTL_DEV("kdd.", GetParameterBufferV2);
__device__ cudaError_t cudaLaunchDeviceV2(void* parameterBuffer, cudaStream_t stream) __FTL_DEV("..", LaunchDeviceV2);
__device__ void* cudaGetParameterBuffer(size_t alignment, size_t size) __FTL_DEV("..", GetParameterBuffer);
__device__ cudaError_t cudaLaunchDevice(void* func, void* parameterBuffer, dim3 grid, dim3 block,
                                        unsigned int sharedMemSize, cudaStream_t stream)
    __FTL_DEV("k.dd..", LaunchDevice);
}
template <class T>
__device__ inline void* cudaGetParameterBufferV2(T* func, dim3 grid, dim3 block, unsigned int sharedMemSize = 0) {
  return ::cudaGetParameterBufferV2((void*)func, grid, block, sharedMemSize);
}
template <class T> __device__ inline cudaError_t cudaLaunchDevice(T* func, void* parameterBuffer, dim3 grid, dim3 block,
                                                                 unsigned int sharedMemSize = 0,
                                                                 cudaStream_t stream = 0) {
  return ::cudaLaunchDevice((void*)func, parameterBuffer, grid, block, sharedMemSize, stream);
}
#undef __FTL_DEV
#endif
