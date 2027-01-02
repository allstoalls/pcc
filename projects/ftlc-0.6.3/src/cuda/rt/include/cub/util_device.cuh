// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "detail/util.h"

namespace cub {
struct SwitchDevice {
  int previous = -1;
  explicit SwitchDevice(int device) {
    int current;
    if (cudaGetDevice(&current) == cudaSuccess && current != device && cudaSetDevice(device) == cudaSuccess)
      previous = current;
  }
  ~SwitchDevice() { if (previous >= 0) cudaSetDevice(previous); }
  SwitchDevice(const SwitchDevice&) = delete;
  SwitchDevice& operator=(const SwitchDevice&) = delete;
};
}
