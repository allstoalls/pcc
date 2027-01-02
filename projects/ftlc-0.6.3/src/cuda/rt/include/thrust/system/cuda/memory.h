// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "memory_resource.h"
#include "pointer.h"

namespace thrust {
namespace system {
namespace cuda {
template <class T> using allocator = device_allocator<T>;
template <class T> using universal_allocator = ::thrust::universal_allocator<T>;
template <class T> using universal_host_pinned_allocator = ::thrust::universal_host_pinned_allocator<T>;
inline pointer<void> malloc(size_t bytes) { return device_malloc(bytes); }
template <class T> pointer<T> malloc(size_t n) { return device_malloc<T>(n); }
inline void free(pointer<void> p) { ::cudaFree(p.get()); }
}
}
namespace cuda {
using system::cuda::allocator;
using system::cuda::free;
using system::cuda::malloc;
using system::cuda::universal_allocator;
using system::cuda::universal_host_pinned_allocator;
}
}
