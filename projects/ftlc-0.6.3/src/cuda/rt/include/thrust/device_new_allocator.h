// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "detail/thrust.h"

namespace thrust {
template <class T> using device_new_allocator = device_malloc_allocator<T>;
}
