// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "nvToolsExt.h"
#include <cuda_runtime_api.h>
#include <cuda_runtime.h>
static inline void nvtxNameCudaStreamA(cudaStream_t, const char*) {}
static inline void nvtxNameCudaDeviceA(int, const char*) {}
static inline void nvtxNameCudaEventA(cudaEvent_t, const char*) {}
static inline void nvtxNameCudaStreamW(cudaStream_t, const wchar_t*) {}
static inline void nvtxNameCudaDeviceW(int, const wchar_t*) {}
static inline void nvtxNameCudaEventW(cudaEvent_t, const wchar_t*) {}
#ifdef UNICODE
#define nvtxNameCudaStream nvtxNameCudaStreamW
#define nvtxNameCudaDevice nvtxNameCudaDeviceW
#define nvtxNameCudaEvent nvtxNameCudaEventW
#else
#define nvtxNameCudaStream nvtxNameCudaStreamA
#define nvtxNameCudaDevice nvtxNameCudaDeviceA
#define nvtxNameCudaEvent nvtxNameCudaEventA
#endif
