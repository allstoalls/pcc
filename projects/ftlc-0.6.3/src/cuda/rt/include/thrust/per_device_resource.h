// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <mutex>
#include "mr/device_memory_resource.h"

namespace thrust {
template <class Resource, class Policy> Resource* get_per_device_resource(const Policy&) {
  static std::mutex m;
  std::lock_guard l(m);
  static std::vector<std::unique_ptr<Resource>> all = [] {
    int n = 0;
    ::cudaGetDeviceCount(&n);
    return std::vector<std::unique_ptr<Resource>>(n);
  }();
  int d = 0;
  ::cudaGetDevice(&d);
  if (!all[d]) all[d] = std::make_unique<Resource>();
  return all[d].get();
}
}
