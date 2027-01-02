// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <GL/gl.h>
#include "cuda_runtime.h"

static inline cudaError_t cudaGraphicsGLRegisterBuffer(struct cudaGraphicsResource** resource, GLuint buffer,
                                                       unsigned int flags) {
  return cudaErrorInvalidGraphicsContext;
}
static inline cudaError_t cudaGraphicsGLRegisterImage(struct cudaGraphicsResource** resource, GLuint image,
                                                      GLenum target, unsigned int flags) {
  return cudaErrorInvalidGraphicsContext;
}

enum cudaGLDeviceList { cudaGLDeviceListAll = 1, cudaGLDeviceListCurrentFrame = 2, cudaGLDeviceListNextFrame = 3 };
static inline cudaError_t cudaGLGetDevices(unsigned int* count, int* devices, unsigned int most,
                                           enum cudaGLDeviceList list) {
  return cudaErrorInvalidGraphicsContext;
}
static inline cudaError_t cudaGLSetGLDevice(int device) {
  return cudaErrorInvalidGraphicsContext;
}

enum cudaGLMapFlags { cudaGLMapFlagsNone = 0, cudaGLMapFlagsReadOnly = 1, cudaGLMapFlagsWriteDiscard = 2 };
static inline cudaError_t cudaGLRegisterBufferObject(GLuint buffer) {
  return cudaErrorInvalidGraphicsContext;
}
static inline cudaError_t cudaGLSetBufferObjectMapFlags(GLuint buffer, unsigned int flags) {
  return cudaErrorInvalidGraphicsContext;
}
static inline cudaError_t cudaGLMapBufferObject(void** pointer, GLuint buffer) {
  return cudaErrorInvalidGraphicsContext;
}
static inline cudaError_t cudaGLMapBufferObjectAsync(void** pointer, GLuint buffer, cudaStream_t stream) {
  return cudaErrorInvalidGraphicsContext;
}
static inline cudaError_t cudaGLUnmapBufferObject(GLuint buffer) {
  return cudaErrorInvalidGraphicsContext;
}
static inline cudaError_t cudaGLUnmapBufferObjectAsync(GLuint buffer, cudaStream_t stream) {
  return cudaErrorInvalidGraphicsContext;
}
static inline cudaError_t cudaGLUnregisterBufferObject(GLuint buffer) {
  return cudaErrorInvalidGraphicsContext;
}
