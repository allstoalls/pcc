// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "execution_policy.h"
#include "memory_resource.h"
#include "pointer.h"

namespace thrust {
namespace system {
namespace cpp {
template <class T> using allocator = std::allocator<T>;
template <class T> using universal_allocator = std::allocator<T>;
inline pointer<void> malloc(size_t bytes) { return ::malloc(bytes); }
template <class T> pointer<T> malloc(size_t n) { return (T*)::malloc(n * sizeof(T)); }
inline void free(pointer<void> p) { ::free(p); }
}
}
namespace cpp {
using system::cpp::allocator;
using system::cpp::free;
using system::cpp::malloc;
using system::cpp::universal_allocator;
}
}
