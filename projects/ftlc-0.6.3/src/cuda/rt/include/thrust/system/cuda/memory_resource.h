// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../../mr/memory_resource.h"
#include "../../universal_ptr.h"

namespace thrust {
namespace system {
namespace cuda {
inline cudaError_t __ftl_managed(void** p, size_t n) { return ::cudaMallocManaged(p, n); }
using memory_resource = mr::__ftl_resource<device_ptr<void>, ::cudaMalloc, ::cudaFree>;
using universal_memory_resource = mr::__ftl_resource<universal_ptr<void>, __ftl_managed, ::cudaFree>;
using universal_host_pinned_memory_resource = mr::__ftl_resource<universal_ptr<void>, ::cudaMallocHost, ::cudaFreeHost>;
}
}
namespace cuda {
using system::cuda::memory_resource;
using system::cuda::universal_host_pinned_memory_resource;
using system::cuda::universal_memory_resource;
}
using device_memory_resource = system::cuda::memory_resource;
using universal_memory_resource = system::cuda::universal_memory_resource;
using universal_host_pinned_memory_resource = system::cuda::universal_host_pinned_memory_resource;
}
