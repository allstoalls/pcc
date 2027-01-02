// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "cuda.h"
#include "nvPTXCompiler.h"

typedef enum {
  NVJITLINK_INPUT_NONE = 0,
  NVJITLINK_INPUT_ANY = 10,
  NVJITLINK_INPUT_PTX = 2,
  NVJITLINK_INPUT_CUBIN = 1,
  NVJITLINK_INPUT_FATBIN = 4,
  NVJITLINK_INPUT_OBJECT = 5,
  NVJITLINK_INPUT_LIBRARY = 6,
  NVJITLINK_INPUT_INDEX = 7,
  NVJITLINK_INPUT_LTOIR = 3
} nvJitLinkInputType;
typedef enum {
  NVJITLINK_SUCCESS = 0,
  NVJITLINK_ERROR_MISSING_ARCH = 2,
  NVJITLINK_ERROR_UNRECOGNIZED_OPTION = 1,
  NVJITLINK_ERROR_INVALID_INPUT = 3,
  NVJITLINK_ERROR_UNRECOGNIZED_INPUT = 8,
  NVJITLINK_ERROR_PTX_COMPILE = 4,
  NVJITLINK_ERROR_NVVM_COMPILE = 5,
  NVJITLINK_ERROR_FINALIZE = 9,
  NVJITLINK_ERROR_THREADPOOL = 7,
  NVJITLINK_ERROR_INTERNAL = 6
} nvJitLinkResult;

#ifdef __cplusplus
#include <fstream>
#include <iterator>
typedef struct nvJitLink { __ftl_driver_link link; }* nvJitLinkHandle;

inline nvJitLinkResult nvJitLinkCreate(nvJitLinkHandle* linker, unsigned int option_count, const char** options) {
  bool arch = false;
  for (unsigned k = 0; k < option_count; ++k) arch |= std::string_view(options[k]).substr(0, 6) == "-arch=";
  if (!arch) return NVJITLINK_ERROR_MISSING_ARCH;
  *linker = new nvJitLink;
  return NVJITLINK_SUCCESS;
}
inline nvJitLinkResult nvJitLinkAddData(nvJitLinkHandle linker, nvJitLinkInputType type, const void* data, size_t size,
                                        const char* name) {
  const std::string_view bytes((const char*)data, size);
  const bool any = type == NVJITLINK_INPUT_ANY, fatbin = type == NVJITLINK_INPUT_FATBIN;
  const bool ptx = type == NVJITLINK_INPUT_PTX || (any && bytes.find(".version") != bytes.npos);
  if (!ptx && !any && !fatbin && type != NVJITLINK_INPUT_CUBIN) return NVJITLINK_ERROR_UNRECOGNIZED_INPUT;
  if (linker->link.add(ptx ? CU_JIT_INPUT_PTX : fatbin ? CU_JIT_INPUT_FATBINARY : CU_JIT_INPUT_CUBIN, bytes, name))
    return NVJITLINK_SUCCESS;
  return ptx ? NVJITLINK_ERROR_PTX_COMPILE : NVJITLINK_ERROR_INVALID_INPUT;
}
inline nvJitLinkResult nvJitLinkAddFile(nvJitLinkHandle linker, nvJitLinkInputType type, const char* path) {
  std::ifstream file(path, std::ios::binary);
  if (!file) return NVJITLINK_ERROR_INVALID_INPUT;
  const std::string bytes{std::istreambuf_iterator<char>(file), {}};
  return nvJitLinkAddData(linker, type, bytes.data(), bytes.size(), path);
}
inline nvJitLinkResult nvJitLinkComplete(nvJitLinkHandle linker) {
  return linker->link.finish() ? NVJITLINK_SUCCESS : NVJITLINK_ERROR_FINALIZE;
}
inline nvJitLinkResult nvJitLinkDestroy(nvJitLinkHandle* linker) {
  return delete *linker, *linker = nullptr, NVJITLINK_SUCCESS;
}

inline nvJitLinkResult nvJitLinkGetErrorLogSize(nvJitLinkHandle linker, size_t* size) {
  return *size = linker->link.log_size(), NVJITLINK_SUCCESS;
}
inline nvJitLinkResult nvJitLinkGetErrorLog(nvJitLinkHandle linker, char* text) {
  return linker->link.copy_log(text), NVJITLINK_SUCCESS;
}
inline nvJitLinkResult nvJitLinkGetInfoLogSize(nvJitLinkHandle, size_t* size) { return *size = 0, NVJITLINK_SUCCESS; }
inline nvJitLinkResult nvJitLinkGetInfoLog(nvJitLinkHandle, char*) { return NVJITLINK_SUCCESS; }
inline nvJitLinkResult nvJitLinkGetLinkedPtxSize(nvJitLinkHandle, size_t*) { return NVJITLINK_ERROR_INVALID_INPUT; }
inline nvJitLinkResult nvJitLinkGetLinkedPtx(nvJitLinkHandle, char*) { return NVJITLINK_ERROR_INVALID_INPUT; }
inline nvJitLinkResult nvJitLinkGetLinkedCubinSize(nvJitLinkHandle linker, size_t* size) {
  return *size = linker->link.image.size(), *size ? NVJITLINK_SUCCESS : NVJITLINK_ERROR_INVALID_INPUT;
}
inline nvJitLinkResult nvJitLinkGetLinkedCubin(nvJitLinkHandle linker, void* image) {
  const std::string& code = linker->link.image;
  return code.copy((char*)image, code.size()) ? NVJITLINK_SUCCESS : NVJITLINK_ERROR_INVALID_INPUT;
}

inline nvJitLinkResult nvJitLinkVersion(unsigned int* major, unsigned int* minor) {
  return *major = 13, *minor = 0, NVJITLINK_SUCCESS;
}
#endif
