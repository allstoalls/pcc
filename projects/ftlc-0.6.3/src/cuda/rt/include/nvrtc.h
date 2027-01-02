// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif
typedef struct _nvrtcProgram* nvrtcProgram;
typedef enum {
  NVRTC_SUCCESS = 0,
  NVRTC_ERROR_INVALID_PROGRAM = 4,
  NVRTC_ERROR_INVALID_INPUT = 3,
  NVRTC_ERROR_INVALID_OPTION = 5,
  NVRTC_ERROR_NAME_EXPRESSION_NOT_VALID = 10,
  NVRTC_ERROR_NO_NAME_EXPRESSIONS_AFTER_COMPILATION = 8,
  NVRTC_ERROR_NO_LOWERED_NAMES_BEFORE_COMPILATION = 9,
  NVRTC_ERROR_COMPILATION = 6,
  NVRTC_ERROR_CANCELLED = 16,
  NVRTC_ERROR_OUT_OF_MEMORY = 1,
  NVRTC_ERROR_PROGRAM_CREATION_FAILURE = 2,
  NVRTC_ERROR_BUILTIN_OPERATION_FAILURE = 7,
  NVRTC_ERROR_INTERNAL_ERROR = 11,
  NVRTC_ERROR_PCH_CREATE = 15,
  NVRTC_ERROR_PCH_CREATE_HEAP_EXHAUSTED = 14,
  NVRTC_ERROR_NO_PCH_CREATE_ATTEMPTED = 13,
  NVRTC_ERROR_TIME_FILE_WRITE_FAILED = 12,
  NVRTC_ERROR_TIME_TRACE_FILE_WRITE_FAILED = 17
} nvrtcResult;

nvrtcResult nvrtcCreateProgram(nvrtcProgram* program, const char* source, const char* file_name, int header_count,
                               const char* const* header_sources, const char* const* header_names);
nvrtcResult nvrtcAddNameExpression(nvrtcProgram program, const char* expression);
nvrtcResult nvrtcCompileProgram(nvrtcProgram program, int option_count, const char* const* options);
nvrtcResult nvrtcDestroyProgram(nvrtcProgram* program);

nvrtcResult nvrtcGetProgramLogSize(nvrtcProgram program, size_t* size);
nvrtcResult nvrtcGetProgramLog(nvrtcProgram program, char* text);
nvrtcResult nvrtcGetLoweredName(nvrtcProgram program, const char* expression, const char** symbol);
nvrtcResult nvrtcGetPTXSize(nvrtcProgram program, size_t* size);
nvrtcResult nvrtcGetPTX(nvrtcProgram program, char* text);
nvrtcResult nvrtcGetCUBINSize(nvrtcProgram program, size_t* size);
nvrtcResult nvrtcGetCUBIN(nvrtcProgram program, char* image);
nvrtcResult nvrtcGetOptiXIRSize(nvrtcProgram program, size_t* size);
nvrtcResult nvrtcGetOptiXIR(nvrtcProgram program, char* image);
nvrtcResult nvrtcGetLTOIRSize(nvrtcProgram program, size_t* size);
nvrtcResult nvrtcGetLTOIR(nvrtcProgram program, char* image);

const char* nvrtcGetErrorString(nvrtcResult result);
nvrtcResult nvrtcGetNumSupportedArchs(int* count);
nvrtcResult nvrtcGetSupportedArchs(int* archs);
nvrtcResult nvrtcVersion(int* major, int* minor);

void __ftl_rtc_use(const char* compiler);
void __ftl_rtc_use_libraries(const char* option);
extern const char __ftl_cuda_libraries[];
#ifdef __cplusplus
}
#ifdef __FTL_COMPILER__
inline const bool __ftl_rtc_known =
    (__ftl_rtc_use(__FTL_COMPILER__), __ftl_rtc_use_libraries(__ftl_cuda_libraries), true);
#endif

#include <string>
template <typename T> struct __ftl_rtc_tag {};
template <typename T> nvrtcResult nvrtcGetTypeName(std::string* result) {
  if (!result) return NVRTC_ERROR_INVALID_INPUT;
  std::string s = __PRETTY_FUNCTION__;
  const size_t a = s.find("T = "), e = s.find_last_of(']');
  if (a == std::string::npos || e == std::string::npos) return NVRTC_ERROR_INTERNAL_ERROR;
  s = s.substr(a + 4, e - a - 4);
  if (const size_t c = s.find(';'); c != std::string::npos) s.resize(c);
  *result = s;
  return NVRTC_SUCCESS;
}
#endif
