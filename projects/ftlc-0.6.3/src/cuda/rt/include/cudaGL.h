// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <GL/gl.h>
#include "cuda.h"

typedef enum CUGLDeviceList_enum {
  CU_GL_DEVICE_LIST_ALL = 1, CU_GL_DEVICE_LIST_CURRENT_FRAME = 2, CU_GL_DEVICE_LIST_NEXT_FRAME = 3
} CUGLDeviceList;
static inline CUresult cuGLGetDevices(unsigned int* count, CUdevice* devices, unsigned int most, CUGLDeviceList list) {
  return CUDA_ERROR_INVALID_GRAPHICS_CONTEXT;
}
static inline CUresult cuGraphicsGLRegisterImage(CUgraphicsResource* resource, GLuint image, GLenum target,
                                                 unsigned int flags) {
  return CUDA_ERROR_INVALID_GRAPHICS_CONTEXT;
}
static inline CUresult cuGraphicsGLRegisterBuffer(CUgraphicsResource* resource, GLuint buffer, unsigned int flags) {
  return CUDA_ERROR_INVALID_GRAPHICS_CONTEXT;
}
static inline CUresult cuGLCtxCreate(CUcontext* context, unsigned int flags, CUdevice device) {
  return CUDA_ERROR_INVALID_GRAPHICS_CONTEXT;
}
