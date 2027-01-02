// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <system_error>
#include "../detail/thrust.h"

namespace thrust {
namespace system {
using std::errc;
using std::error_category;
using std::error_code;
using std::error_condition;
using std::generic_category;
using std::is_error_code_enum;
using std::is_error_condition_enum;
using std::make_error_code;
using std::make_error_condition;
using std::system_category;
class __ftl_category : public std::error_category {
  const char* name() const noexcept override { return "cuda"; }
  std::string message(int e) const override {
    return std::string(::cudaGetErrorName((cudaError_t)e)) + ": " + ::cudaGetErrorString((cudaError_t)e);
  }
};
inline const std::error_category& cuda_category() {
  static const __ftl_category category;
  return category;
}
template <class> struct __ftl_code {
  template <class E> static std::error_code from(E e) { return e; }
  static std::error_code of(int e, const void* category) {
    return {e, category ? *static_cast<const std::error_category*>(category) : cuda_category()};
  }
};
}
using system::cuda_category;
using system::errc;
using system::error_category;
using system::error_code;
using system::error_condition;
using system::generic_category;
using system::is_error_code_enum;
using system::is_error_condition_enum;
using system::make_error_code;
using system::make_error_condition;
using system::system_category;
}
