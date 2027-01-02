// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "memory.h"

namespace thrust {
namespace system {
namespace cpp {
template <class T, class A = allocator<T>> using vector = host_vector<T, A>;
template <class T, class A = universal_allocator<T>> using universal_vector = host_vector<T, A>;
}
}
namespace cpp {
using system::cpp::universal_vector;
using system::cpp::vector;
}
}
