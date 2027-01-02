// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "nvToolsExt.h"
#include <cuda.h>
static inline void nvtxNameCuDeviceA(CUdevice, const char*) {}
static inline void nvtxNameCuDeviceW(CUdevice, const wchar_t*) {}
static inline void nvtxNameCuContextA(CUcontext, const char*) {}
static inline void nvtxNameCuContextW(CUcontext, const wchar_t*) {}
static inline void nvtxNameCuStreamA(CUstream, const char*) {}
static inline void nvtxNameCuStreamW(CUstream, const wchar_t*) {}
static inline void nvtxNameCuEventA(CUevent, const char*) {}
static inline void nvtxNameCuEventW(CUevent, const wchar_t*) {}
#ifdef UNICODE
#define nvtxNameCuDevice nvtxNameCuDeviceW
#define nvtxNameCuContext nvtxNameCuContextW
#define nvtxNameCuStream nvtxNameCuStreamW
#define nvtxNameCuEvent nvtxNameCuEventW
#else
#define nvtxNameCuDevice nvtxNameCuDeviceA
#define nvtxNameCuContext nvtxNameCuContextA
#define nvtxNameCuStream nvtxNameCuStreamA
#define nvtxNameCuEvent nvtxNameCuEventA
#endif
