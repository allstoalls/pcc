// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "cuda.h"
#include "cuda_runtime_api.h"

typedef enum {
  NVPTXCOMPILE_SUCCESS = 0,
  NVPTXCOMPILE_ERROR_INVALID_INPUT = 2,
  NVPTXCOMPILE_ERROR_INVALID_COMPILER_HANDLE = 1,
  NVPTXCOMPILE_ERROR_COMPILATION_FAILURE = 3,
  NVPTXCOMPILE_ERROR_UNSUPPORTED_PTX_VERSION = 7,
  NVPTXCOMPILE_ERROR_COMPILER_INVOCATION_INCOMPLETE = 6,
  NVPTXCOMPILE_ERROR_OUT_OF_MEMORY = 5,
  NVPTXCOMPILE_ERROR_INTERNAL = 4
} nvPTXCompileResult;

#ifdef __cplusplus
#include <string>
#include <string_view>
struct __ftl_driver_link {
  CUlinkState state = nullptr;
  std::string image;
  char log[4096] = "";
  CUjit_option options[2] = {CU_JIT_ERROR_LOG_BUFFER, CU_JIT_ERROR_LOG_BUFFER_SIZE_BYTES};
  void* values[2] = {log, (void*)sizeof log};
  __ftl_driver_link() = default;
  __ftl_driver_link(const __ftl_driver_link&) = delete;
  ~__ftl_driver_link() { if (state) cuLinkDestroy(state); }
  bool start() {
    CUcontext context = nullptr;
    int device;
    if ((cuCtxGetCurrent(&context) != CUDA_SUCCESS || !context)
        && (cudaGetDevice(&device) != cudaSuccess || cudaSetDevice(device) != cudaSuccess)) return false;
    return state || cuLinkCreate(2, options, values, &state) == CUDA_SUCCESS;
  }
  bool add(CUjitInputType type, std::string_view data, const char* name) {
    std::string text(data);
    const size_t size = text.size() + (type == CU_JIT_INPUT_PTX);
    return start() && cuLinkAddData(state, type, text.data(), size, name, 0, nullptr, nullptr) == CUDA_SUCCESS;
  }
  bool finish() {
    void* bytes;
    size_t size;
    if (!state || cuLinkComplete(state, &bytes, &size) != CUDA_SUCCESS) return false;
    image.assign((char*)bytes, size);
    return true;
  }
  size_t log_size() const { return *log ? std::string_view(log).size() + 1 : 0; }
  void copy_log(char* to) const {
    if (*log) std::string_view(log).copy(to, log_size()), to[log_size() - 1] = 0;
  }
};
typedef struct nvPTXCompiler {
  std::string ptx;
  __ftl_driver_link link;
}* nvPTXCompilerHandle;

inline nvPTXCompileResult nvPTXCompilerCreate(nvPTXCompilerHandle* compiler, size_t size, const char* ptx) {
  if (!compiler || !ptx || !size) return NVPTXCOMPILE_ERROR_INVALID_INPUT;
  *compiler = new nvPTXCompiler;
  (*compiler)->ptx.assign(ptx, size);
  return NVPTXCOMPILE_SUCCESS;
}
inline nvPTXCompileResult nvPTXCompilerCompile(nvPTXCompilerHandle compiler, int, const char* const*) {
  __ftl_driver_link& link = compiler->link;
  const bool done = link.add(CU_JIT_INPUT_PTX, compiler->ptx, "ptx") && link.finish();
  return done ? NVPTXCOMPILE_SUCCESS : NVPTXCOMPILE_ERROR_COMPILATION_FAILURE;
}
inline nvPTXCompileResult nvPTXCompilerDestroy(nvPTXCompilerHandle* compiler) {
  return delete *compiler, *compiler = nullptr, NVPTXCOMPILE_SUCCESS;
}

inline nvPTXCompileResult nvPTXCompilerGetErrorLogSize(nvPTXCompilerHandle compiler, size_t* size) {
  return *size = compiler->link.log_size(), NVPTXCOMPILE_SUCCESS;
}
inline nvPTXCompileResult nvPTXCompilerGetErrorLog(nvPTXCompilerHandle compiler, char* text) {
  return compiler->link.copy_log(text), NVPTXCOMPILE_SUCCESS;
}
inline nvPTXCompileResult nvPTXCompilerGetInfoLogSize(nvPTXCompilerHandle, size_t* size) {
  return *size = 0, NVPTXCOMPILE_SUCCESS;
}
inline nvPTXCompileResult nvPTXCompilerGetInfoLog(nvPTXCompilerHandle, char*) { return NVPTXCOMPILE_SUCCESS; }
inline nvPTXCompileResult nvPTXCompilerGetCompiledProgramSize(nvPTXCompilerHandle compiler, size_t* size) {
  *size = compiler->link.image.size();
  return *size ? NVPTXCOMPILE_SUCCESS : NVPTXCOMPILE_ERROR_COMPILER_INVOCATION_INCOMPLETE;
}
inline nvPTXCompileResult nvPTXCompilerGetCompiledProgram(nvPTXCompilerHandle compiler, void* image) {
  const std::string& code = compiler->link.image;
  if (!code.copy((char*)image, code.size())) return NVPTXCOMPILE_ERROR_COMPILER_INVOCATION_INCOMPLETE;
  return NVPTXCOMPILE_SUCCESS;
}

inline nvPTXCompileResult nvPTXCompilerGetVersion(unsigned int* major, unsigned int* minor) {
  return *major = 13, *minor = 0, NVPTXCOMPILE_SUCCESS;
}
#endif
