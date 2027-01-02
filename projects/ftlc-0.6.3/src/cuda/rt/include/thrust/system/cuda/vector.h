// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "memory.h"

namespace thrust {
namespace system {
namespace cuda {
template <class T, class A = allocator<T>> using vector = device_vector<T, A>;
template <class T, class A = universal_allocator<T>> using universal_vector = ::thrust::universal_vector<T, A>;
template <class T> using universal_host_pinned_vector = ::thrust::universal_host_pinned_vector<T>;
}
}
namespace cuda {
using system::cuda::universal_host_pinned_vector;
using system::cuda::universal_vector;
using system::cuda::vector;
}
}
