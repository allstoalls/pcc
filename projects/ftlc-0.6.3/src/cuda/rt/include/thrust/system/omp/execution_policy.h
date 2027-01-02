// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../../detail/thrust.h"

namespace thrust {
namespace system::omp {
struct tag : host_execution_policy<tag> { using __ftl_own = tag; };
inline constexpr tag par{};
}
namespace omp = system::omp;

template <class I, class O, class F> O transform(const omp::tag&, I first, I last, O output, F op) {
  const auto count = last - first;
#pragma omp parallel for firstprivate(op)
  for (ptrdiff_t i = 0; i < count; ++i) output[i] = op(first[i]);
  return output + count;
}
template <class I, class J, class O, class F> O transform(const omp::tag&, I first, I last, J second, O output, F op) {
  const auto count = last - first;
#pragma omp parallel for firstprivate(op)
  for (ptrdiff_t i = 0; i < count; ++i) output[i] = op(first[i], second[i]);
  return output + count;
}
}
