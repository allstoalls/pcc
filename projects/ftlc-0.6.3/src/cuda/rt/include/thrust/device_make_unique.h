// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "allocate_unique.h"

namespace thrust {
template <class T, class... X>
auto device_make_unique(X&&... x) { return thrust::allocate_unique<T>(device_allocator<T>(), (X&&)x...); }
}
